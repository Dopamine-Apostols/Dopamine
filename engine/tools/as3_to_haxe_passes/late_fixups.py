from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from tools import workspace_paths

from . import state
from .declarations import find_generic_type_end
from .expressions import std_shadow_output_stem
from .lexer import find_matching_right, paren_balance_outside_strings, protect_noncode, restore_noncode, split_top_level_commas
from .state import ConvertStats, load_uint_members


_CONCAT_OPERAND_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")

def _single_concat_operand(text: str, start: int) -> int:
    m = _CONCAT_OPERAND_RE.match(text, start)
    if not m:
        return -1
    end = m.end()
    while end < len(text) and text[end] in "([":
        close = find_matching_right(text, end)
        if close < 0:
            return -1
        end = close + 1
        more = re.match(r"(?:\.[A-Za-z_$][\w$]*)+", text[end:])
        if more:
            end += more.end()
    return end

def untype_string_concat_operands(text: str) -> str:
    span, protected = protect_noncode(text)
    empty = {f"__AS3_NONCODE_{index}__" for index, literal in enumerate(protected) if literal == '""'}
    strings = {f"__AS3_NONCODE_{index}__" for index, literal in enumerate(protected) if literal.startswith('"')}
    out: list[str] = []
    i = 0
    for m in re.finditer(r"(\(\s*(__AS3_NONCODE_\d+__)\s*\+\s*)|((__AS3_NONCODE_\d+__)\s*\+\s*)", span):
        if m.start() < i:
            continue
        if m.group(1):
            if m.group(2) not in empty:
                continue
            start = m.end()
            end = _single_concat_operand(span, start)
            if end < 0 or span[end:end + 1] != ")":
                continue
        else:
            if m.group(4) not in strings:
                continue
            start = m.end()
            if not span.startswith(f"{state.AS3_HELPER}.index(", start):
                continue
            end = _single_concat_operand(span, start)
            if end < 0 or re.match(r"\s*(?:[*/%]|\.\w)", span[end:]):
                continue
        operand = span[start:end]
        if operand.startswith(("Std.string(", "untyped", f"{state.AS3_HELPER}.coerceString(", "__AS3_NONCODE_")) or operand in (
                "null", "true", "false", "this"):
            continue
        out.append(span[i:start])
        out.append(f"(untyped {operand})")
        i = end
    out.append(span[i:])
    return restore_noncode("".join(out), protected)

UINT_CLAMP_TERNARY_RE = re.compile(
    r"\((?P<x>[A-Za-z_]\w*) (?P<op>[<>]=?) (?P<n>\d+) \? (?P=n) : (?P=x)\)(?=\s*[-+*])")

def restore_uint_clamp_ternary_arms(text: str) -> str:
    uints = load_uint_members()

    def repl(match: re.Match[str]) -> str:
        x = match.group("x")
        if x not in uints:
            return match.group(0)
        return f"({x} {match.group('op')} {match.group('n')} ? {match.group('n')} : (untyped {x}))"

    return UINT_CLAMP_TERNARY_RE.sub(repl, text)

UINT_STRING_CONCAT_RE = re.compile(
    r'(?<![\w$."])\x03\s*\+\s*(?P<x>(?:_loc\d+_|param\d+)(?:\.(?P<field>[A-Za-z_]\w*))?)(?![\w$.(\[])')

UINT_STRING_CONCAT_SKIPS = {('Class_451', 'method_5877'), ('class_451', 'method_5877')}

def convert_uint_string_concats(text: str) -> str:
    span, protected = protect_noncode(text)
    for index, literal in enumerate(protected):
        if literal == '""':
            span = re.sub(rf"__AS3_NONCODE_{index}__(?!\d)", "\x03", span)
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    out: list[str] = []
    i = 0
    function_pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    while True:
        match = function_pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return restore_noncode("".join(out), protected).replace("\x03", '""')
        paren = span.find("(", match.start())
        close_paren = find_matching_right(span, paren)
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in span[close_paren:body_open]:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = span[body_open:body_close]
        if "\x03" in body and (class_name, match.group(1)) not in UINT_STRING_CONCAT_SKIPS:
            uint_names = set(re.findall(r"\b(param\d+)\s*:\s*UInt\b", span[paren:close_paren]))
            uint_names |= set(re.findall(r"\bvar\s+(_loc\d+_)\s*:\s*UInt\b", body))

            def replace(m: re.Match[str]) -> str:
                if body[:m.start()].rstrip().endswith("+"):
                    return m.group(0)
                if m.group("field"):
                    ok = m.group("field") in load_uint_members()
                else:
                    ok = m.group("x") in uint_names
                return f"Std.string({m.group('x')})" if ok else m.group(0)

            body = UINT_STRING_CONCAT_RE.sub(replace, body)
        out.append(span[i:body_open])
        out.append(body)
        i = body_close

EMPTY_VECTOR_NEW_RE = re.compile(r"(?<![\w.])new\s+Vector<")

EMPTY_CALL_RE = re.compile(r"\s*\(\s*\)")

def convert_empty_vector_constructors(text: str) -> str:
    out: list[str] = []
    i = 0
    for match in EMPTY_VECTOR_NEW_RE.finditer(text):
        if match.start() < i:
            continue
        type_start = match.end()
        type_end = find_generic_type_end(text, type_start)
        if type_end < 0:
            continue
        element = text[type_start:type_end]
        call = EMPTY_CALL_RE.match(text, type_end + 1)
        if not call:
            open_index = type_end + 1
            if open_index >= len(text) or text[open_index] != "(":
                continue
            close_index = find_matching_right(text, open_index)
            if close_index < 0:
                continue
            args = [convert_empty_vector_constructors(arg.strip())
                    for arg in split_top_level_commas(text[open_index + 1:close_index])]
            if len(args) not in (1, 2) or not all(args):
                continue
            length = f"{state.AS3_HELPER}.vectorLength({args[0]})"
            factory = f"sized({length})" if len(args) == 1 else f"sizedFixed({length}, {args[1]})"
            out.append(text[i:match.start()])
            out.append(f"(Vector.{factory} : Vector<{element}>)")
            i = close_index + 1
            continue
        out.append(text[i:match.start()])
        out.append(f"(Vector.create() : Vector<{element}>)")
        i = call.end()
    out.append(text[i:])
    return "".join(out)

def fix_autopilot_test_community_ternary(text: str) -> str:
    text = re.sub(
        r"testCommunity\(port\.runtime\.As3\.index\(c\.args,\s*0\)\)\s*==\s*\"get\"\s*\?\s*(port\.runtime\.As3\.toInt\(port\.runtime\.As3\.index\(c\.args,\s*1\)\))\s*:\s*(-?\d+)",
        'testCommunity((port.runtime.As3.index(c.args, 0) == "get" ? \\1 : \\2))',
        text,
    )
    text = text.replace(" : -1)))));", " : -1))));")
    return text

def statement_paren_balances(lines: list[str]) -> list[int]:
    out = [0] * len(lines)
    start = 0
    balance = 0
    for i, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        balance += paren_balance_outside_strings(stripped)
        if stripped.rstrip().endswith((";", "{", "}")) or i == len(lines) - 1:
            for j in range(start, i + 1):
                out[j] = balance
            start, balance = i + 1, 0
    return out

def fix_multiline_push_continuations(text: str) -> str:
    fixed: list[str] = []
    lines = text.splitlines(keepends=True)
    balances = statement_paren_balances(lines)
    for index, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        match = re.search(r"\)\s*\+\s*$", stripped)
        if "out.push(" in stripped and match and paren_balance_outside_strings(stripped[: match.end() - 1]) == 0:
            stripped = stripped[: match.start()] + stripped[match.start() + 1:]
        if balances[index] < 0:
            stripped = fix_early_call_close_before_concat(stripped)
        if stripped.rstrip().endswith("+") and balances[index] < 0:
            stripped = fix_open_concat_early_close(stripped)
        if balances[index] < 0:
            stripped = fix_parenthesized_ternary_continuation(stripped)
        stripped = fix_std_string_ternary_concat(stripped)
        stripped = fix_assignment_ternary_concat(stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_open_concat_early_close(line: str) -> str:
    balance = paren_balance_outside_strings(line)
    if "out.push(" in line or not line.rstrip().endswith("+") or balance < 0:
        return line
    pos = 0
    while True:
        match = re.search(r"\)\)\s*\+", line[pos:])
        if not match:
            return line
        start = pos + match.start()
        candidate = line[:start] + line[start + 1:]
        if paren_balance_outside_strings(candidate) == balance + 1:
            return candidate
        pos = start + 2

def fix_parenthesized_ternary_continuation(line: str) -> str:
    if "?" not in line or not line.lstrip().startswith("("):
        return line
    balance = paren_balance_outside_strings(line)
    if balance >= 0:
        return line
    pos = 0
    while True:
        match = re.search(r"\)\)\s*\+", line[pos:])
        if not match:
            return line
        start = pos + match.start()
        candidate = line[:start] + line[start + 1:]
        if paren_balance_outside_strings(candidate) > balance:
            return candidate
        pos = start + 2

def fix_assignment_ternary_concat(line: str) -> str:
    if "?" not in line or "=" not in line:
        return line
    fixed = re.sub(
        r"(=\s*)\(([^;\n]*\?[^;\n]+\([^;\n]*\?[^:\n]+:[^)\n]+\))\)\s*\+\s*([^:\n]+)\s*:",
        r"\1\2 + \3 :",
        line,
    )
    if fixed != line:
        return fixed
    if paren_balance_outside_strings(line) >= 0:
        return line
    fixed = line.replace(': "refused: ")) +', ': "refused: ") +')
    if fixed != line:
        return fixed
    return re.sub(r"(=\s*\([^;\n]*\?[^:\n]+:[^)\n]+)\)\s*\+\s*([^;\n]+);", r"\1 + \2;", line)

def fix_std_string_ternary_concat(line: str) -> str:
    if (("Std.string(" not in line and f"{state.STRING_ARG_CALL}(" not in line) or "?" not in line
            or paren_balance_outside_strings(line) >= 0):
        return line
    return re.sub(rf"((?:Std\.string|{re.escape(state.STRING_ARG_CALL)})\([^;\n]*\?[^:\n]+:[^)\n]+)\)\s*\+\s*([^;\n]+)\);",
                  r"\1 + \2);", line)

def fix_chained_ternary_concat_closers(text: str) -> str:
    text = text.replace(': "in")))) + " legend"', ': "in"))) + " legend"')
    return text.replace(': "in")))) + " legend "', ': "in"))) + " legend "')

def _statement_paren_balance(lines: list[str], at: int) -> int:
    start = at
    while start > 0 and not lines[start - 1].rstrip().endswith((";", "{", "}")):
        start -= 1
    end = at
    while end < len(lines) - 1 and not lines[end].rstrip().endswith(";"):
        end += 1
    return sum(paren_balance_outside_strings(lines[k]) for k in range(start, end + 1))

def fix_multiline_false_branch_ternary_concat(text: str) -> str:
    fixed: list[str] = []
    previous_stripped = ""
    all_lines = text.splitlines()
    for index, line in enumerate(text.splitlines(keepends=True)):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            previous_stripped.rstrip().endswith("+")
            and "?" in previous_stripped
            and ":" in previous_stripped
            and stripped.lstrip().startswith("(")
            and "?" in stripped
            and re.search(r'\)\s*\+\s*$', stripped)
            and not re.search(r'\)\)\s*\+\s*$', stripped)
            and _statement_paren_balance(all_lines, index) > 0
        ):
            stripped = re.sub(r"\)\s*\+\s*$", ")) +", stripped)
        fixed.append(stripped + ending)
        previous_stripped = stripped
    return "".join(fixed)

def fix_set_index_trailing_arithmetic(text: str) -> str:
    fixed: list[str] = []
    call = f"{state.AS3_HELPER}.setIndex("
    trailing = re.compile(r"\s*([+\-*/])\s*([^;\n]+)\);$")
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        start = stripped.find(call)
        if start < 0:
            fixed.append(line)
            continue
        open_paren = start + len(call) - 1
        close = find_matching_right(stripped, open_paren)
        if close < 0:
            fixed.append(line)
            continue
        match = trailing.match(stripped[close + 1:])
        if not match:
            fixed.append(line)
            continue
        fixed.append(stripped[:close] + f" {match.group(1)} {match.group(2).strip()});" + ending)
    return "".join(fixed)

def fix_nested_string_ternary_returns(text: str) -> str:
    pattern = re.compile(
        r"(\?\s*[^:\n]+:\s*)\(([^;\n]+?!=\s*null\s*\?\s*Std\.string\([^;\n]+?\))\s*:\s*([^;\n]+)\);"
    )
    text = pattern.sub(r"\1((\2 : \3);", text)
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "return " in stripped
            and "?" in stripped
            and ":" in stripped
            and "((" in stripped
            and stripped.rstrip().endswith(";")
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = stripped.rstrip()[:-1] + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_std_string_false_branch_concat(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        callee = next((name for name in ("Std.string", state.STRING_ARG_CALL) if f"{name}((" in stripped), "Std.string")
        start = stripped.find(f"{callee}((")
        if (start >= 0 and "?" in stripped and ":" in stripped
                and paren_balance_outside_strings(stripped) != 0):
            function_open = start + len(callee)
            inner_open = function_open + 1
            close = find_matching_right(stripped, inner_open)
            if close > inner_open:
                inner = stripped[inner_open + 1:close]
                trailing = stripped[close + 1:].strip()
                if "?" in inner and ":" in inner and trailing.startswith("+") and trailing.endswith(");"):
                    tail = trailing[:-2].strip()
                    stripped = stripped[:inner_open] + inner + " " + tail + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_malformed_equality_ternaries(text: str) -> str:
    value = rf"(?:{re.escape(state.AS3_HELPER)}\.index\([^)]+\)|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)"
    text = re.sub(
        rf"(?P<lhs>{value})\s*=\(=\s*(?P<rhs>null|true|false|\"[^\"\n]*\"|'[^'\n]*'|-?\d+(?:\.\d+)?)\s*(?P<tail>\|\|)",
        r"\g<lhs> == \g<rhs> \g<tail>",
        text,
    )
    text = re.sub(
        rf"(?P<prefix>\bif\([^;\n]*?)=\(=\s*(?P<expr>\([^;\n]*\?[^;\n]*:[^;\n]*\))",
        r"\g<prefix>== \g<expr>",
        text,
    )
    text = re.sub(r"=\(=\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\?", r"== \1 ?", text)
    text = re.sub(r"=\(=\s*(-?\d+(?:\.\d+)?)\s*\?", r"== \1 ?", text)
    return text

def fix_regex_exec_assignment_grouping(text: str) -> str:
    helper = re.escape(f"{state.AS3_HELPER}.re")
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            re.search(rf"(?<![=!<>])=\s*\({helper}\(", stripped)
            and ".exec(" in stripped
            and stripped.rstrip().endswith(";")
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = re.sub(r"(?<![=!<>])=\s*\(", "= ", stripped, count=1)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_unclosed_var_ternary_initializer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            re.match(
                r"\s*(?:var\s+[A-Za-z_]\w*\s*:\s*[A-Za-z_]\w*(?:<[^;\n]+>)?|"
                r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*=\s*\(",
                stripped,
            )
            and "?" in stripped
            and ":" in stripped
            and stripped.rstrip().endswith(";")
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = stripped.rstrip()[:-1] + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_unclosed_multiline_var_ternary_initializer(text: str) -> str:
    lines = text.splitlines(keepends=True)
    fixed: list[str] = []
    statement: list[int] = []
    balance = 0
    for line in lines:
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        fixed.append(stripped + ending)
        if not statement:
            if not re.search(r"\bvar\s+[A-Za-z_]\w*\s*:\s*[A-Za-z_]\w*(?:<[^;\n]+>)?\s*=\s*\(", stripped):
                continue
            balance = 0
        statement.append(len(fixed) - 1)
        balance += paren_balance_outside_strings(stripped)
        if stripped.rstrip().endswith(";"):
            statement_text = "".join(fixed[i] for i in statement)
            if len(statement) > 1 and balance == 1 and "?" in statement_text and ":" in statement_text:
                last = fixed[statement[-1]]
                last_stripped = last.rstrip("\r\n")
                last_ending = last[len(last_stripped):]
                fixed[statement[-1]] = last_stripped[:-1] + ");" + last_ending
            statement = []
            balance = 0
    return "".join(fixed)

def fix_unclosed_multiline_return_grouping(text: str) -> str:
    lines = text.splitlines(keepends=True)
    fixed: list[str] = []
    statement: list[int] = []
    balance = 0
    for line in lines:
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        fixed.append(stripped + ending)
        if not statement:
            if not re.search(r"\breturn\s+\(", stripped):
                continue
            balance = 0
        statement.append(len(fixed) - 1)
        balance += paren_balance_outside_strings(stripped)
        if stripped.rstrip().endswith(";"):
            statement_text = "".join(fixed[i] for i in statement)
            if len(statement) > 1 and balance == 1 and ("?" in statement_text or "new " in statement_text):
                last = fixed[statement[-1]]
                last_stripped = last.rstrip("\r\n")
                last_ending = last[len(last_stripped):]
                fixed[statement[-1]] = last_stripped[:-1] + ");" + last_ending
            statement = []
            balance = 0
    return "".join(fixed)

def fix_unclosed_std_string_ternaries(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "Std.string((" in stripped
            and "?" in stripped
            and stripped.rstrip().endswith(";")
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = stripped.rstrip()[:-1] + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_logical_or_ternary_helpers(text: str) -> str:
    call = f"{state.AS3_HELPER}.logicalOr("
    out: list[str] = []
    i = 0
    while True:
        start = text.find(call, i)
        if start < 0:
            out.append(text[i:])
            return "".join(out)
        open_paren = start + len(call) - 1
        close = find_matching_right(text, open_paren)
        if close < 0:
            out.append(text[i:])
            return "".join(out)
        inner = text[open_paren + 1:close]
        comma = find_top_level_token(inner, ",")
        question = find_top_level_token(inner, "?", comma + 1 if comma >= 0 else 0)
        colon = find_top_level_token(inner, ":", question + 1 if question >= 0 else 0)
        out.append(text[i:start])
        if comma >= 0 and question >= 0 and colon >= 0:
            left = inner[:comma].strip()
            condition = inner[comma + 1:question].strip()
            true_value = inner[question + 1:colon].strip()
            false_value = inner[colon + 1:].strip()
            if start > 0 and text[start - 1] == "(":
                out.append(f"({left} || {condition}) ? {true_value} : {false_value})")
            else:
                out.append(f"(({left} || {condition}) ? {true_value} : {false_value})")
        else:
            out.append(text[start:close + 1])
        i = close + 1

def fix_bitwise_ternary_concat_condition(text: str) -> str:
    bitwise_op = r"(?<![&|])(?:[&|^])(?![&|])"
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "?" in stripped
            and f"{state.AS3_HELPER}.asType" not in stripped
            and re.search(rf"\s{bitwise_op}\s*[^)\n]+\)\s*[!=]=", stripped)
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = re.sub(
                rf"(?P<prefix>(?<![=!<>])=\s*)"
                rf"(?P<expr>[^=;\n]*?\s{bitwise_op}\s*(?:\([^?\n]+\)|[^)\n]+))\)\s*"
                rf"(?P<op>[!=]=)\s*0(?P<tail>\s*(?:(?:&&|\|\|)[^?\n]+)?)\s*\?",
                lambda m: f"{m.group('prefix')}({m.group('expr')}) {m.group('op')} 0{m.group('tail').rstrip()} ?",
                stripped,
            )
            stripped = re.sub(
                rf"(?P<prefix>(?<![=!<>])=\s*)(?P<expr>[^=;\n]*?\s{bitwise_op}\s*[^)\n]+)\)\s*(?P<op>[!=]=)\s*0(?P<tail>\s*(?:(?:&&|\|\|)[^?\n]+)?)\s*\?",
                lambda m: f"{m.group('prefix')}({m.group('expr')}) {m.group('op')} 0{m.group('tail').rstrip()} ?",
                stripped,
            )
        if (
            "?" in stripped
            and re.search(r"=\s*\(\([^;\n]*\s[&|^]\s[^;\n]*[!=]=\s*0", stripped)
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = re.sub(r"(?<![=!<>])=(?!=)\s*\(\(", "= (", stripped, count=1)
        if "?" in stripped and "arrayConcat(" in stripped:
            stripped = re.sub(
                rf"{re.escape(state.AS3_HELPER)}\.arrayConcat\(([^);\n]+);",
                rf"{state.AS3_HELPER}.arrayConcat(\1);",
                stripped,
            )
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_multiline_ternary_string_continuation(text: str) -> str:
    lines = text.splitlines(keepends=True)
    fixed: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        next_stripped = lines[index + 1].lstrip() if index + 1 < len(lines) else ""
        if (
            stripped.lstrip().startswith("(")
            and "?" in stripped
            and re.search(r"\)\)\s*\+\s*$", stripped)
            and paren_balance_outside_strings(stripped) < 0
            and (next_stripped.startswith('"') or next_stripped.startswith("'"))
        ):
            stripped = re.sub(r"\)\s*\+\s*$", " +", stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_numeric_sum_string_concat(text: str) -> str:
    numeric = rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)\([^()\n]+\)"
    pattern = re.compile(rf"(\({numeric}\s*\+\s*{numeric})\s*\+\s*(\"[^\n\"]*\")")
    previous = None
    while previous != text:
        previous = text
        text = pattern.sub(r"\1) + \2", text)
    return text

def fix_nested_call_concat_closer(text: str) -> str:
    pattern = re.compile(r"(\bescape)\(([^+\n]+?\([^()\n]*\))\s*\+\s*([\"']</[\"'])")
    previous = None
    while previous != text:
        previous = text
        text = pattern.sub(r"\1(\2) + \3", text)
    return text

def fix_unclosed_multiline_assignment_concat(text: str) -> str:
    lines = text.splitlines(keepends=True)
    fixed: list[str] = []
    statement: list[int] = []
    balance = 0
    for line in lines:
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        fixed.append(stripped + ending)
        if not statement:
            if not re.search(r"=\s*\([^;\n]*\+", stripped):
                continue
            balance = 0
        statement.append(len(fixed) - 1)
        balance += paren_balance_outside_strings(stripped)
        if stripped.rstrip().endswith(";"):
            statement_text = "".join(fixed[i] for i in statement)
            if (
                len(statement) > 1
                and balance == 1
                and ("?" in statement_text or f"{state.AS3_HELPER}.logicalOr(" in statement_text)
                and "+" in statement_text
            ):
                last = fixed[statement[-1]]
                last_stripped = last.rstrip("\r\n")
                last_ending = last[len(last_stripped):]
                fixed[statement[-1]] = last_stripped[:-1] + ");" + last_ending
            statement = []
            balance = 0
    return "".join(fixed)

STRING_LITERAL_TEXT_RE = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')

def fix_unclosed_multiline_call_concat(text: str) -> str:
    lines = text.splitlines(keepends=True)
    fixed: list[str] = []
    statement: list[int] = []
    balance = 0
    for line in lines:
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        fixed.append(stripped + ending)
        if not statement:
            candidate = re.search(r"\b[\w.]+\([^;\n]*\+", stripped)
            if not candidate or ("=" in stripped[:candidate.start()]):
                continue
            balance = 0
        statement.append(len(fixed) - 1)
        balance += paren_balance_outside_strings(stripped)
        code = STRING_LITERAL_TEXT_RE.sub('""', stripped)
        if re.search(r"\bfunction\s*\(", code):
            statement = []
            balance = 0
            continue
        if stripped.rstrip().endswith(";"):
            statement_text = STRING_LITERAL_TEXT_RE.sub('""', "".join(fixed[i] for i in statement))
            if (
                len(statement) > 1
                and balance == 1
                and ("?" in statement_text or f"{state.AS3_HELPER}.logicalOr(" in statement_text)
                and "+" in statement_text
            ):
                last = fixed[statement[-1]]
                last_stripped = last.rstrip("\r\n")
                last_ending = last[len(last_stripped):]
                fixed[statement[-1]] = last_stripped[:-1] + ");" + last_ending
            statement = []
            balance = 0
    return "".join(fixed)

def fix_ternary_bitwise_branches(text: str) -> str:
    simple = r"[A-Za-z_][\w.]*|0x[0-9A-Fa-f]+|\d+"
    pattern = re.compile(rf"\?\s*({simple})\s*([|&^])\s*({simple})\s*:")
    previous = None
    while previous != text:
        previous = text
        text = pattern.sub(r"? (\1 \2 \3) :", text)
    return text

def fix_ternary_bitwise_comparison_grouping(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "?" in stripped
            and ":" in stripped
            and re.search(r"\)\s*&\s*[^;\n]+\)\s*!=\s*0\s*;", stripped)
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = re.sub(r"(?<![=!<>+\-*/%|&^])=(?!=)\s*\(", "= ((", stripped, count=1)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_bitwise_ternary_chain_grouping(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" in stripped and " | " in stripped:
            stripped = re.sub(
                r"(?P<prefix>(?<![=!<>])=\s*)(?P<expr>(?!\()[^;\n|]*\?[^:\n|]+:\s*[^)\n|]+)\)\s*\|",
                r"\g<prefix>(\g<expr>) |",
                stripped,
            )
            stripped = re.sub(
                r"(?P<expr>\|\s*\([^;\n]*\?[^;\n]*:[^);\n]+);$",
                r"\g<expr>);",
                stripped,
            )
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_ternary_call_closer(text: str) -> str:
    fixed: list[str] = []
    open_parens = 0
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        question = stripped.find("?")
        prefix = stripped[:question] if question >= 0 else ""
        continuation = open_parens > 0
        open_parens = max(0, open_parens + paren_balance_outside_strings(stripped))
        if stripped.rstrip().endswith((";", "{", "}")):
            open_parens = 0
        if (
            not continuation
            and question >= 0
            and not stripped.lstrip().startswith("(")
            and re.match(r"\s*(?:return\s+)?[\w.]+\(", prefix)
            and stripped.rstrip().endswith("));")
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        elif (
            ".method_4623(" in stripped
            and "?" in stripped
            and ":" in stripped
            and stripped.rstrip().endswith("));")
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_set_index_closer(text: str) -> str:
    fixed: list[str] = []
    call = f"{state.AS3_HELPER}.setIndex("
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if call in stripped and stripped.rstrip().endswith("));") and paren_balance_outside_strings(stripped) == -1:
            stripped = stripped.rstrip()[:-2] + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_assignment_closer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            re.match(r"\s*(?:var\s+)?[\w.]+(?:\s*:\s*[\w.<>]+)?(?:\[[^\]]+\])?\s*=(?!=)", stripped)
            and not re.search(rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)\([^;\n]+\)\s*%", stripped)
            and stripped.rstrip().endswith(");")
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        elif (
            re.match(r"\s*(?:var\s+)?[\w.]+(?:\s*:\s*[\w.<>]+)?(?:\[[^\]]+\])?\s*=(?!=)", stripped)
            and "?" in stripped
            and ":" in stripped
            and not re.search(rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)\([^;\n]+\)\s*%", stripped)
            and re.search(r"\)\)(\s*[+\-*/]\s*[^;\n]+;)$", stripped)
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = re.sub(r"\)\)(\s*[+\-*/]\s*[^;\n]+;)$", r")\1", stripped)
        elif (
            re.match(rf"\s*[\w.]+\s*\+=\s*(?:Std\.string|{re.escape(state.STRING_ARG_CALL)})\(", stripped)
            and "?" in stripped
            and stripped.rstrip().endswith("));")
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_ternary_argument_closer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "?" in stripped
            and ":" in stripped
            and re.search(r"\)\),\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*;$", stripped)
        ):
            stripped = re.sub(r"\)\),(\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*;$", r"),\1);", stripped)
        elif (
            fixed
            and "?" in fixed[-1]
            and ":" in fixed[-1]
            and re.search(r"\)\),\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*;$", stripped)
        ):
            stripped = re.sub(r"\)\),(\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*;$", r"),\1);", stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_ternary_field_assignment_closer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            "?" in stripped
            and ":" in stripped
            and re.search(r"\)\.[A-Za-z_]\w*\s*=\s*(?:true|false|null|-?\d+)\);\s*$", stripped)
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_extra_return_ternary_closer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            re.match(r"\s*return\b", stripped)
            and "?" in stripped
            and stripped.rstrip().endswith("));")
            and paren_balance_outside_strings(stripped) == -1
        ):
            stripped = stripped.rstrip()[:-2] + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_return_ternary_concat_closer(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if re.match(r"\s*return\b", stripped) and "?" in stripped and ")) +" in stripped and paren_balance_outside_strings(stripped) == -1:
            stripped = stripped.replace(")) +", ") +", 1)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_ternary_field_access_grouping(text: str) -> str:
    has_key_pattern = re.compile(
        r"(?P<prefix>(?<![=!<>])=(?!=)\s*|return\s+)"
        rf"(?P<expr>(?!\(){re.escape(state.AS3_HELPER)}\.hasKey\([^;\n]*\?[^;\n]*:[^;\n]*\))"
        r"(?P<field>\.[A-Za-z_]\w*)"
    )
    general_pattern = re.compile(
        r"(?P<prefix>(?<![=!<>])=(?!=)\s*|return\s+)"
        rf"(?P<expr>(?!\()(?!\s*{re.escape(state.AS3_HELPER)}\.index\()[^;\n]*\?[^;\n]*:[^;\n]*\))"
        r"(?P<field>\.[A-Za-z_]\w*)"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" in stripped and ":" in stripped and ")." in stripped and paren_balance_outside_strings(stripped) < 0:
            for pattern in (has_key_pattern, general_pattern):
                stripped = _insert_grouping_outside_strings(pattern, stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def _mask_strings(line: str) -> str:
    return STRING_LITERAL_TEXT_RE.sub(lambda m: m.group(0)[0] + "x" * (len(m.group(0)) - 2) + m.group(0)[-1], line)

def _insert_grouping_outside_strings(pattern: re.Pattern[str], line: str) -> str:
    masked = _mask_strings(line)
    inserts = [m.end("prefix") for m in pattern.finditer(masked)]
    for at in reversed(inserts):
        line = line[:at] + "(" + line[at:]
    return line

def fix_numeric_ternary_arithmetic_grouping(text: str) -> str:
    numeric_prefix = (
        r"(?P<prefix>(?:\bvar\s+[A-Za-z_]\w*\s*:\s*(?:Float|Int|UInt)\s*|"
        r"(?<![=!<>])\b_loc\d+_\s*)=\s*)"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" in stripped and ":" in stripped:
            stripped = re.sub(
                numeric_prefix + r"\((?P<expr>[^;\n]*\?[^;\n]*:[^;\n]*?)\)\)\s*(?P<op>[+\-*/])",
                lambda m: f"{m.group('prefix')}({m.group('expr')}) {m.group('op')}"
                if m.group("expr").count("(") == m.group("expr").count(")") else m.group(0),
                stripped,
            )
            stripped = re.sub(
                numeric_prefix + r"(?P<expr>(?!\()[^;\n]*\?[^;\n]*:[^;\n]*\))\s*(?P<op>[+\-*/])",
                r"\g<prefix>(\g<expr> \g<op>",
                stripped,
            )
            stripped = re.sub(r"=\(\s+\(", "= (", stripped)
            stripped = re.sub(
                rf"({re.escape(state.AS3_HELPER)}\.math(?:Min|Max)\([^);\n]*);",
                r"\1);",
                stripped,
            )
            if re.search(numeric_prefix, stripped) and stripped.rstrip().endswith(";") and paren_balance_outside_strings(stripped) == 1:
                stripped = stripped.rstrip()[:-1] + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_numeric_cast_ternary_branch_grouping(text: str) -> str:
    fixed: list[str] = []
    cast_names = ("toInt", "toUInt", "toFloat")
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" not in stripped or ":" not in stripped:
            fixed.append(line)
            continue
        for cast_name in cast_names:
            helper = re.escape(f"{state.AS3_HELPER}.{cast_name}")
            stripped = re.sub(
                rf"(?P<outer>{helper}\((?P<inner>{helper}\([^;\n?:]+?\))\))\s*"
                rf"(?P<op>[+\-])\s*(?P<rhs>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\):",
                lambda m, cast_name=cast_name: (
                    f"{state.AS3_HELPER}.{cast_name}({m.group('inner')} "
                    f"{m.group('op')} {m.group('rhs')}):"
                ),
                stripped,
            )
        balance = paren_balance_outside_strings(stripped)
        if f"{state.AS3_HELPER}.to" in stripped and stripped.rstrip().endswith(";") and 0 < balance <= 2:
            stripped = stripped.rstrip()[:-1] + (")" * balance) + ";"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_numeric_cast_division_ternary_grouping(text: str) -> str:
    helper = rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)"
    pattern = re.compile(
        rf"(?P<cast>{helper}\([^;\n]+?\))\)\s*/\s*\((?P<divisor>[^;\n]*\?[^;\n]*:[^;\n]*);"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" in stripped and ":" in stripped and ") / (" in stripped:
            stripped = pattern.sub(r"\g<cast> / (\g<divisor>);", stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_numeric_cast_shift_grouping(text: str) -> str:
    helper = rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)"
    pattern = re.compile(
        rf"(?P<cast>{helper})\((?P<expr>[^;\n]*\?[^;\n]*:[^;\n]*?)\)\)\s*"
        rf"(?P<shift>>>>|>>|<<)\s*(?P<bits>[^)\n]+)\)"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if f"{state.AS3_HELPER}.to" in stripped and "?" in stripped and ":" in stripped and re.search(r"\)\)\s*(?:>>>|>>|<<)", stripped):
            stripped = pattern.sub(
                lambda m: (
                    f"{m.group('cast')}({m.group('expr')}) {m.group('shift')} "
                    f"{m.group('bits').strip()})"
                ),
                stripped,
            )
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_numeric_cast_shift_division_grouping(text: str) -> str:
    helper = rf"{re.escape(state.AS3_HELPER)}\.to(?:Int|UInt|Float)"
    pattern = re.compile(
        rf"(?P<cast>{helper})\(\((?P<expr>[^()\n]+)\)\)\s*(?P<shift>>>>|>>|<<)\s*"
        rf"(?P<bits>[^)\n]+)\)\)\s*/"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if f"{state.AS3_HELPER}.to" in stripped and ")) /" in stripped and re.search(r">>>|>>|<<", stripped):
            stripped = pattern.sub(
                lambda m: (
                    f"{m.group('cast')}(({m.group('expr')}) {m.group('shift')} "
                    f"{m.group('bits').strip()})) /"
                ),
                stripped,
            )
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_ternary_boolean_tail_grouping(text: str) -> str:
    fixed: list[str] = []
    pattern = re.compile(
        r"(?P<prefix>(?<![=!<>])=(?!=)\s*)"
        r"(?P<expr>(?!\()[^;\n]*\?[^;\n]*:[^;\n]*\))\s*"
        r"(?P<op>&&|\|\|)"
    )
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "?" in stripped and ":" in stripped and re.search(r"\)\s*(?:&&|\|\|)", stripped):
            stripped = pattern.sub(r"\g<prefix>(\g<expr> \g<op>", stripped)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_condition_logical_or_grouping(text: str) -> str:
    pattern = re.compile(
        rf"(?P<prefix>\bif\([^;\n]*&&\s*)"
        rf"(?P<expr>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*(?:==|!=)\s*null\s*\|\|\s*"
        rf"{re.escape(state.AS3_HELPER)}\.toBool\()"
    )
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "if(" in stripped and "||" in stripped and f"{state.AS3_HELPER}.toBool(" in stripped and paren_balance_outside_strings(stripped) == -1:
            stripped = pattern.sub(r"\g<prefix>(\g<expr>", stripped, count=1)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_reference_ternary_cast_grouping(text: str) -> str:
    helper = re.escape(f"{state.AS3_HELPER}.asType")
    text = re.sub(
        rf"(?P<prefix>\bvar\s+[A-Za-z_]\w*\s*:\s*(?P<type>[A-Za-z_]\w*)\s*=\s*)"
        rf"\({helper}\((?P<expr>[^;\n]*\?[^;\n]*:[^;\n]*?)\),\s*(?P=type)\);",
        lambda m: f"{m.group('prefix')}{state.AS3_HELPER}.asType({m.group('expr')}, {m.group('type')});",
        text,
    )
    return re.sub(
        rf"(?P<prefix>\bvar\s+[A-Za-z_]\w*\s*:\s*(?P<type>[A-Za-z_]\w*)\s*=\s*)"
        rf"{helper}\((?P<expr>[^;\n]*\?[^;\n]*:[^;\n]*?)\),\s*(?P=type);",
        lambda m: f"{m.group('prefix')}{state.AS3_HELPER}.asType({m.group('expr')}, {m.group('type')});",
        text,
    )

def find_top_level_token(text: str, token: str, start: int = 0) -> int:
    depth = 0
    i = start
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
        elif depth == 0 and text.startswith(token, i):
            return i
        i += 1
    return -1

def _cast_closes_before_argument_comma(line: str, open_index: int, end: int) -> bool:
    close = find_matching_right(line, open_index)
    return 0 <= close < end - 1 and line[close + 1:end].lstrip().startswith(",")

def fix_numeric_cast_modulo(text: str) -> str:
    pattern = re.compile(rf"{re.escape(state.AS3_HELPER)}\.toInt\(([^;\n]+)\)\s*%\s*([^;\n]+)\);")
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        out.append(pattern.sub(
            lambda m: m.group(0)
            if m.group(1).count("(") == m.group(1).count(")") and paren_balance_outside_strings(line) == 0
            or _cast_closes_before_argument_comma(line, m.start(1) - 1, m.end(1))
            else f"{state.AS3_HELPER}.toInt(({m.group(1)}) % {m.group(2)});",
            line,
        ))
    return "".join(out)

def fix_unclosed_numeric_casts(text: str) -> str:
    fixed: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if (
            f"{state.AS3_HELPER}.toInt((" in stripped
            and stripped.rstrip().endswith(";")
            and paren_balance_outside_strings(stripped) == 1
        ):
            stripped = stripped.rstrip()[:-1] + ");"
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_early_call_close_before_concat(line: str) -> str:
    stripped = line.lstrip()
    if (
        "?" not in line
        or stripped.startswith("(")
        or stripped.startswith('"')
        or stripped.startswith("'")
        or stripped.startswith("port.")
        or paren_balance_outside_strings(line) >= 0
    ):
        return line
    pos = 0
    while True:
        match = re.search(r"\)\s*\+\s*(?=(?:['\"]|[A-Za-z_]\w*\s*\())", line[pos:])
        if not match:
            return line
        start = pos + match.start()
        end = pos + match.end()
        candidate = line[:start] + line[start + 1:]
        if (
            paren_balance_outside_strings(line[: start + 1]) <= 0
            and paren_balance_outside_strings(candidate) == 0
            and (");" in line[end:] or "]" in line[end:])
        ):
            line = candidate
            pos = max(0, start - 1)
            continue
        pos = end

def output_path_for(source: Path, root: Path, version: str, output: Path) -> Path:
    game_root = root / "src" / "as3" / version / "scripts"
    platform_root = root / "src" / "platform" / "as3"
    if source.is_relative_to(game_root):
        rel = source.relative_to(game_root)
    elif source.is_relative_to(platform_root):
        rel = source.relative_to(platform_root)
    else:
        rel = source.name
    stem = std_shadow_output_stem(Path(rel))
    if stem != Path(rel).stem:
        rel = Path(rel).with_name(stem + Path(rel).suffix)
    if state.OBFUSCATED_CLASS_RE.fullmatch(stem):
        rel = rel.with_name(state.OBFUSCATED_CLASS_RE.sub(r"Class_\1", stem) + rel.suffix)
    return output / rel.with_suffix(".hx")

AS3_FIELD_RE = re.compile(r"(?m)^\s*(?:override\s+)?(?P<access>private|protected|public|internal)\s+(?:static\s+)?"
                          r"(?:var|const)\s+(?P<name>[A-Za-z_]\w*)")

def _as3_class_file(source: Path, text: str, name: str) -> Path | None:
    package = re.search(r"\bpackage\s+([\w.]*)", text)
    depth = len(package.group(1).split(".")) if package and package.group(1) else 0
    base = source.parent
    for _ in range(depth):
        base = base.parent
    imported = re.search(rf"\bimport\s+([\w.]+)\.{re.escape(name)}\s*;", text)
    candidate = (base.joinpath(*imported.group(1).split("."), f"{name}.as") if imported
                 else source.parent / f"{name}.as")
    return candidate if candidate.exists() else None

AS3_UNSET_VALUES = {"Number": "NaN", "int": "0", "uint": "0", "Boolean": "false"}

def hoist_block_vars_used_after(source: Path, text: str) -> str:
    if "/platform/" not in source.as_posix():
        return text
    code, protected = protect_noncode(text)
    edits: list[tuple[int, int, str]] = []
    for header in re.finditer(r"\bfunction\s+(?:get\s+|set\s+)?[A-Za-z_]\w*\s*\([^)]*\)\s*(?::\s*[\w.*<>]+)?\s*\{",
                              code):
        body_open = header.end() - 1
        body_close = find_matching_right(code, body_open)
        if body_close < 0:
            continue
        body = code[body_open:body_close + 1]
        literals = [(m.start(), find_matching_right(body, body.find("{", m.end())))
                    for m in re.finditer(r"\bfunction\s*\([^)]*\)\s*(?::\s*[\w.*<>]+)?\s*(?=\{)", body)]
        hoisted: dict[str, str] = {}
        for decl in re.finditer(r"\bvar\s+([A-Za-z_]\w*)\s*:\s*([\w.*]+(?:\.<[^>]*>)?)", body):
            if re.search(r"\bfor\s*(?:each\s*)?\(\s*$", body[:decl.start()]):
                continue
            if any(start < decl.start() < end for start, end in literals):
                continue
            depth, block_start = 0, -1
            for i in range(decl.start() - 1, 0, -1):
                if body[i] == "}":
                    depth += 1
                elif body[i] == "{":
                    if depth == 0:
                        block_start = i
                        break
                    depth -= 1
            if block_start <= 0:
                continue
            block_end = find_matching_right(body, block_start)
            name = decl.group(1)
            if block_end > 0 and re.search(rf"(?<![\w.]){re.escape(name)}\b", body[block_end:]):
                hoisted.setdefault(name, decl.group(2))
        if not hoisted:
            continue
        for decl in re.finditer(r"\bvar\s+([A-Za-z_]\w*)\s*:\s*[\w.*]+(?:\.<[^>]*>)?(\s*=)?", body):
            if any(start < decl.start() < end for start, end in literals):
                continue
            if decl.group(1) in hoisted:
                replacement = decl.group(1) + (decl.group(2) or "")
                if not decl.group(2):
                    semi = body.find(";", decl.end())
                    edits.append((body_open + decl.start(), body_open + semi + 1, ""))
                    continue
                edits.append((body_open + decl.start(), body_open + decl.end(), replacement))
        indent = re.search(r"([ \t]*)[^\n]*\Z", code[:header.start()]).group(1)
        top = "".join(f"\n{indent}   var {n}:{t} = {AS3_UNSET_VALUES.get(t, 'null')};" for n, t in hoisted.items())
        edits.append((body_open + 1, body_open + 1, top))
    for start, end, replacement in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        code = code[:start] + replacement + code[end:]
    return restore_noncode(code, protected)

def qualify_inherited_statics(source: Path, text: str) -> str:
    own = re.search(r"\bclass\s+(?P<name>[A-Za-z_]\w*)\s+extends\s+(?P<base>[A-Za-z_]\w*)", text)
    if own is None or "/platform/" not in source.as_posix():
        return text
    declared = {m.group("name") for m in AS3_FIELD_RE.finditer(text)}
    declared |= set(re.findall(r"\bfunction\s+(?:get\s+|set\s+)?([A-Za-z_]\w*)", text))
    declared |= set(re.findall(r"\bvar\s+([A-Za-z_]\w*)", text))
    declared |= set(re.findall(r"[(,]\s*([A-Za-z_]\w*)\s*:", text))
    statics: dict[str, str] = {}
    path, base_text, base = source, text, own.group("base")
    for _ in range(8):
        path = _as3_class_file(path, base_text, base)
        if path is None or "/platform/" not in path.as_posix():
            break
        base_text = path.read_text(encoding="utf-8", errors="replace")
        package = re.search(r"\bpackage\s+([\w.]+)", base_text)
        qualified = f"{package.group(1)}.{base}" if package else base
        for m in re.finditer(r"\bstatic\s+(?:const|var|function)\s+([A-Za-z_]\w*)", base_text):
            statics.setdefault(m.group(1), qualified)
        parent = re.search(rf"\bclass\s+{re.escape(base)}\s+extends\s+([A-Za-z_]\w*)", base_text)
        if parent is None:
            break
        base = parent.group(1)
    names = {n: b for n, b in statics.items() if n not in declared}
    if not names:
        return text
    code, protected = protect_noncode(text)
    pattern = re.compile(rf"(?<![\w.$])({'|'.join(sorted(map(re.escape, names), key=len, reverse=True))})\b(?!\s*:)")
    code = pattern.sub(lambda m: f"{names[m.group(1)]}.{m.group(1)}", code)
    return restore_noncode(code, protected)

_SUBCLASS_SCAN: dict[str, dict[str, set[str]]] = {}

def _subclass_members(folder: Path, cls: str) -> set[str]:
    root = next((p for p in (folder, *folder.parents) if p.name == "as3"), folder)
    key = str(root)
    if key not in _SUBCLASS_SCAN:
        table: dict[str, set[str]] = {}
        for path in root.rglob("*.as"):
            text = path.read_text(encoding="utf-8", errors="replace")
            found = re.search(r"\bclass\s+[A-Za-z_]\w*\s+extends\s+([A-Za-z_]\w*)", text)
            if found:
                members = {m.group("name") for m in AS3_FIELD_RE.finditer(text)}
                members |= set(re.findall(r"\bfunction\s+(?:get\s+|set\s+)?([A-Za-z_]\w*)", text))
                table.setdefault(found.group(1), set()).update(members)
        _SUBCLASS_SCAN[key] = table
    return _SUBCLASS_SCAN[key].get(cls, set())

def rename_shadowing_private_fields(source: Path, text: str) -> str:
    own = re.search(r"\bclass\s+(?P<name>[A-Za-z_]\w*)(?:\s+extends\s+(?P<base>[A-Za-z_]\w*))?", text)
    if own is None or "/platform/" not in source.as_posix():
        return text
    inherited: set[str] = set()
    path, base_text, base = source, text, own.group("base")
    for _ in range(8 if base else 0):
        path = _as3_class_file(path, base_text, base)
        if path is None:
            break
        base_text = path.read_text(encoding="utf-8", errors="replace")
        inherited |= {m.group("name") for m in AS3_FIELD_RE.finditer(base_text)}
        parent = re.search(rf"\bclass\s+{re.escape(base)}\s+extends\s+([A-Za-z_]\w*)", base_text)
        if parent is None:
            break
        base = parent.group(1)
    privates = {m.group("name") for m in AS3_FIELD_RE.finditer(text) if m.group("access") == "private"}
    names = (privates & inherited) | (privates & _subclass_members(source.parent, own.group("name")))
    if not names:
        return text
    cls = own.group("name")
    code, protected = protect_noncode(text)
    typed_locals = set(re.findall(rf"\b([A-Za-z_]\w*)\s*:\s*{re.escape(cls)}\b", code)) | {"this"}
    receivers = "|".join(sorted(map(re.escape, typed_locals)))
    for name in sorted(names):
        renamed = f"{name}_{cls}"
        def repl(m: re.Match[str], renamed: str = renamed) -> str:
            if not m.group(1) and re.match(r"\s*:", code[m.end():]) and re.search(r"[{,]\s*$", code[:m.start()]) \
                    and not re.search(r"\bfunction\s+\w*\s*\([^)]*$", code[max(0, m.start() - 300):m.start()]):
                return m.group(0)
            return f"{m.group(1) or ''}{renamed}"

        code = re.sub(rf"(?<![\w.])((?:{receivers})\s*\.\s*)?{re.escape(name)}\b", repl, code)
    return restore_noncode(code, protected)

def copy_runtime_sources(root: Path, output: Path) -> list[Path]:
    runtime = workspace_paths.port_dir() / "runtime" / "haxe"
    copied: list[Path] = []
    if not runtime.exists():
        return copied
    for source in sorted(runtime.rglob("*.hx")):
        rel = source.relative_to(runtime)
        target = output / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        copied.append(target)
    return copied

def render_summary(stats: ConvertStats) -> str:
    lines = [f"{stats.files} files converted"]
    if stats.unsupported:
        lines.append("unsupported constructs:")
        for name, count in stats.unsupported.most_common():
            lines.append(f"  {name}: {count}")
    else:
        lines.append("unsupported constructs: none found")
    return "\n".join(lines)
