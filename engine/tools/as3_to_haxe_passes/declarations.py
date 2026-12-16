from __future__ import annotations

from pathlib import Path
import re

from . import audited_tables, hoisting, lexer, state
from .hoisting import _common_block_declaration, haxe_type
from .lexer import _block_keyword, _enclosing_block, find_matching_left, find_matching_right, line_indent, protect_noncode, restore_noncode, skip_space_right, split_code, split_top_level_commas, transform_code
from .state import movieclip_api


UNWRAP_BOOL_STRING_CONCATS = True

def unwrap_bool_string_concats(text: str) -> str:
    if not UNWRAP_BOOL_STRING_CONCATS:
        return text
    span, protected = protect_noncode(text)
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
        if not re.search(r"\bfunction\b", body):
            bools = (set(re.findall(r"([A-Za-z_$][\w$]*)\s*:\s*Boolean\b", span[paren:close_paren]))
                     | set(re.findall(r"\bvar\s+([A-Za-z_$][\w$]*)\s*:\s*Boolean\b", body)))
            def unwrap(m: re.Match) -> str:
                literal, empty, name = protected[int(m.group(2))], protected[int(m.group(3))], m.group(4)
                if name in bools and literal.startswith('"') and empty == '""':
                    return m.group(1) + name
                return m.group(0)
            body = re.sub(r"(__AS3_NONCODE_(\d+)__\s*\+\s*)\(__AS3_NONCODE_(\d+)__\s*\+\s*([A-Za-z_$][\w$]*)\)",
                          unwrap, body)
        out.append(body)
        i = body_close

INLINE_POSTFIX_INDEX_TEMPS = True

_NAME_CHAIN = r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"

POSTFIX_INDEX_TEMP_RE = re.compile(
    r"(?m)^((?:[ \t]*var _temp_\d+:\*\s*=\s*[^;\n]+;\n)+)"
    r"([ \t]*([A-Za-z_$][\w$]*) = \(([A-Za-z_$][\w$]*) = \3\) [+-] 1;\n)"
    rf"([ \t]*(?:{_NAME_CHAIN}\s*=\s*)?)([^\n]*)")

_PURE_TEMP_VALUE_RE = re.compile(
    rf"^(?:{_NAME_CHAIN}|\"[^\"\\\n]*\"|-?\d+(?:\.\d+)?|true|false|null)$")

def inline_postfix_index_temps(text: str) -> str:
    if not INLINE_POSTFIX_INDEX_TEMPS:
        return text

    def body_pass(body: str) -> str:
        def replace(m: re.Match) -> str:
            decls = re.findall(r"var (_temp_\d+):\*\s*=\s*([^;\n]+);", m.group(1))
            index_local, temp_local, rest = m.group(3), m.group(4), m.group(6)
            for temp, value in decls:
                value = value.strip()
                names = set(re.findall(r"[A-Za-z_$][\w$]*", re.sub(r"\"[^\"]*\"", "", value)))
                if (not _PURE_TEMP_VALUE_RE.match(value) or index_local in names or temp_local in names
                        or "_temp_" in value):
                    return m.group(0)
                if len(re.findall(rf"(?<![\w$]){re.escape(temp)}(?![\w$])", body)) != 2:
                    return m.group(0)
            temps = [temp for temp, _value in decls]
            values = {temp: value.strip() for temp, value in decls}
            if len(temps) == 1 and rest.startswith(f"{temps[0]}[{temp_local}]"):
                return f"{m.group(2)}{m.group(5)}{values[temps[0]]}{rest[len(temps[0]):]}"
            callee = re.match(rf"({_NAME_CHAIN})\(", rest)
            if callee and not callee.group(1).startswith("_temp_"):
                if {index_local, temp_local} & set(callee.group(1).split(".")):
                    return m.group(0)
                head, args = callee.group(0), temps
            else:
                receiver = re.match(rf"({temps[0]})\.[A-Za-z_$][\w$]*\(", rest)
                if not receiver:
                    return m.group(0)
                head, args = values[temps[0]] + receiver.group(0)[len(temps[0]):], temps[1:]
            prefix = callee.group(0) if callee and head == callee.group(0) else receiver.group(0)
            expected = prefix + "".join(f"{temp}," for temp in args) + temp_local
            if not re.match(re.escape(expected) + r"[,)]", rest):
                return m.group(0)
            inlined = head + "".join(f"{values[temp]}," for temp in args) + temp_local
            return f"{m.group(2)}{m.group(5)}{inlined}{rest[len(expected):]}"
        return POSTFIX_INDEX_TEMP_RE.sub(replace, body)

    span, protected = protect_noncode(text)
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
        if not re.search(r"\bfunction\b", body):
            body = body_pass(body)
        out.append(body)
        i = body_close

INLINE_CALL_SPILL_TEMPS = True

CALL_SPILL_TEMP_RE = re.compile(
    r"(?m)^((?:[ \t]*var _temp_\d+:\*\s*=\s*[^;\n]+;\n)+)"
    rf"([ \t]*(?:[A-Za-z_$][\w$]*\s*=\s*)?)(_temp_\d+)\.([A-Za-z_$][\w$]*)\(([^\n]*)")

COMPOUND_SPILL_TEMP_RE = re.compile(
    r"(?m)^([ \t]*)var (_temp_\d+):\*\s*=\s*([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+);\n[ \t]*\2"
    r"(\.[A-Za-z_$][\w$]*\s*(?:[-+*/%|&^]|<<|>>>?)=(?!=)[^\n]*)$")

def inline_call_spill_temps(text: str) -> str:
    if not INLINE_CALL_SPILL_TEMPS:
        return text

    def body_pass(body: str) -> str:
        def replace(m: re.Match) -> str:
            decls = [(temp, value.strip()) for temp, value in
                     re.findall(r"var (_temp_\d+):\*\s*=\s*([^;\n]+);", m.group(1))]
            if decls[0][0] != m.group(3):
                return m.group(0)
            for temp, value in decls:
                if "_temp_" in value:
                    return m.group(0)
                if len(re.findall(rf"(?<![\w$]){re.escape(temp)}(?![\w$])", body)) != 2:
                    return m.group(0)
            if not _PURE_TEMP_VALUE_RE.match(decls[0][1]):
                decls[0] = (decls[0][0], f"({decls[0][1]})")
            expected = ",".join(temp for temp, _value in decls[1:])
            args = m.group(5)
            if expected and not re.match(re.escape(expected) + r"[,)]", args):
                return m.group(0)
            inlined = ",".join(value for _temp, value in decls[1:])
            return f"{m.group(2)}{decls[0][1]}.{m.group(4)}({inlined}{args[len(expected):]}"
        def compound(m: re.Match) -> str:
            if len(re.findall(rf"(?<![\w$]){m.group(2)}(?![\w$])", body)) != 2:
                return m.group(0)
            return f"{m.group(1)}{m.group(3)}{m.group(4)}"
        body = COMPOUND_SPILL_TEMP_RE.sub(compound, body)
        return CALL_SPILL_TEMP_RE.sub(replace, body)

    span, protected = protect_noncode(text)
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
        if not re.search(r"\bfunction\b", body):
            body = body_pass(body)
        out.append(body)
        i = body_close

CHAIN_ASSIGN_RE = re.compile(
    r"^[ \t]*[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)+\s*=\s*[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)+\s*=(?!=)[^;\n]*;[ \t]*\n",
    re.M,
)

CHAIN_TEMP_DECL_RE = re.compile(r"[ \t]*var\s+_loc(?P<reg>\d+)_\s*:\s*Number\s*(?:=\s*NaN\s*)?;[ \t]*\n")

STATIC_INCREMENT_STATEMENT_RE = re.compile(
    r"^[ \t]*+(?!\+\+|--)[^\n]*(?<![\w$.])(?:\+\+|--)(?:[A-Z]\w*|class_\d+)\.[A-Za-z_$][\w$]*[^\n]*;[ \t]*\n",
    re.M,
)

STATIC_INCREMENT_TEMP_DECL_RE = re.compile(r"[ \t]*var\s+_loc(?P<reg>\d+)_\s*:\s*uint\s*(?:=\s*0\s*)?;[ \t]*\n")

TEMP_REGISTER_KINDS = (
    (CHAIN_TEMP_DECL_RE, CHAIN_ASSIGN_RE),
    (STATIC_INCREMENT_TEMP_DECL_RE, STATIC_INCREMENT_STATEMENT_RE),
)

def sink_chain_temp_locals(text: str) -> str:
    span, protected = protect_noncode(text)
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
        if not re.search(r"\bfunction\b", body):
            body = _sink_chain_temp_body(body)
        out.append(body)
        i = body_close

def _brace_blocks(body: str) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    stack: list[int] = []
    for index, ch in enumerate(body):
        if ch == "{":
            stack.append(index)
        elif ch == "}" and stack:
            pairs.append((stack.pop(), index))
    return sorted(pairs)

def _statement_block(body: str, open_index: int) -> bool:
    head = body[:open_index].rstrip()
    if re.search(r"\b(?:else|try|finally|do)$", head):
        return True
    if not head.endswith(")"):
        return False
    left = find_matching_left(head, len(head) - 1)
    return left >= 0 and re.search(r"\b(?:if|catch|while|for)\s*$", head[:left]) is not None

def _sink_chain_temp_body(body: str) -> str:
    for decl_re, statement_re in TEMP_REGISTER_KINDS:
        sunk = _sink_temp_register_body(body, decl_re, statement_re)
        if sunk != body:
            return sunk
    return body

def _sink_temp_register_body(body: str, decl_re: re.Pattern[str], statement_re: re.Pattern[str]) -> str:
    pos = 1 if body.startswith("\n") else 0
    decls: list[tuple[int, re.Match[str]]] = []
    while True:
        other = hoisting.LEADING_VAR_RE.match(body, pos)
        if not other:
            break
        reg = re.match(r"[ \t]*var\s+_loc(\d+)_\s*:", other.group(0))
        if not reg:
            return body
        decls.append((int(reg.group(1)), other))
        pos = other.end()
    temps = [(reg, m) for reg, m in decls
             if decl_re.fullmatch(m.group(0)) and len(re.findall(rf"\b_loc{reg}_\b", body)) == 1]
    if len(temps) != 1:
        return body
    temp, temp_decl = temps[0]
    chain = statement_re.search(body, pos)
    if not chain:
        return body
    for found in re.finditer(r"\bvar\s+_loc(\d+)_\b", body[pos:]):
        reg = int(found.group(1))
        if (reg < temp) != (pos + found.start() < chain.start()):
            return body
    blocks = _brace_blocks(body)

    def innermost(start: int, end: int) -> tuple[int, int]:
        inside = [(o, c) for o, c in blocks if o < start and end <= c]
        return inside[-1] if inside else (-1, len(body))

    chain_block = innermost(chain.start(), chain.end())
    if chain_block[0] >= 0 and not _statement_block(body, chain_block[0]):
        return body
    inserts: list[tuple[int, int, str]] = []
    for reg, m in decls:
        if reg <= temp:
            continue
        refs = [ref.start() for ref in re.finditer(rf"\b_loc{reg}_\b", body) if not m.start() <= ref.start() < m.end()]
        if not refs or refs[0] < chain.end():
            return body
        block = innermost(refs[0], refs[-1] + 1)
        if block == chain_block:
            at = chain.end()
            indent = re.match(r"[ \t]*", chain.group(0)).group(0)
        elif block[0] > chain.end() and _statement_block(body, block[0]):
            line_end = body.find("\n", block[0])
            if line_end < 0 or body[block[0] + 1:line_end].strip():
                return body
            at = line_end + 1
            first_line = re.match(r"[ \t]*", body[at:]).group(0)
            indent = first_line
        else:
            return body
        inserts.append((at, reg, indent + m.group(0).lstrip(" \t")))
    if [at for at, _reg, _text in inserts] != sorted(at for at, _reg, _text in inserts):
        return body
    removed = {temp_decl.start()} | {m.start() for reg, m in decls if reg > temp}
    cuts = sorted([(m.start(), m.end(), "") for _reg, m in decls if m.start() in removed]
                  + [(at, at, text) for at, _reg, text in inserts])
    result = []
    last = 0
    for start, end, text in cuts:
        result.append(body[last:start])
        result.append(text)
        last = end
    result.append(body[last:])
    return "".join(result)

HOISTED_LOCAL_RE = re.compile(
    r"[ \t]*var\s+(?P<name>_loc\d+_)\s*:\s*(?:\*\s*=\s*null\s+as\s+(?P<ref>[A-Za-z_][\w.]*(?:\.<[^;\n=]+>)?)"
    r"|(?P<prim>Number(?=\s*=\s*NaN\b)|Boolean(?=\s*=\s*false\b)|u?int(?=\s*=\s*0\b))"
    r"\s*=\s*(?P<default>NaN|false|0))\s*;[ \t]*\n",
)

SINK_HOISTED_DEFAULTS = {
    ('class_274', 'method_7616', '_loc29_'),
}

def sink_hoisted_locals(text: str) -> str:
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
        skips = {local for cls, method, local in hoisting.SINK_HOISTED_SKIPS
                 if cls == class_name and method == match.group(1)}
        defaults = {local for cls, method, local in SINK_HOISTED_DEFAULTS
                    if cls == class_name and method == match.group(1)}
        out.append(_sink_hoisted_body(span[body_open + 1:body_close], skips, defaults))
        i = body_close

def _hoisted_segments(body: str, decl: re.Match[str]):
    name = decl.group("name")
    word = rf"(?<![\w$.]){re.escape(name)}(?![\w$])"
    refs = [m.start() for m in re.finditer(word, body) if m.start() >= decl.end()]
    if not refs:
        return None
    segments = []
    scope_end = -1
    nested = False
    for ref in refs:
        if ref < scope_end:
            continue
        line_start = body.rfind("\n", 0, ref) + 1
        line_end = body.find("\n", ref)
        if line_end < 0:
            return None
        line = body[line_start:line_end]
        block = _enclosing_block(body, ref)
        block_close = find_matching_right(body, block) if block >= 0 else len(body)
        if block_close < 0:
            return None
        head = body[:block].rstrip() if block >= 0 else ""
        catch = re.match(rf"^[ \t]*{re.escape(name)}\s*=\s*(_loc_e\d*_)\s*;[ \t]*$", line)
        catch_head = re.search(r"\bcatch\s*\(\s*(_loc_e\d*_)\s*:\s*([^)\s]+)\s*\)$", head)
        if catch and catch_head and catch_head.group(1) == catch.group(1):
            caught = catch.group(1)
            if (decl.group("ref") is None or catch_head.group(2) != decl.group("ref")
                    or re.search(rf"(?<![\w$]){caught}(?![\w$])", body[line_end:block_close])
                    or body[block + 1:line_start].strip()):
                return None
            segments.append(("catch", line_start, line_end, (catch_head.start(1), catch_head.end(1))))
        else:
            assign = re.match(rf"^([ \t]*){re.escape(name)}\s*=(?!=)\s*(.+);[ \t]*$", line)
            if not assign or re.search(word, assign.group(2)) or re.search(r"\bswitch\s*\([^{}]*\)$", head):
                return None
            segments.append(("assign", line_start, line_end, (assign.group(1), assign.group(2))))
        nested = nested or block >= 0
        scope_end = block_close
    return segments if nested else None

def _sink_hoisted_body(body: str, skips: set[str] = frozenset(), defaults: set[str] = frozenset()) -> str:
    if re.search(r"\bfunction\b", body):
        return body
    pos = 1 if body.startswith("\n") else 0
    decls = []
    while True:
        match = HOISTED_LOCAL_RE.match(body, pos)
        if match:
            decls.append(match)
            pos = match.end()
            continue
        other = hoisting.LEADING_VAR_RE.match(body, pos)
        if not other:
            break
        pos = other.end()
    edits: list[tuple[int, int, int, str]] = []
    for decl in decls:
        name = decl.group("name")
        type_name = decl.group("ref") or decl.group("prim")
        segments = None if name in skips else _hoisted_segments(body, decl)
        if segments is None:
            declaration = None if name in skips else _common_block_declaration(body, decl, name in defaults)
            if declaration is None:
                if decl.group("ref") is None and name not in skips:
                    continue
                return body
            edits.append((declaration[0], declaration[0], len(edits),
                          f"{declaration[1]}var {name}:{type_name}{declaration[2]};\n"))
        else:
            for kind, line_start, line_end, extra in segments:
                if kind == "catch":
                    edits.append((extra[0], extra[1], len(edits), name))
                    edits.append((line_start, line_end + 1, len(edits), ""))
                else:
                    edits.append((line_start, line_start, len(edits), f"{extra[0]}var {name}:{type_name};\n"))
        edits.append((decl.start(), decl.end(), len(edits), ""))
    for start, end, _order, replacement in sorted(edits, reverse=True):
        body = body[:start] + replacement + body[end:]
    return body

def promote_pseudo_typed_null_as_locals(span: str) -> str:

    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    method_ranges: list[tuple[int, int, str]] = []
    for function_match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", span):
        paren = span.find("(", function_match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            continue
        body_open = span.find("{", close_paren)
        if body_open < 0:
            continue
        body_close = find_matching_right(span, body_open)
        if body_close >= 0:
            method_ranges.append((body_open, body_close, function_match.group(1)))

    def repl(match: re.Match[str]) -> str:
        raw_type = match.group("type").strip()
        root = raw_type.split(".<", 1)[0].rsplit(".", 1)[-1]
        local = match.group("name")
        method = next((name for start, end, name in method_ranges if start < match.start() < end), None)
        exact_vector = (class_name, method, local, raw_type) in audited_tables.AUDITED_PSEUDO_TYPED_VECTOR_LOCALS
        if root not in {"IMap", "IntMap", "StringMap"} and not exact_vector:
            return match.group(0)
        type_name = convert_vector_type_syntax(raw_type)
        return f"{match.group('prefix')}{type_name} = null;"

    return re.sub(
        r"(?P<prefix>\bvar\s+(?P<name>[A-Za-z_]\w*)\s*:\s*)\*\s*=\s*null\s+as\s+"
        r"(?P<type>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?(?:\.<[^;\n=]+>)?)\s*;",
        repl,
        span,
    )

def convert_types(text: str) -> str:
    def one(span: str) -> str:
        span = promote_pseudo_typed_null_as_locals(span)
        span = state.STAR_TYPE_RE.sub(r"\1Dynamic", span)
        span = convert_vector_type_syntax(span)
        span = state.ARRAY_CLASS_COMPARE_RE.sub(lambda m: m.group(0).replace("Array", state.ARRAY_CLASS_MARKER), span)
        span = state.TYPE_RE.sub(haxe_type, span)
        span = span.replace(state.ARRAY_CLASS_MARKER, "Array")
        span = re.sub(r"(:\s*)StringMap\b(?!\s*<)", r"\1StringMap<Dynamic>", span)
        span = re.sub(r"\basType\(([^,\n]+),\s*IMap\s*\)", r"asType(\1, \"IMap\")", span)
        span = re.sub(r"\bArray<Dynamic>\.([A-Z_]+)\b", lambda m: f"{state.AS3_HELPER}.ARRAY_{m.group(1)}", span)
        return span

    return transform_code(text, one)

def convert_type_text(text: str) -> str:
    if text == "*":
        return "Dynamic"
    text = convert_vector_type_syntax(text)
    return state.TYPE_RE.sub(haxe_type, text)

def convert_vector_type_syntax(span: str) -> str:
    out: list[str] = []
    i = 0
    marker = "Vector.<"
    while True:
        start = span.find(marker, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        out.append(span[i:start])
        type_start = start + len(marker)
        type_end = find_generic_type_end(span, type_start)
        if type_end < 0:
            out.append(span[start:])
            return "".join(out)
        inner = span[type_start:type_end].strip()
        out.append(f"Vector<{convert_type_text(inner)}>")
        i = type_end + 1

def find_generic_type_end(span: str, type_start: int) -> int:
    depth = 1
    i = type_start
    while i < len(span):
        ch = span[i]
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1

def convert_member_syntax(
    text: str,
    class_name: str | None,
    class_extends: bool = False,
    class_names: set[str] | None = None,
) -> str:
    text = convert_for_each_loops(text)
    property_setters = {
        match.group(1)
        for is_code, span in split_code(text)
        if is_code
        for match in re.finditer(r"\bfunction\s+set\s+([A-Za-z_]\w*)\s*\(", span)
    }

    def one(span: str) -> str:
        span = re.sub(r"\b(public|private|protected|internal)\s+(?=(?:dynamic\s+)?(?:final\s+)?(?:class|interface)\b)", "", span)
        span = re.sub(r"\b(dynamic|final)\s+(?=(?:class|interface)\b)", "", span)
        span = re.sub(r"\bfinal\s+(?=(?:public|private|protected|internal|override)\s+function\b)", "", span)
        span = re.sub(r"\b(public|private|protected|internal|override)\s+final\s+(?=function\b)", r"\1 ", span)
        span = re.sub(r"\bprotected\s+", "public ", span)
        span = re.sub(r"\binternal\s+", "public ", span)
        span = re.sub(r"\bconst\b", "final", span)
        for name in sorted(class_names or ({class_name} if class_name else set()), key=len, reverse=True):
            span = re.sub(rf"\bfunction\s+{re.escape(name)}\s*\(", "function new(", span)
        if not class_extends:
            span = re.sub(r"^\s*super\s*\(\s*\);\s*$\n?", "", span, flags=re.MULTILINE)
        span = state.FOR_IN_VAR_RE.sub(
            lambda m: f"for ({m.group(1)}{'' if m.group(2) in state.FOR_IN_TEXT_KEY_TYPES else state.FOR_IN_DYNAMIC_KEY_MARK} in ",
            span)
        span = add_getter_properties(span, property_setters)
        span = add_interface_getter_properties(span)
        span = state.GETTER_SETTER_RE.sub(lambda m: f"function {m.group(1)}_{m.group(2)}(", span)
        span = re.sub(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", r"function \1(", span)
        span = re.sub(r"\)\s+:\s+", "):", span)
        span = re.sub(r"\.\.\.\s+([A-Za-z_]\w*)", r"...\1:Dynamic", span)
        span = span.replace("!==", "!=").replace("===", "==")
        span = state.VECTOR_CTOR_RE.sub(lambda m: f"new Vector<{m.group(1).strip()}>(", span)
        span = vector_casts(span)
        span = convert_dynamic_new(span)
        return span

    return transform_code(text, one)

def add_getter_properties(span: str, setters: set[str] | None = None) -> str:
    setters = setters or {
        match.group(1)
        for match in re.finditer(r"\bfunction\s+set\s+([A-Za-z_]\w*)\s*\(", span)
    }
    def repl(match: re.Match[str]) -> str:
        indent = match.group("indent")
        mods = match.group("mods")
        if "override" in mods.split():
            return match.group(0)
        name = match.group("name")
        type_name = match.group("type").strip()
        accessor = "get, set" if name in setters else "get, never"
        return f"{indent}{mods}var {name}({accessor}):{type_name};\n{match.group(0)}"

    return re.sub(
        r"(?P<indent>^[ \t]*)(?P<mods>(?:(?:public|private|static|override)\s+)*)function\s+get\s+"
        r"(?P<name>[A-Za-z_]\w*)\s*\(\s*\)\s*:\s*(?P<type>[^{\n]+?)\s*\{",
        repl,
        span,
        flags=re.MULTILINE,
    )

def add_interface_getter_properties(span: str) -> str:
    def repl(match: re.Match[str]) -> str:
        indent = match.group("indent")
        name = match.group("name")
        type_name = match.group("type").strip()
        return f"{indent}var {name}(get, never):{type_name};\n{match.group(0)}"

    return re.sub(
        r"(?P<indent>^[ \t]*)function\s+get\s+(?P<name>[A-Za-z_]\w*)\s*\(\s*\)\s*:\s*(?P<type>[^;\n]+?)\s*;",
        repl,
        span,
        flags=re.MULTILINE,
    )

def convert_property_setter_returns(span: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(
        r"function\s+set_([A-Za-z_]\w*)\s*\(\s*([A-Za-z_]\w*)\s*:\s*([^)]+?)\s*\)\s*:\s*Void\s*\{"
    )
    while True:
        match = pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        open_brace = span.find("{", match.start())
        close_brace = find_matching_right(span, open_brace)
        if close_brace < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        value_name = match.group(2)
        value_type = match.group(3).strip()
        out.append(span[i:match.start()])
        out.append(
            span[match.start():match.end()]
            .replace(":Void", f":{value_type}", 1)
        )
        body = span[match.end():close_brace]
        body = re.sub(r"\breturn\s*;", f"return {value_name};", body)
        indent = line_indent(span, close_brace)
        if re.search(r"\breturn\b", body):
            out.append(body)
        else:
            out.append(body.rstrip())
            out.append(f"\n{indent}   return {value_name};\n{indent}")
        out.append("}")
        i = close_brace + 1

SELF_ASSIGNMENT_CASTS = True

def remove_self_assignments(text: str) -> str:
    def one(span: str) -> str:
        if SELF_ASSIGNMENT_CASTS:
            span = re.sub(r"^([ \t]*)(_loc\d+_|param\d+)\s*=\s*\2\s*;", r"\1\2 = cast \2;", span, flags=re.MULTILINE)
        return re.sub(
            r"^[ \t]*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*=\s*\1\s*;\s*\n?",
            "",
            span,
            flags=re.MULTILINE,
        )

    return transform_code(text, one)

NONCONSTANT_DEFAULT_RE = re.compile(
    r"^(?P<lead>\s*)(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>Float|Int|UInt|String|Bool)\s*=\s*"
    r"(?P<value>Math\.NaN|" + re.escape(state.AS3_HELPER) + r"\.[A-Z_]+_VALUE|(?:[A-Z]\w*\.)?[A-Z][A-Z0-9_]+)\s*$")

def coerce_float_math_int_initializers(text: str) -> str:
    out: list[str] = []
    pos = 0
    for match in re.finditer(r"\bvar\s+[A-Za-z_]\w*\s*:\s*(?P<type>U?Int)\s*=\s*(?P<call>Math\.(?:abs|pow|sqrt)\s*\()",
                             text):
        open_index = match.end() - 1
        close = find_matching_right(text, open_index)
        if close < 0 or not re.match(r"\s*;", text[close + 1:]) or match.start() < pos:
            continue
        helper = "toUInt" if match.group("type") == "UInt" else "toInt"
        out.append(text[pos:match.start("call")])
        out.append(f"{state.AS3_HELPER}.{helper}({text[match.start('call'):close + 1]})")
        pos = close + 1
    out.append(text[pos:])
    return "".join(out)

def convert_nonconstant_parameter_defaults(text: str) -> str:
    out: list[str] = []
    pos = 0
    for match in re.finditer(r"\bfunction\s+[A-Za-z_]\w*\s*(?:<[^>()]*>)?\s*\(", text):
        if match.start() < pos:
            continue
        open_index = match.end() - 1
        close_index = find_matching_right(text, open_index)
        if close_index < 0:
            continue
        params = split_top_level_commas(text[open_index + 1:close_index])
        fixes: list[tuple[str, str]] = []
        for index, param in enumerate(params):
            found = NONCONSTANT_DEFAULT_RE.match(param)
            if found:
                fixes.append((found.group("name"), found.group("value")))
                params[index] = f"{found.group('lead')}?{found.group('name')}:{found.group('type')}"
        if not fixes:
            continue
        brace = re.compile(r"\s*(?::[^{;]*)?\{").match(text, close_index + 1)
        if not brace:
            continue
        indent = re.search(r"([ \t]*)[^\n]*\Z", text[:match.start()]).group(1)
        prologue = "".join(f"\n{indent}   if ({name} == null) {name} = {value};" for name, value in fixes)
        out.append(text[pos:open_index + 1])
        out.append(",".join(params))
        out.append(text[close_index:brace.end()])
        out.append(prologue)
        pos = brace.end()
    out.append(text[pos:])
    return "".join(out)

def initialize_reference_locals(text: str) -> str:
    primitive = {"Bool", "Int", "UInt", "Float", "Void", "Dynamic"}

    def repl(match: re.Match[str]) -> str:
        type_name = match.group("type").strip()
        root = type_name.split("<", 1)[0].rsplit(".", 1)[-1]
        if root in primitive:
            return match.group(0)
        name = re.escape(match.group("name"))
        if state.SINK_HOISTED_LOCALS and re.match(rf"[ \t]*\n[ \t]*{name}\s*=(?!=)",
                                            match.string[match.end():match.end() + 200]):
            return match.group(0)
        return f"{match.group('indent')}var {match.group('name')}:{type_name} = null;"

    return re.sub(
        r"(?m)^(?P<indent>[ \t]+)var\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?(?:<[^;\n=]+>)?)\s*;",
        repl,
        text,
    )

HAXE_ONLY_KEYWORDS = ("cast", "untyped", "inline", "macro", "using", "extern", "enum", "abstract", "operator", "typedef",
                      "overload")

def normalize_reserved_identifiers(text: str) -> str:
    declared = [name for name in HAXE_ONLY_KEYWORDS
                if re.search(rf"\bvar\s+{name}\s*:|(?:\bfunction\b[^)]*?[(,]|\bcatch\s*\()\s*{name}\s*:", text)]

    def one(span: str) -> str:
        for name in declared:
            span = re.sub(rf"(?<!\.)\b{name}\b(?!\s*\()", f"{name}_", span)
        span = re.sub(r"\bfinal\b", "final_", span)
        span = re.sub(r"\bfinal_\s+(?=[A-Za-z_]\w*\s*:)", "final ", span)
        span = re.sub(r"(?<!\.)\bport\b(?!\s*\.\s*runtime\b)", "port_", span)
        span = re.sub(r"\bPrivateServer\.port\b", "PrivateServer.port_", span)
        return span

    text = re.sub(r'([{,]\s*)"final"(\s*:)', r'\1"final_"\2', text)
    return transform_code(text, one)

def split_multi_var_declarations(text: str) -> str:
    def one(span: str) -> str:
        return "".join(split_multi_var_line(line) for line in span.splitlines(keepends=True))

    return transform_code(text, one)

def split_multi_var_line(line: str) -> str:
    newline = "\n" if line.endswith("\n") else ""
    bare = line[:-1] if newline else line
    match = re.match(r"^(\s*(?:(?:public|private|static|override)\s+)*var\s+)(.+);(\s*)$", bare)
    if not match or "," not in match.group(2):
        return line
    prefix = match.group(1)
    parts = split_top_level_commas(match.group(2))
    if len(parts) < 2:
        return line
    declarations: list[tuple[str, str, str]] = []
    current_type = ""
    for part in parts:
        item = re.match(r"\s*([A-Za-z_]\w*)\s*(?::\s*([^=]+?))?\s*=\s*(.+)\s*$", part)
        if not item:
            return line
        name = item.group(1)
        type_name = (item.group(2) or current_type).strip()
        value = item.group(3).strip()
        if not type_name:
            return line
        current_type = type_name
        declarations.append((name, type_name, value))
    indent = re.match(r"^(\s*)", prefix).group(1)
    suffix = match.group(3)
    lines = [f"{prefix}{name}:{type_name} = {value};" for name, type_name, value in declarations]
    return ("\n" + indent).join(lines) + suffix + newline

TYPED_FOR_EACH_TYPES = {"File", "XML"}

def convert_for_each_loops(span: str) -> str:
    protected_span, protected = protect_noncode(span)
    span = protected_span
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfor\s+each\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected)
        start = i + match.start()
        paren = span.find("(", start)
        close = find_matching_right(span, paren)
        if close < 0:
            out.append(span[i:start + len("for each")])
            i = start + len("for each")
            continue
        header = span[paren + 1:close]
        parsed = parse_for_each_header(header)
        out.append(span[i:start])
        if parsed is None:
            out.append(span[start:close + 1])
        else:
            name, target = parsed
            declared = re.match(r"(?:var\s+)?\w+\s*:\s*([A-Za-z_][\w.]*)\s*$", header[:header.find(" in ")].strip())
            hoisted = _for_each_var_used_after(span, close, name) if header.lstrip().startswith("var ") else None
            if hoisted is not None:
                typed = re.search(r":\s*(.+?)\s*$", header[:header.find(" in ")])
                type_name = "Dynamic" if typed is None or typed.group(1) == "*" else typed.group(1)
                indent = line_indent(span, start)
                out.append(f"var {name}:{type_name};\n{indent}for (__each_{name} in {state.AS3_HELPER}.values({target}))")
                out.append(span[close + 1:hoisted + 1])
                out.append(f"\n{indent}   {name} = __each_{name};")
                i = hoisted + 1
                continue
            body_open = skip_space_right(span, close + 1)
            untyped = declared is None or declared.group(1) in {"Object", "Dynamic"}
            if declared and not untyped:
                out.append(f"for ({name} in ({state.AS3_HELPER}.values({target}) : Iterator<{declared.group(1)}>))")
            elif untyped and body_open < len(span) and span[body_open] == "{":
                indent = line_indent(span, start)
                store = f"var {name}:Dynamic = "
                out.append(f"for (__each_{name} in {state.AS3_HELPER}.values({target}))")
                out.append(span[close + 1:body_open + 1])
                out.append(f"\n{indent}   {store}__each_{name};")
                i = body_open + 1
                continue
            else:
                out.append(f"for ({name} in {state.AS3_HELPER}.values({target}))")
        i = close + 1

FUNCTION_START_RE = re.compile(r"\bfunction\s+(?:get\s+|set\s+)?[A-Za-z_]\w*\s*\(")

def _for_each_var_used_after(span: str, close: int, name: str) -> int | None:
    body_open = skip_space_right(span, close + 1)
    if body_open >= len(span) or span[body_open] != "{":
        return None
    body_close = find_matching_right(span, body_open)
    if body_close < 0:
        return None
    rest = span[body_close + 1:]
    next_function = FUNCTION_START_RE.search(rest)
    if next_function:
        rest = rest[:next_function.start()]
    use = re.search(rf"(?<![\w.$]){re.escape(name)}\b", rest)
    if use is None or re.search(r"\bvar\s+$", rest[:use.start()]):
        return None
    return body_open

def parse_for_each_header(header: str) -> tuple[str, str] | None:
    depth = 0
    in_at = -1
    for index in range(len(header)):
        ch = header[index]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and header.startswith(" in ", index):
            in_at = index
            break
    if in_at < 0:
        return None
    left = header[:in_at].strip()
    target = header[in_at + 4:].strip()
    left_match = re.match(r"(?:var\s+)?([A-Za-z_]\w*)(?:\s*:\s*.+)?$", left, flags=re.DOTALL)
    if not left_match or not target:
        return None
    return left_match.group(1), target

def convert_c_style_for_loops(text: str) -> str:
    span, protected = protect_noncode(text)
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfor\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected)
        start = i + match.start()
        paren = span.find("(", start)
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:start + 3])
            i = start + 3
            continue
        header = span[paren + 1:close_paren]
        parts = [part.strip() for part in header.split(";")]
        if len(parts) != 3:
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_open = skip_space_right(span, close_paren + 1)
        if body_open >= len(span) or span[body_open] != "{":
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        init, condition, increment = parts
        body = convert_c_style_for_loops(span[body_open + 1:body_close])
        indent = line_indent(span, start)
        inner_indent = indent + "   "
        loop_indent = indent + "      "
        if increment:
            body = _insert_for_increment_before_continues(body, increment, loop_indent)
        hoisted_init = ""
        init_line = f"{inner_indent}{init};\n" if init else ""
        var_init = re.match(r"var\s+([A-Za-z_]\w*)\s*:\s*([^=]+?)\s*=\s*(.+)$", init)
        if var_init and re.search(rf"\bfor\s*\(\s*{re.escape(var_init.group(1))}\s*=", span[body_close + 1:]):
            hoisted_init = f"{indent}var {var_init.group(1)}:{var_init.group(2).strip()};\n"
            init_line = f"{inner_indent}{var_init.group(1)} = {var_init.group(3).strip()};\n"
        elif re.match(r"[A-Za-z_]\w*\s*=", init):
            init_name = init.split("=", 1)[0].strip()
            init_line = f"{inner_indent}var {init_name}:Dynamic;\n{inner_indent}{init};\n"
        increment_line = f"{loop_indent}{increment};\n" if increment else ""
        replacement = (
            f"{hoisted_init}"
            "{\n"
            f"{init_line}"
            f"{inner_indent}while({condition})\n"
            f"{inner_indent}{{"
            f"{body}"
            f"\n{increment_line}"
            f"{inner_indent}}}\n"
            f"{indent}}}"
        )
        out.append(span[i:start])
        out.append(replacement)
        i = body_close + 1

def _insert_for_increment_before_continues(body: str, increment: str, loop_indent: str) -> str:
    out: list[str] = []
    last = 0
    for use in re.finditer(r"\bcontinue\s*;", body):
        own = True
        depth = 0
        for pos in range(use.start() - 1, -1, -1):
            if body[pos] == "}":
                depth += 1
            elif body[pos] == "{":
                if depth:
                    depth -= 1
                    continue
                head = body[body.rfind("\n", 0, body.rfind("\n", 0, pos)) + 1:pos]
                if _block_keyword(body, pos) in lexer.SWITCH_LOOP_KEYWORDS or re.search(r"\bfunction\b", head):
                    own = False
                    break
        if own:
            out.append(body[last:use.start()])
            out.append(f"{increment};\n{loop_indent}continue;")
            last = use.end()
    out.append(body[last:])
    return "".join(out)

def restore_literal_comparisons(span: str) -> str:
    span = re.sub(rf"(==|!=)\s+{re.escape(state.AS3_HELPER)}\.toBool\(\"([^\"]*)\"\)", r'\1 "\2"', span)
    span = re.sub(rf"(==|!=)\s+{re.escape(state.AS3_HELPER)}\.toBool\(\'([^\']*)\'\)", r"\1 '\2'", span)
    span = re.sub(
        rf"((?:==|!=|<=|>=|<|>)\s*){re.escape(state.AS3_HELPER)}\.toBool\(([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\)",
        r"\1\2",
        span,
    )
    span = re.sub(
        rf"!{re.escape(state.AS3_HELPER)}\.logicalOr\({re.escape(state.AS3_HELPER)}\.hasKey\(([^,\n]+),\s*([^,\n)]+)\),\s*!\({re.escape(state.AS3_HELPER)}\.hasKey\(([^,\n]+)\),\s*([^\n)]+)\)\)",
        rf"!({state.AS3_HELPER}.hasKey(\1, \2)) || !({state.AS3_HELPER}.hasKey(\3, \4))",
        span,
    )
    return span

AUDITED_FUNCTION_VECTOR_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "class_135": (("var_13379", "method_4638"), ("var_10004", "method_4559")),
    "ArchiveLoader": (("var_14576", "method_6703"),),
    "class_697": (("var_11827", "Initialize"), ("var_7499", "Initialize")),
}

def restore_audited_function_vector_types(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    owned_fields = AUDITED_FUNCTION_VECTOR_FIELDS.get(class_name or "")
    if not owned_fields:
        return span

    pairs: list[tuple[str, str]] = []
    method_bodies: dict[str, str] = {}
    for _field, method in owned_fields:
        if method in method_bodies:
            continue
        match = re.search(rf"\bfunction\s+{re.escape(method)}\s*\(", span)
        if match is None:
            return span
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0:
            return span
        method_bodies[method] = span[body_open + 1:body_close]

    for field, method in owned_fields:
        declaration = f"var {field}:Vector.<Function>;"
        assignment = f"{field} = new Vector.<Function>();"
        if (span.count(declaration) != 1 or span.count(assignment) != 1
                or method_bodies[method].count(assignment) != 1):
            return span
        pairs.extend((
            (declaration, f"var {field}:Vector.<AS3Function>;"),
            (assignment, f"{field} = new Vector.<AS3Function>();"),
        ))
    for needle, replacement in pairs:
        span = span.replace(needle, replacement)
    return span

def vector_casts(span: str) -> str:
    out: list[str] = []
    i = 0
    marker = "Vector<"
    while True:
        start = span.find(marker, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        out.append(span[i:start])
        type_start = start + len(marker)
        type_end = find_generic_type_end(span, type_start)
        if type_end < 0:
            out.append(span[start:])
            return "".join(out)
        call_start = skip_space_right(span, type_end + 1)
        if call_start >= len(span) or span[call_start] != "(":
            out.append(span[start:call_start])
            i = call_start
            continue
        prefix = span[max(0, start - 4):start]
        if prefix == "new ":
            out.append(span[start:call_start + 1])
            i = call_start + 1
            continue
        element = span[type_start:type_end].strip()
        call_close = find_matching_right(span, call_start)
        if element in ("UInt", "Float") and call_close > 0:
            inner = vector_casts(span[call_start + 1:call_close])
            out.append(f"Vector.ofArray(({inner} : Array<{element}>))")
            i = call_close + 1
            continue
        out.append("Vector.ofArray(")
        i = call_start + 1

def convert_dynamic_new(span: str) -> str:
    return re.sub(
        r"\bnew\s+((?!class_\d+\b)[a-z_]\w*)\s*\(\s*\)",
        lambda m: f"{state.AS3_HELPER}.newInstance({m.group(1)})",
        span,
    )

BOOT_INIT_STUB = 'throw new Error("BH_SPLICE BootDocument.init");'

def recover_boot_document_init(text: str) -> str:
    if BOOT_INIT_STUB not in text or "class BootDocument" not in text:
        return text
    stub = text.index(BOOT_INIT_STUB)
    head = text.rfind("override public function init()", 0, stub)
    open_brace = text.index("{", head)
    close = find_matching_right(text, open_brace)
    if head < 0 or close < 0:
        raise ValueError("BootDocument.init: method not found")
    lines = []
    for line in text[stub:close].splitlines()[2:]:
        stripped = line.strip()
        if not stripped.startswith("//"):
            continue
        lines.append(stripped[2:].strip())
    first_init = next(i for i, line in enumerate(lines) if re.match(r"if\(!\w+\.init__\)", line))
    locals_ = []
    for line in lines[:first_init]:
        if not re.match(r"var _loc\d+_:", line):
            break
        locals_.append(line)
    body = lines[first_init:]
    if body and body[-1] == "GameApp.main();":
        body = body[:-1]
    out: list[str] = []
    pushed: str | None = None
    for line in body:
        push = re.fullmatch(r"§§push\(([\w.]+)\);", line)
        pop = re.fullmatch(r"§§pop\(\)\.(\w+) = (.+);", line)
        if push:
            if pushed is not None:
                raise ValueError("BootDocument.init: nested §§push")
            pushed = push.group(1)
            continue
        if pop:
            if pushed is None:
                raise ValueError("BootDocument.init: §§pop without §§push")
            out.append(f"{pushed}.{pop.group(1)} = {pop.group(2)};")
            pushed = None
            continue
        if "§§" in line:
            raise ValueError(f"BootDocument.init: unexpected pseudo-op {line!r}")
        out.append(line)
    if pushed is not None:
        raise ValueError("BootDocument.init: unbalanced §§push")
    marked: list[str] = []
    for index, line in enumerate(out):
        marked.append(line)
        guard = re.fullmatch(r"if\(!(\w+)\.init__\)", out[index - 1]) if index > 0 else None
        if guard and line == "{":
            marked.append(f'port.runtime.FlashBoot.initStage = "{guard.group(1)}";')
    out = marked
    indent = "         "
    method = ("public static function staticInit() : void" + chr(10) + "      {" + chr(10)
              + "".join(indent + line + chr(10) for line in locals_ + out) + "      }")
    return text[:head] + method + text[close + 1:]

def apply_recovered_methods(text: str, directory: Path | None = None) -> str:
    directory = directory or state.RECOVERED_METHODS_DIR
    for match in list(state.BH_SPLICE_RE.finditer(text))[::-1]:
        owner, method = match.group(1).rsplit(".", 1)[-1], match.group(2)
        source = directory / f"{owner}.{method}.as"
        if not source.exists():
            continue
        head = text.rfind("function ", 0, match.start())
        line_start = text.rfind("\n", 0, head) + 1
        open_brace = text.index("{", head)
        close = find_matching_right(text, open_brace)
        if head < 0 or close < 0 or close < match.end():
            raise ValueError(f"{owner}.{method}: stub method not found")
        recovered = source.read_text(encoding="utf-8").strip("\n")
        text = text[:line_start] + recovered + text[close + 1:]
    return text

MEMBER_FUNCTION_RE = re.compile(r"^\s*(?:(?:public|private|override|static|inline|final|dynamic)\s+)*function\s+\w+\s*\(",
                                re.M)

def convert_dynamic_clip_fields(body: str) -> str:
    if "MovieClip" not in body:
        return body
    code, protected = protect_noncode(body)
    api = movieclip_api()
    starts = [m.start() for m in MEMBER_FUNCTION_RE.finditer(code)] + [len(code)]
    out = [code[:starts[0]]]
    for start, end in zip(starts, starts[1:]):
        region = code[start:end]
        names = set(re.findall(r"\b(\w+)\s*:\s*(?:flash\.display\.)?MovieClip\b(?!\s*[<.])", region))
        if names:
            pattern = re.compile(r"(?<![\w.$])(" + "|".join(sorted(map(re.escape, names))) + r")\.([A-Za-z_]\w*)\b")
            region = pattern.sub(
                lambda m: m.group(0) if m.group(2) in api else f"{state.AS3_HELPER}.dyn({m.group(1)}).{m.group(2)}", region)
        out.append(region)
    return restore_noncode("".join(out), protected)
