from __future__ import annotations

import io
import json
import math
from pathlib import Path
import re
import sys
import zipfile

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
_TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
from tools import workspace_paths
from abc_reader import AbcError, _Stream, swf_abc_blocks


ROOT = workspace_paths.work_root()

NS_KINDS = {0x08: "ns", 0x16: "pkg", 0x17: "internal", 0x18: "protected",
            0x19: "explicit", 0x1A: "staticprotected", 0x05: "private"}

NEED_FLAGS = 0x01 | 0x02 | 0x04 | 0x40

TRAIT_KINDS = {0: "slot", 1: "method", 2: "getter", 3: "setter", 4: "class", 5: "function", 6: "const"}

OPS: dict[int, tuple[str, tuple[str, ...]]] = {
    0x01: ("bkpt", ()), 0x02: ("nop", ()), 0x03: ("throw", ()),
    0x04: ("getsuper", ("mn",)), 0x05: ("setsuper", ("mn",)),
    0x06: ("dxns", ("str",)), 0x07: ("dxnslate", ()), 0x08: ("kill", ("reg",)),
    0x09: ("label", ()),
    0x0C: ("ifnlt", ("off",)), 0x0D: ("ifnle", ("off",)), 0x0E: ("ifngt", ("off",)),
    0x0F: ("ifnge", ("off",)), 0x10: ("jump", ("off",)), 0x11: ("iftrue", ("off",)),
    0x12: ("iffalse", ("off",)), 0x13: ("ifeq", ("off",)), 0x14: ("ifne", ("off",)),
    0x15: ("iflt", ("off",)), 0x16: ("ifle", ("off",)), 0x17: ("ifgt", ("off",)),
    0x18: ("ifge", ("off",)), 0x19: ("ifstricteq", ("off",)), 0x1A: ("ifstrictne", ("off",)),
    0x1B: ("lookupswitch", ()),
    0x1C: ("pushwith", ()), 0x1D: ("popscope", ()), 0x1E: ("nextname", ()),
    0x1F: ("hasnext", ()), 0x20: ("pushnull", ()), 0x21: ("pushundefined", ()),
    0x23: ("nextvalue", ()), 0x24: ("pushbyte", ("s8",)), 0x25: ("pushshort", ("s32",)),
    0x26: ("pushtrue", ()), 0x27: ("pushfalse", ()), 0x28: ("pushnan", ()),
    0x29: ("pop", ()), 0x2A: ("dup", ()), 0x2B: ("swap", ()),
    0x2C: ("pushstring", ("str",)), 0x2D: ("pushint", ("int",)), 0x2E: ("pushuint", ("uint",)),
    0x2F: ("pushdouble", ("dbl",)), 0x30: ("pushscope", ()), 0x31: ("pushnamespace", ("ns",)),
    0x32: ("hasnext2", ("reg", "reg")),
    0x35: ("li8", ()), 0x36: ("li16", ()), 0x37: ("li32", ()), 0x38: ("lf32", ()),
    0x39: ("lf64", ()), 0x3A: ("si8", ()), 0x3B: ("si16", ()), 0x3C: ("si32", ()),
    0x3D: ("sf32", ()), 0x3E: ("sf64", ()),
    0x40: ("newfunction", ("m",)), 0x41: ("call", ("u",)), 0x42: ("construct", ("u",)),
    0x43: ("callmethod", ("u", "u")), 0x44: ("callstatic", ("m", "u")),
    0x45: ("callsuper", ("mn", "u")), 0x46: ("callproperty", ("mn", "u")),
    0x47: ("returnvoid", ()), 0x48: ("returnvalue", ()), 0x49: ("constructsuper", ("u",)),
    0x4A: ("constructprop", ("mn", "u")), 0x4B: ("callsuperid", ()),
    0x4C: ("callproplex", ("mn", "u")), 0x4D: ("callinterface", ()),
    0x4E: ("callsupervoid", ("mn", "u")), 0x4F: ("callpropvoid", ("mn", "u")),
    0x50: ("sxi1", ()), 0x51: ("sxi8", ()), 0x52: ("sxi16", ()),
    0x53: ("applytype", ("u",)), 0x55: ("newobject", ("u",)), 0x56: ("newarray", ("u",)),
    0x57: ("newactivation", ()), 0x58: ("newclass", ("c",)), 0x59: ("getdescendants", ("mn",)),
    0x5A: ("newcatch", ("u",)), 0x5D: ("findpropstrict", ("mn",)), 0x5E: ("findproperty", ("mn",)),
    0x5F: ("finddef", ("mn",)), 0x60: ("getlex", ("mn",)), 0x61: ("setproperty", ("mn",)),
    0x62: ("getlocal", ("reg",)), 0x63: ("setlocal", ("reg",)), 0x64: ("getglobalscope", ()),
    0x65: ("getscopeobject", ("b8",)), 0x66: ("getproperty", ("mn",)),
    0x67: ("getouterscope", ("u",)), 0x68: ("initproperty", ("mn",)),
    0x6A: ("deleteproperty", ("mn",)), 0x6C: ("getslot", ("u",)), 0x6D: ("setslot", ("u",)),
    0x6E: ("getglobalslot", ("u",)), 0x6F: ("setglobalslot", ("u",)),
    0x70: ("convert_s", ()), 0x71: ("esc_xelem", ()), 0x72: ("esc_xattr", ()),
    0x73: ("convert_i", ()), 0x74: ("convert_u", ()), 0x75: ("convert_d", ()),
    0x76: ("convert_b", ()), 0x77: ("convert_o", ()), 0x78: ("checkfilter", ()),
    0x80: ("coerce", ("mn",)), 0x81: ("coerce_b", ()), 0x82: ("coerce_a", ()),
    0x83: ("coerce_i", ()), 0x84: ("coerce_d", ()), 0x85: ("coerce_s", ()),
    0x86: ("astype", ("mn",)), 0x87: ("astypelate", ()), 0x88: ("coerce_u", ()),
    0x89: ("coerce_o", ()),
    0x90: ("negate", ()), 0x91: ("increment", ()), 0x92: ("inclocal", ("reg",)),
    0x93: ("decrement", ()), 0x94: ("declocal", ("reg",)), 0x95: ("typeof", ()),
    0x96: ("not", ()), 0x97: ("bitnot", ()),
    0xA0: ("add", ()), 0xA1: ("subtract", ()), 0xA2: ("multiply", ()), 0xA3: ("divide", ()),
    0xA4: ("modulo", ()), 0xA5: ("lshift", ()), 0xA6: ("rshift", ()), 0xA7: ("urshift", ()),
    0xA8: ("bitand", ()), 0xA9: ("bitor", ()), 0xAA: ("bitxor", ()), 0xAB: ("equals", ()),
    0xAC: ("strictequals", ()), 0xAD: ("lessthan", ()), 0xAE: ("lessequals", ()),
    0xAF: ("greaterthan", ()), 0xB0: ("greaterequals", ()), 0xB1: ("instanceof", ()),
    0xB2: ("istype", ("mn",)), 0xB3: ("istypelate", ()), 0xB4: ("in", ()),
    0xC0: ("increment_i", ()), 0xC1: ("decrement_i", ()), 0xC2: ("inclocal_i", ("reg",)),
    0xC3: ("declocal_i", ("reg",)), 0xC4: ("negate_i", ()), 0xC5: ("add_i", ()),
    0xC6: ("subtract_i", ()), 0xC7: ("multiply_i", ()),
    0xD0: ("getlocal0", ()), 0xD1: ("getlocal1", ()), 0xD2: ("getlocal2", ()), 0xD3: ("getlocal3", ()),
    0xD4: ("setlocal0", ()), 0xD5: ("setlocal1", ()), 0xD6: ("setlocal2", ()), 0xD7: ("setlocal3", ()),
    0xEF: ("debug", ("b8", "str", "b8", "u")), 0xF0: ("debugline", ("u",)),
    0xF1: ("debugfile", ("str",)), 0xF2: ("bkptline", ("u",)), 0xF3: ("timestamp", ()),
}

OP_BY_NAME = {v[0]: k for k, v in OPS.items()}

DROPPED = {"debug", "debugline", "debugfile", "nop", "label", "bkpt", "bkptline", "timestamp"}

class Stream(_Stream):
    def s24(self) -> int:
        b = self.bytes(3)
        v = b[0] | b[1] << 8 | b[2] << 16
        return v - (1 << 24) if v & 0x800000 else v

    def s32(self) -> int:
        v = self.u30()
        return v - (1 << 32) if v & 0x80000000 else v

def _traits(s: Stream) -> list[dict]:
    traits = []
    for _ in range(s.u30()):
        t = {"name": s.u30()}
        kind_byte = s.u8()
        t["kind"], attrs = kind_byte & 0x0F, kind_byte >> 4
        if t["kind"] in (0, 6):
            t["slot"], t["type"], vindex = s.u30(), s.u30(), s.u30()
            t["value"] = (vindex, s.u8() if vindex else 0)
        elif t["kind"] == 4:
            t["slot"], t["class"] = s.u30(), s.u30()
        elif t["kind"] in (1, 2, 3, 5):
            s.u30()
            t["method"] = s.u30()
        else:
            raise AbcError(f"bad trait kind {t['kind']}")
        if attrs & 0x4:
            for _ in range(s.u30()):
                s.u30()
        traits.append(t)
    return traits

class Abc:

    def __init__(self, data: bytes, ns_aliases: dict[str, str] | None = None):
        self.ns_aliases = ns_aliases or {}
        s = Stream(data)
        s.u16(), s.u16()
        self.ints = [0] + [s.s32() for _ in range(max(s.u30() - 1, 0))]
        self.uints = [0] + [s.u30() for _ in range(max(s.u30() - 1, 0))]
        self.doubles = [float("nan")] + [s.d64() for _ in range(max(s.u30() - 1, 0))]
        self.strings: list[str | None] = [None]
        for _ in range(max(s.u30() - 1, 0)):
            self.strings.append(s.bytes(s.u30()).decode("utf-8", errors="surrogateescape"))
        self.namespaces = [(0, 0)] + [(s.u8(), s.u30()) for _ in range(max(s.u30() - 1, 0))]
        self.ns_sets = [[]] + [[s.u30() for _ in range(s.u30())] for _ in range(max(s.u30() - 1, 0))]
        self.multinames: list[tuple] = [()]
        for _ in range(max(s.u30() - 1, 0)):
            kind = s.u8()
            if kind in (0x07, 0x0D):
                self.multinames.append((kind, s.u30(), s.u30()))
            elif kind in (0x0F, 0x10):
                self.multinames.append((kind, s.u30()))
            elif kind in (0x11, 0x12):
                self.multinames.append((kind,))
            elif kind in (0x09, 0x0E):
                self.multinames.append((kind, s.u30(), s.u30()))
            elif kind in (0x1B, 0x1C):
                self.multinames.append((kind, s.u30()))
            elif kind == 0x1D:
                base = s.u30()
                self.multinames.append((kind, base, tuple(s.u30() for _ in range(s.u30()))))
            else:
                raise AbcError(f"bad multiname kind 0x{kind:02x}")
        self.methods = []
        for _ in range(s.u30()):
            count = s.u30()
            ret = s.u30()
            params = [s.u30() for _ in range(count)]
            s.u30()
            flags = s.u8()
            optional = [(s.u30(), s.u8()) for _ in range(s.u30())] if flags & 0x08 else []
            if flags & 0x80:
                for _ in range(count):
                    s.u30()
            self.methods.append({"ret": ret, "params": params, "flags": flags, "optional": optional,
                                 "body": None})
        for _ in range(s.u30()):
            s.u30()
            for _ in range(2 * s.u30()):
                s.u30()
        count = s.u30()
        self.instances = []
        for _ in range(count):
            name, sup, flags = s.u30(), s.u30(), s.u8()
            if flags & 0x08:
                s.u30()
            interfaces = [s.u30() for _ in range(s.u30())]
            self.instances.append({"name": name, "super": sup, "flags": flags, "interfaces": interfaces,
                                   "iinit": s.u30(), "traits": _traits(s)})
        self.classes = [{"cinit": s.u30(), "traits": _traits(s)} for _ in range(count)]
        self.scripts = [{"init": s.u30(), "traits": _traits(s)} for _ in range(s.u30())]
        for _ in range(s.u30()):
            method = s.u30()
            body = {"max_stack": s.u30(), "locals": s.u30(), "init_scope": s.u30(), "max_scope": s.u30()}
            body["code"] = s.bytes(s.u30())
            body["exceptions"] = [tuple(s.u30() for _ in range(5)) for _ in range(s.u30())]
            _traits(s)
            self.methods[method]["body"] = body
        if s.pos != len(data):
            raise AbcError(f"trailing data: parsed {s.pos} of {len(data)} bytes")

    def string(self, i: int) -> str:
        return self.strings[i] if 0 < i < len(self.strings) and self.strings[i] is not None else "*"

    def ns(self, i: int) -> str:
        if i <= 0:
            return "*"
        kind, name = self.namespaces[i]
        if kind == 0x05:
            return "private"
        uri = self.string(name) if name else ""
        if kind == 0x08:
            uri = self.ns_aliases.get(uri, uri)
        return f"{NS_KINDS.get(kind, hex(kind))}:{uri}"

    def mn(self, i: int, aliases: dict[str, str] | None = None) -> str:
        if i <= 0 or i >= len(self.multinames):
            return "*"
        m = self.multinames[i]
        kind = m[0]

        def local(n: int) -> str:
            text = self.string(n) if n else "*"
            return aliases.get(text, text) if aliases else text

        if kind in (0x07, 0x0D):
            return f"{self.ns(m[1])}::{local(m[2])}"
        if kind in (0x0F, 0x10):
            return f"rt::{local(m[1])}"
        if kind in (0x11, 0x12):
            return "rt::[]"
        if kind in (0x09, 0x0E):
            spaces = sorted({self.ns(n) for n in self.ns_sets[m[2]]})
            return "{" + ",".join(spaces) + "}::" + local(m[1])
        if kind in (0x1B, 0x1C):
            return "{" + ",".join(sorted({self.ns(n) for n in self.ns_sets[m[1]]})) + "}::[]"
        return f"{self.mn(m[1], aliases)}.<{','.join(self.mn(p, aliases) for p in m[2])}>"

    def class_name(self, index: int, aliases: dict[str, str] | None = None) -> str:
        m = self.multinames[self.instances[index]["name"]]
        pkg = self.string(self.namespaces[m[1]][1]) if self.namespaces[m[1]][1] else ""
        local = self.string(m[2])
        local = aliases.get(local, local) if aliases else local
        return f"{pkg}.{local}" if pkg else local

    def constant(self, index: int, kind: int) -> str:
        if kind == 0x03:
            return f"int:{self.ints[index]}"
        if kind == 0x04:
            return f"uint:{self.uints[index]}"
        if kind == 0x06:
            return f"double:{self.doubles[index]!r}"
        if kind == 0x01:
            return f"string:{self.string(index)!r}"
        fixed = {0x0A: "false", 0x0B: "true", 0x0C: "null", 0x00: "undefined"}
        return fixed[kind] if kind in fixed else f"ns:{self.ns(index)}"

    def decode(self, code: bytes) -> list[tuple[int, str, list]]:
        s, out = Stream(code), []
        while s.pos < len(code):
            at = s.pos
            op = s.u8()
            if op not in OPS:
                raise AbcError(f"unknown opcode 0x{op:02x} at {at}")
            name, kinds = OPS[op]
            if op == 0x1B:
                default = s.s24()
                cases = [s.s24() for _ in range(s.u30() + 1)]
                out.append((at, name, [at + default] + [at + c for c in cases]))
                continue
            args = []
            for kind in kinds:
                if kind == "off":
                    delta = s.s24()
                    args.append(s.pos + delta)
                elif kind == "s8":
                    v = s.u8()
                    args.append(v - 256 if v & 0x80 else v)
                elif kind == "b8":
                    args.append(s.u8())
                elif kind == "s32":
                    args.append(s.s32())
                else:
                    args.append(s.u30())
            out.append((at, name, args))
        return out

def normalize(abc: Abc, method: int, aliases: dict[str, str] | None = None) -> dict:
    info = abc.methods[method]
    sig = {
        "params": [abc.mn(p, aliases) for p in info["params"]],
        "ret": abc.mn(info["ret"], aliases),
        "flags": info["flags"] & NEED_FLAGS,
        "optional": [abc.constant(i, k) for i, k in info["optional"]],
    }
    body = info["body"]
    if body is None:
        return {"sig": sig, "code": None, "exceptions": [], "closures": [], "meta": None}
    raw = abc.decode(body["code"])
    kept = [(at, name, args) for at, name, args in raw if name not in DROPPED]
    index_at: dict[int, int] = {}
    k = 0
    for at, name, _ in raw:
        index_at[at] = k
        if name not in DROPPED:
            k += 1
    index_at[len(body["code"])] = k

    def label(offset: int) -> str:
        if offset in index_at:
            return f"L{index_at[offset]}"
        return f"L?{offset}"

    lines, closures = [], []
    for _, name, args in kept:
        if name[:-1] in ("getlocal", "setlocal") and name[-1].isdigit():
            name, args = name[:-1], [int(name[-1])]
        kinds = OPS[OP_BY_NAME[name]][1]
        if name == "lookupswitch":
            parts = [label(a) for a in args]
        else:
            parts = []
            for kind, a in zip(kinds, args):
                if kind == "mn":
                    parts.append(abc.mn(a, aliases))
                elif kind == "str":
                    parts.append(repr(abc.string(a)))
                elif kind == "int":
                    parts.append(str(abc.ints[a]))
                elif kind == "uint":
                    parts.append(str(abc.uints[a]))
                elif kind == "dbl":
                    parts.append(repr(abc.doubles[a]))
                elif kind == "ns":
                    parts.append(abc.ns(a))
                elif kind == "off":
                    parts.append(label(a))
                elif kind == "m":
                    if name == "newfunction":
                        closures.append(a)
                        parts.append(f"fn{len(closures) - 1}")
                    else:
                        parts.append(f"method#{a}")
                elif kind == "c":
                    parts.append(abc.class_name(a, aliases))
                else:
                    parts.append(str(a))
        lines.append(" ".join([name] + parts))
    exceptions = [
        f"{label(f)}-{label(t)}->{label(target)} {abc.mn(etype, aliases)} {abc.mn(var, aliases)}"
        for f, t, target, etype, var in body["exceptions"]
    ]
    lines, exceptions = drop_unreachable(lines, exceptions)
    meta = {key: body[key] for key in ("max_stack", "locals", "init_scope", "max_scope")}
    return {"sig": sig, "code": lines, "exceptions": exceptions, "closures": closures, "meta": meta}

LABEL = re.compile(r"\bL(\d+)\b")

EXITS = ("jump", "returnvalue", "returnvoid", "throw", "lookupswitch")

EXCEPTION = re.compile(r"^L(\d+)-L(\d+)->L(\d+) (.*)$")

def drop_unreachable(lines: list[str], exceptions: list[str]) -> tuple[list[str], list[str]]:
    if any("L?" in line for line in lines) or any("L?" in e for e in exceptions):
        return lines, exceptions
    handlers = [EXCEPTION.match(e) for e in exceptions]
    if not all(handlers):
        return lines, exceptions
    todo = [0] + [int(m.group(3)) for m in handlers]
    seen: set[int] = set()
    while todo:
        i = todo.pop()
        if i in seen or i >= len(lines):
            continue
        seen.add(i)
        name = lines[i].split(" ", 1)[0]
        if name.startswith(("if", "jump", "lookupswitch")):
            todo += [int(n) for n in LABEL.findall(lines[i])]
        if name not in EXITS:
            todo.append(i + 1)
    if len(seen) == len(lines):
        return lines, exceptions
    new_index, n = {}, 0
    for i in range(len(lines) + 1):
        new_index[i] = n
        if i in seen:
            n += 1

    def relabel(text: str) -> str:
        return LABEL.sub(lambda m: f"L{new_index[int(m.group(1))]}", text)

    kept = [relabel(line) if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")) else line
            for i, line in enumerate(lines) if i in seen]
    return kept, [relabel(e) for e in exceptions]

def is_qname(operand: str) -> bool:
    return bool(operand) and not operand.startswith(("{", "rt::")) and "::" in operand and ".<" not in operand

def branch_targets(lines: list[str], exceptions: list[str]) -> set[int]:
    targets = set()
    for line in lines:
        if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            targets.update(int(n) for n in LABEL.findall(line))
    for e in exceptions:
        targets.update(int(n) for n in LABEL.findall(e))
    return targets

def exception_targets(exceptions: list[str]) -> set[int]:
    targets = set()
    for e in exceptions:
        labels = [int(n) for n in LABEL.findall(e)]
        if len(labels) >= 3:
            targets.add(labels[2])
    return targets

def _rebuild(lines: list[str], exceptions: list[str], new_lines: dict[int, str | None]):
    new_index, n = {}, 0
    for i in range(len(lines) + 1):
        new_index[i] = n
        if i < len(lines) and new_lines.get(i, lines[i]) is not None:
            n += 1

    def relabel(text: str) -> str:
        return LABEL.sub(lambda m: f"L{new_index[int(m.group(1))]}", text)

    out = []
    for i, line in enumerate(lines):
        line = new_lines.get(i, line)
        if line is None:
            continue
        out.append(relabel(line) if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")) else line)
    return out, [relabel(e) for e in exceptions]

VALUE_TYPES = {"pkg:::int", "pkg:::uint", "pkg:::Number", "pkg:::Boolean"}

def _pairs(lines, exceptions, match, keep_second_target=False):
    targets = branch_targets(lines, exceptions)
    changed: dict[int, str | None] = {}
    i = 0
    while i + 1 < len(lines):
        out = match(lines[i], lines[i + 1])
        if out is not None and (i + 1 not in targets or keep_second_target):
            changed[i], changed[i + 1] = out
            i += 2
            continue
        i += 1
    return (_rebuild(lines, exceptions, changed) if changed else (lines, exceptions)), bool(changed)

def _operand(line: str, op: str) -> str | None:
    head, _, rest = line.partition(" ")
    return rest if head == op else None

MAP_BACKING_CLASSES = {"pkg:haxe.ds::IntMap", "pkg:haxe.ds::StringMap", "pkg:haxe.ds::ObjectMap",
                       "pkg:haxe.ds::EnumValueMap"}

NATIVE_OWNER_METHOD_PARAM_TYPES = {
    ("pkg:::Math", "s", "pkg:::pow"): ["pkg:::Number", "pkg:::Number"],
    ("pkg:flash.geom::Point", "i", "pkg:::normalize"): ["pkg:::Number"],
    ("pkg:flash.geom::Matrix", "i", "pkg:::setTo"): ["pkg:::Number"] * 6,
    ("pkg:flash.display::Graphics", "i", "pkg:::beginFill"): ["pkg:::uint", "pkg:::Number"],
    ("pkg:flash.display::Graphics", "i", "pkg:::drawRect"): ["pkg:::Number"] * 4,
}

NATIVE_OWNER_PROPERTY_TYPES = {
    ("pkg:flash.display::MovieClip", "pkg:::alpha"): "pkg:::Number",
    ("pkg:flash.display::MovieClip", "pkg:::x"): "pkg:::Number",
    ("pkg:flash.display::MovieClip", "pkg:::y"): "pkg:::Number",
    ("pkg:flash.text::TextField", "pkg:::x"): "pkg:::Number",
}

AUDITED_MAP_BACKING_COPIES = {
    ("pkg:::var_6944", "pkg:::var_9960"),
}

def branch_edges(lines: list[str]) -> list[tuple[int, int]]:
    edges = []
    for i, line in enumerate(lines):
        if line.split(" ", 1)[0].startswith(("if", "jump", "lookupswitch")):
            edges.extend((i, int(n)) for n in LABEL.findall(line))
    return edges

PURE_PUSH = ("getlocal ", "pushbyte ", "pushshort ", "pushint ", "pushuint ", "pushdouble ", "pushstring ")

PURE_PUSH_BARE = ("pushnull", "pushundefined", "pushtrue", "pushfalse", "pushnan")

REGISTER_OPS = ("getlocal", "setlocal", "kill", "inclocal", "declocal", "inclocal_i", "declocal_i")

def fixed_registers(sig: dict) -> int:
    return 1 + len(sig["params"]) + (1 if sig["flags"] & (0x01 | 0x04) else 0)

def rule_registers(lines, fixed):
    names: dict[int, int] = {}
    out, hit = [], False
    for line in lines:
        head, _, rest = line.partition(" ")
        if head in REGISTER_OPS or head == "hasnext2":
            regs = [int(r) for r in rest.split()]
            new = [r if r < fixed else names.setdefault(r, fixed + len(names)) for r in regs]
            hit = hit or new != regs
            line = " ".join([head, *map(str, new)])
        out.append(line)
    return out, hit

def shape(line: str) -> str:
    name, _, rest = line.partition(" ")
    if not rest:
        return name
    if name in ("getlocal", "setlocal", "kill", "inclocal", "declocal", "inclocal_i", "declocal_i"):
        return f"{name} r"
    if name.startswith(("push",)) and name not in ("pushnamespace",):
        return f"{name} v"
    if name.startswith(("if", "jump", "lookupswitch")):
        return f"{name} L"
    rest = re.sub(r"\{[^}]*\}::\S+", "{set}::N", rest)
    rest = re.sub(r"\b(pkg|internal|protected|staticprotected|explicit|ns|private|rt)(:\S*?)?::\S+", r"\1::N", rest)
    rest = re.sub(r"'.*'", "'S'", rest)
    return f"{name} {rest}"[:60]

def base_swf() -> Path:
    aliased = ROOT / "build" / "as3" / "aliased.swf"
    return aliased if aliased.exists() else ROOT / "build" / "as3" / "renamed.swf"

def swf_blocks(path: Path) -> list[bytes]:
    data = path.read_bytes()
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as swc:
            data = swc.read("library.swf")
    return [abc for _, abc in swf_abc_blocks(data)]

def load_class_names(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    names = {}
    for block in data.get("blocks", []):
        for row in block.get("classes", []):
            if row[1] != row[2]:
                names[row[1]] = row[2]
    return names

def load_dropped(path: Path | None) -> set[str]:
    if path is None or not path.exists():
        return set()
    report = json.loads(path.read_text(encoding="utf-8"))
    return {f"script {item['class']}/init" for item in report.get("splices", [])
            if item.get("method") == "<script init>"}

def load_aliases(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    report = json.loads(path.read_text(encoding="utf-8"))
    aliases = {}
    for item in report.get("renames", []):
        new, old = item.get("source_name"), item.get("member")
        if new and old:
            aliases[new] = old
    return aliases
