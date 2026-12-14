from __future__ import annotations

from dataclasses import dataclass
import re

from . import state
from .lexer import _enclosing_block, find_matching_right, is_string_led_concatenation, line_indent, protect_noncode, restore_noncode, split_top_level_commas, transform_code
from .state import load_element_types, load_field_init_order, load_hoisted_locals, load_temp_receivers


def haxe_type(match: re.Match[str]) -> str:
    return state.TYPE_MAP[match.group(0)]

def object_member_use(body: str, local: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(local)}\s*[.\[]", body) is not None

def cast_promoted_local_downcasts(body: str, promoted: dict[str, str]) -> str:
    if not promoted:
        return body
    declared = dict(re.findall(r"\bvar\s+(_loc\d+_)\s*:\s*([\w.]+)", body))

    def store(m: re.Match[str]) -> str:
        target, value = promoted[m.group(2)], m.group(3)
        source = declared.get(value)
        tested = re.search(rf"(?<![\w.]){re.escape(value)}\s+is\s+{re.escape(target)}\b", body)
        if (source and source not in ("Dynamic", "*", target)) or tested:
            return f"{m.group(1)}{m.group(2)} = cast {value};"
        return m.group(0)

    names = "|".join(re.escape(name) for name in promoted)
    return re.sub(rf"(^[ \t]*)({names})\s*=\s*(_loc\d+_(?:\.[A-Za-z_]\w*)*)\s*;", store, body, flags=re.M)

def drop_string_literal_wrappers(text: str) -> str:
    out: list[str] = []
    i = 0
    while (start := text.find("Std.string(", i)) >= 0:
        open_index = start + len("Std.string")
        close_index = find_matching_right(text, open_index)
        if close_index < 0:
            break
        inner = text[open_index + 1:close_index]
        literal = re.fullmatch(r"\s*(?:\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')\s*", inner)
        out.append(text[i:start])
        if literal or is_string_led_concatenation(inner):
            out.append(drop_string_literal_wrappers(inner))
        else:
            out.append(text[start:open_index + 1] + drop_string_literal_wrappers(inner) + ")")
        i = close_index + 1
    out.append(text[i:])
    return "".join(out)

RESTORE_CATCH_VARIABLES = True

_CATCH_STORE_RE = re.compile(
    r"catch\((?P<e>_loc_e_\d*):(?P<type>[\w.]+)\)(?P<ws>\s*\{[ \t]*\n)[ \t]*(?P<loc>_loc\d+_) = (?P=e);[ \t]*\n")

def restore_catch_variables(text: str) -> str:
    if not RESTORE_CATCH_VARIABLES:
        return text
    out = text
    starts = [m.start() for m in re.finditer(r"\bfunction ", out)]
    for start, end in reversed(list(zip(starts, starts[1:] + [len(out)]))):
        span = out[start:end]
        done: set[str] = set()
        while True:
            span, bound = _bind_catch_copies(span, done)
            if bound is None:
                break
            done.add(bound)
        out = out[:start] + span + out[end:]
    return out

def _bind_catch_copies(span: str, done: set[str]) -> tuple[str, str | None]:
    groups: dict[str, list[re.Match[str]]] = {}
    for match in _CATCH_STORE_RE.finditer(span):
        groups.setdefault(match.group("loc"), []).append(match)
    for loc, matches in sorted(groups.items(), key=lambda item: -item[1][0].start()):
        if loc in done:
            continue
        kinds = {match.group("type") for match in matches}
        if len(kinds) != 1:
            continue
        kind = kinds.pop()
        regions = []
        for match in matches:
            open_brace = span.find("{", match.end("type"))
            close_brace = find_matching_right(span, open_brace)
            if close_brace < 0 or re.search(rf"\b{match.group('e')}\b", span[match.end():close_brace]):
                regions = []
                break
            regions.append((match.start(), close_brace))
        if not regions:
            continue
        decl = re.compile(rf"(?m)^[ \t]*var {loc}:\* = null as {re.escape(kind)};[ \t]*\n")
        decls = list(decl.finditer(span, 0, matches[0].start()))
        outside = "".join(span[a:b] for a, b in zip([0] + [r[1] for r in regions],
                                                    [r[0] for r in regions] + [len(span)]))
        if len(decls) != 1 or len(re.findall(rf"\b{loc}\b", outside)) != 1:
            continue
        for match in reversed(matches):
            span = span[:match.start()] + f"catch({loc}:{kind}){match.group('ws')}" + span[match.end():]
        span = span[:decls[0].start()] + span[decls[0].end():]
        return span, loc
    return span, None

_CATCH_HEAD_RE = re.compile(r"catch\((?P<e>_loc_e_\d*):(?P<type>[\w.*]+)\)")

def restore_unused_catch_variables(text: str) -> str:
    if not RESTORE_CATCH_VARIABLES:
        return text
    out = text
    starts = [m.start() for m in re.finditer(r"\bfunction\s+[A-Za-z_]\w*\s*\(", out)]
    for start, end in reversed(list(zip(starts, starts[1:] + [len(out)]))):
        span = out[start:end]
        heads = []
        for match in _CATCH_HEAD_RE.finditer(span):
            open_brace = span.find("{", match.end())
            close_brace = find_matching_right(span, open_brace) if open_brace >= 0 else -1
            if close_brace < 0 or span[match.end():open_brace].strip():
                heads = []
                break
            if not re.search(rf"\b{match.group('e')}\b", span[open_brace:close_brace]):
                heads.append(match)
        if len(heads) != 1 or len(_CATCH_HEAD_RE.findall(span)) != 1:
            continue
        head = heads[0]
        kind = head.group("type")
        value = r"null" if kind == "*" else rf"null as {re.escape(kind)}"
        decls = [d for d in re.finditer(rf"(?m)^[ \t]*var (?P<loc>_loc\d+_):\* = {value};[ \t]*\n", span)
                 if len(re.findall(rf"\b{d.group('loc')}\b", span)) == 1]
        if len(decls) != 1 or decls[0].start() > head.start():
            continue
        decl = decls[0]
        span = (span[:decl.start()] + span[decl.end():head.start()]
                + f"catch({decl.group('loc')}:{kind})" + span[head.end():])
        out = out[:start] + span + out[end:]
    return out

RESTORE_STATIC_INCREMENTS = True

STATIC_TEMP_DECL_RE = re.compile(r"(?m)^[ \t]*var (?P<tmp>_temp_\d+):\* = (?P<cls>class_\d+|[A-Z]\w*);[ \t]*\n")

def restore_static_increments(text: str) -> str:
    if not RESTORE_STATIC_INCREMENTS:
        return text
    def inline(match: re.Match[str]) -> str:
        return f"({'++' if match.group('op') == '+' else '--'}{match.group('cls')}.{match.group('f')})"

    out = text
    for tmp in sorted(set(re.findall(r"\((_temp_\d+) = (?:class_\d+|[A-Z]\w*),", text))):
        t = re.escape(tmp)
        out = re.sub(
            rf"\({t} = (?P<cls>class_\d+|[A-Z]\w*),\s*{t}\.(?P<f>\w+) = u?int\({t}\.(?P=f) (?P<op>[+-]) 1\)\)",
            inline, out)
        for decl in reversed(list(re.finditer(rf"(?m)^[ \t]*var {t}:\*;[ \t]*\n", out))):
            end = out.find("function ", decl.end())
            end = len(out) if end < 0 else end
            if not re.search(rf"\b{t}\b", out[decl.end():end]):
                out = out[:decl.start()] + out[decl.end():]
    for decl in reversed(list(STATIC_TEMP_DECL_RE.finditer(out))):
        tmp, cls = decl.group("tmp"), decl.group("cls")
        start = out.rfind("function ", 0, decl.start())
        end = out.find("function ", decl.end())
        end = len(out) if end < 0 else end
        if start < 0:
            continue
        scope = out[start:end]
        t = re.escape(tmp)

        def prefix(match: re.Match[str]) -> str:
            before = match.string[:match.start()].rstrip()
            if not before or before[-1] not in "=(,[":
                return match.group(0)
            return f"{'++' if match.group('op') == '+' else '--'}{cls}.{match.group('f')}"

        scope = re.sub(rf"\b{t}\.(?P<f>\w+) = u?int\({t}\.(?P=f) (?P<op>[+-]) 1\)", prefix, scope)
        post_re = re.compile(
            rf"(?m)^(?P<indent>[ \t]*){t}\.(?P<f>\w+) = \((?P<loc>_loc\d+_) = u?int\({t}\.(?P=f)\)\) \+ 1;[ \t]*\n"
            rf"[ \t]*(?P<lhs>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*) = (?P=loc);")
        for match in list(post_re.finditer(scope)):
            loc = match.group("loc")
            rest = scope.replace(match.group(0), "", 1)
            uses = re.findall(rf"\b{loc}\b", rest)
            decls = re.findall(rf"(?m)^[ \t]*var {loc}:\w+;[ \t]*\n", rest)
            if match.group("lhs") == loc or len(uses) != len(decls):
                continue
            replacement = f"{match.group('indent')}{match.group('lhs')} = {cls}.{match.group('f')}++;"
            scope = scope.replace(match.group(0), replacement, 1)
            for item in decls:
                scope = scope.replace(item, "", 1)
        body = scope.replace(decl.group(0), "", 1)
        uses = re.findall(rf"\b{t}\b(\.\w+ = (?!=))?", body)
        if uses and all(uses):
            body = re.sub(rf"\b{t}\.(?=\w+ = (?!=))", f"{cls}.", body)
            uses = []
        out = out[:start] + (body if not uses else scope) + out[end:]
    return out

LEADING_VAR_RE = re.compile(r"[ \t]*var\s+[^;\n]*;[ \t]*\n")

SINK_HOISTED_SKIPS = {
    ('GameCore', 'method_7719', '_loc14_'),
    ('LocalizedText', 'method_939', '_loc3_'),
    ('LocalizedText', 'method_939', '_loc4_'),
    ('class_167', 'method_4967', '_loc8_'),
    ('class_167', 'method_4967', '_loc9_'),
    ('class_167', 'method_7806', '_loc17_'),
    ('class_167', 'method_7806', '_loc24_'),
    ('class_176', 'method_6868', '_loc21_'),
    ('class_176', 'method_6868', '_loc22_'),
    ('class_176', 'method_6868', '_loc24_'),
    ('class_176', 'method_8959', '_loc7_'),
    ('class_176', 'method_8959', '_loc8_'),
    ('class_176', 'method_8959', '_loc9_'),
    ('class_180', 'method_7635', '_loc7_'),
    ('class_389', 'method_8799', '_loc8_'),
    ('class_512', 'method_4679', '_loc14_'),
    ('class_512', 'method_4679', '_loc15_'),
    ('class_512', 'method_4679', '_loc16_'),
    ('class_638', 'method_8827', '_loc5_'),
    ('class_668', 'class_668', '_loc8_'),
    ('class_714', 'method_939', '_loc4_'),
    ('class_714', 'method_939', '_loc5_'),
    ('class_74', 'method_8965', '_loc15_'),
    ('class_74', 'method_8965', '_loc20_'),
    ('class_74', 'method_8965', '_loc21_'),
    ('class_81', 'method_2712', '_loc11_'),
    ('class_81', 'method_2712', '_loc9_'),
    ('class_81', 'method_8716', '_loc18_'),
    ('class_81', 'method_8716', '_loc26_'),
}

def _common_block_declaration(body: str, decl: re.Match[str],
                              keep_default: bool = False) -> tuple[int, str, str] | None:
    name = decl.group("name")
    refs = [m.start() for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", body)
            if m.start() >= decl.end()]
    if not refs:
        return None
    first_line_start = body.rfind("\n", 0, refs[0]) + 1
    first_line_end = body.find("\n", refs[0])
    first = re.match(rf"^[ \t]*{re.escape(name)}\s*=(?!=)\s*(.+);[ \t]*$",
                     body[first_line_start:first_line_end if first_line_end >= 0 else len(body)])
    if not first or re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", first.group(1)):
        return None
    block = _enclosing_block(body, refs[0])
    while block >= 0:
        close = find_matching_right(body, block)
        if close < 0:
            return None
        if close > refs[-1]:
            break
        block = _enclosing_block(body, block)
    if block < 0 or re.search(r"\bswitch\s*\([^{}]*\)$", body[:block].rstrip()):
        return None
    depth = 0
    statement = None
    line_start = body.find("\n", block) + 1
    i = block + 1
    while i < refs[0]:
        ch = body[i]
        if ch == "\n":
            line_start = i + 1
            if depth == 0:
                stripped = body[line_start:body.find("\n", line_start)].strip()
                if stripped and not stripped.startswith(("{", "}", "else", "catch", "finally")):
                    statement = line_start
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    if statement is None:
        return None
    line = body[statement:body.find("\n", statement)]
    if line.strip().startswith("while") and body[:statement].rstrip().endswith("}"):
        return None
    initializer = f" = {decl.group('default') or 'null'}" if keep_default else ""
    return statement, re.match(r"[ \t]*", line).group(0), initializer

def move_instance_field_initializers(text: str, class_name: str | None) -> str:
    if not class_name:
        return text
    class_match = re.search(rf"\bclass\s+{re.escape(class_name)}\b[^\{{]*\{{", text)
    if not class_match:
        return text
    class_open = text.find("{", class_match.start())
    class_close = find_matching_right(text, class_open)
    if class_close < 0:
        return text
    body = text[class_open + 1:class_close]
    field_re = re.compile(
        r"(?P<indent>^[ \t]*)(?P<prefix>(?:public|private|protected|internal)\s+var\s+)"
        r"(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>[^=;\n]+?)\s*=\s*(?P<expr>[^;\n]+);",
        re.MULTILINE,
    )
    moved: list[tuple[str, str]] = []

    def field_repl(match: re.Match[str]) -> str:
        expr = match.group("expr").strip()
        if not instance_initializer_needs_constructor(expr):
            return match.group(0)
        moved.append((match.group("name"), expr))
        return f"{match.group('indent')}{match.group('prefix')}{match.group('name')}:{match.group('type').strip()};"

    body = field_re.sub(field_repl, body)
    order = original_field_init_order(class_name)
    literal_moves: dict[str, tuple[str, str]] = {}
    ctor_match = re.search(r"\bfunction\s+new\s*\([^)]*\)\s*\{", body)
    if order and ctor_match:
        ctor_text = body[ctor_match.end():find_matching_right(body, body.find("{", ctor_match.start()))]

        def literal_repl(match: re.Match[str]) -> str:
            name = match.group("name")
            if any(name == moved_name for moved_name, _ in moved):
                return match.group(0)
            before = field_init_predecessor(order, name)
            if before is None or not (
                any(before == moved_name for moved_name, _ in moved)
                or field_init_anchor(ctor_text, before) is not None
            ):
                return match.group(0)
            moved.append((name, match.group("expr").strip()))
            declaration = f"{match.group('indent')}{match.group('prefix')}{name}:{match.group('type').strip()};"
            literal_moves[name] = (declaration, match.group(0))
            return declaration

        while True:
            count = len(moved)
            body = field_re.sub(literal_repl, body)
            if len(moved) == count:
                break
        ctor_match = re.search(r"\bfunction\s+new\s*\([^)]*\)\s*\{", body)
    if not moved:
        return text
    if ctor_match:
        ctor_open = body.find("{", ctor_match.start())
        indent = line_indent(body, ctor_open) + "   "
        leading = moved
        if order:
            ctor_close = find_matching_right(body, ctor_open)
            ctor_body, leading = place_field_initializers(body[ctor_open + 1:ctor_close], moved, order, indent)
            body = body[:ctor_open + 1] + ctor_body + body[ctor_close:]
            for item in [item for item in leading if item[0] in literal_moves]:
                declaration, original = literal_moves[item[0]]
                head = body[:ctor_open]
                if head.count(declaration) == 1:
                    body = head.replace(declaration, original) + body[ctor_open:]
                    ctor_open += len(original) - len(declaration)
                    leading.remove(item)
        assignments = "".join(f"\n{indent}{name} = {expr};" for name, expr in leading)
        body = body[:ctor_open + 1] + assignments + body[ctor_open + 1:]
    else:
        indent = line_indent(text, class_open) + "   "
        assignments = "".join(f"\n{indent}   {name} = {expr};" for name, expr in moved)
        body = f"\n{indent}public function new()\n{indent}{{{assignments}\n{indent}}}\n" + body
    return text[:class_open + 1] + body + text[class_close:]

ORDER_FIELD_INITIALIZERS = True

_FIELD_INITIALIZER_LINE_RE = re.compile(
    r"(?m)^[ \t]*(?:public|private|protected|internal)\s+var\s+([A-Za-z_]\w*)\s*:[^=;\n]+=[^;\n]+;[ \t]*$")

def order_field_initializers(text: str, class_name: str | None) -> str:
    order = original_field_init_order(class_name)
    if not ORDER_FIELD_INITIALIZERS or not order or not class_name:
        return text
    class_match = re.search(rf"\bclass\s+{re.escape(class_name)}\b[^\{{]*\{{", text)
    if not class_match:
        return text
    class_open = text.find("{", class_match.start())
    class_close = find_matching_right(text, class_open)
    if class_close < 0:
        return text
    body = text[class_open + 1:class_close]
    once = {name for name in order if order.count(name) == 1}
    lines = [m for m in _FIELD_INITIALIZER_LINE_RE.finditer(body) if m.group(1) in once]
    names = [m.group(1) for m in lines]
    if len(lines) < 2 or len(set(names)) != len(names):
        return text
    wanted = sorted(names, key=order.index, reverse=True)
    if wanted == names:
        return text
    by_name = {m.group(1): m.group(0).strip() for m in lines}
    out: list[str] = []
    last = 0
    for m, name in zip(lines, wanted):
        indent = re.match(r"[ \t]*", m.group(0)).group(0)
        out.append(body[last:m.start()] + indent + by_name[name])
        last = m.end()
    out.append(body[last:])
    return text[:class_open + 1] + "".join(out) + text[class_close:]

RESTORE_TEMP_RECEIVERS = True

_RMW_SITE_RE = re.compile(
    r"(?<![\w$.\]])(\+\+|--)?((?:[A-Za-z_$][\w$]*)(?:\.[A-Za-z_$][\w$]*|\[[\w$.]*\])*)\.([A-Za-z_$][\w$]*)"
    r"\s*(?:(\+\+|--)|(>>>|<<|>>|[-+*/%|&^])=(?!=))")

def _register_names(signature: str) -> dict[str, str]:
    params = [part.strip() for part in signature.split(",") if part.strip()]
    names = {"0": "this"}
    for number, param in enumerate(params, 1):
        rest = re.match(r"\.\.\.\s*([A-Za-z_$][\w$]*)", param)
        names[str(number)] = rest.group(1) if rest else re.match(r"[A-Za-z_$][\w$]*", param).group(0)
    return names

def _restore_method_temp_receivers(body: str, receivers: dict, signature: str) -> str:
    registers = _register_names(signature)

    def plain(receiver: str) -> str:
        return re.sub(r"^this[.]", "", receiver)

    def resolve(head: str | None) -> str | None:
        if head is None:
            return None
        def local(m: re.Match) -> str:
            return registers.get(m.group(1), f"_loc{m.group(1)}_")
        named = re.sub(r"@(\d+)", local, head)
        for loc in re.findall(r"\b_loc\d+_\b", named):
            if not re.search(rf"\b{loc}\b", body):
                return None
        return named

    orphans = {name for name in set(re.findall(r"\b_temp_\d+\b", body))
               if not re.search(rf"\b{name}\s*=(?!=)|\bvar\s+{name}\b", body)}
    if not orphans:
        return body
    sites: dict[str, list[tuple[str, str]]] = {}
    for site in _RMW_SITE_RE.finditer(body):
        op = site.group(1) or site.group(4) or site.group(5)
        sites.setdefault(site.group(3), []).append((site.group(2), op))
    assigned: dict[str, str] = {}
    conflicts: set[str] = set()
    for field, found in sites.items():
        original = receivers.get(field) or []
        original = [entry if isinstance(entry, list) else [entry, None] for entry in original]
        if not any(receiver in orphans for receiver, _op in found):
            continue
        heads = [resolve(head) for head, _op in original]
        if len(set(heads)) == 1 and heads[0] is not None:
            for receiver, _op in found:
                if receiver in orphans:
                    assigned[receiver] = heads[0]
            continue
        if len(found) != len(original):
            continue
        if any(op != expected for (_receiver, op), (_head, expected) in zip(found, original)):
            continue
        if any(receiver not in orphans and head is not None and plain(receiver) != plain(head)
               for (receiver, _op), head in zip(found, heads)):
            continue
        for (receiver, _op), head in zip(found, heads):
            if receiver in orphans and head is not None:
                if assigned.get(receiver, head) != head:
                    conflicts.add(receiver)
                assigned[receiver] = head
    for name in sorted(orphans):
        uses = set(re.findall(rf"\b{name}\b(?:\.([A-Za-z_$][\w$]*))?", body))
        if name not in assigned or name in conflicts or len(uses) != 1 or "" in uses:
            continue
        if "[" in assigned[name]:
            statement = re.compile(rf"(?m)^([ \t]*){name}\.")
            if len(re.findall(rf"\b{name}\b", body)) == 1 and statement.search(body):
                body = statement.sub(lambda m: f"{m.group(1)}{name} = {assigned[name]};\n{m.group(0)}", body)
            continue
        body = re.sub(rf"\b{name}\b", assigned[name], body)
    return body

def restore_temp_receivers(text: str) -> str:
    table = load_temp_receivers()
    if not RESTORE_TEMP_RECEIVERS or not table:
        return text
    span, protected = protect_noncode(text)
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in span[close_paren:body_open]:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        out.append(span[i:body_open + 1])
        body = span[body_open + 1:body_close]
        receivers = table.get(f"{class_name}/{match.group(1)}") or {}
        if receivers and "_temp_" in body and not re.search(r"\bfunction\b", body):
            body = _restore_method_temp_receivers(body, receivers, span[paren + 1:close_paren])
        out.append(body)
        i = body_close

IMAP_ELEMENT = "haxe.Constraints.IMap<Dynamic, Dynamic>"

WIDE_ELEMENTS = {"EnumValue", "Array<Dynamic>", IMAP_ELEMENT}

ELEMENT_TYPE_SKIPS = {
    ("StoreType", "method_7344", "13"),
    ("HotkeyType", "method_1041", "21"),
}

PARAM_ELEMENT_SKIPS: dict[tuple[str, str], tuple[str, ...]] = {}

def _cast_container_stores(span: str, target: str) -> str:
    out: list[str] = []
    i = 0
    for match in re.finditer(rf"(?<![\w$.]){target}(?:\s*:\s*[\w.<>, ]+?)?\s*=(?![=>])\s*", span):
        if match.start() < i:
            continue
        value = match.end()
        depth = 0
        end = value
        while end < len(span):
            ch = span[end]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif ch in ";," and depth == 0:
                break
            end += 1
        expression = span[value:end].strip()
        if (end >= len(span) or span[end] != ";" or not expression or expression == "null"
                or expression.startswith(("new ", "[", "cast ", "cast(", f"{state.AS3_HELPER}.index(",
                                          f"{state.AS3_HELPER}.hasKey(StringMap.reserved,"))):
            continue
        out.append(span[i:value] + f"cast ({span[value:end].rstrip()})")
        i = value + len(span[value:end].rstrip())
    out.append(span[i:])
    return "".join(out)

def restore_container_element_types(text: str, class_name: str | None) -> str:
    table = load_element_types()
    if not state.ELEMENT_TYPED_CONTAINERS or not table:
        return text
    fields = table.get("fields") or {}
    own = {name: entry for name, entry in fields.items() if entry["class"] == class_name}
    class_fields = {key.split("/", 1)[1]: entry for key, entry in (table.get("class_fields") or {}).items()
                    if entry["class"] == class_name}
    own.update(class_fields)

    def declaration(match: re.Match[str]) -> str:
        entry = own.get(match.group("name"))
        if not entry or entry["type"] != match.group("kind"):
            return match.group(0)
        return f"{match.group('head')}{match.group('kind')}<{entry['element']}>"

    text = re.sub(r"(?m)^(?P<head>      (?:(?:public|private|protected|internal|static|override)\s+)+var\s+"
                  r"(?P<name>[\w$]+)\s*:\s*)(?P<kind>Array|StringMap|IntMap)<Dynamic>", declaration, text)

    methods = (table.get("locals") or {}) if class_name else {}
    params_table = (table.get("params") or {}) if class_name else {}
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        registers = {register: element for register, element
                     in (methods.get(f"{class_name}/{match.group(1)}") or {}).items()
                     if element not in WIDE_ELEMENTS and not element.startswith("Vector<")}
        skipped = {f"_loc{register}_" for cls, method, register in ELEMENT_TYPE_SKIPS
                   if cls == class_name and method == match.group(1)}
        for local in skipped:
            registers.pop(local[4:-1], None)
        head = text[i:body_open]
        params = {register: element for register, element
                  in ((params_table.get("methods") or {}).get(f"{class_name}/{match.group(1)}") or {}).items()
                  if register not in PARAM_ELEMENT_SKIPS.get((class_name, match.group(1)), ())}
        if params:
            params_open = text.find("(", match.start())
            head = (text[i:params_open]
                    + re.sub(r"(?P<head>\bparam(?P<reg>\d+)\s*:\s*)(?P<kind>Array|StringMap|IntMap)<Dynamic>(?![\w<])",
                             lambda m: (f"{m.group('head')}{m.group('kind')}<{params[m.group('reg')]}>"
                                        if m.group("reg") in params else m.group(0)),
                             text[params_open:close_paren])
                    + text[close_paren:body_open])
        if registers and not re.search(r"\bfunction\b", body):
            body = re.sub(r"(?P<head>\bvar\s+_loc(?P<reg>\d+)_\s*:\s*)(?P<kind>Array|StringMap|IntMap)<Dynamic>(?![\w<])",
                          lambda m: (f"{m.group('head')}{m.group('kind')}<{registers[m.group('reg')]}>"
                                     if m.group("reg") in registers else m.group(0)), body)

        def local_copy(copy: re.Match[str]) -> str:
            entry = fields.get(copy.group("field"))
            if not entry and not copy.group("receiver"):
                entry = class_fields.get(copy.group("field"))
            if (not entry or entry["type"] != copy.group("kind") or copy.group("local") in skipped
                    or re.search(rf"(?<![\w$.]){copy.group('local')}\s*=(?![=>])", body)):
                return copy.group(0)
            return f"{copy.group('head')}{copy.group('kind')}<{entry['element']}>{copy.group('tail')}"

        body = re.sub(r"(?P<head>\bvar\s+(?P<local>_loc\d+_)\s*:\s*)(?P<kind>Array|StringMap|IntMap)<Dynamic>"
                      r"(?P<tail>\s*=\s*(?P<receiver>(?:[A-Za-z_][\w$]*\.)*)(?P<field>[\w$]+)\s*;)", local_copy, body)
        out.append(head + body)
        i = body_close
    out.append(text[i:])
    return "".join(out)

def restore_double_literal_stores(text: str, class_name: str | None) -> str:
    table = load_element_types()
    methods = (table.get("double_stores") or {}) if table and class_name else {}
    int_owners = (table.get("double_store_int_owners") or {}) if methods else {}
    receiver_fields = (table.get("double_store_receiver_fields") or {}) if methods else {}
    if not methods:
        return text
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        stores = methods.get(f"{class_name}/{match.group(1)}")
        if match.start() < i or not stores:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        if re.search(r"\bfunction\b", body):
            continue
        params = text[text.find("(", match.start()) + 1:close_paren]

        def receiver_type(start: int, body: str = body, params: str = params) -> str | None:
            if start == 0 or body[start - 1] != ".":
                return class_name
            receiver = re.search(r"([A-Za-z_][\w$]*)$", body[:start - 1])
            if not receiver:
                return None
            if receiver.group(1) == "this":
                return class_name
            chained = receiver.start() > 0 and body[receiver.start() - 1] == "."
            declared = None if chained else (
                re.search(rf"\bvar\s+{re.escape(receiver.group(1))}\s*:\s*([\w.$]+)", body)
                or re.search(rf"(?<![\w$]){re.escape(receiver.group(1))}\s*:\s*([\w.$]+)", params))
            typ = declared.group(1) if declared else receiver_fields.get(receiver.group(1))
            if not typ:
                return None
            typ = typ.rsplit(".", 1)[-1]
            return "class_" + typ[6:] if typ.startswith("Class_") else typ

        for name, values in stores.items():
            blocked = set(int_owners.get(name, ()))
            for value in values:
                def spell(m: re.Match, name: str = name, value: str = value, blocked: set = blocked) -> str:
                    if blocked and receiver_type(m.start()) in blocked | {None}:
                        return m.group(0)
                    return f"{name}{m.group(1)}{value}.0"
                body = re.sub(rf"(?<![\w$]){re.escape(name)}(\s*=(?![=>])\s*){re.escape(value)}(?=\s*;)",
                              spell, body)
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return "".join(out)

_NUMERIC_LITERAL_RE = re.compile(
    r"(?<![\w$.])(-?)(0x[0-9a-fA-F]+|\d+\.\d*(?:[eE][+-]?\d+)?|\d+(?:[eE][+-]?\d+)?)(?![\w$.])")

_UNARY_MINUS_BEFORE_RE = re.compile(r"(?:[=(,?:\[+\-*/%<>!&|^{;]|\breturn|\bcase)\s*$")

def numeric_literal_tokens(body: str) -> list[tuple[float, int, int]]:
    text = body
    out = []
    for match in _NUMERIC_LITERAL_RE.finditer(text):
        digits = match.group(2)
        value = float(int(digits, 16)) if digits.lower().startswith("0x") else float(digits)
        if match.group(1) and _UNARY_MINUS_BEFORE_RE.search(text[:match.start()]):
            value = -value
        out.append((value, match.start(2), match.end(2)))
    return out

POSITIONAL_DOUBLE_LITERALS = True

def restore_double_literals(text: str, class_name: str | None) -> str:
    table = load_element_types()
    methods = (table.get("double_literals") or {}) if table and class_name and POSITIONAL_DOUBLE_LITERALS else {}
    if not methods:
        return text
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        entry = methods.get(f"{class_name}/{match.group(1)}")
        if match.start() < i or not entry:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        if re.search(r"\bfunction\b", body[1:]):
            continue
        body, protected = protect_noncode(body)
        tokens = numeric_literal_tokens(body)
        if [value for value, _start, _end in tokens] != entry["values"]:
            continue
        uints = set(entry.get("uints", ()))
        for index in sorted(set(entry["doubles"]) | uints, reverse=True):
            value, start, end = tokens[index]
            digits = body[start:end]
            if index in uints:
                if "." not in digits and "e" not in digits.lower() or digits.lower().startswith("0x"):
                    body = f"{body[:start]}{UINT_MARKER}{int(value)}{body[end:]}"
                continue
            if "." in digits or "e" in digits.lower() and not digits.lower().startswith("0x"):
                continue
            spelled = str(int(digits, 16)) if digits.lower().startswith("0x") else digits
            body = f"{body[:start]}{spelled}.0{body[end:]}"
        out.append(text[i:body_open] + restore_noncode(body, protected))
        i = body_close
    out.append(text[i:])
    return "".join(out)

UINT_MARKER = "000"

_UINT_MARKER_RE = re.compile(rf"(?:{re.escape(state.AS3_HELPER)}\.toUInt\({UINT_MARKER}(\d+)\)|(?<![\w.]){UINT_MARKER}(\d+)(?![\w.]))")

def restore_uint_literal_markers(text: str) -> str:
    if UINT_MARKER not in text:
        return text
    code, protected = protect_noncode(text)
    code = _UINT_MARKER_RE.sub(lambda m: f"{state.AS3_HELPER}.uintConst({int(m.group(1) or m.group(2))})", code)
    return restore_noncode(code, protected)

def restore_uint_constant_stores(text: str, class_name: str | None) -> str:
    table = load_element_types()
    methods = (table.get("uint_consts") or {}) if table and class_name else {}
    if not methods:
        return text
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        consts = methods.get(f"{class_name}/{match.group(1)}")
        if match.start() < i or not consts:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        if re.search(r"\bfunction\b", body):
            continue
        for value, count in consts.items():
            store = re.compile(rf"(?<![=!<>+\-*/%&|^])(=\s*)(?:{re.escape(state.AS3_HELPER)}\.toUInt\({re.escape(value)}\)"
                               rf"|{re.escape(value)})(?=\s*;)")
            if len(store.findall(body)) == count:
                body = store.sub(lambda m, value=value: f"{m.group(1)}{state.AS3_HELPER}.uintConst({value})", body)
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return "".join(out)

def cast_container_element_stores(text: str, class_name: str | None = None) -> str:
    table = load_element_types()
    if not state.ELEMENT_TYPED_CONTAINERS or not table:
        return text
    fields = table.get("fields") or {}
    span, protected = protect_noncode(text)
    typed_local = re.compile(r"\bvar\s+(_loc\d+_)\s*:\s*(?:Array|StringMap|IntMap)<(?!Dynamic>)")
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+[A-Za-z_]\w*\s*\(", span):
        if match.start() < i:
            continue
        close_paren = find_matching_right(span, span.find("(", match.start()))
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in span[close_paren:body_open]:
            continue
        body = span[body_open:body_close]
        for local in sorted(set(typed_local.findall(body))):
            body = _cast_container_stores(body, local)
        out.append(span[i:body_open] + body)
        i = body_close
    out.append(span[i:])
    span = "".join(out)
    for name in sorted(fields):
        if name in span:
            span = _cast_container_stores(span, rf"(?:[A-Za-z_][\w$]*\.)*{re.escape(name)}")
    for key, entry in sorted((table.get("class_fields") or {}).items()):
        name = key.split("/", 1)[1]
        if entry["class"] == class_name and name in span:
            span = _cast_container_stores(span, rf"(?:this\.)?{re.escape(name)}")
    span = _cast_container_arguments(span, (table.get("params") or {}).get("calls") or {})
    return restore_noncode(span, protected)

def _cast_container_arguments(span: str, calls: dict[str, list[str]]) -> str:
    if not calls:
        return span
    pattern = re.compile(r"(?<![\w$])(" + "|".join(re.escape(name) for name in sorted(calls)) + r")\(")
    out: list[str] = []
    i = 0
    for match in pattern.finditer(span):
        if match.start() < i or re.search(r"\bfunction\s+$", span[max(0, match.start() - 20):match.start()]):
            continue
        open_paren = match.end() - 1
        close_paren = find_matching_right(span, open_paren)
        if close_paren < 0:
            continue
        args = split_top_level_commas(span[open_paren + 1:close_paren])
        changed = False
        for register in calls[match.group(1)]:
            index = int(register) - 1
            if index >= len(args):
                continue
            value = args[index].strip()
            if not value or value == "null" or value.startswith(("new ", "[", "cast ", "cast(")):
                continue
            lead = args[index][:len(args[index]) - len(args[index].lstrip())]
            args[index] = f"{lead}cast ({value})"
            changed = True
        if changed:
            out.append(span[i:open_paren + 1] + ",".join(args))
            i = close_paren
    out.append(span[i:])
    return "".join(out)

UNINIT_DECL_RE = re.compile(
    r"(?P<head>[ \t]*var\s+_loc(?P<reg>\d+)_\s*:\s*)(?:\*\s*=\s*null\s+as\s+(?P<ref>[A-Za-z_][\w.]*(?:\.<[^;\n=]+>)?)"
    r"|(?P<typed>\*|[A-Za-z_][\w.]*(?:\.<[^;\n=]+>)?)\s*=\s*(?P<value>null|NaN|false|0))\s*;"
)

UNINIT_HOISTED_SKIPS = {
    ('class_79', 'method_7724', '_loc14_'),
    ('class_423', 'method_8162', '_loc3_'),
    ('class_715', 'Initialize', '_loc7_'),
    ('class_74', 'method_8965', '_loc6_'),
    ('class_123', 'method_2080', '_loc7_'),
    ('class_666', 'method_1299', '_loc10_'),
    ('class_666', 'method_490', '_loc3_'),
    ('class_698', 'method_1813', '_loc3_'),
    ('CostumeType', 'method_7242', '_loc3_'),
    ('class_182', 'method_1998', '_loc5_'),
    ('class_525', 'method_4838', '_loc5_'),
    ('class_529', 'OnInitDisplay', '_loc5_'),
    ('ControllerMappingType', 'method_8682', '_loc8_'),
}

UNINIT_PRIMITIVES = {("Number", "NaN"): "nan", ("Boolean", "false"): "false", ("int", "0"): "int",
                     ("uint", "0"): "uint"}

def uninitialize_hoisted_locals(text: str) -> str:
    table = load_hoisted_locals()
    if not table:
        return text
    span, protected = protect_noncode(text)
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in span[close_paren:body_open]:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        out.append(span[i:body_open + 1])
        body = span[body_open + 1:body_close]
        registers = table.get(f"{class_name}/{match.group(1)}") or {}
        skipped = {local[4:-1] for cls, method, local in SINK_HOISTED_SKIPS | UNINIT_HOISTED_SKIPS
                   if cls == class_name and method == match.group(1)}
        if registers and not re.search(r"\bfunction\b", body):
            body = _uninitialize_hoisted_body(body, registers, span[paren + 1:close_paren], skipped,
                                              (class_name, match.group(1)) not in RESCOPE_HOISTED_SKIPS)
        out.append(body)
        i = body_close

def _uninitialize_hoisted_body(body: str, registers: dict[str, str], params: str = "",
                               skipped: set[str] = frozenset(), rescope: bool = True) -> str:
    original = body
    pos = 1 if body.startswith("\n") else 0
    edits: list[tuple[int, int, str]] = []
    moves: list[tuple[int, str]] = []
    while True:
        other = LEADING_VAR_RE.match(body, pos)
        if not other:
            break
        reg = re.match(r"[ \t]*var\s+_loc(\d+)_\s*:", other.group(0))
        kind = registers.get(reg.group(1)) if reg else None
        if kind is not None and reg.group(1) in skipped:
            return original
        decl = UNINIT_DECL_RE.match(body, pos)
        if kind is not None and not (decl and decl.end() <= other.end()):
            return original
        if kind is not None:
            if decl.group("ref"):
                type_name = decl.group("ref")
                ok = type_name.split(".<", 1)[0].rsplit(".", 1)[-1] == kind
            else:
                type_name = decl.group("typed")
                value = decl.group("value")
                ok = (UNINIT_PRIMITIVES.get((type_name, value)) == kind if value != "null"
                      else type_name.split(".<", 1)[0].rsplit(".", 1)[-1] == kind)
            if ok and decl.group("ref") and _stores_other_typed_local(body, f"_loc{decl.group('reg')}_",
                                                                     type_name, params):
                ok = False
            if ok and _maybe_read_unstored(body, f"_loc{decl.group('reg')}_", decl.end()):
                ok = False
            if ok and _first_use_at_top_level(body, f"_loc{decl.group('reg')}_", decl.end()):
                if RESCOPE_HOISTED_LOCALS and rescope:
                    rescoped = _rescope_hoisted_body(original, registers, int(decl.group("reg")), params, skipped)
                    if rescoped is not None:
                        return rescoped
                if ELSE_WRAP_HOISTED_LOCALS and rescope:
                    wrapped = _else_wrap_hoisted_body(original, registers, params, skipped)
                    if wrapped is not None:
                        return wrapped
                ok = False
            if ok:
                mark = state.HOISTED_MARK if decl.group("ref") or (decl.group("value") == "null" and kind != "*") else ""
                targets = _try_block_declarations(body, decl) if TRY_SCOPE_HOISTED_LOCALS else None
                if targets:
                    for at, indent in targets:
                        moves.append((at, f"{indent}var _loc{decl.group('reg')}_:{type_name}{mark};\n"))
                    line_end = body.find("\n", decl.end())
                    edits.append((decl.start(), line_end + 1 if line_end >= 0 else decl.end(), ""))
                else:
                    edits.append((decl.start(), decl.end(), f"{decl.group('head')}{type_name}{mark};"))
            elif kind not in ("uint", "*"):
                return original
        pos = other.end()
    for start, replacement in sorted(moves, key=lambda move: move[0], reverse=True):
        body = body[:start] + replacement + body[start:]
    for start, end, replacement in reversed(edits):
        body = body[:start] + replacement + body[end:]
    return body

TRY_SCOPE_HOISTED_LOCALS = True

_TRY_HEAD_RE = re.compile(r"(?:^|\n)[ \t]*(?:try|catch\s*\([^()\n]*\))$")

class _NamedAt:

    def __init__(self, name: str, end: int) -> None:
        self._name, self._end = name, end

    def group(self, key: str) -> str | None:
        return self._name if key == "name" else None

    def end(self) -> int:
        return self._end

def _try_block_declarations(body: str, decl: re.Match[str]) -> list[tuple[int, str]] | None:
    name = f"_loc{decl.group('reg')}_"
    refs = [m.start() for m in re.finditer(rf"(?<![\w$.]){name}(?![\w$])", body) if m.start() >= decl.end()]
    if not refs:
        return None
    groups: list[int] = []
    for ref in refs:
        block = _enclosing_block(body, ref)
        while block >= 0 and not _TRY_HEAD_RE.search(body[:block].rstrip()):
            block = _enclosing_block(body, block)
        if block < 0:
            return None
        if groups and groups[-1] == block:
            continue
        if block in groups:
            return None
        groups.append(block)
    declarations = []
    for block in groups:
        close = find_matching_right(body, block)
        if close < 0:
            return None
        declaration = _common_block_declaration(body[block:close + 1], _NamedAt(name, 0))
        if declaration is None:
            return None
        declarations.append((block + declaration[0], declaration[1]))
    return declarations

def _maybe_read_unstored(body: str, name: str, start: int) -> bool:
    word = rf"(?<![\w$.]){re.escape(name)}(?![\w$])"
    refs = [m.start() for m in re.finditer(word, body) if m.start() >= start]
    if not refs:
        return False

    def stores_first(index: int) -> bool:
        line_start = body.rfind("\n", 0, index) + 1
        line_end = body.find("\n", index)
        line = body[line_start:line_end if line_end >= 0 else len(body)]
        store = re.match(rf"^[ \t]*{re.escape(name)}\s*=(?!=)\s*(.+);[ \t]*$", line)
        return bool(store) and not re.search(word, store.group(1))

    if not stores_first(refs[0]):
        return True
    block = _enclosing_block(body, refs[0])
    while block >= 0:
        close = find_matching_right(body, block)
        if close < 0:
            return True
        if refs[-1] > close:
            head = body[:block].rstrip().rsplit("\n", 1)[-1]
            if not re.search(r"^\s*if\s*\(.*\)\s*$", head):
                return _maybe_read_unstored(body, name, close + 1)
            after = re.match(r"\s*else\s*\{", body[close + 1:])
            if not after:
                return _maybe_read_unstored(body, name, close + 1)
            else_open = close + after.end()
            else_close = find_matching_right(body, else_open)
            if else_close < 0:
                return True
            first_else = next((r for r in refs if r > else_open), None)
            if first_else is None or first_else > else_close:
                return _maybe_read_unstored(body, name, else_close + 1)
            if _enclosing_block(body, first_else) != else_open or not stores_first(first_else):
                return _maybe_read_unstored(body, name, else_open + 1)
            close = else_close
            if refs[-1] <= close:
                return False
        block = _enclosing_block(body, block)
    return False

def _first_use_at_top_level(body: str, name: str, start: int) -> bool:
    first = re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", body[start:])
    return bool(first) and _enclosing_block(body, start + first.start()) < 0

RESCOPE_HOISTED_LOCALS = True

RESCOPE_HOISTED_SKIPS = {
    ('class_104', 'method_4034'),
    ('class_526', 'method_5381'),
    ('class_713', 'method_4023'),
}

ELSE_WRAP_HOISTED_LOCALS = True

_ENDS_RETURN_RE = re.compile(r"^[ \t]*(?:return|throw)\b[^\n]*;[ \t]*$")

def _else_wrap_hoisted_body(body: str, registers: dict[str, str], params: str = "",
                            skipped: set[str] = frozenset()) -> str | None:
    pos = 1 if body.startswith("\n") else 0
    unlisted: list[str] = []
    while True:
        other = LEADING_VAR_RE.match(body, pos)
        if not other:
            break
        reg = re.match(r"[ \t]*var\s+_loc(\d+)_\s*:", other.group(0))
        if reg and reg.group(1) not in registers:
            unlisted.append(f"_loc{reg.group(1)}_")
        pos = other.end()
    first_uses = [first.start() + pos for name in unlisted
                  if (first := re.search(rf"(?<![\w$.]){name}(?![\w$])", body[pos:]))]
    candidates: list[int] = []
    for match in re.finditer(r"^[ \t]*if\s*\(", body[pos:], re.M):
        index = pos + match.start()
        if _enclosing_block(body, index + len(match.group(0))) >= 0:
            continue
        line_end = body.find("\n", index)
        brace = re.match(r"[^\n]*\n[ \t]*\{", body[index:])
        if line_end < 0 or not brace:
            continue
        open_index = index + brace.end() - 1
        close = find_matching_right(body, open_index)
        if close < 0 or re.match(r"\s*else\b", body[close + 1:]):
            continue
        inner = body[open_index + 1:close].rstrip()
        last = inner.rsplit("\n", 1)[-1]
        if not _ENDS_RETURN_RE.match(last) or _enclosing_block(body, open_index + 1 + len(inner) - 1) != open_index:
            continue
        candidates.append(close)
    for close in reversed(candidates):
        rest = body[close + 1:]
        if not rest.strip() or any(use > close for use in first_uses):
            continue
        if any(_enclosing_block(rest, m.start()) < 0 for m in re.finditer(r"^[ \t]*var\b", rest, re.M)):
            continue
        indent = re.match(r"[ \t]*", body[body.rfind("\n", 0, close) + 1:]).group(0)
        tail = rest.rstrip()
        trailing = rest[len(tail):]
        lines = [("   " + line if line.strip() else line) for line in tail.lstrip("\n").split("\n")]
        wrapped = (body[:close + 1] + f"\n{indent}else\n{indent}{{\n" + "\n".join(lines)
                   + f"\n{indent}}}" + trailing)
        result = _uninitialize_hoisted_body(wrapped, registers, params, skipped, rescope=False)
        if result != wrapped:
            return result
    return None

_HEADER_RE = re.compile(r"^[ \t]*(?:if|else|while|for|switch|try|catch|finally|with)\b")

_CHAIN_RE = re.compile(r"\s*(?:else\b[^\n{]*|catch\s*\([^\n]*\)|finally)\s*\{")

def _rescope_hoisted_body(body: str, registers: dict[str, str], first: int, params: str = "",
                          skipped: set[str] = frozenset()) -> str | None:
    if re.search(r"^[ \t]*do[ \t]*$", body, re.M):
        return None
    pos = 1 if body.startswith("\n") else 0
    moved: dict[str, str] = {}
    kept_kinds: list[str] = []
    cut: list[tuple[int, int]] = []
    while True:
        other = LEADING_VAR_RE.match(body, pos)
        if not other:
            break
        reg = re.match(r"[ \t]*var\s+_loc(\d+)_\s*:", other.group(0))
        if reg and int(reg.group(1)) >= first:
            decl = UNINIT_DECL_RE.match(body, pos)
            if not decl or decl.end() > other.end() or reg.group(1) in skipped:
                return None
            moved[f"_loc{reg.group(1)}_"] = decl.group("ref") or decl.group("typed")
            cut.append((other.start(), other.end()))
        elif reg and reg.group(1) in registers:
            kept_kinds.append(registers[reg.group(1)])
        pos = other.end()
    text = body
    for start, end in reversed(cut):
        text = text[:start] + text[end:]
    start = pos - sum(end - begin for begin, end in cut)

    def line_of(index: int) -> tuple[int, int]:
        line_end = text.find("\n", index)
        return text.rfind("\n", 0, index) + 1, line_end if line_end >= 0 else len(text)

    def is_store(name: str, index: int) -> bool:
        line_start, line_end = line_of(index)
        store = re.match(rf"^[ \t]*{re.escape(name)}\s*=(?!=)\s*(.+);[ \t]*$", text[line_start:line_end])
        return (bool(store) and line_start + len(store.group(0)) - len(store.group(0).lstrip()) == index
                and not re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", store.group(1)))

    def plain_block(brace: int) -> bool:
        line_start, line_end = line_of(brace)
        if text[line_start:line_end].strip() != "{":
            return False
        header = text[:line_start].rstrip().rsplit("\n", 1)[-1]
        return not re.match(r"\s*switch\b", header)

    def statement_end(index: int) -> int:
        outer = None
        block = _enclosing_block(text, index)
        while block >= 0:
            outer = block
            block = _enclosing_block(text, block)
        if outer is None:
            line_start, line_end = line_of(index)
            if not _HEADER_RE.match(text[line_start:line_end]):
                return line_end
            brace = re.match(r"\s*\{", text[line_end:])
            if not brace:
                return -1
            outer = line_end + brace.end() - 1
        close = find_matching_right(text, outer)
        while close >= 0:
            chain = _CHAIN_RE.match(text, close + 1)
            if not chain:
                return close + 1
            close = find_matching_right(text, chain.end() - 1)
        return -1

    segments: dict[str, list[tuple[int, int | None]]] = {}
    for name in moved:
        uses = [m.start() for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", text)
                if m.start() >= start]
        if not uses:
            return None
        found: list[tuple[int, int | None]] = []
        i = 0
        while i < len(uses):
            use = uses[i]
            if not is_store(name, use):
                return None
            block = _enclosing_block(text, use)
            if block >= 0:
                if not plain_block(block) or (i and uses[i - 1] > block):
                    return None
                close = find_matching_right(text, block)
                while i < len(uses) and uses[i] < close:
                    i += 1
                found.append((use, None))
                continue
            end = statement_end(use)
            i += 1
            while i < len(uses):
                if uses[i] >= end and is_store(name, uses[i]):
                    break
                if uses[i] >= end:
                    end = statement_end(uses[i])
                if end < 0:
                    return None
                i += 1
            found.append((use, end))
        if any(end is None for _, end in found) != (name[4:-1] in registers):
            return None
        segments[name] = found
    groups: list[list[int]] = []
    for begin, end in sorted((line_of(use)[0], end) for found in segments.values()
                             for use, end in found if end is not None):
        if groups and begin < groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([begin, end])
    for found in segments.values():
        for (use, end), (next_use, _) in zip(found, found[1:]):
            if end is not None and any(b <= use < e and next_use < e for b, e in groups):
                return None
    edits: list[tuple[int, int, int, str]] = []
    for begin, end in groups:
        indent = re.match(r"[ \t]*", text[begin:]).group(0)
        edits.append((begin, 0, begin, f"{indent}{{\x01\n"))
        edits.append((end, 0, end, f"\n{indent}}}\x02"))
    for name, found in segments.items():
        for use, _ in found:
            assign = re.compile(rf"{re.escape(name)}\s*=").match(text, use)
            edits.append((use, 1, assign.end(), f"var {name}:{moved[name]} ="))
    for begin, _, end, replacement in sorted(edits, reverse=True):
        text = text[:begin] + replacement + text[end:]
    lines = text.split("\n")
    inside = False
    for index, line in enumerate(lines):
        if line.endswith("\x01"):
            lines[index] = line[:-1]
            inside = True
        elif inside:
            if line.endswith("\x02"):
                lines[index] = line[:-1]
                inside = False
            elif line.strip():
                lines[index] = "   " + line
    text = "\n".join(lines)
    rest = {reg: kind for reg, kind in registers.items() if int(reg) < first}
    result = _uninitialize_hoisted_body(text, rest, params, skipped, rescope=False)
    if result == text and any(kind not in ("uint", "*") for kind in kept_kinds):
        return None
    return result

def _stores_other_typed_local(body: str, name: str, type_name: str, params: str) -> bool:
    for match in re.finditer(rf"(?<![\w$.]){re.escape(name)}\s*=(?!=)\s*(_loc\d+_|param\d+)\s*;", body):
        source = match.group(1)
        typed = re.search(rf"\bvar\s+{source}\s*:\s*(?:\*\s*=\s*null\s+as\s+)?([^=;\s]+)", body)
        typed = typed or re.search(rf"(?<![\w$]){source}\s*:\s*([^,)=\s]+)", params)
        if not typed or typed.group(1) != type_name:
            return True
    return False

def original_field_init_order(class_name: str | None) -> list[str]:
    if not class_name:
        return []
    table = load_field_init_order()
    if class_name in table:
        return table[class_name]
    match = re.fullmatch(r"Class_(\d+)", class_name)
    return table.get(f"class_{match.group(1)}", []) if match else []

CHAINED_FIELD_INITIALIZERS = True

def field_init_predecessor(order: list[str], name: str, expr: str = "") -> str | None:
    if order.count(name) != 1:
        return None
    index = order.index(name)
    chain = []
    rest = expr
    while CHAINED_FIELD_INITIALIZERS:
        link = re.match(r"(?:[A-Za-z_]\w*\()*([A-Za-z_]\w*) = (?!=)", rest)
        if not link:
            break
        chain.append(link.group(1))
        rest = rest[link.end():]
    if chain:
        if order[max(0, index - len(chain)):index] != chain[::-1]:
            return None
        index -= len(chain)
    if index == 0 or order.count(order[index - 1]) != 1:
        return None
    return order[index - 1]

FIELD_INIT_RECEIVER_ANCHORS = True

def field_init_anchor(ctor_body: str, name: str, indent: str | None = None) -> re.Match[str] | None:
    lead = re.escape(indent) if indent is not None else r"[ \t]+"
    receiver = r"(?:[A-Za-z_]\w*\.)*" if FIELD_INIT_RECEIVER_ANCHORS else ""
    stores = list(re.finditer(rf"(?m)^{lead}{receiver}{re.escape(name)} = [^\n]*;[ \t]*$", ctor_body))
    if indent is not None:
        stores = [m for m in stores if not ctor_body[m.start() + len(indent)].isspace()]
    return stores[0] if len(stores) == 1 else None

def field_init_is_first(order: list[str], name: str, expr: str) -> bool:
    if order.count(name) != 1:
        return False
    chain = len(re.findall(r"(?:^|[(=] ?)([A-Za-z_]\w*) = (?!=)", expr))
    return order.index(name) == chain and field_init_predecessor(order, name, expr) is None

def place_field_initializers(ctor_body: str, moved: list[tuple[str, str]], order: list[str],
                             default_indent: str | None = None):
    first = re.search(r"(?m)^([ \t]+)\S", ctor_body)
    if not first and default_indent is None:
        return ctor_body, moved
    indent = first.group(1) if first else default_indent
    pending = list(moved)
    leading: list[tuple[str, str]] = []
    if CHAINED_FIELD_INITIALIZERS and not re.search(r"\bsuper\s*\(", ctor_body):
        for item in list(pending):
            if field_init_is_first(order, *item):
                ctor_body = f"\n{indent}{item[0]} = {item[1]};" + ctor_body
                pending.remove(item)
                break
    progress = True
    while pending and progress:
        progress = False
        for item in list(pending):
            name, expr = item
            before = field_init_predecessor(order, name, expr)
            if before is None:
                continue
            store = field_init_anchor(ctor_body, before, indent)
            if store is None:
                continue
            ctor_body = ctor_body[:store.end()] + f"\n{indent}{name} = {expr};" + ctor_body[store.end():]
            pending.remove(item)
            progress = True
    for item in moved:
        if item in pending:
            leading.append(item)
    return ctor_body, leading

def add_default_constructor(text: str, class_name: str | None, class_extends: bool = False) -> str:
    if not class_name:
        return text
    class_match = re.search(rf"\bclass\s+{re.escape(class_name)}\b[^\{{]*\{{", text)
    if not class_match:
        return text
    class_open = text.find("{", class_match.start())
    class_close = find_matching_right(text, class_open)
    if class_close < 0:
        return text
    body = text[class_open + 1:class_close]
    if re.search(r"\bfunction\s+new\s*\(", body):
        return text
    indent = line_indent(text, class_open) + "   "
    super_call = "\n" + indent + "   super();" if class_extends else ""
    ctor = f"\n{indent}public function new()\n{indent}{{{super_call}\n{indent}}}\n"
    return text[:class_open + 1] + ctor + body + text[class_close:]

def add_known_interface_dynamic_members(text: str, class_name: str | None) -> str:
    if class_name not in {"class_122", "Class_122"} or "interface Class_122" not in text or "mHeldByPower" in text:
        return text
    class_match = re.search(r"\binterface\s+Class_122\b[^\{]*\{", text)
    if not class_match:
        return text
    class_open = text.find("{", class_match.start())
    indent = line_indent(text, class_open) + "   "
    return text[:class_open + 1] + f"\n{indent}var mHeldByPower:Class_5;\n" + text[class_open + 1:]

def normalize_primitive_null_defaults(text: str) -> str:
    def one(span: str) -> str:
        span = re.sub(r"(:\s*(?:UInt|Int|Float)\s*=\s*)null\b", r"\g<1>0", span)
        span = re.sub(r"(:\s*Bool\s*=\s*)null\b", r"\g<1>false", span)
        return span

    return transform_code(text, one)

QUALIFIED_INITIALIZERS_STAY = True

def instance_initializer_needs_constructor(expr: str) -> bool:
    if "this" in expr:
        return True
    member = r"(?<![\w.])(?:var|m)[A-Za-z0-9_]*\b" if QUALIFIED_INITIALIZERS_STAY else r"\b(?:var|m)[A-Za-z0-9_]*\b"
    if re.search(member, expr):
        return True
    if re.search(r"=\s*", expr):
        return True
    return False
