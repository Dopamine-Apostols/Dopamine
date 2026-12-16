from __future__ import annotations

import re

from . import state


def strip_platform_lines(text: str, name: str = "<text>") -> tuple[str, int, int]:
    kept: list[str] = []
    marked = 0
    imported: list[str] = []
    for line in text.split("\n"):
        if state.PLATFORM_MARKER_RE.search(line):
            marked += 1
            continue
        m = state.PLATFORM_IMPORT_RE.match(line)
        if m:
            imported.append(m.group(1).rsplit(".", 1)[-1])
            continue
        kept.append(line)
    if not marked and not imported:
        return text, 0, 0
    out = "\n".join(kept)
    code = "".join(span for is_code, span in split_code(out) if is_code)
    left = sorted({n for n in imported if re.search(rf"(?<![\w$.]){re.escape(n)}\b", code)})
    if left or re.search(r"\bbh\.(?:platform|mods)\b", code):
        raise ValueError(f"{name}: raw conversion leaves platform references ({', '.join(left) or 'bh.*'})"
                         " after removing the marked lines")
    return out, marked, len(imported)

def split_code(text: str) -> list[tuple[bool, str]]:
    spans: list[tuple[bool, str]] = []
    start = 0
    i = 0
    n = len(text)
    in_string: str | None = None
    in_line_comment = False
    in_block_comment = False
    code_start = 0

    def emit_code(end: int) -> None:
        nonlocal code_start
        if end > code_start:
            spans.append((True, text[code_start:end]))

    def emit_noncode(end: int) -> None:
        nonlocal start, code_start
        if end > start:
            spans.append((False, text[start:end]))
        code_start = end

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_string:
                in_string = None
                i += 1
                emit_noncode(i)
                continue
            i += 1
            continue
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                i += 1
                emit_noncode(i)
                continue
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                emit_noncode(i)
                continue
            i += 1
            continue
        if ch in ("'", '"'):
            emit_code(i)
            start = i
            in_string = ch
            i += 1
            continue
        if ch == "/" and nxt == "/":
            emit_code(i)
            start = i
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            emit_code(i)
            start = i
            in_block_comment = True
            i += 2
            continue
        if ch == "/" and is_regex_start(text, i):
            emit_code(i)
            start = i
            i = skip_regex_literal(text, i)
            emit_noncode(i)
            continue
        i += 1
    if in_string or in_line_comment or in_block_comment:
        emit_noncode(n)
    else:
        emit_code(n)
    return [(is_code, span) for is_code, span in spans if span]

def is_regex_start(text: str, index: int) -> bool:
    j = index - 1
    while j >= 0 and text[j].isspace():
        j -= 1
    return j < 0 or text[j] in "=(:,?;[{!&|"

def skip_regex_literal(text: str, index: int) -> int:
    i = index + 1
    in_class = False
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == "[":
            in_class = True
            i += 1
            continue
        if ch == "]":
            in_class = False
            i += 1
            continue
        if ch == "/" and not in_class:
            i += 1
            while i < len(text) and text[i].isalpha():
                i += 1
            return i
        if ch == "\n":
            return i
        i += 1
    return i

def transform_code(text: str, fn) -> str:
    return "".join(fn(span) if is_code else span for is_code, span in split_code(text))

def protect_noncode(text: str, prefix: str = "__AS3_NONCODE_") -> tuple[str, list[str]]:
    protected: list[str] = []
    parts: list[str] = []
    for is_code, span in split_code(text):
        if is_code:
            parts.append(span)
        else:
            marker = f"{prefix}{len(protected)}__"
            protected.append(span)
            parts.append(marker)
    return "".join(parts), protected

def restore_noncode(text: str, protected: list[str], prefix: str = "__AS3_NONCODE_") -> str:
    for index, span in enumerate(protected):
        text = text.replace(f"{prefix}{index}__", span)
    return text

def unwrap_package(text: str) -> tuple[str, str]:
    match = state.PACKAGE_RE.match(text)
    if not match:
        return "", text
    open_index = text.find("{", match.start())
    close_index = find_outer_close(text, open_index)
    if close_index < 0:
        return match.group(1) or "", text[match.end():]
    package_name = match.group(1) or ""
    inner = text[open_index + 1:close_index]
    tail = text[close_index + 1:]
    tail_imports = re.findall(r"^\s*import\s+[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?:\.\*)?\s*;\s*$", tail, flags=re.MULTILINE)
    tail = re.sub(r"^\s*import\s+[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?:\.\*)?\s*;\s*$", "", tail, flags=re.MULTILINE)
    pieces = [*tail_imports, inner.strip("\n"), tail.strip("\n")]
    return package_name, "\n".join(piece for piece in pieces if piece).strip("\n") + "\n"

def find_outer_close(text: str, open_index: int) -> int:
    depth = 0
    in_string: str | None = None
    in_line_comment = False
    in_block_comment = False
    i = open_index
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if in_string:
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if ch in ("'", '"'):
            in_string = ch
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "/":
            k = i - 1
            while k >= 0 and text[k] in " \t\r\n":
                k -= 1
            if k < 0 or text[k] in "(,=:[!&|?{};+-*%<>~^" or text[max(0, k - 5):k + 1] == "return":
                end = regex_literal_end(text, i)
                if end > i:
                    i = end
                    continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1

def regex_literal_end(text: str, start: int) -> int:
    i = start + 1
    in_class = False
    while i < len(text) and text[i] != "\n":
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            i += 1
            while i < len(text) and text[i].isalpha():
                i += 1
            return i
        i += 1
    return -1

def _enclosing_block(span: str, index: int) -> int:
    depth = 0
    i = index - 1
    while i >= 0:
        ch = span[i]
        if ch == "}":
            depth += 1
        elif ch == "{":
            if depth == 0:
                return i
            depth -= 1
        i -= 1
    return -1

def split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    i = 0
    in_string: str | None = None
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_string = ch
            i += 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return parts

def split_top_level_operator(text: str, operator: str) -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    i = 0
    in_string: str | None = None
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_string = ch
            i += 1
            continue
        if ch in "([{":
            depth += 1
            i += 1
            continue
        if ch in ")]}":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0 and text.startswith(operator, i):
            parts.append(text[start:i])
            i += len(operator)
            start = i
            continue
        i += 1
    parts.append(text[start:])
    return parts

def line_indent(span: str, index: int) -> str:
    line_start = span.rfind("\n", 0, index) + 1
    indent = []
    while line_start < len(span) and span[line_start] in (" ", "\t"):
        indent.append(span[line_start])
        line_start += 1
    return "".join(indent)

def _matching_bracket(span: str, open_index: int) -> int:
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = [pairs[span[open_index]]]
    i = open_index + 1
    while i < len(span):
        ch = span[i]
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in ")]}":
            if ch != stack[-1]:
                return -1
            stack.pop()
            if not stack:
                return i
        i += 1
    return -1

def is_identifier_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_$"

def find_expression_start(span: str, op_start: int) -> int:
    i = skip_space_left(span, op_start - 1)
    if i < 0:
        return -1
    start = parse_atom_left(span, i)
    if start < 0:
        return -1
    while True:
        j = skip_space_left(span, start - 1)
        if j < 0:
            return start
        if span[j] == ".":
            lhs = parse_atom_left(span, skip_space_left(span, j - 1))
            if lhs < 0:
                return start
            start = lhs
            continue
        if span[j] in ("!", "~") and (j == 0 or not is_identifier_char(span[j - 1])):
            start = j
            continue
        return start

def parse_atom_left(span: str, end: int) -> int:
    if end < 0:
        return -1
    if span[end] in (")", "]"):
        start = find_matching_left(span, end)
        if start < 0:
            return -1
        j = skip_space_left(span, start - 1)
        if j >= 0 and span[j] in (")", "]"):
            lhs = parse_atom_left(span, j)
            if lhs >= 0:
                return lhs
        while j >= 0 and (is_identifier_char(span[j]) or span[j] == "."):
            j -= 1
        start = j + 1
        if start <= end and span[start] == ".":
            lhs = parse_atom_left(span, skip_space_left(span, start - 1))
            if lhs >= 0:
                return lhs
            while start < end and span[start] == ".":
                start += 1
        return start
    i = end
    while i >= 0 and (is_identifier_char(span[i]) or span[i] == "."):
        i -= 1
    start = i + 1
    if start <= end and span[start] == ".":
        lhs = parse_atom_left(span, skip_space_left(span, start - 1))
        if lhs >= 0:
            return lhs
        while start < end and span[start] == ".":
            start += 1
    return start if start <= end else -1

def find_matching_left(span: str, close_index: int) -> int:
    close_ch = span[close_index]
    open_ch = "(" if close_ch == ")" else "["
    depth = 0
    i = close_index
    while i >= 0:
        ch = span[i]
        if ch == close_ch:
            depth += 1
        elif ch == open_ch:
            depth -= 1
            if depth == 0:
                return i
        i -= 1
    return -1

def skip_space_left(span: str, index: int) -> int:
    while index >= 0 and span[index].isspace():
        index -= 1
    return index

def find_expression_end(span: str, index: int) -> int:
    i = skip_space_right(span, index)
    if i >= len(span):
        return i
    end = parse_atom_right(span, i)
    return end if end >= 0 else i

def parse_atom_right(span: str, start: int) -> int:
    if start >= len(span):
        return -1
    if span[start] in ("(", "["):
        close = find_matching_right(span, start)
        if close < 0:
            return -1
        return close + 1
    if span[start].isdigit():
        i = start + 1
        while i < len(span) and (span[i].isdigit() or span[i] == "."):
            i += 1
        return i
    i = start
    while i < len(span) and (is_identifier_char(span[i]) or span[i] == "."):
        i += 1
    while i < len(span) and span[i] == "[":
        close = find_matching_right(span, i)
        if close < 0:
            break
        i = close + 1
    return i if i > start else -1

def find_matching_right(span: str, open_index: int) -> int:
    open_ch = span[open_index]
    close_ch = {"(": ")", "[": "]", "{": "}"}.get(open_ch)
    if close_ch is None:
        return -1
    depth = 0
    i = open_index
    while i < len(span):
        ch = span[i]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1

def skip_space_right(span: str, index: int) -> int:
    while index < len(span) and span[index].isspace():
        index += 1
    return index

SWITCH_LOOP_KEYWORDS = {"while", "for", "do", "each"}

def _block_keyword(span: str, opener: int) -> str:
    j = skip_space_left(span, opener - 1)
    if j >= 0 and span[j] == ")":
        left = find_matching_left(span, j)
        if left < 0:
            return ""
        j = skip_space_left(span, left - 1)
    end = j + 1
    while j >= 0 and (span[j].isalnum() or span[j] == "_"):
        j -= 1
    return span[j + 1:end]

def strip_wrapping_parens(expr: str) -> str:
    expr = expr.strip()
    while expr.startswith("(") and expr.endswith(")"):
        close = find_matching_right(expr, 0)
        if close != len(expr) - 1:
            break
        expr = expr[1:-1].strip()
    return expr

def find_logical_rhs_end(span: str, start: int) -> int:
    depth = 0
    i = start
    while i < len(span):
        ch = span[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif depth == 0 and ch in ",;\n?":
            return i
        i += 1
    return i

def split_ternary_skipping_strings(text: str) -> tuple[str, str, str] | None:
    depth, question, colon, quote, pos = 0, -1, -1, "", 0
    while pos < len(text):
        ch = text[pos]
        if quote:
            if ch == "\\":
                pos += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch == "?":
            if question >= 0:
                return None
            question = pos
        elif depth == 0 and ch == ":" and question >= 0:
            if colon >= 0:
                return None
            colon = pos
        pos += 1
    if question < 0 or colon < 0:
        return None
    return text[:question], text[question + 1:colon], text[colon + 1:]

def logical_or_value(expr: str) -> str:
    branches = split_ternary_skipping_strings(expr)
    if branches is not None:
        cond, yes, no = branches
        cond = cond.strip()
        if len(split_top_level_operator(cond, "||")) > 1:
            cond = f"({cond})"
        return f"{cond} ? {logical_or_value(yes.strip())} : {logical_or_value(no.strip())}"
    parts = split_top_level_operator(expr, "||")
    return logical_or_expression(parts) if len(parts) > 1 else expr

def logical_or_expression(parts: list[str]) -> str:
    expression = parts[0].strip()
    for part in parts[1:]:
        expression = f"{state.AS3_HELPER}.logicalOr({expression}, {part.strip()})"
    return expression

def is_string_led_concatenation(value: str) -> bool:
    terms = split_top_level_operator(value, "+")
    literal = r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|__AS3_NONCODE_\d+__"
    if len(terms) < 2 or not re.fullmatch(literal, terms[0].strip()):
        return False
    return all(len(split_top_level_operator(value, op)) == 1 for op in ("?", "||", "&&", "==", "!=", "<", ">"))

def split_top_level_conditional(text: str) -> tuple[str, str, str] | None:
    depth, question, colon = 0, -1, -1
    for pos, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch == "?":
            if question >= 0:
                return None
            question = pos
        elif depth == 0 and ch == ":" and question >= 0:
            if colon >= 0:
                return None
            colon = pos
        elif ch in "\"'":
            return None
    if question < 0 or colon < 0:
        return None
    return text[:question], text[question + 1:colon], text[colon + 1:]

def python_string_literal(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

def nested_function_spans(body: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    i = 0
    while True:
        match = re.search(r"\bfunction\b", body[i:])
        if not match:
            return spans
        start = i + match.start()
        body_open = body.find("{", start)
        if body_open < 0:
            return spans
        body_close = find_matching_right(body, body_open)
        if body_close < 0:
            return spans
        spans.append((start, body_close + 1))
        i = body_close + 1

def paren_balance_outside_strings(line: str) -> int:
    balance = 0
    quote = ""
    escaped = False
    for ch in line:
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
            continue
        if ch in {"'", '"'}:
            quote = ch
        elif ch == "(":
            balance += 1
        elif ch == ")":
            balance -= 1
    return balance
