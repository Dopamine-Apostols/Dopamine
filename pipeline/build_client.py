"""End-to-end cross-platform DopamineBH native client builder.

Converts the user's own legal BrawlhallaAir.swf locally on their machine into:
  1. Decompiled & aliased AS3 (FFDec + symbol bridge for macOS/Linux/Windows builds)
  2. Native Haxe sources (AS3 -> Haxe converter + OpenFL Flash API metadata)
  3. Heaps 2.1.0 Flash stand-ins + DopamineBH high-performance engine overlay
  4. HL/C AOT C output (--hl build/client/c/main.c)
  5. Optimizing-compiler native binary (clang -O3 -arch arm64 / native arch) linked
     against patched HashLink 1.15 (parallel GC + QoS) and DopamineBH native C runtime
     (precision frame pacer, FRE ABI shim, async Wwise audio helper, fast UDP ringbuffer).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import hashlink_patch, paths, platforms, symbol_bridge, toolchain

REF_VERSION = "11.02.96325"
TOTAL_STEPS = 8


class BuildError(Exception):
    pass


def step(n: int, msg: str) -> None:
    print(f"step {n}/{TOTAL_STEPS}: {msg}", flush=True)


def run_cmd(cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None, log: Path | None = None) -> None:
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ if env is None else env)
    child_env.setdefault("PYTHONUTF8", "1")
    child_env.setdefault("PYTHONIOENCODING", "utf-8:replace")
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tail: list[str] = []
    f = log.open("a", encoding="utf-8", errors="replace") if log else None
    try:
        if f:
            f.write(f"\n--- {time.strftime('%H:%M:%S')} {' '.join(cmd)}\n")
        assert proc.stdout is not None
        for line in proc.stdout:
            if f:
                f.write(line)
            s = line.rstrip("\r\n")
            tail.append(s)
            if len(tail) > 40:
                tail.pop(0)
            print("  | " + s[:240], flush=True)
        code = proc.wait()
    finally:
        if f:
            f.close()
    if code != 0:
        raise BuildError(f"Command failed (exit {code}): {' '.join(cmd[:4])}\n" + "\n".join(tail[-25:]))


def _is_reparse_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    is_junc = getattr(p, "is_junction", None)
    if is_junc is not None:
        try:
            return bool(is_junc())
        except OSError:
            return False
    return False


def _symlink_force(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    elif _is_reparse_link(link):
        link.rmdir()
    elif link.exists():
        if link.is_file():
            link.unlink()
        else:
            shutil.rmtree(link)
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        if platform.system() != "Windows":
            raise
        if target.is_dir():
            link_str = str(link).replace("/", "\\")
            target_str = str(target.resolve()).replace("/", "\\")
            env = os.environ.copy()
            env["DOPAMINE_DST"] = link_str
            env["DOPAMINE_SRC"] = target_str
            try:
                res = subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        "New-Item -ItemType Junction -Path $env:DOPAMINE_DST -Target $env:DOPAMINE_SRC | Out-Null",
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            except OSError:
                res = None
            if res is None or res.returncode != 0:
                shutil.copytree(target, link)
        else:
            shutil.copy2(target, link)


def build_native_helpers(out_dir: Path, plat: platforms.PlatformBackend | None = None) -> dict[str, Path]:
    """Compile platform-specific FRE shim and out-of-process Wwise audio helper."""
    backend = plat or platforms.current()
    return backend.build_native_helpers(out_dir, ROOT / "native", run_cmd, out_dir)


def ensure_hashlink_libs() -> tuple[Path, Path, Path]:
    """Return (hl_patched_src_dir, libhl.a, libhl_libs.a)."""
    plat = platforms.current()
    hl_src = toolchain.tools_dir() / "hashlink-src"
    if not (hl_src / "src" / "hl.h").is_file():
        print("  | .tools/hashlink-src missing; bootstrapping portable toolchain automatically...", flush=True)
        toolchain.ensure_toolchain()
    out = paths.build_root(ROOT) / f"hashlink-{plat.arch_tag}"
    libhl = out / "libhl.a"
    libhl_libs = out / "libhl_libs.a"
    patched = out / "hl-src-patched"
    hashlink_patch.build_native_hl_static(hl_src, out)
    return patched, libhl, libhl_libs


def _tool_env_vars(work: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    engine_root = str(ROOT / "engine")
    existing_pp = os.environ.get("PYTHONPATH", "")
    pp = engine_root + (os.pathsep + existing_pp if existing_pp else "")
    vars_ = {
        "BH_PORT_ROOT": str(work),
        "BH_PORT_SOURCE_ROOT": engine_root,
        "PYTHONPATH": pp,
        "PYTHONUTF8": "1",
    }
    if extra:
        vars_.update(extra)
    return vars_


def stage_work_tree(work: Path, info: paths.InstallInfo) -> str:
    """Create isolated local work tree for symbols, SWF, and build outputs (running engine/tools & engine/port directly)."""
    work.mkdir(parents=True, exist_ok=True)
    ver = info.game_version
    if ver == "unknown":
        ver = "11.01.local"

    _symlink_force(work / ".tools", toolchain.tools_dir())

    # Copy only the required 10.11 baseline and REF_VERSION symbol tables into work/client/symbols
    sym_src = ROOT / "engine" / "symbols"
    sym_dst = work / "client" / "symbols"
    sym_dst.mkdir(parents=True, exist_ok=True)
    for name in (
        "10.11.json",
        "10.11.aliases.json",
        f"{REF_VERSION}.json",
        f"{REF_VERSION}.aliases.json",
    ):
        src = sym_src / name
        if src.exists():
            shutil.copy2(src, sym_dst / name)

    # Copy 10.11 -> REF_VERSION version-name map if present
    vnames_dir = work / "build" / "version-names"
    vnames_dir.mkdir(parents=True, exist_ok=True)
    ref_vnames = sym_src / f"10.11_to_{REF_VERSION}.json"
    if ref_vnames.exists():
        shutil.copy2(ref_vnames, vnames_dir / ref_vnames.name)

    # Copy user's BrawlhallaAir.swf into work/versions/<ver>/BrawlhallaAir.swf (gitignored build/work/)
    ver_dir = work / "versions" / ver
    ver_dir.mkdir(parents=True, exist_ok=True)
    swf_dst = ver_dir / "BrawlhallaAir.swf"
    if not swf_dst.exists() or swf_dst.stat().st_size != info.swf_size or paths.sha256_file(swf_dst) != info.swf_sha256:
        shutil.copy2(info.swf_path, swf_dst)

    return ver


def decompile_and_bridge(work: Path, ver: str, log: Path) -> dict[str, str]:
    """Run FFDec, bridge symbols onto REF_VERSION if needed, apply aliases + fixups + recovered edits."""
    java = str(toolchain.java_bin())
    ffdec = str(toolchain.ffdec_jar())
    engine_root = ROOT / "engine"
    tools_dir = engine_root / "tools"
    env = dict(os.environ, **_tool_env_vars(work, {"DOPAMINE_JAVA": java, "FFDEC_JAR": ffdec}))

    # Pass 1: FFDec rename + export + build local symbol map (without fixups yet so we can bridge aliases)
    run_cmd(
        [sys.executable, "-u", str(tools_dir / "export_as3.py"),
         "--version", ver, "--ffdec", ffdec, "--no-fixups", "--update-map"],
        cwd=work, env=env, log=log,
    )

    sym_dir = work / "client" / "symbols"
    local_sym = sym_dir / f"{ver}.json"
    ref_sym = ROOT / "engine" / "symbols" / f"{REF_VERSION}.json"
    ref_aliases = ROOT / "engine" / "symbols" / f"{REF_VERSION}.aliases.json"
    ref_vnames = ROOT / "engine" / "symbols" / f"10.11_to_{REF_VERSION}.json"
    ref_recovered = ROOT / "engine" / "symbols" / f"{REF_VERSION}.recovered.json"

    ref_to_local: dict[str, str] = {}
    local_aliases_path = sym_dir / f"{ver}.aliases.json"
    local_vnames_path = work / "build" / "version-names" / f"10.11_to_{ver}.json"
    local_recovered_path = work / "build" / f"recovered-{ver}.json"

    def _input_sha(p: Path) -> str:
        try:
            return str(json.loads(p.read_text(encoding="utf-8")).get("input_sha256", ""))
        except Exception:
            return ""

    ref_sha = _input_sha(ref_sym)
    if ver == REF_VERSION and ref_sha and _input_sha(local_sym) == ref_sha:
        shutil.copy2(ref_recovered, local_recovered_path)
    else:
        # Join through original obfuscated identifiers
        if str(engine_root) not in sys.path:
            sys.path.insert(0, str(engine_root))
        from tools import symbol_evidence  # type: ignore

        renamed_swf = work / "build" / "as3" / ver / "ffdec" / "renamed.swf"
        swf_strings = symbol_evidence.swf_strings(renamed_swf)
        ref_to_local = symbol_bridge.build_ref_to_local(ref_sym, local_sym)

        aliases_data, n_ok, n_skip = symbol_bridge.bridge_aliases(ref_sym, ref_aliases, local_sym, ver, swf_strings)
        local_aliases_path.write_text(json.dumps(aliases_data, indent=1) + "\n", encoding="utf-8")

        vnames_data, n_map, n_drop = symbol_bridge.bridge_version_names(ref_vnames, ref_to_local, ver)
        local_vnames_path.write_text(json.dumps(vnames_data, indent=0, sort_keys=True) + "\n", encoding="utf-8")

        rec_data = symbol_bridge.bridge_recovered_edits(ref_recovered, ref_to_local, aliases_data)
        local_recovered_path.write_text(json.dumps(rec_data, indent=1) + "\n", encoding="utf-8")

        print(
            f"  | symbol bridge {REF_VERSION} -> {ver}: {len(ref_to_local)} symbols, "
            f"{n_ok} aliases ({n_skip} skipped), {n_map} version names ({n_drop} dropped), "
            f"{len(rec_data)} recovered edits",
            flush=True,
        )

    # Pass 2: Apply aliases + as3_fixups (cached FFDec output is reused automatically!)
    run_cmd(
        [sys.executable, "-u", str(tools_dir / "export_as3.py"),
         "--version", ver, "--ffdec", ffdec],
        cwd=work, env=env, log=log,
    )

    # Apply recovered method edits
    export_aliased = work / "build" / "as3" / ver / "ffdec" / "export-aliased" / "scripts"
    recovered_out = work / "src" / "as3-recovered" / ver
    if recovered_out.exists():
        shutil.rmtree(recovered_out)
    run_cmd(
        [sys.executable, "-u", str(tools_dir / "recovered_edits.py"),
         "apply", "--edits", str(local_recovered_path),
         "--ffdec", str(export_aliased), "--out", str(recovered_out)],
        cwd=work, env=env, log=log,
    )
    return ref_to_local


def convert_to_haxe_and_heaps(work: Path, ver: str, log: Path, *, force: bool = False) -> tuple[Path, Path, Path, Path]:
    """Convert AS3 -> Haxe and generate Heaps 2.1.0 Flash stand-ins & patched Heaps libs."""
    raw_game = work / "build" / "official-game"
    openfl_engine = work / "build" / "official-openfl"
    tools_dir = ROOT / "engine" / "tools"
    henv = toolchain.haxe_env(_tool_env_vars(work, {"BH_PORT_HEAPS_DRIVER": platforms.current().heaps_driver}))

    aliases_file = work / "client" / "symbols" / f"{ver}.aliases.json"
    converter_files = [p for p in [tools_dir / "as3_to_haxe.py", *sorted((tools_dir / "as3_to_haxe_passes").glob("*.py"))] if p.is_file()]
    if converter_files:
        conv_digest = hashlib.sha256()
        for cf in converter_files:
            conv_digest.update(cf.relative_to(tools_dir).as_posix().encode("utf-8"))
            conv_digest.update(b"\0")
            conv_digest.update(cf.read_bytes())
        converter_hash = conv_digest.hexdigest()
    else:
        converter_hash = "none"
    aliases_key = (
        (paths.sha256_file(aliases_file) if aliases_file.exists() else "none")
        + ":"
        + converter_hash
    )
    stamp_file = raw_game / ".dopamine-aliases.sha256"
    cache_ok = (
        not force
        and (raw_game / "bh-raw-game.txt").exists()
        and (openfl_engine / "runtime").is_dir()
        and stamp_file.exists()
        and stamp_file.read_text(encoding="utf-8").strip() == aliases_key
    )

    if not cache_ok:
        shutil.rmtree(raw_game, ignore_errors=True)
        shutil.rmtree(openfl_engine, ignore_errors=True)
        # Convert AS3 -> Haxe raw game + OpenFL runtime/lib-patches
        run_cmd(
            [
                sys.executable, "-u", str(tools_dir / "port_version_build.py"),
                "run", "--version", ver, "--",
                "port_raw_export.py",
                "--out", str(raw_game),
                "--openfl-engine", str(openfl_engine),
                "--openfl-only", "--no-build", "--convert", "--game-only",
            ],
            cwd=work, env=henv, log=log,
        )
        stamp_file.write_text(aliases_key + "\n", encoding="utf-8")
    else:
        print(f"  | Reusing cached Haxe conversion in {raw_game} (pass --force to reconvert)", flush=True)
        # Sync from version-translated staged port/runtime (NOT raw 10.11 engine/port/runtime!)
        run_cmd(
            [sys.executable, "-u", str(tools_dir / "port_version_build.py"), "stage", "--version", ver],
            cwd=work, env=henv, log=log,
        )
        stages = sorted(
            (p for p in (work / "build" / "version-tools" / ver).iterdir() if p.is_dir() and (p / "STAGE.json").exists()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        staged_rt_root = (stages[0] / "port" / "runtime") if stages else (ROOT / "engine" / "port" / "runtime")
        for rt_sub in (staged_rt_root / "haxe", staged_rt_root / "haxe-hl"):
            if rt_sub.is_dir():
                for p in rt_sub.rglob("*.hx"):
                    dst = openfl_engine / "runtime" / p.relative_to(rt_sub)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, dst)
        any_rt = next((openfl_engine / "runtime").rglob("*.hx"), None)
        if any_rt is not None:
            os.utime(any_rt, None)

    # Write minimal OpenFL build.hxml into openfl_engine so port_heaps_stubs.py dump can extract Flash XML types
    openfl_src = toolchain.haxelib_dir("openfl") / "src"
    lime_src = toolchain.haxelib_dir("lime") / "src"
    game_src = (raw_game / "src").resolve()
    include_macro = f"include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{game_src.as_posix()}', 'runtime'])"
    (openfl_engine / "build.hxml").write_text(
        "\n".join([
            "--cwd .",
            f"--class-path {game_src.as_posix()}",
            "--class-path runtime",
            f"--class-path {openfl_src.as_posix()}",
            f"--class-path {lime_src.as_posix()}",
            "--class-path lib-patches",
            "-D openfl=9.5.2",
            "-D lime=8.3.2",
            "--macro lime._internal.macros.DefineMacro.run()",
            "--macro openfl.utils._internal.ExtraParamsMacro.include()",
            "--macro allowPackage('flash')",
            f"--macro {include_macro}",
            "--main port.runtime.NativeMain",
            "--hl bin/game.hl",
        ]) + "\n",
        encoding="utf-8",
    )
    # Symlink openfl_engine/lib/openfl so port_heaps_stubs.py finds OPENFL_SRC = ENGINE / "lib" / "openfl" / "src"
    _symlink_force(openfl_engine / "lib" / "openfl", toolchain.haxelib_dir("openfl"))

    # Run port_heaps_stubs.py dump + stubs (--stage-only) via port_version_build so 10.11 names are version-translated!
    heaps_out = work / "build" / f"port-heaps-{ver}" / "e1"
    if force or not (heaps_out / "types.xml").exists():
        run_cmd(
            [
                sys.executable, "-u", str(tools_dir / "port_version_build.py"),
                "run", "--version", ver, "--",
                "port_heaps_stubs.py", "--game", str(game_src), "--openfl-engine", str(openfl_engine.resolve()), "dump",
            ],
            cwd=work, env=henv, log=log,
        )
    run_cmd(
        [
            sys.executable, "-u", str(tools_dir / "port_version_build.py"),
            "run", "--version", ver, "--",
            "port_heaps_stubs.py", "--stage-only", "--game", str(game_src), "--openfl-engine", str(openfl_engine.resolve()), "stubs",
        ],
        cwd=work, env=henv, log=log,
    )

    return game_src, heaps_out / "stubs", heaps_out / "runtime", heaps_out / "heaps-patched"


def _patch_text(text: str, old: str, new: str, where: str, *, optional: bool = False) -> str:
    n = text.count(old)
    if n == 1:
        return text.replace(old, new)
    if optional:
        print(f"  | note: optional patch skipped in {where} (matched {n} times): {old.strip()[:70]}", flush=True)
        return text
    raise BuildError(f"anchor matched {n} times in {where}: {old.strip()[:80]}")


def assemble_official_overlay(
    work: Path,
    game_src: Path,
    stubs_dir: Path,
    runtime_dir: Path,
    ref_to_local: dict[str, str],
) -> Path:
    """Apply DopamineBH official runtime & engine/game patches into an overlay classpath."""
    overlay = work / "build" / "dopamine-overlay"
    shutil.rmtree(overlay, ignore_errors=True)
    overlay.mkdir(parents=True, exist_ok=True)

    # 1. Copy DopamineBH official runtime (DopaminePerf, DopaminePacer, NcWindow, NativeAne, NcSaves, bh/* features)
    off_runtime = ROOT / "engine" / "official" / "runtime"
    for p in sorted(off_runtime.rglob("*.hx")):
        rel = p.relative_to(off_runtime)
        dst = overlay / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if ref_to_local and rel.parts[0] == "bh":
            text = p.read_text(encoding="utf-8")
            dst.write_text(symbol_bridge.translate_ffdec_text(text, ref_to_local), encoding="utf-8")
        else:
            shutil.copy2(p, dst)

    # 2. Apply ENGINE_PATCHES from engine/tools/nc_layer.py
    sys.path.insert(0, str(ROOT / "engine" / "tools"))
    import nc_layer  # type: ignore

    for rel, old, new in nc_layer.ENGINE_PATCHES:
        target = overlay / rel
        source = target if target.exists() else stubs_dir / rel
        if not source.exists():
            source = runtime_dir / rel
        if not source.exists():
            raise BuildError(f"engine patch source missing: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_patch_text(source.read_text(encoding="utf-8"), old, new, rel), encoding="utf-8")

    # 3. Apply GAME_PATCHES (translating any REF_VERSION FFDec IDs onto local version via ref_to_local)
    game_patches: dict[str, list[tuple[str, str]]] = {}
    for rel, old, new in nc_layer.GAME_PATCHES:
        if ref_to_local:
            stem = Path(rel).stem
            mapped_stem = symbol_bridge.translate_ffdec_token(stem, ref_to_local)
            rel = Path(rel).with_name(mapped_stem + Path(rel).suffix).as_posix()
            old = symbol_bridge.translate_ffdec_text(old, ref_to_local)
            new = symbol_bridge.translate_ffdec_text(new, ref_to_local)
        game_patches.setdefault(rel, []).append((old, new))

    logged = 0
    for path in sorted(game_src.rglob("*.hx")):
        rel = path.relative_to(game_src).as_posix()
        text = path.read_text(encoding="utf-8")
        changed = text
        for old, new in game_patches.pop(rel, []):
            if rel == "HttpCall.hx" and changed.count(old) != 1:
                m = re.search(r"\b(var_\d+)\((var_\d+)\.data,(var_\d+)\);", changed)
                if m:
                    old = m.group(0)
                    new = f"{m.group(1)}(port.runtime.AirCoerce.forCallee({m.group(1)}, 0, {m.group(2)}.data),{m.group(3)});"
            changed = _patch_text(changed, old, new, f"game {rel}", optional=(rel.startswith("Class_")))
        changed, count = nc_layer.log_lines(changed)
        logged += count
        changed = nc_layer.patch_csv_scanner(changed)
        changed = nc_layer.patch_anm_spill(rel, changed)
        changed = nc_layer.patch_sound_unload_delay(rel, changed)
        changed = nc_layer.patch_match_precacher_batch(changed)
        if changed != text:
            target = overlay / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(changed, encoding="utf-8")

    if game_patches:
        missing_required = sorted(k for k in game_patches if not k.startswith("Class_"))
        missing_optional = sorted(k for k in game_patches if k.startswith("Class_"))
        if missing_optional:
            print(f"  | note: skipped non-matching optional game patches: {missing_optional}", flush=True)
        if missing_required:
            raise BuildError(f"Required GAME_PATCHES target files missing from game_src: {missing_required}")

    if "dopamine_metal" in platforms.current().hxml_extra_defines():
        _apply_metal_lib_overlays(overlay)
    print(f"  | overlay ready at {overlay} ({logged} checksum log hooks)", flush=True)
    return overlay


def _apply_metal_lib_overlays(overlay: Path) -> None:
    """Patch Heaps Engine/Window and hlsdl Window in overlay_dir for runtime Metal selection on macOS."""
    heaps_dir = toolchain.haxelib_dir("heaps")
    hlsdl_dir = toolchain.haxelib_dir("hlsdl")

    # 1. h3d/Engine.hx: instantiate h3d.impl.MetalDriver when hxd.Window.USE_METAL is true
    eng_src = (heaps_dir / "h3d" / "Engine.hx").read_text(encoding="utf-8").replace("\r\n", "\n")
    eng_patched = _patch_text(
        eng_src,
        "\t\t#if js\n\t\tdriver = js.Browser.supported ? new h3d.impl.GlDriver(antiAlias) : new h3d.impl.NullDriver();\n"
        "\t\t#else\n\t\tdriver = new h3d.impl.GlDriver(antiAlias);\n\t\t#end\n",
        "\t\t#if (hlsdl && dopamine_metal)\n\t\tif( hxd.Window.USE_METAL )\n\t\t\tdriver = new h3d.impl.MetalDriver(antiAlias);\n\t\telse\n\t\t#end\n"
        "\t\t#if js\n\t\tdriver = js.Browser.supported ? new h3d.impl.GlDriver(antiAlias) : new h3d.impl.NullDriver();\n"
        "\t\t#else\n\t\tdriver = new h3d.impl.GlDriver(antiAlias);\n\t\t#end\n",
        "h3d/Engine.hx",
    )
    (overlay / "h3d").mkdir(parents=True, exist_ok=True)
    (overlay / "h3d" / "Engine.hx").write_text(eng_patched, encoding="utf-8", newline="\n")

    # 2. hxd/Window.hl.hx: add USE_METAL flag and pass SDL_WINDOW_METAL when enabled
    win_src = (heaps_dir / "hxd" / "Window.hl.hx").read_text(encoding="utf-8").replace("\r\n", "\n")
    win_patched = _patch_text(
        win_src,
        "\t#if heaps_vulkan\n\tpublic static var USE_VULKAN = false;\n\t#end\n",
        "\t#if heaps_vulkan\n\tpublic static var USE_VULKAN = false;\n\t#end\n"
        "\t#if dopamine_metal\n\tpublic static var USE_METAL = false;\n\t#end\n",
        "hxd/Window.hl.hx",
    )
    win_patched = _patch_text(
        win_patched,
        "\t\t#if heaps_vulkan\n\t\tif( USE_VULKAN ) sdlFlags |= sdl.Window.SDL_WINDOW_VULKAN;\n\t\t#end\n",
        "\t\t#if heaps_vulkan\n\t\tif( USE_VULKAN ) sdlFlags |= sdl.Window.SDL_WINDOW_VULKAN;\n\t\t#end\n"
        "\t\t#if dopamine_metal\n\t\tif( USE_METAL ) sdlFlags |= sdl.Window.SDL_WINDOW_METAL;\n\t\t#end\n",
        "hxd/Window.hl.hx",
    )
    (overlay / "hxd").mkdir(parents=True, exist_ok=True)
    (overlay / "hxd" / "Window.hl.hx").write_text(win_patched, encoding="utf-8", newline="\n")

    # 3. sdl/Window.hx: skip OpenGL context creation/swap/vsync when SDL_WINDOW_METAL is set
    sdl_win_src = (hlsdl_dir / "sdl" / "Window.hx").read_text(encoding="utf-8").replace("\r\n", "\n")
    sdl_patched = _patch_text(
        sdl_win_src,
        "\tvar win : WinPtr;\n\tvar glctx : GLContext;\n",
        "\tvar win : WinPtr;\n\tvar glctx : GLContext;\n\tvar isMetal : Bool = false;\n",
        "sdl/Window.hx",
    )
    sdl_patched = _patch_text(
        sdl_patched,
        "\t\twhile( true ) {\n"
        "\t\t\twin = winCreateEx(x, y, width, height, sdlFlags);\n"
        "\t\t\tif( win == null ) throw \"Failed to create window\";\n"
        "\t\t\tglctx = winGetGLContext(win);\n"
        "\t\t\tif( glctx == null || !GL.init() || !testGL() ) {\n"
        "\t\t\t\tdestroy();\n"
        "\t\t\t\tif( Sdl.onGlContextRetry() ) continue;\n"
        "\t\t\t\tSdl.onGlContextError();\n"
        "\t\t\t}\n"
        "\t\t\tbreak;\n"
        "\t\t}\n",
        "\t\t#if dopamine_metal\n"
        "\t\tisMetal = (sdlFlags & SDL_WINDOW_METAL) != 0;\n"
        "\t\t#end\n"
        "\t\twhile( true ) {\n"
        "\t\t\twin = winCreateEx(x, y, width, height, sdlFlags);\n"
        "\t\t\tif( win == null ) throw \"Failed to create window\";\n"
        "\t\t\tif( !isMetal ) {\n"
        "\t\t\t\tglctx = winGetGLContext(win);\n"
        "\t\t\t\tif( glctx == null || !GL.init() || !testGL() ) {\n"
        "\t\t\t\t\tdestroy();\n"
        "\t\t\t\t\tif( Sdl.onGlContextRetry() ) continue;\n"
        "\t\t\t\t\tSdl.onGlContextError();\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t\tbreak;\n"
        "\t\t}\n",
        "sdl/Window.hx",
    )
    sdl_patched = _patch_text(
        sdl_patched,
        "\tfunction set_vsync(v) {\n\t\tif( vsync == v ) return v;\n\t\tsetVsync(v);\n\t\treturn vsync = v;\n\t}\n",
        "\tfunction set_vsync(v) {\n\t\tif( vsync == v ) return v;\n"
        "\t\t#if dopamine_metal\n\t\tif( isMetal ) h3d.impl.MetalDriver.setVsyncNative(v); else\n\t\t#end\n"
        "\t\tsetVsync(v);\n\t\treturn vsync = v;\n\t}\n",
        "sdl/Window.hx",
    )
    sdl_patched = _patch_text(
        sdl_patched,
        "\tpublic function renderTo() {\n\t\twinRenderTo(win, glctx);\n\t}\n",
        "\tpublic function renderTo() {\n\t\tif( !isMetal ) winRenderTo(win, glctx);\n\t}\n",
        "sdl/Window.hx",
    )
    sdl_patched = _patch_text(
        sdl_patched,
        "\t\twinSwapWindow(win);\n",
        "\t\tif( !isMetal ) winSwapWindow(win);\n",
        "sdl/Window.hx",
    )
    (overlay / "sdl").mkdir(parents=True, exist_ok=True)
    (overlay / "sdl" / "Window.hx").write_text(sdl_patched, encoding="utf-8", newline="\n")


def prepare_clean_heaps_lib(work: Path, heaps_patched: Path, overlay_dir: Path | None = None) -> Path:
    """Copy Heaps 2.1.0 and remove any *.hl.hx shadowed by heaps-patched or overlay_dir."""
    dst = work / "build" / "heaps-clean"
    if not dst.exists():
        shutil.copytree(toolchain.haxelib_dir("heaps"), dst)
    for src_root in (heaps_patched, overlay_dir):
        if src_root is None or not src_root.is_dir():
            continue
        for patched_hl in src_root.rglob("*.hl.hx"):
            rel = patched_hl.relative_to(src_root)
            (dst / rel).unlink(missing_ok=True)
    return dst


def compile_hlc_and_link(
    work: Path,
    out_dir: Path,
    game_src: Path,
    stubs_dir: Path,
    runtime_dir: Path,
    heaps_patched: Path,
    overlay_dir: Path,
    hl_src_patched: Path,
    libhl: Path,
    libhl_libs: Path,
    log: Path,
    *,
    steam_c_override: Path | None = None,
) -> Path:
    """Compile Haxe -> HL/C (main.c) and AOT-compile + link native ARM64/x64 executable."""
    out_dir.mkdir(parents=True, exist_ok=True)
    hlc_dir = out_dir / "c"
    shutil.rmtree(hlc_dir, ignore_errors=True)
    hlc_dir.mkdir(parents=True, exist_ok=True)

    plat = platforms.current()
    heaps_clean = prepare_clean_heaps_lib(work, heaps_patched, overlay_dir)
    format_dir = toolchain.haxelib_dir("format")
    driver_lib = plat.hxml_driver_haxelib()
    driver_dir = toolchain.haxelib_dir(driver_lib)

    hxml_path = out_dir / "dopamine-hlc.hxml"
    hxml_lines = [
        f"--cwd {work.as_posix()}",
        f"--class-path {game_src.as_posix()}",
        f"--class-path {stubs_dir.as_posix()}",
        f"--class-path {runtime_dir.as_posix()}",
        "--macro allowPackage('flash')",
        f"--macro include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{game_src.as_posix()}'])",
        "--main port.engine.HeapsMain",
        f"--hl {(hlc_dir / 'main.c').as_posix()}",
        "-D hl-ver=1.15.0",
        f"-D {driver_lib}=1.15.0",
        "-D heaps=2.1.0",
        "-D format=3.7.1",
        "-D bh_port_gc_marks",
        "-D openfl_big_endian",
        "-D dopamine_official",
        "-D analyzer-optimize",
        "-D no-traces",
        *[f"-D {d}" for d in plat.hxml_extra_defines()],
        f"--class-path {heaps_clean.as_posix()}",
        f"--class-path {format_dir.as_posix()}",
        f"--class-path {driver_dir.as_posix()}",
        f"--class-path {heaps_patched.as_posix()}",
        f"--class-path {overlay_dir.as_posix()}",
    ]
    hxml_path.write_text("\n".join(hxml_lines) + "\n", encoding="utf-8")

    # Step 7: Haxe -> HL/C
    step(7, "Compiling Haxe game + DopamineBH engine to HL/C AOT source")
    t0 = time.monotonic()
    run_cmd([str(toolchain.haxe_bin()), str(hxml_path)], cwd=work, env=toolchain.haxe_env(), log=log)
    c_files = list(hlc_dir.rglob("*.c"))
    print(f"  | Haxe -> HL/C finished in {time.monotonic() - t0:.1f}s ({len(c_files)} C units)", flush=True)

    # Step 8: Compile HL/C + DopamineBH native C + link with patched HashLink
    cc = plat.c_compiler()
    step(8, f"Compiling native optimized binary ({cc} -O3, {plat.name}) + linking patched HashLink")
    t1 = time.monotonic()
    bin_path = out_dir / plat.client_binary_name
    native_dir = ROOT / "native"

    obj_dir = out_dir / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    common_flags = plat.native_compile_flags(hl_src_patched, native_dir)

    native_objs: list[Path] = []
    for src_path in plat.native_c_sources(native_dir):
        compile_src = (
            steam_c_override
            if (steam_c_override is not None and src_path.name == "dopamine_steam.c")
            else src_path
        )
        obj = obj_dir / (src_path.stem + ".o")
        extra_flags = ["-fobjc-arc"] if compile_src.suffix == ".m" else []
        run_cmd([cc, *common_flags, *extra_flags, "-c", str(compile_src), "-o", str(obj)], cwd=work, log=log)
        native_objs.append(obj)

    hlc_obj = obj_dir / "hlc_main.o"
    hlc_flags = plat.hlc_compile_flags(hlc_dir, hl_src_patched, cc)
    run_cmd([cc, *hlc_flags, "-c", str(hlc_dir / "main.c"), "-o", str(hlc_obj)], cwd=work, log=log)

    link_cmd = [
        cc,
        *plat.link_prefix_flags(),
        str(hlc_obj),
        *[str(o) for o in native_objs],
        str(libhl_libs),
        str(libhl),
        "-o", str(bin_path),
        *plat.link_flags(out_dir),
    ]

    run_cmd(link_cmd, cwd=work, log=log)
    if plat.name == "macos" and os.environ.get("DOPAMINE_KEEP_SYMBOLS") != "1":
        strip_bin = shutil.which("strip")
        if strip_bin:
            run_cmd([strip_bin, "-x", str(bin_path)], cwd=work, log=log)
    print(f"  | Native binary built in {time.monotonic() - t1:.1f}s -> {bin_path} ({bin_path.stat().st_size / (1024*1024):.1f} MB)", flush=True)
    return bin_path


def build_all(
    game_dir: Path | None = None,
    work_dir: Path | None = None,
    out_dir: Path | None = None,
    force: bool = False,
) -> Path:
    started = time.monotonic()
    build_dir = paths.build_root(ROOT)
    work = (work_dir or (build_dir / "work")).resolve()
    out = (out_dir or (build_dir / "client")).resolve()
    log = work / "dopamine-build.log"

    step(1, "Discovering and validating local Brawlhalla installation")
    installs = paths.find_installs(game_dir)
    if not installs:
        raise BuildError("No Brawlhalla installation found. Pass --game <path-to-Brawlhalla>.")
    info = installs[0]
    print(f"  | Found Brawlhalla {info.game_version} ({info.platform_kind}) at {info.resources_dir}", flush=True)
    print(f"  | SWF SHA-256: {info.swf_sha256[:16]}... ({info.swf_size:,} bytes)", flush=True)

    steam_c_override: Path | None = None
    gen_c = out / "generated" / "dopamine_steam.c"

    def _clear_gen_steam_c() -> None:
        if gen_c.exists() or gen_c.is_symlink():
            try:
                gen_c.chmod(0o644)
            except OSError:
                pass
            gen_c.unlink(missing_ok=True)

    if platforms.current().name in ("macos", "linux", "windows") and info.has_steam_air:
        from pipeline import steam_attest
        steam_c = ROOT / "native" / "common" / "dopamine_steam.c"
        writable_source = (not paths.is_flatpak()) and os.access(steam_c, os.W_OK)
        try:
            rep = steam_attest.sync_install(info, write=writable_source, c_path=steam_c)
        except Exception as e:
            raise BuildError(f"SteamAir attestation failed: {e}")
        if not rep.get("ok"):
            raise BuildError(f"SteamAir attestation failed: {rep.get('error')}")
        if rep["missing"]:
            lib_name = Path(rep["lib"]).name if rep.get("lib") else "Steam library"
            raise BuildError(
                f"{lib_name} is missing exports: " + ", ".join(rep["missing"])
            )
        if rep["changed"]:
            if writable_source:
                _clear_gen_steam_c()
                print("  | SteamAir manifest changed: rewrote native/common/dopamine_steam.c", flush=True)
            else:
                gen_c.parent.mkdir(parents=True, exist_ok=True)
                _clear_gen_steam_c()
                shutil.copyfile(steam_c, gen_c)
                steam_attest.rewrite_c_manifest(rep["manifest"], c_path=gen_c, kind=rep["kind"])
                steam_c_override = gen_c
                print(f"  | SteamAir manifest changed: wrote writable copy at {gen_c}", flush=True)
        else:
            _clear_gen_steam_c()
        sym_note = "symbols OK" if rep.get("lib") else "Steam client lib not installed locally (skipped symbol check)"
        print(f"  | SteamAir attestation ({rep['kind']}): {len(rep['manifest'])} files, {sym_note}", flush=True)
    else:
        _clear_gen_steam_c()

    step(2, "Building patched native HashLink runtime and DopamineBH C helpers")
    toolchain.ensure_haxelib_shim()
    hl_patched, libhl, libhl_libs = ensure_hashlink_libs()
    helpers = build_native_helpers(out)
    print(f"  | HashLink libs: {libhl.name}, {libhl_libs.name}; helpers: {', '.join(helpers)}", flush=True)

    step(3, "Staging local work directory and running FFDec decompiler")
    ver = stage_work_tree(work, info)

    step(4, "Bridging version symbols, applying aliases, fixups, and recovered edits")
    ref_to_local = decompile_and_bridge(work, ver, log)

    step(5, "Converting ActionScript 3 to native Haxe and generating Heaps Flash stand-ins")
    game_src, stubs_dir, runtime_dir, heaps_patched = convert_to_haxe_and_heaps(work, ver, log, force=force)

    step(6, "Applying DopamineBH engine overlay (precision pacer, P-core QoS, fast UDP, direct present)")
    overlay_dir = assemble_official_overlay(work, game_src, stubs_dir, runtime_dir, ref_to_local)

    bin_path = compile_hlc_and_link(
        work, out, game_src, stubs_dir, runtime_dir, heaps_patched, overlay_dir,
        hl_patched, libhl, libhl_libs, log,
        steam_c_override=steam_c_override,
    )

    manifest = {
        "game_version": info.game_version,
        "swf_sha256": info.swf_sha256,
        "resources_dir": str(info.resources_dir),
        "binary": str(bin_path),
        "arch": platform.machine(),
        "os": platform.system(),
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_seconds": round(time.monotonic() - started, 1),
    }
    (out / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"DopamineBH native build complete in {time.monotonic() - started:.1f}s -> {bin_path}", flush=True)
    return bin_path


def build_replay_sim(
    work_dir: Path | None = None,
    out_dir: Path | None = None,
    force: bool = False,
) -> Path:
    """Build headless ReplaySimMain native binary reusing the staged client build tree."""
    build_dir = paths.build_root(ROOT)
    work = (work_dir or (build_dir / "work")).resolve()
    out = (out_dir or (build_dir / "client")).resolve()
    base_hxml = out / "dopamine-hlc.hxml"
    if not base_hxml.exists():
        raise BuildError(f"Client build not staged yet ({base_hxml} missing). Run: python3 dopamine.py build")

    plat = platforms.current()
    exe_suffix = ".exe" if plat.name == "windows" else ""
    bin_path = out / ("replay-sim" + exe_suffix)

    src_sim = ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "ReplaySimMain.hx"
    src_ncwin = ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "NcWindow.hx"
    review_files = sorted((ROOT / "engine" / "official" / "runtime" / "bh" / "platform").glob("GameReview*.hx"))
    deps = [base_hxml, src_sim, src_ncwin, *review_files]
    if not force and bin_path.exists():
        bin_mtime = bin_path.stat().st_mtime
        if all(p.stat().st_mtime <= bin_mtime for p in deps):
            return bin_path

    log = work / "dopamine-replay-sim-build.log"
    sim_overlay = work / "build" / "replay-sim-overlay"
    shutil.rmtree(sim_overlay, ignore_errors=True)
    (sim_overlay / "port" / "engine").mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_sim, sim_overlay / "port" / "engine" / "ReplaySimMain.hx")
    (sim_overlay / "port" / "runtime").mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_ncwin, sim_overlay / "port" / "runtime" / "NcWindow.hx")
    (sim_overlay / "bh" / "platform").mkdir(parents=True, exist_ok=True)
    for rf in review_files:
        shutil.copy2(rf, sim_overlay / "bh" / "platform" / rf.name)
    # Include dead-3D stubs (VHACD/MeshOptimizer) so incremental replay-sim builds on older work dirs link cleanly.
    hxd_stubs = ROOT / "engine" / "official" / "runtime" / "hxd"
    if hxd_stubs.is_dir():
        for sp in sorted(hxd_stubs.rglob("*.hx")):
            dst = sim_overlay / "hxd" / sp.relative_to(hxd_stubs)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dst)

    hlc_dir = out / "c-sim"
    shutil.rmtree(hlc_dir, ignore_errors=True)
    hlc_dir.mkdir(parents=True, exist_ok=True)

    lines = []
    for raw in base_hxml.read_text(encoding="utf-8").splitlines():
        if raw.strip() == "--main port.engine.HeapsMain":
            lines.append("--main port.engine.ReplaySimMain")
            lines.append("-D replay_sim")
        elif raw.strip().startswith("--hl "):
            lines.append(f"--hl {(hlc_dir / 'main.c').as_posix()}")
        else:
            lines.append(raw)
    lines.append(f"--class-path {sim_overlay.as_posix()}")

    sim_hxml = out / "replay-sim-hlc.hxml"
    sim_hxml.write_text("\n".join(lines) + "\n", encoding="utf-8")

    step(1, "Compiling ReplaySimMain to HL/C AOT source")
    toolchain.ensure_haxelib_shim()
    hl_patched, libhl, libhl_libs = ensure_hashlink_libs()
    run_cmd([str(toolchain.haxe_bin()), str(sim_hxml)], cwd=work, env=toolchain.haxe_env(), log=log)

    step(2, f"Compiling native replay-sim binary ({plat.c_compiler()} -O3)")
    cc = plat.c_compiler()
    native_dir = ROOT / "native"
    obj_dir = out / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    common_flags = plat.native_compile_flags(hl_patched, native_dir)
    native_objs: list[Path] = []
    gen_steam_c = out / "generated" / "dopamine_steam.c"
    for src_path in plat.native_c_sources(native_dir):
        compile_src = gen_steam_c if (src_path.name == "dopamine_steam.c" and gen_steam_c.is_file()) else src_path
        obj = obj_dir / (src_path.stem + ".o")
        if not obj.exists():
            extra_flags = ["-fobjc-arc"] if compile_src.suffix == ".m" else []
            run_cmd([cc, *common_flags, *extra_flags, "-c", str(compile_src), "-o", str(obj)], cwd=work, log=log)
        native_objs.append(obj)

    hlc_obj = obj_dir / "hlc_replay_sim.o"
    hlc_flags = plat.hlc_compile_flags(hlc_dir, hl_patched, cc)
    run_cmd([cc, *hlc_flags, "-c", str(hlc_dir / "main.c"), "-o", str(hlc_obj)], cwd=work, log=log)

    link_cmd = [
        cc,
        *plat.link_prefix_flags(),
        str(hlc_obj),
        *[str(o) for o in native_objs],
        str(libhl_libs),
        str(libhl),
        "-o", str(bin_path),
        *plat.link_flags(out),
    ]
    run_cmd(link_cmd, cwd=work, log=log)
    print(f"  | Built replay-sim -> {bin_path}", flush=True)
    return bin_path
