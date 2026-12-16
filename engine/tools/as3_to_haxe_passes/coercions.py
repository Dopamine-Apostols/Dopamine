from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from . import hoisting, state
from .expressions import convert_coercion_logical_or, is_boolean_value_expression, is_call_parenthesis, is_condition_parenthesis
from .lexer import _enclosing_block, find_expression_end, find_matching_left, find_matching_right, is_identifier_char, is_string_led_concatenation, line_indent, logical_or_expression, logical_or_value, nested_function_spans, paren_balance_outside_strings, parse_atom_left, protect_noncode, restore_noncode, skip_space_left, skip_space_right, split_code, split_top_level_commas, split_top_level_conditional, split_top_level_operator, strip_wrapping_parens, transform_code
from .state import load_element_types


def fix_numeric_value_property_coercion(span: str) -> str:
    needle = f"{state.AS3_HELPER}.toFloat("
    out: list[str] = []
    i = 0
    while True:
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(f"{state.AS3_HELPER}.toFloat")
        close_index = find_matching_right(span, open_index)
        if close_index < 0 or not span.startswith(".value", close_index + 1):
            out.append(span[i:start + len(needle)])
            i = start + len(needle)
            continue
        inner = span[open_index + 1:close_index].strip()
        out.append(span[i:start])
        out.append(f"{state.AS3_HELPER}.toFloat(({inner}).value)")
        i = close_index + len(".value") + 1

def fix_malformed_logical_or_bool_call(span: str) -> str:
    pattern = re.compile(
        rf"{re.escape(state.AS3_HELPER)}\.toBool\("
        rf"{re.escape(state.AS3_HELPER)}\.logicalOr\((?P<left>[A-Za-z_]\w*)\)\s*&&\s*(?P<cmp>[^,\n;]+),\s*(?P<right>[^)\n;]+)\)"
    )
    return pattern.sub(
        lambda m: f"(({state.AS3_HELPER}.toBool({m.group('left')}) && {m.group('cmp').strip()}) || {state.AS3_HELPER}.toBool({m.group('right').strip()}))",
        span,
    )

def convert_known_screen_assignment_casts(span: str) -> str:
    replacements = {
        "var_8863 = param1;": "var_8863 = cast param1;",
        "var_6263 = param1;": "var_6263 = cast param1;",
    }
    for old, new in replacements.items():
        span = span.replace(old, new)
    return span

def convert_uint_returns(span: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\([^)]*\)\s*:\s*UInt\s*\{")
    while True:
        match = pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        body_open = span.find("{", match.start())
        body_close = find_matching_right(span, body_open)
        if body_open < 0 or body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = span[body_open + 1:body_close]
        body = re.sub(
            rf"return\s+(-?{re.escape(state.AS3_HELPER)}\.index\([^;\n]+\));",
            lambda m: f"return {state.AS3_HELPER}.toUInt({m.group(1)});",
            body,
        )
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

_DYNAMIC_INT_FUNCTION = re.compile(r"\bfunction\s*\(\s*([A-Za-z_]\w*\s*:\s*Dynamic(?:\s*,\s*[A-Za-z_]\w*\s*:\s*Dynamic)*)\s*\)\s*:\s*Int\s*\{")

_FIELD = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+"

_FIELD_ARITHMETIC_RETURN = re.compile(rf"return\s+({_FIELD}\s*[-+*]\s*{_FIELD})\s*;")

def convert_dynamic_comparator_returns(span: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = _DYNAMIC_INT_FUNCTION.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        body_open = span.find("{", match.end() - 1)
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = _FIELD_ARITHMETIC_RETURN.sub(lambda m: f"return {state.AS3_HELPER}.toInt({m.group(1)});",
                                            span[body_open + 1:body_close])
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def fix_type_frontier_value_shapes(span: str) -> str:
    span = span.replace(
        "if(by.best == null || c.hits > by.best.hits || c.hits == by.best.hits && c.damage > by.best.damage)",
        f'if(by.best == null || {state.AS3_HELPER}.compare(c.hits, ">", by.best.hits) || c.hits == by.best.hits && {state.AS3_HELPER}.compare(c.damage, ">", by.best.damage))',
    )
    span = span.replace(
        "pl.attacks.length > 0 ?",
        f"{state.AS3_HELPER}.toInt(pl.attacks.length) > 0 ?",
    )
    span = span.replace(
        "var _loc23_:Bool = (_loc12_.var_9222 != null ? _loc12_.var_9222.var_13464 : param2.var_10228.method_113(param2.var_10836)) <= param3.var_10228.method_113(param3.var_10836);",
        f"var _loc23_:Bool = _loc12_.var_9222 != null ? {state.AS3_HELPER}.toBool(_loc12_.var_9222.var_13464) : param2.var_10228.method_113(param2.var_10836) <= param3.var_10228.method_113(param3.var_10836);",
    )
    span = span.replace(
        "var_14893.var_11297 = _loc3_.var_10477 % 12;",
        f"var_14893.var_11297 = {state.AS3_HELPER}.toInt(_loc3_.var_10477 % 12);",
    )
    span = span.replace(
        "_loc42_.length != _loc15_.numRegister",
        f'{state.AS3_HELPER}.compare(_loc42_.length, "!=", _loc15_.numRegister)',
    )
    for name in ("param1", "param2", "param3", "param4"):
        span = span.replace(
            f"{name} != 0 &&",
            f'{state.AS3_HELPER}.compare({name}, "!=", 0) &&',
        )
    span = span.replace(
        "(_loc17_.var_11835 & 0xFFFF) == param1",
        f'{state.AS3_HELPER}.compare((_loc17_.var_11835 & 0xFFFF), "==", param1)',
    )
    span = span.replace(
        "(port.runtime.As3.index(param3.var_12798, _loc8_).var_11835 & 0xFFFF) == param1.var_13881.var_12172",
        f'{state.AS3_HELPER}.compare((port.runtime.As3.index(param3.var_12798, _loc8_).var_11835 & 0xFFFF), "==", param1.var_13881.var_12172)',
    )
    span = span.replace(
        "_loc17_.var_14823 == param2",
        f'{state.AS3_HELPER}.compare(_loc17_.var_14823, "==", param2)',
    )
    for obj in ("_loc18_", "_loc19_"):
        for name in ("param3", "param4"):
            span = span.replace(
                f"{obj}.var_11095 == {name}",
                f'{state.AS3_HELPER}.compare({obj}.var_11095, "==", {name})',
            )
    span = span.replace(
        "var_5913 % 10 >= var_6558.var_8279.var_3377",
        f'{state.AS3_HELPER}.compare(var_5913 % 10, ">=", var_6558.var_8279.var_3377)',
    )
    span = span.replace(
        "var_5913 % 10 < var_6558.var_8279.var_3377",
        f'{state.AS3_HELPER}.compare(var_5913 % 10, "<", var_6558.var_8279.var_3377)',
    )
    span = span.replace(
        f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index({state.AS3_HELPER}.index(var_9966, param1), param2)) + {state.AS3_HELPER}.mathMax2(50,{state.AS3_HELPER}.toFloat({state.AS3_HELPER}.index({state.AS3_HELPER}.index(var_106, param1), param2))) > _loc3_",
        f'{state.AS3_HELPER}.compare({state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index({state.AS3_HELPER}.index(var_9966, param1), param2)) + {state.AS3_HELPER}.mathMax2(50,{state.AS3_HELPER}.toFloat({state.AS3_HELPER}.index({state.AS3_HELPER}.index(var_106, param1), param2))), ">", _loc3_)',
    )
    span = span.replace(
        "back.var_960 != extra",
        f'{state.AS3_HELPER}.compare(back.var_960, "!=", extra)',
    )
    span = span.replace(
        "v < NAMES.length",
        f'{state.AS3_HELPER}.compare(v, "<", NAMES.length)',
    )
    span = span.replace(
        "c.mID == controllerID",
        f'{state.AS3_HELPER}.compare(c.mID, "==", controllerID)',
    )
    span = span.replace(
        "taken.length >= MAX_STEPS",
        f'{state.AS3_HELPER}.compare(taken.length, ">=", MAX_STEPS)',
    )
    span = span.replace(
        "at >= steps.length",
        f'{state.AS3_HELPER}.compare(at, ">=", steps.length)',
    )
    span = span.replace(
        "n > MAX_FILES",
        f'{state.AS3_HELPER}.compare(n, ">", MAX_FILES)',
    )
    span = span.replace(
        "n > PART_SIZE",
        f'{state.AS3_HELPER}.compare(n, ">", PART_SIZE)',
    )
    span = span.replace(
        "m > MAX_MODS",
        f'{state.AS3_HELPER}.compare(m, ">", MAX_MODS)',
    )
    span = span.replace(
        "(_loc11_ != null ? _loc11_.var_14656 : (_loc12_ != null ? _loc12_.var_12098 : 0)) == param1",
        f'{state.AS3_HELPER}.compare((_loc11_ != null ? _loc11_.var_14656 : (_loc12_ != null ? _loc12_.var_12098 : 0)), "==", param1)',
    )
    span = span.replace(
        "_loc11_.var_14656 == param1",
        f'{state.AS3_HELPER}.compare(_loc11_.var_14656, "==", param1)',
    )
    span = span.replace(
        "_loc12_.var_12098 == param1",
        f'{state.AS3_HELPER}.compare(_loc12_.var_12098, "==", param1)',
    )
    return span

def fix_logical_and_value_comparison_grouping(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "&&" not in stripped:
            fixed.append(line)
            continue
        index = 0
        while index < len(stripped):
            if stripped[index] != "(":
                index += 1
                continue
            close = find_matching_right(stripped, index)
            if close < 0:
                break
            inner = stripped[index + 1:close]
            if len(split_top_level_operator(inner, "&&")) < 2 or "?" in inner:
                index += 1
                continue
            after = stripped[close + 1:]
            before = stripped[:index]
            remove = bool(re.match(r"\s*(?:==|!=)\s*(?:null|0\b|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)", after))
            remove = remove or bool(re.search(r"(?:==|!=)\s*$", before))
            if remove:
                stripped = before + inner + after
                index = max(0, index - 1)
                continue
            index += 1
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_logical_and_numeric_tail(span: str) -> str:
    fixed: list[str] = []
    helper_prefixes = tuple(f"{state.AS3_HELPER}.to{name}" for name in ("Int", "UInt", "Float"))
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "&&" not in stripped or f"{state.AS3_HELPER}.to" not in stripped:
            fixed.append(line)
            continue
        index = 0
        while True:
            match = re.search(r"&&\s*port\.runtime\.As3\.to(?:Int|UInt|Float)\(", stripped[index:])
            if not match:
                break
            start = index + match.start()
            call_start = index + match.start() + match.group(0).find(f"{state.AS3_HELPER}.to")
            open_index = stripped.find("(", call_start)
            close = find_matching_right(stripped, open_index)
            if close < 0:
                break
            call = stripped[call_start:close + 1]
            if not call.startswith(helper_prefixes):
                index = close + 1
                continue
            next_index = skip_space_right(stripped, close + 1)
            if next_index < len(stripped) and stripped[next_index:next_index + 2] in {"==", "!=", "<=", ">=", "&&", "||"}:
                index = close + 1
                continue
            if next_index < len(stripped) and stripped[next_index] in "<>":
                index = close + 1
                continue
            if next_index < len(stripped) and stripped[next_index] in "+-*/%":
                index = close + 1
                continue
            stripped = stripped[:close + 1] + " != 0" + stripped[close + 1:]
            index = close + len(" != 0") + 1
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_bool_relational_comparison_grouping(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        if "== (" not in stripped and "!= (" not in stripped:
            fixed.append(line)
            continue
        index = 0
        while index < len(stripped):
            match = re.search(r"(==|!=)\s*\(", stripped[index:])
            if not match:
                break
            open_index = index + match.end() - 1
            left_close = find_matching_right(stripped, open_index)
            if left_close < 0:
                break
            op_index = skip_space_right(stripped, left_close + 1)
            rel_op = None
            for candidate in ("<=", ">=", "<", ">"):
                if stripped.startswith(candidate, op_index):
                    rel_op = candidate
                    break
            if rel_op is None:
                index = left_close + 1
                continue
            right_open = skip_space_right(stripped, op_index + len(rel_op))
            if right_open >= len(stripped) or stripped[right_open] != "(":
                index = left_close + 1
                continue
            right_close = find_matching_right(stripped, right_open)
            if right_close < 0:
                break
            left = stripped[open_index + 1:left_close]
            right = stripped[right_open + 1:right_close]
            replacement = f"({left} {rel_op} {right})"
            stripped = stripped[:open_index] + replacement + stripped[right_close + 1:]
            index = open_index + len(replacement)
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_malformed_if_not_bitwise_comparison(span: str) -> str:
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bif!\(", span):
        if match.start() < i:
            continue
        open_index = match.end() - 1
        close = find_matching_right(span, open_index)
        if close < 0:
            continue
        inner = span[open_index + 1:close]
        if "\n" in inner or not re.search(r"&&\s*\([^;\n]*(?<![&|])[&|](?![&|])[^;\n]*\)\s*!=\s*0\s*$", inner):
            continue
        out.append(span[i:match.start()])
        out.append(f"if(!({inner}))")
        i = close + 1
    out.append(span[i:])
    return "".join(out)

def fix_boolean_numeric_comparisons(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        index = 0
        while index < len(stripped):
            match = re.search(r"(==|!=)\s*0\b", stripped[index:])
            if not match:
                break
            op_start = index + match.start()
            op = match.group(1)
            left_end = skip_space_left(stripped, op_start - 1)
            left_start = parse_atom_left(stripped, left_end)
            if left_start < 0:
                index = op_start + len(op)
                continue
            left = stripped[left_start:left_end + 1]
            inner = strip_wrapping_parens(left)
            if "&&" not in inner and "||" not in inner:
                index = op_start + len(op)
                continue
            replacement = f"!({inner})" if op == "==" else f"({inner})"
            compare_end = index + match.end()
            stripped = stripped[:left_start] + replacement + stripped[compare_end:]
            index = left_start + len(replacement)
        fixed.append(stripped + ending)
    return "".join(fixed)

def _top_level_numeric_bitwise(expr: str) -> bool:
    inner = expr[1:-1]
    depth = 0
    top_bitwise = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0:
            if inner[i:i + 2] in ("&&", "||", "==", "!=", "<=", ">=") or ch in "<>?!":
                return False
            if ch in "&|^":
                top_bitwise = True
        i += 1
    return top_bitwise

def fix_logical_bitwise_operand_truthiness(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        index = 0
        while index < len(stripped):
            at = stripped.find("&&", index)
            if at < 0:
                break
            expr_start = skip_space_right(stripped, at + 2)
            if expr_start >= len(stripped) or stripped[expr_start] != "(":
                index = at + 2
                continue
            expr_end = find_matching_right(stripped, expr_start)
            if expr_end < 0:
                break
            expr = stripped[expr_start:expr_end + 1]
            after = skip_space_right(stripped, expr_end + 1)
            if stripped.startswith(("==", "!=", "<", ">"), after):
                index = expr_end + 1
                continue
            if _top_level_numeric_bitwise(expr):
                stripped = stripped[:expr_end + 1] + " != 0" + stripped[expr_end + 1:]
                index = expr_end + len(" != 0") + 1
            else:
                index = expr_end + 1
        fixed.append(stripped + ending)
    return "".join(fixed)

def fix_logical_null_comparisons(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        ending = line[len(stripped):]
        index = 0
        while index < len(stripped):
            match = re.search(r"(==|!=)\s*null\b", stripped[index:])
            if not match:
                break
            op_start = index + match.start()
            op = match.group(1)
            left_end = skip_space_left(stripped, op_start - 1)
            left_start = parse_atom_left(stripped, left_end)
            if left_start < 0:
                index = op_start + len(op)
                continue
            left = strip_wrapping_parens(stripped[left_start:left_end + 1])
            parts = split_top_level_operator(left, "||")
            if len(parts) < 2:
                index = op_start + len(op)
                continue
            last = parts[-1].strip()
            call = state.AS3_HELPER + ".toBool("
            if not last.startswith(call) or not last.endswith(")"):
                index = op_start + len(op)
                continue
            open_index = last.find("(")
            close_index = find_matching_right(last, open_index)
            if close_index != len(last) - 1:
                index = op_start + len(op)
                continue
            value = last[open_index + 1:close_index].strip()
            replacement = "(" + " || ".join([p.strip() for p in parts[:-1]] + [f"{value} {op} null"]) + ")"
            compare_end = index + match.end()
            stripped = stripped[:left_start] + replacement + stripped[compare_end:]
            index = left_start + len(replacement)
        fixed.append(stripped + ending)
    return "".join(fixed)

def convert_numeric_not_expressions(span: str) -> str:
    return re.sub(
        r"!\s*\(([^()\n]*(?:[%+\-*/]|(?<![&|])(?:&|\|)(?![&|]))[^()\n]*)\)",
        lambda m: f"!{state.AS3_HELPER}.toBool({m.group(1).strip()})",
        span,
    )

def _has_top_level_ternary(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "?" and depth == 0:
            return True
    return False

def convert_parenthesized_logical_values(span: str) -> str:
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
        parts = split_top_level_operator(inner, "||")
        if (len(parts) >= 2 and not _has_top_level_ternary(inner) and not is_condition_parenthesis(span, i)
                and not is_call_parenthesis(span, i) and not is_negated_parenthesis(span, i)):
            out.append(f"({logical_or_expression(parts)})")
        else:
            out.append("(")
            out.append(convert_parenthesized_logical_values(inner))
            out.append(")")
        i = close + 1
    return "".join(out)

def is_negated_parenthesis(span: str, open_index: int) -> bool:
    previous = skip_space_left(span, open_index - 1)
    return previous >= 0 and span[previous] == "!"

def convert_typed_var_initializers(span: str) -> str:
    def wrap(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = match.group("type")
        expr = convert_coercion_logical_or(match.group("expr").strip())
        if "function" in expr:
            return match.group(0)
        helper = {
            "Int": "toInt",
            "UInt": "toUInt",
            "Float": "toFloat",
            "Bool": "toBool",
        }.get(type_name)
        if helper is None or expr.startswith(f"{state.AS3_HELPER}.{helper}("):
            return match.group(0)
        if type_name == "Bool" and (
            expr in {"true", "false"}
            or re.search(r"(?:==|!=|<=|>=|<|>)", expr)
            or "&&" in expr
            or "||" in expr
            or expr.startswith("!")
            or ".test(" in expr
        ):
            return match.group(0)
        if type_name == "Float":
            if f"{state.AS3_HELPER}.logicalOr(" not in expr:
                return match.group(0)
        elif type_name in {"Int", "UInt"}:
            simple_numeric = re.fullmatch(r"-?\d+", expr) or re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", expr)
            needs_numeric_coercion = (
                "/" in expr
                or "?" in expr
                or (not simple_numeric and re.search(r"[+\-*%]", expr))
                or f"{state.AS3_HELPER}.index(" in expr
                or f"{state.AS3_HELPER}.logicalOr(" in expr
                or f"{state.AS3_HELPER}.mathMin(" in expr
                or f"{state.AS3_HELPER}.mathMax(" in expr
                or f"{state.AS3_HELPER}.mathMin2(" in expr
                or f"{state.AS3_HELPER}.mathMax2(" in expr
                or (re.search(r"[+\-*%]", expr) and "." in expr)
                or (type_name == "UInt" and re.fullmatch(r"\d+", expr) and int(expr) > 2147483647)
            )
            if not needs_numeric_coercion:
                return match.group(0)
        return f"var {name}:{type_name} = {state.AS3_HELPER}.{helper}({expr});"

    return re.sub(
        r"\bvar\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>Int|UInt|Float|Bool)\s*=\s*(?P<expr>[^;\n]+);",
        wrap,
        span,
    )

def convert_reference_typed_initializers(span: str) -> str:
    cast_types = state.AS3_CAST_CALL_TYPES | {"BitmapData", "LoaderInfo"}

    def wrap(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = match.group("type")
        expr = match.group("expr").strip()
        if (
            expr == "null"
            or expr.startswith("new ")
            or expr.startswith("cast ")
            or expr.startswith("cast(")
            or expr.startswith(f"{state.AS3_HELPER}.asType(")
            or not should_cast_reference_type(type_name, cast_types)
        ):
            return match.group(0)
        if "?" in expr and ":" in expr:
            if reference_typed_ternary_has_matching_call_arms(expr):
                return match.group(0)
            expr = f"({expr})"
        return f"var {name}:{type_name} = cast({expr});"

    span = re.sub(
        r"\bvar\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>(?:[A-Z][A-Za-z_0-9]*|class_\d+))\s*=\s*(?P<expr>[^;\n]+);",
        wrap,
        span,
    )
    span = convert_reference_typed_assignments_scoped(span, cast_types)
    return convert_class_typed_assignments(span)

def reference_typed_ternary_has_matching_call_arms(expr: str) -> bool:
    question = split_top_level_operator(expr, "?")
    if len(question) != 2:
        return False
    arms = split_top_level_operator(question[1], ":")
    if len(arms) != 2:
        return False
    left, right = (ternary_arm_callee(arm.strip()) for arm in arms)
    return left is not None and left == right

def ternary_arm_callee(expr: str) -> str | None:
    open_index = expr.find("(")
    if open_index < 0:
        return None
    close_index = find_matching_right(expr, open_index)
    if close_index != len(expr) - 1:
        return None
    callee = expr[:open_index].strip()
    return callee if re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", callee) else None

def convert_reference_typed_assignments_scoped(span: str, cast_types: set[str]) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfunction\s+[A-Za-z_]\w*\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return "".join(out)
        start = i + match.start()
        body_open = span.find("{", start)
        if body_open < 0:
            out.append(span[i:])
            return "".join(out)
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue
        body = span[body_open + 1:body_close]
        out.append(span[i:body_open + 1])
        out.append(convert_reference_typed_assignments_in_body(body, cast_types))
        out.append("}")
        i = body_close + 1

def convert_reference_typed_assignments_in_body(body: str, cast_types: set[str]) -> str:
    types = {
        match.group("name"): match.group("type")
        for match in re.finditer(
            r"\bvar\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>(?:[A-Z][A-Za-z_0-9]*|class_\d+))\b",
            body,
        )
        if should_cast_reference_type(match.group("type"), cast_types)
    }
    if not types:
        return body

    def repl(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = types.get(name)
        expr = match.group("expr").strip()
        if (
            type_name is None
            or expr == "null"
            or expr.startswith("new ")
            or expr.startswith("cast ")
            or expr.startswith("cast(")
            or expr.startswith(f"{state.AS3_HELPER}.asType(")
        ):
            return match.group(0)
        return f"{match.group('indent')}{name} = cast({expr});"

    return re.sub(
        r"(?P<indent>^[ \t]*)(?P<name>[A-Za-z_]\w*)\s*=\s*(?P<expr>[^;\n]+);",
        repl,
        body,
        flags=re.MULTILINE,
    )

def convert_class_typed_assignments(span: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfunction\s+[A-Za-z_]\w*\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return "".join(out)
        start = i + match.start()
        body_open = span.find("{", start)
        if body_open < 0:
            out.append(span[i:])
            return "".join(out)
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:body_open + 1])
            i = body_open + 1
            continue
        body = span[body_open + 1:body_close]
        out.append(span[i:body_open + 1])
        out.append(convert_class_typed_assignments_in_body(body))
        out.append("}")
        i = body_close + 1

def convert_class_typed_assignments_in_body(body: str) -> str:
    types = {
        match.group("name"): match.group("type")
        for match in re.finditer(
            r"\bvar\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>(?:Class|class)_\d+"
            + "".join(f"|{re.escape(name)}" for name in state.DEOBFUSCATED_CLASSES.split()) + r")\b",
            body,
        )
    }
    if not types:
        return body

    def repl(match: re.Match[str]) -> str:
        name = match.group("name")
        expr = match.group("expr").strip()
        type_name = types.get(name)
        if (type_name is None or expr == "null" or expr.startswith("cast ") or expr.startswith("cast(")
                or expr.startswith(f"{state.AS3_HELPER}.asType(")):
            return match.group(0)
        return f"{match.group('indent')}{name} = cast({expr});"

    return re.sub(
        r"(?P<indent>^[ \t]*)(?P<name>[A-Za-z_]\w*)\s*=\s*(?P<expr>[^;\n]+);",
        repl,
        body,
        flags=re.MULTILINE,
    )

def should_cast_reference_type(type_name: str, cast_types: set[str]) -> bool:
    return (
        type_name in cast_types
        or type_name in {"IMap", "IntMap", "StringMap"}
        or type_name.startswith("Class_")
        or type_name.startswith("class_")
        or type_name in state.ALIASED_CLASSES.split()
        or type_name.endswith("Event")
        or type_name.endswith("Type")
        or type_name.endswith("Data")
        or type_name.endswith("Object")
        or type_name.endswith("Sprite")
        or type_name.endswith("Screen")
    )

def convert_reference_typed_assignment(span: str, match: re.Match[str], cast_types: set[str]) -> str:
    name = match.group("name")
    type_match = re.search(rf"\bvar\s+{re.escape(name)}\s*:\s*((?:[A-Z][A-Za-z_0-9]*|class_\d+))\b", span[:match.start()])
    if not type_match:
        return match.group(0)
    type_name = type_match.group(1)
    expr = match.group("expr").strip()
    if (
        not should_cast_reference_type(type_name, cast_types)
        or expr == "null"
        or expr.startswith("new ")
        or expr.startswith("cast ")
        or expr.startswith("cast(")
        or expr.startswith(f"{state.AS3_HELPER}.asType(")
    ):
        return match.group(0)
    return f"{match.group('indent')}{name} = cast({expr});"

def convert_default_logical_or_calls(span: str) -> str:
    callees = ("Std.string", state.STRING_ARG_CALL, f"{state.AS3_HELPER}.toInt", f"{state.AS3_HELPER}.toUInt", f"{state.AS3_HELPER}.toFloat", f"{state.AS3_HELPER}.values")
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
        inner = span[open_index + 1:close_index]
        parts = split_top_level_operator(inner, "||")
        out.append(span[i:start])
        if len(parts) == 2:
            out.append(f"{callee}({state.AS3_HELPER}.logicalOr({parts[0].strip()}, {parts[1].strip()}))")
        else:
            out.append(f"{callee}({convert_default_logical_or_calls(inner)})")
        i = close_index + 1
    return "".join(out)

def convert_call_argument_logical_or(span: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(span):
        open_index = span.find("(", i)
        if open_index < 0:
            out.append(span[i:])
            return "".join(out)
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:open_index + 1])
            i = open_index + 1
            continue
        name_end = skip_space_left(span, open_index - 1) + 1
        name_start = name_end - 1
        while name_start >= 0 and (is_identifier_char(span[name_start]) or span[name_start] == "."):
            name_start -= 1
        callee = span[name_start + 1:name_end]
        if callee in {"if", "while", "switch", "for", "catch", "function"}:
            out.append(span[i:close_index + 1])
            i = close_index + 1
            continue
        args = span[open_index + 1:close_index]
        parts = split_top_level_commas(args)
        converted: list[str] = []
        changed = False
        for part in parts:
            stripped = part.strip()
            or_parts = split_top_level_operator(stripped, "||")
            if len(or_parts) > 1 and not any(is_boolean_value_expression(piece) for piece in or_parts):
                converted.append(logical_or_value(stripped))
                changed = True
            else:
                converted.append(part)
        out.append(span[i:open_index + 1])
        out.append(",".join(converted) if changed else args)
        out.append(")")
        i = close_index + 1
    return "".join(out)

def convert_known_argument_coercions(span: str) -> str:
    span = re.sub(
        r"(?<!function )(?P<prefix>\.?)method_4897\s*\(([^,\n]+),\s*([^,\n]+),\s*([^)]+)\)",
        lambda m: f"{m.group('prefix')}method_4897({m.group(2).strip()}, {state.AS3_HELPER}.toInt({m.group(3).strip()}), {m.group(4).strip()})",
        span,
    )
    span = convert_method_4623_args(span)
    span = convert_single_string_arg_methods(span)
    span = convert_class_714_string_args(span)
    span = convert_display_object_args(span)
    span = re.sub(
        r"\.method_1467\s*\(([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\)",
        lambda m: f".method_1467({string_arg(m.group(1))})",
        span,
    )
    game_class = r"(?:Class|class)_\d+" + "".join(f"|{re.escape(name)}" for name in state.ALIASED_CLASSES.split())
    span = re.sub(rf"\bType\.allEnums\s*\(\s*({game_class})\s*\)", r"Type.allEnums(untyped \1)", span)
    span = re.sub(rf"\bType\.createEnum\s*\(\s*({game_class})\s*,", r"Type.createEnum(untyped \1,", span)
    span = re.sub(rf"\bType\.createEnumIndex\s*\(\s*({game_class})\s*,", r"Type.createEnumIndex(untyped \1,", span)
    span = convert_named_call_args(span, "Type.enumConstructor", {0: cast_arg})
    span = convert_string_returns(span)
    span = convert_string_typed_initializers(span)
    return span

def cast_arg(value: str) -> str:
    value = value.strip()
    return value if value.startswith("cast ") else f"cast {value}"

def string_arg(value: str) -> str:
    value = value.strip()
    if value == "null" or value.startswith(('"', "'", "Std.string(", f"{state.STRING_ARG_CALL}(")):
        return value
    if re.fullmatch(r"__AS3_NONCODE_\d+__", value):
        return value
    parts = split_top_level_operator(value, "||")
    if len(parts) > 1:
        value = logical_or_expression(parts)
    elif is_string_led_concatenation(value):
        return value
    elif is_declared_string_expression(value):
        return value
    return f"{state.STRING_ARG_CALL}({value})" if state.STRING_ARG_MACRO else f"Std.string({value})"

DECLARED_STRING_ARGUMENTS = True

_CHAIN_LINK_RE = re.compile(r"\s*(?:\.\s*([A-Za-z_]\w*)|(\()|(\[))")

def is_declared_string_expression(value: str) -> bool:
    if not DECLARED_STRING_ARGUMENTS:
        return False
    table = load_element_types() or {}
    match = re.match(r"[A-Za-z_]\w*", value)
    if not match:
        return False
    last, last_call, i = match.group(0), False, match.end()
    while i < len(value):
        link = _CHAIN_LINK_RE.match(value, i)
        if not link:
            return False
        if link.group(1):
            last, last_call, i = link.group(1), False, link.end()
            continue
        close_index = find_matching_right(value, link.end() - 1)
        if close_index < 0:
            return False
        if link.group(2):
            last = last if not last_call else ""
            last_call = True
        else:
            last, last_call = "", False
        i = close_index + 1
    if last_call:
        return last in set(table.get("string_methods") or ())
    return bool(last) and not last.startswith(("_loc", "param")) and last in set(table.get("strings") or ())

def convert_single_string_arg_methods(span: str) -> str:
    for method in ("method_823", "method_1467", "method_4016", "method_6032"):
        span = convert_named_call_args(span, "." + method, {0: string_arg})
    return span

def convert_class_714_string_args(span: str) -> str:
    for method in ("Class_714.method_9120", "Class_714.method_8170", "class_714.method_9120", "class_714.method_8170"):
        span = convert_named_call_args(span, method, {1: string_arg})
    return span

def convert_named_call_args(span: str, callee: str, converters: dict[int, object]) -> str:
    out: list[str] = []
    i = 0
    needle = callee + "("
    while True:
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(callee)
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:start + len(needle)])
            i = start + len(needle)
            continue
        args = split_top_level_commas(span[open_index + 1:close_index])
        changed = False
        next_args: list[str] = []
        for index, arg in enumerate(args):
            converter = converters.get(index)
            if converter is None:
                next_args.append(arg)
                continue
            converted = converter(arg.strip())
            next_args.append(converted)
            changed = changed or converted != arg
        out.append(span[i:open_index + 1])
        out.append(",".join(next_args) if changed else span[open_index + 1:close_index])
        out.append(")")
        i = close_index + 1

def convert_display_object_args(span: str) -> str:
    for method in ("Class_16.method_3885", "class_16.method_3885"):
        span = convert_named_call_args(span, method, {2: cast_arg})
    for method in (".method_3079", ".method_1104"):
        span = convert_named_call_args(span, method, {0: cast_arg})
    span = convert_named_call_args(span, "UiKit.text", {1: string_arg})
    return span

def convert_method_4623_args(span: str) -> str:
    out: list[str] = []
    i = 0
    needle = ".method_4623("
    while True:
        start = span.find(needle, i)
        if start < 0:
            out.append(span[i:])
            return "".join(out)
        open_index = start + len(".method_4623")
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            out.append(span[i:start + len(needle)])
            i = start + len(needle)
            continue
        args = split_top_level_commas(span[open_index + 1:close_index])
        out.append(span[i:start])
        if len(args) == 3:
            out.append(f".method_4623({string_arg(args[0])}, {string_arg(args[1])}, {string_arg(args[2])})")
        else:
            out.append(span[start:close_index + 1])
        i = close_index + 1

def convert_string_returns(span: str) -> str:
    out: list[str] = []
    i = 0
    visible_types = collect_visible_value_types(span)
    pattern = re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\([^)]*\)\s*:\s*String\s*\{")
    while True:
        match = pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        body_open = span.find("{", match.start())
        body_close = find_matching_right(span, body_open)
        if body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = span[body_open + 1:body_close]
        params_open = span.find("(", match.start())
        params_close = find_matching_right(span, params_open)
        types = {
            **visible_types,
            **function_value_types(span[params_open + 1:params_close], body),
        }

        def string_return(return_match: re.Match[str]) -> str:
            value = return_match.group(1)
            local = value.removeprefix("this.")
            if types.get(local) == "String":
                return return_match.group(0)
            return f"return {state.AS3_HELPER}.coerceString({value});"

        body = re.sub(
            r"\breturn\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*;",
            string_return,
            body,
        )
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def convert_string_typed_initializers(span: str) -> str:
    def initializer(match: re.Match[str]) -> str:
        value = match.group(2).strip()
        if value.startswith(('"', "'", "Std.string(", f"{state.STRING_ARG_CALL}(", "null")):
            return match.group(0)
        if re.fullmatch(rf"{re.escape(state.AS3_HELPER)}\.asType\(.*?,\s*String\)", value):
            return match.group(0)
        return f"var {match.group(1)}:String = {state.AS3_HELPER}.coerceString({value});"

    return re.sub(
        r"\bvar\s+([A-Za-z_]\w*)\s*:\s*String\s*=\s*([^;\n]+);",
        initializer,
        span,
    )

def convert_function_scoped_typed_assignments(span: str) -> str:
    out: list[str] = []
    i = 0
    visible_types = collect_visible_value_types(span)
    while True:
        match = re.search(r"\bfunction\s+[A-Za-z_]\w*\s*\(", span[i:])
        if not match:
            out.append(span[i:])
            return "".join(out)
        start = i + match.start()
        paren = span.find("(", start)
        close_paren = find_matching_right(span, paren)
        if close_paren < 0:
            out.append(span[i:start + len("function")])
            i = start + len("function")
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

        header = span[start:body_open + 1]
        body = span[body_open + 1:body_close]
        types = {**visible_types, **function_value_types(span[paren + 1:close_paren], body)}
        out.append(span[i:body_open + 1])
        out.append(apply_function_typed_assignments(body, types, visible_types))
        out.append("}")
        i = body_close + 1

def statically_boolean_expression(expr: str, types: dict[str, str],
                                  bool_methods: set[str]) -> bool:
    expr = strip_wrapping_parens(expr)
    if expr in {"true", "false"} or expr.startswith("!"):
        return True
    if re.fullmatch(rf"{re.escape(state.AS3_HELPER)}\.(?:toBool|isType|hasKey)\(.*\)", expr):
        return True
    simple = expr.removeprefix("this.")
    if re.fullmatch(r"[A-Za-z_]\w*", simple):
        return types.get(simple) == "Bool"
    call = re.fullmatch(r"(?:this\.)?([A-Za-z_]\w*)\s*\(.*\)", expr)
    if call and call.group(1) in bool_methods:
        return True
    for operator in ("||", "&&"):
        parts = split_top_level_operator(expr, operator)
        if len(parts) > 1:
            return all(statically_boolean_expression(part, types, bool_methods) for part in parts)
    for operator in ("==", "!=", "<=", ">=", "<", ">"):
        if len(split_top_level_operator(expr, operator)) > 1:
            return True
    return False

def remove_boolean_branch_helpers_from_body(body: str, types: dict[str, str],
                                            bool_methods: set[str]) -> str:
    marker_prefix = "__AS3_BOOL_BRANCH_NONCODE_"
    body, protected = protect_noncode(body, marker_prefix)
    needle = state.AS3_HELPER + ".toBool("
    replacements: list[tuple[int, int, str]] = []
    i = 0
    while True:
        start = body.find(needle, i)
        if start < 0:
            break
        open_index = start + len(state.AS3_HELPER + ".toBool")
        close_index = find_matching_right(body, open_index)
        if close_index < 0:
            break
        end = close_index + 1
        after = skip_space_right(body, end)
        branch_context = is_inside_condition(body, start, end) or (
            after < len(body) and body[after] == "?"
        )
        expr = body[open_index + 1:close_index]
        if branch_context and statically_boolean_expression(expr, types, bool_methods):
            replacements.append((start, end, f"({expr})"))
        i = end
    for start, end, replacement in reversed(replacements):
        body = body[:start] + replacement + body[end:]
    return restore_noncode(body, protected, marker_prefix)

def remove_redundant_boolean_branch_helpers(span: str) -> str:
    visible_types = collect_visible_value_types(span)
    bool_methods = {
        match.group(1)
        for match in re.finditer(
            r"\bfunction\s+([A-Za-z_]\w*)\s*\([^)]*\)\s*:\s*Bool\b",
            span,
        )
    }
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
        body_close = find_matching_right(span, body_open) if body_open < len(span) else -1
        if body_close < 0:
            out.append(span[i:close_paren + 1])
            i = close_paren + 1
            continue
        body = span[body_open + 1:body_close]
        types = {**visible_types, **function_value_types(span[paren + 1:close_paren], body)}
        out.append(span[i:body_open + 1])
        out.append(remove_boolean_branch_helpers_from_body(body, types, bool_methods))
        out.append("}")
        i = body_close + 1

def collect_visible_value_types(span: str) -> dict[str, str]:
    types: dict[str, str] = {}
    function_spans = nested_function_spans(span)
    for match in re.finditer(
        r"^[ \t]*(?:public|private|protected|internal)?\s*(?:static\s+)?var\s+([A-Za-z_]\w*)\s*:\s*(Int|UInt|Float|Bool|String)\b",
        span,
        re.MULTILINE,
    ):
        if any(start <= match.start() < end for start, end in function_spans):
            continue
        types[match.group(1)] = match.group(2)
    return types

def function_value_types(params: str, body: str) -> dict[str, str]:
    types: dict[str, str] = {}
    for param in split_top_level_commas(params):
        match = re.match(r"\s*([A-Za-z_]\w*)\s*:\s*(Int|UInt|Float|Bool|String)\b", param)
        if match:
            types[match.group(1)] = match.group(2)
    for match in re.finditer(r"\bvar\s+([A-Za-z_]\w*)\s*:\s*(Int|UInt|Float|Bool|String)\b", body):
        types[match.group(1)] = match.group(2)
    return types

def typed_ternary_arm_matches(expr: str, type_name: str, types: dict[str, str]) -> bool:
    expr = strip_wrapping_parens(expr)
    question = split_top_level_operator(expr, "?")
    if len(question) == 2:
        arms = split_top_level_operator(question[1], ":")
        return len(arms) == 2 and all(typed_ternary_arm_matches(arm, type_name, types) for arm in arms)
    source = expr.removeprefix("this.")
    if re.fullmatch(r"[A-Za-z_]\w*", source) and types.get(source) == type_name:
        return True
    helper = {
        "Int": "toInt",
        "UInt": "toUInt",
        "Float": "toFloat",
        "Bool": "toBool",
        "String": "coerceString",
    }[type_name]
    if expr.startswith(f"{state.AS3_HELPER}.{helper}("):
        return True
    if type_name in {"Int", "UInt", "Float"} and re.fullmatch(r"\d+(?:\.\d+)?", expr):
        return True
    if type_name == "Bool" and expr in {"true", "false"}:
        return True
    return type_name == "String" and (expr.startswith(('"', "'")) or expr == "null")

def typed_field_ternary_can_cast(expr: str, type_name: str, types: dict[str, str]) -> bool:
    expr = strip_wrapping_parens(expr)
    question = split_top_level_operator(expr, "?")
    if len(question) != 2:
        return False
    arms = split_top_level_operator(question[1], ":")
    return len(arms) == 2 and all(typed_ternary_arm_matches(arm, type_name, types) for arm in arms)

LITERAL_TERNARY_FLOATS = True

def literal_ternary(expr: str) -> bool:
    if not LITERAL_TERNARY_FLOATS:
        return False
    expr = strip_wrapping_parens(expr)
    question = split_top_level_operator(expr, "?")
    if len(question) != 2 or question[0].count("(") != question[0].count(")"):
        return False
    arms = split_top_level_operator(question[1], ":")
    return len(arms) == 2 and all(
        literal_ternary(arm) or re.fullmatch(r"-?\d+(?:\.\d+)?", strip_wrapping_parens(arm).strip())
        for arm in arms)

def uint_literal_ternary(expr: str) -> bool:
    if not LITERAL_TERNARY_FLOATS:
        return False
    expr = strip_wrapping_parens(expr)
    question = split_top_level_operator(expr, "?")
    if len(question) != 2 or question[0].count("(") != question[0].count(")"):
        return False
    arms = [strip_wrapping_parens(arm).strip() for arm in split_top_level_operator(question[1], ":")]
    literal = [bool(re.fullmatch(r"\d+", arm)) for arm in arms]
    return (len(arms) == 2 and any(literal)
            and all(lit or (arm.startswith(f"{state.AS3_HELPER}.toUInt(")
                            and find_matching_right(arm, len(f"{state.AS3_HELPER}.toUInt")) == len(arm) - 1)
                    for arm, lit in zip(arms, literal)))

def _cut_inside_block(expr: str) -> bool:
    return expr.count("{") != expr.count("}") or expr.count("(") != expr.count(")")

def apply_function_typed_assignments(body: str, types: dict[str, str],
                                     field_types: dict[str, str] | None = None) -> str:
    if not types:
        return body
    field_types = field_types or {}
    protected_body, protected = protect_noncode(body)

    def compound(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = types.get(name)
        if type_name is None or _cut_inside_block(match.group("expr")):
            return match.group(0)
        op = match.group("op")
        expr = match.group("expr").strip()
        if type_name == "String" and op == "+=":
            return f"{match.group('indent')}{name} += {string_arg(expr)};"
        if type_name not in {"Int", "UInt", "Float"}:
            return match.group(0)
        if type_name == "Int" and op in {"+=", "-=", "*=", "|=", "&=", "^="} and re.fullmatch(r"-?\d+", expr):
            return match.group(0)
        helper = {"Int": "toInt", "UInt": "toUInt", "Float": "toFloat"}[type_name]
        if op in {"|=", "&=", "^="}:
            right = f"{state.AS3_HELPER}.toUInt({expr})" if type_name == "UInt" and is_large_integer_literal(expr) else f"({expr})"
            value = f"{name} {op[0]} {right}"
        else:
            value = f"{state.AS3_HELPER}.numeric('{op[0]}', {name}, {expr})"
        return f"{match.group('indent')}{name} = {state.AS3_HELPER}.{helper}({value});"

    def assign(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = types.get(name)
        if type_name is None or _cut_inside_block(match.group("expr")):
            return match.group(0)
        expr = match.group("expr").strip()
        if (field_types.get(name) == type_name
                and typed_field_ternary_can_cast(expr, type_name, types)):
            if type_name == "UInt" and uint_literal_ternary(expr):
                return match.group(0)
            return f"{match.group('indent')}{name} = cast ({expr});"
        if expr.startswith((f"{state.AS3_HELPER}.to", "Std.string(", f"{state.STRING_ARG_CALL}(", "cast ", "new ")):
            return match.group(0)
        if type_name == "String":
            if expr.startswith(('"', "'", "null")):
                return match.group(0)
            source = expr.removeprefix("this.")
            if re.fullmatch(r"[A-Za-z_]\w*", source) and types.get(source) == "String":
                return match.group(0)
            string_call = re.fullmatch(
                r"(?P<receiver>(?:this\.)?[A-Za-z_]\w*)\."
                r"(?:toLowerCase|toUpperCase|substring|substr|slice|charAt|concat|replace|toString)\s*\(.*\)",
                expr,
            )
            if string_call:
                receiver = string_call.group("receiver").removeprefix("this.")
                if types.get(receiver) == "String":
                    return match.group(0)
            if re.fullmatch(rf"{re.escape(state.AS3_HELPER)}\.asType\(.*?,\s*String\)", expr):
                return match.group(0)
            return f"{match.group('indent')}{name} = {state.AS3_HELPER}.coerceString({expr});"
        if type_name == "Bool":
            if (
                expr in {"true", "false"}
                or expr.startswith("!")
                or re.search(r"(?:==|!=|<=|>=|<|>)", expr)
                or "&&" in expr
                or "||" in expr
            ):
                return match.group(0)
            return f"{match.group('indent')}{name} = {state.AS3_HELPER}.toBool({expr});"
        helper = {"Int": "toInt", "UInt": "toUInt", "Float": "toFloat"}[type_name]
        if re.fullmatch(r"-?\d+(?:\.\d+)?", expr) and type_name != "UInt":
            return match.group(0)
        if type_name == "Float" and literal_ternary(expr):
            return match.group(0)
        return f"{match.group('indent')}{name} = {state.AS3_HELPER}.{helper}({expr});"

    protected_body = re.sub(
        r"(?P<indent>^[ \t]*)(?P<name>[A-Za-z_]\w*)\s*(?P<op>\+=|-=|\*=|/=|%=|\|=|&=|\^=)\s*(?P<expr>[^;\n]+);",
        compound,
        protected_body,
        flags=re.MULTILINE,
    )
    protected_body = re.sub(
        r"(?P<indent>^[ \t]*)(?P<name>[A-Za-z_]\w*)\s*=(?!=)\s*(?P<expr>[^;\n]+);",
        assign,
        protected_body,
        flags=re.MULTILINE,
    )
    return restore_noncode(protected_body, protected)

TYPE_TESTED_DOWNCAST_RE = re.compile(
    r"(?P<head>=\s*)cast\(\((?P<cond>[^?;\n]*\b(?:Std\.isOfType|port\.runtime\.As3\.isType)\((?P<x>[\w.]+), (?P<c>[A-Za-z_][\w.]*)\)[^?;\n]*?) \? "
    r"(?P=x) : null\)\)(?P<tail>\s*;)")

def convert_type_tested_downcasts(span: str) -> str:
    def rewrite(m: re.Match[str]) -> str:
        cond = m.group("cond")
        if cond.count("(") != cond.count(")"):
            return m.group(0)
        return f"{m.group('head')}{cond} ? (cast {m.group('x')} : {m.group('c')}) : null{m.group('tail')}"

    if not TYPE_TESTED_DOWNCASTS:
        return span
    return convert_typed_null_conditionals(TYPE_TESTED_DOWNCAST_RE.sub(rewrite, span))

TYPED_RETURN_HEAD_RE = re.compile(r"\bfunction\s+\w+\s*\([^)]*\)\s*:\s*(?P<type>[A-Z][\w.]*)\s*\{")

LOCAL_RETURN_RE = re.compile(r"(?P<head>\breturn\s+)(?P<x>_loc\d+_(?:\.\w+)*)(?P<tail>\s*;)")

def convert_type_tested_returns(span: str) -> str:
    out: list[str] = []
    i = 0
    for head in TYPED_RETURN_HEAD_RE.finditer(span):
        if head.start() < i:
            continue
        open_brace = head.end() - 1
        close = find_matching_right(span, open_brace)
        if close < 0:
            continue
        returned = head.group("type")
        body = span[open_brace:close]

        def rewrite(m: re.Match[str]) -> str:
            name = m.group("x")
            if "." not in name:
                declared = re.search(rf"\bvar\s+{name}\s*:\s*([\w.]+)", body)
                if declared is None or declared.group(1) == returned:
                    return m.group(0)
            tests = [body.find(f"{fn}({name}, {returned})") for fn in ("Std.isOfType", f"{state.AS3_HELPER}.isType")]
            tested = min((t for t in tests if t >= 0), default=-1)
            if tested < 0 or tested > m.start():
                return m.group(0)
            return f"{m.group('head')}cast {name}{m.group('tail')}"

        out.append(span[i:open_brace])
        out.append(LOCAL_RETURN_RE.sub(rewrite, body))
        i = close
    out.append(span[i:])
    return "".join(out)

TYPED_NULL_CONDITIONAL_RE = re.compile(r"\bvar\s+(?P<name>_loc\d+_)\s*:\s*(?P<type>[A-Z][\w.]*)\s*=\s*cast\(\(")

def convert_typed_null_conditionals(span: str) -> str:
    out: list[str] = []
    i = 0
    for match in TYPED_NULL_CONDITIONAL_RE.finditer(span):
        if match.start() < i:
            continue
        outer = match.end() - 2
        close = find_matching_right(span, outer)
        if close < 0 or span[close - 1] != ")" or span[close + 1:close + 2] != ";":
            continue
        inner = span[outer + 2:close - 1]
        if find_matching_right(span, outer + 1) != close - 1:
            continue
        parts = split_top_level_conditional(inner)
        if not parts or parts[2].strip() != "null" or "\n" in inner:
            continue
        cond, value = parts[0].rstrip(), parts[1].strip()
        out.append(span[i:match.start()])
        out.append(f"var {match.group('name')}:{match.group('type')} = {cond} ? "
                   f"(cast {value} : {match.group('type')}) : null")
        i = close + 1
    out.append(span[i:])
    return "".join(out)

TYPE_TESTED_DOWNCASTS = True

MINED_STRING_LOCALS = True

MINED_STRING_LOCAL_SKIPS: set[tuple[str, str, str]] = {
    ("CostumeType", "method_5047", "_loc14_"),
}

def convert_pseudo_string_local_assignments(span: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(")
    marker = re.compile(
        rf"\bvar\s+([A-Za-z_]\w*)\s*:\s*Dynamic\s*=\s*{re.escape(state.AS3_HELPER)}\.asType\(null,\s*String\)\s*;"
    )
    string_locals = ((load_element_types() or {}).get("string_locals") or {}) if MINED_STRING_LOCALS else {}
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    if class_name and class_name.startswith("Class_"):
        class_name = "class_" + class_name[6:]
    while True:
        match = pattern.search(span, i)
        if not match:
            out.append(span[i:])
            return "".join(out)
        body_open = span.find("{", match.end())
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = span[body_open + 1:body_close]
        names = {found.group(1) for found in marker.finditer(body)}
        proved = {f"_loc{register}_" for register in string_locals.get(f"{class_name}/{match.group(1)}", ())}
        proved -= {local for cls, method, local in MINED_STRING_LOCAL_SKIPS if (cls, method) == (class_name, match.group(1))}
        if proved & names:
            body = marker.sub(lambda found: f"var {found.group(1)}:String = null;"
                              if found.group(1) in proved else found.group(0), body)
        protected, strings = protect_noncode(body)
        for name in names:
            assign = re.compile(
                rf"(?P<indent>^[ \t]*){re.escape(name)}\s*=(?!=)\s*(?P<expr>[^;\n]+);",
                re.MULTILINE,
            )
            protected = assign.sub(
                lambda found: found.group(0)
                if found.group("expr").strip().startswith(f"{state.AS3_HELPER}.coerceString(")
                else f"{found.group('indent')}{name} = {state.AS3_HELPER}.coerceString({found.group('expr').strip()});",
                protected,
            )
        out.append(span[i:body_open + 1])
        out.append(restore_noncode(protected, strings))
        out.append("}")
        i = body_close + 1

def is_large_integer_literal(expr: str) -> bool:
    return bool(re.fullmatch(r"\d+", expr.strip()) and int(expr.strip()) > 2147483647)

def convert_logical_boolean_assignments(span: str) -> str:
    def one(match: re.Match[str]) -> str:
        prefix = match.group("prefix")
        expr = match.group("expr").strip()
        if "&&" not in expr or "?" in expr:
            return match.group(0)
        parts = re.split(r"(\s*&&\s*)", expr)
        changed = False
        converted: list[str] = []
        for index, part in enumerate(parts):
            if (index % 2 == 1 or part.count("(") != part.count(")")
                    or not _single_comparison_operands(part.replace("&&", ""))):
                converted.append(part)
                continue
            next_part = truthy_value_for_boolean_logic(part)
            changed = changed or next_part != part
            converted.append(next_part)
        if not changed:
            return match.group(0)
        return f"{prefix}{''.join(converted)};"

    return re.sub(r"(?<![!<>=])(?P<prefix>=\s*)(?P<expr>[^;\n]*&&[^;\n]*);", one, span)

def _single_comparison_operands(text: str) -> bool:
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
        elif depth == 0 and text[i:i + 2] in ("||", "&&"):
            return False
    return True

def convert_comparison_chain_booleans(span: str) -> str:
    operand = r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\([^;\n]*?\)|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|-?\d+(?:\.\d+)?)"
    comparison = rf"{operand}\s*(?:[<>]=?|==|!=)\s*{operand}"

    def grouped(build):
        return lambda m: build(m) if _single_comparison_operands(m.group(0)) else m.group(0)

    span = re.sub(
        rf"({comparison})\s*!=\s*({comparison})",
        grouped(lambda m: f"({m.group(1).strip()}) != ({m.group(2).strip()})"),
        span,
    )
    span = re.sub(
        rf"({comparison})\s*==\s*({comparison})",
        grouped(lambda m: f"({m.group(1).strip()}) == ({m.group(2).strip()})"),
        span,
    )
    relational = rf"{operand}\s*(?:[<>]=?)\s*{operand}"
    span = re.sub(
        rf"({operand})\s*(==|!=)\s*({relational})",
        grouped(lambda m: f"{m.group(1).strip()} {m.group(2)} ({m.group(3).strip()})"),
        span,
    )
    span = re.sub(
        rf"({relational})\s*(==|!=)\s*({operand})",
        grouped(lambda m: f"({m.group(1).strip()}) {m.group(2)} {m.group(3).strip()}"),
        span,
    )
    span = re.sub(r"\(\s*(if|while)\s*\(", r"\1((", span)
    span = fix_ternary_comparison_grouping(span)
    span = fix_unmatched_logical_and_ternary_grouping(span)
    span = fix_logical_and_ternary_result_comparison(span)
    span = parenthesize_simple_chained_ternaries(span)
    return span

def parenthesize_simple_chained_ternaries(span: str) -> str:
    value = r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|port\.runtime\.As3\.index\([^;\n]+?\))"
    literal = r"(?:-?\d+|\"[^\"\n]*\"|'[^'\n]*')"
    pattern = re.compile(
        rf"(?P<left>{value})\s*(?P<op>==|!=)\s*(?P<a>{literal})\s*\?\s*(?P<ta>{literal})\s*:\s*"
        rf"(?P=left)\s*(?P=op)\s*(?P<b>{literal})\s*\?\s*(?P<tb>{literal})\s*:\s*"
        rf"(?P=left)\s*(?P=op)\s*(?P<c>{literal})\s*\?\s*(?P<tc>{literal})\s*:\s*(?P<tf>{literal})"
    )

    def repl(match: re.Match[str]) -> str:
        left = match.group("left")
        op = match.group("op")
        return (
            f"{left} {op} {match.group('a')} ? {match.group('ta')} : "
            f"({left} {op} {match.group('b')} ? {match.group('tb')} : "
            f"({left} {op} {match.group('c')} ? {match.group('tc')} : {match.group('tf')}))"
        )

    return pattern.sub(repl, span)

def _parens_balanced(text: str) -> bool:
    return text.count("(") <= text.count(")")

def _balanced_top_level_ternary(text: str) -> bool:
    if text.count("(") != text.count(")"):
        return False
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "?" and depth == 0:
            return True
    return False

def fix_ternary_comparison_grouping(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        if "?" in line and ":" in line:
            line = re.sub(r"(\?\s*[^:\n]+?\))\)\s*([!=]=)\s*([^:\n]+?)\s*:", r"\1 \2 \3 :", line)
            line = re.sub(
                r"((?<![=!<>+\-*/%|&^])=(?!=)\s*)\((?![^?\n]*\|\|[^?\n]*\)\s*&&)([^?\n]+?\?)",
                lambda m: m.group(0) if find_matching_right(line, m.end(1)) >= 0 else m.group(1) + m.group(2),
                line,
            )
            line = re.sub(
                r"((?<![=!<>+\-*/%|&^])=(?!=)\s*)"
                r"((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|-?\d+(?:\.\d+)?)\s*[<>]=?\s*"
                r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|-?\d+(?:\.\d+)?)\)\s*[!=]=\s*[^?\n]+?\?)",
                r"\1(\2",
                line,
            )
            line = re.sub(
                r"((?<![=!<>+\-*/%|&^])=(?!=)\s*)([^;\n]*\?[^;\n]*:[^;\n]*\))\s*(==|!=|<=|>=|<|>)(?!\s*0\b)",
                lambda m: f"{m.group(1)}({m.group(2)}) {m.group(3)}"
                if _parens_balanced(m.group(2)) and not _balanced_top_level_ternary(m.group(2)) else m.group(0),
                line,
            )
            line = re.sub(r"((?<![=!<>+\-*/%|&^])=(?!=)\s*)([^;\n]*\?[^;\n]*:[^;\n]*\))\s*\+",
                          lambda m: f"{m.group(1)}({m.group(2)}) +"
                          if _parens_balanced(m.group(2)) and not _balanced_top_level_ternary(m.group(2))
                          else m.group(0),
                          line)
            def stray_third(mm: re.Match, line: str = line) -> bool:
                start = line.rfind(";", 0, mm.start()) + 1
                opener = find_matching_left(line[start:mm.start() + 3], mm.start() + 2 - start)
                return opener <= 0 or not re.match(r"[\w\]]", line[start + opener - 1])

            line = re.sub(r"\)\)\)\s*(==|!=|<=|>=|<|>)",
                          lambda mm: f")) {mm.group(1)}" if stray_third(mm) else mm.group(0), line)
        fixed.append(line)
    return "".join(fixed)

def fix_unmatched_logical_and_ternary_grouping(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        if "&&" not in line or "?" not in line:
            fixed.append(line)
            continue
        question = line.find("?")
        search_end = question
        while True:
            match = list(re.finditer(r"&&\s*\(", line[:search_end]))
            if not match:
                break
            paren = match[-1].end() - 1
            close = find_matching_right(line, paren)
            if close >= 0:
                break
            line = line[:paren] + line[paren + 1:]
            question -= 1
            search_end = paren
        fixed.append(line)
    return "".join(fixed)

def fix_logical_and_ternary_result_comparison(span: str) -> str:
    fixed: list[str] = []
    for line in span.splitlines(keepends=True):
        if ("&&" not in line or "?" not in line or not re.search(r"\)\s*[!=]=", line)
                or paren_balance_outside_strings(line) >= 0):
            fixed.append(line)
            continue
        question = line.find("?")
        question_depth = paren_depth_at(line, question)
        and_match = list(re.finditer(r"&&\s*", line[:question]))
        if not and_match:
            fixed.append(line)
            continue
        start = and_match[-1].end()
        if start < len(line) and line[start] == "(":
            fixed.append(line)
            continue
        colon = find_token_at_depth(line, ":", question + 1, question_depth)
        if colon < 0:
            fixed.append(line)
            continue
        close = find_token_at_depth(line, ")", colon + 1, question_depth)
        if close < 0 or not re.match(r"\s*[!=]=", line[close + 1:]):
            fixed.append(line)
            continue
        fixed.append(line[:start] + "(" + line[start:])
    return "".join(fixed)

def paren_depth_at(text: str, position: int) -> int:
    depth = 0
    in_string: str | None = None
    i = 0
    while i < min(position, len(text)):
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
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        i += 1
    return depth

def find_token_at_depth(text: str, token: str, start: int, target_depth: int) -> int:
    depth = paren_depth_at(text, start)
    in_string: str | None = None
    i = start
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
            if token == ch and depth == target_depth:
                return i
            depth = max(0, depth - 1)
            i += 1
            continue
        elif depth == target_depth and text.startswith(token, i):
            return i
        i += 1
    return -1

def convert_flash_abstract_compatibility(span: str) -> str:
    literal = r"(?:\"[A-Za-z_]+\"|__AS3_NONCODE_\d+__)"
    span = re.sub(
        r"(:\s*UInt\s*=\s*)(\d{10,})",
        lambda m: f"{m.group(1)}cast {m.group(2)}",
        span,
    )
    span = re.sub(
        rf"\bnew\s+Bitmap\s*\(([^;\n]*?),\s*({literal})\s*,",
        lambda m: f"new Bitmap({m.group(1)}, cast {m.group(2)},",
        span,
    )
    span = re.sub(
        rf"\.align\s*=\s*({literal})",
        lambda m: f".align = cast {m.group(1)}",
        span,
    )
    span = re.sub(
        r"\.blendMode\s*=\s*([^;\n]+);",
        lambda m: f".blendMode = cast {m.group(1).strip()};",
        span,
    )
    span = re.sub(
        rf"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.blendMode\s*(!=|==)\s*({literal})",
        lambda m: f"Std.string({m.group(1)}.blendMode) {m.group(2)} {m.group(3)}",
        span,
    )
    span = re.sub(
        r"\.filters\s*=\s*([^;\n]+);",
        lambda m: f".filters = cast {m.group(1).strip()};",
        span,
    )
    span = re.sub(
        r"\b(new\s+(?:Class_84|class_84)\s*\([^;\n]*?,\s*)(Context3DTextureFormat\.[A-Z_]+)(\s*\))",
        lambda m: f"{m.group(1)}(cast {m.group(2)} : String){m.group(3)}",
        span,
    )
    span = re.sub(
        r"(\.Replace\s*\([^;\n]*?,\s*)(Context3DTextureFormat\.[A-Z_]+)(\s*\))",
        lambda m: f"{m.group(1)}(cast {m.group(2)} : String){m.group(3)}",
        span,
    )
    span = re.sub(
        r"(createRectangleTexture\s*\([^;\n]*?,\s*)([A-Za-z_]\w*)(\s*,\s*false\s*\))",
        lambda m: f"{m.group(1)}cast {m.group(2)}{m.group(3)}",
        span,
    )
    span = re.sub(
        r"\bnew\s+KeyboardEvent\s*\(((?:[^(),;\n]+,){5}\s*)([^,);\n]+)",
        lambda m: f"new KeyboardEvent({m.group(1)}cast {m.group(2).strip()}",
        span,
    )
    span = re.sub(
        r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.nativeWindow\b",
        lambda m: f"{state.AS3_HELPER}.nativeWindow({m.group(1)})",
        span,
    )
    span = re.sub(
        r"(==|!=)\s*(Context3DProfile\.[A-Z_]+)",
        lambda m: f"{m.group(1)} (cast {m.group(2)} : String)",
        span,
    )
    span = re.sub(
        r"(requestContext3D\s*\([^,\n]+,\s*)([^);\n]+)(\))",
        lambda m: f"{m.group(1)}cast {m.group(2).strip()}{m.group(3)}",
        span,
    )
    span = re.sub(
        r"=\s*(Context3DProfile\.[A-Z_]+)\s*;",
        lambda m: f"= (cast {m.group(1)} : String);",
        span,
    )
    return span

def truthy_value_for_boolean_logic(part: str) -> str:
    stripped = part.strip()
    if not stripped or stripped.startswith(state.AS3_HELPER + ".toBool("):
        return part
    if re.search(r"(?:==|!=|<=|>=|<|>)", stripped):
        return part
    if stripped in {"true", "false"}:
        return part
    if (
        stripped.startswith(state.AS3_HELPER + ".index(")
        or stripped.startswith(state.AS3_HELPER + ".logicalOr(")
        or re.search(r"(?<![&|])(?:&|\|)(?![&|])", stripped)
        or re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?:\([^()]*\))?", stripped)
    ):
        prefix = part[: len(part) - len(part.lstrip())]
        suffix = part[len(part.rstrip()):]
        return f"{prefix}{state.AS3_HELPER}.toBool({stripped}){suffix}"
    return part

def is_inside_condition(span: str, start: int, end: int) -> bool:
    i = start
    while True:
        open_index = span.rfind("(", 0, i)
        if open_index < 0:
            return False
        close_index = find_matching_right(span, open_index)
        if close_index >= end:
            word_end = skip_space_left(span, open_index - 1) + 1
            word_start = word_end - 1
            while word_start >= 0 and is_identifier_char(span[word_start]):
                word_start -= 1
            return span[word_start + 1:word_end] in {"if", "while"}
        i = open_index

def convert_ternary_truthiness(span: str) -> str:
    marker_prefix = "__AS3_TERNARY_NONCODE_"
    protected_span, protected = protect_noncode(span, marker_prefix)
    span = protected_span
    replacements: list[tuple[int, int, str]] = []
    for question in find_ternary_questions(span):
        start = find_ternary_condition_start(span, question)
        if start < 0:
            continue
        condition = span[start:question].strip()
        if not condition or (is_boolean_value_expression(condition) and "&&" not in condition and "||" not in condition):
            continue
        if re.search(r"[;{}]", condition):
            continue
        converted = convert_truthy_expression(condition)
        if converted != condition:
            prefix = span[start:question][: len(span[start:question]) - len(span[start:question].lstrip())]
            suffix = span[start:question][len(span[start:question].rstrip()):]
            replacements.append((start, question, f"{prefix}{converted}{suffix}"))
    for start, end, replacement in reversed(replacements):
        span = span[:start] + replacement + span[end:]
    span = re.sub(
        rf"((?:==|!=)\s*){re.escape(state.AS3_HELPER)}\.toBool\((['\"][^'\"]*['\"])\)",
        r"\1\2",
        span,
    )
    span = re.sub(
        rf"=\(=\s*{re.escape(state.AS3_HELPER)}\.toBool\((['\"][^'\"]*['\"])\)\s*\?",
        r"== \1 ?",
        span,
    )
    span = convert_ternary_branch_logical_or(span)
    span = re.sub(
        rf"=\(=\s*{re.escape(state.AS3_HELPER)}\.toBool\((['\"][^'\"]*['\"])\)\s*\?",
        r"== \1 ?",
        span,
    )
    return restore_noncode(span, protected, marker_prefix)

def find_ternary_questions(span: str) -> list[int]:
    questions: list[int] = []
    depth = 0
    i = 0
    while i < len(span):
        ch = span[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "?":
            questions.append(i)
        i += 1
    return questions

def find_ternary_condition_start(span: str, question: int) -> int:
    depth = 0
    i = question - 1
    while i >= 0:
        ch = span[i]
        if ch in ")]}":
            depth += 1
        elif ch in "([{":
            if depth == 0:
                return i + 1
            depth -= 1
        elif depth == 0 and ch == "=" and (
            (i > 0 and span[i - 1] in "!<>=") or (i + 1 < len(span) and span[i + 1] == "=")
        ):
            i -= 1
            continue
        elif depth == 0 and ch in "=,;:\n":
            return i + 1
        elif depth == 0 and span[max(0, i - 5):i + 1] == "return":
            before = i - 6
            after = i + 1
            if (before < 0 or not is_identifier_char(span[before])) and (after >= len(span) or not is_identifier_char(span[after])):
                return after
        i -= 1
    return 0

def convert_ternary_branch_logical_or(span: str) -> str:
    def repl(match: re.Match[str]) -> str:
        parts = split_top_level_operator(match.group("expr").strip(), "||")
        if len(parts) < 2:
            return match.group(0)
        return f"? {logical_or_expression(parts)} :"

    return re.sub(r"\?\s*(?P<expr>[^?:;\n]*\|\|[^:;\n]*)\s*:", repl, span)

def convert_truthy_conditions(span: str) -> str:
    keywords = ("if", "while")
    i = 0
    while i < len(span):
        next_match: re.Match[str] | None = None
        for keyword in keywords:
            match = re.search(rf"\b{keyword}\s*\(", span[i:])
            if match and (next_match is None or match.start() < next_match.start()):
                next_match = match
        if next_match is None:
            return span
        start = i + next_match.start()
        paren = span.find("(", start)
        close = find_matching_right(span, paren)
        if close < 0:
            i = paren + 1
            continue
        condition = span[paren + 1:close].strip()
        converted = convert_truthy_expression(condition)
        span = span[:paren + 1] + converted + span[close:]
        i = paren + 1 + len(converted)
    return span

def convert_truthy_expression(condition: str) -> str:
    condition = convert_logical_or_calls_in_boolean(condition)
    condition = re.sub(
        r"!\s*\(([^()\n]*(?<![&|])(?:&|\|)(?![&|])[^()\n]*)\)",
        rf"!{state.AS3_HELPER}.toBool(\1)",
        condition,
    )
    condition = re.sub(
        r"!\s*\(([^()\n]*(?:[%+\-*/]|\|\||&&)[^()\n]*)\)",
        rf"!{state.AS3_HELPER}.toBool(\1)",
        condition,
    )
    condition = re.sub(r"!\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\b(?!\s*[\w.(])", rf"!{state.AS3_HELPER}.toBool(\1)", condition)
    parts = re.split(r"(\s*(?:&&|\|\|)\s*)", condition)
    if len(parts) > 1:
        return "".join(convert_truthy_part(part) if index % 2 == 0 else part for index, part in enumerate(parts))
    return convert_truthy_part(condition)

def convert_logical_or_calls_in_boolean(condition: str) -> str:
    needle = state.AS3_HELPER + ".logicalOr("
    out: list[str] = []
    i = 0
    while i < len(condition):
        start = condition.find(needle, i)
        if start < 0:
            out.append(condition[i:])
            return "".join(out)
        open_index = start + len(state.AS3_HELPER + ".logicalOr")
        close_index = find_matching_right(condition, open_index)
        if close_index < 0:
            out.append(condition[i:start + len(needle)])
            i = start + len(needle)
            continue
        previous = skip_space_left(condition, start - 1)
        if previous >= 0 and condition[previous] in "=!<>+-*/%":
            out.append(condition[i:close_index + 1])
            i = close_index + 1
            continue
        before_previous = skip_space_left(condition, previous - 1) if previous >= 0 else -1
        if previous >= 0 and condition[previous] == "(" and before_previous >= 0 and condition[before_previous] in "=!<>+-*/%":
            out.append(condition[i:close_index + 1])
            i = close_index + 1
            continue
        after = skip_space_right(condition, close_index + 1)
        if condition.startswith(("==", "!="), after) or _value_argument_position(condition, start):
            out.append(condition[i:close_index + 1])
            i = close_index + 1
            continue
        args = split_top_level_commas(condition[open_index + 1:close_index])
        if len(args) != 2:
            out.append(condition[i:close_index + 1])
            i = close_index + 1
            continue
        left = boolean_condition_value(args[0])
        right = boolean_condition_value(args[1])
        out.append(condition[i:start])
        out.append(f"({left} || {right})")
        i = close_index + 1
    return "".join(out)

def _value_argument_position(condition: str, start: int) -> bool:
    depth = 0
    i = start - 1
    while i >= 0:
        ch = condition[i]
        if ch in ")]}":
            depth += 1
        elif ch in "([{":
            if depth == 0:
                if ch != "(":
                    return True
                before = skip_space_left(condition, i - 1)
                if before < 0 or not (is_identifier_char(condition[before]) or condition[before] in ")]"):
                    return False
                word = re.search(r"[\w.]*$", condition[:before + 1]).group(0)
                return not word.endswith(".toBool") and word not in {"if", "while", "return"}
            depth -= 1
        i -= 1
    return False

def boolean_condition_value(expr: str) -> str:
    expr = convert_logical_or_calls_in_boolean(expr.strip())
    if (
        not expr
        or expr.startswith(state.AS3_HELPER + ".toBool(")
        or expr.startswith("!")
        or expr in {"true", "false"}
        or "&&" in expr
        or "||" in expr
        or re.search(r"(?:==|!=|<=|>=|<|>)", expr)
    ):
        return expr
    return f"{state.AS3_HELPER}.toBool({expr})"

def convert_logical_operand_truthiness(span: str) -> str:
    pattern = re.compile(rf"(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*&&")

    def repl(match: re.Match[str]) -> str:
        token = match.group(1)
        if token in {"true", "false"}:
            return match.group(0)
        if token.startswith(state.AS3_HELPER + ".toBool"):
            return match.group(0)
        previous = skip_space_left(span, match.start(1) - 1)
        if previous >= 0 and span[previous] in "=!<>+-*/%":
            return match.group(0)
        return f"{state.AS3_HELPER}.toBool({token}) &&"

    return pattern.sub(repl, span)

def convert_truthy_part(part: str) -> str:
    stripped = part.strip()
    if not stripped or stripped.startswith(state.AS3_HELPER + ".toBool(") or stripped.startswith("!"):
        return part
    if re.search(r"(?:==|!=|<=|>=|<|>)", stripped):
        return part
    if re.search(r"\s[+\-*/%]\s", stripped):
        return part
    if stripped in {"true", "false"} or stripped.startswith(state.AS3_HELPER + ".hasKey("):
        return part
    if (
        stripped.startswith(state.AS3_HELPER + ".index(")
        or stripped.startswith(state.AS3_HELPER + ".logicalOr(")
        or re.search(r"(?<![&|])(?:&|\|)(?![&|])", stripped)
        or re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?:\([^()]*\))?", stripped)
    ):
        prefix = part[: len(part) - len(part.lstrip())]
        suffix = part[len(part.rstrip()):]
        return f"{prefix}{state.AS3_HELPER}.toBool({stripped}){suffix}"
    return part

def convert_xml_literals(span: str) -> str:
    def one(match: re.Match[str]) -> str:
        attrs: list[str] = []
        for attr in state.XML_ATTR_RE.finditer(match.group("attrs")):
            name = attr.group(1)
            value = attr.group(2) if attr.group(2) is not None else attr.group(3)
            attrs.append(f'"{name}", {value.strip()}')
        fields = ", ".join(attrs)
        return f'{state.AS3_HELPER}.xmlNode("{match.group("tag")}", ([{fields}] : Array<Dynamic>))'

    return state.XML_LITERAL_RE.sub(one, span)

XML_MEMBERS = {
    "addNamespace", "appendChild", "attribute", "attributes", "child", "childIndex", "children", "comments",
    "contains", "copy", "descendants", "elements", "hasComplexContent", "hasOwnProperty", "hasSimpleContent",
    "inScopeNamespaces", "insertChildAfter", "insertChildBefore", "length", "localName", "name", "namespace",
    "namespaceDeclarations", "nodeKind", "normalize", "parent", "prependChild", "processingInstructions",
    "propertyIsEnumerable", "removeNamespace", "replace", "setChildren", "setLocalName", "setName", "setNamespace",
    "text", "toJSON", "toString", "toXMLString", "valueOf",
}

XML_TYPED_DECL_RE = re.compile(
    r"(?:\bvar\s+(?P<var>[A-Za-z_]\w*)\s*:\s*XML\b(?!List)"
    r"|[(,]\s*(?P<param>[A-Za-z_]\w*)\s*:\s*XML\b(?!List)"
    r"|\bfor\s*\(\s*(?P<loop>[A-Za-z_]\w*)\s+in\s+\(.*:\s*Iterator<XML>\)\))")

def convert_e4x_typed_children(span: str) -> str:
    edits: list[tuple[int, int, str]] = []
    for decl in XML_TYPED_DECL_RE.finditer(span):
        name = decl.group("var") or decl.group("param") or decl.group("loop")
        if decl.group("param"):
            body = span.find("{", decl.end())
        else:
            body = decl.end()
        depth, start = 0, decl.start()
        while start > 0:
            start -= 1
            if span[start] == "}":
                depth += 1
            elif span[start] == "{":
                if depth == 0:
                    break
                depth -= 1
        end = find_matching_right(span, start) if span[start] == "{" else len(span)
        if decl.group("param") and body >= 0:
            end = find_matching_right(span, body)
        if body < 0 or end < 0:
            continue
        child = re.compile(rf"(?<![\w.]){re.escape(name)}\.(?P<child>[A-Za-z_]\w*)\b(?!\s*\()(?!\s*=[^=])")
        for use in child.finditer(span, body, end):
            if use.group("child") not in XML_MEMBERS:
                edits.append((use.start(), use.end(), f'{state.AS3_HELPER}.xmlChild({name}, "{use.group("child")}")'))
    for start, end, text in sorted(set(edits), reverse=True):
        span = span[:start] + text + span[end:]
    return span

def force_mixed_array_literals(span: str) -> str:
    placeholder = re.compile(r"\s*__AS3_NONCODE_\d+__\s*$")
    edits: list[tuple[int, int]] = []
    for at in [m.start() for m in re.finditer(r"\[", span)]:
        before = span[:at].rstrip()
        if re.search(r"[\w)\]]\s*$", span[:at]):
            continue
        close = find_matching_right(span, at)
        if close < 0:
            continue
        items = [x for x in split_top_level_commas(span[at + 1:close]) if x.strip()]
        if len(items) > 1 and all(x.strip().startswith("{") for x in items):
            edits.append((at, close))
            continue
        if not before.endswith(("(", ",", "[")):
            continue
        strings = [x for x in items if placeholder.match(x)]
        others = [x for x in items if not placeholder.match(x) and x.strip() != "null"
                  and re.fullmatch(r"-?\d+(?:\.\d+)?|[A-Za-z_][\w.]*", x.strip())]
        reads = [x for x in items if re.fullmatch(r"[A-Za-z_]\w*(?:\[[^\[\]]+\])+", x.strip())]
        typed = [x for x in items if x not in reads and x.strip() != "null"
                 and re.fullmatch(r"[A-Za-z_][\w.]*", x.strip())]
        if (strings and others) or (reads and typed):
            edits.append((at, close))
    edits = [e for e in edits if not any(o != e and e[0] < o[0] and o[1] < e[1] for o in edits)]
    for at, close in sorted(edits, reverse=True):
        span = f"{span[:at]}({span[at:close + 1]} : Array<Dynamic>){span[close + 1:]}"
    return span

def convert_layer_idioms(span: str) -> str:
    helper = state.AS3_HELPER
    i = 0
    while True:
        found = re.compile(r"\bMath\.(?P<which>max|min)\.apply\s*\(\s*null\s*,").search(span, i)
        if not found:
            break
        close = find_matching_right(span, span.find("(", found.start()))
        if close < 0:
            i = found.end()
            continue
        values = span[found.end():close].strip()
        replacement = f"{helper}.mathApply({'true' if found.group('which') == 'max' else 'false'}, {values})"
        span = span[:found.start()] + replacement + span[close + 1:]
        i = found.start() + len(replacement)
    span = re.sub(r"\bnew\s+Array\s*(?:<Dynamic>)?\s*\((?!\s*\))", f"{helper}.newArray(", span)
    span = re.sub(r"\b(describeType\s*\([^()\n]*\))\.factory\.(variable|accessor|method|constant)\b",
                  lambda m: f'{helper}.xmlChild({helper}.xmlChild({m.group(1)}, "factory"), "{m.group(2)}")', span)
    return span

def convert_wide_bitwise_literals(span: str) -> str:
    def repl(match: re.Match[str]) -> str:
        value = int(match.group("num"))
        if not 0x80000000 <= value <= 0xFFFFFFFF:
            return match.group(0)
        return match.group(0).replace(match.group("num"), f"0x{value:08X}")

    span = re.sub(r"(?<![\w.])(?P<num>\d{10})(?![\w.])(?=\s*(?:\^|\||&(?!&)|<<|>>))", repl, span)
    span = re.sub(r"(?:\^|(?<!\|)\|(?!\|)|(?<!&)&(?!&)|<<|>>>?)\s*(?P<num>\d{10})(?![\w.])", repl, span)
    uint_params: dict[str, set[int]] = {}
    for decl in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(([^()]*)\)", span):
        positions = {i for i, p in enumerate(split_top_level_commas(decl.group(2))) if re.search(r":\s*UInt\b", p)}
        if positions:
            uint_params[decl.group(1)] = positions
    for name, positions in uint_params.items():
        for call in reversed(list(re.finditer(rf"(?<![\w.]){re.escape(name)}\s*\(", span))):
            if span[max(0, call.start() - 9):call.start()].rstrip().endswith("function"):
                continue
            close = find_matching_right(span, call.end() - 1)
            if close < 0:
                continue
            args = split_top_level_commas(span[call.end():close])
            changed = False
            for i in positions:
                if i < len(args) and re.fullmatch(r"\s*\d{10}\s*", args[i]):
                    new = re.sub(r"(?P<num>\d{10})", repl, args[i])
                    changed |= new != args[i]
                    args[i] = new
            if changed:
                span = span[:call.end()] + ",".join(args) + span[close:]
    return span

def convert_mathmax_compound_position(span: str) -> str:
    return re.sub(
        r"(\.position\s*[+-]=\s*)(?P<rhs>[^;\n]*" + re.escape(state.AS3_HELPER) + r"\.math(?:Max|Min)2?\([^;\n]*);",
        lambda m: f"{m.group(1)}{state.AS3_HELPER}.toInt({m.group('rhs').strip()});",
        span,
    )

def convert_object_literal_index(span: str) -> str:
    i = 0
    while True:
        at = span.find("}[", i)
        if at < 0:
            return span
        i = at + 2
        depth, left = 0, at
        while left >= 0:
            depth += {"}": 1, "{": -1}.get(span[left], 0)
            if depth == 0:
                break
            left -= 1
        if left < 0:
            continue
        before = span[:left].rstrip()
        if not (before.endswith(("(", "?", ":", "=", ",")) or re.search(r"\breturn$", before)):
            continue
        close = find_matching_right(span, at + 1)
        if close < 0:
            continue
        literal, key = span[left:at + 1], span[at + 2:close]
        span = f"{span[:left]}{state.AS3_HELPER}.index({literal}, {key.strip()}){span[close + 1:]}"
        i = left

def convert_e4x_attributes(span: str) -> str:
    target = r"([A-Za-z_]\w*(?:\[[^\]\n]+?\]|\([^()\n]*\))?)"
    span = re.sub(
        target + r"\s*\.\s*@\s*\[\s*([^\]\n]+?)\s*\]\s*=(?!=)\s*([^;\n]+)",
        lambda m: f"{state.AS3_HELPER}.setXmlAttribute({m.group(1)}, {m.group(2).strip()}, {m.group(3).strip()})",
        span,
    )
    span = re.sub(
        target + r"\s*\.\s*@\s*([A-Za-z_]\w*)\s*=(?!=)\s*([^;\n]+)",
        lambda m: f'{state.AS3_HELPER}.setXmlAttribute({m.group(1)}, "{m.group(2)}", {m.group(3).strip()})',
        span,
    )
    span = re.sub(
        target + r"\s*\.\s*@\s*\[\s*([^\]\n]+?)\s*\]",
        lambda m: f"{state.AS3_HELPER}.xmlAttribute({m.group(1)}, {m.group(2).strip()})",
        span,
    )
    span = re.sub(
        target + r"\s*\.\s*@\s*([A-Za-z_]\w*)",
        lambda m: f'{state.AS3_HELPER}.xmlAttribute({m.group(1)}, "{m.group(2)}")',
        span,
    )
    span = re.sub(
        r"(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.\.(?!\.)([A-Za-z_]\w*)\b(?!\s*\()",
        lambda m: f'{state.AS3_HELPER}.xmlDescendants({m.group(1)}, "{m.group(2)}")',
        span,
    )
    span = re.sub(
        r"\b([A-Za-z_]\w*)\.(variable|accessor)\b",
        lambda m: f'{state.AS3_HELPER}.xmlChild({m.group(1)}, "{m.group(2)}")',
        span,
    )
    span = convert_e4x_typed_children(span)
    helper = re.escape(state.AS3_HELPER)
    span = re.sub(
        rf"({helper}\.xmlChild\([^()\n]*\))\s*\+\s*({helper}\.xmlChild\([^()\n]*\))",
        lambda m: f"{state.AS3_HELPER}.xmlConcat({m.group(1)}, {m.group(2)})",
        span,
    )
    return span

def convert_typeof_operators(span: str) -> str:
    i = 0
    while True:
        match = re.search(r"\btypeof\s+", span[i:])
        if not match:
            return span
        start = i + match.start()
        expr_start = i + match.end()
        expr_end = find_expression_end(span, expr_start)
        if expr_end <= expr_start:
            i = expr_start
            continue
        expression = span[expr_start:expr_end].strip()
        replacement = f"{state.AS3_HELPER}.typeOf({expression})"
        span = span[:start] + replacement + span[expr_end:]
        i = start + len(replacement)

def convert_reserved_property_access(span: str) -> str:
    part = r"[A-Za-z_]\w*(?:\[[^\[\]\n]+\])?"
    target = rf"(?<![\w.])({part}(?:\.(?!cast\b){part})*)"
    return re.sub(
        target + r"\s*\.\s*(cast)\b",
        lambda m: f'Reflect.field({m.group(1)}, "{m.group(2)}")',
        span,
    )

def convert_delete_operators(span: str) -> str:
    span = re.sub(
        r"\bdelete\s+([A-Za-z_]\w*)\s*\.\s*@\s*\[\s*([^\]\n]+?)\s*\]",
        lambda m: f"{state.AS3_HELPER}.deleteXmlAttribute({m.group(1)}, {m.group(2).strip()})",
        span,
    )
    span = re.sub(
        r"\bdelete\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\([^;\n]*?\))*)\s*\[\s*([^\]\n]+?)\s*\]",
        lambda m: f"{state.AS3_HELPER}.deleteField({m.group(1)}, {m.group(2).strip()})",
        span,
    )
    span = re.sub(
        r"\bdelete\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.([A-Za-z_]\w*)",
        lambda m: f'{state.AS3_HELPER}.deleteField({m.group(1)}, "{m.group(2)}")',
        span,
    )
    return span

def declare_temp_locals(text: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfunction\b", text[i:])
        if not match:
            out.append(text[i:])
            return "".join(out)
        start = i + match.start()
        body_open = text.find("{", start)
        if body_open < 0:
            out.append(text[i:])
            return "".join(out)
        body_close = find_matching_right(text, body_open)
        if body_close < 0:
            out.append(text[i:body_open + 1])
            i = body_open + 1
            continue
        body = text[body_open + 1:body_close]
        temps = sorted(
            set(re.findall(r"\b_temp_\d+\b", body)),
            key=lambda name: int(name.rsplit("_", 1)[1]),
        )
        missing = [name for name in temps if not re.search(rf"\bvar\s+{re.escape(name)}\b", body)]
        out.append(text[i:body_open + 1])
        if missing:
            indent = line_indent(text, body_open) + "   "
            declarations = "".join(f"\n{indent}var {name}:Dynamic = null;" for name in missing)
            out.append(declarations)
        out.append(body)
        out.append("}")
        i = body_close + 1

def hoist_block_scoped_vars(text: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        match = re.search(r"\bfunction\b", text[i:])
        if not match:
            out.append(text[i:])
            return "".join(out)
        start = i + match.start()
        body_open = text.find("{", start)
        if body_open < 0:
            out.append(text[i:])
            return "".join(out)
        body_close = find_matching_right(text, body_open)
        if body_close < 0:
            out.append(text[i:body_open + 1])
            i = body_open + 1
            continue
        out.append(text[i:body_open + 1])
        body = text[body_open + 1:body_close]
        converted = hoist_vars_in_function_body(body, line_indent(text, body_open) + "   ")
        out.append(converted)
        out.append("}")
        i = body_close + 1

def split_recursive_function_vars(text: str) -> str:
    def one(span: str) -> str:
        return re.sub(
            r"(?P<indent>^[ \t]*)var\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>[^=;\n]+?)\s*=\s*function\b",
            lambda m: f"{m.group('indent')}var {m.group('name')}:{m.group('type').strip()};\n{m.group('indent')}{m.group('name')} = function",
            span,
            flags=re.MULTILINE,
        )

    return transform_code(text, one)

def hoist_vars_in_function_body(body: str, indent: str) -> str:
    spans = nested_function_spans(body)
    declared: dict[str, str] = {}
    top_level_declared = {
        match.group("name")
        for match in re.finditer(
            r"(?P<indent>^[ \t]*)var\s+(?P<name>[A-Za-z_]\w*)\s*:\s*[^=;\n]+?(?:\s*=\s*[^;\n]+)?;",
            body,
            re.MULTILINE,
        )
        if brace_depth_at(body, match.start(), spans) == 0
    }
    replacements: list[tuple[int, int, str]] = []
    var_re = re.compile(
        r"(?P<indent>^[ \t]*)var\s+(?P<name>[A-Za-z_]\w*)\s*:\s*(?P<type>[^=;\n]+?)"
        r"(?:\s*=\s*(?P<expr>[^;\n]+))?;",
        re.MULTILINE,
    )
    for match in var_re.finditer(body):
        if any(start <= match.start() < end for start, end in spans):
            continue
        depth = brace_depth_at(body, match.start(), spans)
        name = match.group("name")
        block_end = containing_block_end(body, match.start(), spans)
        if (
            depth <= 0
            or name in declared
            or name in top_level_declared
            or block_end < 0
            or not _referenced_before_redeclaration(body[block_end + 1:], name)
        ):
            continue
        declared[name] = match.group("type").strip()
        expr = match.group("expr")
        replacement = "" if expr is None else f"{match.group('indent')}{name} = {expr.strip()};"
        replacements.append((match.start(), match.end(), replacement))
    if not declared:
        return body
    converted = body
    for start, end, replacement in sorted(replacements, reverse=True):
        converted = converted[:start] + replacement + converted[end:]
    declarations = "".join(f"\n{indent}var {name}:{type_name};" for name, type_name in declared.items())
    return declarations + converted

def _referenced_before_redeclaration(rest: str, name: str) -> bool:
    reference = re.search(rf"\b{re.escape(name)}\b", rest)
    if reference is None:
        return False
    scoped = state.SINK_HOISTED_LOCALS or (hoisting.RESCOPE_HOISTED_LOCALS and re.fullmatch(r"_loc\d+_", name))
    return not (scoped and re.search(r"\bvar\s+$", rest[:reference.start()]))

CATCH_DEFAULT_RETURNS = True

def _terminal_catch_close(body: str) -> int:
    stripped = body.rstrip()
    close = len(stripped) - 1
    if close < 0 or stripped[close] != "}":
        return -1
    open_brace = _enclosing_block(stripped, close)
    if open_brace < 0 or _enclosing_block(stripped, open_brace) >= 0:
        return -1
    head = stripped[:open_brace].rstrip()
    catch = re.search(r"\bcatch\s*\([^()\n]*\)$", head)
    if not catch:
        return -1
    try_close = len(head[:catch.start()].rstrip()) - 1
    if try_close < 0 or head[try_close] != "}":
        return -1
    try_open = _enclosing_block(stripped, try_close)
    if try_open < 0 or not re.search(r"(?:^|\n)[ \t]*try$", stripped[:try_open].rstrip()):
        return -1
    if needs_default_return(stripped[try_open + 1:try_close]) or not needs_default_return(
            stripped[open_brace + 1:close]):
        return -1
    return close

def add_missing_return_defaults(text: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(
        r"\bfunction\s+[A-Za-z_]\w*\s*\([^)]*\)\s*:\s*"
        r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?(?:<[^>{}\n]+>)?)\s*\{"
    )
    while True:
        match = pattern.search(text, i)
        if not match:
            out.append(text[i:])
            return "".join(out)
        body_open = text.find("{", match.start())
        body_close = find_matching_right(text, body_open)
        if body_open < 0 or body_close < 0:
            out.append(text[i:match.end()])
            i = match.end()
            continue
        return_type = match.group(1).strip()
        out.append(text[i:body_close])
        body = text[body_open + 1:body_close]
        if return_type != "Void" and needs_default_return(body):
            close_indent = line_indent(text, body_close)
            catch_close = _terminal_catch_close(body) if CATCH_DEFAULT_RETURNS else -1
            if catch_close >= 0:
                out[-1] = out[-1][:-len(body)]
                at = catch_close
                inner = line_indent(body, at)
                body = (body[:at].rstrip(" \t") + f"{inner}   return {default_return_for_type(return_type)};\n"
                        + f"{inner}" + body[at:])
                out.append(body)
            else:
                out.append(f"\n{close_indent}   return {default_return_for_type(return_type)};\n{close_indent}")
        out.append("}")
        i = body_close + 1

def convert_bare_returns_in_value_functions(text: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(
        r"\bfunction\s+[A-Za-z_]\w*\s*\([^)]*\)\s*:\s*"
        r"(?P<type>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?(?:<[^>{}\n]+>)?)\s*\{"
    )
    while True:
        match = pattern.search(text, i)
        if not match:
            out.append(text[i:])
            return "".join(out)
        body_open = text.find("{", match.start())
        body_close = find_matching_right(text, body_open)
        if body_open < 0 or body_close < 0:
            out.append(text[i:match.end()])
            i = match.end()
            continue
        return_type = match.group("type").strip()
        body = text[body_open + 1:body_close]
        if return_type != "Void":
            body = keep_terminal_switch_void_default(body, return_type)
            body = re.sub(r"(?<!untyped )\breturn\s*;", f"return {default_return_for_type(return_type)};", body)
        out.append(text[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def keep_terminal_switch_void_default(body: str, return_type: str) -> str:
    span, protected = protect_noncode(body)
    end = len(span.rstrip())
    if end == 0 or span[end - 1] != "}":
        return body
    close = end - 1
    depth = 0
    open_index = -1
    for k in range(close, -1, -1):
        if span[k] == "}":
            depth += 1
        elif span[k] == "{":
            depth -= 1
            if depth == 0:
                open_index = k
                break
    if open_index < 0:
        return body
    head = span[:open_index].rstrip()
    if not head.endswith(")"):
        return body
    paren = find_matching_left(span, len(head) - 1)
    if paren < 0 or not re.search(r"(?:^|[;{}\s])switch\s*$", span[:paren]):
        return body
    default = re.search(r"\bdefault\s*:\s*return\s*;\s*$", span[open_index + 1:close])
    if not default:
        return body
    default_at = open_index + 1 + default.start()
    indent = line_indent(span, re.search(r"switch\s*$", span[:paren]).start())
    tail = (
        f"\n{indent}#if flash untyped return; #else return {default_return_for_type(return_type)}; #end"
    )
    trailing = default.group(0)[len(default.group(0).rstrip()):]
    span = span[:default_at] + "default:" + trailing + "}" + tail + span[end:]
    return restore_noncode(span, protected)

def convert_void_return_nulls(text: str) -> str:
    out: list[str] = []
    i = 0
    pattern = re.compile(
        r"\bfunction(?:\s+[A-Za-z_]\w*)?\s*\([^)]*\)\s*:\s*Void\s*\{"
    )
    while True:
        match = pattern.search(text, i)
        if not match:
            out.append(text[i:])
            return "".join(out)
        body_open = text.find("{", match.start())
        body_close = find_matching_right(text, body_open)
        if body_open < 0 or body_close < 0:
            out.append(text[i:match.end()])
            i = match.end()
            continue
        body = text[body_open + 1:body_close]
        body = re.sub(r"\breturn\s+null\s*;", "return;", body)
        out.append(text[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def convert_is_guarded_returns(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group("name")
        type_name = match.group("type")
        indent = match.group("indent")
        return (
            f"if(port.runtime.As3.toBool(port.runtime.As3.isType({name}, {type_name})))\n"
            f"{indent}{{\n"
            f"{indent}   return port.runtime.As3.asType({name}, {type_name});\n"
            f"{indent}}}"
        )

    return re.sub(
        r"if\s*\(\s*port\.runtime\.As3\.toBool\s*\(\s*port\.runtime\.As3\.isType\((?P<name>[A-Za-z_]\w*),\s*(?P<type>[A-Za-z_]\w*)\)\s*\)\s*\)\s*"
        r"\{\s*\n"
        r"(?P<return_indent>[ \t]*)return\s+(?P=name)\s*;\s*\n"
        r"(?P<indent>[ \t]*)\}",
        repl,
        text,
    )

def needs_default_return(body: str) -> bool:
    stripped = re.sub(r"(?:\s|//[^\n]*(?:\n|$)|/\*.*?\*/)+$", "", body, flags=re.DOTALL)
    return not bool(re.search(r"(?:return|throw)(?:\s+[^;]*)?;(?:\s*#end)?\s*$", stripped))

def fill_bare_typed_returns(text: str) -> str:
    if "return;" not in text:
        return text
    bodies: list[tuple[int, int, str]] = []
    for header in re.finditer(r"\bfunction\b[^{;]*?\)\s*:\s*(?P<type>[A-Za-z_][\w.]*(?:<[^{;]*>)?)\s*\{", text):
        close = find_matching_right(text, header.end() - 1)
        if close > 0:
            bodies.append((header.end() - 1, close, header.group("type")))
    edits: list[tuple[int, str]] = []
    for ret in re.finditer(r"(?<!untyped )\breturn\s*;", text):
        owners = [b for b in bodies if b[0] < ret.start() < b[1]]
        if not owners:
            continue
        owner_type = min(owners, key=lambda b: b[1] - b[0])[2]
        untyped = [m for m in re.finditer(r"\bfunction\b[^{;:]*?\)\s*\{", text) if m.end() - 1 < ret.start()
                   and find_matching_right(text, m.end() - 1) > ret.start()
                   and m.end() - 1 > min(owners, key=lambda b: b[1] - b[0])[0]]
        if owner_type != "Void" and not untyped:
            edits.append((ret.start(), f"return {default_return_for_type(owner_type)};", ret.end()))
    for start, replacement, end in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text

def default_return_for_type(return_type: str) -> str:
    if return_type == "Bool":
        return "false"
    if return_type in {"Int", "UInt"}:
        return "0"
    if return_type == "Float":
        return "Math.NaN"
    return "null"

def containing_block_end(text: str, index: int, skip_spans: list[tuple[int, int]]) -> int:
    stack: list[int] = []
    i = 0
    span_index = 0
    while i < len(text) and i < index:
        if span_index < len(skip_spans) and i == skip_spans[span_index][0]:
            i = skip_spans[span_index][1]
            span_index += 1
            continue
        if text[i] == "{":
            stack.append(i)
        elif text[i] == "}" and stack:
            stack.pop()
        i += 1
    if not stack:
        return -1
    return find_matching_right(text, stack[-1])

def brace_depth_at(text: str, index: int, skip_spans: list[tuple[int, int]]) -> int:
    depth = 0
    i = 0
    span_index = 0
    while i < index:
        if span_index < len(skip_spans) and i == skip_spans[span_index][0]:
            i = skip_spans[span_index][1]
            span_index += 1
            continue
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        i += 1
    return depth

def collect_unsupported(text: str) -> Counter[str]:
    code = "".join(span if is_code else "" for is_code, span in split_code(text))
    code = re.sub(r"^\s*import\s+[^;\n]+\s+as\s+\w+\s*;\s*$", "", code, flags=re.MULTILINE)
    unsupported = Counter()
    checks = {
        "pseudo_ops": r"§§",
        "for_each": r"\bfor\s+each\b",
        "getter_setter": r"\bfunction\s+(?:get|set)\s+",
        "namespace": r"\bnamespace\b",
        "xml_literal": r"(?<![\w.])<[A-Za-z_][A-Za-z0-9_:-]*(?:\s|>|/>)",
        "as_operator": r"\s+as\s+",
        "is_operator": r"\s+is\s+",
        "delete_operator": r"\bdelete\s+",
        "regex_literal": state.REGEX_LITERAL_RE,
        "quoted_object_keys": state.QUOTED_OBJECT_KEY_RE,
        "e4x_attribute": r"\.\s*@",
        "typeof_operator": r"\btypeof\s+",
        "labeled_break": r"\b(?:break|continue)\s+loop\d+\s*;",
        "label": r"^\s*loop\d+:\s*$",
        "with_statement": r"\bwith\s*\(",
    }
    for name, pattern in checks.items():
        if isinstance(pattern, str):
            unsupported[name] += len(re.findall(pattern, code))
        else:
            unsupported[name] += len(pattern.findall(code))
    return +unsupported

def layer_int_params(root: Path) -> str:
    layer = root / "src" / "platform" / "as3"
    entries: list[str] = []
    if not layer.exists():
        return ""
    for path in sorted(layer.rglob("*.as")):
        text = path.read_text(encoding="utf-8", errors="replace")
        for fn in re.finditer(r"\bstatic\s+function\s+([A-Za-z_]\w*)\s*\(([^()]*)\)", text):
            positions = [str(i) for i, p in enumerate(split_top_level_commas(fn.group(2)))
                         if re.search(r":\s*u?int\b", p)]
            if positions:
                entries.append(f"{path.stem}.{fn.group(1)}:{','.join(positions)}")
    return " ".join(entries)

def coerce_layer_int_arguments(span: str, own_class: str | None = None) -> str:
    if not state.TREE_INT_PARAMS:
        return span
    table = {}
    bare = set()
    for entry in state.TREE_INT_PARAMS.split():
        name, positions = entry.rsplit(":", 1)
        table[name] = {int(p) for p in positions.split(",")}
        if own_class and name.startswith(own_class + "."):
            table[name[len(own_class) + 1:]] = table[name]
            bare.add(name[len(own_class) + 1:])
    for name, positions in table.items():
        for call in reversed(list(re.finditer(rf"(?<![\w.])(?<!function ){re.escape(name)}\s*\(", span))):
            close = find_matching_right(span, call.end() - 1)
            if close < 0:
                continue
            args = split_top_level_commas(span[call.end():close])
            changed = False
            for i in positions:
                if i >= len(args):
                    continue
                arg = args[i].strip()
                if not arg or re.fullmatch(r"-?\d+|0x[0-9A-Fa-f]+", arg) or arg.startswith(
                        (f"{state.AS3_HELPER}.toInt(", f"{state.AS3_HELPER}.toUInt(", "int(", "uint(")) and \
                        find_matching_right(arg, arg.index("(")) == len(arg) - 1:
                    continue
                if name in bare and not re.search(r"(?<![/*])/(?![/*])|\bMath\.", arg):
                    continue
                lead = args[i][:len(args[i]) - len(args[i].lstrip())]
                if "?" in arg and not (arg.startswith("(") and find_matching_right(arg, 0) == len(arg) - 1):
                    arg = f"({arg})"
                args[i] = f"{lead}{state.AS3_HELPER}.toInt({arg})"
                changed = True
            if changed:
                span = span[:call.end()] + ",".join(args) + span[close:]
    return span

def tree_string_params(sources) -> str:
    found: dict[str, str] = {}
    for path in sorted(Path(p) for p in sources):
        text = path.read_text(encoding="utf-8", errors="replace")
        for fn in re.finditer(r"\bstatic\s+function\s+([A-Za-z_]\w*)\s*\(([^()]*)\)", text):
            positions = ",".join(str(i) for i, p in enumerate(split_top_level_commas(fn.group(2)))
                                 if re.search(r":\s*String\b", p))
            if not positions:
                continue
            name = f"{path.stem}.{fn.group(1)}"
            found[name] = positions if found.get(name, positions) == positions else ""
    return " ".join(f"{name}:{positions}" for name, positions in sorted(found.items()) if positions)

def coerce_string_parameter_arguments(span: str) -> str:
    if not state.TREE_STRING_PARAMS:
        return span
    for entry in state.TREE_STRING_PARAMS.split():
        name, positions = entry.rsplit(":", 1)
        owner, method = name.rsplit(".", 1)
        wanted = {int(p) for p in positions.split(",")}
        spellings = {owner, state.OBFUSCATED_CLASS_RE.sub(r"Class_\1", owner)} if state.OBFUSCATED_CLASS_RE.fullmatch(owner) else {owner}
        for spelling in spellings:
            needle = f"{spelling}.{method}"
            if needle not in span:
                continue
            for call in reversed(list(re.finditer(rf"(?<![\w.]){re.escape(needle)}\s*\(", span))):
                close = find_matching_right(span, call.end() - 1)
                if close < 0:
                    continue
                args = split_top_level_commas(span[call.end():close])
                changed = False
                for i in wanted:
                    if i >= len(args):
                        continue
                    arg = args[i].strip()
                    if (not arg or arg == "null" or arg.startswith(('"', "'", f"{state.AS3_HELPER}.stringParam(",
                                                                     f"{state.AS3_HELPER}.coerceString("))
                            or re.fullmatch(r"__AS3_NONCODE_\d+__", arg) or is_string_led_concatenation(arg)):
                        continue
                    lead = args[i][:len(args[i]) - len(args[i].lstrip())]
                    trail = args[i][len(args[i].rstrip()):]
                    args[i] = f"{lead}{state.AS3_HELPER}.stringParam({arg}){trail}"
                    changed = True
                if changed:
                    span = span[:call.end()] + ",".join(args) + span[close:]
            if 0 not in wanted:
                continue
            for ref in reversed(list(re.finditer(
                    rf"(\.(?:map|filter|forEach|some|every)\s*\(\s*){re.escape(needle)}(\s*\))", span))):
                wrapper = f"function(v:Dynamic):Dynamic return {needle}({state.AS3_HELPER}.stringParam(v))"
                span = span[:ref.start()] + ref.group(1) + wrapper + ref.group(2) + span[ref.end():]
    return span
