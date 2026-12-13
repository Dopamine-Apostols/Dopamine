"""Cross-platform structural SWF symbol bridge for DopamineBH.

Maps MIT-licensed reference symbol/alias/version-name/recovered tables from a known
reference build (e.g. Windows 11.01.36) onto any same-patch local SWF build
(e.g. macOS 11.01.17529) even when the SWF obfuscator used a different random seed!

How it works:
  - Haxe emits the main game ABC block's classes, methods, and per-class traits
    (scope, kind) deterministically in identical order across OS builds of the same patch.
  - Matching by deterministic ABC structure (classes by class_index, methods by method
    index, members by per-class (scope, kind) trait sequence, and same-named blocks for
    helper/ANE ABC blocks) yields an exact 1:1 mapping of FFDec renamed symbols
    (`class_N`, `method_N`, `var_N`, `const_N`, `namespace_N`) between reference and local
    builds, completely independent of obfuscator random seeds.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FFDEC_RE = re.compile(r"\b([Cc]lass|method|var|const|package|namespace)_\d+\b")


def _main_block(data: dict) -> dict:
    blocks = data.get("blocks", [])
    if not blocks:
        raise ValueError("symbol map has no ABC blocks")
    return max(blocks, key=lambda b: len(b.get("classes", [])))


def _ffdec_num(name: str) -> int | None:
    if "_" in name:
        prefix, _, tail = name.rpartition("_")
        if prefix in ("class", "method", "var", "const", "package", "namespace") and tail.isdigit():
            return int(tail)
    return None


def _align_unequal_span(ra: list[list], la: list[list]) -> list[tuple[list, list]]:
    """Monotone alignment of two nearly-identical trait spans where a few OS-specific fields differ."""
    n, m = len(ra), len(la)
    if n == 0 or m == 0:
        return []
    # Only run monotone DP when sizes are close (OS-specific delta)
    delta = abs(n - m)
    if delta > 16 or n * m > 200_000:
        return []
    # Cost of matching (i, j): small if FFDec counter delta is within [0..delta+2], else large
    gap_cost = 64
    inf = 10**9
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    bt = [[0] * (m + 1) for _ in range(n + 1)]  # 1=match, 2=skip r, 3=skip l
    for i in range(n + 1):
        dp[i][0] = i * gap_cost
        bt[i][0] = 2
    for j in range(m + 1):
        dp[0][j] = j * gap_cost
        bt[0][j] = 3
    bt[0][0] = 0

    r_nums = [_ffdec_num(x[4]) for x in ra]
    l_nums = [_ffdec_num(x[4]) for x in la]
    for i in range(1, n + 1):
        rn = r_nums[i - 1]
        for j in range(1, m + 1):
            ln = l_nums[j - 1]
            if ra[i - 1][3] == la[j - 1][3]:
                mc = 0
            elif rn is not None and ln is not None:
                diff = abs(rn - ln)
                mc = diff if diff <= delta + 4 else 500
            else:
                mc = 200
            best = dp[i - 1][j - 1] + mc
            op = 1
            if dp[i - 1][j] + gap_cost < best:
                best = dp[i - 1][j] + gap_cost
                op = 2
            if dp[i][j - 1] + gap_cost < best:
                best = dp[i][j - 1] + gap_cost
                op = 3
            dp[i][j] = best
            bt[i][j] = op

    pairs: list[tuple[list, list]] = []
    i, j = n, m
    while i > 0 and j > 0:
        op = bt[i][j]
        if op == 1:
            pairs.append((ra[i - 1], la[j - 1]))
            i -= 1
            j -= 1
        elif op == 2:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def _monotone_anchors(ra: list[list], la: list[list]) -> list[tuple[int, int]]:
    """Return strictly increasing (ri, li) anchor pairs, preferring un-obfuscated names."""
    r_cnt: dict[str, int] = {}
    l_cnt: dict[str, int] = {}
    for m in ra:
        r_cnt[m[3]] = r_cnt.get(m[3], 0) + 1
    for m in la:
        l_cnt[m[3]] = l_cnt.get(m[3], 0) + 1
    l_pos = {m[3]: i for i, m in enumerate(la) if l_cnt[m[3]] == 1}
    same_patch = abs(len(ra) - len(la)) <= 16
    cands: list[tuple[int, int, int]] = []
    for ri, m in enumerate(ra):
        name = m[3]
        if r_cnt[name] != 1 or name not in l_pos:
            continue
        li = l_pos[name]
        is_pub = not name.startswith("_-")
        if is_pub or (same_patch and abs(ri - li) <= 12):
            cands.append((ri, li, 1000 if is_pub else 1))
    if not cands:
        return []
    n = len(cands)
    dp = [c[2] for c in cands]
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if cands[j][1] < cands[i][1] and dp[j] + cands[i][2] > dp[i]:
                dp[i] = dp[j] + cands[i][2]
                prev[i] = j
    best_i = max(range(n), key=lambda i: dp[i])
    out: list[tuple[int, int]] = []
    cur = best_i
    while cur >= 0:
        out.append((cands[cur][0], cands[cur][1]))
        cur = prev[cur]
    out.reverse()
    return out


def _align_member_lists(ref_m: list[list], loc_m: list[list]) -> list[tuple[list, list]]:
    """Align member traits of the same class; anchor by unique names even when lengths match."""
    pairs: list[tuple[list, list]] = []
    keys = []
    for m in ref_m:
        k = (m[0], m[2])
        if k not in keys:
            keys.append(k)
    loc_has_all = {(m[0], m[2]) for m in loc_m}
    if [(m[0], m[2]) for m in ref_m] == [(m[0], m[2]) for m in loc_m]:
        # Fast path only when no shared anchor moved index within any (scope, kind) group.
        any_shifted = False
        for k in keys:
            ra = [m for m in ref_m if (m[0], m[2]) == k]
            la = [m for m in loc_m if (m[0], m[2]) == k]
            if any(ri != li for ri, li in _monotone_anchors(ra, la)):
                any_shifted = True
                break
        if not any_shifted:
            return list(zip(ref_m, loc_m))

    for k in keys:
        if k not in loc_has_all:
            continue
        ra = [m for m in ref_m if (m[0], m[2]) == k]
        la = [m for m in loc_m if (m[0], m[2]) == k]
        matched_anchors = _monotone_anchors(ra, la)
        if not matched_anchors and len(ra) == len(la):
            pairs.extend(zip(ra, la))
            continue
        prev_r, prev_l = 0, 0
        for ri, li in matched_anchors + [(len(ra), len(la))]:
            r_span = ra[prev_r:ri]
            l_span = la[prev_l:li]
            if len(r_span) == len(l_span):
                pairs.extend(zip(r_span, l_span))
            else:
                pairs.extend(_align_unequal_span(r_span, l_span))
            if ri < len(ra) and li < len(la):
                pairs.append((ra[ri], la[li]))
            prev_r, prev_l = ri + 1, li + 1
    return pairs


def build_structural_map(ref_sym: Path, local_sym: Path) -> tuple[dict[str, str], dict[str, str], dict[tuple[str, str], str]]:
    """Structurally align ref_sym -> local_sym across obfuscator seeds.

    Returns:
      - ref_to_local_ren: {ref_renamed_leaf: local_renamed_leaf}
      - ref_to_local_orig: {ref_orig_leaf: local_orig_leaf}
      - ref_cls_mem_to_local: {(ref_cls_ren, ref_mem_ren): local_mem_ren}
    """
    ref_data = json.loads(ref_sym.read_text(encoding="utf-8"))
    loc_data = json.loads(local_sym.read_text(encoding="utf-8"))

    rb = _main_block(ref_data)
    lb = _main_block(loc_data)

    r_classes = sorted(rb.get("classes", []), key=lambda c: c[0])
    l_classes = sorted(lb.get("classes", []), key=lambda c: c[0])
    if len(r_classes) != len(l_classes):
        raise ValueError(
            f"Main ABC block class count differs: ref={len(r_classes)} vs local={len(l_classes)} "
            f"(different game patch?)"
        )

    ref_to_local_ren: dict[str, str] = {}
    ref_to_local_orig: dict[str, str] = {}
    ref_cls_mem_to_local: dict[tuple[str, str], str] = {}

    r_cls_by_idx: dict[int, list] = {}
    l_cls_by_idx: dict[int, list] = {}
    for rc, lc in zip(r_classes, l_classes):
        r_cls_by_idx[rc[0]] = rc
        l_cls_by_idx[lc[0]] = lc
        ref_to_local_ren[rc[2]] = lc[2]
        ref_to_local_orig[rc[1]] = lc[1]

    # Align per-class members
    r_mem_by_owner: dict[int, list[list]] = {}
    l_mem_by_owner: dict[int, list[list]] = {}
    for m in rb.get("members", []):
        r_mem_by_owner.setdefault(m[1], []).append(m)
    for m in lb.get("members", []):
        l_mem_by_owner.setdefault(m[1], []).append(m)

    for rc, lc in zip(r_classes, l_classes):
        for rm, lm in _align_member_lists(r_mem_by_owner.get(rc[0], []), l_mem_by_owner.get(lc[0], [])):
            ref_cls_mem_to_local[(rc[2], rm[4])] = lm[4]
            ref_to_local_ren.setdefault(rm[4], lm[4])
            ref_to_local_orig.setdefault(rm[3], lm[3])

    # Align methods (100% deterministic method-table order on same-patch builds)
    r_methods = rb.get("methods", [])
    l_methods = lb.get("methods", [])
    if len(r_methods) == len(l_methods):
        for rm, lm in zip(r_methods, l_methods):
            if (rm[1], rm[2], rm[3]) == (lm[1], lm[2], lm[3]):
                if rm[5] and lm[5]:
                    ref_to_local_ren.setdefault(rm[5], lm[5])
                if rm[4] and lm[4]:
                    ref_to_local_orig.setdefault(rm[4], lm[4])

    # Align namespaces if counts match
    r_ns = rb.get("namespaces", [])
    l_ns = lb.get("namespaces", [])
    if len(r_ns) == len(l_ns):
        for rn, ln in zip(r_ns, l_ns):
            if rn[2] and ln[2]:
                ref_to_local_ren.setdefault(rn[2], ln[2])
            if rn[1] and ln[1]:
                ref_to_local_orig.setdefault(rn[1], ln[1])

    # Also carry any matching non-main blocks (ANE wrapper blocks) by identical class name
    l_non_main_by_cls: dict[str, dict] = {}
    for b in loc_data.get("blocks", []):
        if b is lb:
            continue
        for c in b.get("classes", []):
            l_non_main_by_cls[c[1]] = b
    for b in ref_data.get("blocks", []):
        if b is rb:
            continue
        for c in b.get("classes", []):
            lb2 = l_non_main_by_cls.get(c[1])
            if lb2 is None:
                continue
            for rc, lc in zip(b.get("classes", []), lb2.get("classes", [])):
                ref_to_local_ren.setdefault(rc[2], lc[2])
            for rm, lm in _align_member_lists(b.get("members", []), lb2.get("members", [])):
                ref_to_local_ren.setdefault(rm[4], lm[4])

    return ref_to_local_ren, ref_to_local_orig, ref_cls_mem_to_local


def build_ref_to_local(ref_sym: Path, local_sym: Path) -> dict[str, str]:
    ref_to_local_ren, _, _ = build_structural_map(ref_sym, local_sym)
    return ref_to_local_ren


def translate_ffdec_token(token: str, ref_to_local: dict[str, str]) -> str:
    if token.startswith("Class_"):
        mapped = ref_to_local.get("c" + token[1:])
        if mapped:
            return "C" + mapped[1:] if mapped.startswith("class_") else mapped
        return token
    return ref_to_local.get(token, token)


def translate_ffdec_text(text: str, ref_to_local: dict[str, str]) -> str:
    return FFDEC_RE.sub(lambda m: translate_ffdec_token(m.group(0), ref_to_local), text)


def _load_local_originals(local_sym_path: Path) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """Return (local_cls_ren->orig, (local_cls_ren, local_mem_ren)->orig)."""
    data = json.loads(local_sym_path.read_text(encoding="utf-8"))
    cls_orig: dict[str, str] = {}
    mem_orig: dict[tuple[str, str], str] = {}
    for b in data.get("blocks", []):
        by_idx = {}
        for c in b.get("classes", []):
            by_idx[c[0]] = c[2]
            cls_orig[c[2]] = c[1]
        for m in b.get("members", []):
            owner = by_idx.get(m[1])
            if owner is not None:
                mem_orig[(owner, m[4])] = m[3]
    return cls_orig, mem_orig


_ENGINE_TEXT: list[str] = []


def _engine_text() -> str:
    if not _ENGINE_TEXT:
        eng = Path(__file__).resolve().parent.parent / "engine"
        _ENGINE_TEXT.append("\n".join(
            p.read_text(encoding="utf-8", errors="ignore")
            for pat in ("tools/nc_layer.py", "official/runtime/**/*.hx", "symbols/*.recovered.json")
            for p in eng.glob(pat)
        ))
    return _ENGINE_TEXT[0]


def bridge_aliases(
    ref_sym_path: Path,
    ref_aliases_path: Path,
    local_sym_path: Path,
    local_version: str,
    local_swf_strings: set[str] | None = None,
) -> tuple[dict, int, int]:
    """Translate ref aliases onto local SWF's FFDec renamed names via structural ABC alignment."""
    ref_data = json.loads(ref_aliases_path.read_text(encoding="utf-8"))
    ref_to_local_ren, _, ref_cls_mem_to_local = build_structural_map(ref_sym_path, local_sym_path)
    loc_cls_orig, loc_mem_orig = _load_local_originals(local_sym_path)

    bridged: list[dict] = []
    used_renamed: set[str] = set()
    used_aliases: set[str] = set()
    skipped = 0

    for entry in ref_data.get("aliases", []):
        ref_renamed = entry.get("renamed", "")
        alias = entry.get("alias", "")
        if not ref_renamed or not alias:
            skipped += 1
            continue
        if local_swf_strings is not None and alias in local_swf_strings:
            skipped += 1
            continue

        if "." in ref_renamed:
            ref_cls, ref_mem = ref_renamed.split(".", 1)
            loc_cls = ref_to_local_ren.get(ref_cls)
            # renamed leaves are global per original identifier, so prefer the global map (matches how ref_to_local translates tokens)
            loc_mem = ref_to_local_ren.get(ref_mem) or ref_cls_mem_to_local.get((ref_cls, ref_mem))
            if not loc_cls or not loc_mem:
                skipped += 1
                continue
            if not re.match(r"(var|method)_\d+$", loc_mem) and alias not in _engine_text():
                skipped += 1  # readable name nothing in engine/ refers to by alias; renaming it misses interfaces
                continue
            local_renamed = f"{loc_cls}.{loc_mem}"
            leaf = loc_mem
            cls_o = loc_cls_orig.get(loc_cls, loc_cls)
            mem_o = loc_mem_orig.get((loc_cls, loc_mem), loc_mem)
            local_original = f"{cls_o}.{mem_o}"
        else:
            loc_cls = ref_to_local_ren.get(ref_renamed)
            if not loc_cls:
                skipped += 1
                continue
            local_renamed = loc_cls
            leaf = loc_cls
            local_original = loc_cls_orig.get(loc_cls, loc_cls)

        if leaf in used_renamed or alias in used_aliases:
            skipped += 1
            continue
        used_renamed.add(leaf)
        used_aliases.add(alias)

        new_entry = dict(entry)
        new_entry["renamed"] = local_renamed
        new_entry["original"] = local_original
        bridged.append(new_entry)

    out = {
        "schema_version": ref_data.get("schema_version", 1),
        "game_version": local_version,
        "aliases": bridged,
    }
    return out, len(bridged), skipped


def bridge_version_names(
    ref_vnames_path: Path,
    ref_to_local: dict[str, str],
    local_version: str,
) -> tuple[dict, int, int]:
    """Chain 10.11 -> ref -> local renamed names for port_version_build.py."""
    data = json.loads(ref_vnames_path.read_text(encoding="utf-8"))
    carried: dict[str, str] = {}
    missing: dict[str, str] = dict(data.get("missing", {}))
    mapped_count = 0
    dropped_count = 0

    for old_name, ref_name in data.get("carried", {}).items():
        if FFDEC_RE.fullmatch(ref_name):
            local_name = translate_ffdec_token(ref_name, ref_to_local)
            if ref_name in ref_to_local or (ref_name.startswith("Class_") and ("c" + ref_name[1:]) in ref_to_local):
                carried[old_name] = local_name
                mapped_count += 1
            else:
                missing[old_name] = f"{ref_name} absent from {local_version}"
                dropped_count += 1
        else:
            carried[old_name] = ref_name
            mapped_count += 1

    out = {
        "from": data.get("from", "10.11"),
        "to": local_version,
        "carried": carried,
        "missing": missing,
    }
    return out, mapped_count, dropped_count


def bridge_recovered_edits(
    ref_recovered_path: Path,
    ref_to_local: dict[str, str],
    local_aliases_data: dict,
) -> dict:
    """Re-key recovered method edits onto local FFDec/aliased class & method names."""
    ref_edits = json.loads(ref_recovered_path.read_text(encoding="utf-8"))
    alias_by_leaf = {e["renamed"].split(".")[-1]: e["alias"] for e in local_aliases_data.get("aliases", [])}

    def map_sym(name: str) -> str:
        if FFDEC_RE.fullmatch(name):
            local = translate_ffdec_token(name, ref_to_local)
            return alias_by_leaf.get(local, local)
        return name

    def map_line(text: str) -> str:
        return FFDEC_RE.sub(
            lambda m: alias_by_leaf.get(
                translate_ffdec_token(m.group(0), ref_to_local),
                translate_ffdec_token(m.group(0), ref_to_local),
            ),
            text,
        )

    out: dict = {}
    for _fname, edit in ref_edits.items():
        new_cls = map_sym(edit["class"])
        new_method = map_sym(edit["method"])
        new_lines = [map_line(item) if isinstance(item, str) else item for item in edit["lines"]]
        new_edit = dict(edit)
        new_edit["class"] = new_cls
        new_edit["method"] = new_method
        new_edit["lines"] = new_lines
        out[f"{new_cls}.{new_method}.as"] = new_edit
    return out
