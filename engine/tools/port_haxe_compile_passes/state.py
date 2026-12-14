from __future__ import annotations

import os
from pathlib import Path
import re
import sys

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
from tools import workspace_paths

ROOT = workspace_paths.work_root()

PORT = workspace_paths.port_dir()

HAXE = ROOT / ".tools" / "haxe" / ("haxe.exe" if os.name == "nt" else "haxe")

RUNTIME = PORT / "runtime" / "haxe"

RUNTIME_FLASH = PORT / "runtime" / "haxe-flash"

RUNTIME_HL = PORT / "runtime" / "haxe-hl"

RUNTIME_PRIVATE = workspace_paths.data_runtime_dir()

GENERATED = ROOT / "build" / "port-haxe" / "10.11" / "src"

NATIVE_CONVERTED = ROOT / "build" / "port-haxe" / "10.11-native" / "converted"

NATIVE_GENERATED = ROOT / "build" / "port-haxe" / "10.11-native" / "src"

NATIVE_FIXES_KEY_FILE = ".native-fixes-key"

PORT_BUILD = ROOT / "build" / "port-haxe" / "10.11"

FULL_FLASH_SWF = PORT_BUILD / "BrawlhallaAir.haxe.swf"

RAW = True

BIFROST = False

BIFROST_TREE = workspace_paths.bifrost_build_dir() / "root"

TREE_KIND_FILE = "PORT_TREE_KIND.txt"

VERSION = "10.11"

def symbols_path() -> Path:
    return ROOT / "client" / "symbols" / f"{VERSION}.json"

def scripts_path() -> Path:
    return ROOT / "src" / "as3" / VERSION / "scripts"

def base_swf() -> Path:
    from tools import compare_methods

    if VERSION == "10.11":
        return compare_methods.base_swf()
    work = ROOT / "build" / "as3" / VERSION / "ffdec"
    aliased = work / "aliased.swf"
    return aliased if aliased.exists() else work / "renamed.swf"

FULL_FLASH_REPORT = PORT_BUILD / "method-compare.json"

FULL_FLASH_MARKDOWN = PORT_BUILD / "method-compare.md"

ORIGINAL_COMPARE_CACHE = PORT_BUILD / "original-compare-cache.pickle"

ORIGINAL_FACT_NAMES = (
    "SHADOWED", "CONSTS", "SLOT_TYPES", "CLASS_SLOT_TYPES", "CLASS_READ_SLOT_TYPES",
    "CLASS_INSTANCE_LITERAL_SLOTS",
    "ENUM_INSTANCE_CLASSES",
    "READ_SLOT_TYPES", "CTOR_PARAM_TYPES", "METHOD_PARAM_TYPES", "OWNER_METHOD_PARAM_TYPES",
    "OWNER_METHOD_FIXED_ARITIES", "METHOD_RETURNS",
    "CONSTRUCTIBLE_CLASSES", "MAP_BACKING_TYPES", "INTERFACE_METHOD_CALLS",
    "INTERFACE_METHOD_RETURNS", "PRIVATE_MEMBER_LOCALS", "PUBLIC_MEMBER_LOCALS",
    "FILE_PRIVATE_CLASS_LOCALS", "STATIC_TRAITS", "INSTANCE_TRAITS", "INERT_CLASSES",
)

GENERATED_STDLIB_DIRS = {Path("haxe")}

GENERATED_STDLIB_KEPT_DIRS = {Path("haxe") / "xml"}

GENERATED_STDLIB_FILES = {
    Path("EReg.hx"),
    Path("Type.hx"),
    Path("flash") / "Boot.hx",
    Path("flash") / "Lib.hx",
}

FULL_INCLUDE_MACRO = "include('', true, ['flash._std.*'], ['src'])"

FLASH_KEEP_MACRO = ("keep(null, ['haxe.ds.BalancedTree', 'haxe.ds.EnumValueMap', 'haxe.ds.StringMap', "
                    "'haxe.ds.IntMap', 'haxe.ds.ObjectMap'], false)")

ERROR_RE = re.compile(r"^(?P<file>.*?\.hx):(?P<line>\d+): characters? [^:]+ : (?P<message>.*)$")

PORT_CLASS_RE = re.compile(r"^class_(\d+)$")

OPENFL_SRC = ROOT / ".tools" / "haxelib" / "openfl" / "9,5,2" / "src"

LIME_SRC = ROOT / ".tools" / "haxelib" / "lime" / "8,3,2" / "src"

HL_FULL_INCLUDE_MACRO = "include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['src'])"

HL_MAIN = "port.runtime.NativeMain"
