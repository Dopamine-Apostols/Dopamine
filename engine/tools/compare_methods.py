"""compare every method body of the compiled AS3 with the original bytecode.

    python tools/compare_methods.py [--version 10.11] [--compiled build/as3/<ver>/game.swc]
                                    [--original build/as3/renamed.swf] [--markdown PATH]

both sides are parsed straight from their ABC blocks: the compiled side is the SWC's ``library.swf`` (or any SWF),
the original defaults to FFDec's renamed SWF from ``tools/export_as3.py`` (the game with only its names changed, so a
match against it is a match against the original modulo that 1:1 map).

methods are matched by key, not by index:

- ``pkg.Class/iinit``, ``pkg.Class/cinit``;
- ``pkg.Class/i/<kind> <name>`` and ``pkg.Class/s/<kind> <name>`` for instance
  and static traits (kind is method, getter or setter);
- ``script <first trait>/init`` and ``script <first trait>/function <name>``;
- ``<parent key>/fn<n>`` for the n-th ``newfunction`` closure in a body.

bodies are normalized first: names from the constant pool (private namespaces as ``private``), branch targets as
instruction numbers, ``getlocal0``-``3``/``setlocal0``-``3`` in general form, ``debug*``, ``nop``, ``label`` and
``bkpt*`` dropped. the signature is part of equality; ``max_stack``, ``local_count`` and scope depths are not.

status per original method: ``equal``, ``equivalent`` (equal after the proven rewrites in ``EQUIVALENCES``),
``splice`` (a ``BH_SPLICE`` stub from ``tools/as3_fixups.py``), ``signature``, ``code`` or ``missing``; compiled
methods with no original are ``extra``. a ``code`` difference's cause is its first differing instruction pair with
operands collapsed. renames by ``as3_fixups.py`` are mapped back through ``--fixups``.

writes ``build/as3/<ver>/method-compare.json``; ``--require-equal`` exits 1 unless every method is equal or listed
in ``--exceptions``.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
sys.path.append(str(Path(__file__).resolve().parent))
from tools import workspace_paths
from tools.compare_methods_passes import (
    abc_norm,
    audited_rules,
    audited_tables,
    core_rules,
    facts,
    prologue_rules,
    typed_rules,
)

_PASS_MODULES = (abc_norm, audited_tables, facts, core_rules, typed_rules, audited_rules, prologue_rules)
_PASS_EXPORTS = (
    (abc_norm, ('ROOT', 'NS_KINDS', 'NEED_FLAGS', 'TRAIT_KINDS', 'OPS', 'OP_BY_NAME', 'DROPPED', 'Stream', '_traits', 'Abc', 'normalize', 'LABEL', 'EXITS', 'EXCEPTION', 'drop_unreachable', 'is_qname', 'branch_targets', 'exception_targets', '_rebuild', 'VALUE_TYPES', '_pairs', '_operand', 'MAP_BACKING_CLASSES', 'NATIVE_OWNER_METHOD_PARAM_TYPES', 'NATIVE_OWNER_PROPERTY_TYPES', 'AUDITED_MAP_BACKING_COPIES', 'branch_edges', 'PURE_PUSH', 'PURE_PUSH_BARE', 'REGISTER_OPS', 'fixed_registers', 'rule_registers', 'shape', 'base_swf', 'swf_blocks', 'load_class_names', 'load_dropped', 'load_aliases')),
    (audited_tables, ('AUDITED_TYPED_NUMERIC_LITERAL_BOUNDARIES', 'AUDITED_MULTI_TYPED_NUMERIC_LITERALS', 'AUDITED_MULTI_TYPED_NUMERIC_LITERALS_FOLLOWUP', 'AUDITED_UINT_OBJECT_LITERAL', 'AUDITED_TERMINAL_BOOLEAN_LAYOUTS', 'AUDITED_SDK_CONSTANT_FOLDS', 'AUDITED_STORETYPE_METHOD_2100_CFG', 'AUDITED_COSTUMETYPE_METHOD_7242_CFG', 'AUDITED_INTEGER_LOCAL_LITERAL', 'AUDITED_INTEGER_LOCAL_LITERALS', 'AUDITED_ZERO_NUMBER_CALL_BOUNDARIES', 'AUDITED_ENUM_CLASS_ARGUMENTS', 'AUDITED_CONTROLLER_MAP_BOUNDARIES', 'AUDITED_CLOSED_MAP_LOCAL_STORES', 'AUDITED_CLOSED_STRING_MAP_INTERFACE_BOUNDARIES', 'AUDITED_MAP_BACKING_HAS_KEY', 'AUDITED_MAP_BACKING_HAS_KEY_COUNTS', 'AUDITED_CLOSED_IMAP_LOCAL_STORES', 'AUDITED_CLASS25_NESTED_MAP_BOUNDARY', 'AUDITED_CONTROLLER_MAPPING_IMAP_JOINS', 'AUDITED_EXTENSION_CONTEXT_FACTORY_STORES', 'AUDITED_CAST_CONVERSION_BOUNDARIES', 'AUDITED_OBJECT_LOCAL_STORE_COERCIONS', 'AUDITED_UINT_INCREMENT_METHODS', 'AUDITED_BOOLEAN_DOUBLE_NOT_RETURN', 'AUDITED_CLOSED_REFERENCE_SCALAR_BOUNDARIES', '_duplicate_empty_string_concat', 'AUDITED_DUPLICATE_EMPTY_STRING_CONCATS', 'AUDITED_SCALAR_EXPRESSION_BOUNDARIES', '_hide_function_coerce', 'AUDITED_FUNCTION_COERCE_BOUNDARIES', 'AUDITED_DUPLICATE_STATIC_RECEIVERS', 'AUDITED_DUPLICATE_RMW_RECEIVERS', 'AUDITED_CLASS136_INCREMENT_TEMPS', 'AUDITED_MODULAR_UINT_ARITHMETIC')),
    (facts, ('SHADOWED', 'shadowed_names', 'CONSTS', 'SLOT_TYPES', 'READ_SLOT_TYPES', 'CLASS_SLOT_TYPES', 'CLASS_READ_SLOT_TYPES', 'CLASS_INSTANCE_LITERAL_SLOTS', 'ENUM_INSTANCE_CLASSES', 'CTOR_PARAM_TYPES', 'METHOD_PARAM_TYPES', 'OWNER_METHOD_PARAM_TYPES', 'OWNER_METHOD_FIXED_ARITIES', 'METHOD_RETURNS', 'CONSTRUCTIBLE_CLASSES', 'MAP_BACKING_TYPES', 'INTERFACE_METHOD_CALLS', 'INTERFACE_METHOD_RETURNS', 'PRIVATE_MEMBER_LOCALS', 'PUBLIC_MEMBER_LOCALS', 'FILE_PRIVATE_CLASS_LOCALS', 'STRING_BUILTIN_RETURNS', 'public_qname', 'const_names', 'slot_types', 'class_slot_types', 'class_read_slot_types', 'class_instance_literal_slots', 'enum_instance_classes', 'read_slot_types', 'constructor_param_types', 'method_param_types', 'owner_method_param_types', 'owner_method_fixed_arities', 'method_return_types', 'class_names', 'file_private_class_locals', '_constructed_map_type', 'map_backing_types_from_codes', 'map_backing_types', 'interface_method_facts', 'private_member_locals', 'interface_method_calls', '_typed_read', '_class_key_from_qname', '_typed_property_literal_owner', 'STATIC_TRAITS', 'INSTANCE_TRAITS', 'static_traits', 'instance_traits', 'INERT_CLASSES', 'class_qname', 'cinit_is_inert', 'inert_classes')),
    (core_rules, ('rule_lookup_strict', 'rule_getlex', 'CONVERT_FOR_RETURN', 'IDEMPOTENT', 'rule_astypelate', 'is_type', 'rule_vector_astype', 'rule_vector_construct', 'rule_null_coerce', 'rule_coerce_any', 'rule_object_coerce_after_reference_cast', 'NEGATED_BRANCH', 'COMPARE_BRANCH', 'rule_not_branch', 'rule_compare_branch', 'NON_NAN_BRANCH_CANONICAL', '_non_nan_branch_inputs', 'rule_non_nan_relational_branch', 'rule_double_not_bool_convert', 'rule_const_uint', 'rule_integer_literal_before_convert_d', 'canonical_int_atoms', 'rule_const_bool', 'rule_const_int', 'rule_double_convert', 'rule_coerce_string', 'rule_audited_primitive_string_concat', 'rule_coerce_then_astype', 'rule_double_before_integer_convert', 'rule_dominating_reference_coerce', 'rule_idempotent_coerce_jump', 'rule_math_nan', 'rule_branch_bool', 'rule_object_coerce_branch', 'rule_constant_branch', 'INVERT_BRANCH', 'rule_branch_jump_simplify', 'rule_jump_next', 'rule_jump_trampoline', 'SWITCH_REGION_EXITS', '_switch_tail_default_body', 'rule_switch_case_layout', 'TERMINAL_LITERAL_PUSHES', 'rule_terminal_literal_return', 'rule_terminal_local_return', 'rule_terminal_jump_return', 'rule_void_call', 'AS3_HELPER_QNAME', 'AS3_HELPER_CONVERSIONS', 'AS3_AS_TYPE_MARKERS', 'STACK_PUSH_OPS', '_callproperty', '_stack_delta', 'rule_as3_helper_conversions', '_one_label', '_straight_line_depth', 'rule_as3_helper_branch_conversion', '_depths_before_index', 'rule_as3_helper_cfg_conversion', 'rule_as3_to_bool_branch', 'rule_as3_as_type', 'rule_as3_as_type_marker', 'rule_as3_as_type_null', 'rule_return_convert', 'rule_return_astype_object_coerce', 'rule_const_number', 'rule_const_number_fold', 'NUMERIC_OPS', 'NUMERIC_BRANCHES', 'NUMBER_RESULT_OPS', 'INT_OPS', 'integer_literal', 'numeric_literal_for_type', 'numeric_owner_literal_for_type', 'int32', 'rule_const_bitwise', '_const_bitwise_pass', 'rule_public_index_namespace', 'rule_int_op_convert', 'rule_vector_modulo_index_convert', 'rule_integral_modulo_convert', 'rule_numeric_literal_context', 'CALL_ARGUMENT_CONVERSIONS', 'rule_string_call_argument_coerce', '_numeric_owner', 'rule_numeric_owner_call', 'STRING_BUILTIN_NS')),
    (typed_rules, ('STRING_BUILTIN_NAMES', 'rule_init_set', 'rule_as3_index', 'rule_as3_set_index', 'rule_as3_has_key_stringmap', 'IMAP_METHODS', 'rule_haxe_imap_namespace', 'rule_interface_namespace_call', 'rule_interface_call_return_convert', 'rule_method_call_return_convert', 'rule_nullable_call_branch_coerce', 'rule_private_member_namespace', '_converted_stack_type', '_string_param_locals', '_std_string_expr_type', 'rule_std_string_known_string', 'rule_string_builtin_namespace_call', 'rule_builtin_call_object_coerce', 'rule_object_coerce_integral_convert', 'rule_dup_setlocal', 'conversion_type', '_scoped_setproperty_object', '_typed_property_store_owner', 'rule_typed_property_assignment_convert', 'rule_typed_property_read_cast', 'rule_typed_property_read_coerce', '_constructed_vector_type', 'rule_constructed_value_coerce', 'VECTOR_COERCE_RE', 'vector_element_type_from_read', 'map_backing_type_from_read', 'local_fact_reaches', 'rule_vector_index_coerce', 'rule_typed_local_read_cast', '_UINT_STORE_CONSTANT_RE', 'rule_uint_register_increment', '_POSTFIX_PURE_PUSH_RE', 'rule_postfix_index_order', 'rule_typed_local_read_coerce', 'rule_map_backing_read_coerce', 'rule_swap_push')),
    (audited_rules, ('rule_audited_multi_typed_numeric_literals_followup', 'rule_audited_multi_typed_numeric_literals', 'rule_audited_typed_numeric_literal_boundary', 'rule_audited_sdk_constant_folds', 'rule_audited_terminal_boolean_layout', 'rule_audited_storetype_method_2100_cfg', 'rule_audited_costumetype_method_7242_cfg', 'rule_audited_uint_object_literal', 'rule_audited_integer_local_literal', 'rule_audited_zero_number_call_boundary', 'rule_audited_cast_conversion_boundary', 'rule_audited_object_local_store_coercions', 'rule_audited_uint_increment', '_apply_audited_pairwise_rewrites', 'rule_audited_scalar_expression_boundaries', 'rule_audited_function_coerce_boundaries', 'rule_audited_duplicate_static_receivers', 'rule_audited_duplicate_rmw_receivers', 'rule_audited_closed_reference_scalar_boundaries', 'rule_audited_duplicate_empty_string_concats', 'rule_audited_class136_increment_temps', 'rule_audited_modular_uint_arithmetic', 'rule_audited_closed_string_map_interface_boundary', 'rule_audited_map_backing_has_key', 'rule_audited_closed_imap_local_store', 'rule_audited_class25_nested_map_boundary', 'rule_audited_controller_mapping_imap_join', 'rule_audited_extension_context_factory_stores', 'rule_audited_closed_map_local_stores', 'rule_audited_controller_map_boundaries', 'rule_audited_enum_class_argument')),
    (prologue_rules, ('EQUIVALENCES', 'CLASS_OBJECT_TRAITS', 'LOOKUPS', 'SCOPE_OPS', 'static_method_class', 'method_slot_context', 'static_trait_qname', 'rule_static_prologue', 'rule_instance_prologue', '_static_property_object', '_static_scope_property_object', 'rule_static_member_access', 'INSTANCE_LITERAL_HEADS', '_literal_slot_safe', 'rule_instance_literal_order', 'rule_enum_instance_init', 'rule_static_self', 'prologue_reason', 'canonical', 'canonical_static_member_reads')),
)


def _sync_exports() -> None:
    ns = globals()
    for mod, names in _PASS_EXPORTS:
        for name in names:
            ns[name] = getattr(mod, name)


_sync_exports()


def method_keys(abc: Abc, aliases: dict[str, str] | None = None) -> dict[str, int]:
    keys: dict[str, int] = {}

    def add(key: str, method: int) -> None:
        n, base = 1, key
        while key in keys:
            n += 1
            key = f"{base}#{n}"
        keys[key] = method

    def trait_name(t: dict) -> str:
        m = abc.multinames[t["name"]]
        local = abc.string(m[2]) if m and m[0] in (0x07, 0x0D) else abc.mn(t["name"])
        local = aliases.get(local, local) if aliases else local
        ns = abc.ns(m[1]) if m and m[0] in (0x07, 0x0D) else ""
        return f"{local}" if ns.startswith(("pkg:", "private", "protected", "staticprotected", "internal")) \
            else f"{ns}::{local}"

    for i, inst in enumerate(abc.instances):
        cls = abc.class_name(i, aliases)
        add(f"{cls}/iinit", inst["iinit"])
        add(f"{cls}/cinit", abc.classes[i]["cinit"])
        for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
            for t in traits:
                if t["kind"] in (1, 2, 3):
                    add(f"{cls}/{side}/{TRAIT_KINDS[t['kind']]} {trait_name(t)}", t["method"])
    for script in abc.scripts:
        named = [t for t in script["traits"]]
        head = trait_name(named[0]) if named else "?"
        if named and named[0]["kind"] == 4:
            head = abc.class_name(named[0]["class"], aliases)
        add(f"script {head}/init", script["init"])
        for t in script["traits"]:
            if t["kind"] in (1, 2, 3, 5):
                add(f"script {head}/{TRAIT_KINDS[t['kind']]} {trait_name(t)}", t["method"])
    return keys

def collect(blocks: list[bytes], aliases: dict[str, str] | None = None,
            ns_aliases: dict[str, str] | None = None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        pending = list(method_keys(abc, aliases).items())
        while pending:
            key, method = pending.pop()
            while key in out:
                key += "+"
            norm = normalize(abc, method, aliases)
            out[key] = norm
            pending.extend((f"{key}/fn{n}", m) for n, m in enumerate(norm["closures"]))
    return out

def prepare(original_blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> None:
    SHADOWED.clear()
    SHADOWED.update(shadowed_names(original_blocks, ns_aliases))
    CONSTS.clear()
    CONSTS.update(const_names(original_blocks, ns_aliases))
    SLOT_TYPES.clear()
    SLOT_TYPES.update(slot_types(original_blocks, ns_aliases))
    CLASS_SLOT_TYPES.clear()
    CLASS_SLOT_TYPES.update(class_slot_types(original_blocks, ns_aliases))
    CLASS_READ_SLOT_TYPES.clear()
    CLASS_READ_SLOT_TYPES.update(class_read_slot_types(original_blocks, ns_aliases))
    CLASS_INSTANCE_LITERAL_SLOTS.clear()
    CLASS_INSTANCE_LITERAL_SLOTS.update(class_instance_literal_slots(original_blocks, ns_aliases))
    ENUM_INSTANCE_CLASSES.clear()
    ENUM_INSTANCE_CLASSES.update(enum_instance_classes(original_blocks, ns_aliases))
    READ_SLOT_TYPES.clear()
    READ_SLOT_TYPES.update(read_slot_types(original_blocks, ns_aliases))
    CTOR_PARAM_TYPES.clear()
    CTOR_PARAM_TYPES.update(constructor_param_types(original_blocks, ns_aliases))
    METHOD_PARAM_TYPES.clear()
    METHOD_PARAM_TYPES.update(method_param_types(original_blocks, ns_aliases))
    OWNER_METHOD_PARAM_TYPES.clear()
    OWNER_METHOD_PARAM_TYPES.update(owner_method_param_types(original_blocks, ns_aliases))
    OWNER_METHOD_FIXED_ARITIES.clear()
    OWNER_METHOD_FIXED_ARITIES.update(owner_method_fixed_arities(original_blocks, ns_aliases))
    METHOD_RETURNS.clear()
    METHOD_RETURNS.update(method_return_types(original_blocks, ns_aliases))
    CONSTRUCTIBLE_CLASSES.clear()
    CONSTRUCTIBLE_CLASSES.update(class_names(original_blocks, ns_aliases))
    MAP_BACKING_TYPES.clear()
    MAP_BACKING_TYPES.update(map_backing_types(original_blocks, ns_aliases))
    INTERFACE_METHOD_CALLS.clear()
    INTERFACE_METHOD_RETURNS.clear()
    interface_calls, interface_returns = interface_method_facts(original_blocks, ns_aliases)
    INTERFACE_METHOD_CALLS.update(interface_calls)
    INTERFACE_METHOD_RETURNS.update(interface_returns)
    PRIVATE_MEMBER_LOCALS.clear()
    PUBLIC_MEMBER_LOCALS.clear()
    private_members, public_members = private_member_locals(original_blocks, ns_aliases)
    PRIVATE_MEMBER_LOCALS.update(private_members)
    PUBLIC_MEMBER_LOCALS.update(public_members)
    FILE_PRIVATE_CLASS_LOCALS.clear()
    FILE_PRIVATE_CLASS_LOCALS.update(file_private_class_locals(original_blocks, ns_aliases))
    for _owner, local in FILE_PRIVATE_CLASS_LOCALS:
        private = f"private::{local}"
        if private in CTOR_PARAM_TYPES:
            CTOR_PARAM_TYPES.setdefault(f"pkg:::{local}", CTOR_PARAM_TYPES[private])
    STATIC_TRAITS.clear()
    STATIC_TRAITS.update(static_traits(original_blocks, ns_aliases))
    INSTANCE_TRAITS.clear()
    INSTANCE_TRAITS.update(instance_traits(original_blocks, ns_aliases))
    INERT_CLASSES.clear()
    INERT_CLASSES.update(inert_classes(original_blocks, ns_aliases))
    if _CANONICAL is not None:
        _CANONICAL.clear()

_CANONICAL: dict[tuple[int, str | None], tuple[dict, tuple[list[str], list[str], set[str]]]] | None = None

def enable_canonical_cache() -> None:
    global _CANONICAL
    _CANONICAL = {}

def canonical_original(orig: dict, cls: str | None,
                       slot_context: tuple[str, str] | None = None,
                       initializer_class: str | None = None) -> tuple[list[str], list[str], set[str]]:
    hit = _CANONICAL.get((id(orig), cls, slot_context, initializer_class)) if _CANONICAL is not None else None
    if hit is not None and hit[0] is orig:
        return hit[1]
    result = canonical(orig["code"] or [], orig["exceptions"], orig["sig"]["ret"],
                       fixed_registers(orig["sig"]), cls, slot_context, orig["sig"]["params"], initializer_class)
    if _CANONICAL is not None:
        _CANONICAL[(id(orig), cls, slot_context, initializer_class)] = (orig, result)
    return result

def compare_one(orig: dict, comp: dict, key: str = "") -> tuple[str, str]:
    code_c = comp["code"] or []
    if any(line.startswith("pushstring 'BH_SPLICE") for line in code_c):
        return "splice", "BH_SPLICE stub"
    if orig["sig"] != comp["sig"]:
        for field in ("params", "ret", "flags", "optional"):
            if orig["sig"][field] != comp["sig"][field]:
                return "signature", f"signature {field}"
    code_o = orig["code"] or []
    if code_o == code_c and orig["exceptions"] == comp["exceptions"]:
        return "equal", ""
    if rule_audited_sdk_constant_folds(
            code_o, orig["exceptions"], code_c, comp["exceptions"], key):
        return "equivalent", "sdk-constant-fold"
    cls = static_method_class(key)
    slot_context = method_slot_context(key)
    initializer_class = key[:-6] if key.endswith("/iinit") else None
    code_o, exc_o, rules_o = canonical_original(orig, cls, slot_context, initializer_class)
    code_c, exc_c, rules_c = canonical(code_c, comp["exceptions"], comp["sig"]["ret"],
                                       fixed_registers(comp["sig"]), cls, slot_context, comp["sig"]["params"],
                                       initializer_class)
    if code_o == code_c and exc_o == exc_c:
        return "equivalent", " + ".join(sorted(rules_o | rules_c))
    if rule_audited_duplicate_static_receivers(
            code_o, exc_o, code_c, exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | {"duplicate-static-receiver"}))
    static_o, static_exc_o, static_rules_o = canonical_static_member_reads(code_o, exc_o, cls)
    static_c, static_exc_c, static_rules_c = canonical_static_member_reads(code_c, exc_c, cls)
    if (static_rules_o or static_rules_c) and static_o == static_c and static_exc_o == static_exc_c:
        return "equivalent", " + ".join(sorted(rules_o | rules_c | static_rules_o | static_rules_c))
    if rule_audited_storetype_method_2100_cfg(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"storetype-bundle-costume-cfg"}))
    if rule_audited_costumetype_method_7242_cfg(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"costumetype-upgrade-validation-cfg"}))
    if rule_audited_duplicate_rmw_receivers(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"duplicate-rmw-receiver"}))
    (integer_o, integer_exc_o), integer_hit_o = rule_double_before_integer_convert(static_o, static_exc_o)
    (integer_c, integer_exc_c), integer_hit_c = rule_double_before_integer_convert(static_c, static_exc_c)
    if ((integer_hit_o or integer_hit_c) and integer_o == integer_c
            and integer_exc_o == integer_exc_c):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c | {"double-before-integer-convert"}))
    if rule_audited_typed_numeric_literal_boundary(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"typed-numeric-literal-boundary"}))
    if rule_audited_uint_object_literal(
            static_o, static_exc_o, static_c, static_exc_c, key,
            comp["code"] or []):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"uint-object-literal"}))
    if rule_audited_terminal_boolean_layout(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"terminal-boolean-layout"}))
    if rule_audited_multi_typed_numeric_literals(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"multi-typed-numeric-literals"}))
    if rule_audited_multi_typed_numeric_literals_followup(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"multi-typed-numeric-literals-followup"}))
    if rule_audited_integer_local_literal(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"integer-local-literal"}))
    if rule_audited_zero_number_call_boundary(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"zero-number-call-boundary"}))
    (enum_o, enum_exc_o), enum_hit_o = rule_audited_enum_class_argument(
        static_o, static_exc_o, key,
    )
    (enum_c, enum_exc_c), enum_hit_c = rule_audited_enum_class_argument(
        static_c, static_exc_c, key,
    )
    if ((enum_hit_o or enum_hit_c) and enum_o == enum_c
            and enum_exc_o == enum_exc_c):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"enum-class-argument"}))
    if rule_audited_controller_map_boundaries(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"controller-map-boundaries"}))
    if rule_audited_closed_map_local_stores(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"closed-map-local-stores"}))
    if rule_audited_closed_string_map_interface_boundary(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"closed-string-map-interface-boundary"}))
    if rule_audited_map_backing_has_key(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"map-backing-has-key"}))
    if rule_audited_closed_imap_local_store(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"closed-imap-local-store"}))
    if rule_audited_class25_nested_map_boundary(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"class25-nested-map-boundary"}))
    if rule_audited_controller_mapping_imap_join(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"controller-mapping-imap-join"}))
    if rule_audited_extension_context_factory_stores(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"extension-context-factory-store"}))
    if rule_audited_cast_conversion_boundary(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"cast-conversion-boundary"}))
    if rule_audited_object_local_store_coercions(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"object-local-store-coercion"}))
    if rule_audited_uint_increment(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"uint-increment"}))
    if rule_audited_modular_uint_arithmetic(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"modular-uint-arithmetic"}))
    if rule_audited_closed_reference_scalar_boundaries(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"closed-reference-scalar-boundaries"}))
    if rule_audited_function_coerce_boundaries(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"function-coerce-boundaries"}))
    if rule_audited_scalar_expression_boundaries(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"scalar-expression-boundaries"}))
    if rule_audited_class136_increment_temps(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"class136-increment-temps"}))
    if rule_audited_duplicate_empty_string_concats(
            static_o, static_exc_o, static_c, static_exc_c, key):
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c
            | {"duplicate-empty-string-concat"}))
    (jump_o, jump_exc_o), jump_hit_o = rule_idempotent_coerce_jump(static_o, static_exc_o)
    (jump_c, jump_exc_c), jump_hit_c = rule_idempotent_coerce_jump(static_c, static_exc_c)
    if (jump_hit_o or jump_hit_c) and jump_o == jump_c and jump_exc_o == jump_exc_c:
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c | {"idempotent-coerce-jump"}))
    int_o, int_hit_o = canonical_int_atoms(static_o)
    int_c, int_hit_c = canonical_int_atoms(static_c)
    if (int_hit_o or int_hit_c) and int_o == int_c and static_exc_o == static_exc_c:
        return "equivalent", " + ".join(sorted(
            rules_o | rules_c | static_rules_o | static_rules_c | {"same-int-atom"}))
    for a, b in zip(code_o, code_c):
        if a != b:
            sa, sb = shape(a), shape(b)
            if sa == sb:
                return "code", f"operand: {sa}"
            return "code", f"{sa} | {sb}"
    if len(code_o) != len(code_c):
        return "code", "length: " + ("original longer" if len(code_o) > len(code_c) else "compiled longer")
    return "code", "exceptions"

def compare(original: dict[str, dict], compiled: dict[str, dict], dropped: set[str] = frozenset()) -> dict:
    methods = {}
    for key, orig in original.items():
        if key in dropped and (key not in compiled or compare_one(orig, compiled[key], key)[0] != "equal"):
            methods[key] = {"status": "splice", "cause": "script init dropped by as3_fixups.py"}
            continue
        if key not in compiled:
            methods[key] = {"status": "missing", "cause": "no compiled method with this key"}
            continue
        if any(line.startswith("pushstring 'BH_SPLICE") for line in compiled[key]["code"] or []):
            methods[key] = {"status": "splice", "cause": "BH_SPLICE stub"}
            continue
        status, cause = compare_one(orig, compiled[key], key)
        entry = {"status": status, "cause": cause}
        if status == "equal" and orig["meta"] != compiled[key]["meta"]:
            entry["meta"] = {"original": orig["meta"], "compiled": compiled[key]["meta"]}
        if status == "code":
            entry["lines"] = [len(orig["code"] or []), len(compiled[key]["code"] or [])]
            reason = prologue_reason(key, orig["code"] or [], compiled[key]["code"] or [])
            if reason:
                entry["prologue"] = reason
        methods[key] = entry
    for key, entry in methods.items():
        parent = key
        while entry["status"] == "missing" and re.search(r"/fn\d+$", parent):
            parent = re.sub(r"/fn\d+$", "", parent)
            if methods.get(parent, {}).get("status") == "splice":
                entry.update(status="splice", cause=f"closure of BH_SPLICE stub {parent}")
    for key in compiled:
        if key not in original:
            methods[key] = {"status": "extra", "cause": "no original method with this key"}
    statuses = Counter(m["status"] for m in methods.values())
    causes = Counter(f"{m['status']}: {m['cause']}" for m in methods.values()
                     if m["status"] not in ("equal", "equivalent"))
    rules = Counter(r for m in methods.values() if m["status"] == "equivalent" for r in m["cause"].split(" + "))
    return {
        "totals": {"original": len(original), "compiled": len(compiled), **dict(sorted(statuses.items()))},
        "equal_with_stack_meta_diff": sum(1 for m in methods.values() if "meta" in m),
        "causes": [{"cause": c, "count": n} for c, n in causes.most_common()],
        "equivalence_rules": dict(rules.most_common()),
        "prologue_left": dict(Counter(m["prologue"] for m in methods.values() if "prologue" in m).most_common()),
        "methods": dict(sorted(methods.items())),
    }

def markdown(report: dict, top: int = 40) -> str:
    t = report["totals"]
    lines = [
        "# AS3 vs original: per-method comparison", "",
        f"Original methods: {t['original']}; compiled: {t['compiled']}.", "",
        "| Status | Methods |", "| --- | --- |",
    ]
    for status in ("equal", "equivalent", "splice", "signature", "code", "missing", "extra"):
        lines.append(f"| {status} | {t.get(status, 0)} |")
    lines += ["", f"Equal methods whose max_stack/locals/scope depth differ: {report['equal_with_stack_meta_diff']}.", "",
              f"## Top {top} causes", "", "| Count | Cause |", "| --- | --- |"]
    for item in report["causes"][:top]:
        cause = item["cause"].replace("|", "\\|")
        lines.append(f"| {item['count']} | `{cause}` |")
    return "\n".join(lines) + "\n"

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default=workspace_paths.default_version())
    parser.add_argument("--compiled", type=Path, help="SWC or SWF (default build/as3/<ver>/game.swc)")
    parser.add_argument("--original", type=Path, help="SWF (default build/as3/aliased.swf, else build/as3/renamed.swf)")
    parser.add_argument("--fixups", type=Path, help="as3_fixups.py report (default build/as3/<ver>/as3-fixups.json)")
    parser.add_argument("--map", type=Path, help="structural name map (default client/symbols/<ver>.json)")
    parser.add_argument("--report", type=Path, help="JSON output (default build/as3/<ver>/method-compare.json)")
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--exceptions", type=Path, help="JSON list of method keys allowed to differ")
    parser.add_argument("--require-equal", action="store_true")
    args = parser.parse_args(argv)
    if args.version != "10.11":
        use_version(args.version)

    out_dir = ROOT / "build" / "as3" / args.version
    compiled_path = args.compiled or out_dir / "game.swc"
    original_path = args.original or base_swf()
    for path in (compiled_path, original_path):
        if not path.exists():
            print(f"missing {path}: run tools/export_as3.py and data/tools/compile_as3.py first", file=sys.stderr)
            return 2
    fixups = args.fixups or out_dir / "as3-fixups.json"
    aliases = load_aliases(fixups)
    ns_aliases = load_class_names(args.map or ROOT / "client" / "symbols" / f"{args.version}.json")
    original_blocks = swf_blocks(original_path)
    prepare(original_blocks, ns_aliases)
    original = collect(original_blocks, ns_aliases=ns_aliases)
    compiled = collect(swf_blocks(compiled_path), aliases, ns_aliases)
    report = compare(original, compiled, load_dropped(fixups))
    report["inputs"] = {"original": str(original_path), "compiled": str(compiled_path), "aliases": aliases}
    path = args.report or out_dir / "method-compare.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.write_text(markdown(report), encoding="utf-8")
    t = report["totals"]
    print(f"{t['original']} original methods, {t['compiled']} compiled: "
          + ", ".join(f"{s} {t.get(s, 0)}" for s in ("equal", "equivalent", "splice", "signature", "code", "missing", "extra"))
          + f" -> {path}")
    for item in report["causes"][:10]:
        print(f"  {item['count']:6d}  {item['cause']}")
    if args.require_equal:
        allowed = set(json.loads(args.exceptions.read_text(encoding="utf-8"))) if args.exceptions else set()
        bad = [k for k, m in report["methods"].items()
               if m["status"] not in ("equal", "equivalent") and k not in allowed]
        if bad:
            print(f"{len(bad)} methods differ and are not listed as exceptions", file=sys.stderr)
            return 1
    return 0

def use_version(version: str) -> None:
    if version != "10.11":
        from tools import port_version_names
        for submod in _PASS_MODULES:
            port_version_names.apply_version_to_module(submod, version)
        port_version_names.apply_version_to_module(sys.modules[__name__], version)
        _sync_exports()

if workspace_paths.default_version() != "10.11":
    use_version(workspace_paths.default_version())

if __name__ == "__main__":
    sys.exit(main())
