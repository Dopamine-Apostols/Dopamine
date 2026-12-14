from __future__ import annotations

from pathlib import Path
import re

from . import audited_tables, lexer, state
from .lexer import _block_keyword, _matching_bracket, find_expression_end, find_expression_start, find_logical_rhs_end, find_matching_right, is_identifier_char, line_indent, logical_or_expression, logical_or_value, nested_function_spans, parse_atom_left, protect_noncode, python_string_literal, restore_noncode, skip_space_left, skip_space_right, split_code, split_top_level_commas, split_top_level_conditional, split_top_level_operator, transform_code
from .state import load_element_types


NEGATED_LOGICAL_RE = re.compile(r"!\s*(\(\s*)?" + re.escape(state.AS3_HELPER) + r"\.logical(?:Or|And)\(")

def convert_negated_logical_values(span: str) -> str:
    out: list[str] = []
    at = 0
    for m in NEGATED_LOGICAL_RE.finditer(span):
        if m.start() < at:
            continue
        call_open = m.end() - 1
        call_close = _matching_bracket(span, call_open)
        if call_close < 0:
            continue
        if m.group(1):
            paren = m.start(1)
            close = _matching_bracket(span, paren)
            if close < 0 or span[call_close + 1:close].strip():
                continue
            inner = span[paren + 1:close].strip()
        else:
            close = call_close
            inner = span[m.start() + 1:close + 1].strip()
        out.append(span[at:m.start()])
        out.append(f"!{state.AS3_HELPER}.toBool({convert_negated_logical_values(inner)})")
        at = close + 1
    out.append(span[at:])
    return "".join(out)

UNUSED_REST_RE = re.compile(r"\bfunction\s*\((?P<params>[^()]*?)(?P<sep>,\s*)?\.\.\.(?P<name>\w+)(?::[\w<>]+)?\)"
                            r"(?P<ret>\s*:\s*[\w<>]+)?\s*\{")

def convert_unused_rest_callbacks(span: str) -> str:
    out: list[str] = []
    at = 0
    for m in UNUSED_REST_RE.finditer(span):
        if m.start() < at:
            continue
        body_open = m.end() - 1
        body_close = _matching_bracket(span, body_open)
        if body_close < 0 or re.search(rf"\b{re.escape(m.group('name'))}\b", span[body_open:body_close]):
            continue
        params = m.group("params").strip()
        extra = ", ".join(f"?__rest{i}:Dynamic" for i in range(1, 4))
        out.append(span[at:m.start()])
        out.append(f"function({params + ', ' if params else ''}{extra}){m.group('ret') or ''} {{")
        at = m.end()
    out.append(span[at:])
    return "".join(out)

def fix_as3_multiplicative_modulo_precedence(span: str) -> str:
    atom = r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|-?\d+(?:\.\d+)?)"
    chain = rf"(?P<chain>{atom}(?:\s*[*/]\s*{atom})+)\s*%"
    return re.sub(chain, lambda match: f"({match.group('chain')}) %", span)

_BITWISE_LEVELS = (("|",), ("^",), ("&",), ("==", "!=", "===", "!=="), ("<", ">", "<=", ">="))

_BITWISE_BOUNDARY_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "|=", "&=", "^=", "<<=", ">>=", ">>>=", "&&", "||",
                         "&&=", "||="}

def _bitwise_operator_at(text: str, i: int) -> str | None:
    for op in (">>>=", "===", "!==", ">>>", "<<=", ">>=", "&&=", "||=", "==", "!=", "<=", ">=", "&&", "||", "|=",
               "&=", "^=", "+=", "-=", "*=", "/=", "%=", "<<", ">>", "|", "&", "^", "<", ">", "="):
        if text.startswith(op, i):
            return op
    return None

def _regroup_bitwise_segment(parts: list[str], ops: list[str]) -> str:
    def build(lo: int, hi: int, level: int) -> tuple[str, int | None]:
        if lo == hi:
            return parts[lo], None
        for lv in range(level, len(_BITWISE_LEVELS)):
            cuts = [k for k in range(lo, hi) if ops[k] in _BITWISE_LEVELS[lv]]
            if not cuts:
                continue
            pieces = []
            start = lo
            for k in cuts + [hi]:
                text, inner = build(start, k, lv + 1)
                if inner is not None and not (start == lo and inner <= 2):
                    lead = len(text) - len(text.lstrip())
                    trail = len(text) - len(text.rstrip())
                    text = text[:lead] + "(" + text.strip() + ")" + text[len(text) - trail:]
                pieces.append(text)
                start = k + 1
            out = pieces[0]
            for k, piece in zip(cuts, pieces[1:]):
                out += ops[k] + piece
            return out, lv
        raise AssertionError("every operator belongs to a level")

    return build(0, len(parts) - 1, 0)[0]

def fix_as3_bitwise_precedence(span: str) -> str:
    out: list[str] = []
    seg_parts: list[str] = []
    seg_ops: list[str] = []
    current: list[str] = []

    def flush() -> None:
        seg_parts.append("".join(current))
        current.clear()
        kinds = {op for op in seg_ops if op in ("|", "^", "&")}
        compares = any(op not in ("|", "^", "&") for op in seg_ops)
        whole = seg_parts[0] + "".join(op + part for op, part in zip(seg_ops, seg_parts[1:]))
        if (len(kinds) >= 2 or (kinds and compares)) and "\\" not in whole and ".<" not in whole:
            out.append(_regroup_bitwise_segment(seg_parts, seg_ops))
        else:
            out.append(whole)
        seg_parts.clear()
        seg_ops.clear()

    i = 0
    while i < len(span):
        ch = span[i]
        if ch in "([{":
            close = _matching_bracket(span, i)
            if close < 0:
                current.append(span[i:])
                break
            current.append(ch + fix_as3_bitwise_precedence(span[i + 1:close]) + span[close])
            i = close + 1
            continue
        if ch in ",;?:\n":
            flush()
            out.append(ch)
            i += 1
            continue
        keyword = re.match(r"(?:return|throw|case|else|do)\b", span[i:i + 7]) if (
            ch.isalpha() and (i == 0 or not (span[i - 1].isalnum() or span[i - 1] in "_$."))) else None
        if keyword:
            flush()
            out.append(keyword.group(0))
            i += len(keyword.group(0))
            continue
        op = _bitwise_operator_at(span, i)
        if op in ("<<", ">>", ">>>"):
            current.append(op)
            i += len(op)
        elif op in _BITWISE_BOUNDARY_OPS:
            flush()
            out.append(op)
            i += len(op)
        elif op is not None:
            seg_parts.append("".join(current))
            current.clear()
            seg_ops.append(op)
            i += len(op)
        else:
            current.append(ch)
            i += 1
    flush()
    return "".join(out)

def convert_package_function_imports(text: str) -> str:
    used: set[str] = set()

    def import_repl(match: re.Match[str]) -> str:
        path = match.group(2)
        if path not in state.PACKAGE_FUNCTIONS:
            return match.group(0)
        used.add(state.PACKAGE_FUNCTIONS[path])
        return ""

    text = state.IMPORT_RE.sub(import_repl, text)
    if not used:
        return text

    def one(span: str) -> str:
        for name in sorted(used, key=len, reverse=True):
            span = re.sub(rf"(?<![\.\w])(?<!function\s){re.escape(name)}\s*\(", f"{state.AS3_HELPER}.{name}(", span)
        return span

    return transform_code(text, one)

def convert_package_function_calls(text: str) -> str:
    names = sorted(set(state.PACKAGE_FUNCTIONS.values()), key=len, reverse=True)
    qualified = sorted(state.PACKAGE_FUNCTIONS.items(), key=lambda item: len(item[0]), reverse=True)

    def one(span: str) -> str:
        for path, name in qualified:
            span = re.sub(rf"(?<![\.\w]){re.escape(path)}\s*\(", f"{state.AS3_HELPER}.{name}(", span)
        for name in names:
            span = re.sub(rf"(?<![\.\w])(?<!function\s){re.escape(name)}\s*\(", f"{state.AS3_HELPER}.{name}(", span)
        return span

    return transform_code(text, one)

def qualify_big_window_members(text: str, parent_name: str | None) -> str:
    if parent_name not in {"BigWindow", "SettingsWindow", "PostMatchStatsWindow", "LobbySettingsScreen"}:
        return text

    def one(span: str) -> str:
        if parent_name in {"BigWindow", "SettingsWindow", "PostMatchStatsWindow"}:
            for name in ("HEIGHT", "HALF", "LEFT", "TOP"):
                span = re.sub(rf"(?<![\w.]){name}\b", f"bh.platform.BigWindow.{name}", span)
        if parent_name in {"SettingsWindow", "LobbySettingsScreen"}:
            for name in ("iconSelected", "kindOf", "labelOf", "localized", "optionName", "rowHeight", "textOf", "valueOf"):
                span = re.sub(rf"(?<![\w.]){name}\s*\(", f"bh.platform.SettingsWindow.{name}(", span)
        return span

    return transform_code(text, one)

def normalize_legacy_haxe_internal_imports(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        path = match.group(2)
        return f"{match.group(1)}import {state.LEGACY_HAXE_INTERNAL_IMPORTS.get(path, path)};"

    return state.IMPORT_RE.sub(repl, text)

E4X_TYPE_RE = re.compile(r"(?<![\w.])(?:XML|XMLList)\b")

def import_e4x_types(text: str) -> str:
    if not any(is_code and E4X_TYPE_RE.search(span) for is_code, span in split_code(text)):
        return text
    start = len(text) - len(text.lstrip("\n"))
    return f"{text[:start]}   import port.runtime.E4X;\n{text[start:]}"

def normalize_haxe_type_names(text: str) -> str:
    return transform_code(text, lambda span: state.OBFUSCATED_CLASS_RE.sub(r"Class_\1", span))

STD_SHADOW_RENAMES = {"Xml": "LegacyXml"}

STD_SHADOW_XML_PACKAGE_RENAMES = {
    "Parser": "LegacyParser",
    "Printer": "LegacyPrinter",
    "XmlParserException": "LegacyXmlParserException",
}

STD_SHADOW_TYPE_RE = re.compile(r"(?<![\w.$])Xml(?![\w$])")

STD_SHADOW_QUALIFIED_RE = re.compile(r"\bhaxe\.xml\.(Parser|Printer|XmlParserException)(?![\w$])")

STD_SHADOW_BARE_RE = re.compile(r"(?<![\w.$])(Parser|Printer|XmlParserException)(?![\w$])")

def rename_std_shadowing_types(text: str, package_name: str | None) -> str:
    bare = package_name == "haxe.xml" or STD_SHADOW_QUALIFIED_RE.search(text) is not None

    def one(span: str) -> str:
        span = STD_SHADOW_TYPE_RE.sub(STD_SHADOW_RENAMES["Xml"], span)
        span = STD_SHADOW_QUALIFIED_RE.sub(lambda m: f"haxe.xml.{STD_SHADOW_XML_PACKAGE_RENAMES[m.group(1)]}", span)
        if bare:
            span = STD_SHADOW_BARE_RE.sub(lambda m: STD_SHADOW_XML_PACKAGE_RENAMES[m.group(1)], span)
        return span

    return transform_code(text, one)

def std_shadow_output_stem(rel: Path) -> str:
    if rel.parent == Path(".") and rel.stem in STD_SHADOW_RENAMES:
        return STD_SHADOW_RENAMES[rel.stem]
    if rel.parent == Path("haxe") / "xml" and rel.stem in STD_SHADOW_XML_PACKAGE_RENAMES:
        return STD_SHADOW_XML_PACKAGE_RENAMES[rel.stem]
    return rel.stem

def convert_parenthesized_new(span: str) -> str:
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bnew\s*\(", span):
        if match.start() < i:
            continue
        class_open = match.end() - 1
        class_close = find_matching_right(span, class_open)
        if class_close < 0:
            continue
        j = class_close + 1
        while j < len(span) and span[j] in " \t":
            j += 1
        args_close = find_matching_right(span, j) if j < len(span) and span[j] == "(" else -1
        if args_close < 0:
            continue
        cls = convert_parenthesized_new(span[class_open + 1:class_close].strip())
        args = convert_parenthesized_new(span[j + 1:args_close].strip())
        out.append(span[i:match.start()])
        out.append(f"{state.AS3_HELPER}.createInstance({cls}, [{args}])")
        i = args_close + 1
    out.append(span[i:])
    return "".join(out)

def convert_as_is_operators(span: str) -> str:
    for operator, helper in (("as", "asType"), ("is", "isType")):
        span = convert_binary_type_operator(span, operator, helper)
    return span

def convert_binary_type_operator(span: str, operator: str, helper: str) -> str:
    i = 0
    while True:
        match = re.search(rf"\s+{operator}\s+", span[i:])
        if not match:
            return span
        op_start = i + match.start()
        op_end = i + match.end()
        if not is_word_operator(span, op_start, op_end, operator):
            i = op_end
            continue
        expr_start = find_expression_start(span, op_start)
        type_end = find_type_end(span, op_end)
        if expr_start < 0 or type_end <= op_end:
            i = op_end
            continue
        expression = span[expr_start:op_start].strip()
        type_name = span[op_end:type_end].strip()
        if not expression or not type_name:
            i = op_end
            continue
        replacement = f"{state.AS3_HELPER}.{helper}({expression}, {haxe_type_value(type_name)})"
        span = span[:expr_start] + replacement + span[type_end:]
        i = expr_start + len(replacement)

def is_word_operator(span: str, op_start: int, op_end: int, operator: str) -> bool:
    word_start = span.find(operator, op_start, op_end)
    before = span[word_start - 1] if word_start > 0 else ""
    after = span[word_start + len(operator)] if word_start + len(operator) < len(span) else ""
    return not (is_identifier_char(before) or is_identifier_char(after))

def find_type_end(span: str, index: int) -> int:
    i = index
    depth = 0
    while i < len(span):
        ch = span[i]
        if ch == "<":
            depth += 1
        elif ch == ">":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and not (is_identifier_char(ch) or ch in ".*"):
            break
        i += 1
    return i

def convert_in_operators(span: str) -> str:
    i = 0
    while True:
        match = re.search(r"\s+in\s+", span[i:])
        if not match:
            return span
        op_start = i + match.start()
        op_end = i + match.end()
        if not is_word_operator(span, op_start, op_end, "in"):
            i = op_end
            continue
        expr_start = find_expression_start(span, op_start)
        target_end = find_expression_end(span, op_end)
        if expr_start < 0 or target_end <= op_end:
            i = op_end
            continue
        if is_for_header_before(span, expr_start):
            i = op_end
            continue
        key = span[expr_start:op_start].strip()
        target = span[op_end:target_end].strip()
        replacement = f"{state.AS3_HELPER}.hasKey({target}, {key})"
        span = span[:expr_start] + replacement + span[target_end:]
        i = expr_start + len(replacement)

def is_for_header_before(span: str, expr_start: int) -> bool:
    j = skip_space_left(span, expr_start - 1)
    if j < 0 or span[j] != "(":
        return False
    word_end = skip_space_left(span, j - 1) + 1
    word_start = word_end - 1
    while word_start >= 0 and is_identifier_char(span[word_start]):
        word_start -= 1
    return span[word_start + 1:word_end] == "for"

def convert_try_finally(text: str) -> str:
    span, protected = protect_noncode(text)
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\btry\b", span[i:])
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected)
        start = i + match.start()
        block_open = skip_space_right(span, start + len("try"))
        if block_open >= len(span) or span[block_open] != "{":
            out.append(span[i:start + len("try")])
            i = start + len("try")
            continue
        try_close = find_matching_right(span, block_open)
        if try_close < 0:
            out.append(span[i:start + len("try")])
            i = start + len("try")
            continue
        after_try = skip_space_right(span, try_close + 1)
        catch_start = after_try
        catch_end = after_try
        while span.startswith("catch", catch_end):
            catch_paren = skip_space_right(span, catch_end + len("catch"))
            if catch_paren >= len(span) or span[catch_paren] != "(":
                break
            catch_paren_end = find_matching_right(span, catch_paren)
            if catch_paren_end < 0:
                break
            catch_block_open = skip_space_right(span, catch_paren_end + 1)
            if catch_block_open >= len(span) or span[catch_block_open] != "{":
                break
            catch_block_end = find_matching_right(span, catch_block_open)
            if catch_block_end < 0:
                break
            catch_end = skip_space_right(span, catch_block_end + 1)
        finally_start = catch_end
        if not span.startswith("finally", finally_start):
            out.append(span[i:start + len("try")])
            i = start + len("try")
            continue
        finally_open = skip_space_right(span, finally_start + len("finally"))
        if finally_open >= len(span) or span[finally_open] != "{":
            out.append(span[i:start + len("try")])
            i = start + len("try")
            continue
        finally_close = find_matching_right(span, finally_open)
        if finally_close < 0:
            out.append(span[i:start + len("try")])
            i = start + len("try")
            continue

        try_body = span[block_open + 1:try_close]
        catches = span[catch_start:catch_end]
        cleanup = span[finally_open + 1:finally_close]
        if catches and re.search(r"\breturn\b", try_body + catches):
            body = f"try\n{{{try_body}\n}}{catches}"
            replacement = f"return {state.AS3_HELPER}.finallyValue(function():Dynamic {{{body}\n}}, function():Void {{{cleanup}\n}});"
        elif catches:
            body = f"try\n{{{try_body}\n}}{catches}"
            replacement = f"{state.AS3_HELPER}.finallyRun(function():Void {{{body}\n}}, function():Void {{{cleanup}\n}});"
        elif re.search(r"\breturn\b", try_body):
            replacement = f"return {state.AS3_HELPER}.finallyValue(function():Dynamic {{{try_body}\n}}, function():Void {{{cleanup}\n}});"
        else:
            replacement = f"{state.AS3_HELPER}.finallyRun(function():Void {{{try_body}\n}}, function():Void {{{cleanup}\n}});"
        out.append(span[i:start])
        out.append(replacement)
        i = finally_close + 1

LOOP_HEAD_RE = re.compile(r"\b(?:while|for|do)\b")

SIMPLE_RETURN_RE = re.compile(
    r"return(?:[ \t]+(?:[A-Za-z_]\w*|-?\d+(?:\.\d+)?|true|false|null|__AS3_NONCODE_\d+__))?[ \t]*;"
)

def labeled_breaks_across_loops(span: str) -> list[tuple[str, int, int, int]]:
    found: list[tuple[str, int, int, int]] = []
    for match in re.finditer(r"(?m)^[ \t]*(loop\d+):\s*\n[ \t]*switch\s*\(", span):
        label = match.group(1)
        block_open = span.find("{", match.end())
        block_close = find_matching_right(span, block_open)
        if block_open < 0 or block_close < 0:
            continue
        for use in re.finditer(rf"\bbreak\s+{label}\s*;", span[block_open:block_close]):
            use_start = block_open + use.start()
            depth_loops = 0
            index = use_start
            while True:
                opener = find_enclosing_open_brace(span, index, block_open)
                if opener <= block_open:
                    break
                head = span[span.rfind("\n", 0, span.rfind("\n", 0, opener)) + 1:opener]
                if LOOP_HEAD_RE.search(head):
                    depth_loops += 1
                index = opener
            if depth_loops:
                found.append((label, use_start, block_open + use.end(), block_close))
    return found

def find_enclosing_open_brace(span: str, index: int, floor: int) -> int:
    depth = 0
    for pos in range(index - 1, floor - 1, -1):
        char = span[pos]
        if char == "}":
            depth += 1
        elif char == "{":
            if depth == 0:
                return pos
            depth -= 1
    return floor

def lower_switch_label_exits_across_loops(text: str) -> str:
    span, protected = protect_noncode(text)
    for _, use_start, use_end, block_close in reversed(labeled_breaks_across_loops(span)):
        follow = SIMPLE_RETURN_RE.match(span, skip_space_right(span, block_close + 1))
        if follow:
            span = span[:use_start] + follow.group(0) + span[use_end:]
    return restore_noncode(span, protected)

def convert_labeled_breaks(text: str) -> str:
    def one(span: str) -> str:
        span = re.sub(r"^(\s*)loop\d+:\s*\n", "", span, flags=re.MULTILINE)
        span = re.sub(r"\bbreak\s+loop\d+\s*;", "break;", span)
        span = re.sub(r"\bcontinue\s+loop\d+\s*;", "continue;", span)
        return span

    return transform_code(text, one)

def wrap_switch_statements(text: str) -> str:
    span, protected = protect_noncode(text)
    return restore_noncode(_wrap_switches(span, [0]), protected)

def _wrap_switches(span: str, counter: list[int]) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bswitch\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return "".join(out)
        start = i + match.start()
        paren = span.find("(", start)
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:start + len("switch")])
            i = start + len("switch")
            continue
        block_open = skip_space_right(span, close_paren + 1)
        if block_open >= len(span) or span[block_open] != "{":
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        block_close = find_matching_right(span, block_open)
        if block_close < 0:
            out.append(span[i:block_open + 1])
            i = block_open + 1
            continue
        indent = line_indent(span, start)
        inner = _wrap_switches(span[block_open + 1:block_close], counter)
        switch_src = span[start:block_open + 1] + inner + "}"
        out.append(span[i:start])
        out.append(_shim_switch(switch_src, block_open - start, indent, counter))
        i = block_close + 1

def switch_direct_jumps(switch_src: str, block_open: int, keyword: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    block_close = len(switch_src) - 1
    for use in re.finditer(rf"\b{keyword}\s*;", switch_src[block_open + 1:block_close]):
        pos = block_open + 1 + use.start()
        index = pos
        direct = True
        while True:
            opener = find_enclosing_open_brace(switch_src, index, block_open)
            if opener <= block_open:
                break
            if _block_keyword(switch_src, opener) in lexer.SWITCH_LOOP_KEYWORDS:
                direct = False
                break
            index = opener
        if direct:
            found.append((pos, block_open + 1 + use.end()))
    return found

def _shim_switch(switch_src: str, block_open: int, indent: str, counter: list[int]) -> str:
    if switch_direct_jumps(switch_src, block_open, "break"):
        stripped = strip_terminal_case_breaks(switch_src)
        if not switch_direct_jumps(stripped, block_open, "break"):
            switch_src = stripped
    if not switch_direct_jumps(switch_src, block_open, "break"):
        return switch_src
    continues = switch_direct_jumps(switch_src, block_open, "continue")
    flag = ""
    if continues:
        counter[0] += 1
        flag = f"_switchContinue{counter[0]}"
        for use_start, use_end in reversed(continues):
            switch_src = switch_src[:use_start] + f"{{ {flag} = true; break; }}" + switch_src[use_end:]
    shim = f"while(true)\n{indent}{{\n{indent}   {switch_src}\n{indent}   break;\n{indent}}}"
    if not flag:
        return shim
    return (f"var {flag}:Bool = false;\n{indent}{shim}\n"
            f"{indent}if({flag})\n{indent}{{\n{indent}   continue;\n{indent}}}")

SWITCH_CASE_LABEL_RE = re.compile(r"(?m)^[ \t]*(?:case\b[^\n]*?|default[ \t]*):[ \t]*$")

def switch_case_bodies(switch_src: str) -> list[tuple[int, int]] | None:
    block_open = switch_src.find("{", switch_src.find(")"))
    block_close = find_matching_right(switch_src, block_open)
    if block_open < 0 or block_close < 0:
        return None
    labels: list[tuple[int, int]] = []
    depth = 0
    index = block_open + 1
    while index < block_close:
        char = switch_src[index]
        if char in "{([":
            depth += 1
        elif char in "})]":
            depth -= 1
        elif depth == 0 and (index == 0 or switch_src[index - 1] == "\n"):
            match = SWITCH_CASE_LABEL_RE.match(switch_src, index, block_close)
            if match:
                labels.append((match.start(), match.end()))
                index = match.end()
                continue
        index += 1
    if not labels or switch_src[block_open + 1:labels[0][0]].strip():
        return None
    ends = [start for start, _ in labels[1:]] + [block_close]
    return [(label_end, end) for (_, label_end), end in zip(labels, ends)]

def strip_terminal_case_breaks(switch_src: str) -> str:
    bodies = switch_case_bodies(switch_src)
    if not bodies:
        return switch_src
    out: list[str] = []
    last = 0
    for start, end in bodies:
        body = switch_src[start:end]
        match = re.search(r"\n[ \t]*break[ \t]*;[ \t]*(?=\s*$)", body)
        if match:
            out.append(switch_src[last:start + match.start()])
            last = start + match.end()
    out.append(switch_src[last:])
    return "".join(out)

def switch_fallthrough_cases(text: str) -> list[str]:
    span, _ = protect_noncode(text)
    found: list[str] = []
    for match in re.finditer(r"\bswitch\s*\(", span):
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            continue
        block_open = skip_space_right(span, close_paren + 1)
        if block_open >= len(span) or span[block_open] != "{":
            continue
        block_close = find_matching_right(span, block_open)
        if block_close < 0:
            continue
        switch_src = span[match.start():block_close + 1]
        bodies = switch_case_bodies(switch_src)
        if not bodies:
            continue
        for start, end in bodies[:-1]:
            body = switch_src[start:end].strip()
            if not body:
                continue
            if re.search(r"(?:^|[;{}\s])(?:break|continue)(?:[ \t]+\w+)?[ \t]*;$", body):
                continue
            if re.search(r"(?:^|[;{}\s])(?:return|throw)\b[^;]*;$", body):
                continue
            label = switch_src[:start].rstrip().rsplit("\n", 1)[-1].strip()
            found.append(label)
    return found

def collapse_empty_integer_case_groups(text: str) -> str:
    span, protected = protect_noncode(text)
    label = r"(?:-?(?:0|[1-9][0-9]*)|__AS3_NONCODE_[0-9]+__)"
    pattern = re.compile(
        rf"(?m)^(?P<indent>[ \t]*)case[ \t]+(?P<first>{label})[ \t]*:"
        rf"(?P<tail>(?:(?:[ \t]*\r?\n)+(?P=indent)case[ \t]+{label}[ \t]*:)+)"
    )

    def is_literal(item: str) -> bool:
        marker = re.fullmatch(r"__AS3_NONCODE_([0-9]+)__", item)
        return marker is None or protected[int(marker.group(1))][:1] in {'"', "'"}

    def grouped(match: re.Match[str]) -> str:
        labels = re.findall(rf"\bcase[ \t]+({label})[ \t]*:", match.group(0))
        if not all(is_literal(item) for item in labels):
            return match.group(0)
        return f"{match.group('indent')}case {', '.join(labels)}:"

    BREAK = "\x00\n"
    span = re.sub(r"__AS3_NONCODE_([0-9]+)__",
                  lambda m: m.group(0) + BREAK if protected[int(m.group(1))].endswith("\n") else m.group(0), span)
    return restore_noncode(pattern.sub(grouped, span).replace(BREAK, ""), protected)

def haxe_type_value(type_name: str) -> str:
    if type_name in {"IMap"}:
        return python_string_literal(type_name)
    if "<" in type_name or ">" in type_name:
        return python_string_literal(type_name)
    return type_name

def convert_regex_literals(span: str) -> str:
    def one(match: re.Match[str]) -> str:
        body = match.group("body").replace('\\"', '"')
        literal = python_string_literal(body)
        flags = python_string_literal(match.group("flags"))
        return f"{match.group('prefix')}{state.AS3_HELPER}.re({literal}, {flags})"

    return state.REGEX_LITERAL_RE.sub(one, span)

def convert_regex_splits(span: str, protected: list[str] | None = None) -> str:
    regex_markers = {f"__AS3_NONCODE_{i}__" for i, s in enumerate(protected or ()) if s.startswith(f"{state.AS3_HELPER}.re(")}
    pos = len(span)
    while True:
        dot = span.rfind(".split(", 0, pos)
        if dot < 0:
            return span
        pos = dot
        arg = span[dot + len(".split("):]
        if not (arg.startswith(f"{state.AS3_HELPER}.re(")
                or any(arg.lstrip().startswith(marker) and arg.lstrip()[len(marker):].lstrip().startswith(")")
                       for marker in regex_markers)):
            continue
        start = find_expression_start(span, dot)
        while 0 <= start < dot and span[start] in "!~":
            start += 1
        open_index = dot + len(".split")
        close_index = find_matching_right(span, open_index)
        if start < 0 or close_index < 0:
            continue
        receiver = span[start:dot].strip()
        args = span[open_index + 1:close_index]
        span = f"{span[:start]}{state.AS3_HELPER}.splitRe({receiver}, {args}){span[close_index + 1:]}"
        pos = start

def convert_coercion_calls(span: str) -> str:
    span = re.sub(r"\bnew\s+String\s*\(", "Std.string(", span)
    span = re.sub(r"\bnew\s+Int\s*\(", f"{state.AS3_HELPER}.toInt(", span)
    span = re.sub(r"\bnew\s+UInt\s*\(", f"{state.AS3_HELPER}.toUInt(", span)
    span = re.sub(r"\bnew\s+Float\s*\(", f"{state.AS3_HELPER}.toFloat(", span)
    span = re.sub(r"\bnew\s+Bool\s*\(", f"{state.AS3_HELPER}.toBool(", span)
    span = re.sub(r"\bString\s*\(", "Std.string(", span)
    span = re.sub(r"\bnew\s+Std\.string\s*\(", "Std.string(", span)
    span = re.sub(r"\bnew\s+port\.runtime\.As3\.asObject\s*\([^)]*\)", "{}", span)
    span = re.sub(r"\bInt\s*\(", f"{state.AS3_HELPER}.toInt(", span)
    span = re.sub(r"\bUInt\s*\(", f"{state.AS3_HELPER}.toUInt(", span)
    span = re.sub(r"\bFloat\s*\(", f"{state.AS3_HELPER}.toFloat(", span)
    span = re.sub(r"\bBool\s*\(", f"{state.AS3_HELPER}.toBool(", span)
    span = re.sub(r"(?<!new\s)\bXML\s*\(", "new XML(", span)
    span = re.sub(r"\bDynamic\s*\(", f"{state.AS3_HELPER}.asObject(", span)
    span = re.sub(r"\bnew\s+port\.runtime\.As3\.asObject\s*\([^)]*\)", "{}", span)
    span = re.sub(r"(?<![\w.])(?<!function )trace\s*\(", f"{state.AS3_HELPER}.nativeTrace(", span)
    span = re.sub(r"\bMath\.min\s*\(", f"{state.AS3_HELPER}.mathMin(", span)
    span = re.sub(r"\bMath\.max\s*\(", f"{state.AS3_HELPER}.mathMax(", span)
    span = specialize_binary_math_calls(span)
    span = convert_class_cast_calls(span)
    return span

def specialize_binary_math_calls(span: str) -> str:
    for name in ("mathMin", "mathMax"):
        needle = f"{state.AS3_HELPER}.{name}("
        search_end = len(span)
        while True:
            start = span.rfind(needle, 0, search_end)
            if start < 0:
                break
            open_index = start + len(needle) - 1
            close_index = find_matching_right(span, open_index)
            if close_index >= 0:
                args = split_top_level_commas(span[open_index + 1:close_index])
                if len(args) == 2:
                    replacement = f"{state.AS3_HELPER}.{name}2({span[open_index + 1:close_index]})"
                    span = span[:start] + replacement + span[close_index + 1:]
            search_end = start
    return span

def convert_class_cast_calls(span: str) -> str:
    for name in sorted(state.AS3_CAST_CALL_TYPES, key=len, reverse=True):
        span = re.sub(
            rf"(?<!new\s)(?<![\w.]){re.escape(name)}\s*\(((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\([^()\n;]*\)|[^()\n;])+)\)",
            lambda m, type_name=name: f"{state.AS3_HELPER}.asType({m.group(1).strip()}, {type_name})",
            span,
        )
    span = re.sub(
        r"(?<!new\s)(?<!function\s)(?<![\w.])([Cc]lass_\d+)\s*\(((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\([^()\n;:]*\)|[^()\n;,:])+)\)",
        lambda m: f"{state.AS3_HELPER}.asType({m.group(2).strip()}, {m.group(1)})",
        span,
    )
    imported = (set(re.findall(r"(?m)^\s*import\s+[\w.]+\.([A-Z]\w*)\s*;", span))
                | set(re.findall(r"(?:\b(?:var|const)\s+\w+|[(,]\s*\w+|\))\s*:\s*([A-Z]\w*)\b(?![.<])", span))
                | set(re.findall(r"(?<![\w.])([A-Z]\w*)\.[a-z_]\w*", span))) - CAST_CALL_EXCLUDED
    imported |= set(state.TREE_CLASS_NAMES.split()) - CAST_CALL_EXCLUDED
    imported -= set(re.findall(r"\bfunction\s+(?:get\s+|set\s+)?([A-Z]\w*)", span))
    if imported:
        names = "|".join(sorted(map(re.escape, imported), key=len, reverse=True))
        span = re.sub(
            rf"(?<!new\s)(?<!function\s)(?<![\w.])({names})\s*\(((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\([^()\n;:]*\)"
            rf"|[^()\n;,:])+)\)",
            lambda m: f"{state.AS3_HELPER}.asType({m.group(2).strip()}, {m.group(1)})",
            span,
        )
    return span

CAST_CALL_EXCLUDED = {"String", "Number", "Boolean", "Object", "Array", "XML", "XMLList", "Vector", "Date", "Class",
                      "Std", "Math", "Reflect", "Type", "StringTools", "Lambda"}

def convert_flash_constants(span: str) -> str:
    span = re.sub(r'\bendian\s*=\s*"littleEndian"', "endian = flash.utils.Endian.LITTLE_ENDIAN", span)
    span = re.sub(r'\bendian\s*=\s*"bigEndian"', "endian = flash.utils.Endian.BIG_ENDIAN", span)
    span = re.sub(
        r"([A-Za-z_]\w*)\.b\.writeBytes\(([^;\n]+)\)",
        lambda m: f"{m.group(1)}.getData().writeBytes({m.group(2)})",
        span,
    )
    return span

def convert_comma_expressions(span: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(span):
        if span[i] != "(":
            out.append(span[i])
            i += 1
            continue
        close = find_matching_right(span, i)
        if close < 0:
            out.append(span[i])
            i += 1
            continue
        inner = span[i + 1:close]
        parts = split_top_level_commas(inner)
        if len(parts) == 2 and all(is_comma_assignment_part(part) for part in parts):
            out.append(f"({comma_helper_expression(parts)})")
        elif len(parts) >= 3 and all(is_comma_assignment_part(part) for part in parts[:-1]) and is_condition_parenthesis(span, i):
            out.append(f"({comma_helper_expression(parts)})")
        else:
            out.append("(")
            out.append(convert_comma_expressions(inner))
            out.append(")")
        i = close + 1
    return "".join(out)

def comma_helper_expression(parts: list[str]) -> str:
    expression = parts[-1].strip()
    for part in reversed(parts[:-1]):
        expression = f"{state.AS3_HELPER}.comma({part.strip()}, {expression})"
    return expression

def is_condition_parenthesis(span: str, open_index: int) -> bool:
    i = skip_space_left(span, open_index - 1)
    end = i + 1
    while i >= 0 and is_identifier_char(span[i]):
        i -= 1
    word = span[i + 1:end]
    return word in {"if", "while"}

def is_call_parenthesis(span: str, open_index: int) -> bool:
    previous = skip_space_left(span, open_index - 1)
    if previous >= 0 and is_identifier_char(span[previous]):
        end = previous + 1
        start = previous
        while start >= 0 and is_identifier_char(span[start]):
            start -= 1
        if span[start + 1:end] in {"return", "if", "while", "switch", "for"}:
            return False
    return previous >= 0 and (is_identifier_char(span[previous]) or span[previous] in ")]")

def is_comma_assignment_part(part: str) -> bool:
    match = re.search(r"(?<![!<>=])=(?!=)", part)
    if not match:
        return False
    lhs = part[:match.start()]
    return ":" not in lhs

def convert_regex_string_replace(span: str) -> str:
    protected_text, protected = protect_noncode(span)
    protected_text = re.sub(
        rf"([A-Za-z_]\w*)\.replace\(({re.escape(state.AS3_HELPER)}\.re\([^\n)]*?\))\s*,\s*([^\n)]*?)\)",
        lambda m: f"{state.AS3_HELPER}.replace({m.group(1)}, {m.group(2)}, {m.group(3).strip()})",
        protected_text,
    )
    return restore_noncode(protected_text, protected)

def convert_for_in_loops(span: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfor\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return "".join(out)
        start = i + match.start()
        paren = span.find("(", start)
        close = find_matching_right(span, paren)
        if close < 0:
            out.append(span[i:start + 3])
            i = start + 3
            continue
        header = span[paren + 1:close]
        in_match = re.match(r"\s*([A-Za-z_]\w*)\s+in\s+(.+)\s*$", header, flags=re.DOTALL)
        out.append(span[i:start])
        if in_match and not in_match.group(2).strip().lstrip("(").startswith(state.AS3_HELPER + ".values("):
            name, target = in_match.group(1), in_match.group(2).strip()
            body_open = skip_space_right(span, close + 1)
            if not name.endswith(state.FOR_IN_DYNAMIC_KEY_MARK):
                out.append(f"for({name} in {state.AS3_HELPER}.keys({target}))")
            elif body_open < len(span) and span[body_open] == "{":
                name = name[:-len(state.FOR_IN_DYNAMIC_KEY_MARK)]
                out.append(f"for(__key_{name} in {state.AS3_HELPER}.dynamicKeys({target}))")
                out.append(span[close + 1:body_open + 1])
                out.append(f"\n{line_indent(span, start)}   var {name}:Dynamic = __key_{name};")
                i = body_open + 1
                continue
            else:
                out.append(f"for({name[:-len(state.FOR_IN_DYNAMIC_KEY_MARK)]} in {state.AS3_HELPER}.dynamicKeys({target}))")
        else:
            out.append(span[start:close + 1].replace(state.FOR_IN_DYNAMIC_KEY_MARK + " in ", " in "))
        i = close + 1

CHAINED_INDEX_STORE_RE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)(?P<a>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\[[^\]\n=]+\])\s*=(?!=)\s*"
    r"(?P<b>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\[[^\]\n=]+\])\s*=(?!=)\s*(?P<value>[^;\n]+);[ \t]*$")

def convert_index_assignments(span: str) -> str:
    span = CHAINED_INDEX_STORE_RE.sub(
        lambda m: f"{m.group('indent')}{m.group('b')} = {m.group('value')};\n"
                  f"{m.group('indent')}{m.group('a')} = {m.group('b')};", span)
    span = re.sub(
        r"(?P<op>\+\+|--)\s*(?P<target>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*(?P<key>[^\]\n]+?)\s*\];",
        lambda m: (
            f"{state.AS3_HELPER}.setIndex({m.group('target')}, {m.group('key').strip()}, "
            f"{state.AS3_HELPER}.numeric('{ '+' if m.group('op') == '++' else '-' }', "
            f"{state.AS3_HELPER}.index({m.group('target')}, {m.group('key').strip()}), 1));"
        ),
        span,
    )
    span = re.sub(
        r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*([^\]\n]+?)\s*\]\s*\[\s*([^\]\n]+?)\s*\](\+\+|--)",
        lambda m: (
            f"{state.AS3_HELPER}.setIndex({state.AS3_HELPER}.index({m.group(1)}, {m.group(2).strip()}), {m.group(3).strip()}, "
            f"{state.AS3_HELPER}.index({state.AS3_HELPER}.index({m.group(1)}, {m.group(2).strip()}), {m.group(3).strip()}) "
            f"{'+' if m.group(4) == '++' else '-'} 1)"
        ),
        span,
    )
    span = re.sub(
        r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*([^\]\n]+?)\s*\](\+\+|--)",
        lambda m: (
            f"{state.AS3_HELPER}.setIndex({m.group(1)}, {m.group(2).strip()}, "
            f"{state.AS3_HELPER}.index({m.group(1)}, {m.group(2).strip()}) {'+' if m.group(3) == '++' else '-'} 1)"
        ),
        span,
    )
    compound_ops = {
        "|=": "|",
        "&=": "&",
        "^=": "^",
        "+=": "+",
        "-=": "-",
        "*=": "*",
        "/=": "/",
        "%=": "%",
    }
    compound_re = re.compile(
        r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*([^\]\n]+?)\s*\]\s*(\|=|&=|\^=|\+=|-=|\*=|/=|%=)\s*([^;\n]+);"
    )
    nested_compound_re = re.compile(
        r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*([^\]\n]+?)\s*\]\s*\[\s*([^\]\n]+?)\s*\]\s*"
        r"(\|=|&=|\^=|\+=|-=|\*=|/=|%=)\s*([^;\n]+);"
    )

    def compound_repl(match: re.Match[str]) -> str:
        target = match.group(1)
        key = match.group(2).strip()
        op = compound_ops[match.group(3)]
        value = match.group(4).strip()
        current = f"{state.AS3_HELPER}.index({target}, {key})"
        return f"{state.AS3_HELPER}.setIndex({target}, {key}, {current} {op} {value});"

    def nested_compound_repl(match: re.Match[str]) -> str:
        target = f"{state.AS3_HELPER}.index({match.group(1)}, {match.group(2).strip()})"
        key = match.group(3).strip()
        op = compound_ops[match.group(4)]
        value = match.group(5).strip()
        current = f"{state.AS3_HELPER}.index({target}, {key})"
        return f"{state.AS3_HELPER}.setIndex({target}, {key}, {current} {op} {value});"

    span = nested_compound_re.sub(nested_compound_repl, span)
    span = compound_re.sub(compound_repl, span)
    span = re.sub(
        r"\b(?P<base>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\[\s*(?P<key>[^\]\n]+?)\s*\]"
        r"(?P<rest>(?:\s*\.[A-Za-z_]\w*\s*\[\s*[^\]\n]+?\s*\])+)\s*=(?!=)\s*(?P<value>[^;\n]+);",
        chained_index_assignment,
        span,
    )
    span = re.sub(
        r"(?<![\w.])([A-Za-z_]\w*)\s*\[\s*([^\]\n]+?)\s*\]\s*\[\s*([^\]\n]+?)\s*\]\s*\[\s*([^\]\n]+?)\s*\]\s*=(?!=)\s*([^;\n]+);",
        lambda m: (
            f"{state.AS3_HELPER}.setIndex("
            f"{state.AS3_HELPER}.index({state.AS3_HELPER}.index({m.group(1)}, {m.group(2).strip()}), {m.group(3).strip()}), "
            f"{m.group(4).strip()}, {m.group(5).strip()});"
        ),
        span,
    )
    span = re.sub(
        r"(?<![\w.])([A-Za-z_]\w*)\s*\[\s*([^\]\n]+?)\s*\]\s*\[\s*([^\]\n]+?)\s*\]\s*=(?!=)\s*([^;\n]+);",
        lambda m: f"{state.AS3_HELPER}.setIndex({state.AS3_HELPER}.index({m.group(1)}, {m.group(2).strip()}), {m.group(3).strip()}, {m.group(4).strip()});",
        span,
    )
    out: list[str] = []
    i = 0
    last_end = 0
    while i < len(span):
        bracket = span.find("[", i)
        if bracket < 0:
            out.append(span[i:])
            return "".join(out)
        target_start = parse_atom_left(span, skip_space_left(span, bracket - 1))
        close = find_matching_right(span, bracket)
        if target_start < 0 or close < 0:
            out.append(span[i:bracket + 1])
            i = bracket + 1
            continue
        after = skip_space_right(span, close + 1)
        if after >= len(span) or span[after] != "=" or (after + 1 < len(span) and span[after + 1] == "="):
            out.append(span[i:close + 1])
            i = close + 1
            continue
        semi = statement_semicolon(span, after + 1)
        if semi < 0:
            out.append(span[i:bracket + 1])
            i = bracket + 1
            continue
        target = span[target_start:bracket].strip()
        key = span[bracket + 1:close].strip()
        value = span[after + 1:semi].strip()
        if target_start < i:
            if target_start < last_end:
                out.append(span[i:bracket + 1])
                i = bracket + 1
                continue
            copied = "".join(out)
            out = [copied[:len(copied) - (i - target_start)]]
        else:
            out.append(span[i:target_start])
        out.append(f"{state.AS3_HELPER}.setIndex({target}, {key}, {value});")
        i = semi + 1
        last_end = i
    return "".join(out)

def statement_semicolon(span: str, start: int) -> int:
    depth = 0
    for k in range(start, len(span)):
        ch = span[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return span.find(";", start)
        elif ch == ";" and depth == 0:
            return k
    return span.find(";", start)

def convert_length_assignments(span: str) -> str:
    return re.sub(
        r"(?P<indent>^[ \t]*)(?P<target>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.length\s*=\s*(?P<value>[^;\n]+);",
        lambda m: f"{m.group('indent')}{state.AS3_HELPER}.setLength({m.group('target')}, {m.group('value').strip()});",
        span,
        flags=re.MULTILINE,
    )

def chained_index_assignment(match: re.Match[str]) -> str:
    target = f"{state.AS3_HELPER}.index({match.group('base')}, {match.group('key').strip()})"
    pieces = re.findall(r"\.\s*([A-Za-z_]\w*)\s*\[\s*([^\]\n]+?)\s*\]", match.group("rest"))
    if not pieces:
        return match.group(0)
    for field, key in pieces[:-1]:
        target = f"{state.AS3_HELPER}.index({target}.{field}, {key.strip()})"
    field, key = pieces[-1]
    return f"{state.AS3_HELPER}.setIndex({target}.{field}, {key.strip()}, {match.group('value').strip()});"

def convert_index_reads(span: str) -> str:
    marker_prefix = "__AS3_INDEX_NONCODE_"
    protected_span, protected = protect_noncode(span, marker_prefix)
    span = protected_span
    keywords = {"return", "throw", "new"}
    for _ in range(4):
        replacements: list[tuple[int, int, str]] = []
        i = 0
        while True:
            bracket = span.find("[", i)
            if bracket < 0:
                break
            target_start = parse_atom_left(span, skip_space_left(span, bracket - 1))
            close = find_matching_right(span, bracket)
            if target_start < 0 or close < 0:
                i = bracket + 1
                continue
            after = skip_space_right(span, close + 1)
            if after < len(span) and span[after] == "=" and not (after + 1 < len(span) and span[after + 1] == "="):
                i = close + 1
                continue
            target = span[target_start:bracket].strip()
            lead = re.match(r"\s*(?:return|throw)\s+(?=\[)", span[target_start:bracket])
            if lead:
                target_start += lead.end()
                target = span[target_start:bracket].strip()
            if target in keywords or target.startswith(state.AS3_HELPER + ".index("):
                i = close + 1
                continue
            marker = re.fullmatch(re.escape(marker_prefix) + r"(\d+)__", target)
            if (marker and protected[int(marker.group(1))].lstrip().startswith(("//", "/*"))
                    or re.fullmatch(r"(?:__AS3_NONCODE_\d+__)+", target)):
                i = bracket + 1
                continue
            key = span[bracket + 1:close].strip()
            replacements.append((target_start, close + 1, f"{state.AS3_HELPER}.index({target}, {key})"))
            i = close + 1
        if not replacements:
            return restore_noncode(span, protected, marker_prefix)
        changed = False
        blocked: list[tuple[int, int]] = []
        for start, end, replacement in sorted(replacements, reverse=True):
            if any(not (end <= used_start or start >= used_end) for used_start, used_end in blocked):
                continue
            span = span[:start] + replacement + span[end:]
            blocked.append((start, start + len(replacement)))
            changed = True
        if not changed:
            return restore_noncode(span, protected, marker_prefix)
    return restore_noncode(span, protected, marker_prefix)

def convert_dynamic_field_access(span: str) -> str:
    dynamic_fields = {"add", "always"}
    for field in sorted(dynamic_fields):
        span = re.sub(
            rf"\b([A-Za-z_]\w*)\.{field}\s*=\s*([^;\n]+);",
            lambda m, name=field: f'{state.AS3_HELPER}.setField({m.group(1)}, "{name}", {m.group(2).strip()});',
            span,
        )
        span = re.sub(
            rf"\b([A-Za-z_]\w*)\.{field}\s*\[([^\]\n]+)\]",
            lambda m, name=field: f'{state.AS3_HELPER}.index({state.AS3_HELPER}.field({m.group(1)}, "{name}"), {m.group(2).strip()})',
            span,
        )
        span = re.sub(
            rf"\b([A-Za-z_]\w*)\.{field}\b(?!\s*\()",
            lambda m, name=field: f'{state.AS3_HELPER}.field({m.group(1)}, "{name}")',
            span,
        )
    return span

def convert_numeric_dynamic_operations(span: str) -> str:
    span = convert_compound_assignment_call_args(span)
    span = re.sub(
        rf"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*-=\s*([^;\n]+);",
        lambda m: f"{m.group(1)} = {state.AS3_HELPER}.numeric('-', {m.group(1)}, {m.group(2).strip()});",
        span,
    )
    return wrap_index_numeric_operations(span)

def convert_compound_assignment_call_args(span: str) -> str:
    compound_ops = {
        "+=": "+",
        "-=": "-",
        "*=": "*",
        "/=": "/",
        "%=": "%",
    }

    def repl(match: re.Match[str]) -> str:
        name = match.group("name")
        op = compound_ops[match.group("op")]
        value = match.group("value").strip()
        return (
            f"{match.group('indent')}{name} = {state.AS3_HELPER}.numeric('{op}', {name}, {value});\n"
            f"{match.group('indent')}{match.group('callee')}({match.group('prefix')}{name},{match.group('rest')});"
        )

    return re.sub(
        r"(?P<indent>^[ \t]*)(?P<callee>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\((?P<prefix>\s*)"
        r"(?P<name>[A-Za-z_]\w*)\s*(?P<op>\+=|-=|\*=|/=|%=)\s*(?P<value>[^,\n]+),(?P<rest>[^;\n]*?)\);",
        repl,
        span,
        flags=re.MULTILINE,
    )

def wrap_index_numeric_operations(span: str) -> str:
    out: list[str] = []
    i = 0
    needle = f"{state.AS3_HELPER}.index("
    while i < len(span):
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(needle) - 1
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:start + len(needle)])
            i = start + len(needle)
            continue
        op_index = skip_space_right(span, close_index + 1)
        if op_index >= len(span) or span[op_index] not in "+-*/%":
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        if op_index + 1 < len(span) and span[op_index + 1] == span[op_index]:
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        right_start = skip_space_right(span, op_index + 1)
        right_end = find_numeric_rhs_end(span, right_start, span[op_index])
        right = span[right_start:right_end].strip()
        if not right:
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        if span[op_index] == "+" and not re.fullmatch(r"\d+(?:\.\d+)?", right):
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        out.append(span[i:start])
        out.append(f"{state.AS3_HELPER}.numeric('{span[op_index]}', {span[start:close_index + 1]}, {right})")
        i = right_end

def find_numeric_rhs_end(span: str, start: int, op: str = "") -> int:
    stops = "+-*/%<>=!&|^?" if op in ("*", "/", "%") else "+-<>=!&|^?"
    depth = 0
    i = start
    operand = False
    while i < len(span):
        ch = span[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return i
            depth -= 1
            operand = True
        elif depth == 0 and ch in ",;:\n":
            return i
        elif depth == 0 and op and operand and ch in stops:
            return i
        elif depth == 0 and not ch.isspace():
            operand = ch not in "+-*/%<>=!&|^?~"
        i += 1
    return i

def convert_as3_string_methods(span: str) -> str:
    methods = {
        "indexOf": "valueIndexOf",
        "match": "stringMatch",
        "replace": "stringReplace",
        "search": "stringSearch",
        "slice": "stringSlice",
        "substr": "stringSubstr",
    }
    i = 0
    while i < len(span):
        found: tuple[int, str] | None = None
        for method in methods:
            match = re.search(rf"\.{method}\s*\(", span[i:])
            if match is None:
                continue
            absolute = i + match.start()
            if found is None or absolute < found[0]:
                found = (absolute, method)
        if found is None:
            return span
        dot, method = found
        call_open = span.find("(", dot)
        call_close = find_matching_right(span, call_open)
        expr_start = find_expression_start(span, dot)
        if call_open < 0 or call_close < 0 or expr_start < 0:
            i = dot + 1
            continue
        if span[max(0, expr_start - 4):expr_start] == "new ":
            expr_start -= 4
        target = span[expr_start:dot].strip()
        if target.startswith("return "):
            expr_start += len("return ")
            target = target[len("return "):].strip()
        args = span[call_open + 1:call_close].strip()
        helper = methods[method]
        arg_tail = f", {args}" if args else ""
        replacement = f"{state.AS3_HELPER}.{helper}({target}{arg_tail})"
        span = span[:expr_start] + replacement + span[call_close + 1:]
        i = expr_start
    return span

INDEXABLE_TYPE_PATTERN = r"(?:String|Array<[\w.]+>|Vector<[^>]+>)"

TYPED_FIELD_CHAIN_INDEX_OF = True

def _indexable_fields() -> set[str]:
    table = load_element_types() or {}
    return set(table.get("arrays") or ()) | set(table.get("strings") or ())

def _flat_postfix_chain(expr: str) -> str:
    flat = expr
    while True:
        reduced = re.sub(r"\([^()\[\]]*\)|\[[^()\[\]]*\]", "", flat)
        if reduced == flat:
            return flat
        flat = reduced

def _postfix_chain(expr: str) -> bool:
    return re.fullmatch(r"[\w$.]+", _flat_postfix_chain(expr.strip())) is not None

DECLARED_ARRAY_SLICES = True

_SLICE_TARGET_RE = re.compile(r"^(?:[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*|\[[\w$.]+\])*\.)?([A-Za-z_$][\w$]*)$")

def restore_declared_array_slices(span: str) -> str:
    if not DECLARED_ARRAY_SLICES:
        return span
    arrays = set((load_element_types() or {}).get("arrays") or ())
    if not arrays:
        return span
    needle = f"{state.AS3_HELPER}.stringSlice("
    out: list[str] = []
    i = 0
    while True:
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(needle) - 1
        close_index = find_matching_right(span, open_index)
        out.append(span[i:start])
        if close_index < 0:
            out.append(needle)
            i = start + len(needle)
            continue
        args = [arg.strip() for arg in split_top_level_commas(span[open_index + 1:close_index])]
        target = _SLICE_TARGET_RE.match(_flat_postfix_chain(args[0])) if args and _postfix_chain(args[0]) else None
        if (target and len(args) >= 2 and target.group(1) in arrays
                and not target.group(1).startswith(("_loc", "param"))):
            out.append(f"{args[0]}.slice({', '.join(args[1:])})")
        else:
            out.append(span[start:close_index + 1])
        i = close_index + 1

def restore_typed_index_of_body(body: str, types: dict[str, str], class_name: str | None) -> str:
    needle = f"{state.AS3_HELPER}.valueIndexOf("
    out: list[str] = []
    i = 0
    while True:
        start = body.find(needle, i)
        if start < 0:
            out.append(body[i:])
            return "".join(out)
        open_index = start + len(needle) - 1
        close_index = find_matching_right(body, open_index)
        if close_index < 0:
            out.append(body[i:start + len(needle)])
            i = start + len(needle)
            continue
        args = split_top_level_commas(body[open_index + 1:close_index])
        target = args[0].strip() if args else ""
        pieces = target.split(".")
        local = pieces[-1]
        qualified_current_class = len(pieces) == 2 and pieces[0] == class_name
        simple_target = len(pieces) == 1 or (len(pieces) == 2 and pieces[0] == "this") or qualified_current_class
        out.append(body[i:start])
        declared = (TYPED_FIELD_CHAIN_INDEX_OF and len(pieces) > 1 and not local.startswith(("_loc", "param"))
                    and local in _indexable_fields())
        if (len(args) in (2, 3) and (simple_target or declared)
                and all(re.fullmatch(r"[A-Za-z_]\w*", piece) for piece in pieces)
                and (types.get(local) or declared)):
            out.append(f"{target}.indexOf({', '.join(arg.strip() for arg in args[1:])})")
        else:
            out.append(body[start:close_index + 1])
        i = close_index + 1

def restore_typed_index_of_calls(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    visible_types: dict[str, str] = {}
    function_spans = nested_function_spans(span)
    field_pattern = re.compile(
        rf"^[ \t]*(?:public|private|protected|internal)?\s*(?:static\s+)?var\s+"
        rf"([A-Za-z_]\w*)\s*:\s*({INDEXABLE_TYPE_PATTERN})(?=\s|[=,;)]|/\*|$)",
        re.MULTILINE,
    )
    for match in field_pattern.finditer(span):
        if not any(start <= match.start() < end for start, end in function_spans):
            visible_types[match.group(1)] = match.group(2)

    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body_open = skip_space_right(span, close_paren + 1)
        while body_open < len(span) and span[body_open] != "{":
            body_open += 1
        if body_open >= len(span):
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue

        body = span[body_open + 1:body_close]
        types = dict(visible_types)
        for param in split_top_level_commas(span[paren + 1:close_paren]):
            typed = re.match(rf"\s*([A-Za-z_]\w*)\s*:\s*({INDEXABLE_TYPE_PATTERN})(?=\s|[=,;)]|/\*|$)", param)
            if typed:
                types[typed.group(1)] = typed.group(2)
        for typed in re.finditer(
            rf"\bvar\s+([A-Za-z_]\w*)\s*:\s*({INDEXABLE_TYPE_PATTERN})(?=\s|[=,;)]|/\*|$)",
            body,
        ):
            types[typed.group(1)] = typed.group(2)

        out.append(span[i:body_open + 1])
        out.append(restore_typed_index_of_body(body, types, class_name))
        out.append("}")
        i = body_close + 1

AUDITED_TYPED_VECTOR_READS: dict[tuple[str, str], set[str]] = {
    ("class_64", "method_1010"): {"var_6931"},
    ("class_135", "method_4976"): {"var_8674", "var_10741"},
    ("class_598", "method_619"): {"var_1636"},
    ("class_600", "method_619"): {"var_1636"},
    ("class_605", "method_619"): {"var_1636"},
    ("class_605", "method_5759"): {"var_1636"},
    ("class_607", "method_619"): {"var_1636"},
    ("class_614", "method_619"): {"var_1636"},
    ("class_618", "method_5377"): {"var_13320"},
    ("class_637", "method_6511"): {"_loc3_"},
    ("class_691", "method_3149"): {"var_15010"},
    ("class_555", "method_8269"): {"var_12013"},
}

def restore_typed_vector_index_read_body(body: str, types: dict[str, str],
                                         class_name: str | None,
                                         audited_fields: set[str],
                                         exact_reads: set[tuple[str, str]]) -> str:
    needle = f"{state.AS3_HELPER}.index("
    out: list[str] = []
    i = 0
    while True:
        start = body.find(needle, i)
        if start < 0:
            out.append(body[i:])
            return "".join(out)
        open_index = start + len(needle) - 1
        close_index = find_matching_right(body, open_index)
        if close_index < 0:
            out.append(body[i:start + len(needle)])
            i = start + len(needle)
            continue
        args = split_top_level_commas(body[open_index + 1:close_index])
        target = args[0].strip() if args else ""
        key = args[1].strip() if len(args) == 2 else ""
        pieces = target.split(".")
        local = pieces[-1]
        qualified_current_class = len(pieces) == 2 and pieces[0] == class_name
        simple_target = len(pieces) == 1 or (len(pieces) == 2 and pieces[0] == "this") or qualified_current_class
        simple_key = (re.fullmatch(r"-?\d+", key) is not None
                      or (re.fullmatch(r"[A-Za-z_]\w*", key) is not None
                          and types.get(key) in {"Int", "UInt"}))
        out.append(body[i:start])
        audited_target = local in audited_fields
        exact_read = (target, key) in exact_reads
        if exact_read:
            target = restore_typed_vector_index_read_body(
                target, types, class_name, audited_fields, exact_reads
            )
            out.append(f"{target}[{key}]")
        elif (audited_target and len(args) == 2 and simple_target and simple_key
                and all(re.fullmatch(r"[A-Za-z_]\w*", piece) for piece in pieces)
                and types.get(local, "").startswith("Vector<")):
            out.append(f"{target}[{key}]")
        else:
            out.append(body[start:close_index + 1])
        i = close_index + 1

def restore_typed_vector_index_reads(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    type_pattern = r"(?:Vector<[^>]+>|Int|UInt)"
    visible_types: dict[str, str] = {}
    function_spans = nested_function_spans(span)
    for match in re.finditer(
        rf"^[ \t]*(?:public|private|protected|internal)?\s*(?:static\s+)?var\s+"
        rf"([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)",
        span,
        re.MULTILINE,
    ):
        if not any(start <= match.start() < end for start, end in function_spans):
            visible_types[match.group(1)] = match.group(2)

    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body_open = skip_space_right(span, close_paren + 1)
        while body_open < len(span) and span[body_open] != "{":
            body_open += 1
        if body_open >= len(span):
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue

        body = span[body_open + 1:body_close]
        lookup = ((class_name or "").lower(), match.group(1))
        audited_fields = next((v for (c, m), v in AUDITED_TYPED_VECTOR_READS.items() if (c.lower(), m) == lookup),
                              set())
        exact_reads = next((v for (c, m), v in audited_tables.AUDITED_EXACT_VECTOR_READS.items() if (c.lower(), m) == lookup),
                           set())
        types = dict(visible_types)
        for param in split_top_level_commas(span[paren + 1:close_paren]):
            typed = re.match(rf"\s*([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", param)
            if typed:
                types[typed.group(1)] = typed.group(2)
        for typed in re.finditer(
            rf"\bvar\s+([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", body
        ):
            types[typed.group(1)] = typed.group(2)

        out.append(span[i:body_open + 1])
        out.append(restore_typed_vector_index_read_body(
            body, types, class_name, audited_fields, exact_reads
        ))
        out.append("}")
        i = body_close + 1

def restore_typed_vector_sort_body(body: str, types: dict[str, str],
                                   class_name: str | None) -> str:
    needle = f"{state.AS3_HELPER}.arraySort("
    lines: list[str] = []
    for line in body.splitlines(keepends=True):
        start = line.find(needle)
        if start < 0 or start != len(line) - len(line.lstrip()):
            lines.append(line)
            continue
        open_index = start + len(needle) - 1
        close_index = find_matching_right(line, open_index)
        if close_index < 0 or line[close_index + 1:].strip() != ";":
            lines.append(line)
            continue
        args = split_top_level_commas(line[open_index + 1:close_index])
        if len(args) != 2 or not args[1].strip():
            lines.append(line)
            continue
        target = args[0].strip()
        pieces = target.split(".")
        local = pieces[-1]
        qualified_current_class = len(pieces) == 2 and pieces[0] == class_name
        simple_target = len(pieces) == 1 or (len(pieces) == 2 and pieces[0] == "this") or qualified_current_class
        if (simple_target and all(re.fullmatch(r"[A-Za-z_]\w*", piece) for piece in pieces)
                and types.get(local, "").startswith("Vector<")):
            ending = "\n" if line.endswith("\n") else ""
            lines.append(f"{line[:start]}{target}.sort({args[1].strip()});{ending}")
        else:
            lines.append(line)
    return "".join(lines)

def restore_typed_vector_sorts(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    type_pattern = r"Vector<[^>]+>"
    visible_types: dict[str, str] = {}
    function_spans = nested_function_spans(span)
    for match in re.finditer(
        rf"^[ \t]*(?:public|private|protected|internal)?\s*(?:static\s+)?var\s+"
        rf"([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)",
        span,
        re.MULTILINE,
    ):
        if not any(start <= match.start() < end for start, end in function_spans):
            visible_types[match.group(1)] = match.group(2)

    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body_open = skip_space_right(span, close_paren + 1)
        while body_open < len(span) and span[body_open] != "{":
            body_open += 1
        if body_open >= len(span):
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue

        body = span[body_open + 1:body_close]
        types = dict(visible_types)
        for param in split_top_level_commas(span[paren + 1:close_paren]):
            typed = re.match(rf"\s*([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", param)
            if typed:
                types[typed.group(1)] = typed.group(2)
        for typed in re.finditer(
            rf"\bvar\s+([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", body
        ):
            types[typed.group(1)] = typed.group(2)

        out.append(span[i:body_open + 1])
        out.append(restore_typed_vector_sort_body(body, types, class_name))
        out.append("}")
        i = body_close + 1

def restore_typed_array_index_write_body(body: str, types: dict[str, str],
                                         class_name: str | None) -> str:
    needle = f"{state.AS3_HELPER}.setIndex("
    lines: list[str] = []
    for line in body.splitlines(keepends=True):
        stripped = line.strip()
        start = line.find(needle)
        if start < 0 or start != len(line) - len(line.lstrip()):
            lines.append(line)
            continue
        open_index = start + len(needle) - 1
        close_index = find_matching_right(line, open_index)
        if close_index < 0 or line[close_index + 1:].strip() != ";":
            lines.append(line)
            continue
        args = split_top_level_commas(line[open_index + 1:close_index])
        if len(args) != 3:
            lines.append(line)
            continue
        target, key, value = (arg.strip() for arg in args)
        pieces = target.split(".")
        local = pieces[-1]
        qualified_current_class = len(pieces) == 2 and pieces[0] == class_name
        simple_target = len(pieces) == 1 or (len(pieces) == 2 and pieces[0] == "this") or qualified_current_class
        simple_key = (re.fullmatch(r"-?\d+", key) is not None
                      or (re.fullmatch(r"[A-Za-z_]\w*", key) is not None and types.get(key) in {"Int", "UInt"}))
        if (simple_target and all(re.fullmatch(r"[A-Za-z_]\w*", piece) for piece in pieces)
                and types.get(local) == "Array<Dynamic>" and simple_key):
            ending = "\n" if line.endswith("\n") else ""
            lines.append(f"{line[:start]}{target}[{key}] = {value};{ending}")
        else:
            lines.append(line)
    return "".join(lines)

def restore_typed_array_index_writes(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    type_pattern = r"(?:Array<Dynamic>|Int|UInt)"
    visible_types: dict[str, str] = {}
    function_spans = nested_function_spans(span)
    for match in re.finditer(
        rf"^[ \t]*(?:public|private|protected|internal)?\s*(?:static\s+)?var\s+"
        rf"([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)",
        span,
        re.MULTILINE,
    ):
        if not any(start <= match.start() < end for start, end in function_spans):
            visible_types[match.group(1)] = match.group(2)

    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body_open = skip_space_right(span, close_paren + 1)
        while body_open < len(span) and span[body_open] != "{":
            body_open += 1
        if body_open >= len(span):
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue

        body = span[body_open + 1:body_close]
        types = dict(visible_types)
        for param in split_top_level_commas(span[paren + 1:close_paren]):
            typed = re.match(rf"\s*([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", param)
            if typed:
                types[typed.group(1)] = typed.group(2)
        for typed in re.finditer(
            rf"\bvar\s+([A-Za-z_]\w*)\s*:\s*({type_pattern})(?=\s|[=,;)]|$)", body
        ):
            types[typed.group(1)] = typed.group(2)

        out.append(span[i:body_open + 1])
        out.append(restore_typed_array_index_write_body(body, types, class_name))
        out.append("}")
        i = body_close + 1

def convert_as3_number_methods(span: str) -> str:
    methods = {
        "toFixed": "numberToFixed",
        "toString": "valueToString",
    }
    i = 0
    while i < len(span):
        found: tuple[int, str] | None = None
        for method in methods:
            match = re.search(rf"\.{method}\s*\(", span[i:])
            if match is None:
                continue
            absolute = i + match.start()
            if found is None or absolute < found[0]:
                found = (absolute, method)
        if found is None:
            return span
        dot, method = found
        call_open = span.find("(", dot)
        call_close = find_matching_right(span, call_open)
        expr_start = find_expression_start(span, dot)
        if call_open < 0 or call_close < 0 or expr_start < 0:
            i = dot + 1
            continue
        if span[max(0, expr_start - 4):expr_start] == "new ":
            expr_start -= 4
        target = span[expr_start:dot].strip()
        if target.startswith("return "):
            expr_start += len("return ")
            target = target[len("return "):].strip()
        args = span[call_open + 1:call_close].strip()
        helper = methods[method]
        arg_tail = f", {args}" if args else ""
        replacement = f"{state.AS3_HELPER}.{helper}({target}{arg_tail})"
        span = span[:expr_start] + replacement + span[call_close + 1:]
        i = expr_start
    return span

def convert_as3_array_methods(span: str) -> str:
    methods = {
        "concat": "arrayConcat",
        "filter": "arrayFilter",
        "map": "arrayMap",
        "push": "arrayPush",
        "sort": "arraySort",
        "sortOn": "arraySortOn",
        "splice": "arraySplice",
    }
    i = 0
    while i < len(span):
        found: tuple[int, str] | None = None
        for method in methods:
            match = re.search(rf"\.{method}\s*\(", span[i:])
            if match is None:
                continue
            absolute = i + match.start()
            if found is None or absolute < found[0]:
                found = (absolute, method)
        if found is None:
            return span
        dot, method = found
        if dot >= len(state.AS3_HELPER) and span[dot - len(state.AS3_HELPER):dot] == state.AS3_HELPER:
            i = dot + 1
            continue
        call_open = span.find("(", dot)
        call_close = find_matching_right(span, call_open)
        expr_start = find_expression_start(span, dot)
        if call_open < 0 or call_close < 0 or expr_start < 0:
            i = dot + 1
            continue
        target = span[expr_start:dot].strip()
        args = span[call_open + 1:call_close].strip()
        if method in {"filter", "map"} and not args.startswith("function"):
            i = dot + 1
            continue
        if method == "push" and len(split_top_level_commas(args)) < 2:
            i = dot + 1
            continue
        helper = methods[method]
        arg_tail = f", {args}" if args else ""
        replacement = f"{state.AS3_HELPER}.{helper}({target}{arg_tail})"
        concat_args = split_top_level_commas(args) if method == "concat" else []
        if len(concat_args) > 1:
            replacement = target
            for arg in concat_args:
                replacement = f"{state.AS3_HELPER}.{helper}({replacement}, {arg.strip()})"
        span = span[:expr_start] + replacement + span[call_close + 1:]
        i = expr_start
    return span

def restore_audited_native_vector_methods(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    lookup_class = class_name or ""
    if lookup_class.startswith("Class_"):
        lookup_class = "class_" + lookup_class[6:]

    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue

        body = span[body_open + 1:body_close]
        for needle, replacement, expected in audited_tables.AUDITED_NATIVE_VECTOR_SPLICES.get(
            (lookup_class, match.group(1)), ()
        ):
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        for needle, replacement, expected in audited_tables.AUDITED_NATIVE_ARRAY_SPLICES.get(
            (lookup_class, match.group(1)), ()
        ):
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        for needle, replacement, expected in audited_tables.AUDITED_NATIVE_CONTAINER_CALLS.get(
            (lookup_class, match.group(1)), ()
        ):
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        for needle, replacement, expected in audited_tables.AUDITED_NATIVE_VECTOR_SLICES.get(
            (lookup_class, match.group(1)), ()
        ):
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def convert_remove_child_calls(span: str) -> str:
    return re.sub(
        r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)\.removeChild\s*\(([^;\n]+?)\)",
        lambda m: f"{state.AS3_HELPER}.removeChild({m.group(1)}, {m.group(2).strip()})",
        span,
    )

def convert_error_name_reads(span: str) -> str:
    span = re.sub(
        rf"({re.escape(state.AS3_HELPER)}\.asType\([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*,\s*Error\s*\))\.name\b",
        lambda m: f"{state.AS3_HELPER}.errorName({m.group(1)})",
        span,
    )
    span = re.sub(r"\berror\.name\b", f"{state.AS3_HELPER}.errorName(error)", span)
    return span

def convert_logical_value_expressions(span: str) -> str:
    span = convert_dynamic_return_logical_or(span)
    span = re.sub(
        r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\|\|=\s*([^;\n]+);",
        lambda m: f"{m.group(1)} = {state.AS3_HELPER}.logicalOr({m.group(1)}, {m.group(2).strip()});",
        span,
    )
    span = convert_assignment_logical_or(span)
    span = re.sub(
        r"(?P<prefix>\bvar\s+[A-Za-z_]\w*\s*:\s*(?:Dynamic|Array<Dynamic>|String)\s*=\s*)(?P<expr>[^;\n]*\|\|[^;\n]*);",
        lambda m: f"{m.group('prefix')}{logical_or_value(m.group('expr').strip())};",
        span,
    )
    span = convert_object_literal_logical_or(span)
    span = convert_call_argument_default_or(span)
    span = convert_string_wrapper_logical_or(span)
    span = convert_helper_call_logical_or(span)
    return convert_coercion_logical_or(span)

STRING_WRAPPER_RE = re.compile(rf"(?<![\w.]){re.escape(state.AS3_HELPER)}\.(?:coerceString|stringParam|stringArg)\s*\(")

def convert_string_wrapper_logical_or(span: str) -> str:
    for call in reversed(list(STRING_WRAPPER_RE.finditer(span))):
        close = find_matching_right(span, call.end() - 1)
        if close < 0:
            continue
        inner = span[call.end():close]
        if "||" not in inner or state.AS3_HELPER + ".logicalOr" in inner or len(split_top_level_commas(inner)) != 1:
            continue
        parts = split_top_level_operator(inner.strip(), "||")
        if len(parts) < 2 or any(is_boolean_value_expression(part) and not is_parenthesized_ternary(part) for part in parts):
            continue
        span = span[:call.end()] + logical_or_expression(parts) + span[close:]
    return span

def is_parenthesized_ternary(part: str) -> bool:
    stripped = part.strip()
    if not stripped.startswith("(") or find_matching_right(stripped, 0) != len(stripped) - 1:
        return False
    return len(split_top_level_operator(stripped[1:-1], "?")) > 1

DYNAMIC_RETURN_FUNCTION_RE = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\([^()]*\)\s*:\s*Dynamic\s*\{")

RETURN_RE = re.compile(r"(?<![\w.$])return\s+")

def convert_dynamic_return_logical_or(span: str) -> str:
    out, pos = [], 0
    for fn in DYNAMIC_RETURN_FUNCTION_RE.finditer(span):
        if fn.start() < pos:
            continue
        open_at = fn.end() - 1
        depth, close = 0, None
        for i in range(open_at, len(span)):
            if span[i] == "{":
                depth += 1
            elif span[i] == "}":
                depth -= 1
                if depth == 0:
                    close = i
                    break
        if close is None:
            continue
        body = span[open_at:close]
        new_body, at = [], 0
        for ret in RETURN_RE.finditer(body):
            if ret.start() < at:
                continue
            end, d = ret.end(), 0
            while end < len(body):
                ch = body[end]
                if ch in "([{":
                    d += 1
                elif ch in ")]}":
                    d -= 1
                elif ch in "\"'":
                    q = ch
                    end += 1
                    while end < len(body) and body[end] != q:
                        end += 2 if body[end] == "\\" else 1
                elif ch == ";" and d == 0:
                    break
                if d < 0:
                    break
                end += 1
            if end >= len(body) or body[end] != ";":
                continue
            expr = body[ret.end():end]
            parts = split_top_level_operator(expr.strip(), "||")
            if len(parts) < 2 or "?" in expr or "&&" in expr:
                continue
            new_body.append(body[at:ret.end()] + logical_or_expression([" ".join(p.split()) for p in parts]))
            at = end
        new_body.append(body[at:])
        out.append(span[pos:open_at] + "".join(new_body))
        pos = close
    out.append(span[pos:])
    return "".join(out)

def convert_assignment_logical_or(span: str) -> str:
    def repl(match: re.Match[str]) -> str:
        expr = match.group("expr").strip()
        parts = split_top_level_operator(expr, "||")
        if len(parts) < 2:
            return match.group(0)
        if "?" in expr and ":" in expr:
            return match.group(0)
        if all(is_boolean_value_expression(part) for part in parts):
            return match.group(0)
        return f"{match.group('prefix')}{logical_or_expression(parts)};"

    span = re.sub(
        r"(?P<prefix>(?<![=!<>])=(?!=)\s*)(?P<expr>[^;\n]*\|\|[^;\n]*);",
        repl,
        span,
    )
    return re.sub(
        r"(?P<prefix>\bvar\s+[A-Za-z_]\w*\s*:\s*[A-Z]\w*\s*=\s*)(?P<expr>[^;\n]*\|\|[ \t]*\n[^;]*);",
        repl,
        span,
    )

NUMERIC_BRANCH_RE = re.compile(r"(?:" + re.escape(state.AS3_HELPER) + r"\.(?:round|toInt|toUInt|toFloat|numeric|ceil|floor)\(|"
                               r"Math\.|-?\d)")

def stringify_concat_ternary_numbers(span: str) -> str:
    i = 0
    while True:
        at = span.find("(", i)
        if at < 0:
            return span
        i = at + 1
        close = find_matching_right(span, at)
        if close < 0:
            continue
        before, after = span[:at].rstrip(), span[close + 1:].lstrip()
        if not (before.endswith("+") or after.startswith("+")) or re.search(r"[\w\])]$", before):
            continue
        parts = split_top_level_conditional(span[at + 1:close])
        if parts is None:
            continue
        cond, yes, no = parts
        placeholder = re.compile(r"\s*__AS3_NONCODE_\d+__\s*$")

        def numeric(branch: str) -> bool:
            branch = branch.strip()
            if re.fullmatch(r"-?\d+(?:\.\d+)?", branch):
                return True
            found = NUMERIC_BRANCH_RE.match(branch)
            if not found or not branch.endswith(")"):
                return False
            return find_matching_right(branch, branch.find("(")) == len(branch) - 1

        def wrap(branch: str) -> bool:
            branch = branch.strip()
            if not branch or placeholder.match(branch) or branch.startswith("Std.string(") or \
                    not re.match(r"[A-Za-z_$]", branch):
                return False
            depth = 0
            for ch in branch:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
                elif depth == 0 and not (ch.isalnum() or ch in "_$."):
                    return False
            return depth == 0

        if placeholder.match(no) and (numeric(yes) or wrap(yes)):
            yes = f" Std.string({yes.strip()}) "
        elif placeholder.match(yes) and (numeric(no) or wrap(no)):
            no = f" Std.string({no.strip()})"
        else:
            continue
        inner = f"{cond.rstrip()} ?{yes}:{no}"
        span = span[:at + 1] + inner + span[close:]

def convert_call_argument_default_or(span: str) -> str:
    out: list[str] = []
    pos = 0
    for match in re.finditer(r"\|\|\s*(?:\[\]|\{\}|__AS3_NONCODE_\d+__)(?=\s*[,)])", span):
        if match.start() < pos:
            continue
        depth, left = 0, match.start() - 1
        while left >= 0:
            ch = span[left]
            if ch in ")]}":
                depth += 1
            elif ch in "([{":
                if depth == 0:
                    break
                depth -= 1
            elif ch in ",;\n" and depth == 0:
                break
            left -= 1
        if left < 0 or span[left] not in "(,":
            continue
        if span[left] == "(" and not re.search(r"[\w)\]]\s*$", span[:left]):
            continue
        if span[left] == "," and not re.search(r"[\w)\]]\s*\([^()]*$", span[:left]) and "(" not in span[:left][-200:]:
            continue
        start = left + 1
        end = match.end()
        arg = span[start:end]
        parts = split_top_level_operator(arg.strip(), "||")
        if len(parts) < 2 or state.AS3_HELPER + ".logicalOr" in arg or arg.count("||") != len(parts) - 1 or start < pos:
            continue
        lead = arg[:len(arg) - len(arg.lstrip())]
        out.append(span[pos:start])
        out.append(lead + logical_or_expression(parts))
        pos = end
    out.append(span[pos:])
    return "".join(out)

OBJECT_LITERAL_KEY_RE = re.compile(r"[{,]\s*(?:\"[^\"]+\"|'[^']+'|[A-Za-z_]\w*)\s*:\s*")

def convert_object_literal_logical_or(span: str) -> str:
    out: list[str] = []
    pos = 0
    for prefix in OBJECT_LITERAL_KEY_RE.finditer(span):
        if prefix.start() < pos:
            continue
        end = prefix.end()
        depth = 0
        while end < len(span):
            ch = span[end]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "\n" or (ch == "," and depth == 0):
                break
            end += 1
        if depth != 0 or "||" not in span[prefix.end():end]:
            continue
        parts = split_top_level_operator(span[prefix.end():end].strip(), "||")
        if len(parts) < 2:
            continue
        out.append(span[pos:prefix.end()])
        out.append(logical_or_expression(parts))
        pos = end
    out.append(span[pos:])
    return "".join(out)

def is_boolean_value_expression(part: str) -> bool:
    stripped = part.strip()
    return bool(re.search(r"(?:==|!=|<=|>=|<|>)", stripped) or stripped.startswith("!") or stripped in {"true", "false"})

def convert_helper_call_logical_or(span: str) -> str:
    out: list[str] = []
    i = 0
    needle = state.AS3_HELPER + "."
    while i < len(span):
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        name_start = start + len(needle)
        name_end = name_start
        while name_end < len(span) and is_identifier_char(span[name_end]):
            name_end += 1
        method = span[name_start:name_end]
        if method in {"logicalOr", "logicalAnd", "toBool", "index"}:
            out.append(span[i:name_end])
            i = name_end
            continue
        open_index = skip_space_right(span, name_end)
        if open_index >= len(span) or span[open_index] != "(":
            out.append(span[i:name_end])
            i = name_end
            continue
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:name_end])
            i = name_end
            continue
        previous = skip_space_left(span, start - 1)
        before_previous = skip_space_left(span, previous - 1) if previous >= 0 else -1
        if previous >= 0 and (span[previous] == "!" or (span[previous] == "(" and before_previous >= 0 and span[before_previous] == "!")):
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        if previous >= 0 and span[previous] in "=!<>":
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        op = skip_space_right(span, close_index + 1)
        if op + 1 >= len(span) or span[op:op + 2] != "||":
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        right_start = skip_space_right(span, op + 2)
        right_end = find_logical_rhs_end(span, right_start)
        right = span[right_start:right_end].strip()
        if not right:
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        if is_boolean_value_expression(span[start:close_index + 1]) or is_boolean_value_expression(right):
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        right_parts = split_top_level_operator(right, "||")
        if len(right_parts) > 1:
            right = logical_or_expression(right_parts)
        out.append(span[i:start])
        out.append(f"{state.AS3_HELPER}.logicalOr({span[start:close_index + 1]}, {right})")
        i = right_end

def convert_parenthesized_helper_logical_or(span: str) -> str:
    def repl(match: re.Match[str]) -> str:
        previous = skip_space_left(span, match.start() - 1)
        if previous >= 0 and span[previous] == "!":
            return match.group(0)
        right = match.group(2).strip()
        if is_boolean_value_expression(match.group(1)) or is_boolean_value_expression(right):
            return match.group(0)
        return f"{state.AS3_HELPER}.logicalOr({match.group(1)}, {right})"

    return re.sub(
        rf"(?<![\w.])\(({re.escape(state.AS3_HELPER)}\.[A-Za-z_]\w*\([^;\n]+?\))\)\s*\|\|\s*([^,)}}\n]+)",
        repl,
        span,
    )

def convert_coercion_logical_or(span: str) -> str:
    callees = (f"{state.AS3_HELPER}.toInt", f"{state.AS3_HELPER}.toUInt", f"{state.AS3_HELPER}.toFloat")
    out: list[str] = []
    i = 0
    while i < len(span):
        found: tuple[int, str] | None = None
        for callee in callees:
            at = span.find(callee + "(", i)
            if at >= 0 and (found is None or at < found[0]):
                found = (at, callee)
        if found is None:
            out.append(span[i:])
            return "".join(out)
        start, callee = found
        open_index = start + len(callee)
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:start + len(callee)])
            i = start + len(callee)
            continue
        previous = skip_space_left(span, start - 1)
        if previous >= 0 and span[previous] in "=!<>":
            out.append(span[i:start])
            out.append(f"{callee}({convert_coercion_logical_or(span[open_index + 1:close_index])})")
            i = close_index + 1
            continue
        inner = span[open_index + 1:close_index]
        op = skip_space_right(span, close_index + 1)
        if op + 1 >= len(span) or span[op:op + 2] != "||":
            out.append(span[i:start])
            out.append(f"{callee}({convert_coercion_logical_or(inner)})")
            i = close_index + 1
            continue
        right_start = skip_space_right(span, op + 2)
        right_end = find_logical_rhs_end(span, right_start)
        right = span[right_start:right_end].strip()
        if not right:
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        out.append(span[i:start])
        out.append(f"{state.AS3_HELPER}.logicalOr({span[start:close_index + 1]}, {right})")
        i = right_end
    return "".join(out)

def fix_logical_bitwise_zero_comparisons(span: str) -> str:
    bitwise_op = r"(?<![&|])(?:&|\|)(?![&|])"
    pattern = re.compile(
        rf"(?P<neg>!?)\(\((?P<left>[^;\n]*?)\s*&&\s*"
        rf"\((?P<bit>[^;\n]*?{bitwise_op}[^;\n]*?)\)\)\s*"
        rf"(?P<op>[!=]=)\s*0\)"
    )

    def repl(match: re.Match[str]) -> str:
        if not re.search(r"\)\)\s*[!=]=\s*0\)$", match.group(0)):
            return match.group(0)
        if re.search(bitwise_op, match.group("left")):
            return match.group(0)
        base = f"({match.group('left').strip()} && ({match.group('bit').strip()}) != 0)"
        invert = (match.group("op") == "==") ^ bool(match.group("neg"))
        return f"!{base}" if invert else base

    previous = None
    while previous != span:
        previous = span
        span = pattern.sub(repl, span)
    return span

def fix_numeric_comparison_or_guard(span: str) -> str:
    index_call = rf"{re.escape(state.AS3_HELPER)}\.index\([^)]+\)"
    to_int_call = rf"{re.escape(state.AS3_HELPER)}\.toInt\([^)]+\)"
    patterns = [
        re.compile(
            rf"(?P<left>[A-Za-z_]\w*)\s*\+\s*"
            rf"\({re.escape(state.AS3_HELPER)}\.logicalOr\(1\s*>=\s*(?P<len>{to_int_call}),\s*(?P<idx>{index_call})\)\)\s*==\s*null"
        ),
        re.compile(
            rf"(?P<left>[A-Za-z_]\w*)\s*\+\s*"
            rf"\(1\s*>=\s*{re.escape(state.AS3_HELPER)}\.logicalOr\((?P<len>{to_int_call}),\s*(?P<idx>{index_call})\)\)\s*==\s*null"
        ),
    ]
    previous = None
    while previous != span:
        previous = span
        for pattern in patterns:
            span = pattern.sub(
                lambda m: f"{m.group('left')} + 1 >= {m.group('len')} || {m.group('idx')} == null",
                span,
            )
    return span

def fix_casted_index_as_type(span: str) -> str:
    needle = f"{state.AS3_HELPER}.asType("
    out: list[str] = []
    i = 0
    while True:
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(f"{state.AS3_HELPER}.asType")
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:start + len(needle)])
            i = start + len(needle)
            continue
        inner = span[open_index + 1:close_index]
        as_args = split_top_level_commas(inner)
        index_prefix = f"{state.AS3_HELPER}.index("
        if len(as_args) == 1 and as_args[0].strip().startswith(index_prefix):
            index_call = as_args[0].strip()
            index_open = index_call.find("(")
            index_close = find_matching_right(index_call, index_open)
            if index_close == len(index_call) - 1:
                index_args = split_top_level_commas(index_call[index_open + 1:index_close])
                if len(index_args) == 3 and re.match(r"^[A-Z][A-Za-z0-9_]*$", index_args[2].strip()):
                    out.append(span[i:start])
                    out.append(
                        f"{state.AS3_HELPER}.asType({state.AS3_HELPER}.index({index_args[0].strip()}, {index_args[1].strip()}), {index_args[2].strip()})"
                    )
                    i = close_index + 1
                    continue
        out.append(span[i:close_index + 1])
        i = close_index + 1
