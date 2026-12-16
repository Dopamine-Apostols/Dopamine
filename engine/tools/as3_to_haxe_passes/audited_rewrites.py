from __future__ import annotations

import re

from . import audited_tables, hoisting, state
from .hoisting import cast_promoted_local_downcasts, drop_string_literal_wrappers, object_member_use
from .lexer import find_matching_right, protect_noncode, restore_noncode, skip_space_right, split_top_level_commas
from .state import load_element_types


MINED_PSEUDO_TYPED_REFERENCE_LOCALS = True

MINED_QUALIFIED_REFERENCE_LOCALS = True

def mined_reference_matches(mined: str | None, declared: str) -> bool:
    if not mined:
        return False
    return mined == declared or (MINED_QUALIFIED_REFERENCE_LOCALS and "." in mined
                                 and "." not in declared and mined.rsplit(".", 1)[1] == declared)

def promote_mined_pseudo_typed_reference_locals(span: str) -> str:
    references = (load_element_types() or {}).get("references") or {}
    if not MINED_PSEUDO_TYPED_REFERENCE_LOCALS or not references:
        return span
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", span):
        if match.start() < i:
            continue
        close_paren = find_matching_right(span, span.find("(", match.start()))
        body_open = span.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(span, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in span[close_paren:body_open]:
            continue
        registers = references.get(f"{class_name}/{match.group(1)}") or {}
        body = span[body_open:body_close]
        if registers:
            promoted: dict[str, str] = {}

            def promote(m: re.Match[str]) -> str:
                if (mined_reference_matches(registers.get(m.group(1)), m.group(2))
                        and (class_name or "", match.group(1), f"_loc{m.group(1)}_") not in audited_tables.MINED_PSEUDO_TYPED_SKIPS):
                    if m.group(2) == "Object":
                        if object_member_use(body, f"_loc{m.group(1)}_"):
                            return m.group(0)
                        return f"var _loc{m.group(1)}_:{state.AS3_HELPER}.As3Object = null;"
                    promoted[f"_loc{m.group(1)}_"] = m.group(2)
                    return f"var _loc{m.group(1)}_:{m.group(2)} = null;"
                return m.group(0)

            body = re.sub(r"\bvar\s+_loc(\d+)_\s*:\s*\*\s*=\s*null\s+as\s+([A-Za-z_]\w*|Vector\.<[A-Za-z_]\w*>)\s*;",
                          promote, body)
            body = re.sub(
                rf"\bvar\s+_loc(\d+)_\s*:\s*Object{re.escape(state.HOISTED_MARK)};",
                lambda m: f"var _loc{m.group(1)}_:{state.AS3_HELPER}.As3Object{state.HOISTED_MARK};"
                if registers.get(m.group(1)) == "Object" and not object_member_use(body, f"_loc{m.group(1)}_")
                and (class_name or "", match.group(1), f"_loc{m.group(1)}_") not in audited_tables.MINED_PSEUDO_TYPED_SKIPS
                else m.group(0),
                body)
            body = cast_promoted_local_downcasts(body, promoted)
        out.append(span[i:body_open] + body)
        i = body_close
    out.append(span[i:])
    return "".join(out)

def restore_audited_pseudo_typed_reference_locals(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        for local, type_name in audited_tables.AUDITED_PSEUDO_TYPED_REFERENCE_LOCALS.get(
            (class_name or "", match.group(1)), ()
        ):
            body = body.replace(
                f"var {local}:* = null as {type_name};",
                f"var {local}:{type_name} = null;",
            )
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def restore_audited_native_date_construction(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    if not class_match or class_match.group(1) != "class_641":
        return span
    signature = re.search(r"\bfunction\s+method_6948\s*\([^)]*\)\s*:\s*UInt\s*\{", span)
    if not signature:
        return span
    body_open = span.find("{", signature.start())
    body_close = find_matching_right(span, body_open)
    if body_close < 0:
        return span
    body = span[body_open + 1:body_close]
    expected = "var _loc2_:Dynamic = new Date();"
    if body.count(expected) != 1 or body.count("new Date()") != 1:
        return span
    body = body.replace(expected, "var _loc2_:Dynamic = port.runtime.As3.newDate();")
    return span[:body_open + 1] + body + span[body_close:]

def restore_audited_bombsketball_relational_branch(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    if not class_match or class_match.group(1) != "BombsketballState":
        return span
    signature = re.search(r"\bfunction\s+method_7010\s*\([^)]*\)\s*:\s*Class(?:<Dynamic>)?\s*\{", span)
    if not signature:
        return span
    body_open = span.find("{", signature.start())
    body_close = find_matching_right(span, body_open)
    if body_close < 0:
        return span
    body = span[body_open + 1:body_close]
    expression = "_loc24_.var_10228.method_113(_loc24_.var_13590)"
    original = f"if({expression} <= 2800)"
    replacement = f"if(!({expression} > 2800))"
    if body.count(original) != 1 or body.count(expression) != 1:
        return span
    body = body.replace(original, replacement)
    return span[:body_open + 1] + body + span[body_close:]

AUDITED_NATIVE_ERROR_MESSAGE_REWRITES: dict[
    tuple[str, str], tuple[tuple[str, str, int], ...]
] = {
    ("GameCore", "method_2673"): ((
        "_loc2_ = param1.message;",
        "_loc2_ = (cast param1:flash.errors.Error).message;",
        1,
    ),),
}

def restore_audited_relational_branches(span: str) -> str:
    return apply_audited_method_rewrites(span, audited_tables.AUDITED_RELATIONAL_BRANCH_REWRITES)

def restore_audited_native_error_messages(span: str) -> str:
    return apply_audited_method_rewrites(span, AUDITED_NATIVE_ERROR_MESSAGE_REWRITES)

def apply_audited_method_rewrites(
        span: str, table: dict[tuple[str, str], tuple[tuple[str, str, int], ...]]) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        for needle, replacement, expected in table.get(
                (class_name or "", match.group(1)), ()):
            needle = audited_needle(body, needle, expected)
            if replacement.startswith(needle) and body.count(replacement) == expected:
                continue
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def audited_needle(body: str, needle: str, expected: int) -> str:
    if body.count(needle) == expected:
        return needle
    respelled = needle.replace("Std.string(", f"{state.STRING_ARG_CALL}(")
    if respelled != needle and body.count(respelled) == expected:
        return respelled
    dropped = drop_string_literal_wrappers(needle)
    if dropped != needle and body.count(dropped) != expected:
        respelled = dropped.replace("Std.string(", f"{state.STRING_ARG_CALL}(")
        if body.count(respelled) == expected:
            return respelled
    return dropped

def remove_audited_unused_number_local(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    if not class_match or class_match.group(1) != "class_389":
        return span
    signature = re.search(r"\bfunction\s+method_8359\s*\([^)]*\)\s*:\s*void\s*\{", span)
    if not signature:
        return span
    body_open = span.find("{", signature.start())
    body_close = find_matching_right(span, body_open)
    if body_close < 0:
        return span
    body = span[body_open + 1:body_close]
    declaration = "var _loc3_:Number = NaN;"
    if body.count(declaration) != 1 or body.count("_loc3_") != 1:
        return span
    body = body.replace(declaration, "")
    return span[:body_open + 1] + body + span[body_close:]

def restore_known_string_array_literal_comparisons(span: str) -> str:
    initializer = re.compile(
        r"\bpublic\s+static\s+var\s+var_6566\s*:\s*Array<Dynamic>\s*=\s*\[\s*"
        r'"Idle"\s*,\s*"Selected"\s*,\s*"Emote"\s*,\s*"Attack"\s*,\s*"Movement"\s*'
        r"\]\s*;"
    )
    key_declaration = re.compile(r"\bpublic\s+var\s+var_2196\s*:\s*UInt\s*;")
    if len(initializer.findall(span)) != 1 or len(key_declaration.findall(span)) != 1:
        return span
    comparison = re.compile(
        rf"{re.escape(state.AS3_HELPER)}\.index\(((?P<owner>class_454|Class_454))\.var_6566,\s*"
        rf"var_2196\)(?P<operator>\s*==\s*)(?P<literal>\"(?:Emote|Attack|Movement)\")"
    )
    return comparison.sub(
        lambda match: (f"(cast {match.group('owner')}.var_6566[var_2196] : String)"
                       f"{match.group('operator')}{match.group('literal')}"),
        span,
    )

AUDITED_MATH_FLOOR_NUMBER_INITIALIZERS: dict[tuple[str, str], str] = {
    ("class_494", "method_6480"): "class_727.var_7091",
    ("class_494", "method_2263"): "class_727.var_13292",
    ("class_540", "method_6480"): "class_727.var_7091",
    ("class_540", "method_2263"): "class_727.var_13292",
}

def restore_audited_expression_semantics(span: str, *, late_only: bool = False) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        lookup_class = class_name or ""
        if lookup_class.startswith("Class_"):
            lookup_class = "class_" + lookup_class[6:]
        method_key = (lookup_class, match.group(1))
        rewrites = audited_tables.AUDITED_EXPRESSION_REWRITES.get(method_key, ())
        late_methods = {
            ("class_454", "method_4451"),
            ("class_454", "method_4503"),
            ("class_454", "method_5497"),
            ("class_454", "method_6018"),
            ("class_434", "method_6746"),
            ("class_434", "method_3453"),
            ("class_666", "method_1576"),
            ("class_554", "OnInitDisplay"),
            ("class_625", "OnRefreshScreen"),
            ("GameCore", "method_8678"),
            ("class_194", "method_4689"),
            ("class_370", "method_6732"),
            ("class_21", "method_4533"),
            ("class_375", "method_4093"),
            ("ScreenManager", "method_2726"),
            ("class_377", "method_3476"),
            ("class_278", "method_3682"),
            ("class_139", "method_2160"),
            ("class_139", "method_7294"),
            ("class_171", "method_5535"),
            ("class_171", "method_2704"),
            ("class_457", "method_7324"),
            ("ControllerMappingType", "method_4012"),
            ("class_417", "method_4234"),
            ("class_417", "method_7408"),
            ("class_577", "method_8895"),
            ("GameCore", "method_3044"),
            ("GameCore", "method_1170"),
            ("GameCore", "method_1454"),
            ("class_609", "method_5303"),
            ("class_614", "method_5303"),
            ("class_555", "method_8665"),
            ("MovingPlatform", "method_814"),
            ("class_394", "Tick"),
            ("class_406", "method_5061"),
            ("class_406", "method_7032"),
            ("class_406", "method_8544"),
            ("class_451", "method_5877"),
            ("class_507", "method_1319"),
            ("class_507", "method_5984"),
            ("class_329", "method_4765"),
            ("class_706", "method_8028"),
            ("class_329", "method_2746"),
            ("class_329", "method_2238"),
            ("class_527", "method_2827"),
            ("class_690", "method_2565"),
            ("class_690", "method_3882"),
            ("class_664", "method_7868"),
            ("class_199", "method_7694"),
            ("class_460", "method_2827"),
            ("class_329", "method_5372"),
            ("class_533", "method_6366"),
            ("class_60", "method_3580"),
            ("class_700", "method_1703"),
            ("class_390", "UpdateHighlighter"),
            ("class_385", "method_6386"),
            ("class_674", "method_5114"),
            ("class_480", "method_7328"),
            ("class_515", "method_5683"),
            ("SubScreenEventTimedEvent", "RefreshColorProgress"),
            ("class_329", "method_4067"),
            ("class_524", "method_8312"),
            ("class_700", "method_5033"),
            ("class_403", "method_2003"),
            ("SubScreenEventTimedEvent", "OnRefreshScreen"),
            ("ScreenBase", "method_1053"),
            ("PaperDoll", "method_1467"),
            ("class_479", "method_968"),
            ("class_663", "method_6445"),
            ("class_618", "method_2311"),
            ("class_434", "HandleInput"),
            ("class_479", "method_5588"),
            ("class_622", "PageRight"),
            ("class_622", "PageLeft"),
            ("class_511", "method_4279"),
            ("class_533", "method_4819"),
            ("class_393", "method_421"),
            ("class_434", "method_1382"),
            ("class_386", "method_6139"),
            ("class_25", "method_8445"),
            ("class_598", "method_6775"),
            ("class_320", "method_4885"),
            ("class_680", "method_1055"),
            ("class_579", "method_4088"),
            ("class_579", "method_4736"),
            ("class_582", "method_8238"),
            ("class_664", "method_7191"),
            ("class_718", "method_7966"),
            ("class_416", "method_2827"),
            ("class_458", "method_8115"),
            ("class_532", "method_8120"),
            ("class_557", "method_1588"),
            ("class_697", "method_4875"),
            ("class_714", "method_7662"),
            ("class_714", "method_8993"),
            ("UiClip", "method_1467"),
            ("UiClip", "method_3716"),
            ("UiClip", "method_6266"),
            ("UiClip", "method_6891"),
            ("LinkUpdater", "method_643"),
            ("LinkUpdater", "method_1306"),
            ("GameStats", "method_2798"),
            ("GameStats", "method_1021"),
            ("GameStats", "method_7271"),
            ("GameStats", "method_974"),
            ("class_114", "method_2162"),
            ("class_135", "method_8373"),
            ("class_29", "method_54"),
            ("class_544", "OnInitDisplay"),
            ("class_682", "method_5712"),
            ("class_700", "method_3260"),
            ("class_429", "method_8874"),
            ("class_51", "method_4694"),
            ("class_703", "method_6016"),
            ("class_626", "IsNodeMirrored2D"),
            ("class_626", "IsNodeMirrored3D"),
            ("class_15", "method_6616"),
            ("class_50", "method_1503"),
            ("class_172", "method_5535"),
            ("class_173", "method_5535"),
            ("class_114", "method_644"),
            ("class_624", "method_9064"),
            ("class_663", "method_6272"),
            ("class_689", "method_2847"),
            ("class_689", "method_7916"),
            ("class_703", "method_1354"),
            ("class_74", "method_5356"),
            ("ItemSpawn", "method_3131"),
            ("SubScreenEventTimedEvent", "GetEventDailyMissionAtIndex"),
            ("StoreType", "method_2100"),
        }
        if late_only and method_key not in late_methods:
            rewrites = ()
        for needle, replacement, expected in rewrites:
            needle = audited_needle(body, needle, expected)
            if replacement.startswith(needle) and body.count(replacement) == expected:
                continue
            if body.count(needle) == expected:
                body = body.replace(needle, replacement)
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

STATIC_LITERAL_STRING_INIT_RE = re.compile(
    r"(?m)^(?P<head>[ \t]*(?:(?:public|private)\s+)?static\s+var\s+[A-Za-z_]\w*:String\s*=\s*)"
    + re.escape(state.AS3_HELPER)
    + r"\.coerceString\((?P<literal>\"(?:[^\"\\\n]|\\.)*\")\);"
)

STATIC_LITERAL_UINT_INIT_RE = re.compile(
    r"(?m)^(?P<head>[ \t]*(?:(?:public|private)\s+)?static\s+var\s+[A-Za-z_]\w*:UInt\s*=\s*)"
    + re.escape(state.AS3_HELPER)
    + r"\.toUInt\((?P<literal>-?\d+)\);"
)

STATIC_CAST_UINT_INIT_RE = re.compile(
    r"(?m)^(?P<head>[ \t]*(?:(?:public|private)\s+)?static\s+var\s+[A-Za-z_]\w*:UInt\s*=\s*)"
    r"cast\s+(?P<literal>\d+);"
)

def _static_uint_literal(match: re.Match[str]) -> str:
    value = int(match.group("literal"))
    if -0x80000000 <= value <= 0x7FFFFFFF:
        spelled = str(value)
    elif 0x80000000 <= value <= 0xFFFFFFFF:
        spelled = f"0x{value:08X}"
    else:
        return match.group(0)
    return f"{match.group('head')}{spelled};"

def restore_audited_static_string_literals(span: str) -> str:
    span = STATIC_LITERAL_STRING_INIT_RE.sub(lambda m: f"{m.group('head')}{m.group('literal')};", span)
    span = STATIC_LITERAL_UINT_INIT_RE.sub(_static_uint_literal, span)
    return STATIC_CAST_UINT_INIT_RE.sub(_static_uint_literal, span)

AUDITED_DISPLAY_OBJECT_CALL_ARGUMENTS: dict[tuple[str, str], tuple[str, ...]] = {
    ("class_511", "method_5767"): (
        "var_2114.clip",
        "var_657.clip",
        "var_12383.clip",
        "var_6805.clip",
    ),
}

AUDITED_DISPLAY_OBJECT_ASSIGNMENTS = {
    ("class_511", "method_1148"),
    ("class_511", "method_5767"),
}

def restore_audited_remove_children_receiver_coercions(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        for receiver in audited_tables.AUDITED_REMOVE_CHILDREN_RECEIVERS.get(
            (class_name or "", match.group(1)), ()
        ):
            call = f"{receiver}.removeChildren()"
            body = body.replace(
                call,
                f"(cast {receiver} : flash.display.DisplayObjectContainer).removeChildren()",
            )
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def restore_audited_display_object_boundaries(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        method_key = (class_name or "", match.group(1))
        if method_key in AUDITED_DISPLAY_OBJECT_ASSIGNMENTS:
            body = body.replace(
                "_loc1_ = owner.main.stage.focus;",
                "_loc1_ = (cast owner.main.stage.focus : flash.display.DisplayObject);",
            )
        for receiver in AUDITED_DISPLAY_OBJECT_CALL_ARGUMENTS.get(method_key, ()):
            body = body.replace(
                f"method_8418({receiver},_loc1_)",
                f"method_8418((cast {receiver} : flash.display.DisplayObject),_loc1_)",
            )
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def restore_audited_math_floor_number_initializers(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        expression = AUDITED_MATH_FLOOR_NUMBER_INITIALIZERS.get(
            (class_name or "", match.group(1))
        )
        if expression:
            statement = f"var _loc2_:Float = Math.floor({expression});"
            body = body.replace(statement, f"var _loc2_:Float = Math.ffloor({expression});")
        for needle, replacement in audited_tables.AUDITED_MATH_FLOOR_NUMBER_USES.get(
            (class_name or "", match.group(1)), ()
        ):
            if body.count(needle) == 1:
                body = body.replace(needle, replacement)
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

AUDITED_COERCED_STRING_ARRAY_READS: dict[tuple[str, str], set[tuple[str, str]]] = {
    ("class_328", "method_2194"): {("_loc3_", "1")},
    ("class_448", "method_7442"): {("class_725.var_7827", "_loc4_")},
    ("class_406", "method_8285"): {("class_406.var_2143", "_loc5_")},
    ("class_502", "OnCreateScreen"): {("var_12117", "_loc3_")},
}

def restore_audited_typed_array_read_body(
        body: str, allowed: dict[tuple[str, str], str],
        coerced_strings: set[tuple[str, str]]) -> str:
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
        target = args[0].strip() if len(args) == 2 else ""
        key = args[1].strip() if len(args) == 2 else ""
        out.append(body[i:start])
        if (target, key) in coerced_strings:
            out.append(f"{state.AS3_HELPER}.coerceString({target}[{key}])")
        elif typ := allowed.get((target, key)):
            out.append(f"(cast {target}[{key}] : {typ})")
        else:
            out.append(body[start:close_index + 1])
        i = close_index + 1

def restore_audited_typed_array_reads(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        allowed = audited_tables.AUDITED_TYPED_ARRAY_READS.get((class_name or "", match.group(1)), {})
        coerced_strings = AUDITED_COERCED_STRING_ARRAY_READS.get(
            (class_name or "", match.group(1)), set()
        )
        body = span[body_open + 1:body_close]
        out.append(span[i:body_open + 1])
        out.append(
            restore_audited_typed_array_read_body(body, allowed, coerced_strings)
            if allowed or coerced_strings else body
        )
        out.append("}")
        i = body_close + 1

def restore_audited_array_boundaries(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        body_open = skip_space_right(span, close_paren + 1) if close_paren >= 0 else -1
        while 0 <= body_open < len(span) and span[body_open] != "{":
            body_open += 1
        body_close = (
            find_matching_right(span, body_open)
            if 0 <= body_open < len(span)
            else -1
        )
        if body_close < 0:
            out.append(span[i:match.end()])
            i = match.end()
            continue
        body = span[body_open + 1:body_close]
        for needle, expression, expected_count in audited_tables.AUDITED_ARRAY_BOUNDARY_READS.get(
            (class_name or "", match.group(1)), ()
        ):
            if body.count(needle) == expected_count:
                body = body.replace(needle, f"(cast {expression} : Array<Dynamic>)")
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

def restore_audited_typed_map_reads(span: str) -> str:
    class_match = state.CLASS_RE.search(span)
    class_name = class_match.group(1) if class_match else None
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
        for expression, replacement in audited_tables.AUDITED_TYPED_MAP_REWRITES.get(
                (class_name or "", match.group(1)), {}).items():
            body = body.replace(expression, replacement)
        allowed = audited_tables.AUDITED_TYPED_MAP_READS.get((class_name or "", match.group(1)), {})
        for expression, typ in allowed.items():
            body = body.replace(expression, f"(cast {expression} : {typ})")
        out.append(span[i:body_open + 1])
        out.append(body)
        out.append("}")
        i = body_close + 1

TYPED_IMAP_READS = True

TYPED_MAP_H_READS = True

TYPED_IMAP_READ_SKIPS = {
    ("Controller", name) for name in
    ("method_4587", "method_5041", "method_5649", "method_5923", "method_6423", "method_8127")
} | {
    ("class_25", "method_7496"), ("class_81", "method_2948"),
}

_IMAP_READ_RE = re.compile(
    rf"(?<![\w$.])(?:(?P<helper>{re.escape(state.AS3_HELPER)}\.index\()(?P<hrecv>(?:[A-Za-z_][\w$]*\.)*[A-Za-z_][\w$]*)\.h\s*,"
    r"|(?P<recv>(?:[A-Za-z_][\w$]*\.)*[A-Za-z_][\w$]*)\.(?:getReserved|method_4935)\()")

def _copied_map_element(body: str, local: str, at: int, maps: dict[str, str]) -> str | None:
    stores = list(re.finditer(rf"(?<![\w$.]){local}\s*=(?![=>])\s*(?:cast\s*\(\s*)?((?:[A-Za-z_][\w$]*\.)*([A-Za-z_][\w$]*))\s*\)?\s*;",
                              body[:at]))
    other = list(re.finditer(rf"(?<![\w$.]){local}\s*=(?![=>])", body[:at]))
    if not stores or not other or other[-1].start() != stores[-1].start():
        return None
    opened: list[int] = []
    for offset, ch in enumerate(body[stores[-1].end():at], stores[-1].end()):
        if ch == "{":
            opened.append(offset)
        elif ch == "}":
            if not opened:
                return None
            opened.pop()
    if opened:
        block_end = find_matching_right(body, opened[0])
        if block_end < 0 or re.search(rf"(?<![\w$.]){local}\s*=(?![=>])", body[at:block_end]):
            return None
    return maps.get(stores[-1].group(2))

def restore_typed_imap_reads(span: str, class_name: str | None) -> str:
    table = load_element_types()
    if not TYPED_IMAP_READS or not table:
        return span
    maps = table.get("maps") or {}
    methods = (table.get("locals") or {}) if class_name else {}
    nested_fields = (table.get("nested_specs") or {}).get("fields") or {}
    nested_locals = ((table.get("nested_specs") or {}).get("locals") or {}) if class_name else {}
    map_fields = {name: entry["element"] for name, entry in (table.get("fields") or {}).items()
                  if entry.get("type") in ("StringMap", "IntMap")}
    if not maps and not methods and not map_fields:
        return span
    text, protected = protect_noncode(span)
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        if (class_name, match.group(1)) in TYPED_IMAP_READ_SKIPS:
            out.append(text[i:body_close])
            i = body_close
            continue
        registers = dict(methods.get(f"{class_name}/{match.group(1)}") or {})
        for cls, method, register in hoisting.ELEMENT_TYPE_SKIPS:
            if cls == class_name and method == match.group(1):
                registers.pop(register, None)
        locals_: dict[str, str] = {}
        if registers and not re.search(r"\bfunction\b", body[1:]):
            signature = text[match.end():close_paren]
            for register, element in registers.items():
                if re.search(rf"\bvar\s+_loc{register}_\s*:\s*(?:IMap|Dynamic)\b", body):
                    locals_[f"_loc{register}_"] = element
                elif element.startswith("Vector<") and re.search(
                        rf"\bvar\s+_loc{register}_\s*:\s*(?:StringMap|IntMap)<Dynamic>", body):
                    locals_[f"_loc{register}_"] = element
                elif re.search(rf"\bparam{register}\s*:\s*(?:IMap|Dynamic)\b", signature):
                    locals_[f"param{register}"] = element
        typed_h = dict(map_fields) if TYPED_MAP_H_READS else {}
        if TYPED_MAP_H_READS:
            typed_h.update(re.findall(r"\bvar\s+(_loc\d+_)\s*:\s*(?:StringMap|IntMap)<(?!Dynamic>)([\w.]+(?:<Dynamic>)?)>", body))
        nested_registers = nested_locals.get(f"{class_name}/{match.group(1)}") or {}
        nested_by_receiver = {name: nested_registers[name[4:-1] if name.startswith("_loc") else name[5:]]
                              for name in locals_
                              if (name[4:-1] if name.startswith("_loc") else name[5:]) in nested_registers}
        sites: list[tuple[int, int, str, str | None]] = []
        for read in _IMAP_READ_RE.finditer(body):
            receiver = read.group("hrecv") or read.group("recv")
            name = receiver.rsplit(".", 1)[-1]
            element = locals_.get(receiver) if receiver in locals_ else (
                maps.get(name) if not name.startswith(("_loc", "param")) else None)
            nested = nested_by_receiver.get(receiver) if receiver in locals_ else (
                nested_fields.get(name) if not name.startswith(("_loc", "param")) else None)
            if not element:
                element = typed_h.get(receiver) if receiver.startswith("_loc") else typed_h.get(name)
            if not element and receiver.startswith("_loc"):
                element = _copied_map_element(body, receiver, read.start(), maps)
            if not element or re.search(r"\(cast\s*$", body[:read.start()]):
                continue
            sites.append((read.start(), read.end("helper") - 1 if read.group("helper") else read.end() - 1, element,
                          nested))
        for start, open_paren, element, nested in sorted(sites, reverse=True):
            end = find_matching_right(body, open_paren)
            if end < 0:
                continue
            loose = element in ("EnumValue", hoisting.IMAP_ELEMENT) or element.startswith("Vector<") or (
                element in hoisting.WIDE_ELEMENTS and re.search(r"(?:(?<![=!<>])=|\?|\):)\s*$", body[:start]))
            cast = (f"((cast {body[start:end + 1]} : {element}) : Dynamic)" if loose
                    else f"(cast {body[start:end + 1]} : {element})")
            if element == hoisting.IMAP_ELEMENT and nested in ("IntMap", "StringMap") and re.match(r"\.h\b", body[end + 1:]):
                cast = f"{state.AS3_HELPER}.{'intMap' if nested == 'IntMap' else 'stringMap'}({cast})"
            body = f"{body[:start]}{cast}{body[end + 1:]}"
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

IMAP_LOCAL_STORES = True

_IMAP_LOCAL_DECL_RE = re.compile(r"\bvar\s+(_loc\d+_)\s*:\s*IMap(?=__AS3_NONCODE_|\W)")

IMAP_LOCAL_STORE_SKIPS = {
    ("class_104", "method_1516"), ("class_104", "method_5985"), ("class_104", "method_6856"),
    ("class_81", "method_2948"), ("class_25", "method_7496"),
}

_TYPED_CAST_RE = re.compile(r"\(cast\b[^;]*?:\s*[A-Za-z_][\w.]*(?:<[^;()]*>)?\s*\)")

def restore_imap_local_stores(span: str, class_name: str | None = None) -> str:
    if not IMAP_LOCAL_STORES:
        return span
    text, protected = protect_noncode(span)
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        names = set(_IMAP_LOCAL_DECL_RE.findall(body))
        if (not names or re.search(r"\bfunction\b", body[1:])
                or (class_name, match.group(1)) in IMAP_LOCAL_STORE_SKIPS):
            continue
        sites: list[tuple[int, int]] = []
        store_re = re.compile(
            rf"(?:(?<=[;{{}}])|(?<=\n))(?P<lead>\s*(?:var\s+)?(?P<name>{'|'.join(map(re.escape, sorted(names)))})"
            rf"(?:\s*:\s*IMap)?\s*=(?!=)\s*)")
        for store in store_re.finditer(body):
            start = store.end()
            depth = 0
            end = start
            while end < len(body):
                ch = body[end]
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    if depth == 0:
                        break
                    depth -= 1
                elif ch == ";" and depth == 0:
                    break
                end += 1
            if end >= len(body) or body[end] != ";":
                continue
            value = body[start:end].strip()
            if not value or value == "null" or _TYPED_CAST_RE.search(value):
                continue
            sites.append((start, end))
        for start, end in sorted(sites, reverse=True):
            value = body[start:end].strip()
            body = f"{body[:start]}(cast ({value}) : {hoisting.IMAP_ELEMENT}){body[end:]}"
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

UINT_PRE_INCREMENTS = True

_UINT_PRE_INCREMENT_RE = re.compile(
    rf"(?P<head>[(,]\s*)(?P<name>[A-Za-z_]\w*) = {re.escape(state.AS3_HELPER)}\.toUInt\((?P=name) (?P<op>[+-]) 1\)(?=\s*[,)])")

def restore_uint_pre_increments(span: str) -> str:
    if not UINT_PRE_INCREMENTS:
        return span
    return _UINT_PRE_INCREMENT_RE.sub(
        lambda m: f"{m.group('head')}{'++' if m.group('op') == '+' else '--'}{m.group('name')}", span)

WIDE_ARRAY_READS = True

_WIDE_ARRAY_READ_RE = re.compile(
    rf"(?<![\w$.]){re.escape(state.AS3_HELPER)}\.index\(\s*(?P<recv>(?:this\.|[A-Za-z_][\w$]*\.)*[A-Za-z_][\w$]*)\s*,")

def restore_wide_array_reads(span: str, class_name: str | None) -> str:
    table = load_element_types()
    if not WIDE_ARRAY_READS or not table or not class_name:
        return span
    methods = table.get("locals") or {}
    fields = {name: entry["element"] for name, entry in (table.get("fields") or {}).items()
              if entry.get("type") == "Array" and entry.get("element") in ("EnumValue", "Array<Dynamic>")}
    text, protected = protect_noncode(span)
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        body = text[body_open:body_close]
        if re.search(r"\bfunction\b", body[1:]):
            continue
        skipped = {register for cls, method, register in hoisting.ELEMENT_TYPE_SKIPS
                   if cls == class_name and method == match.group(1)}
        signature = text[match.end():close_paren]
        locals_: dict[str, str] = {}
        for register, element in (methods.get(f"{class_name}/{match.group(1)}") or {}).items():
            if element not in ("EnumValue", "Array<Dynamic>") or register in skipped:
                continue
            if re.search(rf"\bvar\s+_loc{register}_\s*:\s*Array<Dynamic>", body):
                locals_[f"_loc{register}_"] = element
            elif re.search(rf"\bparam{register}\s*:\s*Array<Dynamic>", signature):
                locals_[f"param{register}"] = element
        sites: list[tuple[int, int, str]] = []
        for read in _WIDE_ARRAY_READ_RE.finditer(body):
            receiver = read.group("recv")
            name = receiver.rsplit(".", 1)[-1]
            element = locals_.get(receiver) if receiver.startswith(("_loc", "param")) else (
                fields.get(name) if not name.startswith("param") else None)
            if not element or re.search(r"\(cast\s*$", body[:read.start()]):
                continue
            sites.append((read.start(), body.find("(", read.start()), element))
        for start, open_paren, element in sorted(sites, reverse=True):
            end = find_matching_right(body, open_paren)
            if end < 0:
                continue
            body = f"{body[:start]}((cast {body[start:end + 1]} : {element}) : Dynamic){body[end + 1:]}"
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

MAP_SPEC_RECEIVER_CASTS = True

_MAP_H_RECEIVER_RE = re.compile(r"(?<![\w$.])((?:[A-Za-z_][\w$]*\.)*([A-Za-z_][\w$]*))\.h\b(?![\w$]|\s*(?:\(|=[^=]))")

def restore_map_spec_receiver_casts(span: str, class_name: str | None) -> str:
    table = load_element_types()
    specs = (table or {}).get("map_specs") or {}
    if not MAP_SPEC_RECEIVER_CASTS or not specs:
        return span
    fields = specs.get("fields") or {}
    class_spec_fields = specs.get("class_fields") or {}
    methods = (specs.get("locals") or {}) if class_name else {}
    text, protected = protect_noncode(span)
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        params = text[match.end():close_paren]
        body = text[body_open:body_close]
        registers = methods.get(f"{class_name}/{match.group(1)}") or {}
        if re.search(r"\bfunction\b", body[1:]):
            registers = {}

        def spec_of(receiver: str, name: str) -> str | None:
            if re.fullmatch(r"param(\d+)", receiver):
                declared = re.search(rf"(?<![\w$]){receiver}\s*:\s*(?:IMap|Dynamic)\b", params)
                return registers.get(receiver[5:]) if declared else None
            if re.fullmatch(r"_loc\d+_", receiver):
                if not re.search(rf"\bvar\s+{receiver}\s*:\s*(?:IMap|Dynamic)\b", body):
                    return None
                kinds = set()
                for store in re.finditer(rf"(?<![\w$.]){receiver}\s*(?::\s*\w+\s*)?=(?!=)\s*([^;]*);", body):
                    value = store.group(1).strip()
                    value = re.sub(rf"^\(cast \((.*)\) : {re.escape(hoisting.IMAP_ELEMENT)}\)$", r"\1", value)
                    value = re.sub(r"^cast\s*\(\s*(.*)\)$", r"\1", value)
                    if value == "null":
                        continue
                    if value == "new IntMap()":
                        kinds.add("IntMap" if registers.get(receiver[4:-1]) == "IntMap" else None)
                    elif re.fullmatch(r"(?:[A-Za-z_][\w$]*\.)*([A-Za-z_][\w$]*)", value):
                        kinds.add(fields.get(value.rsplit(".", 1)[-1]))
                    else:
                        kinds.add(None)
                return kinds.pop() if len(kinds) == 1 else None
            owner = receiver.rsplit(".", 1)[0] if "." in receiver else class_name
            if owner == "this":
                owner = class_name
            owner = re.sub(r"^Class_(\d+)$", r"class_\1", owner or "")
            return fields.get(name) or class_spec_fields.get(f"{owner}/{name}")

        sites = []
        for read in _MAP_H_RECEIVER_RE.finditer(body):
            spec = spec_of(read.group(1), read.group(2))
            if spec in ("IntMap", "StringMap") and not re.search(r"\(cast\s*$", body[:read.start()]):
                sites.append((read.start(1), read.end(1), spec))
        for start, end, spec in reversed(sites):
            helper = "intMap" if spec == "IntMap" else "stringMap"
            body = f"{body[:start]}{state.AS3_HELPER}.{helper}({body[start:end]}){body[end:]}"
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

NATIVE_IS_TYPE_CHECKS = True

_IS_TYPE_RE = re.compile(rf"(?<![\w$.]){re.escape(state.AS3_HELPER)}\.isType\(")

_HELPER_IS_TYPES = {"Int", "UInt", "Float", "Bool", "Dynamic", "Class", "Function", "Object"}

def convert_native_is_type_checks(span: str) -> str:
    if not NATIVE_IS_TYPE_CHECKS:
        return span
    text, protected = protect_noncode(span)
    out: list[str] = []
    i = 0
    for match in _IS_TYPE_RE.finditer(text):
        if match.start() < i:
            continue
        close = find_matching_right(text, match.end() - 1)
        if close < 0:
            continue
        args = text[match.end():close]
        depth = 0
        comma = -1
        for j, ch in enumerate(args):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif ch == "," and depth == 0:
                comma = j
        if comma < 0:
            continue
        value, type_name = args[:comma], args[comma + 1:].strip()
        literal = re.fullmatch(r"__AS3_NONCODE_(\d+)__", type_name)
        if literal and protected[int(literal.group(1))] in ('"Array<Dynamic>"', '"Array"'):
            type_name = "Array"
        if (not re.fullmatch(r"(?:[A-Za-z_][\w$]*\.)*[A-Za-z_][\w$]*", type_name)
                or type_name.rsplit(".", 1)[-1] in _HELPER_IS_TYPES):
            continue
        out.append(text[i:match.start()] + f"Std.isOfType({value}, {type_name})")
        i = close + 1
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

_RAWDATA_STORE_RE = re.compile(r"^([ \t]*)([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.rawData\s*=\s*([^;=\n]+);",
                               re.M)

def convert_native_rawdata_stores(span: str) -> str:
    if state.ELEMENT_TYPED_CONTAINERS:
        return span
    text, protected = protect_noncode(span)
    text = _RAWDATA_STORE_RE.sub(rf"\1{state.AS3_HELPER}.setRawData(\2, \3);", text)
    return restore_noncode(text, protected)

_DYNAMIC_TEMP_DECL_RE = re.compile(
    r"(?m)^([ \t]*var (_temp_\d+)):Dynamic(\s*=\s*(?:this|[A-Za-z_$][\w$]*)(?:\.[A-Za-z_$][\w$]*)*;)")

def type_native_receiver_temps(span: str) -> str:
    if state.ELEMENT_TYPED_CONTAINERS:
        return span
    text, protected = protect_noncode(span)

    def typed(m: re.Match[str]) -> str:
        if m.group(3).lstrip(" \t=").startswith("__AS3_NONCODE_") or re.search(rf"\b{m.group(2)}\s*=(?!=)", text):
            return m.group(0)
        return m.group(1) + m.group(3)

    text = _DYNAMIC_TEMP_DECL_RE.sub(typed, text)
    return restore_noncode(text, protected)

NATIVE_ARRAY_SPLICES = True

_ARRAY_SPLICE_RE = re.compile(rf"(?<![\w$.]){re.escape(state.AS3_HELPER)}\.arraySplice\(")

def convert_native_array_splices(span: str) -> str:
    if not NATIVE_ARRAY_SPLICES:
        return span
    arrays = set((load_element_types() or {}).get("arrays") or ())
    text, protected = protect_noncode(span)
    arrays |= set(re.findall(r"\bvar\s+([\w$]+)\s*:\s*(?:flash\.)?(?:Array|Vector)<", text))
    out: list[str] = []
    i = 0
    for match in re.finditer(r"\bfunction\s+[A-Za-z_]\w*\s*\(", text):
        if match.start() < i:
            continue
        close_paren = find_matching_right(text, text.find("(", match.start()))
        body_open = text.find("{", close_paren) if close_paren >= 0 else -1
        body_close = find_matching_right(text, body_open) if body_open >= 0 else -1
        if body_close < 0 or ";" in text[close_paren:body_open]:
            continue
        head = text[match.start():body_open]
        body = text[body_open:body_close]
        sites: list[tuple[int, int, str]] = []
        for call in _ARRAY_SPLICE_RE.finditer(body):
            end = find_matching_right(body, call.end() - 1)
            args = split_top_level_commas(body[call.end():end]) if end >= 0 else []
            if len(args) != 3:
                continue
            receiver = args[0].strip()
            if not re.fullmatch(r"(?:[A-Za-z_][\w$]*\.)*[A-Za-z_][\w$]*", receiver):
                continue
            if re.fullmatch(r"_loc\d+_|param\d+", receiver):
                typed = re.search(rf"(?<![\w$]){receiver}\s*:\s*(?:flash\.)?(?:Array|Vector)<", head + body)
            else:
                typed = receiver.rsplit(".", 1)[-1] in arrays
            if typed:
                sites.append((call.start(), end, f"{receiver}.splice({args[1].strip()},{args[2].strip()})"))
        for start, end, replacement in sorted(sites, reverse=True):
            body = body[:start] + replacement + body[end + 1:]
        out.append(text[i:body_open] + body)
        i = body_close
    out.append(text[i:])
    return restore_noncode("".join(out), protected)

def _known_ring_vector_key(key: str) -> bool:
    if "var_10867[param1]" not in key or re.search(r"%\s*128\s*$", key) is None:
        return False
    remaining = key
    for token in (
        f"{state.AS3_HELPER}.toUInt", "GameApp.var_13575", "var_10867", "param1", "mOffset1", "mOffset2",
    ):
        remaining = remaining.replace(token, "")
    return re.fullmatch(r"[\s\[\]()+%0-9]*", remaining) is not None

def _restore_known_ring_vector_call(span: str, helper: str) -> tuple[str, bool]:
    needle = f"{state.AS3_HELPER}.{helper}("
    search_end = len(span)
    while True:
        start = span.rfind(needle, 0, search_end)
        if start < 0:
            return span, False
        open_index = start + len(needle) - 1
        close_index = find_matching_right(span, open_index)
        if close_index < 0:
            search_end = start
            continue
        args = split_top_level_commas(span[open_index + 1:close_index])
        if helper == "index" and len(args) == 2 and args[0].strip() == "var_906":
            key = args[1].strip()
            if _known_ring_vector_key(key):
                return span[:start] + f"var_906[{key}]" + span[close_index + 1:], True
        elif helper == "setIndex" and len(args) == 3 and args[0].strip() == "var_906":
            key, value = args[1].strip(), args[2].strip()
            if _known_ring_vector_key(key) and value == "param2":
                return span[:start] + f"var_906[{key}] = param2" + span[close_index + 1:], True
        search_end = start

def restore_known_ring_vector_accesses(span: str) -> str:
    declaration = re.search(
        r"\bclass\s+(?:class|Class)_(129|130|131|132|133)\s+extends\s+(?:class|Class)_128\b",
        span,
    )
    if declaration is None:
        return span
    span = span.replace(f"{state.AS3_HELPER}.index(var_10867, param1)", "var_10867[param1]")
    for helper in ("setIndex", "index"):
        while True:
            span, changed = _restore_known_ring_vector_call(span, helper)
            if not changed:
                break
    return span
