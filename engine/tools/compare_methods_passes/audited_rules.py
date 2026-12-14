from __future__ import annotations

import re

from . import abc_norm, audited_tables, core_rules
from .abc_norm import _rebuild, branch_edges, branch_targets, normalize, rule_registers, shape
from .core_rules import integer_literal


def rule_audited_multi_typed_numeric_literals_followup(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    sites = audited_tables.AUDITED_MULTI_TYPED_NUMERIC_LITERALS_FOLLOWUP.get(key)
    if sites is None or original_exceptions or compiled_exceptions:
        return False
    if len(original) != len(compiled):
        return False
    differences = [i for i, (a, b) in enumerate(zip(original, compiled)) if a != b]
    if not differences or not set(differences) <= {site[0] for site in sites}:
        return False

    patched = list(original)
    for index, original_atom, compiled_atom, sink_offset, sink in sites:
        if index not in differences:
            continue
        sink_index = index + sink_offset
        if (original[index] != original_atom or compiled[index] != compiled_atom
                or sink_index >= len(original)):
            return False
        original_sink = original[sink_index]
        compiled_sink = compiled[sink_index]
        if sink.endswith(" L"):
            if shape(original_sink) != sink or shape(compiled_sink) != sink:
                return False
        elif original_sink != sink or compiled_sink != sink:
            return False
        if (integer_literal(original_atom) is None
                or integer_literal(original_atom) != integer_literal(compiled_atom)):
            return False
        patched[index] = compiled_atom
    return patched == compiled

def rule_audited_multi_typed_numeric_literals(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    sites = audited_tables.AUDITED_MULTI_TYPED_NUMERIC_LITERALS.get(key)
    if sites is None or original_exceptions or compiled_exceptions:
        return False
    if len(original) != len(compiled):
        return False
    differences = [i for i, (a, b) in enumerate(zip(original, compiled)) if a != b]
    if not differences or not set(differences) <= {site[0] for site in sites}:
        return False

    patched = list(original)
    for index, original_atom, compiled_atom, sink_offset, sink in sites:
        if index not in differences:
            continue
        sink_index = index + sink_offset
        if (original[index] != original_atom or compiled[index] != compiled_atom
                or sink_index >= len(original)):
            return False
        original_sink = original[sink_index]
        compiled_sink = compiled[sink_index]
        if sink.endswith(" L"):
            if shape(original_sink) != sink or shape(compiled_sink) != sink:
                return False
        elif original_sink != sink or compiled_sink != sink:
            return False
        if (integer_literal(original_atom) is None
                or integer_literal(original_atom) != integer_literal(compiled_atom)):
            return False
        patched[index] = compiled_atom
    return patched == compiled

def rule_audited_typed_numeric_literal_boundary(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    context = audited_tables.AUDITED_TYPED_NUMERIC_LITERAL_BOUNDARIES.get(key)
    if context is None or original_exceptions or compiled_exceptions:
        return False
    if len(original) != len(compiled):
        return False
    differences = [i for i, (a, b) in enumerate(zip(original, compiled)) if a != b]
    if len(differences) != 1:
        return False
    index = differences[0]
    if not original[index].startswith(("pushdouble ", "pushuint ")):
        return False
    original_value = integer_literal(original[index])
    compiled_value = integer_literal(compiled[index])
    if (original_value is None or compiled_value is None
            or original_value != compiled_value
            or not compiled[index].startswith(("pushbyte ", "pushshort ", "pushint ", "pushuint "))):
        return False

    before, after = context

    def context_matches(expected: tuple[str, ...], actual: list[str]) -> bool:
        return len(expected) == len(actual) and all(
            wanted == got or (wanted.endswith(" L") and shape(got) == wanted)
            for wanted, got in zip(expected, actual)
        )

    return (
        index >= len(before)
        and index + 1 + len(after) <= len(original)
        and context_matches(before, original[index - len(before):index])
        and context_matches(after, original[index + 1:index + 1 + len(after)])
        and context_matches(before, compiled[index - len(before):index])
        and context_matches(after, compiled[index + 1:index + 1 + len(after)])
    )

def rule_audited_sdk_constant_folds(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audits = audited_tables.AUDITED_SDK_CONSTANT_FOLDS.get(key)
    if audits is None or original_exceptions or compiled_exceptions:
        return False
    targets = branch_targets(original, original_exceptions)
    changed: dict[int, str | None] = {}
    previous = -1
    for owner, prop, literal in audits:
        sequence = (f"getlex {owner}", f"getproperty {prop}")
        starts = [
            i for i in range(len(original) - 1)
            if tuple(original[i:i + 2]) == sequence
        ]
        if len(starts) != 1 or starts[0] <= previous:
            return False
        start = starts[0]
        if targets & {start, start + 1}:
            return False
        changed[start] = literal
        changed[start + 1] = None
        previous = start
    return _rebuild(original, original_exceptions, changed) == (
        compiled, compiled_exceptions,
    )

def rule_audited_terminal_boolean_layout(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key not in audited_tables.AUDITED_TERMINAL_BOOLEAN_LAYOUTS or original_exceptions
            or compiled_exceptions):
        return False

    terminal = re.compile(r"^@return\[(push(?:true|false))\]$")

    def normalize(lines: list[str]) -> list[str] | None:
        if not lines:
            return None
        jump = re.fullmatch(r"jump (@return\[push(?:true|false)\])", lines[-1])
        if jump:
            return [*lines[:-1], jump.group(1)]
        if (len(lines) >= 2 and lines[-2] in {"pushtrue", "pushfalse"}
                and lines[-1] == "returnvalue"):
            tail = len(lines) - 2
            if branch_targets(lines, []) & {tail, tail + 1}:
                return None
            token = f"@return[{lines[-2]}]"
            if terminal.fullmatch(token):
                return [*lines[:-2], token]
        return None

    normalized_original = normalize(original)
    normalized_compiled = normalize(compiled)
    return (normalized_original is not None
            and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_storetype_method_2100_cfg(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key != audited_tables.AUDITED_STORETYPE_METHOD_2100_CFG or original_exceptions
            or compiled_exceptions or len(original) != 593 or len(compiled) not in (593, 594)
            or "L?" in "\n".join(original) or "L?" in "\n".join(compiled)):
        return False

    original_membership = (
        "getlocal 15", "getlocal 14", "getproperty pkg:::h", "in",
    )
    compiled_membership = (
        f"getlex {core_rules.AS3_HELPER_QNAME}", "getlocal 14",
        "getproperty pkg:::h", "getlocal 15",
        "callproperty pkg:::hasKey 2",
    )
    original_hits = [
        i for i in range(len(original) - len(original_membership) + 1)
        if tuple(original[i:i + len(original_membership)]) == original_membership
    ]
    compiled_hits = [
        i for i in range(len(compiled) - len(compiled_membership) + 1)
        if tuple(compiled[i:i + len(compiled_membership)]) == compiled_membership
    ]
    native_hits = [
        i for i in range(len(compiled) - len(original_membership) + 1)
        if tuple(compiled[i:i + len(original_membership)]) == original_membership
    ]
    if original_hits != [25] or (compiled_hits, native_hits) not in (([25], []), ([], [25])):
        return False
    if compiled_hits:
        compiled, compiled_exceptions = _rebuild(compiled, compiled_exceptions, {
            25: "getlocal 15", 28: "in", 29: None,
        })
    if len(compiled) != len(original):
        return False

    original_dispatch = (
        "getlocal 27", "pushstring 'Bundle'", "ifeq L141",
        "getlocal 27", "pushstring 'Costume'", "ifne L283",
    )
    compiled_dispatch = (
        "getlocal 27", "pushstring 'Bundle'", "ifeq L341",
        "getlocal 27", "pushstring 'Costume'", "ifeq L341",
    )
    if (tuple(original[135:141]) != original_dispatch
            or tuple(compiled[135:141]) != compiled_dispatch
            or original[141:144] != [
                "getlex pkg:::mType", "pushstring 'Bundle'", "ifne L151",
            ]
            or original[282] != "jump L482"
            or original[283:286] != [
                "getlocal 27", "pushstring 'ColorScheme'", "ifne L292",
            ]
            or compiled[141:144] != [
                "getlocal 27", "pushstring 'ColorScheme'", "ifne L150",
            ]
            or compiled[340] != "jump L482"
            or compiled[341:344] != [
                "getlex pkg:::mType", "pushstring 'Bundle'", "ifne L351",
            ]
            or original[482] != "findpropstrict pkg:::var_575"
            or compiled[482] != "findpropstrict pkg:::var_575"
            or original.count("pushstring 'Bundle'") != 2
            or compiled.count("pushstring 'Bundle'") != 2
            or original.count("pushstring 'Costume'") != 1
            or compiled.count("pushstring 'Costume'") != 1):
        return False

    original_edges = set(branch_edges(original))
    compiled_edges = set(branch_edges(compiled))

    def closed_region(edges: set[tuple[int, int]], start: int, end: int,
                      allowed_entries: set[tuple[int, int]], join: int) -> bool:
        for source, target in edges:
            source_inside = start <= source < end
            target_inside = start <= target < end
            if target_inside and not source_inside and (source, target) not in allowed_entries:
                return False
            if source_inside and not target_inside and target != join:
                return False
        return True

    if (not closed_region(original_edges, 141, 283, {(137, 141)}, 482)
            or not closed_region(original_edges, 283, 482, {(140, 283)}, 482)
            or not closed_region(compiled_edges, 141, 341, set(), 482)
            or not closed_region(
                compiled_edges, 341, 482, {(137, 341), (140, 341)}, 482,
            )):
        return False

    order = [
        *range(0, 141),
        *range(341, 482),
        340,
        *range(141, 340),
        *range(482, len(compiled)),
    ]
    if len(order) != len(compiled) or len(set(order)) != len(compiled):
        return False
    new_index = {old: new for new, old in enumerate(order)}
    new_index[len(compiled)] = len(compiled)

    def relabel(line: str) -> str:
        try:
            return abc_norm.LABEL.sub(lambda match: f"L{new_index[int(match.group(1))]}", line)
        except KeyError:
            return "L?"

    normalized_compiled: list[str] = []
    for old in order:
        line = compiled[old]
        if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            line = relabel(line)
        if "L?" in line:
            return False
        normalized_compiled.append(line)
    normalized_compiled[140] = "ifne L283"

    literal_sites = {
        113: ("pushdouble 200000.0", "pushint 200000"),
        287: ("pushdouble 70000.0", "pushint 70000"),
        486: ("pushdouble 1.0", "pushbyte 1"),
        488: ("pushdouble 0.0", "pushbyte 0"),
        512: ("pushdouble 1.0", "pushbyte 1"),
        514: ("pushdouble 0.0", "pushbyte 0"),
        534: ("pushdouble 350.0", "pushint 350"),
        559: ("pushdouble 0.0", "pushbyte 0"),
    }
    for index, (original_line, compiled_line) in literal_sites.items():
        if (original[index] != original_line
                or normalized_compiled[index] != compiled_line):
            return False
        normalized_compiled[index] = original_line
    return normalized_compiled == original

def rule_audited_costumetype_method_7242_cfg(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key != audited_tables.AUDITED_COSTUMETYPE_METHOD_7242_CFG or original_exceptions
            or compiled_exceptions or len(original) != 484 or len(compiled) != 483
            or "L?" in "\n".join(original) or "L?" in "\n".join(compiled)):
        return False
    original_condition = (
        "pushfalse", "getlocal 7", "getproperty pkg:::var_14874", "pushnull",
        "ifeq L373", "pop", "getlocal 7", "getproperty pkg:::var_14874",
        "getlocal 6", "equals", "not", "iffalse L396",
    )
    compiled_condition = (*original_condition[:-1], "iftrue L401")
    reset = (
        "getlocal 4", "pushnull", "setproperty pkg:::var_11133",
        "getlocal 4", "pushnull", "setproperty pkg:::var_14874",
    )
    if (tuple(original[362:374]) != original_condition
            or tuple(compiled[362:374]) != compiled_condition
            or original[374] != "getlex pkg:::class_135"
            or original[394] != "callpropvoid pkg:::method_3866 1"
            or original[395] != "jump L423"
            or original[396] != "getlocal 3"
            or original[422] != "jump L430"
            or tuple(original[423:429]) != reset
            or compiled[374] != "getlocal 3"
            or compiled[400] != "jump L429"
            or compiled[401] != "getlex pkg:::class_135"
            or compiled[421] != "callpropvoid pkg:::method_3866 1"
            or tuple(compiled[422:428]) != reset):
        return False

    original_edges = set(branch_edges(original))
    compiled_edges = set(branch_edges(compiled))

    def closed_region(edges: set[tuple[int, int]], start: int, end: int,
                      allowed_entries: set[tuple[int, int]], allowed_exits: set[int]) -> bool:
        for source, target in edges:
            source_inside = start <= source < end
            target_inside = start <= target < end
            if target_inside and not source_inside and (source, target) not in allowed_entries:
                return False
            if source_inside and not target_inside and target not in allowed_exits:
                return False
        return True

    if (not closed_region(original_edges, 374, 396, set(), {423})
            or not closed_region(original_edges, 396, 423, {(373, 396)}, {430})
            or not closed_region(compiled_edges, 374, 401, set(), {429})
            or not closed_region(compiled_edges, 401, 422, {(373, 401)}, {422})):
        return False

    order: list[int | None] = [
        *range(0, 374), *range(401, 422), None,
        *range(374, 401), *range(422, len(compiled)),
    ]
    old_indices = [index for index in order if index is not None]
    if len(order) != len(original) or len(old_indices) != len(compiled) \
            or len(set(old_indices)) != len(compiled):
        return False
    new_index = {old: new for new, old in enumerate(order) if old is not None}
    new_index[len(compiled)] = len(original)

    def relabel(line: str) -> str:
        try:
            return abc_norm.LABEL.sub(lambda match: f"L{new_index[int(match.group(1))]}", line)
        except KeyError:
            return "L?"

    normalized: list[str] = []
    for old in order:
        if old is None:
            normalized.append("jump L423")
            continue
        line = compiled[old]
        if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            line = relabel(line)
        if "L?" in line:
            return False
        normalized.append(line)
    normalized[373] = "iffalse L396"
    return normalized == original

def rule_audited_uint_object_literal(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str,
        raw_compiled: list[str]) -> bool:
    if (key != audited_tables.AUDITED_UINT_OBJECT_LITERAL or original_exceptions
            or compiled_exceptions):
        return False
    original_sequence = (
        "pushstring 'key'",
        "pushstring 'UI_BattlePass_RewardRarity_Legendary'",
        "pushstring 'color'",
        "pushuint 16750876",
        "newobject 2",
        "returnvalue",
    )
    compiled_sequence = (
        "pushstring 'key'",
        "pushstring 'UI_BattlePass_RewardRarity_Legendary'",
        "pushstring 'color'",
        "pushint 16750876",
        "newobject 2",
        "returnvalue",
    )
    raw_boundary = (
        "pushstring 'color'",
        f"getlex {core_rules.AS3_HELPER_QNAME}",
        "pushint 16750876",
        "callproperty pkg:::toUInt 1",
        "convert_u",
        "newobject 2",
    )
    original_starts = [
        i for i in range(len(original) - len(original_sequence) + 1)
        if tuple(original[i:i + len(original_sequence)]) == original_sequence
    ]
    compiled_starts = [
        i for i in range(len(compiled) - len(compiled_sequence) + 1)
        if tuple(compiled[i:i + len(compiled_sequence)]) == compiled_sequence
    ]
    raw_starts = [
        i for i in range(len(raw_compiled) - len(raw_boundary) + 1)
        if tuple(raw_compiled[i:i + len(raw_boundary)]) == raw_boundary
    ]
    if (len(original_starts) != 1 or len(compiled_starts) != 1
            or len(raw_starts) != 1):
        return False
    start = compiled_starts[0]
    literal = start + 3
    if branch_targets(compiled, compiled_exceptions) & {literal}:
        return False
    rebuilt, rebuilt_exceptions = _rebuild(
        compiled, compiled_exceptions,
        {literal: "pushuint 16750876"},
    )
    return rebuilt == original and rebuilt_exceptions == original_exceptions

def rule_audited_integer_local_literal(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audit = audited_tables.AUDITED_INTEGER_LOCAL_LITERALS.get(key)
    if audit is None or original_exceptions or compiled_exceptions:
        return False
    original_atom, conversion, compiled_atom = audit
    changed: dict[int, str | None] = {}
    for i in range(len(original) - 2):
        if (original[i] == original_atom and original[i + 1] == conversion
                and original[i + 2].startswith("setlocal ")):
            if changed:
                return False
            changed = {i: compiled_atom, i + 1: None}
    if len(changed) != 2:
        return False
    return _rebuild(original, original_exceptions, changed) == (compiled, compiled_exceptions)

def rule_audited_zero_number_call_boundary(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    expected = audited_tables.AUDITED_ZERO_NUMBER_CALL_BOUNDARIES.get(key)
    if expected is None or original_exceptions or compiled_exceptions:
        return False
    bus, fallback = expected
    changed: dict[int, str | None] = {}
    found = 0
    for i, line in enumerate(compiled):
        if line != "pushdouble 0.0" or i < 4 or i + 4 >= len(compiled):
            continue
        if (
            compiled[i - 4] == "getlex pkg:::SoundEngineExtension"
            and compiled[i - 3] == f"pushstring {bus}"
            and compiled[i - 2] == "getlocal 1"
            and shape(compiled[i - 1]) == "iffalse L"
            and shape(compiled[i + 1]) == "jump L"
            and compiled[i + 2] == f"getstatic {fallback}"
            and compiled[i + 3] == "convert_d"
            and compiled[i + 4] == "callpropvoid pkg:::SetRtpcValue 2"
        ):
            changed[i] = "pushbyte 0"
            changed[i + 3] = None
            found += 1
    if found != 1:
        return False
    return _rebuild(compiled, compiled_exceptions, changed) == (
        original, original_exceptions,
    )

def rule_audited_cast_conversion_boundary(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audit = audited_tables.AUDITED_CAST_CONVERSION_BOUNDARIES.get(key)
    if audit is None or original_exceptions or compiled_exceptions:
        return False
    original_sequence, compiled_sequence, changed_side, changed_offset = audit

    def starts(lines: list[str], sequence: tuple[str, ...]) -> list[int]:
        return [
            i for i in range(len(lines) - len(sequence) + 1)
            if tuple(lines[i:i + len(sequence)]) == sequence
        ]

    original_starts = starts(original, original_sequence)
    compiled_starts = starts(compiled, compiled_sequence)
    if len(original_starts) != 1 or len(compiled_starts) != 1:
        return False
    if changed_side == "original":
        normalized_original = _rebuild(
            original, [], {original_starts[0] + changed_offset: None},
        )
        normalized_compiled = (compiled, compiled_exceptions)
    else:
        normalized_original = (original, original_exceptions)
        normalized_compiled = _rebuild(
            compiled, [], {compiled_starts[0] + changed_offset: None},
        )
    return normalized_original == normalized_compiled

def rule_audited_object_local_store_coercions(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    expected = audited_tables.AUDITED_OBJECT_LOCAL_STORE_COERCIONS.get(key)
    if expected is None or original_exceptions or compiled_exceptions:
        return False
    changed: dict[int, None] = {}
    for i, line in enumerate(original):
        if line != "coerce pkg:::Object" or i == 0 or i + 1 >= len(original):
            continue
        if (original[i - 1] == "getproperty {pkg:}::[]"
                and original[i + 1].startswith(("setlocal ", "setproperty {pkg:}::[]"))):
            changed[i] = None
    if len(changed) != expected or "coerce pkg:::Object" in compiled:
        return False
    return _rebuild(original, [], changed) == (compiled, compiled_exceptions)

def rule_audited_uint_increment(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    expected = audited_tables.AUDITED_UINT_INCREMENT_METHODS.get(key)
    if expected is None or original_exceptions or compiled_exceptions:
        return False

    def original_sites(lines: list[str]) -> tuple[str, ...]:
        return tuple(
            lines[i].split(" ", 1)[1]
            for i in range(len(lines) - 3)
            if lines[i].startswith("getlocal ")
            and lines[i + 1] == "increment"
            and lines[i + 2] == "convert_u"
            and lines[i + 3] == lines[i].replace("getlocal ", "setlocal ", 1)
        )

    compiled_sites = [
        i for i in range(len(compiled) - 4)
        if compiled[i].startswith("getlocal ")
        and compiled[i + 1:i + 4] == ["pushint 1", "add_i", "convert_u"]
        and compiled[i + 4] == compiled[i].replace("getlocal ", "setlocal ", 1)
    ]
    compiled_registers = tuple(compiled[i].split(" ", 1)[1] for i in compiled_sites)
    if original_sites(original) != expected or compiled_registers != expected:
        return False
    changes: dict[int, str | None] = {}
    for i in compiled_sites:
        changes[i + 1] = "increment"
        changes[i + 2] = None
    return (original, original_exceptions) == _rebuild(compiled, [], changes)

def _apply_audited_pairwise_rewrites(
        lines: list[str], exceptions: list[str],
        audits: tuple[tuple[str, tuple[str, ...], tuple[tuple[int, str | None], ...]], ...],
        side: str) -> tuple[list[str], list[str]] | None:
    for audited_side, sequence, replacements in audits:
        if audited_side != side:
            continue
        starts = [
            i for i in range(len(lines) - len(sequence) + 1)
            if tuple(lines[i:i + len(sequence)]) == sequence
        ]
        if not starts:
            rewritten = dict(replacements)
            target = tuple(
                rewritten.get(offset, line) for offset, line in enumerate(sequence)
                if rewritten.get(offset, line) is not None
            )
            if target != sequence and sum(
                    1 for i in range(len(lines) - len(target) + 1)
                    if tuple(lines[i:i + len(target)]) == target) == 1:
                continue
        if len(starts) != 1:
            return None
        start = starts[0]
        lines, exceptions = _rebuild(lines, exceptions, {
            start + offset: replacement
            for offset, replacement in replacements
        })
    return lines, exceptions

def rule_audited_scalar_expression_boundaries(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audits = audited_tables.AUDITED_SCALAR_EXPRESSION_BOUNDARIES.get(key)
    if audits is None or original_exceptions or compiled_exceptions:
        return False
    normalized_original = _apply_audited_pairwise_rewrites(
        original, original_exceptions, audits, "original",
    )
    normalized_compiled = _apply_audited_pairwise_rewrites(
        compiled, compiled_exceptions, audits, "compiled",
    )
    return (normalized_original is not None
            and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_function_coerce_boundaries(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audits = audited_tables.AUDITED_FUNCTION_COERCE_BOUNDARIES.get(key)
    if audits is None or original_exceptions or compiled_exceptions:
        return False
    normalized_original = _apply_audited_pairwise_rewrites(
        original, original_exceptions, audits, "original",
    )
    normalized_compiled = _apply_audited_pairwise_rewrites(
        compiled, compiled_exceptions, audits, "compiled",
    )
    return (normalized_original is not None
            and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_duplicate_static_receivers(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    spec = audited_tables.AUDITED_DUPLICATE_STATIC_RECEIVERS.get(key)
    if (spec is None or original_exceptions or compiled_exceptions
            or len(original) != len(compiled) or "setlocal 0" in original
            or "setlocal 0" in compiled):
        return False
    field, rhs_receiver, rhs_field, operator = spec
    original_window = (
        "getlocal 0", "getlocal 0", f"getproperty {field}", rhs_receiver,
        f"getproperty {rhs_field}", operator, f"setproperty {field}",
    )
    compiled_window = (
        "getlocal 0", "dup", f"getproperty {field}", rhs_receiver,
        f"getproperty {rhs_field}", operator, f"setproperty {field}",
    )
    original_starts = [
        i for i in range(len(original) - len(original_window) + 1)
        if tuple(original[i:i + len(original_window)]) == original_window
    ]
    compiled_starts = [
        i for i in range(len(compiled) - len(compiled_window) + 1)
        if tuple(compiled[i:i + len(compiled_window)]) == compiled_window
    ]
    if (len(original_starts) != 1 or len(compiled_starts) != 1
            or original_starts[0] != compiled_starts[0]):
        return False
    start = original_starts[0]
    window_indices = set(range(start + 1, start + len(original_window)))
    if (branch_targets(original, original_exceptions) & window_indices
            or branch_targets(compiled, compiled_exceptions) & window_indices):
        return False
    normalized = list(compiled)
    normalized[start + 1] = "getlocal 0"
    return original == normalized

def rule_audited_duplicate_rmw_receivers(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    specs = audited_tables.AUDITED_DUPLICATE_RMW_RECEIVERS.get(key)
    if (specs is None or original_exceptions or compiled_exceptions
            or "setlocal 0" in original or "setlocal 0" in compiled):
        return False
    normalized_original = list(original)
    normalized_exceptions = list(original_exceptions)
    for receiver, field, rhs, operator in specs:
        original_window = (
            *receiver, *receiver, f"getproperty {field}", *rhs, operator,
            f"setproperty {field}",
        )
        compiled_window = (
            *receiver, "dup", f"getproperty {field}", *rhs, operator,
            f"setproperty {field}",
        )
        original_starts = [
            i for i in range(len(normalized_original) - len(original_window) + 1)
            if tuple(normalized_original[i:i + len(original_window)]) == original_window
        ]
        compiled_starts = [
            i for i in range(len(compiled) - len(compiled_window) + 1)
            if tuple(compiled[i:i + len(compiled_window)]) == compiled_window
        ]
        if len(original_starts) != 1 or len(compiled_starts) != 1:
            return False
        original_start = original_starts[0]
        compiled_start = compiled_starts[0]
        second_receiver = original_start + len(receiver)
        if (branch_targets(normalized_original, normalized_exceptions)
                & set(range(original_start + 1, original_start + len(original_window)))):
            return False
        if (branch_targets(compiled, compiled_exceptions)
                & set(range(compiled_start + 1,
                            compiled_start + len(compiled_window)))):
            return False
        replacements = {second_receiver: "dup"}
        replacements.update({
            second_receiver + offset: None
            for offset in range(1, len(receiver))
        })
        normalized_original, normalized_exceptions = _rebuild(
            normalized_original, normalized_exceptions, replacements,
        )
    return (normalized_original == compiled
            and normalized_exceptions == compiled_exceptions)

def rule_audited_closed_reference_scalar_boundaries(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audits = audited_tables.AUDITED_CLOSED_REFERENCE_SCALAR_BOUNDARIES.get(key)
    if audits is None or original_exceptions or compiled_exceptions:
        return False
    normalized_original = _apply_audited_pairwise_rewrites(
        original, original_exceptions, audits, "original",
    )
    normalized_compiled = _apply_audited_pairwise_rewrites(
        compiled, compiled_exceptions, audits, "compiled",
    )
    return (normalized_original is not None
            and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_duplicate_empty_string_concats(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audits = audited_tables.AUDITED_DUPLICATE_EMPTY_STRING_CONCATS.get(key)
    if audits is None or original_exceptions or compiled_exceptions:
        return False
    normalized_original = _apply_audited_pairwise_rewrites(
        original, original_exceptions, audits, "original",
    )
    normalized_compiled = _apply_audited_pairwise_rewrites(
        compiled, compiled_exceptions, audits, "compiled",
    )
    return (normalized_original is not None
            and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_class136_increment_temps(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key != audited_tables.AUDITED_CLASS136_INCREMENT_TEMPS or original_exceptions
            or compiled_exceptions):
        return False

    def remove_prologue(lines: list[str], expected: int):
        if lines[:2] != ["getlocal 0", "pushscope"]:
            return None
        changed: dict[int, None] = {}
        i = 2
        while (i + 1 < len(lines) and lines[i] == "pushnull"
               and lines[i + 1].startswith("setlocal ")):
            changed[i] = None
            changed[i + 1] = None
            i += 2
        if (len(changed) != expected * 2 or i >= len(lines)
                or lines[i] != "getlex pkg:::var_13287"):
            return None
        if branch_targets(lines, []) & set(changed):
            return None
        return _rebuild(lines, [], changed)[0]

    normalized_original = remove_prologue(original, 2)
    normalized_compiled = remove_prologue(compiled, 3)
    if normalized_original is None or normalized_compiled is None:
        return False

    changed: dict[int, str | None] = {}
    targets = branch_targets(normalized_compiled, [])
    for field in ("pkg:::var_10446", "pkg:::var_10898"):
        starts: list[int] = []
        for i in range(len(normalized_compiled) - 6):
            if (normalized_compiled[i] != "coerce pkg:::class_136"
                    or not normalized_compiled[i + 1].startswith("setlocal ")):
                continue
            reg = normalized_compiled[i + 1].split(" ", 1)[1]
            if normalized_compiled[i + 2:i + 7] == [
                f"getlocal {reg}", f"getlocal {reg}",
                f"getproperty {field}", "increment", f"setproperty {field}",
            ]:
                starts.append(i)
        if len(starts) != 1:
            return False
        start = starts[0]
        removed = {start + 1, start + 2, start + 3}
        if targets & removed:
            return False
        changed[start + 1] = "dup"
        changed[start + 2] = None
        changed[start + 3] = None

    normalized_compiled = _rebuild(normalized_compiled, [], changed)[0]
    normalized_original, _ = rule_registers(normalized_original, 4)
    normalized_compiled, _ = rule_registers(normalized_compiled, 4)
    return normalized_original == normalized_compiled

def rule_audited_modular_uint_arithmetic(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    expected = audited_tables.AUDITED_MODULAR_UINT_ARITHMETIC.get(key)
    if (expected is None or original_exceptions or compiled_exceptions
            or len(original) != len(compiled)):
        return False
    actual = []
    for i, (left, right) in enumerate(zip(original, compiled)):
        if left == right:
            continue
        actual.append((
            tuple(original[max(0, i - 2):i]),
            left,
            right,
            tuple(original[i + 1:min(len(original), i + 3)]),
        ))
    return tuple(actual) == expected

def rule_audited_closed_string_map_interface_boundary(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    field = audited_tables.AUDITED_CLOSED_STRING_MAP_INTERFACE_BOUNDARIES.get(key)
    if field is None or original_exceptions or compiled_exceptions:
        return False
    common = (
        f"getstatic {field}",
        "getproperty pkg:::h",
        "getlocal 1",
        "getproperty {pkg:}::[]",
    )
    original_sequence = (
        *common,
        "coerce pkg:haxe::IMap",
        "coerce pkg:haxe.ds::StringMap",
        "setlocal 4",
    )
    compiled_sequence = (
        *common,
        "coerce pkg:haxe.ds::StringMap",
        "setlocal 4",
    )
    original_starts = [
        i for i in range(len(original) - len(original_sequence) + 1)
        if tuple(original[i:i + len(original_sequence)]) == original_sequence
    ]
    compiled_starts = [
        i for i in range(len(compiled) - len(compiled_sequence) + 1)
        if tuple(compiled[i:i + len(compiled_sequence)]) == compiled_sequence
    ]
    if len(original_starts) != 1 or len(compiled_starts) != 1:
        return False
    removed = original_starts[0] + len(common)
    return _rebuild(original, [], {removed: None}) == (compiled, compiled_exceptions)

def rule_audited_map_backing_has_key(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key not in audited_tables.AUDITED_MAP_BACKING_HAS_KEY
            or original_exceptions or compiled_exceptions):
        return False
    changed: dict[int, str | None] = {}
    hits = 0
    for i in range(len(compiled) - 4):
        if (compiled[i] == f"getlex {core_rules.AS3_HELPER_QNAME}"
                and compiled[i + 1].startswith("getlocal ")
                and compiled[i + 2] == "getproperty pkg:::h"
                and compiled[i + 3].startswith(("getlocal ", "pushstring "))
                and compiled[i + 4] == "callproperty pkg:::hasKey 2"):
            changed.update({
                i: compiled[i + 3],
                i + 3: "in",
                i + 4: None,
            })
            hits += 1
    expected_hits = audited_tables.AUDITED_MAP_BACKING_HAS_KEY_COUNTS.get(key, 1)
    return hits == expected_hits and _rebuild(compiled, [], changed) == (
        original, original_exceptions,
    )

def rule_audited_closed_imap_local_store(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audited = audited_tables.AUDITED_CLOSED_IMAP_LOCAL_STORES.get(key)
    if audited is None or original_exceptions or compiled_exceptions:
        return False
    field = audited
    common = (
        f"getlex {field}",
        "getproperty pkg:::h",
        "getlocal 1",
        "getproperty {pkg:}::[]",
    )
    original_starts = [
        i for i in range(len(original) - len(common) - 1)
        if tuple(original[i:i + len(common)]) == common
        and original[i + len(common)] == "coerce pkg:haxe::IMap"
        and original[i + len(common) + 1].startswith("setlocal ")
    ]
    compiled_starts = [
        i for i in range(len(compiled) - len(common))
        if tuple(compiled[i:i + len(common)]) == common
        and compiled[i + len(common)].startswith("setlocal ")
    ]
    if len(original_starts) != 1 or len(compiled_starts) != 1:
        return False
    original_store = original[original_starts[0] + len(common) + 1]
    compiled_store = compiled[compiled_starts[0] + len(common)]
    if original_store != compiled_store:
        return False
    removed = original_starts[0] + len(common)
    return _rebuild(original, [], {removed: None}) == (compiled, compiled_exceptions)

def rule_audited_class25_nested_map_boundary(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key != audited_tables.AUDITED_CLASS25_NESTED_MAP_BOUNDARY
            or original_exceptions or compiled_exceptions
            or original.count("coerce pkg:haxe::IMap") != 2
            or original.count("coerce pkg:haxe.ds::IntMap") != 1
            or "coerce pkg:haxe::IMap" in compiled
            or "coerce pkg:haxe.ds::IntMap" in compiled):
        return False
    join_starts = [
        i for i in range(len(original) - 6)
        if original[i] == "getlocal 3"
        and re.fullmatch(r"iffalse L\d+", original[i + 1])
        and original[i + 2] == "getstatic pkg:::var_12608"
        and re.fullmatch(r"jump L\d+", original[i + 3])
        and original[i + 4:i + 7] == [
            "getstatic pkg:::var_8936", "coerce pkg:haxe::IMap",
            "setlocal 5",
        ]
    ]
    read_starts = [
        i for i in range(len(original) - 7)
        if original[i:i + 8] == [
            "getlocal 5", "getproperty pkg:::h", "getlocal 4",
            "getproperty {pkg:}::[]", "coerce pkg:haxe::IMap",
            "coerce pkg:haxe.ds::IntMap", "getproperty pkg:::h",
            "getlocal 2",
        ]
    ]
    if len(join_starts) != 1 or len(read_starts) != 1:
        return False
    helper_starts = [
        i for i in range(len(compiled) - 4)
        if compiled[i:i + 5] == [
            f"getlex {core_rules.AS3_HELPER_QNAME}", "getlocal 5",
            "getproperty pkg:::h", "getlocal 4",
            "callproperty pkg:::hasKey 2",
        ]
    ]
    native_starts = [
        i for i in range(len(compiled) - 3)
        if compiled[i:i + 4] == ["getlocal 4", "getlocal 5", "getproperty pkg:::h", "in"]
    ]
    if (len(helper_starts), len(native_starts)) not in ((1, 0), (0, 1)):
        return False
    removed = {
        join_starts[0] + 5: None,
        read_starts[0] + 4: None,
        read_starts[0] + 5: None,
    }
    lowered = {}
    if helper_starts:
        helper = helper_starts[0]
        lowered = {
            helper: compiled[helper + 3],
            helper + 3: "in",
            helper + 4: None,
        }
    return _rebuild(original, [], removed) == _rebuild(compiled, [], lowered)

def rule_audited_controller_mapping_imap_join(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    if (key not in audited_tables.AUDITED_CONTROLLER_MAPPING_IMAP_JOINS
            or original_exceptions or compiled_exceptions
            or original.count("coerce pkg:haxe::IMap") != 1
            or "coerce pkg:haxe::IMap" in compiled):
        return False
    starts: list[int] = []
    for i in range(len(original) - 6):
        if (original[i] == "getlocal 1"
                and re.fullmatch(r"iffalse L\d+", original[i + 1])
                and original[i + 2] == "getlex pkg:::var_2970"
                and re.fullmatch(r"jump L\d+", original[i + 3])
                and original[i + 4] == "getlex pkg:::var_8548"
                and original[i + 5] == "coerce pkg:haxe::IMap"
                and original[i + 6].startswith("setlocal ")):
            starts.append(i)
    if len(starts) != 1:
        return False
    removed = starts[0] + 5
    return _rebuild(original, [], {removed: None}) == (compiled, compiled_exceptions)

def rule_audited_extension_context_factory_stores(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audit = audited_tables.AUDITED_EXTENSION_CONTEXT_FACTORY_STORES.get(key)
    if audit is None or original_exceptions or compiled_exceptions:
        return False
    field, extension_id, store_kind = audit
    factory = (
        "getlex pkg:flash.external::ExtensionContext",
        f"pushstring '{extension_id}'",
        "pushnull",
        "callproperty pkg:::createExtensionContext 2",
    )

    if store_kind == "static":
        store = f"setstatic {field}"

        def normalize(lines: list[str], *, expect_coerce: bool):
            changed: dict[int, str | None] = {}
            hits = 0
            width = len(factory) + 1 + int(expect_coerce)
            for i in range(len(lines) - width + 1):
                if tuple(lines[i:i + len(factory)]) != factory:
                    continue
                cursor = i + len(factory)
                if expect_coerce:
                    if lines[cursor] != "coerce pkg:flash.external::ExtensionContext":
                        continue
                    changed[cursor] = None
                    cursor += 1
                if lines[cursor] != store:
                    continue
                hits += 1
            if hits != 1:
                return None
            return _rebuild(lines, [], changed)

        normalized_original = normalize(original, expect_coerce=False)
        normalized_compiled = normalize(compiled, expect_coerce=True)
    else:
        original_sequence = (*factory, f"findpropstrict {field}", "swap", f"setproperty {field}")
        compiled_sequence = (
            f"findpropstrict {field}", *factory,
            "coerce pkg:flash.external::ExtensionContext", f"setproperty {field}",
        )

        def normalize_instance(lines: list[str], sequence: tuple[str, ...],
                               marker_index: int):
            starts = [
                i for i in range(len(lines) - len(sequence) + 1)
                if tuple(lines[i:i + len(sequence)]) == sequence
            ]
            if len(starts) != 1:
                return None
            start = starts[0]
            changed = {start + i: None for i in range(len(sequence))}
            changed[start + marker_index] = f"set-extension-context {field} '{extension_id}'"
            return _rebuild(lines, [], changed)

        normalized_original = normalize_instance(
            original, original_sequence, len(factory) - 1,
        )
        normalized_compiled = normalize_instance(
            compiled, compiled_sequence, len(factory),
        )

    return (normalized_original is not None and normalized_compiled is not None
            and normalized_original == normalized_compiled)

def rule_audited_closed_map_local_stores(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    audit = audited_tables.AUDITED_CLOSED_MAP_LOCAL_STORES.get(key)
    if audit is None or original_exceptions or compiled_exceptions:
        return False
    field, *expected = audit

    read_coerces: dict[int, None] = {}
    constructed_coerces: dict[int, None] = {}
    constructed_value_coerces: dict[int, None] = {}
    for i, line in enumerate(original):
        if not line.startswith("coerce ") or i == 0 or i + 1 >= len(original):
            continue
        if not original[i + 1].startswith("setlocal "):
            continue
        window = original[max(0, i - 6):i]
        field_read = any(
            window[j] == f"getlex {field}" and window[j + 1] == "getproperty pkg:::h"
            for j in range(len(window) - 1)
        )
        if (line == "coerce pkg:haxe::IMap"
                and original[i - 1] == "getproperty {pkg:}::[]" and field_read):
            read_coerces[i] = None
            continue
        if i < 4 or not original[i - 1].startswith("getlocal "):
            continue
        source = original[i - 1].partition(" ")[2]
        if original[i - 2] != f"setlocal {source}":
            continue
        if (line == "coerce pkg:haxe::IMap"
                and original[i - 3] == "constructprop pkg:haxe.ds::IntMap 0"
                and original[i - 4] == "findpropstrict pkg:haxe.ds::IntMap"):
            constructed_coerces[i] = None
        elif (line == "coerce pkg:::class_166"
                and original[i - 3] == "constructprop pkg:::class_166 0"
                and original[i - 4] == "findpropstrict pkg:::class_166"):
            constructed_value_coerces[i] = None

    if [len(read_coerces), len(constructed_coerces), len(constructed_value_coerces)] != expected:
        return False
    if any(line == "coerce pkg:haxe::IMap" for line in compiled):
        return False

    rebuilt_original = _rebuild(
        original, original_exceptions,
        {**read_coerces, **constructed_coerces, **constructed_value_coerces},
    )
    return rebuilt_original == (compiled, compiled_exceptions)

def rule_audited_controller_map_boundaries(
        original: list[str], original_exceptions: list[str],
        compiled: list[str], compiled_exceptions: list[str], key: str) -> bool:
    expected_object_coerces = audited_tables.AUDITED_CONTROLLER_MAP_BOUNDARIES.get(key)
    if expected_object_coerces is None or original_exceptions or compiled_exceptions:
        return False

    original_deletes: dict[int, None] = {}
    for i, line in enumerate(original):
        if line != "coerce pkg:flash.ui::GameInputControl" or i < 3 or i + 1 >= len(original):
            continue
        if (original[i - 3] == "getlex pkg:::var_3088"
                and original[i - 2].startswith("getlex pkg:::var_")
                and original[i - 1] == "callproperty pkg:::method_4935 1"
                and original[i + 1] == "pushnull"):
            original_deletes[i] = None
    if len(original_deletes) != 1:
        return False

    compiled_deletes: dict[int, None] = {}
    for i, line in enumerate(compiled):
        if line != "coerce pkg:::Object" or i == 0 or i + 2 >= len(compiled):
            continue
        if (compiled[i - 1] == "getproperty {pkg:}::[]"
                and compiled[i + 1].startswith("pushdouble ")
                and compiled[i + 2] in {"lessequals", "greaterequals"}):
            compiled_deletes[i] = None
    if len(compiled_deletes) != expected_object_coerces:
        return False

    rebuilt_original = _rebuild(original, original_exceptions, original_deletes)
    rebuilt_compiled = _rebuild(compiled, compiled_exceptions, compiled_deletes)
    return rebuilt_original == rebuilt_compiled

def rule_audited_enum_class_argument(lines: list[str], exceptions: list[str], key: str):
    expected = audited_tables.AUDITED_ENUM_CLASS_ARGUMENTS.get(key)
    if expected is None or exceptions:
        return (lines, exceptions), False
    found: list[tuple[str, str]] = []
    changed: dict[int, None] = {}
    for i, line in enumerate(lines):
        if line != "coerce pkg:::Class" or i < 2 or i + 1 >= len(lines):
            continue
        if lines[i - 2] != "getlex pkg:::Type" or not lines[i - 1].startswith("getlex "):
            continue
        enum_class = lines[i - 1].partition(" ")[2]
        helper = None
        if lines[i + 1] == "callproperty pkg:::allEnums 1":
            helper = "allEnums"
        elif (i + 3 < len(lines)
              and lines[i + 1].startswith("getlocal ")
              and lines[i + 2] == "pushnull"
              and lines[i + 3] == "callproperty pkg:::createEnumIndex 3"):
            helper = "createEnumIndex"
        elif (key == "class_479/i/method method_4553" and i + 4 < len(lines)
              and lines[i + 1] == "getlex pkg:::var_1253"
              and lines[i + 2] == "convert_i"
              and lines[i + 3] == "pushnull"
              and lines[i + 4] == "callproperty pkg:::createEnumIndex 3"):
            helper = "createEnumIndex"
        elif (key == "class_479/i/method method_4553" and i + 3 < len(lines)
              and lines[i + 1:i + 4] == ["getlex pkg:::var_1253", "pushnull",
                                         "callproperty pkg:::createEnumIndex 3"]):
            helper = "createEnumIndex"
        elif (key == "class_479/i/method method_4097" and i + 6 < len(lines)
              and lines[i + 1:i + 7] == [
                  "getlex pkg:::var_5056", "getlex pkg:::var_1253",
                  "getproperty {pkg:}::[]", "convert_i", "pushnull",
                  "callproperty pkg:::createEnumIndex 3",
              ]):
            helper = "createEnumIndex"
        if helper is not None:
            found.append((enum_class, helper))
            changed[i] = None
    if sorted(found) != sorted(expected):
        return (lines, exceptions), False
    return _rebuild(lines, exceptions, changed), True
