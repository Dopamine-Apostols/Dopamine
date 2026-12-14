from __future__ import annotations

import math
import re

from . import abc_norm, facts
from .abc_norm import _operand, _pairs, _rebuild, branch_edges, branch_targets, drop_unreachable, exception_targets, is_qname
from .facts import _typed_property_literal_owner, _typed_read, class_qname


def rule_lookup_strict(lines, exceptions):
    changed = {i: "findpropstrict " + line.split(" ", 1)[1] for i, line in enumerate(lines)
               if line.startswith("findproperty ") and is_qname(line.split(" ", 1)[1])}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_getlex(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 1 < len(lines):
        a, b = lines[i], lines[i + 1]
        if a.startswith("findpropstrict ") and b.startswith("getproperty ") and i + 1 not in targets:
            q = a.split(" ", 1)[1]
            if is_qname(q) and b.split(" ", 1)[1] == q:
                changed[i], changed[i + 1] = "getlex " + q, None
                i += 2
                continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

CONVERT_FOR_RETURN = {"convert_d": "pkg:::Number", "convert_b": "pkg:::Boolean",
                      "convert_i": "pkg:::int", "convert_u": "pkg:::uint", "coerce_s": "pkg:::String"}

IDEMPOTENT = ("convert_b", "convert_d", "convert_i", "convert_u", "convert_s", "coerce_s", "coerce_a")

def rule_astypelate(lines, exceptions):
    def match(a, b):
        t = _operand(a, "getlex")
        if t and is_qname(t) and t not in facts.SHADOWED and b == "astypelate":
            return "astype " + t, None
    return _pairs(lines, exceptions, match)

def is_type(operand: str) -> bool:
    return is_qname(operand) or (bool(operand) and ".<" in operand and not operand.startswith(("{", "rt::")))

def rule_vector_astype(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 3):
        v, t = _operand(lines[i], "getlex"), _operand(lines[i + 1], "getlex")
        if (v == "pkg:__AS3__.vec::Vector" and t and is_qname(t) and t not in facts.SHADOWED and lines[i + 2] == "applytype 1"
                and lines[i + 3] == "astypelate" and not targets & {i + 1, i + 2, i + 3} and i not in changed):
            changed.update({i: f"astype {v}.<{t}>", i + 1: None, i + 2: None, i + 3: None})
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_vector_construct(lines, exceptions):
    def simple_type_arg(line: str) -> bool:
        return bool(_operand(line, "getlex") or _operand(line, "getlocal"))

    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 6):
        if (lines[i] == "getlex pkg:__AS3__.vec::Vector"
                and simple_type_arg(lines[i + 1])
                and lines[i + 2] == "applytype 1"
                and lines[i + 3] == "pushdouble 0.0"
                and lines[i + 4] == "convert_i"
                and lines[i + 5] == "pushfalse"
                and lines[i + 6] == "construct 2"
                and not targets & {i + 1, i + 2, i + 3, i + 4, i + 5, i + 6}):
            changed.update({i + 3: None, i + 4: None, i + 5: None, i + 6: "construct 0"})
    for i in range(len(lines) - 7):
        if (lines[i] == "getlex pkg:__AS3__.vec::Vector"
                and simple_type_arg(lines[i + 1])
                and lines[i + 2] == "applytype 1"
                and lines[i + 3] == "pushbyte 0"
                and lines[i + 4] == "convert_d"
                and lines[i + 5] == "convert_i"
                and lines[i + 6] == "pushfalse"
                and lines[i + 7] == "construct 2"
                and not targets & {i + 1, i + 2, i + 3, i + 4, i + 5, i + 6, i + 7}):
            changed.update({i + 3: None, i + 4: None, i + 5: None, i + 6: None, i + 7: "construct 0"})
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_null_coerce(lines, exceptions):
    def match(a, b):
        if a == "pushnull" and b == "coerce_s":
            return "pushnull", None
        t = _operand(b, "coerce") or _operand(b, "astype")
        if a == "pushnull" and t and is_type(t) and t not in abc_norm.VALUE_TYPES:
            return "pushnull", None
    return _pairs(lines, exceptions, match)

def rule_coerce_any(lines, exceptions):
    changed = {i: None for i, line in enumerate(lines) if line == "coerce_a"}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_object_coerce_after_reference_cast(lines, exceptions):
    def match(a, b):
        cast = _operand(a, "astype") or _operand(a, "coerce")
        if cast and is_type(cast) and cast not in abc_norm.VALUE_TYPES and b == "coerce pkg:::Object":
            return a, None
    return _pairs(lines, exceptions, match)

NEGATED_BRANCH = {"iffalse": "iftrue", "iftrue": "iffalse"}

COMPARE_BRANCH = {
    ("equals", "iffalse"): "ifne",
    ("equals", "iftrue"): "ifeq",
    ("strictequals", "iffalse"): "ifstrictne",
    ("strictequals", "iftrue"): "ifstricteq",
    ("lessthan", "iffalse"): "ifnlt",
    ("lessthan", "iftrue"): "iflt",
    ("lessequals", "iffalse"): "ifnle",
    ("lessequals", "iftrue"): "ifle",
    ("greaterthan", "iffalse"): "ifngt",
    ("greaterthan", "iftrue"): "ifgt",
    ("greaterequals", "iffalse"): "ifnge",
    ("greaterequals", "iftrue"): "ifge",
}

def rule_not_branch(lines, exceptions):
    def match(a, b):
        head, _, label = b.partition(" ")
        if a == "convert_b" and b == "not":
            return None, b
        if a == "not" and head in NEGATED_BRANCH:
            return f"{NEGATED_BRANCH[head]} {label}", None
    return _pairs(lines, exceptions, match)

def rule_compare_branch(lines, exceptions):
    def match(a, b):
        head, _, label = b.partition(" ")
        if (a, head) in COMPARE_BRANCH:
            return f"{COMPARE_BRANCH[a, head]} {label}", None
    return _pairs(lines, exceptions, match)

NON_NAN_BRANCH_CANONICAL = {
    "ifnle": "ifgt",
    "ifnlt": "ifge",
    "ifnge": "iflt",
    "ifngt": "ifle",
}

def _non_nan_branch_inputs(lines: list[str], param_types: list[str] | None,
                           slot_context: tuple[str, str] | None) -> set[int] | None:
    max_reg = len(param_types or [])
    for line in lines:
        for match in re.finditer(r"\b(?:getlocal|setlocal|kill|inclocal|declocal|inclocal_i|declocal_i) (\d+)", line):
            max_reg = max(max_reg, int(match.group(1)))
    entry_locals = [False] * (max_reg + 1)
    for register, typ in enumerate(param_types or [], 1):
        if register < len(entry_locals):
            entry_locals[register] = typ in {"pkg:::int", "pkg:::uint"}

    State = tuple[tuple[bool, ...], tuple[bool, ...]]
    states: dict[int, State] = {0: ((), tuple(entry_locals))} if lines else {}
    work = [0] if lines else []
    invalid = False

    def pop(stack: list[bool], count: int = 1) -> list[bool]:
        nonlocal invalid
        if len(stack) < count:
            invalid = True
            stack.clear()
            return []
        values = stack[-count:]
        del stack[-count:]
        return values

    def typed_non_nan(line: str) -> bool:
        return _typed_read(line, slot_context) in {"pkg:::int", "pkg:::uint"}

    def merge(index: int, stack: list[bool], locals_: list[bool]) -> None:
        nonlocal invalid
        if index < 0 or index >= len(lines):
            return
        incoming: State = (tuple(stack), tuple(locals_))
        current = states.get(index)
        if current is None:
            states[index] = incoming
            work.append(index)
            return
        if len(current[0]) != len(incoming[0]) or len(current[1]) != len(incoming[1]):
            invalid = True
            return
        joined: State = (
            tuple(a and b for a, b in zip(current[0], incoming[0])),
            tuple(a and b for a, b in zip(current[1], incoming[1])),
        )
        if joined != current:
            states[index] = joined
            work.append(index)

    while work and not invalid:
        i = work.pop()
        stack = list(states[i][0])
        locals_ = list(states[i][1])
        line = lines[i]
        head, _, rest = line.partition(" ")

        if head == "getlocal" and rest.isdigit():
            stack.append(locals_[int(rest)] if int(rest) < len(locals_) else False)
        elif head == "setlocal" and rest.isdigit():
            values = pop(stack)
            if int(rest) < len(locals_):
                locals_[int(rest)] = values[0] if values else False
        elif head == "kill" and rest.isdigit():
            if int(rest) < len(locals_):
                locals_[int(rest)] = False
        elif head in {"inclocal_i", "declocal_i"} and rest.isdigit():
            if int(rest) < len(locals_):
                locals_[int(rest)] = True
        elif head in {"inclocal", "declocal"} and rest.isdigit():
            if int(rest) < len(locals_):
                locals_[int(rest)] = False
        elif head == "hasnext2":
            registers = [int(value) for value in rest.split() if value.isdigit()]
            if len(registers) != 2:
                invalid = True
            else:
                for register in registers:
                    if register < len(locals_):
                        locals_[register] = False
                stack.append(False)
        elif head in {"pushbyte", "pushshort", "pushint", "pushuint"}:
            stack.append(True)
        elif head == "pushdouble":
            try:
                stack.append(math.isfinite(float(rest)))
            except ValueError:
                stack.append(False)
        elif head in STACK_PUSH_OPS:
            stack.append(False)
        elif head == "getlex":
            stack.append(typed_non_nan(line))
        elif head in {"findproperty", "findpropstrict", "getglobalscope", "getscopeobject",
                      "getouterscope", "newfunction", "newactivation"}:
            stack.append(False)
        elif head == "getproperty":
            runtime_names = 2 if rest == "rt::[]" else 1 if rest.startswith("{") and rest.endswith("}::[]") else 0
            pop(stack, runtime_names + 1)
            stack.append(typed_non_nan(line))
        elif head == "dup":
            stack.append(stack[-1] if stack else False)
        elif head == "swap":
            if len(stack) < 2:
                invalid = True
            else:
                stack[-1], stack[-2] = stack[-2], stack[-1]
        elif head in {"convert_i", "convert_u", "coerce_i", "coerce_u", "negate_i",
                      "increment_i", "decrement_i", "bitnot"}:
            if stack:
                stack[-1] = True
            else:
                invalid = True
        elif head in {"convert_d", "coerce_d"}:
            if not stack:
                invalid = True
        elif head in {"add_i", "subtract_i", "multiply_i", "lshift", "rshift", "urshift",
                      "bitand", "bitor", "bitxor"}:
            pop(stack, 2)
            stack.append(True)
        elif head in {"add", "subtract", "multiply", "divide", "modulo", "equals", "strictequals",
                      "lessthan", "lessequals", "greaterthan", "greaterequals", "instanceof", "istype",
                      "istypelate", "in"}:
            pop(stack, 2)
            stack.append(False)
        elif head in {"callproperty", "callproplex", "callpropvoid", "constructprop"}:
            name, _, argc_text = rest.rpartition(" ")
            if not argc_text.isdigit():
                invalid = True
            else:
                pop(stack, int(argc_text) + 1)
                if head not in {"callpropvoid"}:
                    stack.append(head != "constructprop" and facts.METHOD_RETURNS.get(name) in {"pkg:::int", "pkg:::uint"})
        elif head == "construct" and rest.isdigit():
            pop(stack, int(rest) + 1)
            stack.append(False)
        elif head in {"newarray", "newobject"} and rest.isdigit():
            pop(stack, int(rest) if head == "newarray" else int(rest) * 2)
            stack.append(False)
        elif head in NON_NAN_BRANCH_CANONICAL or head in {"ifgt", "ifge", "iflt", "ifle"}:
            pop(stack, 2)
        elif head in NUMERIC_BRANCHES:
            pop(stack, 2)
        elif head in {"iftrue", "iffalse", "lookupswitch", "returnvalue", "throw", "pop", "pushscope"}:
            pop(stack)
        elif head in {"jump", "returnvoid", "popscope"}:
            pass
        else:
            delta = _stack_delta(line)
            if delta is None:
                invalid = True
            elif delta < 0:
                pop(stack, -delta)
                stack = [False] * len(stack)
            elif delta > 0:
                stack.extend([False] * delta)
                stack = [False] * len(stack)
            else:
                stack = [False] * len(stack)

        targets = [int(value) for value in abc_norm.LABEL.findall(line)]
        if head == "jump":
            successors = targets
        elif head.startswith("if") or head == "lookupswitch":
            successors = targets + ([i + 1] if i + 1 < len(lines) else [])
        elif head in {"returnvalue", "returnvoid", "throw"}:
            successors = []
        else:
            successors = [i + 1] if i + 1 < len(lines) else []
        for successor in successors:
            merge(successor, stack, locals_)

    if invalid:
        return None
    return {
        i for i, (stack, _locals) in states.items()
        if lines[i].partition(" ")[0] in (set(NON_NAN_BRANCH_CANONICAL) | {"ifgt", "ifge", "iflt", "ifle"})
        and len(stack) >= 2 and all(stack[-2:])
    }

def rule_non_nan_relational_branch(lines, exceptions, param_types=None, slot_context=None):
    if exceptions:
        return (lines, exceptions), False
    proven = _non_nan_branch_inputs(lines, param_types, slot_context)
    if proven is None:
        return (lines, exceptions), False
    changed = {}
    for i in proven:
        head, _, label = lines[i].partition(" ")
        if head in NON_NAN_BRANCH_CANONICAL:
            changed[i] = f"{NON_NAN_BRANCH_CANONICAL[head]} {label}"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_double_not_bool_convert(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 2):
        if (lines[i:i + 3] == ["not", "not", "convert_b"]
                and not ({i + 1, i + 2} & targets)):
            changed[i] = "convert_b"
            changed[i + 1] = None
            changed[i + 2] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_const_uint(lines, exceptions):
    def match(a, b):
        head, _, n = a.partition(" ")
        if head in ("pushbyte", "pushshort", "pushint") and b == "convert_u" and n.lstrip("-").isdigit() and int(n) >= 0:
            return a, None
    return _pairs(lines, exceptions, match)

def rule_integer_literal_before_convert_d(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 1):
        head, _, n = lines[i].partition(" ")
        if (head in ("pushbyte", "pushshort", "pushint") and lines[i + 1] == "convert_d" and i + 1 in targets
                and n.lstrip("-").isdigit() and abs(int(n)) < 2 ** 53):
            changed[i] = f"pushdouble {float(int(n))!r}"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def canonical_int_atoms(lines: list[str]) -> tuple[list[str], bool]:
    out: list[str] = []
    changed = False
    for line in lines:
        head, _, value = line.partition(" ")
        if head in ("pushbyte", "pushshort", "pushint") and value.lstrip("-").isdigit():
            canonical = f"pushint {int(value)}"
        else:
            canonical = line
        changed = changed or canonical != line
        out.append(canonical)
    return out, changed

def rule_const_bool(lines, exceptions):
    def match(a, b):
        if a in ("pushtrue", "pushfalse") and b == "convert_b":
            return a, None
    return _pairs(lines, exceptions, match)

def rule_const_int(lines, exceptions):
    def match(a, b):
        head, _, n = a.partition(" ")
        if head in ("pushbyte", "pushshort", "pushint") and b == "convert_i" and n.lstrip("-").isdigit():
            return a, None
    return _pairs(lines, exceptions, match)

def rule_double_convert(lines, exceptions):
    def match(a, b):
        if a == b and (a in IDEMPOTENT or (a.startswith("coerce ") and is_type(a[7:]))):
            return a, None
    return _pairs(lines, exceptions, match)

def rule_coerce_string(lines, exceptions):
    changed = {i: "coerce_s" for i, line in enumerate(lines) if line == "coerce pkg:::String"}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_audited_primitive_string_concat(lines, exceptions, param_types=None, slot_context=None):
    if slot_context != ("class_113", "i"):
        return (lines, exceptions), False
    primitive_regs = {
        str(register)
        for register, typ in enumerate(param_types or [], 1)
        if typ in abc_norm.VALUE_TYPES
    }
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        head, _, rest = lines[i].partition(" ")
        if head in {"setlocal", "kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            primitive_regs.discard(rest)
        if i + 6 < len(lines):
            local = lines[i + 2].partition(" ")
            region = set(range(i, i + 7))
            if (
                lines[i] == "pushstring ''"
                and lines[i + 1] == "pushstring ''"
                and local[0] == "getlocal"
                and local[2] in primitive_regs
                and lines[i + 3] == "add"
                and lines[i + 4] == "coerce_s"
                and lines[i + 5] == "add"
                and lines[i + 6] == "coerce_s"
                and not targets.intersection(region)
            ):
                changed.update({i: None, i + 5: None, i + 6: None})
                i += 7
                continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_coerce_then_astype(lines, exceptions):
    def match(a, b):
        t = _operand(a, "coerce")
        if t and is_type(t) and t not in abc_norm.VALUE_TYPES and b == "astype " + t:
            return a, None
    return _pairs(lines, exceptions, match)

def rule_double_before_integer_convert(lines, exceptions):
    def match(a, b):
        if a == "convert_d" and b in ("convert_i", "convert_u"):
            return None, b
    return _pairs(lines, exceptions, match)

def rule_dominating_reference_coerce(lines, exceptions):
    if exceptions:
        return (lines, exceptions), False
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 1 < len(lines):
        first = _operand(lines[i], "coerce")
        final = _operand(lines[i + 1], "coerce")
        if ((final in facts.CONSTRUCTIBLE_CLASSES or final == "pkg:::Function")
                and first in {final, "pkg:::Object"}
                and i not in targets and i + 1 in targets):
            changed[i] = None
            i += 2
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_idempotent_coerce_jump(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str] = {}
    for i in range(len(lines) - 1):
        coerce = lines[i]
        if not (coerce.startswith("coerce ") or coerce in IDEMPOTENT):
            continue
        labels = abc_norm.LABEL.findall(lines[i + 1]) if lines[i + 1].startswith("jump ") else []
        if len(labels) != 1 or i + 1 in targets:
            continue
        k = int(labels[0])
        if k + 1 < len(lines) and lines[k] == coerce:
            changed[i + 1] = f"jump L{k + 1}"
    if not changed:
        return (lines, exceptions), False
    out = [changed.get(i, line) for i, line in enumerate(lines)]
    targets = branch_targets(out, exceptions)
    repeats: dict[int, None] = {
        i + 1: None for i in range(len(out) - 1)
        if out[i] == out[i + 1] and i + 1 not in targets
        and (out[i].startswith("coerce ") or out[i] in IDEMPOTENT)
    }
    if repeats:
        return _rebuild(out, exceptions, repeats), True
    return (out, exceptions), True

def rule_math_nan(lines, exceptions):
    def match(a, b):
        if a == "getlex pkg:::Math" and b == "getproperty pkg:::NaN":
            return "pushnan", None
    return _pairs(lines, exceptions, match)

def rule_branch_bool(lines, exceptions):
    def match(a, b):
        if a == "convert_b" and b.startswith(("iftrue ", "iffalse ")):
            return None, b
    return _pairs(lines, exceptions, match, keep_second_target=True)

def rule_object_coerce_branch(lines, exceptions):
    def match(a, b):
        if a == "coerce pkg:::Object" and b.startswith(("iftrue ", "iffalse ")):
            return None, b
    return _pairs(lines, exceptions, match, keep_second_target=True)

def rule_constant_branch(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 1 < len(lines):
        if i + 1 in targets:
            i += 1
            continue
        value, branch = lines[i], lines[i + 1]
        head, _, label = branch.partition(" ")
        if value == "pushfalse" and head == "iftrue":
            changed[i], changed[i + 1] = None, None
            i += 2
            continue
        if value == "pushtrue" and head == "iffalse":
            changed[i], changed[i + 1] = None, None
            i += 2
            continue
        if ((value == "pushtrue" and head == "iftrue")
                or (value == "pushfalse" and head == "iffalse")):
            changed[i], changed[i + 1] = f"jump {label}", None
            i += 2
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

INVERT_BRANCH = {
    "iffalse": "iftrue",
    "iftrue": "iffalse",
    "ifeq": "ifne",
    "ifne": "ifeq",
    "iflt": "ifnlt",
    "ifnlt": "iflt",
    "ifle": "ifnle",
    "ifnle": "ifle",
    "ifgt": "ifngt",
    "ifngt": "ifgt",
    "ifge": "ifnge",
    "ifnge": "ifge",
    "ifstricteq": "ifstrictne",
    "ifstrictne": "ifstricteq",
}

def rule_branch_jump_simplify(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 1 < len(lines):
        head, _, rest = lines[i].partition(" ")
        if head in INVERT_BRANCH and rest == f"L{i + 2}" and lines[i + 1].startswith("jump ") and i + 1 not in targets:
            changed[i] = INVERT_BRANCH[head] + " " + lines[i + 1].split(" ", 1)[1]
            changed[i + 1] = None
            i += 2
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_jump_next(lines, exceptions):
    changed = {}
    for i, line in enumerate(lines):
        if line == f"jump L{i + 1}":
            changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_jump_trampoline(lines, exceptions):
    handlers = exception_targets(exceptions)
    changed: dict[int, str] = {}

    def final_target(start: int) -> int:
        target = start
        seen: set[int] = set()
        while (0 <= target < len(lines) and target not in handlers
               and lines[target].startswith("jump ")):
            if target in seen:
                return start
            seen.add(target)
            labels = abc_norm.LABEL.findall(lines[target])
            if len(labels) != 1:
                return start
            target = int(labels[0])
        return target

    for i, line in enumerate(lines):
        head = line.split(" ", 1)[0]
        if not head.startswith(("if", "jump", "lookupswitch")):
            continue
        rewritten = abc_norm.LABEL.sub(lambda m: f"L{final_target(int(m.group(1)))}", line)
        if rewritten != line:
            changed[i] = rewritten
    if not changed:
        return (lines, exceptions), False
    threaded, threaded_exceptions = _rebuild(lines, exceptions, changed)
    return drop_unreachable(threaded, threaded_exceptions), True

SWITCH_REGION_EXITS = ("jump", "returnvalue", "returnvoid", "throw")

def _switch_tail_default_body(lines: list[str], switch: int, default: int) -> bool:
    operands = lines[switch].split(" ")[1:]
    if not all(re.fullmatch(r"L\d+", operand) for operand in operands):
        return False
    if not lines[default - 1].split(" ", 1)[0] in SWITCH_REGION_EXITS:
        return False
    if lines[-1].split(" ", 1)[0] not in ("returnvalue", "returnvoid", "throw", "jump"):
        return False
    if any(int(t) > default for t in abc_norm.LABEL.findall(lines[switch])[1:]):
        return False
    for i, line in enumerate(lines):
        if i == switch or not line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            continue
        labels = [int(t) for t in abc_norm.LABEL.findall(line)]
        if default in labels:
            return False
        if i < default and any(t > default for t in labels):
            return False
    return True

def rule_switch_case_layout(lines, exceptions):
    if exceptions:
        return (lines, exceptions), False
    for s, line in enumerate(lines):
        if not line.startswith("lookupswitch "):
            continue
        targets = [int(t) for t in abc_norm.LABEL.findall(line)]
        if len(targets) < 2:
            continue
        default, cases = targets[0], targets[1:]
        default_body = False
        if default == s + 1 and s + 1 < len(lines) and lines[s + 1].startswith("jump "):
            end_labels = abc_norm.LABEL.findall(lines[s + 1])
            if len(end_labels) != 1:
                continue
            end = int(end_labels[0])
            first = s + 2
        elif default > s + 1 and _switch_tail_default_body(lines, s, default):
            default_body = True
            first = s + 1
            end = len(lines)
        elif default > s + 1:
            end = default
            first = s + 1
        elif default == s + 1:
            default_body = True
            first = s + 1
            starts = sorted(set(cases) | {default})
            tails = set()
            for nxt in starts[1:]:
                tail = lines[nxt - 1]
                labels = abc_norm.LABEL.findall(tail) if tail.startswith("jump ") else []
                if labels and int(labels[0]) >= starts[-1]:
                    tails.add(int(labels[0]))
            if len(tails) > 1:
                continue
            end = tails.pop() if tails else len(lines)
        else:
            continue
        if default_body:
            starts = sorted((set(cases) | {default}) - {end})
        else:
            starts = sorted(set(cases) - {default, end})
        if not starts or starts[0] != first or end <= starts[-1] or end > len(lines):
            continue
        bounds = starts + [end]
        regions = [(bounds[i], bounds[i + 1]) for i in range(len(starts))]
        jump_end = f"jump L{end}"
        ok = True
        bodies: list[tuple[int, list[int], bool]] = []
        for index, (lo, hi) in enumerate(regions):
            body = list(range(lo, hi))
            if body and lines[body[-1]] == jump_end:
                body = body[:-1]
            last_head = lines[body[-1]].split(" ", 1)[0] if body else ""
            exits = last_head in SWITCH_REGION_EXITS
            if index < len(regions) - 1 and lines[hi - 1].split(" ", 1)[0] not in SWITCH_REGION_EXITS:
                ok = False
                break
            if default_body and lo == default:
                highest = -1
            else:
                highest = max(v for v, t in enumerate(cases) if t == lo)
            bodies.append((highest, body, exits))
        if not ok:
            continue
        bodies.sort(key=lambda item: item[0])
        layout: list[int | None] = list(range(first))
        for index, (_, body, exits) in enumerate(bodies):
            layout.extend(body)
            if not exits and index < len(bodies) - 1:
                layout.append(None)
        layout.extend(range(end, len(lines)))
        new_index = {old: new for new, old in enumerate(layout) if old is not None}
        new_index[len(lines)] = len(layout)
        for old in range(first, end):
            if old not in new_index:
                new_index[old] = new_index[end]

        def relabel(text: str) -> str:
            return abc_norm.LABEL.sub(lambda m: f"L{new_index[int(m.group(1))]}", text)

        out = []
        for old in layout:
            if old is None:
                out.append(f"jump L{new_index[end]}")
                continue
            text = lines[old]
            out.append(relabel(text) if text.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")) else text)
        if out != lines:
            return (out, exceptions), True
    return (lines, exceptions), False

TERMINAL_LITERAL_PUSHES = {
    "pushbyte", "pushdouble", "pushfalse", "pushint", "pushnan", "pushnull",
    "pushshort", "pushstring", "pushtrue", "pushuint", "pushundefined",
}

def rule_terminal_literal_return(lines, exceptions):
    if exceptions:
        return (lines, exceptions), False
    branch_refs: dict[int, list[int]] = {}
    for i, line in enumerate(lines):
        head = line.split(" ", 1)[0]
        if head.startswith(("if", "jump", "lookupswitch")):
            for label in abc_norm.LABEL.findall(line):
                branch_refs.setdefault(int(label), []).append(i)

    candidates: dict[int, tuple[str, int | None]] = {}
    for start in range(len(lines) - 1):
        producer = lines[start]
        if producer.split(" ", 1)[0] not in TERMINAL_LITERAL_PUSHES or lines[start + 1] != "returnvalue":
            continue
        if branch_refs.get(start + 1):
            continue
        predecessor: int | None = None
        if start:
            prev_head = lines[start - 1].split(" ", 1)[0]
            if prev_head not in abc_norm.EXITS and not prev_head.startswith("if"):
                continue
            if prev_head.startswith("if"):
                labels = abc_norm.LABEL.findall(lines[start - 1])
                if len(labels) != 1 or int(labels[0]) != start + 2 or prev_head not in INVERT_BRANCH:
                    continue
                predecessor = start - 1
        if not branch_refs.get(start):
            continue
        candidates[start] = (f"@return[{producer}]", predecessor)

    continuation_targets = {start + 2 for start, (_, predecessor) in candidates.items()
                            if predecessor is not None}
    for start in continuation_targets:
        candidates.pop(start, None)
    if not candidates:
        return (lines, exceptions), False

    changed: dict[int, str | None] = {}
    for start, (terminal, predecessor) in candidates.items():
        for source in branch_refs.get(start, []):
            changed[source] = re.sub(rf"\bL{start}\b", terminal, changed.get(source, lines[source]))
        if predecessor is not None:
            head = lines[predecessor].split(" ", 1)[0]
            changed[predecessor] = f"{INVERT_BRANCH[head]} {terminal}"
        changed[start] = None
        changed[start + 1] = None
    return _rebuild(lines, exceptions, changed), True

def rule_terminal_local_return(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 2 < len(lines):
        set_head, _, reg = lines[i].partition(" ")
        if (set_head == "setlocal" and lines[i + 1] == f"getlocal {reg}"
                and lines[i + 2] == "returnvalue"
                and not targets & {i, i + 1, i + 2}):
            changed[i] = None
            changed[i + 1] = None
            i += 3
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_terminal_jump_return(lines, exceptions):
    if exceptions:
        return (lines, exceptions), False
    changed: dict[int, str] = {}
    for i, line in enumerate(lines):
        if not line.startswith("jump L"):
            continue
        labels = abc_norm.LABEL.findall(line)
        if len(labels) == 1 and 0 <= int(labels[0]) < len(lines) and lines[int(labels[0])] == "returnvalue":
            changed[i] = "returnvalue"
    if not changed:
        return (lines, exceptions), False
    rewritten = _rebuild(lines, exceptions, changed)
    return drop_unreachable(*rewritten), True

def rule_void_call(lines, exceptions):
    def match(a, b):
        if b != "pop":
            return None
        if a.startswith("callproperty "):
            return "callpropvoid " + a.split(" ", 1)[1], None
        if a.startswith("callsuper "):
            return "callsupervoid " + a.split(" ", 1)[1], None
        return None
    return _pairs(lines, exceptions, match)

AS3_HELPER_QNAME = "pkg:port.runtime::As3"

AS3_HELPER_CONVERSIONS = {
    "coerceString": "coerce_s",
    "toBool": "convert_b",
    "toFloat": "convert_d",
    "toInt": "convert_i",
    "toUInt": "convert_u",
}

AS3_AS_TYPE_MARKERS = {
    "pkg:_UInt::UInt_Impl_": "pkg:::uint",
}

STACK_PUSH_OPS = {
    "pushbyte", "pushdouble", "pushfalse", "pushint", "pushnan", "pushnamespace", "pushnull",
    "pushshort", "pushstring", "pushtrue", "pushuint", "pushundefined",
}

def _callproperty(line: str) -> tuple[str, int] | None:
    head, _, rest = line.partition(" ")
    if head != "callproperty":
        return None
    name, _, argc = rest.rpartition(" ")
    return (name, int(argc)) if argc.isdigit() else None

def _stack_delta(line: str) -> int | None:
    head, _, rest = line.partition(" ")
    if head in ("getlex", "findpropstrict", "findproperty", "getlocal", "getglobalscope", "getscopeobject",
                "getouterscope", "newfunction") or head in STACK_PUSH_OPS:
        return 1
    if head in ("coerce", "coerce_a", "coerce_b", "coerce_d", "coerce_i", "coerce_s", "coerce_u", "coerce_o",
                "convert_b", "convert_d", "convert_i", "convert_o", "convert_s", "convert_u", "astype",
                "astypelate", "checkfilter", "not", "negate", "negate_i", "increment", "increment_i",
                "decrement", "decrement_i", "bitnot", "swap"):
        return 0
    if head == "getproperty":
        if rest == "rt::[]":
            return -2
        if rest.startswith("{") and rest.endswith("}::[]"):
            return -1
        return 0
    if head == "setlocal":
        return -1
    if head in ("kill", "inclocal", "declocal", "inclocal_i", "declocal_i"):
        return 0
    if head in ("add", "subtract", "multiply", "divide", "modulo", "lshift", "rshift", "urshift", "bitand",
                "bitor", "bitxor", "equals", "strictequals", "lessthan", "lessequals", "greaterthan",
                "greaterequals", "instanceof", "istype", "istypelate", "in", "add_i", "subtract_i",
                "multiply_i"):
        return -1
    if head in ("dup",):
        return 1
    if head in ("pop", "pushscope"):
        return -1
    if head == "applytype" and rest.isdigit():
        return -int(rest)
    if head == "construct" and rest.isdigit():
        return -int(rest)
    if head == "call" and rest.isdigit():
        return -(int(rest) + 1)
    if head in ("newarray",) and rest.isdigit():
        return 1 - int(rest)
    if head in ("newobject",) and rest.isdigit():
        return 1 - (int(rest) * 2)
    if head in ("callproperty", "callproplex", "constructprop") and rest.rpartition(" ")[2].isdigit():
        return -int(rest.rpartition(" ")[2])
    if head in ("callpropvoid", "callsupervoid") and rest.rpartition(" ")[2].isdigit():
        return -(int(rest.rpartition(" ")[2]) + 1)
    if head in ("setproperty", "initproperty"):
        if rest == "rt::[]":
            return -4
        if rest.startswith("{") and rest.endswith("}::[]"):
            return -3
        return -2
    if head in ("returnvalue", "returnvoid", "throw") or head.startswith(("if", "jump", "lookupswitch")):
        return None
    return None

def rule_as3_helper_conversions(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {AS3_HELPER_QNAME}" or i in changed:
            i += 1
            continue
        depth = 1
        j = i + 1
        while j < len(lines):
            if j in targets:
                break
            call = _callproperty(lines[j])
            if call is not None and call[1] == 1:
                helper = call[0].rsplit("::", 1)[-1]
                if helper in AS3_HELPER_CONVERSIONS and depth == 2:
                    changed[i] = None
                    changed[j] = AS3_HELPER_CONVERSIONS[helper]
                    i = j + 1
                    break
            delta = _stack_delta(lines[j])
            if delta is None:
                break
            depth += delta
            if depth < 1:
                break
            j += 1
        else:
            i += 1
            continue
        if i != j + 1:
            i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _one_label(line: str) -> int | None:
    labels = abc_norm.LABEL.findall(line)
    return int(labels[0]) if len(labels) == 1 else None

def _straight_line_depth(lines: list[str], start: int, end: int, depth: int,
                         blocked_targets: set[int]) -> int | None:
    for i in range(start, end):
        if i in blocked_targets:
            return None
        delta = _stack_delta(lines[i])
        if delta is None:
            return None
        depth += delta
        if depth < 1:
            return None
    return depth

def rule_as3_helper_branch_conversion(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {AS3_HELPER_QNAME}" or i in targets:
            i += 1
            continue
        branch = i + 1
        while branch < len(lines):
            head = lines[branch].partition(" ")[0]
            if head in INVERT_BRANCH:
                break
            if branch in targets or _stack_delta(lines[branch]) is None:
                branch = -1
                break
            branch += 1
        if branch < 0 or branch >= len(lines):
            i += 1
            continue
        false_start = _one_label(lines[branch])
        if false_start is None or false_start <= branch + 1 or false_start > len(lines):
            i += 1
            continue
        jump_index = false_start - 1
        if jump_index <= branch or jump_index >= len(lines) or not lines[jump_index].startswith("jump "):
            i += 1
            continue
        join = _one_label(lines[jump_index])
        if join is None or join <= false_start or join >= len(lines):
            i += 1
            continue
        call = _callproperty(lines[join])
        helper = call[0].rsplit("::", 1)[-1] if call and call[1] == 1 else None
        if helper not in AS3_HELPER_CONVERSIONS:
            i += 1
            continue
        allowed_targets = {false_start, join}
        blocked = targets - allowed_targets
        if handlers & {i, branch, jump_index, join, false_start}:
            i += 1
            continue
        if branch in targets or jump_index in targets:
            i += 1
            continue
        condition_depth = _straight_line_depth(lines, i + 1, branch, 1, blocked)
        true_depth = _straight_line_depth(lines, branch + 1, jump_index, 1, blocked)
        false_depth = _straight_line_depth(lines, false_start, join, 1, blocked)
        branch_head = lines[branch].partition(" ")[0]
        expected_condition_depth = 2 if branch_head in ("iftrue", "iffalse") else 3
        if condition_depth == expected_condition_depth and true_depth == 2 and false_depth == 2:
            changed[i] = None
            changed[join] = AS3_HELPER_CONVERSIONS[helper]
            i = join + 1
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _depths_before_index(lines: list[str], start: int, end: int, depth: int,
                         blocked_targets: set[int]) -> set[int] | None:
    work = [(start, depth)]
    seen: set[tuple[int, int]] = set()
    arrivals: set[int] = set()
    while work:
        index, current = work.pop()
        if (index, current) in seen:
            continue
        seen.add((index, current))
        if len(seen) > 128:
            return None
        if index == end:
            arrivals.add(current)
            continue
        if index < start or index > end or index in blocked_targets or current < 1:
            return None
        line = lines[index]
        head = line.split(" ", 1)[0]
        labels = [int(label) for label in abc_norm.LABEL.findall(line)]
        if head in INVERT_BRANCH:
            next_depth = current - (1 if head in {"iftrue", "iffalse"} else 2)
            if next_depth < 1 or len(labels) != 1:
                return None
            work.append((index + 1, next_depth))
            work.append((labels[0], next_depth))
        elif head == "jump":
            if len(labels) != 1:
                return None
            work.append((labels[0], current))
        elif head == "lookupswitch":
            next_depth = current - 1
            if next_depth < 1 or not labels:
                return None
            work.extend((label, next_depth) for label in labels)
        elif head in {"returnvalue", "returnvoid", "throw"}:
            return None
        else:
            delta = _stack_delta(line)
            if delta is None:
                return None
            work.append((index + 1, current + delta))
    return arrivals

def rule_as3_helper_cfg_conversion(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    edges = branch_edges(lines)
    receivers = [i for i, line in enumerate(lines) if line == f"getlex {AS3_HELPER_QNAME}"]
    changed: dict[int, str | None] = {}
    for call_index, line in enumerate(lines):
        call = _callproperty(line)
        helper = call[0].rsplit("::", 1)[-1] if call and call[1] == 1 else None
        if helper not in AS3_HELPER_CONVERSIONS:
            continue
        candidates: list[int] = []
        for receiver in reversed(receivers):
            if receiver >= call_index:
                continue
            if call_index - receiver > 128:
                break
            if receiver in changed or handlers & set(range(receiver, call_index + 1)):
                continue
            if any(not (receiver <= source < call_index)
                   for source, target in edges if receiver < target <= call_index):
                continue
            internal_targets = {
                target for source, target in edges
                if receiver < source < call_index and receiver < target <= call_index
            }
            blocked = targets - internal_targets - {receiver}
            if _depths_before_index(lines, receiver + 1, call_index, 1, blocked) == {2}:
                candidates.append(receiver)
        if len(candidates) == 1:
            changed[candidates[0]] = None
            changed[call_index] = AS3_HELPER_CONVERSIONS[helper]
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_as3_to_bool_branch(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    edges = branch_edges(lines)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 2 < len(lines):
        if lines[i] != f"getlex {AS3_HELPER_QNAME}" or i in targets:
            i += 1
            continue
        j = i + 1
        while j + 1 < len(lines):
            if j - i > 64:
                break
            if j in handlers:
                break
            call = _callproperty(lines[j])
            next_head = lines[j + 1].partition(" ")[0]
            if call == ("pkg:::toBool", 1) and next_head in ("iftrue", "iffalse"):
                if handlers & set(range(i, j + 2)):
                    break
                external_entry = any(src < i or src > j + 1 for src, dst in edges if i < dst <= j)
                if external_entry:
                    break
                blocked = (targets - {dst for src, dst in edges if i < src < j}) | {i}
                depths = _depths_before_index(lines, i + 1, j, 1, blocked)
                if depths == {2}:
                    changed[i] = None
                    changed[j] = None
                    i = j + 2
                    break
            if j in targets:
                break
            head = lines[j].partition(" ")[0]
            if head in {"returnvalue", "returnvoid", "throw"}:
                break
            j += 1
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_as3_as_type(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {AS3_HELPER_QNAME}" or i in changed:
            i += 1
            continue
        depth = 1
        j = i + 1
        while j + 1 < len(lines):
            if j in targets:
                break
            t = _operand(lines[j], "getlex")
            call = _callproperty(lines[j + 1]) if j + 1 not in targets else None
            if (t and is_type(t) and t not in facts.SHADOWED and call in (("pkg:::asType", 2), ("pkg:::asTypeValue", 2)) and depth == 2):
                changed[i] = None
                changed[j] = None
                changed[j + 1] = "astype " + t
                i = j + 2
                break
            delta = _stack_delta(lines[j])
            if delta is None:
                break
            depth += delta
            if depth < 1:
                break
            j += 1
        else:
            i += 1
            continue
        if i != j + 2:
            i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_as3_as_type_marker(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {AS3_HELPER_QNAME}" or i in changed:
            i += 1
            continue
        depth = 1
        j = i + 1
        while j + 1 < len(lines):
            if j in targets:
                break
            marker = _operand(lines[j], "getlex")
            call = _callproperty(lines[j + 1]) if j + 1 not in targets else None
            typ = AS3_AS_TYPE_MARKERS.get(marker or "")
            if typ and call in (("pkg:::asType", 2), ("pkg:::asTypeValue", 2)) and depth == 2:
                changed[i] = None
                changed[j] = None
                changed[j + 1] = "astype " + typ
                i = j + 2
                break
            delta = _stack_delta(lines[j])
            if delta is None:
                break
            depth += delta
            if depth < 1:
                break
            j += 1
        else:
            i += 1
            continue
        if i != j + 2:
            i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_as3_as_type_null(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 3 < len(lines):
        if (lines[i] == f"getlex {AS3_HELPER_QNAME}"
                and lines[i + 1] == "pushnull"
                and (lines[i + 2].startswith(abc_norm.PURE_PUSH) or lines[i + 2] in abc_norm.PURE_PUSH_BARE)
                and _callproperty(lines[i + 3]) in (("pkg:::asType", 2), ("pkg:::asTypeValue", 2))
                and not targets & {i + 1, i + 2, i + 3}):
            changed.update({i: None, i + 2: None, i + 3: None})
            i += 4
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_return_convert(lines, exceptions, ret):
    def match(a, b):
        if b == "returnvalue" and ret != "*" and (CONVERT_FOR_RETURN.get(a) == ret or a == f"coerce {ret}"):
            return None, b
    return _pairs(lines, exceptions, match, keep_second_target=True)

def rule_return_astype_object_coerce(lines, exceptions, ret):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    if ret == "*":
        return (lines, exceptions), False
    for i in range(len(lines) - 2):
        if (lines[i] == f"astype {ret}" and lines[i + 1] == "coerce pkg:::Object"
                and lines[i + 2] == "returnvalue" and i + 1 not in targets):
            changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_const_number(lines, exceptions):
    def match(a, b):
        head, _, n = a.partition(" ")
        if b == "convert_d" and (head == "pushdouble" or a == "pushnan"):
            return a, None
        if head in ("pushbyte", "pushshort", "pushint") and b == "convert_d" and n.lstrip("-").isdigit():
            return f"pushdouble {float(int(n))!r}", None
    return _pairs(lines, exceptions, match)

def rule_const_number_fold(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 2 < len(lines):
        a, b, op = lines[i:i + 3]
        if (a.startswith("pushdouble ") and b.startswith("pushdouble ")
                and op in ("add", "subtract", "multiply", "divide") and not targets & {i + 1, i + 2}):
            try:
                x, y = float(a.split(" ", 1)[1]), float(b.split(" ", 1)[1])
                value = {"add": x + y, "subtract": x - y, "multiply": x * y}[op] if op != "divide" else x / y
            except (ValueError, ZeroDivisionError):
                value = None
            if value is not None and math.isfinite(value):
                changed.update({i: f"pushdouble {value!r}", i + 1: None, i + 2: None})
                i += 3
                continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

NUMERIC_OPS = {"add", "subtract", "multiply", "divide", "modulo", "equals", "strictequals",
               "lessthan", "lessequals", "greaterthan", "greaterequals"}

NUMERIC_BRANCHES = {"ifeq", "ifne", "iflt", "ifle", "ifgt", "ifge", "ifstricteq", "ifstrictne",
                    "ifnlt", "ifnle", "ifngt", "ifnge"}

NUMBER_RESULT_OPS = {"multiply", "subtract", "divide", "modulo", "convert_d", "coerce_d", "negate"}

INT_OPS = {"add_i", "subtract_i", "multiply_i", "bitand", "bitor", "bitxor", "lshift", "rshift", "urshift"}

def integer_literal(line: str) -> int | None:
    head, _, value = line.partition(" ")
    if head in ("pushbyte", "pushshort", "pushint", "pushuint") and value.lstrip("-").isdigit():
        return int(value)
    if head == "pushdouble":
        try:
            n = float(value)
        except ValueError:
            return None
        return int(n) if n.is_integer() and -(2 ** 31) <= n <= 2 ** 31 - 1 else None
    return None

def numeric_literal_for_type(n: int, typ: str) -> str | None:
    if typ == "pkg:::Number":
        return f"pushdouble {float(n)!r}"
    if typ == "pkg:::int":
        value = n & 0xFFFFFFFF
        if value >= 0x80000000:
            value -= 0x100000000
        return f"pushint {value}"
    if typ == "pkg:::uint":
        return f"pushuint {n & 0xFFFFFFFF}"
    return None

def numeric_owner_literal_for_type(n: int, typ: str) -> str | None:
    if typ == "pkg:::uint" and 0 <= n <= 0x7FFFFFFF:
        return f"pushint {n}"
    return numeric_literal_for_type(n, typ)

def int32(n: int) -> int:
    value = n & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value

def rule_const_bitwise(lines, exceptions):
    hit = False
    while True:
        (lines, exceptions), changed = _const_bitwise_pass(lines, exceptions)
        if not changed:
            return (lines, exceptions), hit
        hit = True

def _const_bitwise_pass(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if i + 1 < len(lines) and (value := integer_literal(lines[i])) is not None:
            if lines[i + 1] == "bitnot" and i + 1 not in targets:
                changed.update({i: f"pushint {int32(~int32(value))}", i + 1: None})
                i += 2
                continue
        if i + 2 >= len(lines):
            break
        left = integer_literal(lines[i])
        right = integer_literal(lines[i + 1])
        op = lines[i + 2]
        if (left is not None and right is not None and op in {"bitor", "bitand", "bitxor"}
                and not targets & {i + 1, i + 2}):
            a, b = int32(left), int32(right)
            if op == "bitor":
                result = a | b
            elif op == "bitand":
                result = a & b
            else:
                result = a ^ b
            changed.update({i: f"pushint {int32(result)}", i + 1: None, i + 2: None})
            i += 3
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_public_index_namespace(lines, exceptions):
    changed: dict[int, str] = {}
    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head not in {"getproperty", "setproperty"}:
            continue
        if rest.endswith("::[]") and rest.startswith("{") and rest != "{pkg:}::[]" and "pkg:" in rest:
            changed[i] = f"{head} {{pkg:}}::[]"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_int_op_convert(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 1):
        if lines[i] in {"convert_i", "convert_u"} and lines[i + 1] in INT_OPS and i not in targets:
            changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_vector_modulo_index_convert(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    changed: dict[int, str | None] = {}
    for i in range(3, len(lines)):
        if (lines[i - 3:i + 1] != ["convert_u", "pushdouble 128.0", "modulo", "convert_i"]
                or i in targets or i in handlers):
            continue
        direct_read = i + 1 < len(lines) and lines[i + 1] == "getproperty {pkg:}::[]"
        direct_write = (i + 2 < len(lines) and lines[i + 1].startswith("getlocal ")
                        and lines[i + 2] == "setproperty {pkg:}::[]"
                        and not targets & {i + 1, i + 2}
                        and not handlers & {i + 1, i + 2})
        if direct_read or direct_write:
            changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_integral_modulo_convert(lines, exceptions, slot_context=None):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    changed: dict[int, str | None] = {}
    integer_producers = INT_OPS | {"convert_i", "convert_u", "coerce_i", "coerce_u"}
    for i in range(3, len(lines)):
        if lines[i] != "convert_i" or lines[i - 1] != "modulo":
            continue
        divisor = integer_literal(lines[i - 2])
        if divisor is None or not 0 < divisor <= 0x7FFFFFFF:
            continue
        producer = lines[i - 3]
        head = producer.partition(" ")[0]
        integral = (head in integer_producers or integer_literal(producer) is not None
                    or _typed_read(producer, slot_context) in {"pkg:::int", "pkg:::uint"})
        if (integral and not (targets | handlers) & {i - 2, i - 1, i}):
            changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_numeric_literal_context(lines, exceptions, ret, slot_context=None):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i, line in enumerate(lines):
        n = integer_literal(line)
        next_head, _, next_rest = lines[i + 1].partition(" ") if i + 1 < len(lines) else ("", "", "")
        if n is None and next_head in INT_OPS and line.startswith("pushdouble "):
            try:
                double_value = float(line.split(" ", 1)[1])
            except ValueError:
                double_value = float("nan")
            if (double_value.is_integer()
                    and -(2 ** 31) <= double_value <= 2 ** 32 - 1):
                changed[i] = numeric_literal_for_type(int(double_value), "pkg:::int")
            continue
        if n is None:
            continue
        if next_head in NUMERIC_OPS or next_head in NUMERIC_BRANCHES:
            changed[i] = f"pushdouble {float(n)!r}"
        elif next_head in INT_OPS and -(2 ** 31) <= n <= 2 ** 31 - 1:
            changed[i] = f"pushint {n}"
        elif lines[i + 1:i + 2] == ["returnvalue"]:
            changed[i] = numeric_literal_for_type(n, ret)
        elif next_head in ("setproperty", "initproperty"):
            typ = facts.SLOT_TYPES.get(next_rest, "")
            if (not typ and _typed_property_literal_owner(
                    lines, exceptions, i + 1, next_rest, "pkg:::Number", slot_context
            )):
                typ = "pkg:::Number"
            changed[i] = numeric_literal_for_type(n, typ)
        elif next_head == "constructprop":
            name, _, argc = next_rest.rpartition(" ")
            if argc.isdigit():
                params = facts.CTOR_PARAM_TYPES.get(name)
                arg_index = int(argc) - 1
                if params and 0 <= arg_index < len(params):
                    changed[i] = numeric_literal_for_type(n, params[arg_index])
        elif next_head in ("callproperty", "callproplex", "callpropvoid"):
            name, _, argc = next_rest.rpartition(" ")
            if argc.isdigit() and int(argc) > 0:
                params = facts.METHOD_PARAM_TYPES.get(name)
                arg_index = int(argc) - 1
                if params and 0 <= arg_index < len(params):
                    changed[i] = numeric_literal_for_type(n, params[arg_index])
        else:
            depth = 1
            j = i + 1
            while j < len(lines) and j not in targets:
                head, _, rest = lines[j].partition(" ")
                if head in {"multiply", "subtract", "divide", "modulo"} and depth <= 2:
                    changed[i] = numeric_literal_for_type(n, "pkg:::Number")
                    break
                if (head in NUMERIC_OPS and depth == 2
                        and lines[j - 1].split(" ", 1)[0] in NUMBER_RESULT_OPS):
                    changed[i] = numeric_literal_for_type(n, "pkg:::Number")
                    break
                if head in INT_OPS and depth <= 2:
                    changed[i] = numeric_literal_for_type(n, "pkg:::int")
                    break
                if head in {"dup", "swap", "returnvalue", "returnvoid", "throw"} or head.startswith(
                        ("if", "jump", "lookupswitch")):
                    break
                if head in ("callproperty", "callproplex", "callpropvoid"):
                    name, _, argc_text = rest.rpartition(" ")
                    if not argc_text.isdigit():
                        break
                    argc = int(argc_text)
                    if depth <= argc:
                        params = facts.METHOD_PARAM_TYPES.get(name)
                        arg_index = argc - depth
                        if params and 0 <= arg_index < len(params):
                            changed[i] = numeric_literal_for_type(n, params[arg_index])
                        break
                    consumed = argc + 1
                    if depth <= consumed:
                        break
                    depth += -(argc + 1) if head == "callpropvoid" else -argc
                    j += 1
                    continue
                if head in ("getlex", "findpropstrict", "findproperty", "getlocal", "getglobalscope",
                            "getscopeobject", "getouterscope", "newfunction") or head in STACK_PUSH_OPS:
                    depth += 1
                elif head in ("coerce", "coerce_a", "coerce_b", "coerce_d", "coerce_i", "coerce_s",
                              "coerce_u", "coerce_o", "convert_b", "convert_d", "convert_i", "convert_o",
                              "convert_s", "convert_u", "astype", "astypelate", "checkfilter", "not",
                              "negate", "negate_i", "increment", "increment_i", "decrement", "decrement_i",
                              "bitnot", "getproperty"):
                    if depth <= 1:
                        break
                elif head in ("add", "subtract", "multiply", "divide", "modulo", "lshift", "rshift",
                              "urshift", "bitand", "bitor", "bitxor", "equals", "strictequals", "lessthan",
                              "lessequals", "greaterthan", "greaterequals", "instanceof", "istype",
                              "istypelate", "in", "add_i", "subtract_i", "multiply_i"):
                    if depth <= 2:
                        break
                    depth -= 1
                elif head in ("setlocal", "pop", "pushscope"):
                    if depth <= 1:
                        break
                    depth -= 1
                elif head in ("kill", "inclocal", "declocal", "inclocal_i", "declocal_i"):
                    pass
                elif head in ("applytype", "construct", "call", "newarray", "newobject") and rest.isdigit():
                    count = int(rest)
                    consumed = (count + 1 if head in ("applytype", "construct", "call")
                                else count if head == "newarray" else count * 2)
                    if depth <= consumed:
                        break
                    depth += 1 - consumed
                elif head == "constructprop" and rest.rpartition(" ")[2].isdigit():
                    name, _, argc_text = rest.rpartition(" ")
                    argc = int(argc_text)
                    if depth <= argc:
                        params = facts.CTOR_PARAM_TYPES.get(name)
                        arg_index = argc - depth
                        if params and 0 <= arg_index < len(params):
                            changed[i] = numeric_literal_for_type(n, params[arg_index])
                        break
                    consumed = argc + 1
                    if depth <= consumed:
                        break
                    depth += 1 - consumed
                else:
                    break
                j += 1
    changed = {i: v for i, v in changed.items() if v is not None and lines[i] != v}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

CALL_ARGUMENT_CONVERSIONS = {
    "coerce_s": "pkg:::String",
    "convert_d": "pkg:::Number",
    "convert_i": "pkg:::int",
    "convert_u": "pkg:::uint",
}

def rule_string_call_argument_coerce(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i, line in enumerate(lines):
        expected = CALL_ARGUMENT_CONVERSIONS.get(line)
        if expected is None or i in targets:
            continue
        pair = False
        if line != "coerce_s":
            pair = (line in ("convert_i", "convert_u") and i >= 2 and lines[i - 1] == "convert_d"
                    and i - 1 not in targets)
            read = lines[i - 2 if pair else i - 1] if i >= (2 if pair else 1) else ""
            previous = read.partition(" ")[0]
            plain_read = (previous in ("getlocal", "getlex", "getslot")
                          or (previous == "getproperty" and "[]" not in read))
            if not (plain_read or (line == "convert_d" and previous in ("convert_u", "convert_i"))):
                continue
        depth = 1
        j = i + 1
        while j < len(lines) and j not in targets:
            head, _, rest = lines[j].partition(" ")
            if head in {"dup", "swap", "returnvalue", "returnvoid", "throw"} or head.startswith(
                    ("if", "jump", "lookupswitch")):
                break
            if head in ("callproperty", "callproplex", "callpropvoid"):
                name, _, argc_text = rest.rpartition(" ")
                if not argc_text.isdigit():
                    break
                argc = int(argc_text)
                if depth <= argc:
                    params = facts.METHOD_PARAM_TYPES.get(name)
                    arg_index = argc - depth
                    if params and 0 <= arg_index < len(params) and params[arg_index] == expected:
                        changed[i] = None
                        if pair:
                            changed[i - 1] = None
                    break
                consumed = argc + 1
                if depth <= consumed:
                    break
                depth += -(argc + 1) if head == "callpropvoid" else -argc
                j += 1
                continue
            if head in ("getlex", "findpropstrict", "findproperty", "getlocal", "getglobalscope",
                        "getscopeobject", "getouterscope", "newfunction") or head in STACK_PUSH_OPS:
                depth += 1
            elif lines[j] == "getproperty {pkg:}::[]":
                if depth <= 2:
                    break
                depth -= 1
            elif head in ("coerce", "coerce_a", "coerce_b", "coerce_d", "coerce_i", "coerce_s",
                          "coerce_u", "coerce_o", "convert_b", "convert_d", "convert_i", "convert_o",
                          "convert_s", "convert_u", "astype", "astypelate", "checkfilter", "not",
                          "negate", "negate_i", "increment", "increment_i", "decrement", "decrement_i",
                          "bitnot", "getproperty"):
                if depth <= 1:
                    break
            elif head in ("add", "subtract", "multiply", "divide", "modulo", "lshift", "rshift",
                          "urshift", "bitand", "bitor", "bitxor", "equals", "strictequals", "lessthan",
                          "lessequals", "greaterthan", "greaterequals", "instanceof", "istype",
                          "istypelate", "in", "add_i", "subtract_i", "multiply_i"):
                if depth <= 2:
                    break
                depth -= 1
            elif head in ("setlocal", "pop", "pushscope"):
                if depth <= 1:
                    break
                depth -= 1
            elif head in ("kill", "inclocal", "declocal", "inclocal_i", "declocal_i"):
                pass
            elif head in ("applytype", "construct", "call", "newarray", "newobject") and rest.isdigit():
                count = int(rest)
                consumed = (count + 1 if head in ("applytype", "construct", "call")
                            else count if head == "newarray" else count * 2)
                if depth <= consumed:
                    break
                depth += 1 - consumed
            elif head == "constructprop" and rest.rpartition(" ")[2].isdigit():
                name, _, argc_text = rest.rpartition(" ")
                argc = int(argc_text)
                if depth <= argc:
                    params = facts.CTOR_PARAM_TYPES.get(name)
                    arg_index = argc - depth
                    if params and 0 <= arg_index < len(params) and params[arg_index] == expected:
                        changed[i] = None
                        if pair:
                            changed[i - 1] = None
                    break
                consumed = argc + 1
                if depth <= consumed:
                    break
                depth -= argc
            else:
                break
            j += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _numeric_owner(typ: str | None, side: str = "i") -> tuple[str, str] | None:
    if not typ or typ in abc_norm.VALUE_TYPES or typ in {"*", "pkg:::void", "pkg:::String", "pkg:::Object"}:
        return None
    return typ, side

def rule_numeric_owner_call(lines, exceptions, param_types=None, slot_context=None):
    targets = branch_targets(lines, exceptions)
    base_locals: dict[str, tuple[str, str] | None] = {
        str(i + 1): _numeric_owner(typ) for i, typ in enumerate(param_types or [])
    }
    if slot_context:
        base_locals["0"] = (class_qname(slot_context[0]), slot_context[1])
    locals_ = dict(base_locals)
    stack: list[tuple[tuple[str, str] | None, int | None]] = []
    changed: dict[int, str] = {}

    def reset_flow() -> None:
        stack.clear()
        locals_.clear()

    for i, line in enumerate(lines):
        if i in targets:
            reset_flow()
        head, _, rest = line.partition(" ")
        if head == "getlocal":
            stack.append((locals_.get(rest), None))
        elif head == "setlocal":
            owner, _literal = stack.pop() if stack else (None, None)
            locals_[rest] = owner
        elif head == "kill":
            locals_.pop(rest, None)
        elif head == "getlex":
            typ = _typed_read(line, slot_context)
            owner = _numeric_owner(typ)
            if owner is None and rest in facts.CONSTRUCTIBLE_CLASSES:
                owner = (rest, "s")
            stack.append((owner, None))
        elif head in ("findpropstrict", "findproperty", "getglobalscope", "getscopeobject", "getouterscope"):
            stack.append((None, None))
        elif head in STACK_PUSH_OPS:
            stack.append((None, i if integer_literal(line) is not None else None))
        elif head == "getproperty":
            if not stack:
                reset_flow()
                continue
            receiver = stack.pop()[0]
            typ = _typed_read(line, slot_context)
            if typ is None and slot_context and receiver == (class_qname(slot_context[0]), slot_context[1]):
                typ = facts.CLASS_READ_SLOT_TYPES.get((*slot_context, rest))
            stack.append((_numeric_owner(typ), None))
        elif head in ("coerce", "astype"):
            if not stack:
                reset_flow()
                continue
            _owner, literal = stack.pop()
            stack.append((_numeric_owner(rest), literal))
        elif head in ("coerce_a", "coerce_b", "coerce_d", "coerce_i", "coerce_s", "coerce_u", "coerce_o",
                      "convert_b", "convert_d", "convert_i", "convert_o", "convert_s", "convert_u", "checkfilter",
                      "not", "negate", "negate_i", "increment", "increment_i", "decrement", "decrement_i", "bitnot"):
            if not stack:
                reset_flow()
        elif head in ("callproperty", "callproplex", "callpropvoid"):
            name, _, argc_text = rest.rpartition(" ")
            if not argc_text.isdigit() or len(stack) < int(argc_text) + 1:
                reset_flow()
                continue
            argc = int(argc_text)
            args = stack[-argc:] if argc else []
            receiver = stack[-argc - 1][0]
            del stack[-argc - 1:]
            declared = None
            arity_matches = False
            if receiver:
                owner_key = (*receiver, name)
                declared = facts.OWNER_METHOD_PARAM_TYPES.get(owner_key)
                if declared is not None:
                    fixed_arity = facts.OWNER_METHOD_FIXED_ARITIES.get(owner_key)
                    arity_matches = bool(
                        fixed_arity
                        and fixed_arity[1] == len(declared)
                        and fixed_arity[0] <= argc <= fixed_arity[1]
                    )
                else:
                    declared = abc_norm.NATIVE_OWNER_METHOD_PARAM_TYPES.get(owner_key)
                    arity_matches = bool(declared and len(declared) == argc)
            if arity_matches:
                for arg_index, (_owner, literal_index) in enumerate(args):
                    if literal_index is None:
                        continue
                    literal = integer_literal(lines[literal_index])
                    canonical_literal = (
                        numeric_owner_literal_for_type(literal, declared[arg_index])
                        if literal is not None else None
                    )
                    if canonical_literal and canonical_literal != lines[literal_index]:
                        changed[literal_index] = canonical_literal
            if head != "callpropvoid":
                stack.append((None, None))
        elif head == "constructprop" and rest.rpartition(" ")[2].isdigit():
            name, _, argc_text = rest.rpartition(" ")
            argc = int(argc_text)
            if len(stack) < argc + 1:
                reset_flow()
                continue
            del stack[-argc - 1:]
            stack.append((_numeric_owner(name), None))
        elif head in ("add", "subtract", "multiply", "divide", "modulo", "lshift", "rshift", "urshift",
                      "bitand", "bitor", "bitxor", "equals", "strictequals", "lessthan", "lessequals",
                      "greaterthan", "greaterequals", "instanceof", "istype", "istypelate", "in", "add_i",
                      "subtract_i", "multiply_i"):
            if len(stack) < 2:
                reset_flow()
                continue
            del stack[-2:]
            stack.append((None, None))
        elif head in ("pop", "pushscope"):
            if stack:
                stack.pop()
            else:
                reset_flow()
        elif head in ("returnvalue", "returnvoid", "throw") or head.startswith(("if", "jump", "lookupswitch")):
            reset_flow()
        else:
            reset_flow()
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

STRING_BUILTIN_NS = "ns:http://adobe.com/AS3/2006/builtin::"
