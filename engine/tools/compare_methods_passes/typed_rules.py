from __future__ import annotations

import re

from . import abc_norm, core_rules, facts
from .abc_norm import _operand, _pairs, _rebuild, branch_edges, branch_targets, exception_targets, is_qname
from .core_rules import _callproperty, _depths_before_index, _one_label, _stack_delta, is_type
from .facts import _class_key_from_qname, _constructed_map_type, _typed_read


STRING_BUILTIN_NAMES = {core_rules.STRING_BUILTIN_NS + name: ret for name, ret in facts.STRING_BUILTIN_RETURNS.items()}

def rule_init_set(lines, exceptions):
    changed = {i: "setproperty " + line.split(" ", 1)[1] for i, line in enumerate(lines)
               if line.startswith("initproperty ") and is_qname(line.split(" ", 1)[1])
               and line.split(" ", 1)[1] not in facts.CONSTS}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_as3_index(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {core_rules.AS3_HELPER_QNAME}" or i in changed:
            i += 1
            continue
        depth = 1
        j = i + 1
        while j < len(lines):
            if j in targets:
                break
            call = _callproperty(lines[j])
            if call in (("pkg:::index", 2), ("pkg:::indexValue", 2)) and depth == 3:
                changed[i] = None
                changed[j] = "getproperty {pkg:}::[]"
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

def rule_as3_set_index(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i < len(lines):
        if lines[i] != f"getlex {core_rules.AS3_HELPER_QNAME}" or i in changed:
            i += 1
            continue
        depth = 1
        j = i + 1
        while j < len(lines):
            if j in targets:
                break
            head, _, rest = lines[j].partition(" ")
            name, _, argc = rest.rpartition(" ")
            if (head == "callpropvoid" and name in ("pkg:::setIndex", "pkg:::setIndexValue")
                    and argc == "3" and depth == 4):
                changed[i] = None
                changed[j] = "setproperty {pkg:}::[]"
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

def rule_as3_has_key_stringmap(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 4 < len(lines):
        key = lines[i + 3]
        if (lines[i] == f"getlex {core_rules.AS3_HELPER_QNAME}"
                and lines[i + 1] == "getlex pkg:haxe.ds::StringMap"
                and lines[i + 2] == "getproperty pkg:::reserved"
                and _callproperty(lines[i + 4]) == ("pkg:::hasKey", 2)
                and (key.startswith(abc_norm.PURE_PUSH) or key in abc_norm.PURE_PUSH_BARE)
                and not targets & {i + 1, i + 2, i + 3, i + 4}):
            changed.update({i: key, i + 3: "in", i + 4: None})
            i += 5
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

IMAP_METHODS = {"method_65", "remove", "keys", "method_4935", "exists"}

def rule_haxe_imap_namespace(lines, exceptions):
    changed: dict[int, str] = {}
    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head not in ("callproperty", "callpropvoid"):
            continue
        name, _, argc = rest.rpartition(" ")
        if not name.startswith("ns:haxe:IMap::"):
            continue
        local = name.rsplit("::", 1)[-1]
        if local in IMAP_METHODS:
            changed[i] = f"{head} pkg:::{local} {argc}"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_interface_namespace_call(lines, exceptions):
    changed: dict[int, str] = {}
    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head not in ("callproperty", "callproplex", "callpropvoid"):
            continue
        name, _, argc = rest.rpartition(" ")
        public = facts.INTERFACE_METHOD_CALLS.get(name)
        if public:
            changed[i] = f"{head} {public} {argc}"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_interface_call_return_convert(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 1):
        head, _, rest = lines[i].partition(" ")
        if head not in ("callproperty", "callproplex") or i + 1 in targets:
            continue
        name, _, _argc = rest.rpartition(" ")
        ret = facts.INTERFACE_METHOD_RETURNS.get(name)
        if ret and conversion_type(lines[i + 1]) == ret:
            changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_method_call_return_convert(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 1):
        head, _, rest = lines[i].partition(" ")
        if head not in ("callproperty", "callproplex") or i + 1 in targets:
            continue
        name, _, _argc = rest.rpartition(" ")
        ret = facts.METHOD_RETURNS.get(name)
        if not ret or ret == "*":
            continue
        conv = conversion_type(lines[i + 1])
        if conv == ret or (ret not in abc_norm.VALUE_TYPES and lines[i + 1] == "coerce pkg:::Object"):
            changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_nullable_call_branch_coerce(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    handlers = exception_targets(exceptions)
    changed: dict[int, str | None] = {}
    incoming: dict[int, list[int]] = {}
    for index, text in enumerate(lines):
        if text.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            for label in abc_norm.LABEL.findall(text):
                incoming.setdefault(int(label), []).append(index)

    for join, line in enumerate(lines):
        typ = _operand(line, "coerce")
        if not typ or typ in abc_norm.VALUE_TYPES or join < 5 or join in handlers:
            continue
        call = _callproperty(lines[join - 1])
        if not call or facts.METHOD_RETURNS.get(call[0]) != typ:
            continue
        join_incoming = incoming.get(join, [])
        jumps = [source for source in join_incoming if lines[source] == f"jump L{join}"]
        if len(jumps) != 1 or join_incoming != jumps:
            continue
        jump = jumps[0]
        branch = jump - 2
        call_start = jump + 1
        if (branch < 0 or lines[jump - 1] != "pushnull"
                or not lines[branch].startswith("if")
                or _one_label(lines[branch]) != call_start
                or incoming.get(call_start, []) != [branch]
                or handlers & set(range(branch, join + 1))):
            continue
        if targets & set(range(call_start + 1, join)):
            continue
        depth = 0
        safe = True
        for index in range(call_start, join):
            head = lines[index].split(" ", 1)[0]
            if head.startswith(("if", "jump", "lookupswitch")) or head in {"throw", "returnvalue", "returnvoid"}:
                safe = False
                break
            delta = _stack_delta(lines[index])
            if delta is None:
                safe = False
                break
            depth += delta
            if depth < 1:
                safe = False
                break
        if safe and depth == 1:
            changed[join] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_private_member_namespace(lines, exceptions, slot_context=None):
    if not slot_context:
        return (lines, exceptions), False
    cls, side = slot_context
    changed: dict[int, str] = {}
    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if rest.startswith("private::"):
            local = rest.split(" ", 1)[0].rsplit("::", 1)[-1]
            if ((cls, side, local) in facts.PRIVATE_MEMBER_LOCALS
                    and (cls, side, local) not in facts.PUBLIC_MEMBER_LOCALS):
                changed[i] = line.replace(f"private::{local}", f"pkg:::{local}", 1)
            elif head in {"findpropstrict", "findproperty", "getlex", "constructprop",
                          "constructsuper", "coerce", "astype", "callproperty",
                          "callproplex", "callpropvoid"} and (cls, local) in facts.FILE_PRIVATE_CLASS_LOCALS:
                changed[i] = line.replace(f"private::{local}", f"pkg:::{local}", 1)
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _converted_stack_type(line: str) -> str | None:
    if line == "convert_s" or line == "coerce_s":
        return "pkg:::String"
    if line == "convert_d" or line == "coerce_d":
        return "pkg:::Number"
    if line == "convert_i" or line == "coerce_i":
        return "pkg:::int"
    if line == "convert_u" or line == "coerce_u":
        return "pkg:::uint"
    if line == "convert_b" or line == "coerce_b":
        return "pkg:::Boolean"
    typ = _operand(line, "coerce") or _operand(line, "astype")
    return typ if typ and is_type(typ) else None

def _string_param_locals(param_types=None) -> dict[str, tuple[str, bool]]:
    return {
        str(i + 1): (typ, False)
        for i, typ in enumerate(param_types or [])
        if typ == "pkg:::String"
    }

def _std_string_expr_type(lines: list[str], param_types=None,
                          slot_context: tuple[str, str] | None = None,
                          local_facts: dict[str, tuple[str | None, bool]] | None = None
                          ) -> tuple[str | None, bool] | None:
    locals_: dict[str, tuple[str | None, bool]] = _string_param_locals(param_types)
    if local_facts:
        locals_.update(local_facts)
    stack: list[tuple[str | None, bool]] = []
    for line in lines:
        head, _, rest = line.partition(" ")
        if head == "getlocal":
            stack.append(locals_.get(rest, (None, False)))
        elif line == "pushnull":
            stack.append(("null", False))
        elif line.startswith("pushstring "):
            stack.append(("pkg:::String", True))
        elif head in core_rules.STACK_PUSH_OPS:
            stack.append((None, line not in {"pushnull", "pushundefined"}))
        elif head == "getlex":
            stack.append((_typed_read(line, slot_context), False))
        elif head == "getproperty":
            if not stack:
                return None
            stack.pop()
            stack.append((_typed_read(line, slot_context), False))
        elif head in ("coerce_s", "convert_s"):
            if not stack:
                return None
            typ, nonnull = stack.pop()
            stack.append(("pkg:::String", head == "convert_s" or (typ == "pkg:::String" and nonnull)))
        elif head == "coerce":
            if not stack:
                return None
            typ = rest if is_type(rest) else None
            _old_typ, nonnull = stack.pop()
            stack.append((typ, nonnull and typ == _old_typ))
        elif head == "callproperty":
            call = _callproperty(line)
            if call is None or len(stack) < call[1] + 1:
                return None
            name, argc = call
            args = [stack.pop() for _ in range(argc)]
            receiver_type, _receiver_nonnull = stack.pop()
            ret = STRING_BUILTIN_NAMES.get(name)
            if ret == "pkg:::String" and receiver_type == "pkg:::String":
                stack.append(("pkg:::String", True))
            elif ret:
                stack.append((ret, True))
            else:
                stack.append((None, False))
        else:
            return None
    return stack[0] if len(stack) == 1 else None

def rule_std_string_known_string(lines, exceptions, param_types=None, slot_context=None):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    param_locals = _string_param_locals(param_types)
    locals_: dict[str, tuple[str | None, bool]] = dict(param_locals)
    stack: list[tuple[str | None, bool]] = []

    def clear_flow_facts() -> None:
        stack.clear()
        locals_.clear()
        locals_.update(param_locals)

    def push_unknown(delta: int) -> None:
        if delta > 0:
            stack.extend([(None, False)] * delta)
        elif delta < 0:
            if len(stack) >= -delta:
                del stack[delta:]
            else:
                stack.clear()

    def apply_fact(line: str) -> None:
        head, _, rest = line.partition(" ")
        if head == "getlocal":
            stack.append(locals_.get(rest, (None, False)))
        elif line == "pushnull":
            stack.append(("null", False))
        elif line.startswith("pushstring "):
            stack.append(("pkg:::String", True))
        elif head in core_rules.STACK_PUSH_OPS:
            stack.append((None, line not in {"pushnull", "pushundefined"}))
        elif head == "getlex":
            stack.append((_typed_read(line, slot_context), False))
        elif head == "getproperty":
            if stack:
                stack.pop()
                stack.append((_typed_read(line, slot_context), False))
            else:
                stack.clear()
        elif head in ("coerce_s", "convert_s"):
            if stack:
                typ, nonnull = stack.pop()
                stack.append(("pkg:::String", head == "convert_s" or (typ == "pkg:::String" and nonnull)))
            else:
                stack.clear()
        elif head == "coerce":
            if stack:
                typ = rest if is_type(rest) else None
                old_typ, nonnull = stack.pop()
                stack.append((typ, nonnull and typ == old_typ))
            else:
                stack.clear()
        elif head == "dup":
            stack.append(stack[-1] if stack else (None, False))
        elif head == "swap":
            if len(stack) >= 2:
                stack[-1], stack[-2] = stack[-2], stack[-1]
            else:
                stack.clear()
        elif head == "setlocal":
            locals_[rest] = stack.pop() if stack else (None, False)
        elif head == "kill":
            locals_.pop(rest, None)
        elif head == "callproperty":
            call = _callproperty(line)
            if call is None or len(stack) < call[1] + 1:
                stack.clear()
                return
            name, argc = call
            for _ in range(argc):
                stack.pop()
            receiver_type, _receiver_nonnull = stack.pop()
            ret = STRING_BUILTIN_NAMES.get(name)
            if ret == "pkg:::String" and receiver_type == "pkg:::String":
                stack.append(("pkg:::String", True))
            elif ret:
                stack.append((ret, True))
            else:
                stack.append((None, False))
        elif head == "callpropvoid":
            call = _callproperty(line)
            if call is None or len(stack) < call[1] + 1:
                stack.clear()
                return
            del stack[-(call[1] + 1):]
        else:
            delta = _stack_delta(line)
            if delta is None:
                stack.clear()
            else:
                push_unknown(delta)

    def only_expected_guard_targets(start: int, true_target: int, end_target: int) -> bool:
        guarded = set(range(start + 1, start + 8))
        for src, line in enumerate(lines):
            head = line.split(" ", 1)[0]
            if not head.startswith(("if", "jump", "lookupswitch")):
                continue
            for text in abc_norm.LABEL.findall(line):
                target = int(text)
                if target not in guarded:
                    continue
                if src == start + 2 and target == true_target:
                    continue
                return False
        for exc in exceptions:
            for text in abc_norm.LABEL.findall(exc):
                if int(text) in guarded:
                    return False
        return lines[start + 4] == f"jump L{end_target}"

    def inline_std_string_local(start: int) -> str | None:
        if start + 7 >= len(lines):
            return None
        head, _, reg = lines[start].partition(" ")
        if head != "getlocal" or locals_.get(reg) != ("pkg:::String", True):
            return None
        if (lines[start + 1] != "pushnull"
                or lines[start + 2] != f"ifne L{start + 5}"
                or lines[start + 3] != "pushstring 'null'"
                or lines[start + 5] != "pushstring ''"
                or lines[start + 6] != f"getlocal {reg}"
                or lines[start + 7] != "add"):
            return None
        if not only_expected_guard_targets(start, start + 5, start + 9):
            return None
        return reg

    i = 0
    while i < len(lines):
        if i in targets:
            clear_flow_facts()
        head = lines[i].partition(" ")[0]
        if head.startswith("if") or head in {"jump", "lookupswitch", "throw", "returnvalue", "returnvoid"}:
            apply_fact(lines[i])
            clear_flow_facts()
            i += 1
            continue
        inline_reg = inline_std_string_local(i)
        if inline_reg is not None:
            for j in range(i + 1, i + 8):
                changed[j] = None
            apply_fact(lines[i])
            i += 8
            continue
        if lines[i] != "getlex pkg:::Std" or i in targets:
            apply_fact(lines[i])
            i += 1
            continue
        depth = 1
        j = i + 1
        while j < len(lines):
            if j in targets:
                break
            call = _callproperty(lines[j])
            if call == ("pkg:::string", 1) and depth == 2:
                fact = _std_string_expr_type(lines[i + 1:j], param_types, slot_context, locals_)
                if fact == ("pkg:::String", True):
                    changed[i] = None
                    changed[j] = None
                    break
            delta = _stack_delta(lines[j])
            if delta is None:
                break
            depth += delta
            if depth < 1:
                break
            j += 1
        else:
            pass
        apply_fact(lines[i])
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_string_builtin_namespace_call(lines, exceptions, param_types=None, slot_context=None):
    targets = branch_targets(lines, exceptions)
    params = param_types or []
    locals_: dict[str, str] = {
        str(i + 1): typ for i, typ in enumerate(params) if typ == "pkg:::String"
    }
    stack: list[str | None] = []
    changed: dict[int, str] = {}

    def pop() -> str | None:
        return stack.pop() if stack else None

    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head == "getlocal":
            stack.append(locals_.get(rest))
        elif head == "setlocal":
            locals_[rest] = pop()
        elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            locals_.pop(rest, None)
        elif head in ("getlex", "findpropstrict", "findproperty", "getglobalscope", "getscopeobject",
                      "getouterscope", "newfunction") or head in core_rules.STACK_PUSH_OPS:
            stack.append("pkg:::String" if head == "pushstring" else _typed_read(line, slot_context))
        elif head == "getproperty":
            if stack:
                stack[-1] = _typed_read(line, slot_context)
        elif head in ("coerce", "coerce_s", "coerce_d", "coerce_i", "coerce_u", "coerce_b", "astype",
                      "convert_s", "convert_d", "convert_i", "convert_u", "convert_b"):
            if stack:
                stack[-1] = _converted_stack_type(line)
        elif head == "dup":
            stack.append(stack[-1] if stack else None)
        elif head == "swap":
            if len(stack) >= 2:
                stack[-1], stack[-2] = stack[-2], stack[-1]
            else:
                stack.clear()
        elif head in ("callproperty", "callproplex", "callpropvoid"):
            name, _, argc_text = rest.rpartition(" ")
            argc = int(argc_text) if argc_text.isdigit() else -1
            receiver_index = len(stack) - argc - 1
            receiver = stack[receiver_index] if argc >= 0 and receiver_index >= 0 else None
            local = name[len(core_rules.STRING_BUILTIN_NS):] if name.startswith(core_rules.STRING_BUILTIN_NS) else None
            if (local in facts.STRING_BUILTIN_RETURNS and receiver == "pkg:::String" and i not in targets):
                changed[i] = f"{head} pkg:::{local} {argc}"
                name = f"pkg:::{local}"
            if argc >= 0 and len(stack) >= argc + 1:
                del stack[-(argc + 1):]
                if head != "callpropvoid":
                    stack.append(facts.STRING_BUILTIN_RETURNS.get(name.rsplit("::", 1)[-1]))
            else:
                stack.clear()
        else:
            delta = _stack_delta(line)
            if delta is None:
                stack.clear()
            elif delta > 0:
                stack.extend([None] * delta)
            elif delta < 0:
                if len(stack) >= -delta:
                    del stack[delta:]
                else:
                    stack.clear()
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_builtin_call_object_coerce(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(len(lines) - 2):
        head, _, rest = lines[i].partition(" ")
        if head not in ("callproperty", "callproplex"):
            continue
        name, _, argc = rest.rpartition(" ")
        if (name == "pkg:::charCodeAt" and argc == "1" and lines[i + 1] == "coerce pkg:::Object"
                and lines[i + 2] in {"convert_i", "convert_u", "convert_d"} and i + 1 not in targets):
            changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_object_coerce_integral_convert(lines, exceptions):
    def match(a, b):
        if a == "coerce pkg:::Object" and (b in ("convert_i", "convert_u", "convert_b", "bitnot")
                                           or b in core_rules.INT_OPS):
            return None, b
    return _pairs(lines, exceptions, match, keep_second_target=True)

def rule_dup_setlocal(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str] = {}
    for i in range(len(lines) - 1):
        if lines[i] == "dup" and lines[i + 1].startswith("setlocal ") and i + 1 not in targets:
            reg = lines[i + 1].split(" ", 1)[1]
            changed[i] = f"setlocal {reg}"
            changed[i + 1] = f"getlocal {reg}"
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def conversion_type(line: str) -> str | None:
    if line in core_rules.CONVERT_FOR_RETURN:
        return core_rules.CONVERT_FOR_RETURN[line]
    if line == "coerce_s":
        return "pkg:::String"
    typ = _operand(line, "coerce")
    return typ if typ and is_type(typ) else None

def _scoped_setproperty_object(lines: list[str], exceptions: list[str], set_index: int, name: str) -> bool:
    targets = branch_targets(lines, exceptions)
    for j in range(max(0, set_index - 40), set_index):
        if lines[j] not in {f"findpropstrict {name}", f"findproperty {name}", "getlocal 0"}:
            continue
        if targets & set(range(j + 1, set_index)):
            continue
        depth = 0
        ok = True
        for k in range(j, set_index):
            delta = _stack_delta(lines[k])
            if delta is None:
                ok = False
                break
            depth += delta
            if k < set_index - 1 and depth < 1:
                ok = False
                break
        if ok and depth == 2:
            return True
    if exceptions or set_index < 2:
        return False
    conversion_index = set_index - 1
    edges = branch_edges(lines)
    for j in range(max(0, set_index - 128), conversion_index):
        if lines[j] not in {f"findpropstrict {name}", f"findproperty {name}", "getlocal 0"}:
            continue
        start = j + 1
        if any((source < start or source >= conversion_index)
               for source, target in edges if start <= target <= conversion_index):
            continue
        internal_targets = {
            target for source, target in edges
            if start <= source < conversion_index and start <= target <= conversion_index
        }
        blocked = branch_targets(lines, exceptions) - internal_targets - {conversion_index}
        if _depths_before_index(lines, start, conversion_index, 1, blocked) == {2}:
            return True
    return False

def _typed_property_store_owner(lines: list[str], exceptions: list[str], set_index: int,
                                name: str, typ: str,
                                slot_context: tuple[str, str] | None) -> bool:
    if not slot_context or exceptions or set_index < 2:
        return False
    conversion_index = set_index - 1
    targets = branch_targets(lines, exceptions)
    edges = branch_edges(lines)
    for start in range(max(0, set_index - 128), conversion_index):
        if start in targets or not lines[start].startswith("getlex "):
            continue
        owner_type = _typed_read(lines[start], slot_context)
        cursor = start + 1
        while owner_type and cursor < conversion_index and lines[cursor].startswith("getproperty "):
            owner_class = _class_key_from_qname(owner_type)
            if owner_class is None:
                break
            property_name = lines[cursor].split(" ", 1)[1]
            owner_type = facts.CLASS_READ_SLOT_TYPES.get((owner_class, "i", property_name))
            cursor += 1
        if abc_norm.NATIVE_OWNER_PROPERTY_TYPES.get((owner_type, name)) != typ:
            continue
        if any((source < cursor or source >= conversion_index)
               for source, target in edges if cursor <= target <= conversion_index):
            continue
        internal_targets = {
            target for source, target in edges
            if cursor <= source < conversion_index and cursor <= target <= conversion_index
        }
        blocked = targets - internal_targets - {conversion_index}
        if _depths_before_index(lines, cursor, conversion_index, 1, blocked) == {2}:
            return True
    return False

def rule_typed_property_assignment_convert(lines, exceptions, slot_context=None):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(1, len(lines)):
        head, _, name = lines[i].partition(" ")
        if head not in ("setproperty", "initproperty") or not is_qname(name):
            continue
        typ = conversion_type(lines[i - 1])
        if not typ:
            continue
        if facts.SLOT_TYPES.get(name) == typ:
            changed[i - 1] = None
            continue
        if (slot_context and facts.CLASS_SLOT_TYPES.get((*slot_context, name)) == typ
                and _scoped_setproperty_object(lines, exceptions, i, name)):
            changed[i - 1] = None
            continue
        if _typed_property_store_owner(lines, exceptions, i, name, typ, slot_context):
            changed[i - 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_typed_property_read_cast(lines, exceptions, slot_context=None):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(1, len(lines) - 1):
        typ = _operand(lines[i], "astype")
        prev_head, _, name = lines[i - 1].partition(" ")
        if (typ and typ not in abc_norm.VALUE_TYPES and prev_head == "getproperty" and is_qname(name)
                and facts.SLOT_TYPES.get(name) == typ and lines[i + 1] == f"coerce {typ}" and i not in targets):
            changed[i] = None
        if (typ and typ not in abc_norm.VALUE_TYPES and prev_head == "getlex" and is_qname(name)
                and lines[i + 1] == f"coerce {typ}" and i not in targets):
            slot_type = facts.READ_SLOT_TYPES.get(name)
            if slot_type is None and slot_context:
                slot_type = facts.CLASS_READ_SLOT_TYPES.get((*slot_context, name))
            if slot_type == typ:
                changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_typed_property_read_coerce(lines, exceptions, slot_context=None):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(1, len(lines)):
        if i in targets:
            continue
        typ = _operand(lines[i], "coerce")
        if not typ or typ in abc_norm.VALUE_TYPES:
            continue
        prev = lines[i - 1]
        if prev.startswith("getproperty "):
            name = prev.split(" ", 1)[1]
            slot_type = facts.SLOT_TYPES.get(name)
            if slot_type and slot_type not in abc_norm.VALUE_TYPES and (slot_type == typ or typ == "pkg:::Object"):
                changed[i] = None
        elif prev.startswith("getlex "):
            name = prev.split(" ", 1)[1]
            slot_type = facts.READ_SLOT_TYPES.get(name)
            if slot_type is None and slot_context:
                slot_type = facts.CLASS_READ_SLOT_TYPES.get((*slot_context, name))
            if slot_type and slot_type not in abc_norm.VALUE_TYPES and (slot_type == typ or typ == "pkg:::Object"):
                changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _constructed_vector_type(lines: list[str], index: int) -> str | None:
    if index < 3 or not lines[index].startswith("construct "):
        return None
    if (lines[index - 3] == "getlex pkg:__AS3__.vec::Vector"
            and lines[index - 2].startswith("getlex ")
            and lines[index - 1] == "applytype 1"):
        typ = lines[index - 2].split(" ", 1)[1]
        if is_type(typ):
            return f"pkg:__AS3__.vec::Vector.<{typ}>"
    return None

def rule_constructed_value_coerce(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    for i in range(1, len(lines)):
        typ = _operand(lines[i], "coerce")
        if not typ or typ in abc_norm.VALUE_TYPES or i in targets:
            continue
        prev = lines[i - 1]
        if prev.startswith("constructprop "):
            name, _, argc = prev.split(" ", 1)[1].rpartition(" ")
            if argc.isdigit() and name == typ and name not in facts.SHADOWED and (
                    name in facts.CONSTRUCTIBLE_CLASSES or name.startswith("pkg:flash.")):
                changed[i] = None
            elif typ == "pkg:haxe::IMap" and name in abc_norm.MAP_BACKING_CLASSES:
                changed[i] = None
        elif _constructed_vector_type(lines, i - 1) == typ:
            changed[i] = None
        elif typ == "pkg:::Function" and prev.startswith("newfunction "):
            changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

VECTOR_COERCE_RE = re.compile(r"^coerce pkg:__AS3__\.vec::Vector\.<(.+)>$")

def vector_element_type_from_read(line: str, slot_context: tuple[str, str] | None = None) -> str | None:
    if line.startswith("getproperty "):
        typ = facts.SLOT_TYPES.get(line.split(" ", 1)[1])
    elif line.startswith("getlex "):
        name = line.split(" ", 1)[1]
        typ = facts.READ_SLOT_TYPES.get(name)
        if typ is None and slot_context:
            typ = facts.CLASS_READ_SLOT_TYPES.get((*slot_context, name))
    else:
        typ = None
    if not typ:
        return None
    match = VECTOR_COERCE_RE.match("coerce " + typ)
    return match.group(1) if match else None

def map_backing_type_from_read(line: str) -> str | None:
    if line.startswith(("getproperty ", "getlex ")):
        return facts.MAP_BACKING_TYPES.get(line.split(" ", 1)[1])
    return None

def local_fact_reaches(edges: list[tuple[int, int]], targets: set[int], assigned: int, read: int) -> bool:
    edge_targets = {dst for _, dst in edges}
    if any(src < assigned < dst <= read for src, dst in edges):
        return False
    return not any(assigned < t <= read for t in targets if t not in edge_targets)

def rule_vector_index_coerce(lines, exceptions, slot_context=None, param_types=None):
    targets = branch_targets(lines, exceptions)
    edges = branch_edges(lines)
    local_types: dict[str, tuple[str, int]] = {}
    for register, param_type in enumerate(param_types or [], 1):
        if VECTOR_COERCE_RE.match("coerce " + param_type):
            local_types[str(register)] = (param_type, -1)
    stack: list[str | None] = []
    changed: dict[int, str | None] = {}

    def pop() -> str | None:
        return stack.pop() if stack else None

    def vector_element(typ: str | None) -> str | None:
        match = VECTOR_COERCE_RE.match("coerce " + typ) if typ else None
        return match.group(1) if match else None

    for i, line in enumerate(lines):
        if i in targets:
            stack.clear()
        head, _, rest = line.partition(" ")
        if head == "getlocal":
            known = local_types.get(rest)
            if known and local_fact_reaches(edges, targets, known[1], i):
                stack.append(known[0])
            else:
                stack.append(None)
        elif head == "setlocal":
            typ = pop()
            if typ is None and i > 0 and VECTOR_COERCE_RE.match(lines[i - 1]):
                typ = lines[i - 1].split(" ", 1)[1]
            if typ is not None:
                local_types[rest] = (typ, i)
            else:
                local_types.pop(rest, None)
        elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            local_types.pop(rest, None)
        elif head == "getlex":
            stack.append(_typed_read(line, slot_context))
        elif head in {"findpropstrict", "findproperty", "getglobalscope", "getscopeobject",
                      "getouterscope", "newfunction"}:
            stack.append(None)
        elif head in core_rules.STACK_PUSH_OPS:
            stack.append("pkg:::String" if head == "pushstring" else None)
        elif head == "getproperty":
            if rest == "{pkg:}::[]":
                pop()
                owner = pop()
                stack.append(vector_element(owner))
            else:
                owner = pop()
                typ = _typed_read(line, slot_context)
                if typ is None and owner:
                    owner_class = _class_key_from_qname(owner)
                    if owner_class:
                        typ = facts.CLASS_READ_SLOT_TYPES.get((owner_class, "i", rest))
                stack.append(typ)
        elif head in {"coerce", "astype"}:
            if (head == "coerce" and i > 0 and lines[i - 1] == "getproperty {pkg:}::[]" and stack
                    and stack[-1] == rest and i not in targets and i - 1 not in targets):
                changed[i] = None
            if stack:
                stack[-1] = rest if is_type(rest) else None
        elif head in {"coerce_s", "convert_s", "convert_d", "convert_i", "convert_u", "convert_b"}:
            typ = conversion_type(line)
            if (i > 0 and lines[i - 1] == "getproperty {pkg:}::[]" and stack
                    and stack[-1] == typ and i not in targets and i - 1 not in targets):
                changed[i] = None
            if stack:
                stack[-1] = typ
        elif head in {"coerce_a", "coerce_b", "coerce_d", "coerce_i", "coerce_u", "coerce_o",
                      "convert_o", "checkfilter", "not", "negate", "negate_i", "increment",
                      "increment_i", "decrement", "decrement_i", "bitnot"}:
            if stack:
                stack[-1] = None
        elif head in {"add", "subtract", "multiply", "divide", "modulo", "lshift", "rshift",
                      "urshift", "bitand", "bitor", "bitxor", "equals", "strictequals", "lessthan",
                      "lessequals", "greaterthan", "greaterequals", "instanceof", "istype", "istypelate",
                      "in", "add_i", "subtract_i", "multiply_i"}:
            if len(stack) < 2:
                stack.clear()
            else:
                del stack[-2:]
                stack.append(None)
        elif head in {"callproperty", "callproplex", "callpropvoid"}:
            call = _callproperty(line)
            if call is None or len(stack) < call[1] + 1:
                stack.clear()
            else:
                name, argc = call
                del stack[-(argc + 1):]
                if head != "callpropvoid":
                    stack.append(facts.METHOD_RETURNS.get(name))
        elif head == "dup" or head == "swap":
            stack.clear()
        else:
            stack.clear()
        if head.startswith(("if", "jump", "lookupswitch")) or head in {"returnvalue", "returnvoid", "throw"}:
            stack.clear()
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_typed_local_read_cast(lines, exceptions, param_types=None):
    targets = branch_targets(lines, exceptions)
    edges = branch_edges(lines)
    local_vectors: dict[str, tuple[str, int]] = {}
    local_types: dict[str, tuple[str, int]] = {
        str(register): (typ, -1)
        for register, typ in enumerate(param_types or [], 1)
        if typ not in abc_norm.VALUE_TYPES and typ != "*"
    }
    changed: dict[int, str | None] = {}

    def remember_type(reg: str, typ: str, index: int) -> None:
        if typ not in abc_norm.VALUE_TYPES:
            local_types[reg] = (typ, index)
        else:
            local_types.pop(reg, None)

    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head == "setlocal":
            previous = VECTOR_COERCE_RE.match(lines[i - 1]) if i > 0 else None
            if previous:
                local_vectors[rest] = (previous.group(1), i)
            elif i > 0 and (element_type := vector_element_type_from_read(lines[i - 1])):
                local_vectors[rest] = (element_type, i)
            else:
                local_vectors.pop(rest, None)

            assigned_type = conversion_type(lines[i - 1]) if i > 0 else None
            if assigned_type:
                remember_type(rest, assigned_type, i)
            elif i >= 3 and lines[i - 1] == "getproperty {pkg:}::[]" and lines[i - 3].startswith("getlocal "):
                source_reg = lines[i - 3].split(" ", 1)[1]
                known_vector = local_vectors.get(source_reg)
                if (known_vector and local_fact_reaches(edges, targets, known_vector[1], i)
                        and i - 2 not in targets and i - 1 not in targets):
                    remember_type(rest, known_vector[0], i)
                else:
                    local_types.pop(rest, None)
            else:
                local_types.pop(rest, None)
        elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            local_vectors.pop(rest, None)
            local_types.pop(rest, None)

        if (i + 2 < len(lines) and line.startswith("getlocal ") and lines[i + 1].startswith("astype ")
                and lines[i + 2] == "coerce " + lines[i + 1].split(" ", 1)[1] and i + 1 not in targets):
            reg = line.split(" ", 1)[1]
            typ = lines[i + 1].split(" ", 1)[1]
            known_type = local_types.get(reg)
            if known_type and known_type[0] == typ and local_fact_reaches(edges, targets, known_type[1], i + 1):
                changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

_UINT_STORE_CONSTANT_RE = re.compile(r"^push(?:byte|short|int|uint) (\d+)$")

def rule_uint_register_increment(lines, exceptions, param_types=None):
    params = list(param_types or [])
    sites = [
        i for i in range(len(lines) - 4)
        if lines[i].startswith("getlocal ")
        and lines[i + 1] == "pushint 1" and lines[i + 2] in ("add_i", "subtract_i") and lines[i + 3] == "convert_u"
        and lines[i + 4] == lines[i].replace("getlocal ", "setlocal ", 1)
    ]
    if not sites:
        return (lines, exceptions), False
    targets = branch_targets(lines, exceptions)
    proved: dict[str, bool] = {}

    def uint_register(reg: str) -> bool:
        if reg in proved:
            return proved[reg]
        ok = reg.isdigit() and reg != "0"
        index = int(reg) if ok else 0
        if ok and index <= len(params):
            ok = params[index - 1] == "pkg:::uint"
        first_use = None
        for i, line in enumerate(lines):
            if not ok:
                break
            head, _, rest = line.partition(" ")
            if head == "setlocal" and rest == reg:
                first_use = first_use or "set"
                previous = lines[i - 1] if i > 0 else ""
                ok = previous == "convert_u" or bool(_UINT_STORE_CONSTANT_RE.match(previous))
            elif head == "getlocal" and rest == reg:
                first_use = first_use or "get"
            elif (head in ("inclocal", "inclocal_i", "declocal", "declocal_i", "kill", "hasnext2")
                  and reg in rest.replace(",", " ").split()):
                ok = False
        if ok and index > len(params):
            ok = first_use == "set"
        proved[reg] = ok
        return ok

    changed: dict[int, str | None] = {}
    for i in sites:
        if i + 2 in targets or i + 1 in targets:
            continue
        if uint_register(lines[i].split(" ", 1)[1]):
            changed[i + 1] = "increment" if lines[i + 2] == "add_i" else "decrement"
            changed[i + 2] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

_POSTFIX_PURE_PUSH_RE = re.compile(
    r"^(?:getlocal \d+|getlex \S+|findpropstrict \S+|findproperty \S+|getscopeobject \d+"
    r"|push(?:byte|short|int|uint|double|string) .+|pushtrue|pushfalse|pushnull|pushnan|pushundefined)$")

def rule_postfix_index_order(lines, exceptions, param_types=None):
    if exceptions:
        return (lines, exceptions), False
    params = list(param_types or [])
    sites = [
        i for i in range(1, len(lines) - 7)
        if lines[i].startswith("getlocal ") and lines[i + 1] == "dup" and lines[i + 2] == "convert_u"
        and lines[i + 3].startswith("setlocal ") and lines[i + 4] in ("increment", "decrement")
        and lines[i + 5] == "convert_u" and lines[i + 6] == lines[i].replace("getlocal ", "setlocal ", 1)
        and lines[i + 7] == lines[i + 3].replace("setlocal ", "getlocal ", 1)
        and lines[i + 3] != lines[i + 6]
    ]
    if not sites:
        return (lines, exceptions), False
    targets = branch_targets(lines, exceptions)

    def uint_register(reg: str) -> bool:
        if not reg.isdigit() or reg == "0":
            return False
        if int(reg) <= len(params):
            return params[int(reg) - 1] == "pkg:::uint"
        first_use = next((line.partition(" ")[0] for line in lines
                          if line in (f"getlocal {reg}", f"setlocal {reg}")), None)
        if first_use != "setlocal":
            return False
        for k, line in enumerate(lines):
            head, _, rest = line.partition(" ")
            if head == "setlocal" and rest == reg:
                previous = lines[k - 1] if k > 0 else ""
                if previous != "convert_u" and not _UINT_STORE_CONSTANT_RE.match(previous):
                    return False
            elif (head in ("inclocal", "inclocal_i", "declocal", "declocal_i", "kill", "hasnext2")
                  and reg in rest.replace(",", " ").split()):
                return False
        return True

    out = list(lines)
    moved: list[tuple[int, int]] = []
    for i in reversed(sites):
        index_reg = lines[i].split(" ", 1)[1]
        temp_reg = lines[i + 3].split(" ", 1)[1]
        j = i
        while j > 0:
            line = lines[j - 1]
            if _POSTFIX_PURE_PUSH_RE.match(line):
                reg = line.split(" ", 1)[1] if line.startswith("getlocal ") else None
                if reg in (index_reg, temp_reg):
                    break
            elif not (line.startswith("getproperty ") and "[]" not in line):
                break
            j -= 1
        while j < i:
            depth, ok = 0, True
            for line in lines[j:i]:
                depth += 0 if line.startswith("getproperty ") else 1
                if line.startswith("getproperty ") and depth == 0:
                    ok = False
                    break
            if ok:
                break
            j += 1
        if j == i or targets & set(range(j + 1, i + 8)) or not uint_register(index_reg):
            continue
        if any(start < i + 8 and j < end for start, end in moved):
            continue
        op = "add_i" if lines[i + 4] == "increment" else "subtract_i"
        block = [f"getlocal {index_reg}", "convert_u", f"setlocal {temp_reg}", f"getlocal {temp_reg}",
                 "pushint 1", op, "convert_u", f"setlocal {index_reg}"]
        out[j:i + 8] = block + lines[j:i] + [f"getlocal {temp_reg}"]
        moved.append((j, i + 8))
    if not moved:
        return (lines, exceptions), False
    starts = sorted(moved)

    def new_index(old: int) -> int:
        return old + sum(1 for start, end in starts if old >= end)

    def relabel(text: str) -> str:
        return abc_norm.LABEL.sub(lambda m: f"L{new_index(int(m.group(1)))}", text)

    out = [relabel(line) if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")) else line
           for line in out]
    return (out, exceptions), True

def rule_typed_local_read_coerce(lines, exceptions, param_types=None):
    targets = branch_targets(lines, exceptions)
    edges = branch_edges(lines)
    local_vectors: dict[str, tuple[str, int]] = {}
    local_types: dict[str, tuple[str, int]] = {
        str(register): (typ, -1)
        for register, typ in enumerate(param_types or [], 1)
        if typ not in abc_norm.VALUE_TYPES and typ != "*"
    }
    changed: dict[int, str | None] = {}

    def remember_type(reg: str, typ: str, index: int) -> None:
        if typ not in abc_norm.VALUE_TYPES:
            local_types[reg] = (typ, index)
        else:
            local_types.pop(reg, None)

    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head == "setlocal":
            previous = VECTOR_COERCE_RE.match(lines[i - 1]) if i > 0 else None
            if previous:
                local_vectors[rest] = (previous.group(1), i)
            elif i > 0 and (element_type := vector_element_type_from_read(lines[i - 1])):
                local_vectors[rest] = (element_type, i)
            else:
                local_vectors.pop(rest, None)

            assigned_type = conversion_type(lines[i - 1]) if i > 0 else None
            if assigned_type:
                remember_type(rest, assigned_type, i)
            elif i >= 3 and lines[i - 1] == "getproperty {pkg:}::[]" and lines[i - 3].startswith("getlocal "):
                source_reg = lines[i - 3].split(" ", 1)[1]
                known_vector = local_vectors.get(source_reg)
                if (known_vector and local_fact_reaches(edges, targets, known_vector[1], i)
                        and i - 2 not in targets and i - 1 not in targets):
                    remember_type(rest, known_vector[0], i)
                else:
                    local_types.pop(rest, None)
            else:
                local_types.pop(rest, None)
        elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            local_vectors.pop(rest, None)
            local_types.pop(rest, None)

        if i + 1 < len(lines) and line.startswith("getlocal ") and i + 1 not in targets:
            typ = _operand(lines[i + 1], "coerce")
            if typ and typ not in abc_norm.VALUE_TYPES:
                reg = line.split(" ", 1)[1]
                known_type = local_types.get(reg)
                if (known_type and local_fact_reaches(edges, targets, known_type[1], i + 1)
                        and (known_type[0] == typ or typ == "pkg:::Object")):
                    changed[i + 1] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_map_backing_read_coerce(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    edges = branch_edges(lines)
    local_maps: dict[str, tuple[str, int]] = {}
    changed: dict[int, str | None] = {}

    def remember_map(reg: str, typ: str, index: int) -> None:
        if typ in abc_norm.MAP_BACKING_CLASSES:
            local_maps[reg] = (typ, index)
        else:
            local_maps.pop(reg, None)

    for i, line in enumerate(lines):
        head, _, rest = line.partition(" ")
        if head == "setlocal":
            map_type = _constructed_map_type(lines, i - 1)
            if map_type:
                remember_map(rest, map_type, i)
            elif i > 0 and (map_type := map_backing_type_from_read(lines[i - 1])):
                remember_map(rest, map_type, i)
            else:
                local_maps.pop(rest, None)
        elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
            local_maps.pop(rest, None)

        if line.startswith("coerce ") and i not in targets:
            typ = line.split(" ", 1)[1]
            prev = lines[i - 1] if i > 0 else ""
            if typ in abc_norm.MAP_BACKING_CLASSES and map_backing_type_from_read(prev) == typ:
                changed[i] = None

        if (i + 1 < len(lines) and line.startswith("coerce ") and lines[i + 1] == "getproperty pkg:::h"
                and i not in targets and i + 1 not in targets):
            typ = line.split(" ", 1)[1]
            if typ not in abc_norm.MAP_BACKING_CLASSES:
                continue
            prev = lines[i - 1] if i > 0 else ""
            if map_backing_type_from_read(prev) == typ:
                changed[i] = None
            elif prev.startswith("getlocal "):
                reg = prev.split(" ", 1)[1]
                known = local_maps.get(reg)
                if known and known[0] == typ and local_fact_reaches(edges, targets, known[1], i):
                    changed[i] = None
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_swap_push(lines, exceptions):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 2 < len(lines):
        p, f = lines[i], lines[i + 1]
        if ((p.startswith(abc_norm.PURE_PUSH) or p in abc_norm.PURE_PUSH_BARE) and f.startswith("findpropstrict ")
                and is_qname(f.split(" ", 1)[1]) and lines[i + 2] == "swap" and not targets & {i + 1, i + 2}):
            changed.update({i: f, i + 1: p, i + 2: None})
            i += 3
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)
