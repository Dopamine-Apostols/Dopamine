from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
import sys

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
from tools import workspace_paths


ROOT = workspace_paths.work_root()

DEFAULT_OUTPUT = ROOT / "build" / "port-haxe" / "10.11" / "src"

VERSION = "10.11"

DEOBFUSCATED_CLASSES = ""

ALIASED_CLASSES = ""

TYPE_MAP = {
    "Array": "Array<Dynamic>",
    "Boolean": "Bool",
    "Class": "Class<Dynamic>",
    "Dictionary": "Dynamic",
    "Function": "Dynamic",
    "int": "Int",
    "Number": "Float",
    "Object": "Dynamic",
    "Xml": "Xml",
    "void": "Void",
    "uint": "UInt",
}

TYPE_RE = re.compile(r"(?<!\.)\b(Array(?!\s*<)|Boolean|Class|Dictionary|Function|Number|Object|Xml|int|void|uint)\b")

ARRAY_CLASS_COMPARE_RE = re.compile(r"[=!]==?\s*Array\b(?![\w<.])|(?<![\w.])Array\s*[=!]==?")

ARRAY_CLASS_MARKER = "AS3ArrayClassValue"

PACKAGE_RE = re.compile(r"\A\s*package(?:\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*))?\s*\{", re.MULTILINE)

CLASS_RE = re.compile(r"\b(?:public\s+)?(?:(?:dynamic|final)\s+)*(?:class|interface)\s+([A-Za-z_]\w*)")

IMPORT_RE = re.compile(r"^(\s*)import\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?:\.\*)?)\s*;", re.MULTILINE)

CONSTRUCTOR_RE = re.compile(r"\bfunction\s+{name}\s*\(")

FUNCTION_RETURN_RE = re.compile(r"\)\s*:\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?|\*)")

VECTOR_CTOR_RE = re.compile(r"\bnew\s+Vector<([^>]+)>\s*\(")

VECTOR_CAST_RE = re.compile(r"\bVector<([^>]+)>\s*\(")

FOR_EACH_RE = re.compile(r"\bfor\s+each\s*\(\s*(?:var\s+)?([A-Za-z_]\w*)(?:\s*:\s*[^)\s]+)?\s+in\s+")

FOR_IN_VAR_RE = re.compile(r"\bfor\s*\(\s*var\s+([A-Za-z_]\w*)\s*:\s*([^)\s]+?)\s+in\s+")

FOR_IN_DYNAMIC_KEY_MARK = "__as3DynamicKey"

FOR_IN_TEXT_KEY_TYPES = {"String", "int", "uint", "Number", "Boolean", "Int", "UInt", "Float", "Bool"}

GETTER_SETTER_RE = re.compile(r"\bfunction\s+(get|set)\s+([A-Za-z_]\w*)\s*\(")

QUOTED_OBJECT_KEY_RE = re.compile(r"(?<=[{,])\s*['\"][A-Za-z_]\w*['\"]\s*:")

STAR_TYPE_RE = re.compile(r"(:\s*)\*(?=\s*[,)=;{])")

OBFUSCATED_CLASS_RE = re.compile(r"\bclass_(\d+)\b")

REGEX_LITERAL_RE = re.compile(
    r"(?P<prefix>(?:^|[=(:,?;\[\{!&|]\s*|\breturn\s+))/"
    r"(?P<body>(?:\\/|\\.|[^/\n\\])*)/"
    r"(?P<flags>[A-Za-z]*)",
    re.MULTILINE,
)

XML_LITERAL_RE = re.compile(r"<(?P<tag>[A-Za-z_][A-Za-z0-9_:-]*)(?P<attrs>[^<>]*)/>")

XML_ATTR_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_:-]*)\s*=\s*(?:\{([^{}]+)\}|(__AS3_NONCODE_\d+__))")

AS3_HELPER = "port.runtime.As3"

STRING_ARG_CALL = f"{AS3_HELPER}.stringArg"

STRING_ARG_MACRO = True

AS3_CAST_CALL_TYPES = {
    "Bitmap",
    "DisplayObject",
    "DisplayObjectContainer",
    "Error",
    "File",
    "MovieClip",
    "Sprite",
    "TextField",
    "Xml",
}

PACKAGE_FUNCTIONS = {
    "flash.net.navigateToURL": "navigateToURL",
    "flash.utils.clearInterval": "clearInterval",
    "flash.utils.describeType": "describeType",
    "flash.utils.encodeURIComponent": "encodeURIComponent",
    "flash.utils.getDefinitionByName": "getDefinitionByName",
    "flash.utils.getQualifiedClassName": "getQualifiedClassName",
    "flash.utils.getTimer": "getTimer",
    "flash.utils.parseInt": "parseInt",
    "flash.utils.setInterval": "setInterval",
    "flash.utils.setTimeout": "setTimeout",
}

LEGACY_HAXE_INTERNAL_IMPORTS = {
    "haxe.IMap": "port.runtime.LegacyIMap as IMap",
    "haxe.ds._IntMap.IntMapKeysIterator": "haxe.ds.IntMapKeysIterator",
    "haxe.ds._IntMap.IntMapValuesIterator": "haxe.ds.IntMapValuesIterator",
    "haxe.ds._StringMap.StringMapKeysIterator": "haxe.ds._StringMap.StringMapKeysIterator",
    "haxe.ds._StringMap.StringMapValuesIterator": "haxe.ds._StringMap.StringMapValuesIterator",
    "haxe.ds._ObjectMap.NativePropertyIterator": "haxe.ds.NativePropertyIterator",
    "haxe.ds._ObjectMap.NativeValueIterator": "haxe.ds.NativeValueIterator",
}

@dataclass
class ConvertStats:
    files: int = 0
    unsupported: Counter[str] = field(default_factory=Counter)

    def add(self, other: "ConvertStats") -> None:
        self.files += other.files
        self.unsupported.update(other.unsupported)

RAW = False

PLATFORM_MARKER_RE = re.compile(r"//\s*bh-platform:[A-Za-z0-9_.-]+\s*$")

PLATFORM_IMPORT_RE = re.compile(r"^\s*import\s+bh\.(?:platform|mods)\.([\w.]+)\s*;\s*$")

@dataclass
class RawStats:
    files: int = 0
    marked_lines: int = 0
    imports: int = 0

RAW_STATS = RawStats()

def source_roots(root: Path, version: str) -> list[Path]:
    if RAW:
        return [root / "src" / "as3" / version / "scripts"]
    return [
        root / "src" / "as3" / version / "scripts",
        root / "src" / "platform" / "as3",
    ]

def iter_as_files(root: Path, version: str) -> list[Path]:
    paths: list[Path] = []
    for source in source_roots(root, version):
        if source.exists():
            found = sorted(source.rglob("*.as"))
            if RAW:
                found = [p for p in found if p.relative_to(source).parts[0] != "bh"]
            paths.extend(found)
    return paths

SINK_CHAIN_TEMP_LOCALS = True

SINK_HOISTED_LOCALS = False

FIELD_INIT_ORDER_PATH = ROOT / "build" / "port-haxe" / "10.11" / "field-init-order.json"

HOISTED_LOCALS_PATH = ROOT / "build" / "port-haxe" / "10.11" / "hoisted-locals.json"

_HOISTED_LOCALS: dict[str, dict[str, str]] | None = None

TEMP_RECEIVERS_PATH = ROOT / "build" / "port-haxe" / "10.11" / "temp-receivers.json"

_TEMP_RECEIVERS: dict[str, dict[str, list[str | None]]] | None = None

def load_temp_receivers(table: dict | None = None) -> dict[str, dict[str, list[str | None]]]:
    global _TEMP_RECEIVERS
    if table is not None:
        _TEMP_RECEIVERS = table
    elif _TEMP_RECEIVERS is None:
        try:
            _TEMP_RECEIVERS = json.loads(TEMP_RECEIVERS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _TEMP_RECEIVERS = {}
    return _TEMP_RECEIVERS

def load_hoisted_locals(table: dict[str, dict[str, str]] | None = None) -> dict[str, dict[str, str]]:
    global _HOISTED_LOCALS
    if table is not None:
        _HOISTED_LOCALS = table
    elif _HOISTED_LOCALS is None:
        try:
            _HOISTED_LOCALS = json.loads(HOISTED_LOCALS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _HOISTED_LOCALS = {}
    return _HOISTED_LOCALS

ELEMENT_TYPES_PATH = ROOT / "build" / "port-haxe" / "10.11" / "element-types.json"

_ELEMENT_TYPES: dict[str, dict[str, str]] | None = None

def load_element_types(table: dict[str, dict[str, str]] | None = None) -> dict[str, dict[str, str]]:
    global _ELEMENT_TYPES
    if table is not None:
        _ELEMENT_TYPES = table
    elif _ELEMENT_TYPES is None:
        try:
            _ELEMENT_TYPES = json.loads(ELEMENT_TYPES_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ELEMENT_TYPES = {}
    return _ELEMENT_TYPES

ELEMENT_TYPED_CONTAINERS = True

UNINIT_HOISTED_LOCALS = True

HOISTED_MARK = "/*hoisted*/"

_FIELD_INIT_ORDER: dict[str, list[str]] | None = None

def load_field_init_order(order: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    global _FIELD_INIT_ORDER
    if order is not None:
        _FIELD_INIT_ORDER = order
    elif _FIELD_INIT_ORDER is None:
        try:
            _FIELD_INIT_ORDER = json.loads(FIELD_INIT_ORDER_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _FIELD_INIT_ORDER = {}
    return _FIELD_INIT_ORDER

RECOVERED_METHODS_DIR = ROOT / "src" / "as3-recovered" / "10.11"

BH_SPLICE_RE = re.compile(r'throw new Error\("BH_SPLICE ([\w.]+)\.(\w+)"\);')

NATIVE_DICTIONARY_MARK = "As3NativeDictionaryMark__"

_MOVIECLIP_API: set[str] | None = None

_FLASH_EXTERN_MEMBER_RE = re.compile(r"\b(?:var|function)\s+(?:get_|set_)?(\w+)")

def movieclip_api() -> set[str]:
    global _MOVIECLIP_API
    if _MOVIECLIP_API is None:
        std = ROOT / ".tools" / "haxe" / "std" / "flash"
        names: set[str] = set()
        for rel in ("display/MovieClip.hx", "display/Sprite.hx", "display/DisplayObjectContainer.hx",
                    "display/InteractiveObject.hx", "display/DisplayObject.hx", "events/EventDispatcher.hx"):
            names.update(_FLASH_EXTERN_MEMBER_RE.findall((std / rel).read_text(encoding="utf-8")))
        names.update({"hasOwnProperty", "isPrototypeOf", "propertyIsEnumerable", "setPropertyIsEnumerable",
                      "toString", "toLocaleString", "valueOf", "constructor"})
        _MOVIECLIP_API = names
    return _MOVIECLIP_API

UNTYPED_STRING_CONCAT_OPERANDS = True

UINT_CLAMP_TERNARY_ARMS = True

RAW_STRING_THROWS = True

RAW_STRING_THROW_RE = re.compile(
    r'^(?P<head>[ \t]*)throw\s+(?P<value>"(?:[^"\\\n]|\\.)*"\s*\+[^;\n]*);(?=[ \t]*$)', re.M)

NATIVE_FROM_CHAR_CODE = True

NATIVE_FROM_CHAR_CODE_RE = re.compile(r"(?<![\w.])String\.fromCharCode\(")

UINT_STRING_CONCATS = True

_UINT_MEMBERS: set[str] | None = None

def load_uint_members(names: set[str] | None = None) -> set[str]:
    global _UINT_MEMBERS
    if names is not None:
        _UINT_MEMBERS = set(names)
    if _UINT_MEMBERS is None:
        types: dict[str, set[str]] = {}
        scripts = ROOT / "src" / "as3" / VERSION / "scripts"
        for path in sorted(p for p in scripts.rglob("*.as") if p.relative_to(scripts).parts[0] != "bh"):
            for match in re.finditer(r"\bvar\s+(?!_loc\d+_)([A-Za-z_]\w*)\s*:\s*([\w.<>*]+)",
                                     path.read_text(encoding="utf-8")):
                types.setdefault(match.group(1), set()).add(match.group(2))
        _UINT_MEMBERS = {name for name, kinds in types.items() if kinds == {"uint"}}
    return _UINT_MEMBERS

FILE_CACHE_DIR = ROOT / "build" / "port-haxe" / "convert-file-cache"

FILE_CACHE_KEY = ""

TREE_CLASS_NAMES = ""

TREE_INT_PARAMS = ""

TREE_STRING_PARAMS = ""

CONVERT_KEY_FILE = ".convert-key"

CONVERT_WORKERS_ENV = "PORT_CONVERT_WORKERS"

def version_build_dir(version: str) -> Path:
    return ROOT / "build" / "port-haxe" / version

@lru_cache(maxsize=None)
def version_aliases(version: str) -> dict[str, str]:
    path = ROOT / "client" / "symbols" / f"{version}.aliases.json"
    if not path.exists():
        return {}
    return {e["alias"]: e["renamed"].split(".")[-1] for e in json.loads(path.read_text(encoding="utf-8"))["aliases"]}

def aliased_classes(version: str) -> set[str]:
    if version == "10.11":
        return set()
    known = version_aliases("10.11")
    return {alias for alias, renamed in version_aliases(version).items()
            if OBFUSCATED_CLASS_RE.fullmatch(renamed) and alias not in known}
