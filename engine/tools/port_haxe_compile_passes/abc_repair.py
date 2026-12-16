from __future__ import annotations

from collections import Counter
import copy
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import struct
import zlib

from . import state
from .staging import load_original_comparison, load_port_haxe_aliases

COMPILED_ONLY_ALIASES = {"LegacyXml", "LegacyParser", "LegacyPrinter", "LegacyXmlParserException"}

METHOD_KEY_RE = re.compile(r"^(?P<class>.+?)/(?:(?P<init>iinit|cinit)|(?P<side>[is])/(?P<kind>method|getter|setter) (?P<name>.+))$")

SCRIPT_KEY_RE = re.compile(r"^script (?P<class>.+?)/(?:init|function|method|getter|setter)")

PORT_SURFACE_PREFIXES = ("bh.mods.", "bh.platform.", "port.runtime.", "flash.")

HAXE_SURFACE_PREFIXES = ("haxe.", "flash.Boot", "package_")

HAXE_ROOT_SURFACE = {
    "ArgumentError",
    "Date",
    "Dynamic",
    "Error",
    "JSON",
    "Reflect",
    "RegExp",
    "Std",
    "StringBuf",
    "StringTools",
    "_UInt.UInt_Impl_",
    "_Vector.Vector_Impl_",
    "_XMLList.XMLList_Impl_",
}

PACKAGE_LOCAL_QNAME_CASE_FIXES = {
    "package_1.Class_253": "package_1.class_253",
    "package_1.Class_254": "package_1.class_254",
    "package_2.Class_263": "package_2.class_263",
    "package_2.Class_264": "package_2.class_264",
    "package_3.Class_636": "package_3.class_636",
}

STRING_DEFAULT_SIGNATURE_REPAIRS = {
    "ANE_DnaManager/s/method ReportNewsAction": "string:'{}'",
    "ANE_DnaManager/s/method ReportNewsImpression": "string:'{}'",
    "ANE_DnaManager/s/method SendProgressionEvent": "string:'{}'",
    "ANE_DnaManager/s/method SendStartContextEvent": "string:'{}'",
    "ANE_DnaManager/s/method SendStopContextEvent": "string:'{}'",
    "SoundEngineExtension/s/method RegisterGameObj": "string:''",
}

def string_default_signature_replacements(original: dict[str, dict],
                                          compiled: dict[str, dict]) -> dict[str, dict]:
    replacements: dict[str, dict] = {}
    for key, default in STRING_DEFAULT_SIGNATURE_REPAIRS.items():
        orig = original.get(key)
        comp = compiled.get(key)
        if orig is None or comp is None:
            raise ValueError(f"{key}: String-default repair target is missing")
        old_sig, new_sig = orig["sig"], comp["sig"]
        if (old_sig["params"] != new_sig["params"]
                or old_sig["ret"] != new_sig["ret"]
                or old_sig["flags"] != new_sig["flags"]
                or old_sig["optional"] != [default]
                or new_sig["optional"] != ["undefined"]):
            raise ValueError(f"{key}: String-default signature is not the audited shape")
        last_local = len(old_sig["params"])
        literal = default.removeprefix("string:")
        expected = [
            f"getlocal {last_local}", "pushnull", "ifne L6", f"pushstring {literal}",
            "coerce pkg:::String", f"setlocal {last_local}",
        ]
        if comp.get("exceptions") or (comp.get("code") or [])[:6] != expected:
            raise ValueError(f"{key}: String-default body prologue is not the audited shape")
        replacements[key] = copy.deepcopy(old_sig)
    return replacements

def restorable_signature_keys(compare_methods, original: dict[str, dict],
                              compiled: dict[str, dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for key, orig in original.items():
        comp = compiled.get(key)
        if comp is None or orig["sig"] == comp["sig"]:
            continue
        repaired_package_classes = set(PACKAGE_LOCAL_QNAME_CASE_FIXES.values())
        if (residual_category("signature", key) != "original game signature deltas"
                and method_key_class(key) not in repaired_package_classes):
            continue
        if len(orig["sig"]["params"]) != len(comp["sig"]["params"]):
            continue
        if orig["sig"]["flags"] != comp["sig"]["flags"]:
            continue
        erased = {"pkg:::Object", "pkg:::Function", "pkg:haxe::IMap"}
        if any(old != new and not (old in erased and new == "*")
               for old, new in zip(orig["sig"]["params"], comp["sig"]["params"])):
            continue
        old_ret, new_ret = orig["sig"]["ret"], comp["sig"]["ret"]
        if old_ret != new_ret:
            erased_return = old_ret in erased and new_ret == "*"
            untyped_void = (old_ret == "*" and new_ret == "pkg:::void"
                            and "returnvalue" not in (comp["code"] or []))
            if not (erased_return or untyped_void):
                continue
        old_optional, new_optional = orig["sig"]["optional"], comp["sig"]["optional"]
        if len(old_optional) != len(new_optional):
            continue

        def numeric(value: str) -> Decimal | None:
            kind, separator, literal = value.partition(":")
            if not separator or kind not in {"int", "uint", "double"}:
                return None
            try:
                return Decimal(literal)
            except InvalidOperation:
                return None

        if any(old != new and (numeric(old) is None or numeric(old) != numeric(new))
               for old, new in zip(old_optional, new_optional)):
            continue
        out[key] = copy.deepcopy(orig["sig"])
    return out

def _encode_u30(value: int) -> bytes:
    if value < 0 or value > 0x3FFFFFFF:
        raise ValueError(f"u30 out of range: {value}")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)

def _encode_u32(value: int) -> bytes:
    if value < 0 or value > 0xFFFFFFFF:
        raise ValueError(f"u32 out of range: {value}")
    out = bytearray()
    for _ in range(5):
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)
    return bytes(out)

def _ensure_optional_numeric_constants(data: bytes, signatures: list[dict], compare_methods) -> bytes:
    abc = compare_methods.Abc(data)
    wanted_ints: list[int] = []
    wanted_uints: list[int] = []
    wanted_doubles: list[float] = []
    for signature in signatures:
        for value in signature["optional"]:
            kind, separator, literal = value.partition(":")
            if not separator:
                continue
            if kind == "int":
                parsed = int(literal)
                if parsed not in abc.ints and parsed not in wanted_ints:
                    wanted_ints.append(parsed)
            elif kind == "uint":
                parsed = int(literal)
                if parsed not in abc.uints and parsed not in wanted_uints:
                    wanted_uints.append(parsed)
            elif kind == "double":
                parsed = float(literal)
                if parsed not in abc.doubles and parsed not in wanted_doubles:
                    wanted_doubles.append(parsed)
    if not (wanted_ints or wanted_uints or wanted_doubles):
        return data

    s = compare_methods.Stream(data)
    prefix = s.bytes(4)
    int_count = s.u30()
    ints = [s.s32() for _ in range(max(int_count - 1, 0))]
    uint_count = s.u30()
    uints = [s.u30() for _ in range(max(uint_count - 1, 0))]
    double_count = s.u30()
    doubles = [s.d64() for _ in range(max(double_count - 1, 0))]
    suffix = data[s.pos:]

    ints.extend(wanted_ints)
    uints.extend(wanted_uints)
    doubles.extend(wanted_doubles)
    rebuilt = bytearray(prefix)
    rebuilt += _encode_u30(len(ints) + 1)
    for value in ints:
        rebuilt += _encode_u32(value & 0xFFFFFFFF)
    rebuilt += _encode_u30(len(uints) + 1)
    for value in uints:
        rebuilt += _encode_u32(value)
    rebuilt += _encode_u30(len(doubles) + 1)
    for value in doubles:
        rebuilt += struct.pack("<d", value)
    rebuilt += suffix
    return bytes(rebuilt)

def _rewrite_abc_string_indices(data: bytes, replacements: dict[int, str], compare_methods) -> bytes:
    if not replacements:
        return data
    s = compare_methods.Stream(data)
    s.u16(), s.u16()
    for reader in (s.s32, s.u30, s.d64):
        for _ in range(max(s.u30() - 1, 0)):
            reader()
    count = s.u30()
    rebuilt = bytearray(data)
    seen: set[int] = set()
    for index in range(1, count):
        length = s.u30()
        start = s.pos
        raw = s.bytes(length)
        if index not in replacements:
            continue
        encoded = replacements[index].encode("utf-8")
        if len(encoded) != length:
            raise ValueError(f"string {index}: QName case repair changes UTF-8 width")
        rebuilt[start:start + length] = encoded
        seen.add(index)
    if seen != set(replacements):
        raise ValueError("QName case repair references a missing string-pool entry")
    return bytes(rebuilt)

def repair_package_local_qname_case_blocks(original_blocks: list[bytes], compiled_blocks: list[bytes],
                                            compare_methods,
                                            fixes: dict[str, str] | None = None) -> tuple[list[bytes], int]:
    fixes = fixes or PACKAGE_LOCAL_QNAME_CASE_FIXES
    original_names = [
        abc.class_name(index)
        for data in original_blocks
        for abc in [compare_methods.Abc(data)]
        for index in range(len(abc.instances))
    ]
    for old, new in fixes.items():
        if original_names.count(new) != 1 or old in original_names:
            raise ValueError(f"original ABC does not uniquely prove QName repair {old} -> {new}")

    by_block: dict[int, dict[int, str]] = {}
    found: set[str] = set()
    for block_index, data in enumerate(compiled_blocks):
        abc = compare_methods.Abc(data)
        class_names = [abc.class_name(index) for index in range(len(abc.instances))]
        for old, new in fixes.items():
            matches = [index for index, name in enumerate(class_names) if name == old]
            if not matches:
                continue
            if len(matches) != 1 or old in found or new in class_names:
                raise ValueError(f"compiled ABC does not uniquely identify QName repair {old} -> {new}")
            class_index = matches[0]
            multiname_index = abc.instances[class_index]["name"]
            multiname = abc.multinames[multiname_index]
            if len(multiname) != 3 or multiname[0] not in (0x07, 0x0D):
                raise ValueError(f"{old}: class name is not a QName")
            string_index = multiname[2]
            old_local, new_local = old.rsplit(".", 1)[-1], new.rsplit(".", 1)[-1]
            if (abc.string(string_index) != old_local or abc.strings.count(old_local) != 1
                    or len(old_local.encode("ascii")) != len(new_local.encode("ascii"))):
                raise ValueError(f"{old}: local-name pool entry is not a unique equal-width ASCII spelling")
            name_uses = [
                index for index, item in enumerate(abc.multinames)
                if item and ((item[0] in (0x07, 0x0D) and item[2] == string_index)
                             or (item[0] in (0x0F, 0x10, 0x09, 0x0E) and item[1] == string_index))
            ]
            if name_uses != [multiname_index]:
                raise ValueError(f"{old}: local-name pool entry has other multiname uses")
            for method in abc.methods:
                if method["body"] is None:
                    continue
                if any(op in {"pushstring", "debugfile"} and args and args[0] == string_index
                       for _offset, op, args in abc.decode(method["body"]["code"])):
                    raise ValueError(f"{old}: local-name pool entry is also used as a string literal")
            by_block.setdefault(block_index, {})[string_index] = new_local
            found.add(old)
    if found != set(fixes):
        missing = sorted(set(fixes) - found)
        raise ValueError(f"compiled ABC is missing package-local QName repairs: {missing}")

    repaired = list(compiled_blocks)
    for block_index, replacements in by_block.items():
        repaired[block_index] = _rewrite_abc_string_indices(
            repaired[block_index], replacements, compare_methods
        )
        compare_methods.Abc(repaired[block_index])
    return repaired, len(found)

def _read_abc_trait_layout(stream) -> dict:
    start = stream.pos
    name = stream.u30()
    kind_attrs = stream.u8()
    kind, attrs = kind_attrs & 0x0F, kind_attrs & 0xF0
    record = {"start": start, "name": name, "kind": kind, "attrs": attrs}
    if kind in (0, 6):
        record.update(slot=stream.u30(), type=stream.u30(), vindex=stream.u30())
        record["vkind"] = stream.u8() if record["vindex"] else 0
    elif kind in (1, 2, 3):
        record.update(disp=stream.u30(), method=stream.u30())
    elif kind == 4:
        record.update(slot=stream.u30(), cls=stream.u30())
    elif kind == 5:
        record.update(slot=stream.u30(), function=stream.u30())
    else:
        raise ValueError(f"unsupported trait kind {kind}")
    if attrs & 0x40:
        record["metadata"] = [stream.u30() for _ in range(stream.u30())]
    else:
        record["metadata"] = []
    record["end"] = stream.pos
    return record

def _abc_trait_body_layout(data: bytes, compare_methods) -> tuple[list[list[dict]], dict[int, dict]]:
    instance_traits, _class_traits, bodies = _abc_layout(data, compare_methods)
    return instance_traits, bodies

def _abc_layout(data: bytes, compare_methods) -> tuple[list[list[dict]], list[list[dict]], dict[int, dict]]:
    _count_pos, method_end, _records = _method_info_region(data, compare_methods)
    s = compare_methods.Stream(data)
    s.pos = method_end
    for _ in range(s.u30()):
        s.u30()
        count = s.u30()
        for _ in range(count):
            s.u30()
        for _ in range(count):
            s.u30()
    class_count = s.u30()
    instance_traits: list[list[dict]] = []
    for _ in range(class_count):
        s.u30(), s.u30()
        flags = s.u8()
        if flags & 0x08:
            s.u30()
        for _ in range(s.u30()):
            s.u30()
        s.u30()
        instance_traits.append([_read_abc_trait_layout(s) for _ in range(s.u30())])
    class_traits: list[list[dict]] = []
    for _ in range(class_count):
        s.u30()
        class_traits.append([_read_abc_trait_layout(s) for _ in range(s.u30())])
    for _ in range(s.u30()):
        s.u30()
        for _ in range(s.u30()):
            _read_abc_trait_layout(s)
    bodies: dict[int, dict] = {}
    for _ in range(s.u30()):
        method = s.u30()
        header_start = s.pos
        s.u30(), s.u30(), s.u30(), s.u30()
        code_length_start = s.pos
        code_length = s.u30()
        code_start = s.pos
        s.bytes(code_length)
        code_end = s.pos
        exception_count = s.u30()
        for _ in range(exception_count):
            s.u30(), s.u30(), s.u30(), s.u30(), s.u30()
        for _ in range(s.u30()):
            _read_abc_trait_layout(s)
        if method in bodies:
            raise ValueError(f"method {method} has duplicate bodies")
        bodies[method] = {
            "header_start": header_start,
            "code_length_start": code_length_start,
            "code_start": code_start,
            "code_end": code_end,
            "exception_count": exception_count,
        }
    if s.pos != len(data):
        raise ValueError("ABC layout scan did not consume the complete block")
    return instance_traits, class_traits, bodies

def _encode_enum_const_trait(trait: dict) -> bytes:
    return b"".join((
        _encode_u30(trait["name"]), bytes([0x06]), _encode_u30(trait["slot"]),
        _encode_u30(trait["type"]), _encode_u30(0x0B), bytes([0x0B]),
    ))

def _local_instruction_index(op: str, args: list[int]) -> int | None:
    if op == "getlocal" or op == "setlocal":
        return args[0] if len(args) == 1 else None
    match = re.fullmatch(r"(?:get|set)local([0-3])", op)
    return int(match.group(1)) if match else None

def repair_string_default_signature_blocks(
        original_blocks: list[bytes], compiled_blocks: list[bytes], compare_methods,
        original_aliases: dict[str, str] | None = None,
        compiled_aliases: dict[str, str] | None = None) -> tuple[list[bytes], int]:
    original = compare_methods.collect(original_blocks, ns_aliases=original_aliases)
    compiled = compare_methods.collect(compiled_blocks, compiled_aliases, compiled_aliases)
    compiled = align_port_haxe_methods(original, compiled)
    replacements = string_default_signature_replacements(original, compiled)

    raw_locations = _method_locations(
        compare_methods, compiled_blocks, compiled_aliases or {}, compiled_aliases or {}
    )
    locations = align_port_haxe_methods(original, raw_locations)
    body_edits: dict[int, list[tuple[int, int, bytes]]] = {}
    signature_edits: dict[int, dict[int, dict]] = {}
    for key, signature in replacements.items():
        block_index, method = locations[key]
        abc = compare_methods.Abc(compiled_blocks[block_index], compiled_aliases)
        _traits, bodies = _abc_trait_body_layout(compiled_blocks[block_index], compare_methods)
        body = abc.methods[method]["body"]
        layout = bodies.get(method)
        if body is None or layout is None or body["exceptions"] or layout["exception_count"]:
            raise ValueError(f"{key}: String-default method body is absent or has exceptions")
        decoded = abc.decode(body["code"])
        if len(decoded) < 7:
            raise ValueError(f"{key}: String-default body is truncated")
        last_local = len(signature["params"])
        expected_default = STRING_DEFAULT_SIGNATURE_REPAIRS[key]
        expected_literal = expected_default.removeprefix("string:")[1:-1]
        first_ops = [op for _offset, op, _args in decoded[:6]]
        remove_end = decoded[6][0]
        if (decoded[0][0] != 0
                or first_ops[1:5] != ["pushnull", "ifne", "pushstring", "coerce"]
                or _local_instruction_index(decoded[0][1], decoded[0][2]) != last_local
                or _local_instruction_index(decoded[5][1], decoded[5][2]) != last_local
                or decoded[2][2] != [remove_end]
                or abc.constant(decoded[3][2][0], 0x01) != f"string:{expected_literal!r}"
                or abc.mn(decoded[4][2][0], compiled_aliases) != "pkg:::String"):
            raise ValueError(f"{key}: raw String-default prologue is not the audited shape")
        for index, (_offset, op, args) in enumerate(decoded):
            if index == 2:
                continue
            if (op == "jump" or op.startswith("if")) and args and args[0] < remove_end:
                raise ValueError(f"{key}: branch enters the String-default prologue")
            if op == "lookupswitch" and any(target < remove_end for target in args):
                raise ValueError(f"{key}: switch enters the String-default prologue")
        new_code = body["code"][remove_end:]
        body_edits.setdefault(block_index, []).append((
            layout["code_length_start"], layout["code_end"], _encode_u30(len(new_code)) + new_code,
        ))
        signature_edits.setdefault(block_index, {})[method] = signature

    repaired = list(compiled_blocks)
    for block_index, edits in body_edits.items():
        previous_start = len(repaired[block_index]) + 1
        rebuilt = bytearray(repaired[block_index])
        for start, end, replacement in sorted(edits, reverse=True):
            if end > previous_start or start >= end:
                raise ValueError("String-default repair has overlapping or invalid ABC edits")
            rebuilt[start:end] = replacement
            previous_start = start
        repaired[block_index] = _rewrite_abc_signatures(
            bytes(rebuilt), signature_edits[block_index], compare_methods,
            compiled_aliases or {}, compiled_aliases or {},
        )

    verified = compare_methods.collect(repaired, compiled_aliases, compiled_aliases)
    verified = align_port_haxe_methods(original, verified)
    for key, signature in replacements.items():
        method = verified.get(key)
        if method is None or method["sig"] != signature:
            raise ValueError(f"{key}: repaired String-default signature failed validation")
        expected_prefix = compiled[key]["code"][:6]
        if (method["code"] or [])[:6] == expected_prefix:
            raise ValueError(f"{key}: repaired String-default prologue remains")
    return repaired, len(replacements)

def repair_enum_instance_trait_blocks(original_blocks: list[bytes], compiled_blocks: list[bytes],
                                      compare_methods, original_aliases: dict[str, str] | None = None,
                                      compiled_aliases: dict[str, str] | None = None,
                                      expected_count: int = 28) -> tuple[list[bytes], int]:
    targets: set[str] = set()
    for data in original_blocks:
        abc = compare_methods.Abc(data, original_aliases)
        layouts, _bodies = _abc_trait_body_layout(data, compare_methods)
        for class_index, instance in enumerate(abc.instances):
            enum_indices = [
                index for index, trait in enumerate(instance["traits"])
                if abc.mn(trait["name"], original_aliases) == "pkg:::__enum__"
            ]
            if not enum_indices:
                continue
            if len(enum_indices) != 1:
                raise ValueError(f"{abc.class_name(class_index)}: duplicate original __enum__ traits")
            trait_index = enum_indices[0]
            trait = instance["traits"][trait_index]
            raw = layouts[class_index][trait_index]
            if (trait["kind"] != 6 or raw["kind"] != 6 or raw["attrs"] != 0 or trait["slot"] != 0
                    or abc.mn(trait["type"], original_aliases) != "pkg:::Boolean"
                    or trait["value"] != (0x0B, 0x0B)):
                raise ValueError(f"{abc.class_name(class_index)}: original __enum__ is not const Boolean true")
            name = abc.class_name(class_index)
            if name in targets:
                raise ValueError(f"duplicate original enum class {name}")
            targets.add(name)
    if len(targets) != expected_count:
        raise ValueError(f"expected {expected_count} original enum instance traits, found {len(targets)}")

    edits_by_block: dict[int, list[tuple[int, int, bytes]]] = {}
    found: set[str] = set()
    for block_index, data in enumerate(compiled_blocks):
        abc = compare_methods.Abc(data, compiled_aliases)
        layouts, bodies = _abc_trait_body_layout(data, compare_methods)
        iinit_owners: dict[int, int] = {}
        for instance in abc.instances:
            iinit_owners[instance["iinit"]] = iinit_owners.get(instance["iinit"], 0) + 1
        for class_index, instance in enumerate(abc.instances):
            raw_name = abc.class_name(class_index)
            name = (compiled_aliases or {}).get(raw_name, raw_name)
            if name not in targets:
                continue
            if name in found:
                raise ValueError(f"duplicate compiled enum class {name}")
            enum_indices = [
                index for index, trait in enumerate(instance["traits"])
                if abc.mn(trait["name"], compiled_aliases) == "pkg:::__enum__"
            ]
            if len(enum_indices) != 1:
                raise ValueError(f"{name}: compiled enum class does not have one __enum__ trait")
            trait_index = enum_indices[0]
            trait = instance["traits"][trait_index]
            raw = layouts[class_index][trait_index]
            if (trait["kind"] != 0 or raw["kind"] != 0 or raw["attrs"] != 0 or trait["slot"] != 0
                    or abc.mn(trait["type"], compiled_aliases) != "pkg:::Boolean"
                    or trait["value"] != (0, 0)):
                raise ValueError(f"{name}: compiled __enum__ is not the expected empty Boolean slot")
            method = instance["iinit"]
            if iinit_owners.get(method) != 1 or method not in bodies:
                raise ValueError(f"{name}: enum initializer is missing or shared")
            body = abc.methods[method]["body"]
            if body is None or body["exceptions"] or bodies[method]["exception_count"]:
                raise ValueError(f"{name}: enum initializer has exceptions")
            decoded = abc.decode(body["code"])
            expected_ops = ["getlocal0", "pushscope", "findproperty", "pushtrue", "initproperty"]
            if ([op for _offset, op, _args in decoded[:5]] != expected_ops
                    or len(decoded) < 6
                    or decoded[2][2] != [trait["name"]]
                    or decoded[4][2] != [trait["name"]]
                    or any(
                    op == "lookupswitch" or op == "jump" or op.startswith("if")
                    for _offset, op, _args in decoded)):
                raise ValueError(f"{name}: enum initializer write is not the exact branchless Haxe prefix")
            code = body["code"]
            remove_start, remove_end = decoded[2][0], decoded[5][0]
            if remove_start != 2 or not (remove_start < remove_end <= len(code)):
                raise ValueError(f"{name}: enum initializer code is truncated")
            new_code = code[:remove_start] + code[remove_end:]
            layout = bodies[method]
            edits_by_block.setdefault(block_index, []).extend((
                (raw["start"], raw["end"], _encode_enum_const_trait(raw)),
                (layout["code_length_start"], layout["code_end"], _encode_u30(len(new_code)) + new_code),
            ))
            found.add(name)
    if found != targets:
        raise ValueError(f"compiled ABC is missing enum trait repairs: {sorted(targets - found)}")

    repaired = list(compiled_blocks)
    for block_index, edits in edits_by_block.items():
        previous_start = len(repaired[block_index]) + 1
        rebuilt = bytearray(repaired[block_index])
        for start, end, replacement in sorted(edits, reverse=True):
            if end > previous_start or start >= end:
                raise ValueError("enum trait repair has overlapping or invalid ABC edits")
            rebuilt[start:end] = replacement
            previous_start = start
        repaired[block_index] = bytes(rebuilt)
        compare_methods.Abc(repaired[block_index], compiled_aliases)

    verified: set[str] = set()
    for data in repaired:
        abc = compare_methods.Abc(data, compiled_aliases)
        for class_index, instance in enumerate(abc.instances):
            raw_name = abc.class_name(class_index)
            name = (compiled_aliases or {}).get(raw_name, raw_name)
            if name not in targets:
                continue
            traits = [trait for trait in instance["traits"]
                      if abc.mn(trait["name"], compiled_aliases) == "pkg:::__enum__"]
            if (len(traits) != 1 or traits[0]["kind"] != 6 or traits[0]["value"] != (0x0B, 0x0B)
                    or abc.mn(traits[0]["type"], compiled_aliases) != "pkg:::Boolean"):
                raise ValueError(f"{name}: repaired enum trait failed post-validation")
            if any(abc.mn(args[0], compiled_aliases) == "pkg:::__enum__"
                   for _offset, op, args in abc.decode(abc.methods[instance["iinit"]]["body"]["code"])
                   if op in {"findproperty", "findpropstrict", "initproperty", "setproperty"} and args):
                raise ValueError(f"{name}: repaired initializer still writes __enum__")
            verified.add(name)
    if verified != targets:
        raise ValueError("enum trait repair post-validation missed a target class")
    return repaired, len(verified)

ENUM_VALUE_OPS = ["getlex", "findpropstrict", "pushstring", None, "pushnull", "coerce", "constructprop", "initproperty"]

ENUM_INDEX_OPS = {"pushbyte", "pushshort", "pushint"}

def _branch_targets(decoded: list[tuple[int, str, list]]) -> set[int]:
    targets: set[int] = set()
    for _offset, op, args in decoded:
        if op == "lookupswitch":
            targets.update(args)
        elif op == "jump" or op.startswith("if"):
            targets.add(args[0])
    return targets

def repair_enum_script_init_blocks(original_blocks: list[bytes], compiled_blocks: list[bytes],
                                   compare_methods, original_aliases: dict[str, str] | None = None,
                                   compiled_aliases: dict[str, str] | None = None,
                                   expected_count: int = 28) -> tuple[list[bytes], int]:
    targets: set[str] = set()
    for data in original_blocks:
        abc = compare_methods.Abc(data, original_aliases)
        for class_index, cls in enumerate(abc.classes):
            traits = [trait for trait in cls["traits"]
                      if abc.mn(trait["name"], original_aliases) == "pkg:::__isenum"]
            if not traits:
                continue
            trait = traits[0]
            if (len(traits) != 1 or trait["kind"] != 6 or trait["value"] != (0x0B, 0x0B)
                    or abc.mn(trait["type"], original_aliases) != "pkg:::Boolean"):
                raise ValueError(f"{abc.class_name(class_index)}: original __isenum is not const Boolean true")
            targets.add(abc.class_name(class_index))
    if len(targets) != expected_count:
        raise ValueError(f"expected {expected_count} original enum classes, found {len(targets)}")

    edits_by_block: dict[int, list[tuple[int, int, bytes]]] = {}
    found: set[str] = set()
    for block_index, data in enumerate(compiled_blocks):
        abc = compare_methods.Abc(data, compiled_aliases)
        _instance_layouts, class_layouts, bodies = _abc_layout(data, compare_methods)
        decoded_bodies = {
            method: abc.decode(info["body"]["code"])
            for method, info in enumerate(abc.methods) if info["body"] is not None
        }
        script_inits = {script["init"] for script in abc.scripts}
        for class_index, cls in enumerate(abc.classes):
            raw_name = abc.class_name(class_index)
            name = (compiled_aliases or {}).get(raw_name, raw_name)
            if name not in targets:
                continue
            if name in found:
                raise ValueError(f"duplicate compiled enum class {name}")
            class_mn = abc.instances[class_index]["name"]
            by_name: dict[str, list[int]] = {}
            for trait_index, trait in enumerate(cls["traits"]):
                by_name.setdefault(abc.mn(trait["name"], compiled_aliases), []).append(trait_index)
            isenum = by_name.get("pkg:::__isenum", [])
            guard = by_name.get("pkg:::init__", [])
            if len(isenum) != 1 or len(guard) != 1:
                raise ValueError(f"{name}: compiled enum lacks one __isenum and one init__ trait")
            isenum_trait = cls["traits"][isenum[0]]
            isenum_raw = class_layouts[class_index][isenum[0]]
            guard_name = cls["traits"][guard[0]]["name"]
            if (isenum_trait["kind"] != 0 or isenum_raw["attrs"] != 0 or isenum_raw["metadata"]
                    or isenum_trait["value"] != (0, 0)
                    or abc.mn(isenum_trait["type"], compiled_aliases) != "pkg:::Boolean"):
                raise ValueError(f"{name}: compiled __isenum is not the expected empty Boolean slot")
            value_names = {
                trait["name"] for trait in cls["traits"]
                if trait["kind"] == 0 and trait["type"] == class_mn
            }

            def is_class(op_args: list) -> bool:
                return bool(op_args) and op_args[0] == class_mn

            writes = []
            for method, decoded in decoded_bodies.items():
                for index in range(len(decoded) - 2):
                    (_o0, op0, a0), (_o1, op1, _a1), (_o2, op2, a2) = decoded[index:index + 3]
                    if (op0 == "getlex" and is_class(a0) and op1 == "pushtrue" and op2 == "initproperty"
                            and a2 == [isenum_trait["name"]]):
                        writes.append((method, index))
            if len(writes) != 1 or writes[0][0] not in script_inits:
                raise ValueError(f"{name}: no single __isenum write in a script initializer")
            script_method, write_index = writes[0]
            script_decoded = decoded_bodies[script_method]
            script_body = abc.methods[script_method]["body"]
            if _branch_targets(script_decoded) or script_body["exceptions"]:
                raise ValueError(f"{name}: script initializer is not straight-line")

            guards = []
            for method, decoded in decoded_bodies.items():
                for index in range(len(decoded) - 6):
                    ops = decoded[index:index + 6]
                    if ([op for _o, op, _a in ops]
                            == ["getlex", "getproperty", "iftrue", "getlex", "pushtrue", "initproperty"]
                            and is_class(ops[0][2]) and is_class(ops[3][2])
                            and ops[1][2] == [guard_name] and ops[5][2] == [guard_name]):
                        guards.append((method, index))
            if len(guards) != 1:
                raise ValueError(f"{name}: no single init__ guard")
            boot_method, guard_index = guards[0]
            boot_decoded = decoded_bodies[boot_method]
            boot_code = abc.methods[boot_method]["body"]["code"]
            end = boot_decoded[guard_index + 2][2][0]
            start_index = guard_index + 6
            if start_index >= len(boot_decoded):
                raise ValueError(f"{name}: init__ guard has no block")
            block_start = boot_decoded[start_index][0]
            end_index = next((i for i, item in enumerate(boot_decoded) if item[0] == end), None)
            if end_index is None or end_index <= start_index or (end_index - start_index) % 8:
                raise ValueError(f"{name}: init__ guard does not end on an instruction after its block")
            stored = []
            for unit in range(start_index, end_index, 8):
                ops = boot_decoded[unit:unit + 8]
                names = [op for _o, op, _a in ops]
                if (any(expected is not None and actual != expected
                        for expected, actual in zip(ENUM_VALUE_OPS, names))
                        or names[3] not in ENUM_INDEX_OPS
                        or not is_class(ops[0][2]) or not is_class(ops[1][2]) or ops[6][2] != [class_mn, 3]
                        or abc.mn(ops[5][2][0], compiled_aliases) != "pkg:::Array"
                        or ops[7][2][0] not in value_names):
                    raise ValueError(f"{name}: guarded block is not the exact enum construction sequence")
                stored.append(ops[7][2][0])
            if len(set(stored)) != len(stored) or set(stored) != value_names:
                raise ValueError(f"{name}: guarded block does not build every enum value once")
            inside = {offset for offset in _branch_targets(boot_decoded) if block_start <= offset < end}
            boot_exceptions = abc.methods[boot_method]["body"]["exceptions"]
            if inside or any(block_start < bound < end for item in boot_exceptions for bound in item[:3]):
                raise ValueError(f"{name}: control flow enters the guarded enum block")
            block = boot_code[block_start:end]

            script_code = script_body["code"]
            write_start = script_decoded[write_index][0]
            write_end = (script_decoded[write_index + 3][0] if write_index + 3 < len(script_decoded)
                         else len(script_code))
            new_code = script_code[:write_start] + block + script_code[write_end:]
            layout = bodies[script_method]
            header = b"".join(_encode_u30(value) for value in (
                script_body["max_stack"] + 3, script_body["locals"],
                script_body["init_scope"], script_body["max_scope"],
            ))
            boot_layout = bodies[boot_method]
            edits_by_block.setdefault(block_index, []).extend((
                (isenum_raw["start"], isenum_raw["end"], _encode_enum_const_trait(isenum_raw)),
                (layout["header_start"], layout["code_end"], header + _encode_u30(len(new_code)) + new_code),
                (boot_layout["code_start"] + block_start, boot_layout["code_start"] + end,
                 b"\x02" * (end - block_start)),
            ))
            found.add(name)
    if found != targets:
        raise ValueError(f"compiled ABC is missing enum script repairs: {sorted(targets - found)}")

    repaired = list(compiled_blocks)
    for block_index, edits in edits_by_block.items():
        previous_start = len(repaired[block_index]) + 1
        rebuilt = bytearray(repaired[block_index])
        for start, end, replacement in sorted(edits, reverse=True):
            if end > previous_start or start >= end:
                raise ValueError("enum script repair has overlapping or invalid ABC edits")
            rebuilt[start:end] = replacement
            previous_start = start
        repaired[block_index] = bytes(rebuilt)

    verified: set[str] = set()
    for data in repaired:
        abc = compare_methods.Abc(data, compiled_aliases)
        script_inits = {script["init"] for script in abc.scripts}
        for class_index, cls in enumerate(abc.classes):
            raw_name = abc.class_name(class_index)
            name = (compiled_aliases or {}).get(raw_name, raw_name)
            if name not in targets:
                continue
            traits = [trait for trait in cls["traits"]
                      if abc.mn(trait["name"], compiled_aliases) == "pkg:::__isenum"]
            if len(traits) != 1 or traits[0]["kind"] != 6 or traits[0]["value"] != (0x0B, 0x0B):
                raise ValueError(f"{name}: repaired __isenum trait failed post-validation")
            class_mn = abc.instances[class_index]["name"]
            builders = [
                method for method in script_inits
                if any(op == "constructprop" and args[0] == class_mn
                       for _o, op, args in abc.decode(abc.methods[method]["body"]["code"]))
            ]
            if len(builders) != 1:
                raise ValueError(f"{name}: repaired script initializer does not build the enum values")
            verified.add(name)
    if verified != targets:
        raise ValueError("enum script repair post-validation missed a target class")
    return repaired, len(verified)

def _literal_number(abc, ops: list[tuple[int, str, list]]) -> int | None:
    if not ops or len(ops) > 2 or (len(ops) == 2 and ops[1][1] not in ("convert_i", "convert_u")):
        return None
    _offset, op, args = ops[0]
    if op == "pushbyte":
        value = args[0]
    elif op == "pushshort":
        value = args[0] - (1 << 30) if args[0] & (1 << 29) else args[0]
    elif op == "pushint":
        value = abc.ints[args[0]]
    elif op == "pushuint":
        value = abc.uints[args[0]]
    else:
        return None
    if len(ops) == 2 and ops[1][1] == "convert_u" and value < 0:
        return None
    return value

def repair_native_script_init_blocks(original_blocks: list[bytes], compiled_blocks: list[bytes],
                                     compare_methods, original_aliases: dict[str, str] | None = None,
                                     compiled_aliases: dict[str, str] | None = None,
                                     _add_constants: bool = True,
                                     ) -> tuple[list[bytes], list[str]]:
    original = compare_methods.collect(original_blocks, ns_aliases=original_aliases)
    missing_numbers: dict[int, list[str]] = {}
    original_traits: dict[str, dict[str, dict]] = {}
    for data in original_blocks:
        abc = compare_methods.Abc(data, original_aliases)
        for class_index, cls in enumerate(abc.classes):
            original_traits[abc.class_name(class_index)] = {
                abc.mn(trait["name"], original_aliases).rsplit("::", 1)[-1]: {
                    "kind": trait["kind"],
                    "string": (abc.strings[trait["value"][0]]
                               if trait.get("value") and trait["value"][1] == 0x01 else None),
                    "number": ((trait["value"][1], (abc.ints if trait["value"][1] == 0x03 else abc.uints)
                                [trait["value"][0]])
                               if trait.get("value") and trait["value"][1] in (0x03, 0x04) else None),
                    "bool": ({0x0B: True, 0x0A: False}.get(trait["value"][1])
                             if trait.get("value") else None),
                }
                for trait in cls["traits"]
            }

    u30 = _encode_u30
    candidates: list[tuple[int, str, list[tuple[int, int, bytes]]]] = []
    for block_index, data in enumerate(compiled_blocks):
        abc = compare_methods.Abc(data, compiled_aliases)
        _instance_layouts, class_layouts, bodies = _abc_layout(data, compare_methods)
        object_mn = next((index for index in range(1, len(abc.multinames))
                          if abc.mn(index, compiled_aliases) == "pkg:::Object"), None)
        for script in abc.scripts:
            method = script["init"]
            body = abc.methods[method]["body"]
            if body is None or body["exceptions"]:
                continue
            decoded = abc.decode(body["code"])
            ops = [op for _o, op, _a in decoded]
            if (ops[:9] != ["getlocal0", "pushscope", "getglobalscope", "getlex", "pushscope", "getlex",
                            "newclass", "popscope", "initproperty"]
                    or decoded[3][2] != decoded[5][2] or ops[-1] != "returnvoid"
                    or _branch_targets(decoded) or ops.count("newclass") != 1):
                continue
            class_index = decoded[6][2][0]
            raw_name = abc.class_name(class_index)
            name = (compiled_aliases or {}).get(raw_name, raw_name)
            key = f"script {name}/init"
            want = original.get(key)
            if (want is None or not want["code"]
                    or want["code"][:2] != ["getlocal 0", "pushscope"]
                    or want["code"][2] not in ("getscopeobject 0", "getglobalscope")
                    or name not in original_traits or object_mn is None):
                continue
            base = decoded[3][2][0]
            prologue = b"\xd0\x30\x65\x00"
            if want["code"][2] == "getglobalscope":
                prologue = body["code"][:decoded[8][0]]
            elif base == object_mn:
                prologue += b"\x60" + u30(base) + b"\x2a\x30\x58" + u30(class_index) + b"\x1d"
            else:
                prologue += (b"\x60" + u30(object_mn) + b"\x30\x60" + u30(base) + b"\x2a\x30\x58"
                             + u30(class_index) + b"\x1d\x1d")
            code = body["code"]
            kept = [prologue, code[decoded[8][0]:decoded[9][0]]]
            trait_edits: list[tuple[int, int, bytes]] = []
            by_name = {abc.mn(trait["name"], compiled_aliases).rsplit("::", 1)[-1]: index
                       for index, trait in enumerate(abc.classes[class_index]["traits"])}
            class_mn = abc.instances[class_index]["name"]
            index, ok = 9, True
            while index < len(decoded) - 1:
                end = next((j for j in range(index, len(decoded) - 1) if ops[j] == "initproperty"), None)
                if end is None or ops[index] != "getlex" or decoded[index][2] != [class_mn]:
                    ok = False
                    break
                value_ops = ops[index + 1:end]
                field = abc.mn(decoded[end][2][0], compiled_aliases).rsplit("::", 1)[-1]
                want_trait = original_traits[name].get(field)
                trait_index = by_name.get(field)
                layout = class_layouts[class_index][trait_index] if trait_index is not None else None
                if value_ops in (["pushnull"], ["pushnull", "coerce"]) and want_trait and want_trait["kind"] == 0:
                    pass
                elif (value_ops == ["pushstring"] and want_trait and layout and not layout["metadata"]
                        and want_trait["string"] == abc.strings[decoded[index + 1][2][0]]
                        and want_trait["kind"] in (0, 6) and layout["kind"] == 0 and not layout["vindex"]):
                    trait_edits.append((layout["start"], layout["end"], b"".join((
                        u30(layout["name"]), bytes([want_trait["kind"] | layout["attrs"]]), u30(layout["slot"]),
                        u30(layout["type"]), u30(decoded[index + 1][2][0]), b"\x01",
                    ))))
                elif (value_ops in (["pushtrue"], ["pushfalse"]) and want_trait and layout
                        and not layout["metadata"] and layout["kind"] == 0 and not layout["vindex"]
                        and want_trait["bool"] is (value_ops == ["pushtrue"]) and want_trait["kind"] in (0, 6)):
                    flag = 0x0B if want_trait["bool"] else 0x0A
                    trait_edits.append((layout["start"], layout["end"], b"".join((
                        u30(layout["name"]), bytes([want_trait["kind"] | layout["attrs"]]), u30(layout["slot"]),
                        u30(layout["type"]), u30(flag), bytes([flag]),
                    ))))
                elif (want_trait and want_trait["number"] and layout and not layout["metadata"]
                        and layout["kind"] == 0 and not layout["vindex"]
                        and (number := _literal_number(abc, decoded[index + 1:end])) is not None
                        and number == want_trait["number"][1]):
                    kinds = [want_trait["number"][0]] + ([0x04 if want_trait["number"][0] == 0x03 else 0x03]
                                                        if number >= 0 else [])
                    found = [(vkind, i) for vkind in kinds
                             for pool in [abc.ints if vkind == 0x03 else abc.uints]
                             for i in range(1, len(pool)) if pool[i] == number]
                    if not found:
                        missing_numbers.setdefault(block_index, []).append(
                            f"{'int' if want_trait['number'][0] == 0x03 else 'uint'}:{number}")
                        ok = False
                        index = end + 1
                        continue
                    vkind, vindex = found[0]
                    trait_edits.append((layout["start"], layout["end"], b"".join((
                        u30(layout["name"]), bytes([want_trait["kind"] | layout["attrs"]]), u30(layout["slot"]),
                        u30(layout["type"]), u30(vindex), bytes([vkind]),
                    ))))
                else:
                    kept.append(code[decoded[index][0]:decoded[end + 1][0]])
                index = end + 1
            if not ok:
                continue
            kept.append(b"\x47")
            new_code = b"".join(kept)
            haxe_shaped = want["code"][2] == "getglobalscope"
            if haxe_shaped and new_code == code and not trait_edits:
                continue
            layout = bodies[method]
            header = b"".join(u30(value) for value in (
                body["max_stack"] if haxe_shaped else max(body["max_stack"], 3), body["locals"], body["init_scope"],
                body["max_scope"] if haxe_shaped else max(body["max_scope"], body["init_scope"] + 3),
            ))
            candidates.append((block_index, key, [
                (layout["header_start"], layout["code_end"], header + u30(len(new_code)) + new_code),
                *trait_edits,
            ]))

    if missing_numbers and _add_constants:
        extended = [
            _ensure_optional_numeric_constants(data, [{"optional": missing_numbers[block_index]}], compare_methods)
            if block_index in missing_numbers else data
            for block_index, data in enumerate(compiled_blocks)
        ]
        return repair_native_script_init_blocks(original_blocks, extended, compare_methods, original_aliases,
                                                compiled_aliases, _add_constants=False)

    def apply(accepted: list[tuple[int, str, list[tuple[int, int, bytes]]]]) -> list[bytes]:
        out = list(compiled_blocks)
        by_block: dict[int, list[tuple[int, int, bytes]]] = {}
        for block_index, _key, edits in accepted:
            by_block.setdefault(block_index, []).extend(edits)
        for block_index, edits in by_block.items():
            rebuilt = bytearray(out[block_index])
            previous_start = len(rebuilt) + 1
            for start, end, replacement in sorted(edits, reverse=True):
                if end > previous_start or start >= end:
                    raise ValueError("native script repair has overlapping or invalid ABC edits")
                rebuilt[start:end] = replacement
                previous_start = start
            out[block_index] = bytes(rebuilt)
        return out

    trial = align_port_haxe_methods(
        original, compare_methods.collect(apply(candidates), compiled_aliases, compiled_aliases))
    accepted = [item for item in candidates if trial.get(item[1], {}).get("code") == original[item[1]]["code"]]
    repaired = apply(accepted)
    for data in repaired:
        compare_methods.Abc(data, compiled_aliases)
    return repaired, sorted(key for _b, key, _e in accepted)

def _method_info_region(data: bytes, compare_methods) -> tuple[int, int, list[dict]]:
    s = compare_methods.Stream(data)
    s.u16(), s.u16()
    for reader in (s.s32, s.u30, s.d64):
        for _ in range(max(s.u30() - 1, 0)):
            reader()
    for _ in range(max(s.u30() - 1, 0)):
        s.bytes(s.u30())
    for _ in range(max(s.u30() - 1, 0)):
        s.u8(), s.u30()
    for _ in range(max(s.u30() - 1, 0)):
        for _ in range(s.u30()):
            s.u30()
    for _ in range(max(s.u30() - 1, 0)):
        kind = s.u8()
        if kind in (0x07, 0x0D):
            s.u30(), s.u30()
        elif kind in (0x0F, 0x10):
            s.u30()
        elif kind in (0x11, 0x12):
            pass
        elif kind in (0x09, 0x0E):
            s.u30(), s.u30()
        elif kind in (0x1B, 0x1C):
            s.u30()
        elif kind == 0x1D:
            s.u30()
            for _ in range(s.u30()):
                s.u30()
        else:
            raise ValueError(f"unsupported multiname kind 0x{kind:02x}")

    count_pos = s.pos
    count = s.u30()
    records = []
    for _ in range(count):
        param_count = s.u30()
        ret = s.u30()
        params = [s.u30() for _ in range(param_count)]
        name = s.u30()
        flags = s.u8()
        optional = [(s.u30(), s.u8()) for _ in range(s.u30())] if flags & 0x08 else []
        param_names = [s.u30() for _ in range(param_count)] if flags & 0x80 else []
        records.append({
            "ret": ret, "params": params, "name": name, "flags": flags,
            "optional": optional, "param_names": param_names,
        })
    return count_pos, s.pos, records

def _method_locations(compare_methods, blocks: list[bytes], aliases: dict[str, str],
                      ns_aliases: dict[str, str]) -> dict[str, tuple[int, int]]:
    locations: dict[str, tuple[int, int]] = {}
    for block_index, data in enumerate(blocks):
        abc = compare_methods.Abc(data, ns_aliases)
        pending = list(compare_methods.method_keys(abc, aliases).items())
        while pending:
            key, method = pending.pop()
            while key in locations:
                key += "+"
            locations[key] = (block_index, method)
            norm = compare_methods.normalize(abc, method, aliases)
            pending.extend((f"{key}/fn{n}", child) for n, child in enumerate(norm["closures"]))
    return locations

def _constant_indices(abc) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {
        "undefined": (0, 0x00), "false": (0, 0x0A), "true": (0, 0x0B), "null": (0, 0x0C),
    }
    for kind, values in ((0x03, abc.ints), (0x04, abc.uints), (0x06, abc.doubles), (0x01, abc.strings)):
        for index in range(len(values)):
            out.setdefault(abc.constant(index, kind), (index, kind))
    return out

def _rewrite_abc_signatures(data: bytes, replacements: dict[int, dict], compare_methods,
                            aliases: dict[str, str], ns_aliases: dict[str, str]) -> bytes:
    if not replacements:
        return data
    data = _ensure_optional_numeric_constants(data, list(replacements.values()), compare_methods)
    abc = compare_methods.Abc(data, ns_aliases)
    type_indices: dict[str, list[int]] = {}
    for index in range(len(abc.multinames)):
        type_indices.setdefault(abc.mn(index, aliases), []).append(index)
    constants = _constant_indices(abc)
    count_pos, end_pos, records = _method_info_region(data, compare_methods)

    def type_index(name: str) -> int:
        if name == "*":
            return 0
        choices = type_indices.get(name, [])
        if not choices:
            raise ValueError(f"compiled ABC has no multiname for restored type {name}")
        return choices[0]

    for method, signature in replacements.items():
        record = records[method]
        if len(signature["params"]) != len(record["params"]):
            raise ValueError(f"method {method}: restored parameter count differs")
        if signature["flags"] != (record["flags"] & compare_methods.NEED_FLAGS):
            raise ValueError(f"method {method}: restored semantic flags differ")
        record["ret"] = type_index(signature["ret"])
        record["params"] = [type_index(name) for name in signature["params"]]
        record["optional"] = [constants[value] for value in signature["optional"]]
        if record["optional"]:
            record["flags"] |= 0x08
        else:
            record["flags"] &= ~0x08

    encoded = bytearray(_encode_u30(len(records)))
    for record in records:
        encoded += _encode_u30(len(record["params"]))
        encoded += _encode_u30(record["ret"])
        for param in record["params"]:
            encoded += _encode_u30(param)
        encoded += _encode_u30(record["name"])
        encoded.append(record["flags"])
        if record["flags"] & 0x08:
            encoded += _encode_u30(len(record["optional"]))
            for value, kind in record["optional"]:
                encoded += _encode_u30(value)
                encoded.append(kind)
        if record["flags"] & 0x80:
            for name in record["param_names"]:
                encoded += _encode_u30(name)
    return data[:count_pos] + bytes(encoded) + data[end_pos:]

def _swf_body(data: bytes) -> bytes:
    if data[:3] == b"FWS":
        return data[8:]
    if data[:3] == b"CWS":
        return zlib.decompress(data[8:])
    raise ValueError(f"SWF stage restoration supports FWS/CWS, found {data[:3]!r}")

def _swf_tags(body: bytes) -> tuple[int, list[tuple[int, bytes]]]:
    nbits = body[0] >> 3
    pos = header_end = (5 + 4 * nbits + 7) // 8 + 4
    tags: list[tuple[int, bytes]] = []
    while pos < len(body):
        header = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, length = header >> 6, header & 0x3F
        if length == 0x3F:
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        tags.append((code, body[pos:pos + length]))
        pos += length
        if code == 0:
            break
    return header_end, tags

def restore_swf_stage_tags(path: Path, original: Path | None = None) -> None:
    from tools import compare_methods

    original = original or state.base_swf()
    data = path.read_bytes()
    body = _swf_body(data)
    original_body = _swf_body(original.read_bytes())
    original_header_end, original_tags = _swf_tags(original_body)
    header_end, tags = _swf_tags(body)
    background = next((payload for code, payload in original_tags if code == 9), None)
    limits = next((payload for code, payload in original_tags if code == 65), None)
    rebuilt = bytearray(original_body[:original_header_end])
    inserted = False
    for code, payload in tags:
        if code == 65:
            continue
        if code == 9 and background is not None:
            payload = background
        if code in (82, 72) and limits is not None and not inserted:
            rebuilt += struct.pack("<H", (65 << 6) | len(limits)) + limits
            inserted = True
        if len(payload) < 0x3F:
            rebuilt += struct.pack("<H", (code << 6) | len(payload))
        else:
            rebuilt += struct.pack("<HI", (code << 6) | 0x3F, len(payload))
        rebuilt += payload
    uncompressed = bytes(rebuilt)
    out = data[:4] + struct.pack("<I", 8 + len(uncompressed))
    out += zlib.compress(uncompressed, 9) if data[:3] == b"CWS" else uncompressed
    temporary = path.with_suffix(path.suffix + ".stage")
    temporary.write_bytes(out)
    temporary.replace(path)
    print(f"restored the original stage header, background and script limits in {path}")

def _rewrite_swf_abc_blocks(data: bytes, replacements: dict[int, bytes]) -> bytes:
    signature, version = data[:3], data[3:4]
    if signature == b"FWS":
        body = data[8:]
    elif signature == b"CWS":
        body = zlib.decompress(data[8:])
    else:
        raise ValueError(f"signature restoration supports FWS/CWS, found {signature!r}")
    nbits = body[0] >> 3
    pos = (5 + 4 * nbits + 7) // 8 + 4
    rebuilt = bytearray(body[:pos])
    abc_index = 0
    while pos < len(body):
        header = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, length = header >> 6, header & 0x3F
        if length == 0x3F:
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        payload = body[pos:pos + length]
        pos += length
        if code == 82:
            end = payload.index(b"\0", 4)
            if abc_index in replacements:
                payload = payload[:end + 1] + replacements[abc_index]
            abc_index += 1
        elif code == 72:
            if abc_index in replacements:
                payload = replacements[abc_index]
            abc_index += 1
        tag_length = len(payload)
        if tag_length < 0x3F:
            rebuilt += struct.pack("<H", (code << 6) | tag_length)
        else:
            rebuilt += struct.pack("<HI", (code << 6) | 0x3F, tag_length)
        rebuilt += payload
        if code == 0:
            rebuilt += body[pos:]
            break
    uncompressed = bytes(rebuilt)
    header = signature + version + struct.pack("<I", 8 + len(uncompressed))
    return header + (uncompressed if signature == b"FWS" else zlib.compress(uncompressed, 9))

def restore_package_local_qnames(path: Path) -> int:
    from tools import compare_methods

    blocks = compare_methods.swf_blocks(path)
    repaired, count = repair_package_local_qname_case_blocks(
        compare_methods.swf_blocks(state.base_swf()), blocks, compare_methods
    )
    changed = {index: data for index, data in enumerate(repaired) if data != blocks[index]}
    if not changed:
        return 0
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed)
    temporary = path.with_suffix(path.suffix + ".qnames")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"restored {count} package-local class QNames in {path}")
    return count

def restore_enum_instance_traits(path: Path) -> int:
    from tools import compare_methods

    symbols = state.symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    blocks = compare_methods.swf_blocks(path)
    repaired, count = repair_enum_instance_trait_blocks(
        compare_methods.swf_blocks(state.base_swf()), blocks, compare_methods,
        ns_aliases, haxe_ns_aliases,
    )
    changed = {index: data for index, data in enumerate(repaired) if data != blocks[index]}
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed)
    temporary = path.with_suffix(path.suffix + ".enums")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"restored {count} enum instance const traits in {path}")
    return count

def restore_enum_script_initializers(path: Path) -> int:
    from tools import compare_methods

    symbols = state.symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    blocks = compare_methods.swf_blocks(path)
    repaired, count = repair_enum_script_init_blocks(
        compare_methods.swf_blocks(state.base_swf()), blocks, compare_methods,
        ns_aliases, haxe_ns_aliases,
    )
    changed = {index: data for index, data in enumerate(repaired) if data != blocks[index]}
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed)
    temporary = path.with_suffix(path.suffix + ".enum-scripts")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"moved {count} enum value constructions into their script initializers in {path}")
    return count

def restore_native_script_initializers(path: Path) -> int:
    from tools import compare_methods

    symbols = state.symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    blocks = compare_methods.swf_blocks(path)
    repaired, keys = repair_native_script_init_blocks(
        compare_methods.swf_blocks(state.base_swf()), blocks, compare_methods,
        ns_aliases, haxe_ns_aliases,
    )
    changed = {index: data for index, data in enumerate(repaired) if data != blocks[index]}
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed)
    temporary = path.with_suffix(path.suffix + ".native-scripts")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"restored {len(keys)} ASC-compiled script initializers in {path}")
    return len(keys)

def restore_string_default_signatures(path: Path) -> int:
    from tools import compare_methods

    symbols = state.symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    blocks = compare_methods.swf_blocks(path)
    repaired, count = repair_string_default_signature_blocks(
        compare_methods.swf_blocks(state.base_swf()), blocks, compare_methods,
        ns_aliases, haxe_ns_aliases,
    )
    changed = {index: data for index, data in enumerate(repaired) if data != blocks[index]}
    if not changed:
        raise ValueError("String-default signature repair changed no ABC blocks")
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed)
    temporary = path.with_suffix(path.suffix + ".string-defaults")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"restored {count} String-default method signatures in {path}")
    return count

def restore_original_signatures(path: Path) -> int:
    from tools import compare_methods

    original = state.base_swf()
    symbols = state.symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    original_methods, _ = load_original_comparison(compare_methods, original, symbols, ns_aliases)
    blocks = compare_methods.swf_blocks(path)
    compiled_methods = compare_methods.collect(blocks, haxe_aliases, haxe_ns_aliases)
    compiled_methods = align_port_haxe_methods(original_methods, compiled_methods)
    signatures = restorable_signature_keys(compare_methods, original_methods, compiled_methods)
    raw_locations = _method_locations(compare_methods, blocks, haxe_aliases, haxe_ns_aliases)
    locations = align_port_haxe_methods(original_methods, raw_locations)
    by_block: dict[int, dict[int, dict]] = {}
    for key, signature in signatures.items():
        block, method = locations[key]
        by_block.setdefault(block, {})[method] = signature
    changed_blocks = {
        block: _rewrite_abc_signatures(blocks[block], replacements, compare_methods,
                                       haxe_aliases, haxe_ns_aliases)
        for block, replacements in by_block.items()
    }
    restored = _rewrite_swf_abc_blocks(path.read_bytes(), changed_blocks)
    temporary = path.with_suffix(path.suffix + ".restored")
    temporary.write_bytes(restored)
    temporary.replace(path)
    print(f"restored {len(signatures)} original method signatures in {path}")
    return len(signatures)

def method_key_class(key: str) -> str | None:
    match = METHOD_KEY_RE.match(key)
    if match:
        return match.group("class")
    match = SCRIPT_KEY_RE.match(key)
    return match.group("class") if match else None

def replace_method_key_class(key: str, cls: str) -> str:
    match = METHOD_KEY_RE.match(key)
    if not match:
        return key
    return cls + key[match.end("class"):]

def align_port_haxe_methods(original: dict[str, dict], compiled: dict[str, dict]) -> dict[str, dict]:
    original_classes: dict[str, set[str]] = {}
    compiled_classes: dict[str, set[str]] = {}
    for key in original:
        if cls := method_key_class(key):
            original_classes.setdefault(cls, set()).add(key)
    for key in compiled:
        if cls := method_key_class(key):
            compiled_classes.setdefault(cls, set()).add(key)

    class_map: dict[str, str] = {}
    tail_to_original: dict[str, list[str]] = {}
    for cls in original_classes:
        if cls.startswith("FilePrivateNS:") and "." in cls:
            tail_to_original.setdefault(cls.rsplit(".", 1)[-1], []).append(cls)
    for cls in compiled_classes:
        choices = tail_to_original.get(cls, [])
        if len(choices) == 1:
            class_map[cls] = choices[0]

    out: dict[str, dict] = {}
    for key, value in compiled.items():
        mapped = key
        cls = method_key_class(mapped)
        if cls in class_map:
            mapped = replace_method_key_class(mapped, class_map[cls])

        match = METHOD_KEY_RE.match(mapped)
        if match and match.group("kind") == "method":
            prefix = f"{match.group('class')}/{match.group('side')}"
            name = match.group("name")
            if name.startswith("get_"):
                getter = f"{prefix}/getter {name[4:]}"
                if getter in original and getter not in compiled:
                    mapped = getter
            elif name.startswith("set_"):
                setter = f"{prefix}/setter {name[4:]}"
                if setter in original and setter not in compiled:
                    mapped = setter

        while mapped in out:
            mapped += "+"
        out[mapped] = value
    return out

def residual_category(status: str, key: str, cause: str = "") -> str:
    cls = method_key_class(key) or key
    if cls.startswith(PORT_SURFACE_PREFIXES):
        return "expected port/platform additions"
    if cls.startswith(HAXE_SURFACE_PREFIXES) or cls in HAXE_ROOT_SURFACE:
        return "Haxe stdlib/runtime surface mismatch"
    if status == "extra" and "." in cls and not cls.startswith(("class_", "package_")):
        return "expected port/platform additions"
    if status == "missing" and (cls.startswith("class_728") or cls.startswith("XML")):
        return "XML runtime surface mismatch"
    if status == "signature":
        return "original game signature deltas"
    if status == "code":
        if "getlex pkg::N" in cause or "getlex pkg:port.runtime::As3" in cause:
            return "Haxe helper/codegen bytecode shape"
        return "original game code-shape deltas"
    return "uncategorized residual"

def residual_focus(status: str, key: str, cause: str = "") -> str:
    cls = method_key_class(key) or key
    if cls.startswith(PORT_SURFACE_PREFIXES):
        return "expected port/platform surface"
    if cls.startswith(HAXE_SURFACE_PREFIXES) or cls in HAXE_ROOT_SURFACE:
        return "Haxe stdlib/runtime surface"
    if status == "missing" and (cls.startswith("class_728") or cls.startswith("XML")):
        return "XML runtime surface"
    if status == "signature":
        return "original game signatures"
    if status in ("missing", "extra"):
        return "method key alignment"
    if status != "code":
        return "other residual"

    if ("getlex pkg::N" in cause or "findpropstrict pkg::N" in cause
            or "getlex private::N" in cause or "pushscope | getproperty" in cause):
        return "lookup/prologue codegen"
    if (cause.startswith("operand: if") or cause == "operand: jump L"
            or cause.endswith("| jump L") or "| jump L" in cause):
        return "branch/control-flow shape"
    if "setlocal" in cause or "setproperty" in cause or "initproperty" in cause:
        return "local or property store conversion"
    if cause.startswith("callproperty ns::N") or "haxe:IMap" in cause:
        return "namespace call shape"
    if re.search(r"push(?:byte|short|int|uint|double) v", cause):
        return "numeric literal spelling"
    if "construct 0 | pushdouble v" in cause:
        return "constructor argument shape"
    if "coerce" in cause or "astype" in cause or "convert_" in cause:
        return "cast/conversion shape"
    return "unclassified game code-shape"

def add_residual_categories(report: dict, sample_limit: int = 8) -> dict:
    buckets: dict[str, dict] = {}
    focus_buckets: dict[str, dict] = {}
    for key, item in report.get("methods", {}).items():
        status = item.get("status", "")
        if status in ("equal", "equivalent", "splice"):
            continue
        category = residual_category(status, key, item.get("cause", ""))
        bucket = buckets.setdefault(category, {"count": 0, "statuses": Counter(), "samples": []})
        bucket["count"] += 1
        bucket["statuses"][status] += 1
        if len(bucket["samples"]) < sample_limit:
            bucket["samples"].append(key)

        focus = residual_focus(status, key, item.get("cause", ""))
        focus_bucket = focus_buckets.setdefault(focus, {"count": 0, "statuses": Counter(), "samples": []})
        focus_bucket["count"] += 1
        focus_bucket["statuses"][status] += 1
        if len(focus_bucket["samples"]) < sample_limit:
            focus_bucket["samples"].append(key)
    report["residual_categories"] = [
        {
            "category": name,
            "count": bucket["count"],
            "statuses": dict(bucket["statuses"].most_common()),
            "samples": bucket["samples"],
        }
        for name, bucket in sorted(buckets.items(), key=lambda item: (-item[1]["count"], item[0]))
    ]
    report["residual_focus"] = [
        {
            "focus": name,
            "count": bucket["count"],
            "statuses": dict(bucket["statuses"].most_common()),
            "samples": bucket["samples"],
        }
        for name, bucket in sorted(focus_buckets.items(), key=lambda item: (-item[1]["count"], item[0]))
    ]
    return report

def append_residual_categories(markdown: str, report: dict) -> str:
    categories = report.get("residual_categories") or []
    if not categories:
        return markdown
    lines = [markdown.rstrip(), "", "## P3 residual categories", "", "| Count | Category | Statuses | Sample |",
             "| --- | --- | --- | --- |"]
    for item in categories:
        statuses = ", ".join(f"{key} {value}" for key, value in item["statuses"].items())
        sample = item["samples"][0] if item["samples"] else ""
        lines.append(f"| {item['count']} | `{item['category']}` | {statuses} | `{sample}` |")
    focus = report.get("residual_focus") or []
    if focus:
        lines.extend(["", "## P3 residual focus", "", "| Count | Focus | Statuses | Sample |",
                      "| --- | --- | --- | --- |"])
        for item in focus:
            statuses = ", ".join(f"{key} {value}" for key, value in item["statuses"].items())
            sample = item["samples"][0] if item["samples"] else ""
            lines.append(f"| {item['count']} | `{item['focus']}` | {statuses} | `{sample}` |")
    return "\n".join(lines) + "\n"
