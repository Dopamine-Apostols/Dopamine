from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re

from tools import as3_to_haxe
from . import abc_repair, state
from .staging import load_original_comparison, load_port_haxe_aliases

INITPROPERTY_RE = re.compile(r"^initproperty (?:\S*:)?([A-Za-z_$][\w$]*)$")

def field_init_order_table(original_methods: dict[str, dict], version: str | None = None) -> dict[str, list[str]]:
    class_alias: dict[str, str] = {}
    member_alias: dict[str, set[str]] = {}
    readable = state.ROOT / "client" / "symbols" / f"{version or state.VERSION}.aliases.json"
    if readable.exists():
        for item in json.loads(readable.read_text(encoding="utf-8")).get("aliases", []):
            renamed, alias = item.get("renamed"), item.get("alias")
            if not renamed or not alias:
                continue
            if item.get("kind") == "class":
                class_alias[renamed.rsplit(".", 1)[-1]] = alias
            elif "." in renamed:
                member_alias.setdefault(renamed.rsplit(".", 1)[-1], set()).add(alias)
    table: dict[str, list[str]] = {}
    for key, method in original_methods.items():
        if not key.endswith("/iinit"):
            continue
        cls = key[: -len("/iinit")].rsplit(".", 1)[-1]
        names = []
        for line in (method or {}).get("code") or []:
            match = INITPROPERTY_RE.match(line)
            if match:
                name = match.group(1)
                aliases = member_alias.get(name)
                names.append(next(iter(aliases)) if aliases and len(aliases) == 1 else name)
        if names:
            table[class_alias.get(cls, cls)] = names
    return table

HOISTED_PROLOGUE_KINDS = {"pushnan": "nan", "pushfalse": "false", "pushbyte 0": "int"}

def hoisted_locals_table(original_methods: dict[str, dict],
                         names: dict[str, str] | None = None) -> dict[str, dict[str, str]]:
    names = names or {}
    table: dict[str, dict[str, str]] = {}
    clashes: set[str] = set()
    for key, method in original_methods.items():
        parts = key.split("/")
        if len(parts) != 3 or not parts[2].startswith("method "):
            continue
        code = (method or {}).get("code") or []
        i = 2 if code[:2] == ["getlocal 0", "pushscope"] else 0
        if (code[i:i + 2] == ["newactivation", "dup"] and code[i + 2:i + 3]
                and code[i + 2].startswith("setlocal ") and code[i + 3:i + 4] == ["pushscope"]):
            i += 4
        registers: dict[str, str] = {}
        while i + 1 < len(code):
            if code[i] in HOISTED_PROLOGUE_KINDS and code[i + 1].startswith("setlocal "):
                registers[code[i + 1].split()[1]] = HOISTED_PROLOGUE_KINDS[code[i]]
                i += 2
            elif code[i:i + 2] == ["pushbyte 0", "convert_u"] and code[i + 2:i + 3] and code[i + 2].startswith("setlocal "):
                registers[code[i + 2].split()[1]] = "uint"
                i += 3
            elif code[i:i + 2] == ["pushnull", "coerce_a"] and code[i + 2:i + 3] and code[i + 2].startswith("setlocal "):
                registers[code[i + 2].split()[1]] = "*"
                i += 3
            elif (code[i] == "pushnull" and code[i + 1].startswith("astype ") and i + 2 < len(code)
                  and code[i + 2].startswith("setlocal ")):
                kind = "Vector" if "::Vector.<" in code[i + 1] else re.split(r"[:.]", code[i + 1])[-1]
                if re.fullmatch(r"class_\d+", kind):
                    kind = names.get(kind, kind)
                registers[code[i + 2].split()[1]] = kind
                i += 3
            else:
                break
        class_name = parts[0].rsplit('.', 1)[-1]
        method_name = parts[2].split(' ', 1)[1]
        if re.fullmatch(r"class_\d+", class_name):
            class_name = names.get(class_name, class_name)
        name = f"{class_name}/{names.get(method_name, method_name)}"
        if name in table and table[name] != registers:
            clashes.add(name)
        if registers:
            table[name] = registers
    for name in clashes:
        table.pop(name, None)
    return table

_RMW_OPS = {"add": "+", "add_i": "+", "subtract": "-", "subtract_i": "-", "multiply": "*", "multiply_i": "*",
            "divide": "/", "modulo": "%", "bitor": "|", "bitand": "&", "bitxor": "^", "lshift": "<<",
            "rshift": ">>", "urshift": ">>>", "increment": "++", "increment_i": "++", "decrement": "--",
            "decrement_i": "--"}

def _receiver_expression(code: list[str], j: int, names: dict[str, str]) -> tuple[str, int] | None:
    if j < 0:
        return None
    ins = code[j]
    if re.fullmatch(r"coerce (?:pkg|ns):[\w.$]*::[\w$.<>:]+", ins):
        return _receiver_expression(code, j - 1, names)
    if re.fullmatch(r"getlocal \d+", ins):
        return f"@{ins.split()[1]}", j
    if re.fullmatch(r"getlex pkg:::[\w$]+", ins):
        cls = ins.rsplit(":", 1)[1]
        return names.get(cls, cls), j
    if ins == "getproperty {pkg:}::[]":
        index = _receiver_expression(code, j - 1, names)
        target = _receiver_expression(code, index[1] - 1, names) if index else None
        return (f"{target[0]}[{index[0]}]", target[1]) if target else None
    read = re.fullmatch(r"getproperty pkg:::([\w$]+)", ins)
    if not read:
        return None
    field = names.get(read.group(1), read.group(1))
    if j >= 1 and code[j - 1] == f"findproperty pkg:::{read.group(1)}":
        return field, j - 1
    target = _receiver_expression(code, j - 1, names)
    return (f"{target[0]}.{field}", target[1]) if target else None

def _rmw_op(code: list[str], start: int, raw_field: str) -> str | None:
    stores = (f"setproperty pkg:::{raw_field}", f"initproperty pkg:::{raw_field}")
    for k in range(start + 2, len(code)):
        ins = code[k]
        if ins in ("returnvoid", "returnvalue") or (ins == f"getproperty pkg:::{raw_field}" and code[k - 1] == "dup"):
            return None
        if ins in stores:
            m = k - 1
            while m > start and code[m].split(" ", 1)[0] in ("convert_d", "convert_i", "convert_u", "coerce_a",
                                                             "coerce", "dup", "setlocal", "kill"):
                m -= 1
            return _RMW_OPS.get(code[m].split(" ", 1)[0])
    return None

def temp_receivers_table(original_methods: dict[str, dict],
                         names: dict[str, str] | None = None) -> dict[str, dict[str, list[list[str | None]]]]:
    names = names or {}
    table: dict[str, dict[str, list[list[str | None]]]] = {}
    clashes: set[str] = set()
    field = re.compile(r"getproperty pkg:::([\w$]+)$")
    for key, method in original_methods.items():
        parts = key.split("/")
        if len(parts) != 3 or not parts[2].startswith("method "):
            continue
        code = (method or {}).get("code") or []
        receivers: dict[str, list[list[str | None]]] = {}
        for i, line in enumerate(code):
            read = field.match(code[i + 1]) if line == "dup" and i + 1 < len(code) else None
            if not read:
                continue
            op = _rmw_op(code, i, read.group(1))
            if op is None:
                continue
            head = _receiver_expression(code, i - 1, names)
            receivers.setdefault(names.get(read.group(1), read.group(1)), []).append([head[0] if head else None, op])
        class_name = parts[0].rsplit('.', 1)[-1]
        method_name = parts[2].split(' ', 1)[1]
        if re.fullmatch(r"class_\d+", class_name):
            class_name = names.get(class_name, class_name)
        name = f"{class_name}/{names.get(method_name, method_name)}"
        if name in table and table[name] != receivers:
            clashes.add(name)
        if receivers:
            table[name] = receivers
    for name in clashes:
        table.pop(name, None)
    return table

_STACK_PUSH = {"getlocal", "getlex", "pushbyte", "pushshort", "pushint", "pushuint", "pushdouble", "pushstring",
               "pushnull", "pushtrue", "pushfalse", "pushnan", "pushundefined", "findpropstrict", "findproperty"}

_STACK_UNARY = {"coerce", "coerce_a", "coerce_s", "convert_i", "convert_u", "convert_d", "convert_b", "not",
                "negate", "negate_i", "increment", "increment_i", "decrement", "decrement_i", "bitnot", "astype"}

_STACK_BINARY = {"add", "subtract", "multiply", "divide", "modulo", "bitand", "bitor", "bitxor", "lshift", "rshift",
                 "urshift", "add_i", "subtract_i", "multiply_i"}

_FIELD_READ_RE = re.compile(r"(?:getproperty|getlex) pkg:::([\w$]+)$")

_ELEMENT_COERCE_RE = re.compile(r"coerce (?:pkg|ns):([\w.$]*)::([\w$]+)$")

_VECTOR_ELEMENT_COERCE_RE = re.compile(r"coerce pkg:__AS3__\.vec::Vector\.<pkg:::([A-Za-z_][\w$]*)>$")

MINED_ARRAY_REFERENCE_LOCALS = True

MINED_CONSTRUCTOR_REFERENCE_LOCALS = True

_REFERENCE_STORE_RE = re.compile(r"(coerce|astype) (?:pkg|ns):([\w.$]*)::([\w$]+)$")

MINED_VECTOR_REFERENCE_LOCALS = True

_VECTOR_REFERENCE_STORE_RE = re.compile(r"(coerce|astype) pkg:__AS3__\.vec::Vector\.<pkg:::([A-Za-z_][\w$]*)>$")

ELEMENT_CONTAINERS = {"Array": "arr", "StringMap": "map", "IntMap": "map"}

_MAP_RECEIVER_COERCES = {"coerce pkg:haxe.ds::IntMap", "coerce pkg:haxe.ds::StringMap", "coerce pkg:haxe::IMap"}

_MAP_SPEC_COERCES = {"coerce pkg:haxe.ds::IntMap", "coerce pkg:haxe.ds::StringMap"}

def _stack_effect(ins: str) -> tuple[int, int] | None:
    op = ins.split(" ", 1)[0]
    if op in _STACK_PUSH:
        return 0, 1
    if op in _STACK_UNARY:
        return 1, 1
    if op in _STACK_BINARY:
        return 2, 1
    if op == "getproperty":
        return (2, 1) if ins.endswith("::[]") else (1, 1)
    if op in ("callproperty", "constructprop"):
        return int(ins.rsplit(" ", 1)[1]) + 1, 1
    return None

_INT_CONSUMERS = {"add_i", "subtract_i", "multiply_i", "negate_i", "increment_i", "decrement_i", "convert_i",
                  "convert_u"}

def _consumer(code: list[str], start: int) -> str | None:
    depth = 1
    for ins in code[start + 1:]:
        op = ins.split(" ", 1)[0]
        if op == "jump":
            return "jump"
        effect = _stack_effect(ins)
        if effect is None:
            return None
        if effect[0] >= depth:
            return op
        depth += effect[1] - effect[0]
    return None

def _int_consumed(code: list[str], start: int) -> bool:
    consumer = _consumer(code, start)
    if consumer == "jump":
        return _join(code, start) != "convert_d"
    return consumer in _INT_CONSUMERS

def _join(code: list[str], start: int) -> str | None:
    for ins in code[start + 1:]:
        if ins.startswith("jump "):
            match = re.fullmatch(r"jump L(\d+)", ins)
            target = int(match.group(1)) if match else -1
            return code[target] if 0 <= target < len(code) else None
    return None

def _expression_start(code: list[str], end: int) -> int | None:
    need = 1
    for i in range(end, -1, -1):
        effect = _stack_effect(code[i])
        if effect is None:
            return None
        need += effect[0] - effect[1]
        if need == 0:
            return i
    return None

def _read_field(code: list[str], end: int) -> str | None:
    match = _FIELD_READ_RE.match(code[end])
    if match:
        return match.group(1)
    if not code[end].startswith("getlocal ") or code[end] == "getlocal 0":
        return None
    store = "setlocal " + code[end].split()[1]
    for j in range(end - 1, -1, -1):
        if code[j] == store:
            k = j - 1
            while k >= 0 and (code[k].startswith("coerce ") or code[k] == "coerce_a"):
                k -= 1
            match = _FIELD_READ_RE.match(code[k]) if k >= 0 else None
            return match.group(1) if match else None
    return None

def _own_field_read(code: list[str], end: int) -> str | None:
    match = _FIELD_READ_RE.match(code[end])
    if not match:
        return None
    if code[end].startswith("getlex "):
        return match.group(1)
    field = match.group(1)
    if end > 0 and code[end - 1] in ("getlocal 0", f"findproperty pkg:::{field}", f"findpropstrict pkg:::{field}"):
        return field
    return None

WIDE_ELEMENT_TYPES = {"Object": "EnumValue", "Array": "Array<Dynamic>",
                      "haxe.IMap": "haxe.Constraints.IMap<Dynamic, Dynamic>"}

def element_types_table(original_methods: dict[str, dict], declarations: dict[str, list[tuple[str, str]]],
                        names: dict[str, str] | None = None, ambiguous: set[str] = frozenset(),
                        parents: dict[str, str] | None = None) -> dict[str, dict]:
    names = names or {}
    seen: dict[str, Counter] = {}
    double_stores: dict[str, dict[str, list[str]]] = {}
    uint_consts: dict[str, dict[str, int]] = {}
    double_literals: dict[str, dict[str, list]] = {}
    class_seen: dict[str, Counter] = {}
    local_seen: dict[str, dict[str, Counter]] = {}
    nested_seen: dict[str, Counter] = {}
    local_nested_seen: dict[str, dict[str, Counter]] = {}
    reference_seen: dict[str, dict[str, Counter]] = {}
    spec_seen: dict[str, Counter] = {}
    class_spec_seen: dict[str, Counter] = {}
    local_spec_seen: dict[str, dict[str, Counter]] = {}
    clashes: set[str] = set()
    for key, method in original_methods.items():
        code = (method or {}).get("code") or []
        parts = key.split("/")
        method_key = None
        if len(parts) == 3 and parts[2].startswith("method "):
            class_name = parts[0].rsplit(".", 1)[-1]
            method_name = parts[2].split(" ", 1)[1]
            method_key = f"{names.get(class_name, class_name)}/{names.get(method_name, method_name)}"
        method_class = names.get(parts[0].rsplit(".", 1)[-1], parts[0].rsplit(".", 1)[-1]) if parts[0] else None
        own: dict[str, Counter] = {}
        own_spec: dict[str, Counter] = {}
        own_nested: dict[str, Counter] = {}
        for i, ins in enumerate(code):
            if ins != "getproperty pkg:::h" or i < 2:
                continue
            spec = code[i - 1].rsplit("::", 1)[-1] if code[i - 1] in _MAP_SPEC_COERCES else "-"
            receiver = i - 1
            while receiver > 0 and code[receiver] in _MAP_RECEIVER_COERCES:
                receiver -= 1
            field = _FIELD_READ_RE.match(code[receiver])
            if field:
                spec_seen.setdefault(field.group(1), Counter())[spec] += 1
                owner = None
                if code[receiver].startswith("getproperty ") and receiver > 0 and re.fullmatch(r"getlex pkg:::[\w$]+", code[receiver - 1]):
                    owner = names.get(code[receiver - 1][13:], code[receiver - 1][13:])
                elif method_class and _own_field_read(code, receiver):
                    owner = method_class
                if owner:
                    class_spec_seen.setdefault(f"{owner}/{field.group(1)}", Counter())[spec] += 1
            elif re.fullmatch(r"getlocal [1-9]\d*", code[receiver]):
                own_spec.setdefault(code[receiver].split()[1], Counter())[spec] += 1
        for i, ins in enumerate(code):
            if ins == "getproperty {pkg:}::[]":
                kind = "arr"
            elif ins in ("callproperty pkg:::getReserved 1", "callproperty pkg:::method_4935 1",
                         "callproperty ns:haxe:IMap::method_4935 1"):
                kind = "map"
            else:
                continue
            start = _expression_start(code, i - 1)
            if not start:
                continue
            receiver = start - 1
            if kind == "arr" and code[receiver] == "getproperty pkg:::h":
                kind, receiver = "map", receiver - 1
            while kind == "map" and receiver > 0 and code[receiver] in _MAP_RECEIVER_COERCES:
                receiver -= 1
            match = _ELEMENT_COERCE_RE.match(code[i + 1]) if i + 1 < len(code) else None
            if match and not match.group(1):
                element = match.group(2)
            elif match and match.group(1).startswith("flash."):
                element = f"{match.group(1)}.{match.group(2)}"
            elif match and match.group(1) == "haxe" and match.group(2) == "IMap":
                element = "haxe.IMap"
            elif i + 1 < len(code) and _VECTOR_ELEMENT_COERCE_RE.match(code[i + 1]):
                element = "Vector.<" + _VECTOR_ELEMENT_COERCE_RE.match(code[i + 1]).group(1) + ">"
            else:
                element = "!" + "".join(code[i + 1:i + 2])
            field = _read_field(code, receiver)
            if field:
                seen.setdefault(f"{kind} {field}", Counter())[element] += 1
            own_field = _own_field_read(code, receiver)
            if own_field and method_class:
                class_seen.setdefault(f"{kind} {method_class}/{own_field}", Counter())[element] += 1
            if re.fullmatch(r"getlocal [1-9]\d*", code[receiver]):
                own.setdefault(code[receiver].split()[1], Counter())[element] += 1
            if kind == "map" and element == "haxe.IMap" and i + 2 < len(code):
                nested = code[i + 2:i + 4]
                if nested[0] in _MAP_SPEC_COERCES and nested[1:] == ["getproperty pkg:::h"]:
                    spec = nested[0].rsplit("::", 1)[-1]
                else:
                    spec = "-" if nested[0] == "getproperty pkg:::h" else None
                if spec and field:
                    nested_seen.setdefault(field, Counter())[spec] += 1
                if spec and re.fullmatch(r"getlocal [1-9]\d*", code[receiver]):
                    own_nested.setdefault(code[receiver].split()[1], Counter())[spec] += 1
        if method_key and own_nested:
            if method_key in local_nested_seen and local_nested_seen[method_key] != own_nested:
                clashes.add(method_key)
            local_nested_seen[method_key] = own_nested
        if method_key and own:
            if method_key in local_seen and local_seen[method_key] != own:
                clashes.add(method_key)
            local_seen[method_key] = own
        if method_key and own_spec:
            if method_key in local_spec_seen and local_spec_seen[method_key] != own_spec:
                clashes.add(method_key)
            local_spec_seen[method_key] = own_spec
        if method_key:
            doubles: dict[str, set[str]] = {}
            ints: dict[str, set[str]] = {}
            for i, ins in enumerate(code[:-1]):
                target = re.fullmatch(r"(?:set|init)property pkg:::([\w$]+)", code[i + 1])
                if not target:
                    continue
                head, _, value = ins.partition(" ")
                if head == "pushdouble":
                    try:
                        number = float(value)
                    except ValueError:
                        continue
                    if number.is_integer() and abs(number) < 2 ** 31 and not (number == 0 and str(number)[0] == "-"):
                        doubles.setdefault(target.group(1), set()).add(str(int(number)))
                elif head in ("pushbyte", "pushshort", "pushint", "pushuint"):
                    ints.setdefault(target.group(1), set()).add(value)
            stores = {name: sorted(values - ints.get(name, set()), key=int) for name, values in doubles.items()}
            stores = {name: values for name, values in stores.items() if values}
            if stores:
                if method_key in double_stores and double_stores[method_key] != stores:
                    clashes.add(method_key)
                double_stores[method_key] = stores
            consts: Counter = Counter()
            for i, ins in enumerate(code[:-2]):
                if (ins.startswith("pushuint ") and code[i + 1] == "convert_u"
                        and re.match(r"(?:setlocal|setproperty|initproperty) ", code[i + 2])):
                    consts[ins.split(" ", 1)[1]] += 1
            if consts:
                if method_key in uint_consts and uint_consts[method_key] != dict(consts):
                    clashes.add(method_key)
                uint_consts[method_key] = dict(consts)
            values: list[float | None] = []
            doubles: list[int] = []
            uints: list[int] = []
            for i, ins in enumerate(code):
                kind, _, operand = ins.partition(" ")
                if kind not in ("pushbyte", "pushshort", "pushint", "pushuint", "pushdouble"):
                    continue
                try:
                    number = float(operand)
                except ValueError:
                    number = None
                stored = re.fullmatch(r"(?:set|init)property pkg:::([\w$]+)", code[i + 1]) if i + 1 < len(code) else None
                if (kind == "pushdouble" and number is not None and number.is_integer() and abs(number) < 2 ** 53
                        and not (number == 0 and operand.startswith("-"))
                        and (i + 1 >= len(code) or code[i + 1] not in ("convert_i", "convert_u"))
                        and not _int_consumed(code, i)
                        and not (stored and any(typ in ("int", "uint")
                                                for _cls, typ in declarations.get(stored.group(1), [])))):
                    doubles.append(len(values))
                if (kind == "pushuint" and number is not None and 0 <= number < 2 ** 31
                        and (i + 1 >= len(code) or code[i + 1] != "convert_u")
                        and _consumer(code, i) not in _STACK_BINARY):
                    uints.append(len(values))
                values.append(number)
            if doubles or uints:
                entry = {"values": values, "doubles": doubles}
                if uints:
                    entry["uints"] = uints
                if method_key in double_literals and double_literals[method_key] != entry:
                    clashes.add(method_key)
                double_literals[method_key] = entry
        stores: dict[str, Counter] = {}
        for i, ins in enumerate(code[1:], 1):
            store = re.fullmatch(r"setlocal ([1-9]\d*)", ins)
            if not store:
                continue
            previous = code[i - 1]
            typed = _REFERENCE_STORE_RE.match(previous)
            vector = _VECTOR_REFERENCE_STORE_RE.match(previous) if MINED_VECTOR_REFERENCE_LOCALS else None
            if vector:
                stores.setdefault(store.group(1), Counter())[("astype " if vector.group(1) == "astype" else "")
                                                             + f"Vector.<{vector.group(2)}>"] += 1
            elif typed and (not typed.group(2) or typed.group(2).startswith("flash.")):
                element = f"{typed.group(2)}.{typed.group(3)}" if typed.group(2) else typed.group(3)
                stores.setdefault(store.group(1), Counter())[("astype " if typed.group(1) == "astype" else "")
                                                             + element] += 1
            elif previous in ("coerce_s", "coerce_a", "coerce_i", "coerce_u", "coerce_d", "coerce_b") \
                    or previous.startswith(("convert_", "coerce ", "astype ")):
                stores.setdefault(store.group(1), Counter())["!" + previous] += 1
        reference_key = method_key
        if (MINED_CONSTRUCTOR_REFERENCE_LOCALS and reference_key is None and len(parts) == 2 and parts[1] == "iinit"
                and method_class):
            reference_key = f"{method_class}/{method_class}"
        if reference_key and stores:
            if reference_key in reference_seen and reference_seen[reference_key] != stores:
                clashes.add(reference_key)
            reference_seen[reference_key] = stores

    def single(kinds: Counter, wide: bool = False) -> str | None:
        element = next(iter(kinds)) if len(kinds) == 1 else None
        if wide and element in WIDE_ELEMENT_TYPES:
            return WIDE_ELEMENT_TYPES[element]
        vector = re.fullmatch(r"Vector\.<([A-Za-z_][\w$]*)>", element or "")
        if vector:
            inner = vector.group(1)
            inner = {"int": "Int", "uint": "UInt", "Number": "Float", "Boolean": "Bool"}.get(inner, inner)
            if inner in ambiguous or inner in ("Object", "Function", "Class", "void"):
                return None
            return f"Vector<{names.get(inner, inner)}>"
        if (not element or not re.fullmatch(r"(?:flash(?:\.[a-z]\w*)+\.)?[A-Za-z_][\w$]*", element) or element in ambiguous
                or element in ("Object", "Array", "Function")):
            return None
        return names.get(element, element)

    fields: dict[str, dict[str, str]] = {}
    maps: dict[str, str] = {}
    for key, kinds in seen.items():
        kind, field = key.split(" ", 1)
        owners = declarations.get(field) or []
        element = single(kinds, wide=True)
        if (len(owners) == 1 and ELEMENT_CONTAINERS.get(owners[0][1]) == kind and element
                and not element.startswith("haxe.Constraints.IMap")):
            fields[field] = {"class": owners[0][0], "type": owners[0][1], "element": element}
        elif owners and all(typ == "IMap" for _cls, typ in owners) and kind == "map" and element:
            maps[field] = element
    class_fields: dict[str, dict[str, str]] = {}
    for key, kinds in class_seen.items():
        kind, owner_field = key.split(" ", 1)
        owner, field = owner_field.split("/", 1)
        owners = declarations.get(field) or []
        declared = [typ for cls, typ in owners if cls == owner]
        element = single(kinds, wide=True)
        if (len(owners) > 1 and len(declared) == 1 and ELEMENT_CONTAINERS.get(declared[0]) == kind and element
                and not element.startswith("haxe.Constraints.IMap") and element not in WIDE_ELEMENT_TYPES.values()):
            class_fields[owner_field] = {"class": owner, "type": declared[0], "element": element}
    locals_: dict[str, dict[str, str]] = {}
    for method_key, registers in local_seen.items():
        if method_key in clashes:
            continue
        typed = {register: single(kinds, wide=True) for register, kinds in registers.items()}
        typed = {register: element for register, element in typed.items() if element}
        if typed:
            locals_[method_key] = typed
    references: dict[str, dict[str, str]] = {}
    for method_key, registers in reference_seen.items():
        if method_key in clashes:
            continue
        typed = {}
        for register, kinds in registers.items():
            classes = {kind.removeprefix("astype ") for kind in kinds}
            if len(classes) != 1 or not any(kind.startswith("astype ") for kind in kinds):
                continue
            element = "Object" if classes == {"Object"} and "Object" in kinds else single(Counter(classes))
            if MINED_ARRAY_REFERENCE_LOCALS and classes == {"Array"}:
                element = "Array"
            vector = re.fullmatch(r"Vector\.<([A-Za-z_][\w$]*)>", next(iter(classes))) if len(classes) == 1 else None
            if vector:
                inner = vector.group(1)
                element = (None if inner in ambiguous or inner in ("Object", "Function", "Class", "void")
                           else f"Vector.<{names.get(inner, inner)}>")
            if element and element != "String":
                typed[register] = element
        if typed:
            references[method_key] = typed
    string_locals: dict[str, list[str]] = {}
    for method_key, registers in reference_seen.items():
        if method_key in clashes:
            continue
        typed = sorted((register for register, kinds in registers.items()
                        if "astype String" in kinds and set(kinds) <= {"astype String", "String", "!coerce_s"}),
                       key=int)
        if typed:
            string_locals[method_key] = typed
    spec_fields = {}
    for field, kinds in spec_seen.items():
        owners = declarations.get(field) or []
        if len(kinds) == 1 and next(iter(kinds)) != "-" and [typ for _cls, typ in owners].count("IMap") == 1:
            spec_fields[field] = next(iter(kinds))
    spec_class_fields = {}
    for owner_field, kinds in class_spec_seen.items():
        owner, field = owner_field.split("/", 1)
        owners = declarations.get(field) or []
        if (field not in spec_fields and len(kinds) == 1 and next(iter(kinds)) != "-"
                and [typ for cls, typ in owners if cls == owner] == ["IMap"]):
            spec_class_fields[owner_field] = next(iter(kinds))
    spec_locals: dict[str, dict[str, str]] = {}
    for method_key, registers in local_spec_seen.items():
        if method_key in clashes:
            continue
        typed = {register: next(iter(kinds)) for register, kinds in registers.items()
                 if len(kinds) == 1 and next(iter(kinds)) != "-"}
        if typed:
            spec_locals[method_key] = typed
    arrays = sorted(name for name, owners in declarations.items()
                    if len(owners) == 1 and (owners[0][1] == "Array" or owners[0][1].startswith("Vector.<")))
    strings = sorted(name for name, owners in declarations.items() if len(owners) == 1 and owners[0][1] == "String")
    nested_fields = {field: next(iter(kinds)) for field, kinds in nested_seen.items()
                     if len(kinds) == 1 and next(iter(kinds)) != "-"}
    nested_locals: dict[str, dict[str, str]] = {}
    for method_key, registers in local_nested_seen.items():
        typed = {register: next(iter(kinds)) for register, kinds in registers.items()
                 if len(kinds) == 1 and next(iter(kinds)) != "-"}
        if typed and method_key not in clashes:
            nested_locals[method_key] = typed
    return {"fields": fields, "class_fields": class_fields, "locals": locals_, "maps": maps, "arrays": arrays, "strings": strings,
            "references": references, "string_locals": string_locals,
            "double_stores": {key: value for key, value in double_stores.items() if key not in clashes},
            "uint_consts": {key: value for key, value in uint_consts.items() if key not in clashes},
            "double_literals": {key: value for key, value in double_literals.items() if key not in clashes},
            "double_store_int_owners": double_store_int_owners(
                {name for key, value in double_stores.items() if key not in clashes for name in value},
                declarations, parents or {}),
            "double_store_receiver_fields": {
                name: types.pop() for name, owners in declarations.items()
                if len(types := {typ for _cls, typ in owners}) == 1
                and next(iter(types)) not in ("int", "uint", "Number", "String", "Boolean", "*", "Object", "Array")},
            "map_specs": {"fields": spec_fields, "class_fields": spec_class_fields, "locals": spec_locals},
            "nested_specs": {"fields": nested_fields, "locals": nested_locals}}

def double_store_int_owners(names: set[str], declarations: dict[str, list[tuple[str, str]]],
                            parents: dict[str, str]) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for name in sorted(names):
        roots = {cls for cls, typ in declarations.get(name, []) if typ in ("int", "uint")}
        if not roots:
            continue
        found = set(roots)
        for cls in parents:
            seen, parent = set(), cls
            while parent in parents and parent not in seen and parent not in found:
                seen.add(parent)
                parent = parents[parent]
            if parent in found:
                found.add(cls)
        owners[name] = sorted(found)
    return owners

def game_as3_files(scripts: Path) -> list[Path]:
    return sorted(p for p in scripts.rglob("*.as") if p.relative_to(scripts).parts[0] != "bh")

def as3_class_parents(scripts: Path) -> dict[str, str]:
    parents: dict[str, str] = {}
    pattern = re.compile(r"^\s*(?:(?:public|internal|final|dynamic)\s+)*class\s+([\w$]+)\s+extends\s+([\w.$]+)", re.M)
    for path in game_as3_files(scripts):
        for match in pattern.finditer(path.read_text(encoding="utf-8", errors="replace")):
            parents[match.group(1)] = match.group(2).rsplit(".", 1)[-1]
    return parents

def as3_field_declarations(scripts: Path) -> dict[str, list[tuple[str, str]]]:
    declarations: dict[str, list[tuple[str, str]]] = {}
    pattern = re.compile(r"^      (?:(?:public|private|protected|internal|static|override)\s+)+var\s+([\w$]+)\s*:\s*"
                         r"([\w.$<>*]+)", re.M)
    for path in game_as3_files(scripts):
        for match in pattern.finditer(path.read_text(encoding="utf-8", errors="replace")):
            declarations.setdefault(match.group(1), []).append((path.stem, match.group(2)))
    return declarations

def as3_method_return_declarations(scripts: Path) -> dict[str, list[tuple[str, str]]]:
    declarations: dict[str, list[tuple[str, str]]] = {}
    pattern = re.compile(r"^\s+(?:(?:public|private|protected|internal|static|override|final)\s+)*function\s+"
                         r"(?!get\s|set\s)([\w$]+)\s*\([^)]*\)\s*:\s*([\w.$<>*]+)", re.M)
    for path in game_as3_files(scripts):
        for match in pattern.finditer(path.read_text(encoding="utf-8", errors="replace")):
            declarations.setdefault(match.group(1), []).append((path.stem, match.group(2)))
    return declarations

def as3_method_parameters(scripts: Path) -> dict[str, list[tuple[str, list[str]]]]:
    declarations: dict[str, list[tuple[str, list[str]]]] = {}
    pattern = re.compile(r"^\s+((?:(?:public|private|protected|internal|static|override|final)\s+)*)function\s+"
                         r"(?!get\s|set\s)([\w$]+)\s*\(([^)]*)\)", re.M)
    for path in game_as3_files(scripts):
        for match in pattern.finditer(path.read_text(encoding="utf-8", errors="replace")):
            types = []
            for param in (p.strip() for p in match.group(3).split(",") if p.strip()):
                typed = re.match(r"[\w$]+\s*:\s*([\w.$<>*]+)", param)
                types.append(typed.group(1) if typed else "*")
            owner = ("!" if "override" in match.group(1) else "") + path.stem
            declarations.setdefault(match.group(2), []).append((owner, types))
    return declarations

def container_parameters(locals_: dict[str, dict[str, str]],
                         parameters: dict[str, list[tuple[str, list[str]]]]) -> dict[str, dict]:
    wide = set(WIDE_ELEMENT_TYPES.values())
    methods: dict[str, dict[str, str]] = {}
    for method_key, registers in locals_.items():
        class_name, _, name = method_key.partition("/")
        owners = [types for owner, types in parameters.get(name, []) if owner == class_name]
        if len(owners) != 1:
            continue
        typed = {register: element for register, element in registers.items()
                 if element not in wide and 0 < int(register) <= len(owners[0])
                 and owners[0][int(register) - 1] in ELEMENT_CONTAINERS}
        if typed:
            methods[method_key] = typed
    calls: dict[str, list[str]] = {}
    for method_key, registers in methods.items():
        name = method_key.partition("/")[2]
        positions = [register for register in sorted(registers, key=int)
                     if all(len(types) >= int(register) and types[int(register) - 1] in ELEMENT_CONTAINERS
                            for _owner, types in parameters.get(name, []))]
        if positions:
            calls[name] = sorted(set(calls.get(name, [])) | set(positions), key=int)
    methods = {method_key: kept for method_key, registers in methods.items()
               if (kept := {register: element for register, element in registers.items()
                            if register in calls.get(method_key.partition("/")[2], [])})}
    return {"methods": methods, "calls": calls}

def string_returning_methods(declarations: dict[str, list[tuple[str, str]]]) -> list[str]:
    return sorted(name for name, owners in declarations.items()
                  if owners and all(typ == "String" for _cls, typ in owners))

CONVERSION_TABLES_KEY = "conversion-tables.key"

def conversion_tables_key(original: Path, symbols: Path) -> str:
    from tools import compare_methods

    here = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    paths = {p for root in (state.ROOT, here) for p in (str(root), root.as_posix())}

    def path_free(path: Path) -> bytes:
        data = path.read_bytes()
        for p in sorted(paths, key=len, reverse=True):
            data = data.replace(p.encode("utf-8"), b"")
        return data

    digest = hashlib.sha256()
    for path in (Path(__file__), Path(as3_to_haxe.__file__), Path(compare_methods.__file__), symbols):
        digest.update(path.name.encode("utf-8") + hashlib.sha256(path_free(path)).digest())
    data = original.read_bytes()
    if data[:3] == b"CWS":
        import zlib
        data = b"FWS" + data[3:8] + zlib.decompress(data[8:])
    digest.update(hashlib.sha256(data).digest())
    scripts = state.scripts_path()
    for path in game_as3_files(scripts):
        digest.update(path.relative_to(scripts).as_posix().encode("utf-8") + hashlib.sha256(path.read_bytes()).digest())
    digest.update(repr((os.environ.get("PORT_NO_UNINIT_HOISTED") == "1", load_port_haxe_aliases())).encode("utf-8"))
    return digest.hexdigest()

def load_cached_conversion_tables(key: str) -> bool:
    stamp = as3_to_haxe.FIELD_INIT_ORDER_PATH.parent / CONVERSION_TABLES_KEY
    paths = (as3_to_haxe.FIELD_INIT_ORDER_PATH, as3_to_haxe.HOISTED_LOCALS_PATH, as3_to_haxe.TEMP_RECEIVERS_PATH,
             as3_to_haxe.ELEMENT_TYPES_PATH)
    if not stamp.exists() or stamp.read_text(encoding="utf-8").strip() != key or not all(p.exists() for p in paths):
        return False
    tables = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    as3_to_haxe.load_field_init_order(tables[0])
    as3_to_haxe.load_hoisted_locals(tables[1])
    as3_to_haxe.UNINIT_HOISTED_LOCALS = os.environ.get("PORT_NO_UNINIT_HOISTED") != "1"
    as3_to_haxe.load_temp_receivers(tables[2])
    as3_to_haxe.load_element_types(tables[3])
    print(f"conversion tables from the cache ({key[:12]}): {len(tables[0])} classes' store order, {len(tables[1])}"
          f" prologues, {len(tables[2])} receivers, {len(tables[3]['fields'])} element-typed fields")
    return True

def write_field_init_order() -> None:
    from tools import compare_methods

    original = state.base_swf()
    if not original.exists():
        return
    symbols = state.symbols_path()
    key = conversion_tables_key(original, symbols)
    if load_cached_conversion_tables(key):
        return
    try:
        (as3_to_haxe.FIELD_INIT_ORDER_PATH.parent / CONVERSION_TABLES_KEY).unlink(missing_ok=True)
    except PermissionError:
        pass
    ns_aliases = compare_methods.load_class_names(symbols)
    original_methods, _ = load_original_comparison(compare_methods, original, symbols, ns_aliases)
    table = field_init_order_table(original_methods)
    as3_to_haxe.FIELD_INIT_ORDER_PATH.parent.mkdir(parents=True, exist_ok=True)
    as3_to_haxe.FIELD_INIT_ORDER_PATH.write_text(json.dumps(table, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    as3_to_haxe.load_field_init_order(table)
    print(f"original constructor store order: {len(table)} classes -> {as3_to_haxe.FIELD_INIT_ORDER_PATH}")
    readable: dict[str, str] = {}
    for alias, renamed in load_port_haxe_aliases().items():
        if not alias.startswith("Class_") and alias not in abc_repair.COMPILED_ONLY_ALIASES:
            readable.setdefault(renamed, alias)
    hoisted = hoisted_locals_table(original_methods, readable)
    as3_to_haxe.HOISTED_LOCALS_PATH.write_text(json.dumps(hoisted, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    as3_to_haxe.load_hoisted_locals(hoisted)
    as3_to_haxe.UNINIT_HOISTED_LOCALS = os.environ.get("PORT_NO_UNINIT_HOISTED") != "1"
    print(f"original block-variable prologues: {len(hoisted)} methods -> {as3_to_haxe.HOISTED_LOCALS_PATH}")
    receivers = temp_receivers_table(original_methods, readable)
    as3_to_haxe.TEMP_RECEIVERS_PATH.write_text(json.dumps(receivers, indent=0, sort_keys=True) + "\n",
                                               encoding="utf-8")
    as3_to_haxe.load_temp_receivers(receivers)
    print(f"original read-modify-write receivers: {len(receivers)} methods -> {as3_to_haxe.TEMP_RECEIVERS_PATH}")
    aliases_of = Counter(renamed for alias, renamed in load_port_haxe_aliases().items()
                         if not alias.startswith("Class_") and alias not in abc_repair.COMPILED_ONLY_ALIASES)
    elements = element_types_table(original_methods,
                                   as3_field_declarations(state.scripts_path()), readable,
                                   {renamed for renamed, count in aliases_of.items() if count > 1},
                                   as3_class_parents(state.scripts_path()))
    elements["params"] = container_parameters(
        elements["locals"], as3_method_parameters(state.scripts_path()))
    elements["string_methods"] = string_returning_methods(
        as3_method_return_declarations(state.scripts_path()))
    as3_to_haxe.ELEMENT_TYPES_PATH.write_text(json.dumps(elements, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    as3_to_haxe.load_element_types(elements)
    print(f"original container element types: {len(elements['fields'])} fields, {len(elements['locals'])} methods' "
          f"locals, {len(elements['maps'])} IMap fields -> {as3_to_haxe.ELEMENT_TYPES_PATH}")
    (as3_to_haxe.FIELD_INIT_ORDER_PATH.parent / CONVERSION_TABLES_KEY).write_text(key + "\n", encoding="utf-8")
