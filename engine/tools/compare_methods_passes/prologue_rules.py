from __future__ import annotations

import re

from . import abc_norm, facts
from .abc_norm import _rebuild, branch_targets, is_qname, rule_registers
from .core_rules import _stack_delta, rule_as3_as_type, rule_as3_as_type_marker, rule_as3_as_type_null, rule_as3_helper_branch_conversion, rule_as3_helper_cfg_conversion, rule_as3_helper_conversions, rule_as3_to_bool_branch, rule_astypelate, rule_audited_primitive_string_concat, rule_branch_bool, rule_branch_jump_simplify, rule_coerce_any, rule_coerce_string, rule_coerce_then_astype, rule_compare_branch, rule_const_bitwise, rule_const_bool, rule_const_int, rule_const_number, rule_const_number_fold, rule_const_uint, rule_constant_branch, rule_dominating_reference_coerce, rule_double_convert, rule_double_not_bool_convert, rule_getlex, rule_int_op_convert, rule_integer_literal_before_convert_d, rule_integral_modulo_convert, rule_jump_next, rule_jump_trampoline, rule_lookup_strict, rule_math_nan, rule_non_nan_relational_branch, rule_not_branch, rule_null_coerce, rule_numeric_literal_context, rule_numeric_owner_call, rule_object_coerce_after_reference_cast, rule_object_coerce_branch, rule_public_index_namespace, rule_return_astype_object_coerce, rule_return_convert, rule_string_call_argument_coerce, rule_switch_case_layout, rule_terminal_jump_return, rule_terminal_literal_return, rule_terminal_local_return, rule_vector_astype, rule_vector_construct, rule_vector_modulo_index_convert, rule_void_call
from .facts import class_qname
from .typed_rules import rule_as3_has_key_stringmap, rule_as3_index, rule_as3_set_index, rule_builtin_call_object_coerce, rule_constructed_value_coerce, rule_dup_setlocal, rule_haxe_imap_namespace, rule_init_set, rule_interface_call_return_convert, rule_interface_namespace_call, rule_map_backing_read_coerce, rule_method_call_return_convert, rule_nullable_call_branch_coerce, rule_object_coerce_integral_convert, rule_postfix_index_order, rule_private_member_namespace, rule_std_string_known_string, rule_string_builtin_namespace_call, rule_swap_push, rule_typed_local_read_cast, rule_typed_local_read_coerce, rule_typed_property_assignment_convert, rule_typed_property_read_cast, rule_typed_property_read_coerce, rule_uint_register_increment, rule_vector_index_coerce


EQUIVALENCES = [
    ("lookup-strict", rule_lookup_strict),
    ("getlex", rule_getlex),
    ("astypelate", rule_astypelate),
    ("vector-astype", rule_vector_astype),
    ("vector-construct", rule_vector_construct),
    ("null-coerce", rule_null_coerce),
    ("coerce-any", rule_coerce_any),
    ("object-coerce", rule_object_coerce_after_reference_cast),
    ("not-branch", rule_not_branch),
    ("double-not-bool-convert", rule_double_not_bool_convert),
    ("compare-branch", rule_compare_branch),
    ("non-nan-relational-branch", rule_non_nan_relational_branch),
    ("const-uint", rule_const_uint),
    ("const-bool", rule_const_bool),
    ("const-int", rule_const_int),
    ("integer-literal-before-convert-d", rule_integer_literal_before_convert_d),
    ("const-number", rule_const_number),
    ("const-bitwise", rule_const_bitwise),
    ("const-number-fold", rule_const_number_fold),
    ("public-index-namespace", rule_public_index_namespace),
    ("int-op-convert", rule_int_op_convert),
    ("numeric-literal-context", rule_numeric_literal_context),
    ("vector-modulo-index-convert", rule_vector_modulo_index_convert),
    ("integral-modulo-convert", rule_integral_modulo_convert),
    ("string-call-argument-coerce", rule_string_call_argument_coerce),
    ("numeric-owner-call", rule_numeric_owner_call),
    ("math-nan", rule_math_nan),
    ("init-set", rule_init_set),
    ("swap-push", rule_swap_push),
    ("coerce-string", rule_coerce_string),
    ("audited-primitive-string-concat", rule_audited_primitive_string_concat),
    ("coerce-then-astype", rule_coerce_then_astype),
    ("double-convert", rule_double_convert),
    ("dominating-reference-coerce", rule_dominating_reference_coerce),
    ("typed-property-convert", rule_typed_property_assignment_convert),
    ("typed-property-read-cast", rule_typed_property_read_cast),
    ("typed-property-read-coerce", rule_typed_property_read_coerce),
    ("constructed-value-coerce", rule_constructed_value_coerce),
    ("vector-index-coerce", rule_vector_index_coerce),
    ("typed-local-read-cast", rule_typed_local_read_cast),
    ("typed-local-read-coerce", rule_typed_local_read_coerce),
    ("postfix-index-order", rule_postfix_index_order),
    ("uint-register-increment", rule_uint_register_increment),
    ("map-backing-read-coerce", rule_map_backing_read_coerce),
    ("as3-helper-conversions", rule_as3_helper_conversions),
    ("as3-helper-branch-conversion", rule_as3_helper_branch_conversion),
    ("as3-to-bool-branch", rule_as3_to_bool_branch),
    ("as3-helper-cfg-conversion", rule_as3_helper_cfg_conversion),
    ("as3-as-type-marker", rule_as3_as_type_marker),
    ("as3-as-type", rule_as3_as_type),
    ("as3-as-type-null", rule_as3_as_type_null),
    ("as3-has-key-stringmap", rule_as3_has_key_stringmap),
    ("haxe-imap-namespace", rule_haxe_imap_namespace),
    ("method-call-return-convert", rule_method_call_return_convert),
    ("nullable-call-branch-coerce", rule_nullable_call_branch_coerce),
    ("interface-call-return-convert", rule_interface_call_return_convert),
    ("interface-namespace-call", rule_interface_namespace_call),
    ("private-member-namespace", rule_private_member_namespace),
    ("string-builtin-namespace-call", rule_string_builtin_namespace_call),
    ("builtin-call-object-coerce", rule_builtin_call_object_coerce),
    ("object-coerce-integral-convert", rule_object_coerce_integral_convert),
    ("std-string-known-string", rule_std_string_known_string),
    ("as3-index", rule_as3_index),
    ("as3-set-index", rule_as3_set_index),
    ("dup-setlocal", rule_dup_setlocal),
    ("branch-bool", rule_branch_bool),
    ("object-coerce-branch", rule_object_coerce_branch),
    ("constant-branch", rule_constant_branch),
    ("branch-jump-simplify", rule_branch_jump_simplify),
    ("jump-next", rule_jump_next),
    ("jump-trampoline", rule_jump_trampoline),
    ("switch-case-layout", rule_switch_case_layout),
    ("terminal-literal-return", rule_terminal_literal_return),
    ("terminal-local-return", rule_terminal_local_return),
    ("terminal-jump-return", rule_terminal_jump_return),
    ("void-call", rule_void_call),
    ("return-astype-object-coerce", rule_return_astype_object_coerce),
    ("return-convert", rule_return_convert),
]

CLASS_OBJECT_TRAITS = {"prototype", "length", "constructor", "hasOwnProperty", "isPrototypeOf",
                       "propertyIsEnumerable", "setPropertyIsEnumerable", "toString", "toLocaleString", "valueOf"}

LOOKUPS = ("findpropstrict", "findproperty", "getlex")

SCOPE_OPS = ("pushscope", "pushwith", "popscope", "getscopeobject", "getouterscope", "newfunction", "newclass",
             "newcatch", "newactivation", "dxns", "dxnslate")

def static_method_class(key: str) -> str | None:
    if "/s/" not in key or key.startswith("script ") or "/fn" in key.split("/s/", 1)[1]:
        return None
    return key.split("/s/", 1)[0]

def method_slot_context(key: str) -> tuple[str, str] | None:
    if key.startswith("script ") or "/fn" in key:
        return None
    if key.endswith("/iinit"):
        return key[:-6], "i"
    if key.endswith("/cinit"):
        return key[:-6], "s"
    if "/i/" in key:
        return key.split("/i/", 1)[0], "i"
    if "/s/" in key:
        return key.split("/s/", 1)[0], "s"
    return None

def static_trait_qname(cls: str, qname: str) -> str | None:
    statics = facts.STATIC_TRAITS.get(cls)
    if not statics or not is_qname(qname):
        return None
    if qname in statics:
        return qname
    local = qname.rsplit("::", 1)[-1]
    matches = [name for name in statics if name.rsplit("::", 1)[-1] == local]
    return matches[0] if len(matches) == 1 else None

def rule_static_prologue(lines, exceptions, cls):
    if cls is None or cls not in facts.STATIC_TRAITS or lines[:2] != ["getlocal 0", "pushscope"]:
        return (lines, exceptions), False
    if 1 in branch_targets(lines, exceptions):
        return (lines, exceptions), False
    statics = facts.STATIC_TRAITS[cls]
    static_locals = {name.rsplit("::", 1)[-1] for name in statics}
    for line in lines[2:]:
        head, _, operand = line.partition(" ")
        if head in SCOPE_OPS:
            return (lines, exceptions), False
        if head in LOOKUPS:
            name = operand.split(" ")[0]
            local = name.rsplit("::", 1)[-1]
            if name.startswith("rt::") or local in CLASS_OBJECT_TRAITS:
                return (lines, exceptions), False
            if (static_trait_qname(cls, name) is not None) if is_qname(name) else (local in static_locals):
                return (lines, exceptions), False
    return _rebuild(lines, exceptions, {0: None, 1: None}), True

def rule_instance_prologue(lines, exceptions, slot_context):
    if slot_context is None or slot_context[1] != "i" or lines[:2] != ["getlocal 0", "pushscope"]:
        return (lines, exceptions), False
    if "setlocal 0" in lines or 1 in branch_targets(lines, exceptions):
        return (lines, exceptions), False
    for line in lines[2:]:
        head, _, operand = line.partition(" ")
        if head in SCOPE_OPS:
            return (lines, exceptions), False
        if head in LOOKUPS:
            name = operand.split(" ")[0]
            if not is_qname(name) or name in facts.INSTANCE_TRAITS:
                return (lines, exceptions), False
    return _rebuild(lines, exceptions, {0: None, 1: None}), True

def _static_property_object(lines: list[str], exceptions: list[str], set_index: int) -> int | None:
    targets = branch_targets(lines, exceptions)
    for j in range(max(0, set_index - 40), set_index):
        if lines[j] != "getlocal 0":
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
            return j
    return None

def _static_scope_property_object(lines: list[str], exceptions: list[str], set_index: int,
                                  declared: str, cls: str) -> int | None:
    targets = branch_targets(lines, exceptions)
    for j in range(max(0, set_index - 40), set_index):
        if not lines[j].startswith("findpropstrict "):
            continue
        if static_trait_qname(cls, lines[j].split(" ", 1)[1]) != declared:
            continue
        if targets & set(range(j, set_index)):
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
            return j
    return None

def rule_static_member_access(lines, exceptions, cls):
    if cls is None or cls not in facts.STATIC_TRAITS or "setlocal 0" in lines:
        return (lines, exceptions), False
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    if lines[:2] == ["getlocal 0", "pushscope"] and 1 not in targets:
        for i, line in enumerate(lines[2:], start=2):
            if line.startswith("getlex "):
                q = line.split(" ", 1)[1]
                declared = static_trait_qname(cls, q)
                if declared is not None:
                    changed[i] = "getstatic " + declared
    i = 0
    while i + 1 < len(lines):
        a, b = lines[i], lines[i + 1]
        if a == "getlocal 0" and b.startswith("getproperty ") and i + 1 not in targets:
            q = b.split(" ", 1)[1]
            declared = static_trait_qname(cls, q)
            if declared is not None:
                changed[i], changed[i + 1] = "getstatic " + declared, None
                i += 2
                continue
        i += 1
    i = 0
    while i + 2 < len(lines):
        a, b, c = lines[i], lines[i + 1], lines[i + 2]
        if (a.startswith("findpropstrict ") and b == "swap" and c.startswith("setproperty ")
                and not targets & {i + 1, i + 2}):
            found = static_trait_qname(cls, a.split(" ", 1)[1])
            written = static_trait_qname(cls, c.split(" ", 1)[1])
            if found is not None and found == written:
                changed[i], changed[i + 1], changed[i + 2] = None, None, "setstatic " + found
                i += 3
                continue
        i += 1
    for i, line in enumerate(lines):
        if not line.startswith("setproperty ") or i in targets:
            continue
        declared = static_trait_qname(cls, line.split(" ", 1)[1])
        if declared is None:
            continue
        obj = _static_scope_property_object(lines, exceptions, i, declared, cls)
        if obj is not None:
            changed[obj] = None
            changed[i] = "setstatic " + declared
            continue
        obj = _static_property_object(lines, exceptions, i)
        if obj is not None:
            changed[obj] = None
            changed[i] = "setstatic " + declared
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

INSTANCE_LITERAL_HEADS = {
    "pushbyte", "pushshort", "pushint", "pushuint", "pushdouble", "pushstring",
    "pushnull", "pushundefined", "pushtrue", "pushfalse", "pushnan",
}

def _literal_slot_safe(line: str, typ: str) -> bool:
    head = line.partition(" ")[0]
    if head not in INSTANCE_LITERAL_HEADS:
        return False
    if typ == "pkg:::Object":
        return head != "pushundefined"
    if typ == "pkg:::String":
        return head in {"pushstring", "pushnull"}
    if typ == "pkg:::Boolean":
        return head in {"pushtrue", "pushfalse"}
    if typ in {"pkg:::int", "pkg:::uint", "pkg:::Number"}:
        return head in {"pushbyte", "pushshort", "pushint", "pushuint", "pushdouble", "pushnan"}
    return head == "pushnull" and typ not in abc_norm.VALUE_TYPES and typ != "pkg:::void"

def rule_instance_literal_order(lines, exceptions, initializer_class=None):
    if initializer_class is None or lines[:2] != ["getlocal 0", "pushscope"] or "setlocal 0" in lines:
        return (lines, exceptions), False
    if any(line.partition(" ")[0] in SCOPE_OPS for line in lines[2:]):
        return (lines, exceptions), False
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str] = {}

    def slot_type(name: str) -> str | None:
        typ = facts.CLASS_INSTANCE_LITERAL_SLOTS.get((initializer_class, name))
        if typ is not None:
            return typ
        local = name.rsplit("::", 1)[-1]
        private = f"private::{local}"
        if (name == f"pkg:::{local}" and (initializer_class, "i", local) in facts.PRIVATE_MEMBER_LOCALS
                and (initializer_class, "i", local) not in facts.PUBLIC_MEMBER_LOCALS):
            return facts.CLASS_INSTANCE_LITERAL_SLOTS.get((initializer_class, private))
        return None

    i = 2
    while i + 2 < len(lines):
        start = i
        records: list[tuple[str, tuple[str, str, str]]] = []
        names: set[str] = set()
        while i + 2 < len(lines):
            find, literal, store = lines[i:i + 3]
            if not find.startswith("findpropstrict ") or not store.startswith("setproperty "):
                break
            name = find.split(" ", 1)[1]
            if store.split(" ", 1)[1] != name or name in names or targets & {i, i + 1, i + 2}:
                break
            typ = slot_type(name)
            if typ is None or not _literal_slot_safe(literal, typ):
                break
            records.append((name, (find, literal, store)))
            names.add(name)
            i += 3
        if len(records) >= 2:
            ordered = sorted(records, key=lambda record: record[0])
            if ordered != records:
                flattened = [line for _name, triple in ordered for line in triple]
                changed.update({start + offset: line for offset, line in enumerate(flattened)})
        i = i if i > start else i + 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def rule_enum_instance_init(lines, exceptions, initializer_class=None):
    if (initializer_class not in facts.ENUM_INSTANCE_CLASSES or exceptions
            or lines[:2] != ["getlocal 0", "pushscope"]):
        return (lines, exceptions), False
    enum_write = ["findpropstrict pkg:::__enum__", "pushtrue", "initproperty pkg:::__enum__"]
    if lines[2:5] != enum_write or branch_targets(lines, exceptions) & {2, 3, 4}:
        return (lines, exceptions), False
    return _rebuild(lines, exceptions, {2: None, 3: None, 4: None}), True

def rule_static_self(lines, exceptions, cls):
    if cls is None or cls not in facts.INERT_CLASSES:
        return (lines, exceptions), False
    q = class_qname(cls)
    if q in facts.SHADOWED or "setlocal 0" in lines:
        return (lines, exceptions), False
    changed = {i: "getlocal 0" for i, line in enumerate(lines) if line == f"getlex {q}"}
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def prologue_reason(key: str, orig_code: list[str], comp_code: list[str]) -> str | None:
    head = ["getlocal 0", "pushscope"]
    if comp_code[:2] != head or orig_code[:2] == head:
        return None
    cls = static_method_class(key)
    if cls is None:
        return "not a static method: instance, closure or script code, where this is not the class object"
    (lines, _), dropped = rule_static_prologue(comp_code, [], cls)
    if dropped:
        return "prologue proven harmless; the method differs later"
    for line in comp_code[2:]:
        if line.partition(" ")[0] in SCOPE_OPS:
            return "uses another scope operation"
    return "a lookup could be answered by the class object (static trait or class-object trait)"

def canonical(lines: list[str], exceptions: list[str], ret: str = "*",
              fixed: int | None = None, static_class: str | None = None,
              slot_context: tuple[str, str] | None = None,
              param_types: list[str] | None = None,
              initializer_class: str | None = None) -> tuple[list[str], list[str], set[str]]:
    applied = set()
    (lines, exceptions), hit = rule_static_self(lines, exceptions, static_class)
    if hit:
        applied.add("static-self")
    (lines, exceptions), hit = rule_static_prologue(lines, exceptions, static_class)
    if hit:
        applied.add("static-prologue")
    for _ in range(8):
        before = lines
        for name, rule in EQUIVALENCES:
            if rule == rule_typed_property_assignment_convert:
                (lines, exceptions), hit = rule(lines, exceptions, slot_context)
            elif rule in (rule_typed_property_read_cast, rule_typed_property_read_coerce):
                (lines, exceptions), hit = rule(lines, exceptions, slot_context)
            elif rule in (rule_typed_local_read_cast, rule_typed_local_read_coerce, rule_uint_register_increment,
                          rule_postfix_index_order):
                (lines, exceptions), hit = rule(lines, exceptions, param_types)
            elif rule == rule_vector_index_coerce:
                (lines, exceptions), hit = rule(lines, exceptions, slot_context, param_types)
            elif rule == rule_private_member_namespace:
                (lines, exceptions), hit = rule(lines, exceptions, slot_context)
            elif rule == rule_string_builtin_namespace_call:
                (lines, exceptions), hit = rule(lines, exceptions, param_types, slot_context)
            elif rule == rule_std_string_known_string:
                (lines, exceptions), hit = rule(lines, exceptions, param_types, slot_context)
            elif rule == rule_numeric_owner_call:
                (lines, exceptions), hit = rule(lines, exceptions, param_types, slot_context)
            elif rule == rule_non_nan_relational_branch:
                (lines, exceptions), hit = rule(lines, exceptions, param_types, slot_context)
            elif rule == rule_integral_modulo_convert:
                (lines, exceptions), hit = rule(lines, exceptions, slot_context)
            elif rule == rule_audited_primitive_string_concat:
                (lines, exceptions), hit = rule(lines, exceptions, param_types, slot_context)
            elif rule == rule_numeric_literal_context:
                (lines, exceptions), hit = rule(lines, exceptions, ret, slot_context)
            elif rule in (rule_return_convert, rule_return_astype_object_coerce):
                (lines, exceptions), hit = rule(lines, exceptions, ret)
            else:
                (lines, exceptions), hit = rule(lines, exceptions)
            if hit:
                applied.add(name)
        if lines == before:
            break
    (lines, exceptions), hit = rule_enum_instance_init(lines, exceptions, initializer_class)
    if hit:
        applied.add("enum-instance-init")
    (lines, exceptions), hit = rule_instance_literal_order(lines, exceptions, initializer_class)
    if hit:
        applied.add("instance-literal-order")
    (lines, exceptions), hit = rule_instance_prologue(lines, exceptions, slot_context)
    if hit:
        applied.add("instance-prologue")
    if fixed is not None:
        lines, hit = rule_registers(lines, fixed)
        if hit:
            applied.add("registers")
    return lines, exceptions, applied

def canonical_static_member_reads(lines: list[str], exceptions: list[str], cls: str | None):
    (lines, exceptions), hit_member = rule_static_member_access(lines, exceptions, cls)
    (lines, exceptions), hit_prologue = rule_static_prologue(lines, exceptions, cls)
    rules = set()
    if hit_member:
        rules.add("static-member-access")
    if hit_prologue:
        rules.add("static-prologue")
    return lines, exceptions, rules
