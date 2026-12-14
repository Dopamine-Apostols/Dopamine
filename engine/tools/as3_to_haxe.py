from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
from tools import workspace_paths
from tools.as3_to_haxe_passes import (
    audited_rewrites,
    audited_tables,
    coercions,
    declarations,
    expressions,
    hoisting,
    late_fixups,
    lexer,
    state,
)

_PASS_MODULES = (
    state,
    audited_tables,
    lexer,
    hoisting,
    declarations,
    audited_rewrites,
    expressions,
    coercions,
    late_fixups,
)
_PASS_EXPORTS = (
    (state, ('ROOT', 'DEFAULT_OUTPUT', 'VERSION', 'DEOBFUSCATED_CLASSES', 'ALIASED_CLASSES', 'TYPE_MAP', 'TYPE_RE', 'ARRAY_CLASS_COMPARE_RE', 'ARRAY_CLASS_MARKER', 'PACKAGE_RE', 'CLASS_RE', 'IMPORT_RE', 'CONSTRUCTOR_RE', 'FUNCTION_RETURN_RE', 'VECTOR_CTOR_RE', 'VECTOR_CAST_RE', 'FOR_EACH_RE', 'FOR_IN_VAR_RE', 'FOR_IN_DYNAMIC_KEY_MARK', 'FOR_IN_TEXT_KEY_TYPES', 'GETTER_SETTER_RE', 'QUOTED_OBJECT_KEY_RE', 'STAR_TYPE_RE', 'OBFUSCATED_CLASS_RE', 'REGEX_LITERAL_RE', 'XML_LITERAL_RE', 'XML_ATTR_RE', 'AS3_HELPER', 'STRING_ARG_CALL', 'STRING_ARG_MACRO', 'AS3_CAST_CALL_TYPES', 'PACKAGE_FUNCTIONS', 'LEGACY_HAXE_INTERNAL_IMPORTS', 'ConvertStats', 'RAW', 'PLATFORM_MARKER_RE', 'PLATFORM_IMPORT_RE', 'RawStats', 'RAW_STATS', 'source_roots', 'iter_as_files', 'SINK_CHAIN_TEMP_LOCALS', 'SINK_HOISTED_LOCALS', 'FIELD_INIT_ORDER_PATH', 'HOISTED_LOCALS_PATH', '_HOISTED_LOCALS', 'TEMP_RECEIVERS_PATH', '_TEMP_RECEIVERS', 'load_temp_receivers', 'load_hoisted_locals', 'ELEMENT_TYPES_PATH', '_ELEMENT_TYPES', 'load_element_types', 'ELEMENT_TYPED_CONTAINERS', 'UNINIT_HOISTED_LOCALS', 'HOISTED_MARK', '_FIELD_INIT_ORDER', 'load_field_init_order', 'RECOVERED_METHODS_DIR', 'BH_SPLICE_RE', 'NATIVE_DICTIONARY_MARK', '_MOVIECLIP_API', '_FLASH_EXTERN_MEMBER_RE', 'movieclip_api', 'UNTYPED_STRING_CONCAT_OPERANDS', 'UINT_CLAMP_TERNARY_ARMS', 'RAW_STRING_THROWS', 'RAW_STRING_THROW_RE', 'NATIVE_FROM_CHAR_CODE', 'NATIVE_FROM_CHAR_CODE_RE', 'UINT_STRING_CONCATS', '_UINT_MEMBERS', 'load_uint_members', 'FILE_CACHE_DIR', 'FILE_CACHE_KEY', 'TREE_CLASS_NAMES', 'TREE_INT_PARAMS', 'TREE_STRING_PARAMS', 'CONVERT_KEY_FILE', 'CONVERT_WORKERS_ENV', 'version_build_dir', 'version_aliases', 'aliased_classes')),
    (audited_tables, ('AUDITED_PSEUDO_TYPED_VECTOR_LOCALS', 'AUDITED_PSEUDO_TYPED_REFERENCE_LOCALS', 'MINED_PSEUDO_TYPED_SKIPS', 'AUDITED_RELATIONAL_BRANCH_REWRITES', 'AUDITED_MATH_FLOOR_NUMBER_USES', 'AUDITED_EXPRESSION_REWRITES', 'AUDITED_REMOVE_CHILDREN_RECEIVERS', 'AUDITED_TYPED_ARRAY_READS', 'AUDITED_ARRAY_BOUNDARY_READS', 'AUDITED_TYPED_MAP_READS', 'AUDITED_TYPED_MAP_REWRITES', 'AUDITED_EXACT_VECTOR_READS', 'AUDITED_NATIVE_VECTOR_SPLICES', 'AUDITED_NATIVE_ARRAY_SPLICES', 'AUDITED_NATIVE_CONTAINER_CALLS', 'AUDITED_NATIVE_VECTOR_SLICES')),
    (lexer, ('strip_platform_lines', 'split_code', 'is_regex_start', 'skip_regex_literal', 'transform_code', 'protect_noncode', 'restore_noncode', 'unwrap_package', 'find_outer_close', 'regex_literal_end', '_enclosing_block', 'split_top_level_commas', 'split_top_level_operator', 'line_indent', '_matching_bracket', 'is_identifier_char', 'find_expression_start', 'parse_atom_left', 'find_matching_left', 'skip_space_left', 'find_expression_end', 'parse_atom_right', 'find_matching_right', 'skip_space_right', 'SWITCH_LOOP_KEYWORDS', '_block_keyword', 'strip_wrapping_parens', 'find_logical_rhs_end', 'split_ternary_skipping_strings', 'logical_or_value', 'logical_or_expression', 'is_string_led_concatenation', 'split_top_level_conditional', 'python_string_literal', 'nested_function_spans', 'paren_balance_outside_strings')),
    (hoisting, ('haxe_type', 'object_member_use', 'cast_promoted_local_downcasts', 'drop_string_literal_wrappers', 'RESTORE_CATCH_VARIABLES', '_CATCH_STORE_RE', 'restore_catch_variables', '_bind_catch_copies', '_CATCH_HEAD_RE', 'restore_unused_catch_variables', 'RESTORE_STATIC_INCREMENTS', 'STATIC_TEMP_DECL_RE', 'restore_static_increments', 'LEADING_VAR_RE', 'SINK_HOISTED_SKIPS', '_common_block_declaration', 'move_instance_field_initializers', 'ORDER_FIELD_INITIALIZERS', '_FIELD_INITIALIZER_LINE_RE', 'order_field_initializers', 'RESTORE_TEMP_RECEIVERS', '_RMW_SITE_RE', '_register_names', '_restore_method_temp_receivers', 'restore_temp_receivers', 'IMAP_ELEMENT', 'WIDE_ELEMENTS', 'ELEMENT_TYPE_SKIPS', 'PARAM_ELEMENT_SKIPS', '_cast_container_stores', 'restore_container_element_types', 'restore_double_literal_stores', '_NUMERIC_LITERAL_RE', '_UNARY_MINUS_BEFORE_RE', 'numeric_literal_tokens', 'POSITIONAL_DOUBLE_LITERALS', 'restore_double_literals', 'UINT_MARKER', '_UINT_MARKER_RE', 'restore_uint_literal_markers', 'restore_uint_constant_stores', 'cast_container_element_stores', '_cast_container_arguments', 'UNINIT_DECL_RE', 'UNINIT_HOISTED_SKIPS', 'UNINIT_PRIMITIVES', 'uninitialize_hoisted_locals', '_uninitialize_hoisted_body', 'TRY_SCOPE_HOISTED_LOCALS', '_TRY_HEAD_RE', '_NamedAt', '_try_block_declarations', '_maybe_read_unstored', '_first_use_at_top_level', 'RESCOPE_HOISTED_LOCALS', 'RESCOPE_HOISTED_SKIPS', 'ELSE_WRAP_HOISTED_LOCALS', '_ENDS_RETURN_RE', '_else_wrap_hoisted_body', '_HEADER_RE', '_CHAIN_RE', '_rescope_hoisted_body', '_stores_other_typed_local', 'original_field_init_order', 'CHAINED_FIELD_INITIALIZERS', 'field_init_predecessor', 'FIELD_INIT_RECEIVER_ANCHORS', 'field_init_anchor', 'field_init_is_first', 'place_field_initializers', 'add_default_constructor', 'add_known_interface_dynamic_members', 'normalize_primitive_null_defaults', 'QUALIFIED_INITIALIZERS_STAY', 'instance_initializer_needs_constructor')),
    (declarations, ('UNWRAP_BOOL_STRING_CONCATS', 'unwrap_bool_string_concats', 'INLINE_POSTFIX_INDEX_TEMPS', '_NAME_CHAIN', 'POSTFIX_INDEX_TEMP_RE', '_PURE_TEMP_VALUE_RE', 'inline_postfix_index_temps', 'INLINE_CALL_SPILL_TEMPS', 'CALL_SPILL_TEMP_RE', 'COMPOUND_SPILL_TEMP_RE', 'inline_call_spill_temps', 'CHAIN_ASSIGN_RE', 'CHAIN_TEMP_DECL_RE', 'STATIC_INCREMENT_STATEMENT_RE', 'STATIC_INCREMENT_TEMP_DECL_RE', 'TEMP_REGISTER_KINDS', 'sink_chain_temp_locals', '_brace_blocks', '_statement_block', '_sink_chain_temp_body', '_sink_temp_register_body', 'HOISTED_LOCAL_RE', 'SINK_HOISTED_DEFAULTS', 'sink_hoisted_locals', '_hoisted_segments', '_sink_hoisted_body', 'promote_pseudo_typed_null_as_locals', 'convert_types', 'convert_type_text', 'convert_vector_type_syntax', 'find_generic_type_end', 'convert_member_syntax', 'add_getter_properties', 'add_interface_getter_properties', 'convert_property_setter_returns', 'SELF_ASSIGNMENT_CASTS', 'remove_self_assignments', 'NONCONSTANT_DEFAULT_RE', 'coerce_float_math_int_initializers', 'convert_nonconstant_parameter_defaults', 'initialize_reference_locals', 'HAXE_ONLY_KEYWORDS', 'normalize_reserved_identifiers', 'split_multi_var_declarations', 'split_multi_var_line', 'TYPED_FOR_EACH_TYPES', 'convert_for_each_loops', 'FUNCTION_START_RE', '_for_each_var_used_after', 'parse_for_each_header', 'convert_c_style_for_loops', '_insert_for_increment_before_continues', 'restore_literal_comparisons', 'AUDITED_FUNCTION_VECTOR_FIELDS', 'restore_audited_function_vector_types', 'vector_casts', 'convert_dynamic_new', 'BOOT_INIT_STUB', 'recover_boot_document_init', 'apply_recovered_methods', 'MEMBER_FUNCTION_RE', 'convert_dynamic_clip_fields')),
    (audited_rewrites, ('MINED_PSEUDO_TYPED_REFERENCE_LOCALS', 'MINED_QUALIFIED_REFERENCE_LOCALS', 'mined_reference_matches', 'promote_mined_pseudo_typed_reference_locals', 'restore_audited_pseudo_typed_reference_locals', 'restore_audited_native_date_construction', 'restore_audited_bombsketball_relational_branch', 'AUDITED_NATIVE_ERROR_MESSAGE_REWRITES', 'restore_audited_relational_branches', 'restore_audited_native_error_messages', 'apply_audited_method_rewrites', 'audited_needle', 'remove_audited_unused_number_local', 'restore_known_string_array_literal_comparisons', 'AUDITED_MATH_FLOOR_NUMBER_INITIALIZERS', 'restore_audited_expression_semantics', 'STATIC_LITERAL_STRING_INIT_RE', 'STATIC_LITERAL_UINT_INIT_RE', 'STATIC_CAST_UINT_INIT_RE', '_static_uint_literal', 'restore_audited_static_string_literals', 'AUDITED_DISPLAY_OBJECT_CALL_ARGUMENTS', 'AUDITED_DISPLAY_OBJECT_ASSIGNMENTS', 'restore_audited_remove_children_receiver_coercions', 'restore_audited_display_object_boundaries', 'restore_audited_math_floor_number_initializers', 'AUDITED_COERCED_STRING_ARRAY_READS', 'restore_audited_typed_array_read_body', 'restore_audited_typed_array_reads', 'restore_audited_array_boundaries', 'restore_audited_typed_map_reads', 'TYPED_IMAP_READS', 'TYPED_MAP_H_READS', 'TYPED_IMAP_READ_SKIPS', '_IMAP_READ_RE', '_copied_map_element', 'restore_typed_imap_reads', 'IMAP_LOCAL_STORES', '_IMAP_LOCAL_DECL_RE', 'IMAP_LOCAL_STORE_SKIPS', '_TYPED_CAST_RE', 'restore_imap_local_stores', 'UINT_PRE_INCREMENTS', '_UINT_PRE_INCREMENT_RE', 'restore_uint_pre_increments', 'WIDE_ARRAY_READS', '_WIDE_ARRAY_READ_RE', 'restore_wide_array_reads', 'MAP_SPEC_RECEIVER_CASTS', '_MAP_H_RECEIVER_RE', 'restore_map_spec_receiver_casts', 'NATIVE_IS_TYPE_CHECKS', '_IS_TYPE_RE', '_HELPER_IS_TYPES', 'convert_native_is_type_checks', '_RAWDATA_STORE_RE', 'convert_native_rawdata_stores', '_DYNAMIC_TEMP_DECL_RE', 'type_native_receiver_temps', 'NATIVE_ARRAY_SPLICES', '_ARRAY_SPLICE_RE', 'convert_native_array_splices', '_known_ring_vector_key', '_restore_known_ring_vector_call', 'restore_known_ring_vector_accesses')),
    (expressions, ('NEGATED_LOGICAL_RE', 'convert_negated_logical_values', 'UNUSED_REST_RE', 'convert_unused_rest_callbacks', 'fix_as3_multiplicative_modulo_precedence', '_BITWISE_LEVELS', '_BITWISE_BOUNDARY_OPS', '_bitwise_operator_at', '_regroup_bitwise_segment', 'fix_as3_bitwise_precedence', 'convert_package_function_imports', 'convert_package_function_calls', 'qualify_big_window_members', 'normalize_legacy_haxe_internal_imports', 'E4X_TYPE_RE', 'import_e4x_types', 'normalize_haxe_type_names', 'STD_SHADOW_RENAMES', 'STD_SHADOW_XML_PACKAGE_RENAMES', 'STD_SHADOW_TYPE_RE', 'STD_SHADOW_QUALIFIED_RE', 'STD_SHADOW_BARE_RE', 'rename_std_shadowing_types', 'std_shadow_output_stem', 'convert_parenthesized_new', 'convert_as_is_operators', 'convert_binary_type_operator', 'is_word_operator', 'find_type_end', 'convert_in_operators', 'is_for_header_before', 'convert_try_finally', 'LOOP_HEAD_RE', 'SIMPLE_RETURN_RE', 'labeled_breaks_across_loops', 'find_enclosing_open_brace', 'lower_switch_label_exits_across_loops', 'convert_labeled_breaks', 'wrap_switch_statements', '_wrap_switches', 'switch_direct_jumps', '_shim_switch', 'SWITCH_CASE_LABEL_RE', 'switch_case_bodies', 'strip_terminal_case_breaks', 'switch_fallthrough_cases', 'collapse_empty_integer_case_groups', 'haxe_type_value', 'convert_regex_literals', 'convert_regex_splits', 'convert_coercion_calls', 'specialize_binary_math_calls', 'convert_class_cast_calls', 'CAST_CALL_EXCLUDED', 'convert_flash_constants', 'convert_comma_expressions', 'comma_helper_expression', 'is_condition_parenthesis', 'is_call_parenthesis', 'is_comma_assignment_part', 'convert_regex_string_replace', 'convert_for_in_loops', 'CHAINED_INDEX_STORE_RE', 'convert_index_assignments', 'statement_semicolon', 'convert_length_assignments', 'chained_index_assignment', 'convert_index_reads', 'convert_dynamic_field_access', 'convert_numeric_dynamic_operations', 'convert_compound_assignment_call_args', 'wrap_index_numeric_operations', 'find_numeric_rhs_end', 'convert_as3_string_methods', 'INDEXABLE_TYPE_PATTERN', 'TYPED_FIELD_CHAIN_INDEX_OF', '_indexable_fields', '_flat_postfix_chain', '_postfix_chain', 'DECLARED_ARRAY_SLICES', '_SLICE_TARGET_RE', 'restore_declared_array_slices', 'restore_typed_index_of_body', 'restore_typed_index_of_calls', 'AUDITED_TYPED_VECTOR_READS', 'restore_typed_vector_index_read_body', 'restore_typed_vector_index_reads', 'restore_typed_vector_sort_body', 'restore_typed_vector_sorts', 'restore_typed_array_index_write_body', 'restore_typed_array_index_writes', 'convert_as3_number_methods', 'convert_as3_array_methods', 'restore_audited_native_vector_methods', 'convert_remove_child_calls', 'convert_error_name_reads', 'convert_logical_value_expressions', 'STRING_WRAPPER_RE', 'convert_string_wrapper_logical_or', 'is_parenthesized_ternary', 'DYNAMIC_RETURN_FUNCTION_RE', 'RETURN_RE', 'convert_dynamic_return_logical_or', 'convert_assignment_logical_or', 'NUMERIC_BRANCH_RE', 'stringify_concat_ternary_numbers', 'convert_call_argument_default_or', 'OBJECT_LITERAL_KEY_RE', 'convert_object_literal_logical_or', 'is_boolean_value_expression', 'convert_helper_call_logical_or', 'convert_parenthesized_helper_logical_or', 'convert_coercion_logical_or', 'fix_logical_bitwise_zero_comparisons', 'fix_numeric_comparison_or_guard', 'fix_casted_index_as_type')),
    (coercions, ('fix_numeric_value_property_coercion', 'fix_malformed_logical_or_bool_call', 'convert_known_screen_assignment_casts', 'convert_uint_returns', '_DYNAMIC_INT_FUNCTION', '_FIELD', '_FIELD_ARITHMETIC_RETURN', 'convert_dynamic_comparator_returns', 'fix_type_frontier_value_shapes', 'fix_logical_and_value_comparison_grouping', 'fix_logical_and_numeric_tail', 'fix_bool_relational_comparison_grouping', 'fix_malformed_if_not_bitwise_comparison', 'fix_boolean_numeric_comparisons', '_top_level_numeric_bitwise', 'fix_logical_bitwise_operand_truthiness', 'fix_logical_null_comparisons', 'convert_numeric_not_expressions', '_has_top_level_ternary', 'convert_parenthesized_logical_values', 'is_negated_parenthesis', 'convert_typed_var_initializers', 'convert_reference_typed_initializers', 'reference_typed_ternary_has_matching_call_arms', 'ternary_arm_callee', 'convert_reference_typed_assignments_scoped', 'convert_reference_typed_assignments_in_body', 'convert_class_typed_assignments', 'convert_class_typed_assignments_in_body', 'should_cast_reference_type', 'convert_reference_typed_assignment', 'convert_default_logical_or_calls', 'convert_call_argument_logical_or', 'convert_known_argument_coercions', 'cast_arg', 'string_arg', 'DECLARED_STRING_ARGUMENTS', '_CHAIN_LINK_RE', 'is_declared_string_expression', 'convert_single_string_arg_methods', 'convert_class_714_string_args', 'convert_named_call_args', 'convert_display_object_args', 'convert_method_4623_args', 'convert_string_returns', 'convert_string_typed_initializers', 'convert_function_scoped_typed_assignments', 'statically_boolean_expression', 'remove_boolean_branch_helpers_from_body', 'remove_redundant_boolean_branch_helpers', 'collect_visible_value_types', 'function_value_types', 'typed_ternary_arm_matches', 'typed_field_ternary_can_cast', 'LITERAL_TERNARY_FLOATS', 'literal_ternary', 'uint_literal_ternary', '_cut_inside_block', 'apply_function_typed_assignments', 'TYPE_TESTED_DOWNCAST_RE', 'convert_type_tested_downcasts', 'TYPED_RETURN_HEAD_RE', 'LOCAL_RETURN_RE', 'convert_type_tested_returns', 'TYPED_NULL_CONDITIONAL_RE', 'convert_typed_null_conditionals', 'TYPE_TESTED_DOWNCASTS', 'MINED_STRING_LOCALS', 'MINED_STRING_LOCAL_SKIPS', 'convert_pseudo_string_local_assignments', 'is_large_integer_literal', 'convert_logical_boolean_assignments', '_single_comparison_operands', 'convert_comparison_chain_booleans', 'parenthesize_simple_chained_ternaries', '_parens_balanced', '_balanced_top_level_ternary', 'fix_ternary_comparison_grouping', 'fix_unmatched_logical_and_ternary_grouping', 'fix_logical_and_ternary_result_comparison', 'paren_depth_at', 'find_token_at_depth', 'convert_flash_abstract_compatibility', 'truthy_value_for_boolean_logic', 'is_inside_condition', 'convert_ternary_truthiness', 'find_ternary_questions', 'find_ternary_condition_start', 'convert_ternary_branch_logical_or', 'convert_truthy_conditions', 'convert_truthy_expression', 'convert_logical_or_calls_in_boolean', '_value_argument_position', 'boolean_condition_value', 'convert_logical_operand_truthiness', 'convert_truthy_part', 'convert_xml_literals', 'XML_MEMBERS', 'XML_TYPED_DECL_RE', 'convert_e4x_typed_children', 'force_mixed_array_literals', 'convert_layer_idioms', 'convert_wide_bitwise_literals', 'convert_mathmax_compound_position', 'convert_object_literal_index', 'convert_e4x_attributes', 'convert_typeof_operators', 'convert_reserved_property_access', 'convert_delete_operators', 'declare_temp_locals', 'hoist_block_scoped_vars', 'split_recursive_function_vars', 'hoist_vars_in_function_body', '_referenced_before_redeclaration', 'CATCH_DEFAULT_RETURNS', '_terminal_catch_close', 'add_missing_return_defaults', 'convert_bare_returns_in_value_functions', 'keep_terminal_switch_void_default', 'convert_void_return_nulls', 'convert_is_guarded_returns', 'needs_default_return', 'fill_bare_typed_returns', 'default_return_for_type', 'containing_block_end', 'brace_depth_at', 'collect_unsupported', 'layer_int_params', 'coerce_layer_int_arguments', 'tree_string_params', 'coerce_string_parameter_arguments')),
    (late_fixups, ('_CONCAT_OPERAND_RE', '_single_concat_operand', 'untype_string_concat_operands', 'UINT_CLAMP_TERNARY_RE', 'restore_uint_clamp_ternary_arms', 'UINT_STRING_CONCAT_RE', 'UINT_STRING_CONCAT_SKIPS', 'convert_uint_string_concats', 'EMPTY_VECTOR_NEW_RE', 'EMPTY_CALL_RE', 'convert_empty_vector_constructors', 'fix_autopilot_test_community_ternary', 'statement_paren_balances', 'fix_multiline_push_continuations', 'fix_open_concat_early_close', 'fix_parenthesized_ternary_continuation', 'fix_assignment_ternary_concat', 'fix_std_string_ternary_concat', 'fix_chained_ternary_concat_closers', '_statement_paren_balance', 'fix_multiline_false_branch_ternary_concat', 'fix_set_index_trailing_arithmetic', 'fix_nested_string_ternary_returns', 'fix_std_string_false_branch_concat', 'fix_malformed_equality_ternaries', 'fix_regex_exec_assignment_grouping', 'fix_unclosed_var_ternary_initializer', 'fix_unclosed_multiline_var_ternary_initializer', 'fix_unclosed_multiline_return_grouping', 'fix_unclosed_std_string_ternaries', 'fix_logical_or_ternary_helpers', 'fix_bitwise_ternary_concat_condition', 'fix_multiline_ternary_string_continuation', 'fix_numeric_sum_string_concat', 'fix_nested_call_concat_closer', 'fix_unclosed_multiline_assignment_concat', 'STRING_LITERAL_TEXT_RE', 'fix_unclosed_multiline_call_concat', 'fix_ternary_bitwise_branches', 'fix_ternary_bitwise_comparison_grouping', 'fix_bitwise_ternary_chain_grouping', 'fix_extra_ternary_call_closer', 'fix_extra_set_index_closer', 'fix_extra_assignment_closer', 'fix_extra_ternary_argument_closer', 'fix_extra_ternary_field_assignment_closer', 'fix_extra_return_ternary_closer', 'fix_return_ternary_concat_closer', 'fix_ternary_field_access_grouping', '_mask_strings', '_insert_grouping_outside_strings', 'fix_numeric_ternary_arithmetic_grouping', 'fix_numeric_cast_ternary_branch_grouping', 'fix_numeric_cast_division_ternary_grouping', 'fix_numeric_cast_shift_grouping', 'fix_numeric_cast_shift_division_grouping', 'fix_ternary_boolean_tail_grouping', 'fix_condition_logical_or_grouping', 'fix_reference_ternary_cast_grouping', 'find_top_level_token', '_cast_closes_before_argument_comma', 'fix_numeric_cast_modulo', 'fix_unclosed_numeric_casts', 'fix_early_call_close_before_concat', 'output_path_for', 'AS3_FIELD_RE', '_as3_class_file', 'AS3_UNSET_VALUES', 'hoist_block_vars_used_after', 'qualify_inherited_statics', '_SUBCLASS_SCAN', '_subclass_members', 'rename_shadowing_private_fields', 'copy_runtime_sources', 'render_summary')),
)
_STATE_VAR_NAMES = ('ROOT', 'DEFAULT_OUTPUT', 'VERSION', 'DEOBFUSCATED_CLASSES', 'ALIASED_CLASSES', 'TYPE_MAP', 'TYPE_RE', 'ARRAY_CLASS_COMPARE_RE', 'ARRAY_CLASS_MARKER', 'PACKAGE_RE', 'CLASS_RE', 'IMPORT_RE', 'CONSTRUCTOR_RE', 'FUNCTION_RETURN_RE', 'VECTOR_CTOR_RE', 'VECTOR_CAST_RE', 'FOR_EACH_RE', 'FOR_IN_VAR_RE', 'FOR_IN_DYNAMIC_KEY_MARK', 'FOR_IN_TEXT_KEY_TYPES', 'GETTER_SETTER_RE', 'QUOTED_OBJECT_KEY_RE', 'STAR_TYPE_RE', 'OBFUSCATED_CLASS_RE', 'REGEX_LITERAL_RE', 'XML_LITERAL_RE', 'XML_ATTR_RE', 'AS3_HELPER', 'STRING_ARG_CALL', 'STRING_ARG_MACRO', 'AS3_CAST_CALL_TYPES', 'PACKAGE_FUNCTIONS', 'LEGACY_HAXE_INTERNAL_IMPORTS', 'RAW', 'PLATFORM_MARKER_RE', 'PLATFORM_IMPORT_RE', 'RAW_STATS', 'SINK_CHAIN_TEMP_LOCALS', 'SINK_HOISTED_LOCALS', 'FIELD_INIT_ORDER_PATH', 'HOISTED_LOCALS_PATH', '_HOISTED_LOCALS', 'TEMP_RECEIVERS_PATH', '_TEMP_RECEIVERS', 'ELEMENT_TYPES_PATH', '_ELEMENT_TYPES', 'ELEMENT_TYPED_CONTAINERS', 'UNINIT_HOISTED_LOCALS', 'HOISTED_MARK', '_FIELD_INIT_ORDER', 'RECOVERED_METHODS_DIR', 'BH_SPLICE_RE', 'NATIVE_DICTIONARY_MARK', '_MOVIECLIP_API', '_FLASH_EXTERN_MEMBER_RE', 'UNTYPED_STRING_CONCAT_OPERANDS', 'UINT_CLAMP_TERNARY_ARMS', 'RAW_STRING_THROWS', 'RAW_STRING_THROW_RE', 'NATIVE_FROM_CHAR_CODE', 'NATIVE_FROM_CHAR_CODE_RE', 'UINT_STRING_CONCATS', '_UINT_MEMBERS', 'FILE_CACHE_DIR', 'FILE_CACHE_KEY', 'TREE_CLASS_NAMES', 'TREE_INT_PARAMS', 'TREE_STRING_PARAMS', 'CONVERT_KEY_FILE', 'CONVERT_WORKERS_ENV')


def _sync_exports() -> None:
    ns = globals()
    for mod, names in _PASS_EXPORTS:
        for name in names:
            ns[name] = getattr(mod, name)


_sync_exports()


def convert_expressions(text: str) -> str:
    protected_text, protected = protect_noncode(text)
    protected = [
        REGEX_LITERAL_RE.sub(lambda m: f"{m.group('prefix')}{AS3_HELPER}.re("
                             f"{python_string_literal(m.group('body').replace(chr(92) + chr(34), chr(34)))}, "
                             f"{python_string_literal(m.group('flags'))})", span)
        if span.startswith("/") and not span.startswith(("//", "/*")) else span
        for span in protected
    ]
    protected_text = fix_as3_multiplicative_modulo_precedence(protected_text)
    protected_text = fix_as3_bitwise_precedence(protected_text)
    protected_text = re.sub(r"\bundefined\b", "null", protected_text)
    protected_text = re.sub(r"(?<![\.\w])NaN\b", "Math.NaN", protected_text)
    protected_text = re.sub(r"(?<![\.\w])Infinity\b", "Math.POSITIVE_INFINITY", protected_text)
    protected_text = re.sub(r"(?<![\.\w])isNaN\s*\(", "Math.isNaN(", protected_text)
    protected_text = re.sub(r"\bInt\.MAX_VALUE\b", f"{AS3_HELPER}.INT_MAX_VALUE", protected_text)
    protected_text = re.sub(r"\bUInt\.MAX_VALUE\b", f"{AS3_HELPER}.UINT_MAX_VALUE", protected_text)
    protected_text = re.sub(r"\bFloat\.MAX_VALUE\b", f"{AS3_HELPER}.FLOAT_MAX_VALUE", protected_text)
    protected_text = re.sub(r"\b(U?Int|Float)\.MIN_VALUE\b",
                            lambda m: f"{AS3_HELPER}.{m.group(1).upper()}_MIN_VALUE", protected_text)
    protected_text = convert_parenthesized_new(protected_text)
    protected_text = convert_xml_literals(protected_text)
    protected_text = convert_as_is_operators(protected_text)
    protected_text = convert_regex_literals(protected_text)
    protected_text = convert_regex_splits(protected_text, protected)
    protected_text = convert_delete_operators(protected_text)
    protected_text = convert_layer_idioms(protected_text)
    protected_text = force_mixed_array_literals(protected_text)
    protected_text = convert_object_literal_index(protected_text)
    protected_text = convert_e4x_attributes(protected_text)
    protected_text = convert_reserved_property_access(protected_text)
    protected_text = convert_typeof_operators(protected_text)
    protected_text = convert_coercion_calls(protected_text)
    protected_text = convert_wide_bitwise_literals(protected_text)
    protected_text = convert_mathmax_compound_position(protected_text)
    protected_text = stringify_concat_ternary_numbers(protected_text)
    own = CLASS_RE.search(protected_text)
    protected_text = coerce_layer_int_arguments(protected_text, own.group(1) if own else None)
    protected_text = coerce_string_parameter_arguments(protected_text)
    protected_text = convert_comma_expressions(protected_text)
    protected_text = convert_for_in_loops(protected_text)
    protected_text = convert_in_operators(protected_text)
    protected_text = convert_index_assignments(protected_text)
    protected_text = convert_length_assignments(protected_text)
    protected_text = convert_index_reads(protected_text)
    protected_text = convert_numeric_dynamic_operations(protected_text)
    protected_text = convert_dynamic_field_access(protected_text)
    protected_text = convert_as3_string_methods(protected_text)
    protected_text = convert_as3_number_methods(protected_text)
    protected_text = convert_as3_array_methods(protected_text)
    protected_text = convert_remove_child_calls(protected_text)
    protected_text = convert_error_name_reads(protected_text)
    protected_text = convert_flash_constants(protected_text)
    protected_text = convert_numeric_not_expressions(protected_text)
    protected_text = convert_comparison_chain_booleans(protected_text)
    protected_text = convert_logical_value_expressions(protected_text)
    protected_text = convert_parenthesized_logical_values(protected_text)
    protected_text = convert_logical_boolean_assignments(protected_text)
    protected_text = fix_logical_bitwise_zero_comparisons(protected_text)
    protected_text = convert_ternary_truthiness(protected_text)
    protected_text = convert_truthy_conditions(protected_text)
    protected_text = convert_logical_operand_truthiness(protected_text)
    protected_text = fix_logical_bitwise_zero_comparisons(protected_text)
    protected_text = convert_typed_var_initializers(protected_text)
    protected_text = convert_reference_typed_initializers(protected_text)
    protected_text = convert_flash_abstract_compatibility(protected_text)
    protected_text = convert_known_argument_coercions(protected_text)
    protected_text = convert_call_argument_logical_or(protected_text)
    protected_text = convert_coercion_logical_or(protected_text)
    protected_text = fix_numeric_comparison_or_guard(protected_text)
    protected_text = fix_casted_index_as_type(protected_text)
    protected_text = fix_numeric_value_property_coercion(protected_text)
    protected_text = fix_malformed_logical_or_bool_call(protected_text)
    protected_text = convert_known_screen_assignment_casts(protected_text)
    protected_text = fix_type_frontier_value_shapes(protected_text)
    protected_text = fix_malformed_if_not_bitwise_comparison(protected_text)
    protected_text = fix_boolean_numeric_comparisons(protected_text)
    protected_text = fix_logical_bitwise_operand_truthiness(protected_text)
    protected_text = fix_boolean_numeric_comparisons(protected_text)
    protected_text = fix_logical_null_comparisons(protected_text)
    protected_text = convert_negated_logical_values(protected_text)
    protected_text = convert_unused_rest_callbacks(protected_text)
    protected_text = restore_literal_comparisons(protected_text)
    protected_text = re.sub(r"=\(=\s*null\)", "== null", protected_text)
    protected_text = re.sub(r"\bif\(\((?P<cond>[^;\n?]+\|\|[^;\n?]+== null)\s*\?", r"if((\g<cond>) ?", protected_text)
    protected_text = re.sub(r"=\(=\s*port\.runtime\.As3\.toBool\(([^)]+)\)\s*\?", r"== \1 ?", protected_text)
    protected_text = re.sub(r"=\(=\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\?", r"== \1 ?", protected_text)
    protected_text = re.sub(r"=\(=\s*(-?\d+)\s*\?", r"== \1 ?", protected_text)
    protected_text = re.sub(
        r"(testCommunity)\(port\.runtime\.As3\.index\(c\.args,\s*0\)\)\s*==\s*\"get\"\s*\?\s*(port\.runtime\.As3\.toInt\(port\.runtime\.As3\.index\(c\.args,\s*1\)\))\s*:\s*(-?\d+)",
        '\\1(port.runtime.As3.index(c.args, 0) == "get" ? \\2:\\3)',
        protected_text,
    )
    return restore_noncode(protected_text, protected)

def convert_text(text: str, source_name: str = "<memory>") -> tuple[str, ConvertStats]:
    package_name, body = unwrap_package(text)
    body = re.sub(r"\bnew\s+Dictionary\s*\(", f"new {NATIVE_DICTIONARY_MARK}(", body)
    body = recover_boot_document_init(body)
    body = apply_recovered_methods(body)
    first_class = CLASS_RE.search(body)
    body = restore_double_literals(body, first_class.group(1) if first_class else None)
    body = restore_static_increments(body)
    body = restore_catch_variables(body)
    body = restore_unused_catch_variables(body)
    body = restore_temp_receivers(body)
    body = inline_postfix_index_temps(body)
    body = inline_call_spill_temps(body)
    body = unwrap_bool_string_concats(body)
    if SINK_HOISTED_LOCALS:
        body = sink_hoisted_locals(body)
    if UNINIT_HOISTED_LOCALS:
        body = uninitialize_hoisted_locals(body)
    if SINK_CHAIN_TEMP_LOCALS:
        body = sink_chain_temp_locals(body)
    body = restore_audited_pseudo_typed_reference_locals(body)
    body = promote_mined_pseudo_typed_reference_locals(body)
    body = restore_audited_bombsketball_relational_branch(body)
    body = restore_audited_relational_branches(body)
    body = restore_audited_native_error_messages(body)
    body = remove_audited_unused_number_local(body)
    class_match = CLASS_RE.search(body)
    class_name = class_match.group(1) if class_match else None
    class_names = {match.group(1) for match in CLASS_RE.finditer(body)}
    class_extends = bool(class_name and re.search(rf"\bclass\s+{re.escape(class_name)}\s+extends\b", body))
    parent_match = re.search(r"\bclass\s+[A-Za-z_]\w*\s+extends\s+([A-Za-z_]\w*)", body)
    parent_name = parent_match.group(1) if parent_match else None

    body = restore_audited_function_vector_types(body)
    body = convert_types(body)
    body = restore_container_element_types(body, class_name)
    body = restore_double_literal_stores(body, class_name)
    body = normalize_primitive_null_defaults(body)
    body = convert_member_syntax(body, class_name, class_extends, class_names)
    body = convert_property_setter_returns(body)
    body = move_instance_field_initializers(body, class_name)
    body = order_field_initializers(body, class_name)
    body = normalize_reserved_identifiers(body)
    body = split_multi_var_declarations(body)
    body = convert_c_style_for_loops(body)
    body = convert_try_finally(body)
    body = lower_switch_label_exits_across_loops(body)
    body = convert_labeled_breaks(body)
    body = remove_self_assignments(body)
    body = collapse_empty_integer_case_groups(body)
    body = wrap_switch_statements(body)
    body = convert_expressions(body)
    body = restore_audited_native_date_construction(body)
    body = restore_audited_native_vector_methods(body)
    body = restore_audited_expression_semantics(body)
    body = restore_audited_remove_children_receiver_coercions(body)
    body = restore_audited_display_object_boundaries(body)
    body = restore_audited_math_floor_number_initializers(body)
    body = restore_known_string_array_literal_comparisons(body)
    body = restore_audited_typed_array_reads(body)
    body = restore_audited_array_boundaries(body)
    body = restore_audited_typed_map_reads(body)
    body = restore_typed_imap_reads(body, class_name)
    body = restore_imap_local_stores(body, class_name)
    body = restore_wide_array_reads(body, class_name)
    body = restore_uint_pre_increments(body)
    body = restore_known_ring_vector_accesses(body)
    body = restore_typed_index_of_calls(body)
    body = restore_declared_array_slices(body)
    body = restore_typed_vector_index_reads(body)
    body = restore_typed_vector_sorts(body)
    body = restore_typed_array_index_writes(body)
    body = normalize_primitive_null_defaults(body)
    body = convert_nonconstant_parameter_defaults(body)
    body = coerce_float_math_int_initializers(body)
    body = re.sub(rf"{re.escape(AS3_HELPER)}\.isType\(([^(),]+), UInt\)", rf"{AS3_HELPER}.isUInt(\1)", body)
    helper = re.escape(AS3_HELPER)
    body = re.sub(rf"(?:Std\.isOfType|{helper}\.isType)\(([^(),]+), ByteArray\)", rf"{AS3_HELPER}.isByteArray(\1)", body)
    body = re.sub(rf"{helper}\.asType\(([^(),]+), ByteArray\)", rf"{AS3_HELPER}.asByteArray(\1)", body)
    body = initialize_reference_locals(body)
    body = convert_flash_constants(body)
    body = convert_default_logical_or_calls(body)
    body = restore_literal_comparisons(body)
    body = convert_regex_string_replace(body)
    body = convert_package_function_imports(body)
    body = convert_package_function_calls(body)
    body = qualify_big_window_members(body, parent_name)
    body = normalize_legacy_haxe_internal_imports(body)
    body = import_e4x_types(body)
    body = normalize_haxe_type_names(body)
    body = declare_temp_locals(body)
    body = split_recursive_function_vars(body)
    body = hoist_block_scoped_vars(body)
    body = initialize_reference_locals(body)
    body = convert_function_scoped_typed_assignments(body)
    protected_body, protected_parts = protect_noncode(body)
    body = restore_noncode(convert_string_wrapper_logical_or(protected_body), protected_parts)
    body = convert_is_guarded_returns(body)
    body = convert_bare_returns_in_value_functions(body)
    body = convert_void_return_nulls(body)
    body = fill_bare_typed_returns(body)
    body = add_missing_return_defaults(body)
    body = add_default_constructor(body, class_name, class_extends)
    body = add_known_interface_dynamic_members(body, class_name)
    body = fix_autopilot_test_community_ternary(body)
    body = parenthesize_simple_chained_ternaries(body)
    body = fix_chained_ternary_concat_closers(body)
    body = fix_multiline_push_continuations(body)
    body = fix_multiline_false_branch_ternary_concat(body)
    body = fix_set_index_trailing_arithmetic(body)
    body = fix_nested_string_ternary_returns(body)
    body = fix_std_string_false_branch_concat(body)
    body = fix_unclosed_std_string_ternaries(body)
    body = fix_logical_or_ternary_helpers(body)
    body = fix_bitwise_ternary_concat_condition(body)
    body = fix_multiline_ternary_string_continuation(body)
    body = fix_numeric_sum_string_concat(body)
    body = fix_nested_call_concat_closer(body)
    body = fix_unclosed_multiline_assignment_concat(body)
    body = fix_unclosed_multiline_call_concat(body)
    body = fix_ternary_bitwise_branches(body)
    body = fix_ternary_bitwise_comparison_grouping(body)
    body = fix_bitwise_ternary_chain_grouping(body)
    body = fix_extra_ternary_call_closer(body)
    body = fix_extra_ternary_argument_closer(body)
    body = fix_extra_set_index_closer(body)
    body = fix_extra_assignment_closer(body)
    body = fix_extra_ternary_argument_closer(body)
    body = fix_extra_ternary_field_assignment_closer(body)
    body = fix_extra_return_ternary_closer(body)
    body = fix_return_ternary_concat_closer(body)
    body = fix_ternary_field_access_grouping(body)
    body = fix_ternary_boolean_tail_grouping(body)
    body = fix_condition_logical_or_grouping(body)
    body = fix_numeric_ternary_arithmetic_grouping(body)
    body = fix_numeric_cast_ternary_branch_grouping(body)
    body = fix_numeric_cast_shift_grouping(body)
    body = fix_numeric_cast_division_ternary_grouping(body)
    body = fix_numeric_cast_shift_division_grouping(body)
    body = fix_reference_ternary_cast_grouping(body)
    body = fix_malformed_equality_ternaries(body)
    body = fix_regex_exec_assignment_grouping(body)
    body = fix_unclosed_var_ternary_initializer(body)
    body = fix_unclosed_multiline_var_ternary_initializer(body)
    body = fix_unclosed_multiline_return_grouping(body)
    body = fix_extra_assignment_closer(body)
    body = fix_numeric_cast_modulo(body)
    body = fix_unclosed_numeric_casts(body)
    body = fix_extra_ternary_call_closer(body)
    body = fix_extra_ternary_field_assignment_closer(body)
    body = fix_numeric_comparison_or_guard(body)
    body = fix_casted_index_as_type(body)
    body = fix_numeric_value_property_coercion(body)
    body = fix_malformed_logical_or_bool_call(body)
    body = convert_known_screen_assignment_casts(body)
    body = convert_uint_returns(body)
    body = convert_dynamic_comparator_returns(body)
    body = fix_type_frontier_value_shapes(body)
    body = fix_logical_and_value_comparison_grouping(body)
    body = fix_logical_and_numeric_tail(body)
    body = fix_bool_relational_comparison_grouping(body)
    body = fix_malformed_if_not_bitwise_comparison(body)
    body = fix_boolean_numeric_comparisons(body)
    body = fix_logical_bitwise_operand_truthiness(body)
    body = fix_boolean_numeric_comparisons(body)
    body = fix_logical_null_comparisons(body)
    body = re.sub(r"=\(=\s*null\)", "== null", body)
    body = re.sub(r"\bif\(\((?P<cond>[^;\n?]+\|\|[^;\n?]+== null)\s*\?", r"if((\g<cond>) ?", body)
    body = remove_redundant_boolean_branch_helpers(body)
    body = convert_pseudo_string_local_assignments(body)
    body = convert_type_tested_downcasts(body)
    body = convert_type_tested_returns(body)
    body = restore_audited_expression_semantics(body, late_only=True)
    body = restore_audited_static_string_literals(body)
    body = convert_empty_vector_constructors(body)
    body = body.replace(f"{AS3_HELPER}.coerceString(null)", "null")
    body = IMPORT_RE.sub(lambda m: f"{m.group(1)}import {m.group(2)};", body)
    if RAW_STRING_THROWS:
        body = RAW_STRING_THROW_RE.sub(r"\g<head>throw (cast (\g<value>) : port.runtime.RawString);", body)
    if NATIVE_FROM_CHAR_CODE:
        body = NATIVE_FROM_CHAR_CODE_RE.sub("port.runtime.NativeString.fromCharCode(", body)
    if UINT_STRING_CONCATS:
        body = convert_uint_string_concats(body)
    if UNTYPED_STRING_CONCAT_OPERANDS:
        body = untype_string_concat_operands(body)
    if UINT_CLAMP_TERNARY_ARMS:
        body = restore_uint_clamp_ternary_arms(body)
    body = convert_native_is_type_checks(body)
    body = convert_native_array_splices(body)
    body = convert_native_rawdata_stores(body)
    body = type_native_receiver_temps(body)
    body = cast_container_element_stores(body, class_name)
    body = body.strip("\n")
    body = body.replace(HOISTED_MARK, "")
    body = restore_map_spec_receiver_casts(body, class_name)
    body = restore_uint_constant_stores(body, class_name)
    body = restore_uint_literal_markers(body)
    body = body.replace(NATIVE_DICTIONARY_MARK, "flash.utils.Dictionary")
    body = convert_dynamic_clip_fields(body)
    body = rename_std_shadowing_types(body, package_name)

    header = f"package {package_name};" if package_name else "package;"
    converted = f"{header}\n\n{body}\n"
    stats = ConvertStats(files=1, unsupported=collect_unsupported(converted))
    fallthrough = len(switch_fallthrough_cases(text))
    crossing = len(labeled_breaks_across_loops(protect_noncode(lower_switch_label_exits_across_loops(text))[0]))
    if crossing:
        stats.unsupported["labeled_break_across_loop"] += crossing
    if fallthrough:
        stats.unsupported["switch_fallthrough"] += fallthrough
    return converted, stats

def file_cache_key() -> str:
    digest = hashlib.sha256()
    digest.update(Path(__file__).read_bytes())
    for p in sorted((Path(__file__).parent / "as3_to_haxe_passes").glob("*.py")):
        digest.update(p.read_bytes())
    for table in (FIELD_INIT_ORDER_PATH, HOISTED_LOCALS_PATH, TEMP_RECEIVERS_PATH, ELEMENT_TYPES_PATH):
        digest.update(table.read_bytes() if table.exists() else b"<missing>")
    digest.update(repr(sorted((k, v) for k, v in _convert_state().items() if k != "FILE_CACHE_KEY")).encode("utf-8"))
    if RECOVERED_METHODS_DIR.exists():
        for path in sorted(RECOVERED_METHODS_DIR.rglob("*")):
            if path.is_file():
                digest.update(path.as_posix().encode("utf-8") + path.read_bytes())
    for path in iter_as_files(ROOT, VERSION):
        stat = path.stat()
        digest.update(f"{path.as_posix()}|{stat.st_size}|{stat.st_mtime_ns}".encode("utf-8"))
    return digest.hexdigest()

def convert_file(source: Path, root: Path, version: str, output: Path) -> ConvertStats:
    text = rename_shadowing_private_fields(source, source.read_text(encoding="utf-8", errors="replace"))
    text = qualify_inherited_statics(source, text)
    text = hoist_block_vars_used_after(source, text)
    cached = None
    if FILE_CACHE_KEY:
        import pickle
        key = hashlib.sha256((FILE_CACHE_KEY + "|" + source.as_posix() + "|").encode("utf-8")
                             + text.encode("utf-8")).hexdigest()
        cached = FILE_CACHE_DIR / key[:2] / f"{key}.pickle"
        if cached.exists():
            try:
                converted, stats, raw = pickle.loads(cached.read_bytes())
            except Exception:
                converted = None
            if converted is not None:
                RAW_STATS.files += raw[0]
                RAW_STATS.marked_lines += raw[1]
                RAW_STATS.imports += raw[2]
                target = output_path_for(source, root, version, output)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(converted, encoding="utf-8", newline="\n")
                return stats
    before = (RAW_STATS.files, RAW_STATS.marked_lines, RAW_STATS.imports)
    stats = _convert_file_text(source, text, root, version, output)
    if cached is not None:
        import pickle
        target = output_path_for(source, root, version, output)
        raw = (RAW_STATS.files - before[0], RAW_STATS.marked_lines - before[1], RAW_STATS.imports - before[2])
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(pickle.dumps((target.read_text(encoding="utf-8"), stats, raw)))
    return stats

def _convert_file_text(source: Path, text: str, root: Path, version: str, output: Path) -> ConvertStats:
    if RAW:
        text, marked, imports = strip_platform_lines(text, source.as_posix())
        if marked or imports:
            RAW_STATS.files += 1
            RAW_STATS.marked_lines += marked
            RAW_STATS.imports += imports
    converted, stats = convert_text(text, source.as_posix())
    target = output_path_for(source, root, version, output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(converted, encoding="utf-8", newline="\n")
    return stats

def convert_cache_key(sources: list[Path]) -> str:
    digest = hashlib.sha256()

    def add(label: str, data: bytes) -> None:
        digest.update(label.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())

    add("converter", Path(__file__).read_bytes())
    for p in sorted((Path(__file__).parent / "as3_to_haxe_passes").glob("*.py")):
        add(f"converter/{p.name}", p.read_bytes())
    if VERSION != "10.11":
        for extra in (ROOT / "build" / "version-names" / f"10.11_to_{VERSION}.json",
                      ROOT / "client" / "symbols" / f"{VERSION}.aliases.json"):
            add(extra.name, extra.read_bytes() if extra.exists() else b"<missing>")
    for table in (FIELD_INIT_ORDER_PATH, HOISTED_LOCALS_PATH, TEMP_RECEIVERS_PATH, ELEMENT_TYPES_PATH):
        add(table.name, table.read_bytes() if table.exists() else b"<missing>")
    add("flags", repr((RAW, ELEMENT_TYPED_CONTAINERS, UNINIT_HOISTED_LOCALS)).encode("utf-8"))
    if RECOVERED_METHODS_DIR.exists():
        for path in sorted(RECOVERED_METHODS_DIR.rglob("*")):
            if path.is_file():
                add(path.relative_to(RECOVERED_METHODS_DIR).as_posix(), path.read_bytes())
    for path in sources:
        add(path.as_posix(), path.read_bytes())
    return digest.hexdigest()

def convert_workers(files: int) -> int:
    import os
    wanted = os.environ.get(CONVERT_WORKERS_ENV, "")
    count = int(wanted) if wanted.isdigit() else min(12, max(1, (os.cpu_count() or 2) - 2))
    return 1 if files < 50 else max(1, count)

def _convert_state() -> dict:
    merged = {name: value for name, value in state.__dict__.items()
              if not name.startswith("__") and isinstance(value, (bool, int, float, str, type(None)))}
    for name, value in globals().items():
        if not name.startswith("__") and isinstance(value, (bool, int, float, str, type(None))):
            merged[name] = value
    return merged

def _convert_worker_init(saved: dict) -> None:
    for name, value in saved.items():
        if name in _STATE_VAR_NAMES:
            setattr(state, name, value)
    globals().update(saved)
    if state.VERSION != "10.11":
        use_version(state.VERSION)
    _sync_exports()

def use_version(version: str) -> None:
    if version != "10.11":
        from tools import port_version_names
        for submod in _PASS_MODULES:
            port_version_names.apply_version_to_module(submod, version)
        port_version_names.apply_version_to_module(sys.modules[__name__], version)
    tables = version_build_dir(version)
    paths = (tables / "field-init-order.json", tables / "hoisted-locals.json", tables / "temp-receivers.json",
             tables / "element-types.json")
    if version != state.VERSION:
        state._HOISTED_LOCALS = state._TEMP_RECEIVERS = state._ELEMENT_TYPES = state._FIELD_INIT_ORDER = state._UINT_MEMBERS = None
    state.VERSION = version
    state.DEFAULT_OUTPUT = state.ROOT / "build" / "port-haxe" / version / "src"
    state.FIELD_INIT_ORDER_PATH, state.HOISTED_LOCALS_PATH, state.TEMP_RECEIVERS_PATH, state.ELEMENT_TYPES_PATH = paths
    state.DEOBFUSCATED_CLASSES = ""
    state.ALIASED_CLASSES = " ".join(sorted(aliased_classes(version)))
    names = state.ROOT / "build" / "version-names" / f"10.11_to_{version}.json"
    if version != "10.11" and names.exists():
        carried = json.loads(names.read_text(encoding="utf-8"))["carried"]
        state.DEOBFUSCATED_CLASSES = " ".join(sorted(
            {new for old, new in carried.items() if old.startswith("class_") and not re.fullmatch(r"class_\d+", new)}
            | set(state.ALIASED_CLASSES.split())))
    state.RECOVERED_METHODS_DIR = state.ROOT / "src" / "as3-recovered" / version
    _sync_exports()

def _convert_one(job: tuple[str, str, str, str]) -> tuple[ConvertStats, tuple[int, int, int]]:
    source, root, version, output = job
    before = (RAW_STATS.files, RAW_STATS.marked_lines, RAW_STATS.imports)
    stats = convert_file(Path(source), Path(root), version, Path(output))
    return stats, (RAW_STATS.files - before[0], RAW_STATS.marked_lines - before[1], RAW_STATS.imports - before[2])

def convert_parallel(sources: list, root: Path, version: str, output: Path, workers: int,
                     stats: ConvertStats) -> None:
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(str(source), str(root), version, str(output)) for source in sources]
    with ProcessPoolExecutor(max_workers=workers, initializer=_convert_worker_init,
                             initargs=(_convert_state(),)) as pool:
        for file_stats, raw in pool.map(_convert_one, jobs, chunksize=8):
            stats.add(file_stats)
            RAW_STATS.files += raw[0]
            RAW_STATS.marked_lines += raw[1]
            RAW_STATS.imports += raw[2]

def command_convert(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    output = args.output if args.output.is_absolute() else root / args.output
    key = None
    if not args.file and not args.no_cache:
        key = convert_cache_key(iter_as_files(root, args.version))
        stamp = output / CONVERT_KEY_FILE
        if stamp.exists() and stamp.read_text(encoding="utf-8").strip() == key:
            copied = copy_runtime_sources(root, output)
            print(f"conversion cache hit ({key[:12]}): {output} is current; {len(copied)} runtime helpers copied")
            return 0
    if not args.file and output.exists():
        try:
            output.relative_to(root / "build")
        except ValueError:
            raise ValueError(f"refusing to clear output outside build/: {output}")
        shutil.rmtree(output)
    stats = ConvertStats()
    sources = [args.file] if args.file else iter_as_files(root, args.version)
    state.TREE_CLASS_NAMES = " ".join(sorted({Path(source).stem for source in iter_as_files(root, args.version)
                                              if Path(source).stem[:1].isupper()}))
    state.TREE_INT_PARAMS = layer_int_params(root)
    state.TREE_STRING_PARAMS = tree_string_params(iter_as_files(root, args.version))
    state.FILE_CACHE_KEY = "" if args.file or args.no_cache else file_cache_key()
    _sync_exports()
    workers = convert_workers(len(sources))
    if workers > 1:
        convert_parallel(sources, root, args.version, output, workers, stats)
    else:
        for source in sources:
            stats.add(convert_file(Path(source), root, args.version, output))
    copied = copy_runtime_sources(root, output)
    if key is not None:
        (output / CONVERT_KEY_FILE).write_text(key + "\n", encoding="utf-8")
    print(render_summary(stats))
    if RAW:
        print(f"raw game: {RAW_STATS.marked_lines} marked platform lines and {RAW_STATS.imports} platform imports"
              f" removed from {RAW_STATS.files} files; no src/platform, no bh/ tree")
    if copied:
        print(f"runtime helpers: {len(copied)} files")
    print(f"output: {output.relative_to(root) if output.is_relative_to(root) else output}")
    return 0

def command_summary(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    stats = ConvertStats()
    for source in iter_as_files(root, args.version):
        text = source.read_text(encoding="utf-8", errors="replace")
        _, file_stats = convert_text(text, source.as_posix())
        stats.add(file_stats)
    print(render_summary(stats))
    return 0

def command_check(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    paths = iter_as_files(root, args.version)
    if not paths:
        print(f"no AS3 files found for {args.version}", file=sys.stderr)
        return 1
    stats = ConvertStats()
    for source in paths:
        text = source.read_text(encoding="utf-8", errors="replace")
        converted, file_stats = convert_text(text, source.as_posix())
        stats.add(file_stats)
        if not converted.startswith("package"):
            print(f"{source}: converted file does not start with a Haxe package declaration", file=sys.stderr)
            return 1
    print(render_summary(stats))
    return 0

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("convert", "summary", "check"))
    parser.add_argument("--version", default=workspace_paths.default_version())
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--file", type=Path, help="convert only one AS3 file")
    parser.add_argument("--native", action="store_true",
                        help="native-target tree: containers keep the AS3 source's ``Array<Dynamic>`` (no element "
                             "types restored for Flash bytecode parity; on HashLink ``Array<T>`` and "
                             "``Array<Dynamic>`` are different runtime objects)")
    parser.add_argument("--no-cache", action="store_true",
                        help="convert even when the output's conversion key matches (see convert_cache_key)")
    parser.add_argument("--raw", action="store_true",
                        help="the base raw game: no src/platform, no bh/ tree, the AIR build's marked hook lines and "
                             "platform imports removed (the engine port's tree, owner 2026-10-15)")
    args = parser.parse_args(argv)
    if args.version != state.VERSION:
        use_version(args.version)
    state.ELEMENT_TYPED_CONTAINERS = not args.native
    state.RAW = args.raw
    state.RAW_STATS = RawStats()
    _sync_exports()
    if args.command == "convert":
        return command_convert(args)
    if args.command == "summary":
        return command_summary(args)
    return command_check(args)

if workspace_paths.default_version() != VERSION:
    use_version(workspace_paths.default_version())

if __name__ == "__main__":
    raise SystemExit(main())
