from __future__ import annotations

import re

from . import abc_norm
from .abc_norm import Abc, _operand, branch_targets, is_qname, normalize


SHADOWED: set[str] = set()

def shadowed_names(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    classes, traits = set(), set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            classes.add(abc.mn(inst["name"]))
            traits.update(abc.mn(t["name"]) for t in inst["traits"] + abc.classes[i]["traits"])
        for script in abc.scripts:
            traits.update(abc.mn(t["name"]) for t in script["traits"] if t["kind"] != 4)
    return classes & traits

CONSTS: set[str] = set()

SLOT_TYPES: dict[str, str] = {}

READ_SLOT_TYPES: dict[str, str] = {}

CLASS_SLOT_TYPES: dict[tuple[str, str, str], str] = {}

CLASS_READ_SLOT_TYPES: dict[tuple[str, str, str], str] = {}

CLASS_INSTANCE_LITERAL_SLOTS: dict[tuple[str, str], str] = {}

ENUM_INSTANCE_CLASSES: set[str] = set()

CTOR_PARAM_TYPES: dict[str, list[str]] = {}

METHOD_PARAM_TYPES: dict[str, list[str]] = {}

OWNER_METHOD_PARAM_TYPES: dict[tuple[str, str, str], list[str]] = {}

OWNER_METHOD_FIXED_ARITIES: dict[tuple[str, str, str], tuple[int, int]] = {}

METHOD_RETURNS: dict[str, str] = {}

CONSTRUCTIBLE_CLASSES: set[str] = set()

MAP_BACKING_TYPES: dict[str, str] = {}

INTERFACE_METHOD_CALLS: dict[str, str] = {}

INTERFACE_METHOD_RETURNS: dict[str, str] = {}

PRIVATE_MEMBER_LOCALS: set[tuple[str, str, str]] = set()

PUBLIC_MEMBER_LOCALS: set[tuple[str, str, str]] = set()

FILE_PRIVATE_CLASS_LOCALS: set[tuple[str, str]] = set()

STRING_BUILTIN_RETURNS = {
    "charCodeAt": "pkg:::Number",
    "charAt": "pkg:::String",
    "concat": "pkg:::String",
    "replace": "pkg:::String",
    "slice": "pkg:::String",
    "substr": "pkg:::String",
    "substring": "pkg:::String",
    "toLocaleLowerCase": "pkg:::String",
    "toLocaleUpperCase": "pkg:::String",
    "toLowerCase": "pkg:::String",
    "toString": "pkg:::String",
    "toUpperCase": "pkg:::String",
}

def public_qname(name: str) -> str:
    match = re.fullmatch(r"\{pkg:([^}]*)\}::(.+)", name)
    return f"pkg:{match.group(1)}::{match.group(2)}" if match else name

def const_names(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    names = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            names.update(abc.mn(t["name"]) for t in inst["traits"] + abc.classes[i]["traits"] if t["kind"] == 6)
        for script in abc.scripts:
            names.update(abc.mn(t["name"]) for t in script["traits"] if t["kind"] == 6)
    return names

def slot_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, str]:
    types: dict[str, set[str]] = {}
    blocked: set[str] = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)

        def visit(traits: list[dict]) -> None:
            for t in traits:
                name = abc.mn(t["name"], ns_aliases)
                if t["kind"] in (0, 6):
                    typ = abc.mn(t["type"], ns_aliases) if t["type"] else "*"
                    if typ != "*":
                        types.setdefault(name, set()).add(typ)
                elif t["kind"] == 3:
                    blocked.add(name)

        for i, inst in enumerate(abc.instances):
            visit(inst["traits"])
            visit(abc.classes[i]["traits"])
        for script in abc.scripts:
            visit(script["traits"])
    return {name: next(iter(found)) for name, found in types.items() if len(found) == 1 and name not in blocked}

def class_slot_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[tuple[str, str, str], str]:
    out: dict[tuple[str, str, str], str] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            cls = abc.class_name(i, ns_aliases)
            for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
                blocked: set[str] = set()
                found: dict[str, set[str]] = {}
                for t in traits:
                    name = abc.mn(t["name"], ns_aliases)
                    if t["kind"] in (0, 6):
                        typ = abc.mn(t["type"], ns_aliases) if t["type"] else "*"
                        if typ != "*":
                            found.setdefault(name, set()).add(typ)
                    elif t["kind"] == 3:
                        blocked.add(name)
                for name, types in found.items():
                    if len(types) == 1 and name not in blocked:
                        out[(cls, side, name)] = next(iter(types))
    return out

def class_read_slot_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[tuple[str, str, str], str]:
    out: dict[tuple[str, str, str], str] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            cls = abc.class_name(i, ns_aliases)
            for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
                blocked: set[str] = set()
                found: dict[str, set[str]] = {}
                for t in traits:
                    name = abc.mn(t["name"], ns_aliases)
                    if t["kind"] in (0, 6):
                        typ = abc.mn(t["type"], ns_aliases) if t["type"] else "*"
                        if typ != "*":
                            found.setdefault(name, set()).add(typ)
                    else:
                        blocked.add(name)
                for name, types in found.items():
                    if len(types) == 1 and name not in blocked:
                        out[(cls, side, name)] = next(iter(types))
    return out

def class_instance_literal_slots(blocks: list[bytes],
                                 ns_aliases: dict[str, str] | None = None
                                 ) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            cls = abc.class_name(i, ns_aliases)
            grouped: dict[str, list[dict]] = {}
            for trait in inst["traits"]:
                grouped.setdefault(abc.mn(trait["name"], ns_aliases), []).append(trait)
            for name, traits in grouped.items():
                if len(traits) != 1 or traits[0]["kind"] != 0 or not traits[0]["type"]:
                    continue
                typ = abc.mn(traits[0]["type"], ns_aliases)
                if typ != "*":
                    out[(cls, name)] = typ
    return out

def enum_instance_classes(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    out = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            matches = [
                trait for trait in inst["traits"]
                if abc.mn(trait["name"], ns_aliases) == "pkg:::__enum__"
            ]
            if (len(matches) == 1 and matches[0]["kind"] == 6
                    and abc.mn(matches[0]["type"], ns_aliases) == "pkg:::Boolean"
                    and matches[0]["value"] == (0x0B, 0x0B)):
                out.add(abc.class_name(i, ns_aliases))
    return out

def read_slot_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, str]:
    types: dict[str, set[str]] = {}
    blocked: set[str] = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)

        def visit(traits: list[dict]) -> None:
            for t in traits:
                name = abc.mn(t["name"], ns_aliases)
                if t["kind"] in (0, 6):
                    typ = abc.mn(t["type"], ns_aliases) if t["type"] else "*"
                    if typ != "*":
                        types.setdefault(name, set()).add(typ)
                else:
                    blocked.add(name)

        for i, inst in enumerate(abc.instances):
            visit(inst["traits"])
            visit(abc.classes[i]["traits"])
        for script in abc.scripts:
            visit(script["traits"])
    return {name: next(iter(found)) for name, found in types.items() if len(found) == 1 and name not in blocked}

def constructor_param_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for inst in abc.instances:
            name = abc.mn(inst["name"])
            method = abc.methods[inst["iinit"]]
            out[name] = [abc.mn(param, ns_aliases) for param in method["params"]]
    return out

def method_param_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, list[str]]:
    found: dict[str, set[tuple[str, ...]]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)

        def visit(traits: list[dict]) -> None:
            for trait in traits:
                if trait["kind"] not in (1, 5):
                    continue
                params = tuple(abc.mn(param, ns_aliases) for param in abc.methods[trait["method"]]["params"])
                found.setdefault(abc.mn(trait["name"]), set()).add(params)

        for i, inst in enumerate(abc.instances):
            visit(inst["traits"])
            visit(abc.classes[i]["traits"])
        for script in abc.scripts:
            visit(script["traits"])
    return {name: list(next(iter(params))) for name, params in found.items() if len(params) == 1}

def owner_method_param_types(blocks: list[bytes],
                             ns_aliases: dict[str, str] | None = None
                             ) -> dict[tuple[str, str, str], list[str]]:
    found: dict[tuple[str, str, str], set[tuple[str, ...]]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            owner = abc.mn(inst["name"], ns_aliases)
            for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
                for trait in traits:
                    if trait["kind"] != 1:
                        continue
                    method = abc.methods[trait["method"]]
                    key = (owner, side, abc.mn(trait["name"], ns_aliases))
                    params = tuple(abc.mn(param, ns_aliases) for param in method["params"])
                    found.setdefault(key, set()).add(params)
    return {key: list(next(iter(params))) for key, params in found.items() if len(params) == 1}

def owner_method_fixed_arities(blocks: list[bytes],
                               ns_aliases: dict[str, str] | None = None
                               ) -> dict[tuple[str, str, str], tuple[int, int]]:
    found: dict[tuple[str, str, str], list[tuple[int, int, bool]]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            owner = abc.mn(inst["name"], ns_aliases)
            for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
                for trait in traits:
                    if trait["kind"] != 1:
                        continue
                    method = abc.methods[trait["method"]]
                    key = (owner, side, abc.mn(trait["name"], ns_aliases))
                    param_count = len(method["params"])
                    optional_count = len(method["optional"])
                    found.setdefault(key, []).append(
                        (param_count - optional_count, param_count, bool(method["flags"] & 0x04))
                    )
    return {
        key: (arities[0][0], arities[0][1])
        for key, arities in found.items()
        if len(arities) == 1 and not arities[0][2]
    }

def method_return_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, str]:
    found: dict[str, set[str]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)

        def visit(traits: list[dict]) -> None:
            for trait in traits:
                if trait["kind"] not in (1, 2, 3, 5):
                    continue
                found.setdefault(abc.mn(trait["name"]), set()).add(abc.mn(abc.methods[trait["method"]]["ret"]))

        for i, inst in enumerate(abc.instances):
            visit(inst["traits"])
            visit(abc.classes[i]["traits"])
        for script in abc.scripts:
            visit(script["traits"])
    return {name: next(iter(types)) for name, types in found.items() if len(types) == 1}

def class_names(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    out = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        out.update(abc.mn(inst["name"]) for inst in abc.instances)
    return out

def file_private_class_locals(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[tuple[str, str]]:
    out = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i in range(len(abc.instances)):
            name = abc.class_name(i)
            if name.startswith("FilePrivateNS:") and "." in name:
                owner, local = name[len("FilePrivateNS:"):].rsplit(".", 1)
                out.add((owner, local))
    return out

def _constructed_map_type(lines: list[str], index: int) -> str | None:
    if index < 0:
        return None
    head, _, rest = lines[index].partition(" ")
    if head == "constructprop" and rest.rsplit(" ", 1)[0] in abc_norm.MAP_BACKING_CLASSES and rest.endswith(" 0"):
        return rest.rsplit(" ", 1)[0]
    if head == "coerce" and rest == "pkg:haxe::IMap" and index > 0:
        return _constructed_map_type(lines, index - 1)
    return None

def map_backing_types_from_codes(codes: list[list[str]]) -> dict[str, str]:
    writes: dict[str, list[tuple[str, str]]] = {}
    blocked: set[str] = set()
    for lines in codes:
        local_maps: dict[str, str] = {}
        for i, line in enumerate(lines):
            head, _, rest = line.partition(" ")
            if head == "setlocal":
                map_type = _constructed_map_type(lines, i - 1)
                if map_type:
                    local_maps[rest] = map_type
                else:
                    local_maps.pop(rest, None)
            elif head in {"kill", "inclocal", "declocal", "inclocal_i", "declocal_i"}:
                local_maps.pop(rest, None)
            elif head in ("setproperty", "initproperty") and is_qname(rest):
                previous = lines[i - 1] if i > 0 else ""
                null_type = (_operand(previous, "coerce") or _operand(previous, "astype"))
                if (previous == "pushnull"
                        or (null_type and null_type not in abc_norm.VALUE_TYPES and null_type != "*"
                            and i > 1 and lines[i - 2] == "pushnull")):
                    continue
                map_type = _constructed_map_type(lines, i - 1)
                if not map_type and previous.startswith("getlocal "):
                    map_type = local_maps.get(previous.split(" ", 1)[1])
                if map_type:
                    writes.setdefault(rest, []).append(("type", map_type))
                    continue
                read_head, _, source = previous.partition(" ")
                if (read_head in {"getlex", "getproperty"} and is_qname(source)
                        and (rest, source) in abc_norm.AUDITED_MAP_BACKING_COPIES):
                    writes.setdefault(rest, []).append(("copy", source))
                    continue
                blocked.add(rest)

    resolved: dict[str, str] = {}
    changed = True
    while changed:
        changed = False
        for name, values in writes.items():
            if name in blocked or name in resolved:
                continue
            types = {value if kind == "type" else resolved.get(value)
                     for kind, value in values}
            if None in types:
                continue
            if len(types) == 1:
                resolved[name] = next(iter(types))
                changed = True
    return resolved

def map_backing_types(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, str]:
    codes: list[list[str]] = []
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for method in range(len(abc.methods)):
            codes.append(normalize(abc, method, None)["code"] or [])
    return map_backing_types_from_codes(codes)

def interface_method_facts(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> tuple[dict[str, str], dict[str, str]]:
    interface_methods: dict[str, dict[str, str]] = {}
    implementers: dict[str, list[set[str]]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            cls = public_qname(abc.mn(inst["name"]))
            methods = {abc.mn(t["name"]) for t in inst["traits"] if t["kind"] in (1, 2, 3)}
            if inst.get("flags", 0) & 0x04:
                for t in inst["traits"]:
                    name = abc.mn(t["name"])
                    if t["kind"] in (1, 2, 3) and name.startswith("ns:"):
                        interface_methods.setdefault(cls, {})[name] = abc.mn(abc.methods[t["method"]]["ret"])
            for iface in inst.get("interfaces", []):
                implementers.setdefault(public_qname(abc.mn(iface)), []).append(methods)

    calls: dict[str, str] = {}
    returns: dict[str, str] = {}
    for iface, names in interface_methods.items():
        impls = implementers.get(iface, [])
        if not impls:
            continue
        for name, ret in names.items():
            local = name.rsplit("::", 1)[-1]
            public = f"pkg:::{local}"
            if all(public in methods for methods in impls):
                calls[name] = public
                returns[name] = ret
    return calls, returns

def private_member_locals(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> tuple[set[tuple[str, str, str]], set[tuple[str, str, str]]]:
    private: set[tuple[str, str, str]] = set()
    public: set[tuple[str, str, str]] = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i, inst in enumerate(abc.instances):
            cls = abc.class_name(i)
            for side, traits in (("i", inst["traits"]), ("s", abc.classes[i]["traits"])):
                for trait in traits:
                    name = abc.mn(trait["name"])
                    if "::" not in name:
                        continue
                    ns, local = name.rsplit("::", 1)
                    if ns == "private":
                        private.add((cls, side, local))
                    elif ns == "pkg:":
                        public.add((cls, side, local))
    return private, public

def interface_method_calls(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, str]:
    return interface_method_facts(blocks, ns_aliases)[0]

def _typed_read(line: str, slot_context: tuple[str, str] | None = None) -> str | None:
    head, _, name = line.partition(" ")
    if head == "getproperty":
        return SLOT_TYPES.get(name)
    if head == "getlex":
        typ = READ_SLOT_TYPES.get(name)
        if typ is None and slot_context:
            typ = CLASS_READ_SLOT_TYPES.get((*slot_context, name))
        return typ
    return None

def _class_key_from_qname(qname: str) -> str | None:
    match = re.fullmatch(r"pkg:([^:]*)::(.+)", qname)
    if not match:
        return None
    package, local = match.groups()
    return f"{package}.{local}" if package else local

def _typed_property_literal_owner(lines: list[str], exceptions: list[str], set_index: int,
                                  name: str, typ: str,
                                  slot_context: tuple[str, str] | None) -> bool:
    if not slot_context or exceptions or set_index < 2:
        return False
    literal_index = set_index - 1
    targets = branch_targets(lines, exceptions)
    for start in range(max(0, literal_index - 128), literal_index):
        if start in targets or not lines[start].startswith("getlex "):
            continue
        owner_type = _typed_read(lines[start], slot_context)
        cursor = start + 1
        while owner_type and cursor < literal_index and lines[cursor].startswith("getproperty "):
            owner_class = _class_key_from_qname(owner_type)
            if owner_class is None:
                break
            property_name = lines[cursor].split(" ", 1)[1]
            owner_type = CLASS_READ_SLOT_TYPES.get((owner_class, "i", property_name))
            cursor += 1
        if (cursor == literal_index
                and abc_norm.NATIVE_OWNER_PROPERTY_TYPES.get((owner_type, name)) == typ
                and not targets.intersection(range(start + 1, set_index + 1))):
            return True
    return False

STATIC_TRAITS: dict[str, set[str]] = {}

INSTANCE_TRAITS: set[str] = set()

def static_traits(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i in range(len(abc.instances)):
            out.setdefault(abc.class_name(i), set()).update(abc.mn(t["name"]) for t in abc.classes[i]["traits"])
    return out

def instance_traits(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    out = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for inst in abc.instances:
            out.update(abc.mn(t["name"]) for t in inst["traits"])
    return out

INERT_CLASSES: set[str] = set()

def class_qname(cls: str) -> str:
    pkg, _, local = cls.rpartition(".")
    return f"pkg:{pkg}::{local}"

def cinit_is_inert(lines: list[str], statics: set[str], slots: set[str]) -> bool:
    static_locals = {n.rsplit("::", 1)[-1] for n in statics}
    stack: list[str] = []
    scoped = False
    for line in lines:
        head, _, rest = line.partition(" ")
        args = rest.split(" ") if rest else []
        try:
            if head == "returnvoid":
                return True
            if head == "getlocal" and args == ["0"]:
                stack.append("C")
            elif head == "pushscope":
                scoped = scoped or stack.pop() == "C"
            elif head in ("findproperty", "findpropstrict"):
                stack.append("C" if scoped and args[0].rsplit("::", 1)[-1] in static_locals else "v")
            elif head in ("getlex", "pushstring", "pushnull", "pushbyte", "pushint", "pushtrue", "pushfalse"):
                stack.append("v")
            elif head == "swap":
                stack[-1], stack[-2] = stack[-2], stack[-1]
            elif head == "initproperty" and is_qname(args[0]):
                value, obj = stack.pop(), stack.pop()
                if value == "C" or (obj == "C" and args[0] not in slots):
                    return False
            elif head in ("constructprop", "construct"):
                n = int(args[-1])
                taken = [stack.pop() for _ in range(n + 1)]
                if "C" in taken:
                    return False
                stack.append("v")
            else:
                return False
        except IndexError:
            return False
    return False

def inert_classes(blocks: list[bytes], ns_aliases: dict[str, str] | None = None) -> set[str]:
    out = set()
    for data in blocks:
        abc = Abc(data, ns_aliases)
        for i in range(len(abc.instances)):
            traits = abc.classes[i]["traits"]
            statics = {abc.mn(t["name"]) for t in traits}
            slots = {abc.mn(t["name"]) for t in traits if t["kind"] in (0, 6)}
            if cinit_is_inert(normalize(abc, abc.classes[i]["cinit"], None)["code"] or [], statics, slots):
                out.add(abc.class_name(i))
    return out
