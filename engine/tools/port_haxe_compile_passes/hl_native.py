from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from tools import as3_to_haxe, workspace_paths
from . import state
from .conversion_tables import as3_field_declarations
from .staging import copy_filtered_generated_tree, should_skip_generated_source, staged_text_cache

NET_GUARD_SITES: list[tuple[str, str, str, int, bool]] = [
    ("HttpCall.hx", r"\bnew URLLoader\(\)", "new port.runtime.net.GuardedURLLoader()", 1, False),
    ("TcpConnection.hx", r"\bnew Socket\(\)", "new port.runtime.net.GuardedSocket()", 1, False),
    ("UdpConnection.hx", r"\bnew DatagramSocket\(\)", "new port.runtime.net.GuardedDatagramSocket()", 1, False),
    ("Class_722.hx", r"\bnew NetStream\(", "new port.runtime.net.GuardedNetStream(", 1, True),
]

NET_CLASSES_RE = re.compile(
    r"\bnew (?:flash\.net\.|openfl\.net\.)?(URLLoader|URLStream|Socket|SecureSocket|XMLSocket|DatagramSocket|"
    r"NetStream|ServerSocket|LocalConnection)\(")

def apply_net_guard(target: Path, generated: Path, *, flash: bool) -> int:
    applied = 0
    for rel, pattern, replacement, expected, flash_only in NET_GUARD_SITES:
        if flash_only and not flash:
            continue
        path = target / rel
        text, found = re.subn(pattern, replacement, path.read_text(encoding="utf-8"))
        if found != expected:
            raise ValueError(f"network guard site in {rel} matched {found} times, expected {expected}")
        path.write_text(text, encoding="utf-8", newline="\n")
        applied += found
    unguarded = []
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists():
            continue
        for m in NET_CLASSES_RE.finditer(path.read_text(encoding="utf-8")):
            if not (m.group(1) == "NetStream" and not flash):
                unguarded.append(f"{rel.as_posix()}: {m.group(0)}")
    if unguarded:
        raise ValueError("unguarded network objects in the converted game: " + "; ".join(unguarded))
    return applied

def check_native_net_engine(target: Path) -> None:
    for rel, needle in ((Path("flash/net/Socket.hx"), "NetGuard.allowHost"),
                        (Path("flash/net/DatagramSocket.hx"), "NetGuard.allowHost"),
                        (Path("flash/net/URLLoader.hx"), "port.runtime.net.GuardedURLLoader"),
                        (Path("flash/net/SharedObject.hx"), "PortStorage.PREFIX"),
                        (Path("flash/filesystem/File.hx"), "PortStorage.FOLDER")):
        path = target / rel
        if not path.exists() or needle not in path.read_text(encoding="utf-8"):
            raise ValueError(f"the engine's {rel.as_posix()} lacks {needle}: the native build would be unguarded")

STORAGE_SITES: list[tuple[str, str, int]] = [
    (r"(?<![\w.])(?:flash\.filesystem\.)?File\.applicationStorageDirectory\b",
     "port.runtime.PortStorage.storageDirectory()", 9),
    (r"(?<![\w.])(?:flash\.net\.)?SharedObject\.getLocal\(", "port.runtime.PortStorage.getLocal(", 5),
    (r"(?<![\w.])(?:flash\.filesystem\.)?File\.userDirectory\b", "port.runtime.PortStorage.userDirectory()", 3),
    (r"(?<![\w.])(?:flash\.filesystem\.)?File\.documentsDirectory\b",
     "port.runtime.PortStorage.documentsDirectory()", 1),
]

def apply_port_storage(target: Path, generated: Path) -> int:
    applied = 0
    for pattern, replacement, expected in STORAGE_SITES:
        count = 0
        for path in sorted(target.rglob("*.hx")):
            rel = path.relative_to(target)
            if not (generated / rel).exists() or (state.RUNTIME / rel).exists():
                continue
            text, found = re.subn(pattern, replacement, path.read_text(encoding="utf-8"))
            if found:
                path.write_text(text, encoding="utf-8", newline="\n")
                count += found
        if count != expected:
            raise ValueError(f"storage site {pattern!r} matched {count} times, expected {expected}")
        applied += count
    return applied

HL_OPENFL_OWNED = {
    Path("flash/events/Event.hx"), Path("flash/events/ErrorEvent.hx"), Path("flash/events/IOErrorEvent.hx"),
    Path("flash/events/ProgressEvent.hx"), Path("flash/events/TextEvent.hx"),
}

FLASH_REFERENCE_RE = re.compile(r"\bflash((?:\.[a-z][A-Za-z0-9_]*)+)\.([A-Z][A-Za-z0-9_]*)\b")

_OPENFL_DECL_RE = re.compile(
    r"^\s*(?:@:[^\n]*\n\s*)*(?:(?:extern|final|private)\s+)*(?:class|interface|abstract|typedef|enum\s+abstract|enum)\s+"
    r"(\w+)(<[^>{(=]*>)?", re.M)

def _type_params(declaration: str) -> tuple[str, str]:
    if not declaration:
        return "", ""
    names = [part.split(":")[0].strip() for part in declaration.strip("<>").split(",")]
    joined = "<" + ", ".join(names) + ">"
    return joined, joined

def write_openfl_flash_shims(target: Path) -> tuple[int, list[str]]:
    for rel in HL_OPENFL_OWNED:
        (target / rel).unlink(missing_ok=True)
    referenced: set[tuple[str, str]] = set()
    for source in target.rglob("*.hx"):
        for match in FLASH_REFERENCE_RE.finditer(source.read_text(encoding="utf-8")):
            referenced.add((match.group(1)[1:], match.group(2)))
    (target / "flash").mkdir(exist_ok=True)
    (target / "flash" / "Vector.hx").write_text("package flash;\n\nimport Vector as RootVector;\n\n"
                                                "typedef Vector<T> = RootVector<T>;\n",
                                                encoding="utf-8", newline="\n")
    shims = 1
    missing = []
    for package, name in sorted(referenced):
        rel = Path("flash", *package.split("."), f"{name}.hx")
        if (target / rel).exists():
            continue
        openfl_file = state.OPENFL_SRC / "openfl" / Path(*package.split(".")) / f"{name}.hx"
        if not openfl_file.exists():
            missing.append(f"flash.{package}.{name}")
            continue
        params = ""
        for decl in _OPENFL_DECL_RE.finditer(openfl_file.read_text(encoding="utf-8")):
            if decl.group(1) == name:
                params = decl.group(2) or ""
                break
        shim_params, args = _type_params(params)
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f"package flash.{package};\n\ntypedef {name}{shim_params} = openfl.{package}.{name}{args};\n",
                       encoding="utf-8", newline="\n")
        shims += 1
    return shims, missing

HL_ADAPTATIONS: list[tuple[str, str, str, int | tuple[int, int], str]] = [
    ("AGALMiniAssembler.hx", r"(?m)^(.*new Register\(.*?)\b(\d+)\.0\b(.*)$", r"\1\2\3", 9,
     "integral Float literals (restored pushdouble shape) passed to Register's UInt parameter; native UInt takes no "
     "Float, the value is the same integer"),
    ("Class_91.hx", r"_loc3_\.getData\(\)\.writeBytes\(param1,0,param1\.length\);",
     "_loc3_.blit(0,param1,0,param1.length);", 1,
     "haxe.io.Bytes.getData() is a ByteArray only on Flash; copying the ByteArray into the Bytes is a blit natively "
     "(OpenFL's ByteArray is Bytes there)"),
    ("Class_49.hx", r'untyped __global__\["parseFloat"\]\(param1\)', "Std.parseFloat(param1)", 1,
     "the game's ``Std.parseFloat`` (class_49) calls AVM2's global ``parseFloat`` (``findpropstrict parseFloat``); "
     "natively Haxe's own Std.parseFloat is the same leading-number parse (NaN when there is none)"),
    ("*", r"\+ \(untyped ([A-Za-z_$][\w$.]*)\)", r"+ Std.string(\1)", 33,
     "string concatenation operands the converter leaves untyped so Flash emits the original's plain ``add`` "
     "(``untype_string_concat_operands``); HashLink cannot add an untyped number to a String"),
    ("*", r"\(cast (Context3D(?:TextureFormat|Profile)\.[A-Z_0-9]+) : String\)", r"(\1 : String)", 19,
     "Stage3D enum constants stored as Strings (the original's ``getlex``/``coerce_s`` of Flash's String constants); "
     "OpenFL's native constants are Int-backed abstracts whose ``@:to String`` gives Flash's strings ('bgra', "
     "'standardExtended'), an unsafe cast does not ('Can't cast i32 to String' in class_582's static init)"),
    ("Class_582.hx", r'requestContext3D\("auto",cast (Class_582\.var_10802)\)',
     r'requestContext3D("auto",(\1 : flash.display3D.Context3DProfile))', 1,
     "the profile string passed back to ``Stage3D.requestContext3D`` (Flash takes a String); OpenFL's native "
     "profile is an Int-backed abstract with ``@:from String``, an unsafe cast is not ('Can't cast String to i32')"),
    ("Class_84.hx", r"createRectangleTexture\(var_7160,var_2831,cast param4,false\)",
     "createRectangleTexture(var_7160,var_2831,(param4 : flash.display3D.Context3DTextureFormat),false)", 2,
     "the texture format string (Flash's ``Context3DTextureFormat`` values are Strings) passed to "
     "``createRectangleTexture``; OpenFL's native format is an Int-backed abstract with ``@:from String``"),
    ("bh/platform/Hook.hx", r"\bhandler\.apply\(null,", "Reflect.callMethod(null,handler,", (3, 0),
     "AS3 ``Function.apply(thisArg, args)`` on a hook handler; a native Haxe closure has no ``apply`` field "
     "('Invalid field access' in Hook.filter from GameApp.onInvoke), ``Reflect.callMethod`` is the same call"),
    ("*", r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.hasOwnProperty\(", r"port.runtime.As3.hasOwnPropertyValue(\1,", (6, 3),
     "AS3 ``Object.hasOwnProperty`` called on an untyped value (the game's Reflect.hasField, class_103; three mods); "
     "native objects have no such method ('Null access' in class_103.method_5626 from SavedData.getUint)"),
    ("*", r"(?m)^([ \t]*(?:public |private |protected )(?:static )?var [A-Za-z_]\w*:Float);", r"\1 = Math.NaN;",
     (560, 560),
     "AS3 ``Number`` fields without an initializer start as NaN (AVM2's slot default); HashLink's Float fields start "
     "at 0, so the original's NaN-guarded code runs (class_694.method_7176: ``var_1144 < 1`` is false for NaN, "
     "true for 0, and calls the never-set easing function: 'Null access' entering Training). Flash keeps NaN"),
    ("*", r"\bcast 4294967295\b(?!\.)", "cast -1", (21, 21),
     "``uint(-1)`` defaults written as ``cast 4294967295`` (a Float literal in Haxe): Flash stores the uint, HashLink "
     "converts the double to its 32-bit Int with saturation, giving -2147483648 (class_714's ``param2``: 'index "
     "-2147483648 is out of range' in class_256.method_1791 at match start). -1 has the same 32 bits"),
    ("*", r"(?<![\w.])([A-Za-z_]\w*\.graphics\.readGraphicsData\((?:true|false)?\))",
     r"(\1 : Vector<flash.display.IGraphicsData>)", (4, 4),
     "``Graphics.readGraphicsData`` returns OpenFL's own ``openfl.Vector`` natively, which the game's ``Vector`` "
     "converts only where the target is typed. ``class_176.method_6868`` keeps it in an untyped local (FFDec's "
     "``:* = null as Vector.<IGraphicsData>``), and HashLink reads OpenFL's ``length`` getter as 0 through "
     "``Dynamic``. Its colour-swap loop then never ran, and fighters kept their default colours under any scheme. "
     "Every call converts explicitly; for typed targets this is the same conversion"),
    ("*", r"\.drawGraphicsData\(([A-Za-z_]\w*)\)", r".drawGraphicsData((\1 : Vector<flash.display.IGraphicsData>))",
     (1, 1),
     "(same) the swapped result goes back to ``Graphics.drawGraphicsData``, which natively takes OpenFL's vector; from "
     "the untyped local the game's ``Vector`` failed the cast ('Can't cast port.runtime.AS3Vector to "
     "openfl._Vector.ObjectVector'). The typed argument converts through ``Vector``'s ``@:to``"),
    ("*", r"(?<![\w.])([A-Za-z_]\w*\.getVector\([A-Za-z_]\w*\.rect\))", r"(\1 : Vector<UInt>)", (3, 3),
     "(same) ``BitmapData.getVector`` (all three sites are typed already; converted explicitly like the above)"),
    ("*", r"(?<![\w.])Type\.createInstance\(", "port.runtime.As3.createInstance(", (7, 6),
     "AS3 ``new cls()`` on a class value (``construct``): natively a loaded SWF's symbol class is the runtime's "
     "``SymbolClass`` (``port.runtime.swf``), whose instance is built from the SWF's timeline, which std "
     "``Type.createInstance`` cannot do (it only allocates the HashLink type); other classes go to it unchanged"),
    ("Class_73.hx", r"public static var var_12273:Array<Dynamic>;",
     "public static var var_12273:port.runtime.SparseArray;", 1,
     "class_73's collision table, keyed by the collision colour (``method_2445(16777215, 4, ...)`` in GameApp): an "
     "AS3 Array that AVM2 keeps sparse. A Haxe Array is dense: 16.7M slots, a 191 MB block. "
     "``port.runtime.SparseArray`` is an IntMap with the Array's index reads and writes"),
    ("BootDocument.hx", r"Class_73\.var_12273 = \[\];", "Class_73.var_12273 = new port.runtime.SparseArray();", 1,
     "(same) the table's ``[]`` initializer"),
    ("Class_74.hx", r"port\.runtime\.As3\.index\(Class_73\.var_12273, param4\)", "Class_73.var_12273[param4]", 1,
     "(same) the table's one read; a key never written reads null as before (``uint(undefined)`` is 0)"),
]

HL_LIBRARY_PATCHES: list[tuple[str, str, str, int, str]] = [
    ("openfl/display/DisplayObject.hx", r"stack\[i - j - 1\]\.__dispatch\(event\);",
     "stack[i - j - 1].__dispatch(event);\n\t\t\t\t\tif (event.__isCanceled) break;", 1,
     "stopPropagation during the capture phase ends the dispatch after the current object, as in AIR: OpenFL kept "
     "capturing through the remaining ancestors (driver ``eventorder``, 2026-10-17, case 2)"),
    ("openfl/display/DisplayObject.hx", r"(\t\tevent\.eventPhase = AT_TARGET;\r?\n\r?\n\t\treturn __dispatchEvent\(event\);)",
     "\t\tif (event.__isCanceled) return !event.isDefaultPrevented();\n\\1", 1,
     "... and never reaches the target: OpenFL ran the target's listeners after a capture listener had stopped the "
     "event (case 2)"),
    ("openfl/display/Stage.hx",
     r"(var dispatchers = DisplayObject\.__broadcastEvents\.get\(event\.type\);\r?\n\r?\n\t\t\tfor \(dispatcher in dispatchers)\)",
     r"\1.copy())", 1,
     "a frame broadcast (enterFrame, exitFrame, ...) goes to the objects listening when it starts: OpenFL walked the "
     "live list, so an object that began listening during enterFrame got that frame's event too; AIR's doesn't "
     "(driver ``eventorder``, 2026-10-17)"),
    ("openfl/display/Stage.hx", r"dispatcher\.__dispatch\(event\);", "dispatcher.__dispatch(event.clone());", 2,
     "each object of a frame broadcast gets its own event, as in AIR: OpenFL passed one event object to all of "
     "them, so ``event.target`` read the first object (the stage for enterFrame) in every listener (driver "
     "``eventorder``, 2026-10-17)"),
    ("openfl/utils/ByteArray.hx", r"(#if lime\r?\n\t\t)#if js(\r?\n\t\tif \(__allocated > __length\))",
     r"\1#if (js || hl)\2", 2,
     "compress()/uncompress() trim the buffer to its length first only on JS; natively they (de)compress the whole "
     "allocation, so a ByteArray grown by writes compresses its unused capacity too (zlib's inflate happens to "
     "ignore the trailing bytes, compress does not)"),
    ("openfl/utils/ByteArray.hx", r"var int64:Int64 = FPHelper\.doubleToI64\(value\);",
     "var int64:Int64 = value != value ? Int64.make(0x7FFFFFFF, 0xE0000000) : FPHelper.doubleToI64(value);", 1,
     "``writeDouble(NaN)``: AIR writes NaN as 7FFFFFFF E0000000 (a float32 NaN widened), HashLink's NaN is x86's "
     "FFF8000000000000. The game's rollback checkpoints (``class_362``, a NaN field at byte 332) differed from AIR's "
     "in every checkpoint of a replay (P8 parity, driver ``replay``); the value is the same NaN either way"),
    ("openfl/system/ApplicationDomain.hx", r"Type\.resolveClass\(name\)",
     "port.runtime.swf.SwfSymbols.resolve(this, name)", 2,
     "``getDefinition``/``hasDefinition`` resolve only compiled Haxe classes natively; a loaded SWF's symbols "
     "(registered by the runtime's SwfLoader) resolve first, in the domain and its parents as in AVM2"),
    ("openfl/text/Font.hx", r"(public static function registerFont\(font:Dynamic\):Void\r?\n\t\{\r?\n)",
     r"\1\t\tfont = port.runtime.swf.SwfSymbols.fontOf(font);\n\t\tif (font == null) return;\n", 1,
     "a loaded SWF's font symbol (``SwfSymbols``' class value) registers its ``DefineFont3`` glyphs as a TrueType "
     "font natively (``SwfFont``); OpenFL would ``Type.createInstance`` the class, which has no Font constructor"),
    ("openfl/display3D/textures/RectangleTexture.hx", r"\t\tuploadFromTypedArray\(image\.data\);",
     "\t\tif (image.buffer.width > __width || image.buffer.height > __height)\n"
     "\t\t{\n"
     "\t\t\t// port: AIR uploads the source's top-left texture-sized region (docs/port-handfixes.md).\n"
     "\t\t\tif (image.buffer.width >= __width && image.buffer.height >= __height)\n"
     "\t\t\t{\n"
     "\t\t\t\t// port: read the region in place (GL_UNPACK_ROW_LENGTH = the source's width) instead of a copy per upload.\n"
     "\t\t\t\tvar gl = __context.gl;\n"
     "\t\t\t\tgl.pixelStorei(0x0CF2, image.buffer.width);\n"
     "\t\t\t\tuploadFromTypedArray(image.data);\n"
     "\t\t\t\tgl.pixelStorei(0x0CF2, 0);\n"
     "\t\t\t\treturn;\n"
     "\t\t\t}\n"
     "\t\t\tvar stride = image.buffer.width * 4, row = __width * 4;\n"
     "\t\t\tvar copy = row < stride ? row : stride;\n"
     "\t\t\tvar rows = __height < image.buffer.height ? __height : image.buffer.height;\n"
     "\t\t\tvar out = new lime.utils.UInt8Array(row * __height);\n"
     "\t\t\tvar src = image.data;\n"
     "\t\t\tfor (y in 0...rows) out.buffer.blit(y * row, src.buffer, src.byteOffset + y * stride, copy);\n"
     "\t\t\tuploadFromTypedArray(out);\n"
     "\t\t\treturn;\n"
     "\t\t}\n"
     "\t\tuploadFromTypedArray(image.data);", 1,
     "the game makes each animation/stage-art texture at its ``scrollRect`` size and uploads the shared atlas canvas "
     "it was drawn on (128x128/256x256, ``class_626.method_3009``); AIR takes the source's top-left texture-sized "
     "region, OpenFL handed the whole buffer to ``texImage2D`` with the texture's width, so rows sheared into "
     "stripes"),
    ("openfl/display/Graphics.hx",
     r"(private function __readGraphicsData\(graphicsData:Vector<IGraphicsData>)\):Void(\r?\n\t\{\r?\n)",
     r"\1, ?transform:Matrix):Void\2\t\tvar portStart = graphicsData.length;\n", 1,
     "``readGraphicsData(true)`` (class_176's colour swap): AIR returns every child's paths in the queried "
     "object's space, with the children's transforms applied; OpenFL read each child's commands untransformed. "
     "The graphics' own reader takes the child's concatenated matrix"),
    ("openfl/display/Graphics.hx",
     r"(\r?\n\t\tif \(path != null\)\r?\n\t\t\{\r?\n\t\t\tgraphicsData\.push\(path\);\r?\n\t\t\})(\r?\n\t\})",
     r"\1\n\t\tif (transform != null) port.runtime.swf.GraphicsDataTransform.apply(graphicsData, portStart, "
     r"transform);\2", 1,
     "(same) the paths, gradient and bitmap fill matrices read from a child are mapped by its matrix"),
    ("openfl/display/DisplayObject.hx",
     r"(private function __readGraphicsData\(graphicsData:Vector<IGraphicsData>, recurse:Bool)\):Void"
     r"(\r?\n\t\{\r?\n\t\tif \(__graphics != null\)\r?\n\t\t\{\r?\n\t\t\t)__graphics\.__readGraphicsData\(graphicsData\);",
     r"\1, ?transform:Matrix):Void\2__graphics.__readGraphicsData(graphicsData, transform);", 1,
     "(same) passes the matrix down"),
    ("openfl/display/DisplayObjectContainer.hx",
     r"(private override function __readGraphicsData\(graphicsData:Vector<IGraphicsData>, recurse:Bool)\):Void"
     r"(\r?\n\t\{\r?\n\t\t)super\.__readGraphicsData\(graphicsData, recurse\);",
     r"\1, ?transform:Matrix):Void\2super.__readGraphicsData(graphicsData, recurse, transform);", 1,
     "(same) the container's own graphics in the queried space"),
    ("openfl/display/DisplayObjectContainer.hx", r"\t\t\t\tchild\.__readGraphicsData\(graphicsData, recurse\);",
     "\t\t\t\tif (!child.visible) continue; // port: AIR leaves non-visible objects out\n"
     "\t\t\t\tvar portMatrix = child.transform.matrix;\n"
     "\t\t\t\tif (transform != null) portMatrix.concat(transform);\n"
     "\t\t\t\tchild.__readGraphicsData(graphicsData, recurse, portMatrix);", 1,
     "(same) each child is read with its matrix concatenated to its parent's; non-visible children are left out "
     "(AIR's documented behaviour)"),
    ("openfl/display/DisplayObject.hx", r"(\t@:noCompletion private var __cacheAsBitmap:Bool;)",
     r"\1\n\t@:noCompletion public var __portFields:Dynamic; // port: As3.dyn's field store"
     r"\n\t@:noCompletion public var __portTimelineNames:Dynamic; // port: the timeline's named children (SwfTimeline)", 1,
     "the fields AS3's dynamic MovieClip takes without declaring them (``As3.dyn``: the converter's dynamic clip "
     "fields, a symbol's ``a`` palette) are kept on the display object itself; a global identity map kept every "
     "such clip alive for the whole session (no measured heap difference: the game keeps those clips itself)"),
    ("openfl/display/DisplayObject.hx", r"(\t@:noCompletion private var __name:String;)",
     r"\1\n\t@:noCompletion private var __portInstance:Int; // port: the number of the default name, made on first read",
     1,
     "the default ``instanceN`` name is built when first read, with the number it got at construction "
     "(the same name as before); most objects are renamed by their placement or never read, and the eager strings "
     "were among the small blocks pinning nearly empty GC pages"),
    ("openfl/display/DisplayObject.hx", r"\t\tname = \"instance\" \+ \(\+\+__instanceCount\);",
     "\t\t__portInstance = ++__instanceCount;", 1, "(same) the number only"),
    ("openfl/display/DisplayObject.hx",
     r"(private function get_name\(\):String\r?\n\t\{\r?\n)(\t\treturn __name;)",
     r'\1\t\tif (__name == null && __portInstance != 0) __name = "instance" + __portInstance;\n\2', 1,
     "(same) the name on first read"),
    ("openfl/display/DisplayObject.hx",
     r"(private function set_name\(value:String\):String\r?\n\t\{\r?\n)(\t\treturn __name = value;)",
     r"\1\t\t__portInstance = 0;\n\2", 1, "(same) a set name replaces it"),
    ("openfl/display3D/Context3D.hx",
     r"(public function setProgramConstantsFromVector\(programType:Context3DProgramType, firstRegister:Int, )"
     r"data:Vector<Float>(, numRegisters:Int = -1\):Void\r?\n\t\{\r?\n\t\tif \(numRegisters == 0\) return;\r?\n\r?\n"
     r"\t\tif \(__state\.program != null && __state\.program\.__format == GLSL\) \{\}\r?\n\t\telse\r?\n\t\t\{\r?\n)",
     r"\1data:Dynamic\2"
     "\t\t\tif (Std.isOfType(data, port.runtime.AS3Vector))\n"
     "\t\t\t{\n"
     "\t\t\t\t// port: the game's Vector.<Number> store, read in place (OpenFL's loop below, same values)\n"
     "\t\t\t\tvar portData:port.runtime.AS3Vector = cast data;\n"
     "\t\t\t\tvar portLength = portData.getLength();\n"
     "\t\t\t\tif (numRegisters == -1) numRegisters = (portLength >> 2);\n"
     "\t\t\t\tvar portVertex = (programType == VERTEX);\n"
     "\t\t\t\tvar portDest = portVertex ? __vertexConstants : __fragmentConstants;\n"
     "\t\t\t\tvar portIndex = firstRegister * 4;\n"
     "\t\t\t\tfor (i in 0...numRegisters * 4)\n"
     "\t\t\t\t{\n"
     "\t\t\t\t\tvar portValue:Float = i < portLength ? portData.floatAt(i) : 0.0;\n"
     "\t\t\t\t\tportDest[portIndex++] = portValue;\n"
     "\t\t\t\t}\n"
     "\t\t\t\tif (__state.program != null) __state.program.__markDirty(portVertex, firstRegister, numRegisters);\n"
     "\t\t\t\treturn;\n"
     "\t\t\t}\n", 1,
     "the game's ``Vector.<Number>`` (``port.runtime.AS3Vector``) is read in place; its conversion to "
     "an OpenFL vector copied it at every call (``class_318.method_6254``: six calls per drawn quad, a third of "
     "a match's allocations by bytes, ``data/tools/port_track_summary.py``), and the collections those allocations cause "
     "are the match's frame spikes (the soak's ``--gc-off-in-matches``)"),
    ("openfl/display3D/Context3D.hx", r"(\t\t\tvar dest = isVertex \? __vertexConstants : __fragmentConstants;\r?\n"
     r"\t\t\t)var source = data;", r"\1var source:Vector<Float> = data;", 1,
     "(same) OpenFL's own path, for an OpenFL vector, keeps its type"),
    ("openfl/events/EventDispatcher.hx", r"\blistener\.callback\(event\);",
     "#if port_slow_listeners port.runtime.SlowListeners.call(listener.callback, event) #else "
     "listener.callback(event) #end;", 4,
     "diagnostic only, off by default: with ``-D port_slow_listeners`` each listener call is timed and slow ones "
     "are logged (``SlowListeners``); without it the code is OpenFL's"),
    ("openfl/display/BitmapData.hx", r"(\r?\n)(\t\t\t)__drawCairo\(source, renderer\);",
     r"\1\2var portStarted = Sys.time();\1"
     r"\2port.runtime.RasterRelease.begin();\1\2try __drawCairo(source, renderer) catch (e:haxe.Exception) {\1"
     r"\2\tport.runtime.RasterRelease.end();\1\2\tthrow e;\1\2}\1\2port.runtime.RasterRelease.end();\1"
     r"\2port.runtime.SlowRasters.drawn(source, this, portStarted, matrix, colorTransform);", 1,
     "a Cairo ``draw`` of an object off the stage keeps no raster per shape afterwards, as in AIR "
     "(``port.runtime.RasterRelease``; the game's clip caches kept every drawn shape's bitmap, ~11 MB per match). "
     "a slow draw is logged (``SlowRasters.drawn``) and every draw counted (``DrawStats``)"),
    ("openfl/display/BitmapData.hx",
     r"(#if \(\(js && html5\) \|\| lime_cairo\)\r?\n\t\t\tif \(colorTransform != null)\)",
     r"\1 && !colorTransform.__isDefault(false))", 1,
     "fidelity: with any colour transform, even the identity the game passes (``class_176.method_2658``'s "
     "``transform.colorTransform``, the Image Render Tool's composite), OpenFL's Cairo ``draw`` first drew the source "
     "unscaled and unsmoothed into a copy and then scaled that copy by the matrix: the bones were rasterised at "
     "1/1.4 of their size with nearest sampling and enlarged (dotted thin lines). An identity transform changes no "
     "colour, so the source is drawn once with its full matrix, as Flash draws it"),
    ("openfl/filters/GlowFilter.hx", r"(\r?\n)(\t\t// TODO: Support knockout, inner)",
     r"\1\t\tif (true) return port.runtime.FlashFilters.glow(bitmapData, sourceBitmapData, sourceRect, destPoint, "
     r"__color, __alpha, __blurX, __blurY, __strength, __quality, __inner, __knockout);\1\2", 1,
     "filters as AIR computes them (``port.runtime.FlashFilters``, fitted pixel for pixel to AIR's output): OpenFL's "
     "software glow used Lime's stack blur, which ignores ``strength`` and spreads wider, so the menus' crisp text "
     "outlines (blur 3, strength 10) came out blurry (owner, 2026-10-17)"),
    ("openfl/filters/DropShadowFilter.hx", r"(\r?\n)(\t\t// TODO: Support knockout, inner)",
     r"\1\t\tif (true) return port.runtime.FlashFilters.glow(bitmapData, sourceBitmapData, sourceRect, destPoint, "
     r"__color, __alpha, __blurX, __blurY, __strength, __quality, __inner, __knockout, "
     r"__distance * Math.cos(__angle * Math.PI / 180), __distance * Math.sin(__angle * Math.PI / 180), __hideObject);\1\2", 1,
     "(same) a drop shadow is the glow moved by its exact distance and angle (OpenFL truncated them to whole pixels)"),
    ("openfl/filters/GlowFilter.hx", r"__preserveObject = true;", "__preserveObject = false;", 1,
     "(same) ``FlashFilters`` composites the object itself (inner glows draw over it, knockouts remove it)"),
    ("openfl/filters/DropShadowFilter.hx", r"__preserveObject = true;", "__preserveObject = false;", 1, "(same)"),
    ("openfl/filters/BlurFilter.hx", r"(\t\t#if lime\r?\n\t\tvar time = Timer\.stamp\(\);)",
     r"\t\tif (true) return port.runtime.FlashFilters.blur(bitmapData, sourceBitmapData, sourceRect, destPoint, __blurX, "
     r"__blurY, __quality);\n\1", 1, "(same) Flash's box blur"),
    ("openfl/display/BitmapData.hx", r"var lastBitmap = filter\.__applyFilter\(bitmapData2, this, sourceRect, destPoint\);",
     "var lastBitmap = filter.__applyFilter(bitmapData2, sourceBitmapData, sourceRect, destPoint);", 1,
     "``applyFilter`` filters its source, as Flash's does (OpenFL filtered the destination)"),
    ("openfl/display/BitmapData.hx", r"bitmapData3\.copyPixels\(this, rect, destPoint\);",
     "bitmapData3.copyPixels(sourceBitmapData, sourceRect, destPoint);", 1, "(same) and keeps the source to draw over"),
    ("openfl/display/DisplayObjectRenderer.hx",
     r"__shouldCacheHardware\(displayObject, null\) == false #else true #end\)",
     "__shouldCacheHardware(displayObject, null) == false || displayObject.__filters != null #else true #end)", 1,
     "every filtered object takes the software filter path (``FlashFilters``); the GL path's shader filters are "
     "OpenFL's own blur, not Flash's"),
    ("openfl/display/DisplayObject.hx",
     r"(\t\tvar bounds = new Rectangle\(\);\r?\n\t\t__getBounds\(bounds, matrix\);)",
     r"\1\n\t\tport.runtime.Twips.snap(bounds);", 1,
     "bounds in twips as in Flash (``port.runtime.Twips``): the game lays screens out from them, and float residue "
     "flipped the Training legend select from AIR's 7 rows of 23 to 6 of 26 (owner, 2026-10-17)"),
    ("openfl/display/DisplayObject.hx", r"var width = rect\.width;",
     "port.runtime.Twips.snap(rect);\n\t\tvar width = rect.width;", 1, "(same) ``width``"),
    ("openfl/display/DisplayObject.hx", r"var height = rect\.height;",
     "port.runtime.Twips.snap(rect);\n\t\tvar height = rect.height;", 1, "(same) ``height``"),
    ("openfl/display/DisplayObject.hx", r"(\t\tmatrix\.identity\(\);\r?\n\r?\n\t\t__getBounds\(rect, matrix\);)",
     r"\1\n\t\tport.runtime.Twips.snap(rect);", 2,
     "(same) setting ``width``/``height`` scales by the twip-rounded size, as Flash does"),
    ("openfl/display/DisplayObjectContainer.hx",
     r"if \(__children\[i\]\.__hitTest\(x, y, shapeFlag, null, true, cast __children\[i\]\)\)",
     "if (__children[i].__hitTest(x, y, shapeFlag, null, mouseChildren, cast __children[i]))", 1,
     "mouse targets as in Flash: a container with ``mouseChildren = false`` is the target when any visible descendant's "
     "shape is hit, whatever the descendants' own mouse flags; OpenFL tested them as interactive objects, so a child "
     "with its mouse off (the map tiles' ``am_Holder`` picture) hid the tile from the pointer: no hover select "
     "on the map vote (owner, 2026-10-17)"),
    ("openfl/display/_internal/CairoShape.hx",
     r"(\n\t\t\t\trenderer\.applyMatrix\(renderTransform, cairo\);\r?\n)",
     r"\1\t\t\t\tport.runtime.RasterRelease.snapPaint(shape, cairo);\n", 1,
     "(same) a grid-fitted text raster painted inside ``BitmapData.draw`` at a fractional offset lands on whole pixels "
     "(``RasterRelease.snapPaint``) instead of being resampled"),
    ("openfl/display/_internal/CairoTextField.hx",
     r"(\t\tmatrix\.scale\(pixelRatio, pixelRatio\);\r?\n)",
     r"\1\t\tport.runtime.RasterRelease.snapText(textField, matrix);\n", 1,
     "fidelity: advanced antialiasing with pixel grid fit puts the text on whole device pixels, as Flash does "
     "(AIR's glyphs do not move with a fractional field position); OpenFL drew the sub-pixel remainder into the "
     "glyphs, which softened them (``RasterRelease.snapText``)"),
    ("openfl/display/_internal/CairoTextField.hx",
     r"new CairoGlyph\(position\.glyph, x \+ position\.offset\.x \+ 0\.5, y - position\.offset\.y \+ 0\.5\)",
     "new CairoGlyph(position.glyph, x + position.offset.x + port.runtime.RasterRelease.textDx, "
     "y - position.offset.y + port.runtime.RasterRelease.textDy)", 1,
     "fidelity: where glyphs sit against their layout positions (OpenFL's half pixel), fitted against AIR's with the "
     "driver's ``textdump`` (``RasterRelease.textDx``/``textDy``)"),
    ("openfl/display/_internal/CairoTextField.hx",
     r"(\t+)cairo\.showGlyphs\(glyphs\);(\r?\n\t+#end)",
     r"\1if (!port.runtime.TextPaths.show(cairo, font, size, glyphs, textEngine.antiAliasType == ADVANCED)) "
     r"cairo.showGlyphs(glyphs);\2", 1,
     "fidelity: normal-antialiased text in a SWF font is filled from its glyph outlines with the 4x4-sample "
     "rasteriser, as Flash fills it (AIR's normal text has Flash's 16 coverage levels; FreeType's hinted glyph "
     "rasters have 256 and move edges); ``TextPaths``, ``BH_PORT_TEXT_PATHS``"),
    ("openfl/text/_internal/TextEngine.hx",
     r"(\r?\n)(\t\t#if lime_switch\r?\n\t\tif \(name != null && name\.indexOf)",
     r"\1\t\tvar portFont = port.runtime.swf.SwfFonts.find(name);\n"
     r"\t\tif (portFont != null && @:privateAccess portFont.__initialize()) return portFont;\n\n\2", 1,
     "fonts embedded in loaded SWFs resolve by name as in Flash (``SwfFonts``), after the class-registered fonts and "
     "before a system font file of that name: the key hints' \"Eras Bold ITC\" drew nothing"),
    ("openfl/text/_internal/TextEngine.hx",
     r"currentTextHeight = Math\.ceil\(group\.offsetY - 2 \+ group\.ascent \+ group\.descent\);",
     "currentTextHeight = group.offsetY - 2 + group.ascent + group.descent;", 1,
     "text height as AIR's: not rounded up to whole pixels (AIR's ``textHeight`` 28.2, OpenFL's 29; the game's "
     "fit-to-box code, ``textHeight + 6.5 <= height``, then took a size smaller: the Code of Conduct titles 20 vs 21)"),
    ("openfl/text/_internal/TextEngine.hx", r"var widthValue = 0\.0, heightValue = 0, maxHeightValue = 0;",
     "var widthValue = 0.0, heightValue = 0.0, maxHeightValue = 0.0;", 1,
     "(same) line heights are not rounded up either, so lines are spaced as AIR spaces them"),
    ("openfl/text/_internal/TextEngine.hx", r"(\t\t\t)heightValue = Math\.ceil\(ascent \+ descent \+ leading\);(\r?\n\r?\n\t\t\tif \(heightValue > maxHeightValue\))",
     r"\1heightValue = ascent + descent + leading;\2", 1, "(same)"),
    ("openfl/text/_internal/TextLayout.hx",
     r"(\t\t\t\t\tlastCluster = info\.cluster;\r?\n\t\t\t\t\}\r?\n)",
     r"\1\t\t\t\tvar portExact = port.runtime.swf.SwfFonts.advances(font);\n"
     r"\t\t\t\tif (portExact != null) for (p in positions) {\n"
     r"\t\t\t\t\tvar g:Int = p.glyph;\n"
     r"\t\t\t\t\tif (g > 0 && g < portExact.length) p.advance.x = port.runtime.swf.SwfFonts.twipAdvance(portExact[g] * size) + letterSpacing;\n"
     r"\t\t\t\t}\n", 1,
     "text width as AIR's: a font made from SWF data lays out at its glyphs' exact advances "
     "(``SwfFonts.advances``); HarfBuzz's are FreeType's, hinted to whole pixels, which made text up to 8% wider "
     "than AIR's (the main menu's 10-px descriptions 264 vs 245 px), and the game's fit-to-box code then shrank titles; "
     "each advance floored to whole twips as Flash does (``SwfFonts.twipAdvance``, fitted with the driver's ``textdump``)"),
    ("openfl/display/DisplayObjectRenderer.hx",
     r"(\t+)displayObject\.__cacheBitmapData\.__drawGL\(displayObject, childRenderer\);",
     r"\1port.runtime.RasterCache.cacheBitmapDepth++;\n"
     r"\1displayObject.__cacheBitmapData.__drawGL(displayObject, childRenderer);\n"
     r"\1port.runtime.RasterCache.cacheBitmapDepth--;", 1,
     "``RasterCache`` knows when a raster is made for a ``cacheAsBitmap``/filter bitmap (the menu's roster "
     "icons, rebuilt after every match), so ``BH_PORT_RASTER_CACHE_SCOPE=cachebitmap`` can keep only those"),
    ("openfl/display3D/textures/TextureBase.hx", r"(\t@:noCompletion private var __width:Int;)",
     r"\1\n\t// port: texture counters (driver ``caches``): live textures and their bytes, all created, how many"
     r" came from BitmapData.getTexture and how many BitmapData.dispose dropped without deleting\n"
     r"\tpublic static var __portLive:Int = 0;\n\tpublic static var __portLiveBytes:Float = 0;\n"
     r"\tpublic static var __portCreated:Int = 0;\n\tpublic static var __portFromBitmap:Int = 0;\n"
     r"\tpublic static var __portDropped:Int = 0;\n"
     r"\tpublic static var __portPackedBytes:Float = 0;\n\tpublic var __portPacked:Bool = false;", 1,
     "the GL driver keeps a copy of every texture in the process (``glprobe``), so the "
     "textures the game and OpenFL hold are counted"),
    ("openfl/display3D/textures/TextureBase.hx", r"(\t\t__textureID = gl\.createTexture\(\);)",
     r"\1\n\t\t__portLive++;\n\t\t__portCreated++;", 1, "(same) a texture made"),
    ("openfl/display3D/textures/TextureBase.hx", r"(\t\tif \(__textureID != null\)\r?\n\t\t\{\r?\n)(\t\t\tgl\.deleteTexture\(__textureID\);)",
     r"\1\t\t\t__portLive--;\n\t\t\t__portLiveBytes -= __width * __height * 4.0;\n"
     r"\t\t\tif (__portPacked) __portPackedBytes -= __width * __height * 4.0;\n\2", 1, "(same) a texture deleted"),
    ("openfl/display3D/textures/RectangleTexture.hx", r"(\t\t__height = height;)",
     r"\1\n\t\tTextureBase.__portLiveBytes += width * height * 4.0;\n"
     r"\t\tif (format == 'bgraPacked4444') { __portPacked = true; TextureBase.__portPackedBytes += width * height * 4.0; }",
     1, "(same) its bytes (RGBA, one level), and those the game asked for as BGRA_PACKED (16 bits a pixel in AIR)"),
    ("openfl/display3D/textures/Texture.hx", r"(\t\t__height = height;)",
     r"\1\n\t\tTextureBase.__portLiveBytes += width * height * 4.0;", 1, "(same) its bytes (RGBA, first level)"),
    ("openfl/display/BitmapData.hx",
     r"(\t\t\t__texture = context\.createRectangleTexture\(width, height, BGRA, false\);)",
     r"\1\n\t\t\topenfl.display3D.textures.TextureBase.__portFromBitmap++;", 1,
     "(same) a display-list bitmap's texture"),
    ("openfl/display/BitmapData.hx", r"(\r?\n)(\t\t__texture = null;)",
     r"\1\t\tif (__texture != null && @:privateAccess __texture.__textureID != null)"
     r" openfl.display3D.textures.TextureBase.__portDropped++;\1\2", 1,
     "(same) ``dispose`` drops its texture without deleting it (OpenFL 9.5.2 has the delete commented out; Lime's "
     "GL object finalizer deletes it once collected). Deleting it in ``dispose`` was measured on 2026-10-16 and "
     "changed nothing (4-match soak, private bytes and GPU memory within the runs' spread: the driver pools freed "
     "texture memory), so OpenFL's behaviour stays"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(public static function render\(graphics:Graphics, renderer:CairoRenderer\):Void\r?\n\t\{\r?\n\t\t#if lime_cairo\r?\n)",
     r"\1\t\tport.runtime.RasterRelease.note(graphics);\n", 1,
     "notes each drawing rendered during a ``BitmapData.draw`` (``RasterRelease``)"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"var bitmap = new BitmapData\(bitmapWidth, bitmapHeight, true, 0\);",
     "var bitmap = port.runtime.RasterRelease.take(bitmapWidth, bitmapHeight);", 1,
     "a new raster reuses a released one of the same size (``RasterRelease.take``; the render "
     "clears it first)"),
    ("openfl/display/_internal/CairoGraphics.hx", r"(\t\tcairo\.fillRule = EVEN_ODD;\r?\n\t\t)cairo\.antialias = SUBPIXEL;",
     r"\1cairo.antialias = port.runtime.RasterRelease.fillAntialias;", 1,
     "vector fills read their antialiasing from ``RasterRelease.fillAntialias`` (Cairo's ``FAST`` by "
     "default since 2026-10-17, as close to AIR's pixels as OpenFL's ``SUBPIXEL`` and 37% faster; "
     "``BH_PORT_CAIRO_AA=subpixel`` restores OpenFL's)"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(\t\tcairo\.antialias = port\.runtime\.RasterRelease\.fillAntialias;)",
     r"\1\n\t\tcairo.setOperator(!stroke && graphics.__portAdditive"
     r" && port.runtime.RasterRelease.additiveFills ? ADD : OVER);", 1,
     "fidelity: a SWF shape's fills are added into its raster (Cairo ``ADD``), as Flash rasterises a shape's fills "
     "together: they partition the shape, so a pixel two fills share gets their summed coverage (full). Drawn one "
     "over the other, a pixel half covered by each got 75% alpha, a seam of the background through every edge "
     "between two colours (the Image Render Tool's PNG, the art baker's legends). Lines are drawn over as before"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(\t\t\tvar initStrokeY = 0\.0;\r?\n\r?\n\t\t\tvar data = new DrawCommandReader\(graphics\.__commands\);\r?\n\r?\n"
     r"\t\t\tfor \(type in graphics\.__commands\.types\)\r?\n\t\t\t\{\r?\n)",
     r"\t\t\tvar portGroups = graphics.__portAdditive && port.runtime.RasterRelease.additiveFills ? graphics.__portGroups : null;\n"
     r"\t\t\tvar portIndex = 0, portNext = 1;\n\t\t\tif (portGroups != null) cairo.pushGroup();\n\1"
     r"\t\t\t\tif (portGroups != null && portNext < portGroups.length && portIndex == portGroups[portNext]) {\n"
     r"\t\t\t\t\tif (fillCommands.length > 0) endFill();\n\t\t\t\t\tif (strokeCommands.length > 0) endStroke();\n"
     r"\t\t\t\t\tcairo.popGroupToSource();\n\t\t\t\t\tcairo.setOperator(OVER);\n\t\t\t\t\tcairo.paint();\n"
     r"\t\t\t\t\tcairo.pushGroup();\n\t\t\t\t\tportNext++;\n\t\t\t\t}\n\t\t\t\tportIndex++;\n", 1,
     "fidelity: a SWF shape of several style groups (``Graphics.__portGroups``) on the screen: each group's fills "
     "are added in a Cairo group of their own and the groups painted one over the other, as ``DirectVectors`` draws "
     "them inside a ``BitmapData.draw`` (a quarter of the shapes have several groups; their fills were drawn one "
     "over the other, with seams)"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(\t\t\tif \(strokeCommands\.length > 0\)\r?\n\t\t\t\{\r?\n\t\t\t\tendStroke\(\);\r?\n\t\t\t\}\r?\n\r?\n)"
     r"(\t\t\tdata\.destroy\(\);\r?\n\r?\n\t\t\tgraphics\.__bitmap\.image\.dirty = true;)",
     r"\1\t\t\tif (portGroups != null) {\n\t\t\t\tcairo.popGroupToSource();\n\t\t\t\tcairo.setOperator(OVER);\n"
     r"\t\t\t\tcairo.paint();\n\t\t\t}\n\n\2", 1, "(same) the last group"),
    ("openfl/display/_internal/CairoGraphics.hx", r"(\t\tcairo\.newPath\(\);\r?\n)(\t\tplayCommands\(fillCommands, false\);)",
     r"\1\t\tif (!hitTesting) port.runtime.RasterRelease.shiftFill(cairo, 1);\n\2"
     r"\n\t\tif (!hitTesting) port.runtime.RasterRelease.shiftFill(cairo, -1);", 1,
     "fidelity: vector fills move by a device-pixel offset (``RasterRelease.fillDx``, 1/8 px right with ``FAST``), "
     "where Cairo's samples fall against Flash's (fitted with ``tools/port_pixcompare.py``)"),
    ("openfl/display/_internal/CairoGraphics.hx", r"(\t\tcairo\.newPath\(\);\r?\n)(\t\tplayCommands\(strokeCommands, true\);)",
     r"\1\t\tif (!hitTesting) port.runtime.RasterRelease.shiftFill(cairo, 1);\n\2"
     r"\n\t\tif (!hitTesting) port.runtime.RasterRelease.shiftFill(cairo, -1);", 1,
     "(same) lines, drawn by the same rasteriser"),
    ("openfl/display/_internal/CairoShape.hx",
     r"(\t\tvar graphics = shape\.__graphics;\r?\n\r?\n)(\t\tif \(graphics != null\)\r?\n\t\t\{\r?\n"
     r"\t\t\tCairoGraphics\.render\(graphics, renderer\);)",
     r"\1\t\tif (graphics != null && port.runtime.DirectVectors.render(shape, renderer, alpha)) return;\n\n\2", 2,
     "fidelity: inside ``BitmapData.draw`` a drawing of fills is drawn straight into the target with its full "
     "transform, as Flash rasterises vectors (``port.runtime.DirectVectors``); OpenFL painted a scale-only raster "
     "rotated, which left the rotated bones the art baker draws with dotted, soft outlines. Both render functions "
     "(the second is OpenFL's legacy scale-9 one, not compiled here)"),
    ("openfl/display/Graphics.hx",
     r"(\t\tvar graphicsData = new Vector<IGraphicsData>\(\);\r?\n)(\t\t__owner\.__readGraphicsData\(graphicsData, recurse\);)",
     r"\1\t\tport.runtime.swf.GraphicsDataTransform.beginRead();\n\2"
     r"\n\t\tport.runtime.swf.GraphicsDataTransform.endRead(graphicsData);", 1,
     "(same) the game's colour swap (``class_176.method_6868``) reads a shape's fills, recolours them and draws them "
     "into a cleared drawing: a read of SWF shapes' fills only is remembered (``GraphicsDataTransform``)"),
    ("openfl/display/Graphics.hx",
     r"(private function __readGraphicsData\(graphicsData:Vector<IGraphicsData>, \?transform:Matrix\):Void\r?\n\t\{\r?\n"
     r"\t\tvar portStart = graphicsData\.length;\n)",
     r"\1\t\tif (!__portAdditive && __commands.types.length > 0) port.runtime.swf.GraphicsDataTransform.readAdditive = false;\n"
     r"\t\tvar portGroups:Array<Int> = __portAdditive ? (__portGroups != null ? __portGroups : [0]) : null;\n"
     r"\t\tvar portIndex = 0, portNext = 0;\n", 1,
     "(same) any drawing read that is not a SWF shape's makes the read an ordinary one; an empty one does not (the "
     "game's ``param1.graphics`` creates one on every bone clip it reads). Each style group of each shape read is "
     "noted where it starts in the result"),
    ("openfl/display/Graphics.hx",
     r"(\t\t\t\t\t\}\r?\n\t\t\t\}\r?\n\r?\n)(\t\t\tswitch \(type\)\r?\n\t\t\t\{\r?\n\t\t\t\tcase CUBIC_CURVE_TO:\r?\n"
     r"\t\t\t\t\tvar c = data\.readCubicCurveTo\(\);\r?\n\t\t\t\t\tpath\.cubicCurveTo)",
     r"\1\t\t\tif (portGroups != null && portNext < portGroups.length && portIndex == portGroups[portNext]) {\n"
     r"\t\t\t\tport.runtime.swf.GraphicsDataTransform.groupAt(graphicsData.length);\n\t\t\t\tportNext++;\n\t\t\t}\n"
     r"\t\t\tportIndex++;\n\2", 1,
     "(same) a group starts at its first command, after the path before it was flushed"),
    ("openfl/display/Graphics.hx",
     r"(public function drawGraphicsData\(graphicsData:Vector<IGraphicsData>\):Void\r?\n\t\{\r?\n)",
     r"\1\t\tvar portFresh = __commands.length == 0;\n"
     r"\t\tvar portGroupsAt = portFresh ? port.runtime.swf.GraphicsDataTransform.groupsOf(graphicsData) : null;\n"
     r"\t\tvar portData = 0;\n\t\tvar portCommandGroups:Array<Int> = [];\n", 1, "(same)"),
    ("openfl/display/Graphics.hx",
     r"(\t\tfor \(graphics in graphicsData\)\r?\n\t\t\{\r?\n)(\t\t\tswitch \(graphics\.__graphicsDataType\))",
     r"\1\t\t\tif (portGroupsAt != null && portGroupsAt.indexOf(portData) >= 0) portCommandGroups.push(__commands.types.length);\n"
     r"\t\t\tportData++;\n\2", 1,
     "(same) where each group read starts in the drawing's commands"),
    ("openfl/display/Graphics.hx",
     r"(\t\t\t\t\tdrawQuads\(quadPath\.rects, quadPath\.indices, quadPath\.transforms\);\r?\n\t\t\t\}\r?\n\t\t\}\r?\n)(\t\})",
     r"\1\t\tif (portFresh && port.runtime.swf.GraphicsDataTransform.drawsBack(graphicsData)) {\n"
     r"\t\t\t__portAdditive = true;\n\t\t\t__portGroups = portCommandGroups.length > 1 ? portCommandGroups : null;\n\t\t}\n\2",
     1,
     "(same) drawn as it was read into an empty drawing, the recoloured fills are SWF shapes' again: each group's "
     "fills are added and the groups (the bone's shapes and their style groups) painted one over the other, as "
     "``DirectVectors`` draws a shape of several groups (no seams in the recoloured legends, which AIR draws without)"),
    ("openfl/display/Graphics.hx", r"(\t@:noCompletion private var __bounds:Rectangle;)",
     r"\1\n\t// port: the commands are one SWF shape's style group, whose fills do not overlap (``SwfShape``): Cairo"
     r" adds them\n\t@:noCompletion public var __portAdditive:Bool = false;"
     r"\n\t// port: where each style group starts in the commands, for a SWF shape of several (``SwfShape``)"
     r"\n\t@:noCompletion public var __portGroups:Array<Int> = null;", 1,
     "(same) the flag ``SwfShape`` sets"),
    ("openfl/display/Graphics.hx",
     r"(\t\t__commands = sourceGraphics\.__commands\.copy\(\);)",
     r"\1\n\t\t__portAdditive = sourceGraphics.__portAdditive;\n\t\t__portGroups = sourceGraphics.__portGroups;", 1, "(same) an instance of a shape template keeps it"),
    ("openfl/display/Graphics.hx", r"(\tpublic function clear\(\):Void\r?\n\t\{\r?\n)",
     r"\1\t\t__portAdditive = false;\n\t\t__portGroups = null;\n", 1,
     "(same) other drawing in a cleared drawing is the game's"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(\t\tif \(!graphics\.__softwareDirty \|\| graphics\.__managed\)\r?\n\t\t\{\r?\n\t\t\tCairoGraphics\.graphics = null;"
     r"\r?\n\t\t\treturn;\r?\n\t\t\}\r?\n)",
     r"\1\n\t\tif (port.runtime.RasterCache.lookup(graphics, hasScale9Grid, allowSmoothing))\n\t\t{\n"
     r"\t\t\tCairoGraphics.graphics = null;\n\t\t\treturn;\n\t\t}\n", 1,
     "a drawing that shares its template's commands shows the raster another instance made with the same "
     "key (``port.runtime.RasterCache``; the menu re-rasterised every shape after each match)"),
    ("openfl/display/_internal/CairoGraphics.hx",
     r"(\t\t\tgraphics\.__bitmap\.image\.version\+\+;\r?\n)",
     r"\1\t\t\tport.runtime.RasterCache.store(graphics, hasScale9Grid, allowSmoothing);\n", 1,
     "(same) the second raster of a key becomes shared (``RasterCache.store``)"),
    ("openfl/display/_internal/CairoShape.hx", r"graphics\.__cairo\.target", "graphics.__bitmap.getSurface()", 3,
     "(same) the software renderer paints a drawing from its raster's surface (``__bitmap.getSurface()``, the surface "
     "its Cairo context was made on) instead of the context's target: a drawing showing a shared raster has no "
     "context"),
    ("openfl/display/_internal/CairoShape.hx", r"graphics\.__cairo != null", "graphics.__bitmap != null", 1,
     "(same)"),
    ("openfl/display/BitmapData.hx", r"(\t@:noCompletion private var __textureVersion:Int;)",
     r"\1\n\t// port: a raster shared by several drawings (port.runtime.RasterCache): never pooled or disposed by them\n"
     r"\t@:noCompletion public var __portShared:Bool = false;", 1,
     "(same) marks a shared raster, so ``RasterRelease`` drops the reference instead of pooling the bitmap"),
    ("openfl/display/_internal/Context3DGraphics.hx",
     r"(#elseif lime_cairo\r?\n\t\t\t)CairoGraphics\.render\(graphics, cast renderer\.__softwareRenderer\);",
     r"\1port.runtime.SlowRasters.render(graphics, cast renderer.__softwareRenderer);", 1,
     "the GL renderer's Cairo rasters of vector drawings go through ``SlowRasters.render``, which "
     "times each and logs those over 30 ms with the drawing's display path (which art makes a long frame)"),
    ("openfl/display/_internal/DrawCommandBuffer.hx", r"(\r?\n)(\tpublic function clear\(\):Void)",
     r"\1\t// port: empties a buffer that owns its arrays, keeping their capacity\1"
     r"\tpublic function __portReset():Void\1\t{\1\t\tif (copyOnWrite)\1\t\t{\1\t\t\tclear();\1\t\t\treturn;\1\t\t}\1"
     r"\t\ttypes.resize(0);\1\t\tb.resize(0);\1\t\ti.resize(0);\1\t\tf.resize(0);\1\t\to.resize(0);\1"
     r"\t\tff.resize(0);\1\t\tii.resize(0);\1\t}\1\1\2", 1,
     "``__portReset`` empties a buffer that owns its arrays and keeps their capacity; ``clear`` "
     "points it back at the shared empty arrays, so the next write copies them and grows them again by half"),
    ("openfl/display/_internal/CairoGraphics.hx", r"\b(fillCommands|strokeCommands)\.clear\(\);",
     r"\1.__portReset();", 6,
     "(same) Cairo's two static scratch buffers (each drawing's fill and stroke commands, replayed at every Cairo "
     "render) keep their arrays from render to render: their regrowth was the largest drawing-command allocation "
     "left in a match (``replay ... track:``); nothing else holds those arrays (they are read by ``playCommands`` "
     "only, never appended to another buffer)"),
    ("openfl/utils/Endian.hx", r"abstract Endian\(Null<Int>\)", "abstract Endian(Int)", 1,
     "an ``Int``-backed enum instead of ``Null<Int>``. HashLink boxes a ``Null<Int>`` enum "
     "constant at every comparison and ``switch`` (probe: 100,000 compares allocate 1.6 MB; an ``Int`` enum none): "
     "``ByteArray``'s ``endian`` tests and Context3D's program/vertex-format tests were about half of a match "
     "frame's boxes (``port_track_summary.py --type i32``). The compiler rejects every remaining ``null`` use of "
     "the type, so the build compiling shows none is left in OpenFL, Lime or the game"),
    ("openfl/utils/Endian.hx",
     r"(@:from private static function from\w+\([^)]*\):Endian\r?\n\t\{\r?\n\t\treturn switch \(value\)\r?\n\t\t\{\r?\n"
     r"(?:\t\t\tcase[^\n]*\r?\n)*?\t\t\t)default: null;",
     r"\1default: cast -1;", 3,
     "(same) an unknown name converts to -1, which no constant equals (as the null it was); the third match is "
     "the String-backed declaration of the other targets, not compiled here"),
    ("openfl/utils/ByteArray.hx", r"private static var __defaultEndian:Endian = null;",
     "private static var __defaultEndian:Null<Endian> = null;", 1,
     "(same) the one null of ``Endian`` in OpenFL: the lazily computed default, now an explicit ``Null<Endian>``"),
    ("openfl/display/DisplayObject.hx", r"if \(__blendMode == null \|\| __blendMode == NORMAL\)",
     "if (__blendMode == null || (cast __blendMode : Int) == 10) // port: NORMAL, unboxed", 1,
     "(same) the per-object blend test of every display update (``BlendMode`` stays ``Null<Int>``: OpenFL and the "
     "game use its null); comparing the unboxed value with NORMAL's 10 allocates nothing (probe)"),
    ("openfl/display/ShaderParameter.hx", r"\bindex \+ i\b", "(index : Int) + i", 18,
     "(same) a vertex attribute's location (``index:Dynamic``, an Int natively) plus the slot: ``Dynamic + Int`` "
     "went through ``Std.__add__`` and boxed the sum at every bound shader attribute"),
    ("openfl/display3D/Context3DProgramType.hx", r"abstract Context3DProgramType\(Null<Int>\)", "abstract Context3DProgramType(Int)", 1,
     "(same)"),
    ("openfl/display3D/Context3DProgramType.hx",
     r"(@:from private static function from\w+\([^)]*\):Context3DProgramType\r?\n\t\{\r?\n\t\treturn switch \(value\)\r?\n\t\t\{\r?\n"
     r"(?:\t\t\tcase[^\n]*\r?\n)*?\t\t\t)default: null;",
     r"\1default: cast -1;", 1,
     "(same) an unknown name converts to -1, which no constant equals (as the null it was)"),
    ("openfl/display3D/Context3DProgramFormat.hx", r"abstract Context3DProgramFormat\(Null<Int>\)", "abstract Context3DProgramFormat(Int)", 1,
     "(same)"),
    ("openfl/display3D/Context3DProgramFormat.hx",
     r"(@:from private static function from\w+\([^)]*\):Context3DProgramFormat\r?\n\t\{\r?\n\t\treturn switch \(value\)\r?\n\t\t\{\r?\n"
     r"(?:\t\t\tcase[^\n]*\r?\n)*?\t\t\t)default: null;",
     r"\1default: cast -1;", 1,
     "(same) an unknown name converts to -1, which no constant equals (as the null it was)"),
    ("openfl/display3D/Context3DVertexBufferFormat.hx", r"abstract Context3DVertexBufferFormat\(Null<Int>\)", "abstract Context3DVertexBufferFormat(Int)", 1,
     "(same)"),
    ("openfl/display3D/Context3DVertexBufferFormat.hx",
     r"(@:from private static function from\w+\([^)]*\):Context3DVertexBufferFormat\r?\n\t\{\r?\n\t\treturn switch \(value\)\r?\n\t\t\{\r?\n"
     r"(?:\t\t\tcase[^\n]*\r?\n)*?\t\t\t)default: null;",
     r"\1default: cast -1;", 1,
     "(same) an unknown name converts to -1, which no constant equals (as the null it was)"),
]

def apply_hl_library_patches(target: Path) -> int:
    applied = 0
    patched: dict[str, str] = {}
    for rel, pattern, replacement, expected, _reason in HL_LIBRARY_PATCHES:
        text = patched.get(rel)
        if text is None:
            text = (state.OPENFL_SRC / rel).read_bytes().decode("utf-8")
        text, found = re.subn(pattern, replacement, text)
        if found != expected:
            raise ValueError(f"OpenFL patch for {rel} matched {found} times, expected {expected}")
        patched[rel] = text
        applied += found
    for rel, text in patched.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="")
    return applied

def apply_short_dynamic_calls(target: Path, generated: Path | None = None) -> int:
    from tools import port_dyncalls
    generated = generated or state.NATIVE_GENERATED
    files = [path for path in sorted(target.rglob("*.hx")) if (generated / path.relative_to(target)).exists()
             and not (state.RUNTIME / path.relative_to(target)).exists()]
    openfl = [path.read_text(encoding="utf-8") for path in sorted(state.OPENFL_SRC.rglob("*.hx"))
              if "/_internal/" not in path.as_posix()]
    return port_dyncalls.apply(target, files, openfl, named_packages=("bh/",))

def apply_hl_probes(target: Path, spec: str | None = None, call: str = "port.runtime.NativeMain.probe") -> int:
    spec = spec if spec is not None else os.environ.get("PORT_HL_PROBES", "")
    if not spec:
        return 0
    probes = json.loads(Path(spec).read_text(encoding="utf-8"))
    for index, probe in enumerate(probes):
        path = target / probe["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
        anchor = probe.get("after", probe.get("before"))
        found = [i for i, line in enumerate(lines) if anchor in line]
        if len(found) != 1:
            raise ValueError(f"probe {index}: anchor {anchor!r} is on {len(found)} lines of {probe['file']}")
        at = found[0] + (1 if "after" in probe else 0)
        indent = re.match(r"[ \t]*", lines[found[0]]).group(0)
        lines.insert(at, f"{indent}{call}({index}, {int(probe.get('limit', 20))}, "
                         f"() -> {probe['expr']});")
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{len(probes)} debug probes staged from {spec}")
    return len(probes)

UNARY_MINUS_RE = re.compile(r"(?:(?<=[(\[,=?:!<>&|+*/%^~])|(?<=\breturn))([ \t]*)-(?=[ \t]*[A-Za-z_(])")

OPERAND_HEAD_RE = re.compile(r"[ \t]*(?:[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)*)?")

def negation_operand_end(text: str, start: int) -> int:
    from tools import port_dyncalls
    i = OPERAND_HEAD_RE.match(text, start).end()
    if i == start or text[start:i].strip() == "":
        i = start + (len(text[start:]) - len(text[start:].lstrip(" \t")))
        if i >= len(text) or text[i] != "(":
            return start
    while i < len(text):
        if text[i] in "([":
            i = port_dyncalls.matching_paren(text, i)
        elif text[i] == "." and i + 1 < len(text) and (text[i + 1].isalpha() or text[i + 1] == "_"):
            i = OPERAND_HEAD_RE.match(text, i + 1).end()
        else:
            break
    return i

def apply_hl_negation(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    count = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or (state.RUNTIME_HL / rel).exists():
            continue
        text = path.read_text(encoding="utf-8")
        out = []
        pos = 0
        for match in UNARY_MINUS_RE.finditer(text):
            if match.start() < pos:
                continue
            operand_start = match.end()
            end = negation_operand_end(text, operand_start)
            if end <= operand_start:
                continue
            operand = text[operand_start:end].strip()
            out.append(text[pos:match.start()] + match.group(1) + f"port.runtime.As3.neg({operand})")
            pos = end
            count += 1
        if out:
            path.write_text("".join(out) + text[pos:], encoding="utf-8", newline="\n")
    return count

MATH_ROUNDING_RE = re.compile(r"(?<![\w.])Math\.(floor|ceil|round)\(")

def apply_hl_math_rounding(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    count = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or (state.RUNTIME_HL / rel).exists():
            continue
        text = path.read_text(encoding="utf-8")
        new, n = MATH_ROUNDING_RE.subn(r"port.runtime.As3.\1(", text)
        if n:
            path.write_text(new, encoding="utf-8", newline="\n")
            count += n
    return count

MATH_FUNCTIONS_RE = re.compile(r"(?<![\w.])Math\.(sin|cos|tan|asin|acos|atan2|atan|exp|log|pow)\(")

def apply_hl_math_functions(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    count = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or (state.RUNTIME_HL / rel).exists():
            continue
        text = path.read_text(encoding="utf-8")
        new, n = MATH_FUNCTIONS_RE.subn(r"port.runtime.As3.\1(", text)
        if n:
            path.write_text(new, encoding="utf-8", newline="\n")
            count += n
    return count

def apply_hl_adaptations(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    applied = 0
    for rel, pattern, replacement, expected, _reason in HL_ADAPTATIONS:
        if isinstance(expected, tuple):
            expected = expected[1] if state.RAW or state.BIFROST else expected[0]
        if rel != "*" and expected == 0 and not (target / rel).exists():
            continue
        paths = ([path for path in sorted(target.rglob("*.hx")) if (generated / path.relative_to(target)).exists()
                  and not (state.RUNTIME / path.relative_to(target)).exists()]
                 if rel == "*" else [target / rel])
        count = layer = 0
        for path in paths:
            text = path.read_text(encoding="utf-8")
            text, found = re.subn(pattern, replacement, text)
            if found:
                path.write_text(text, encoding="utf-8", newline="\n")
                if state.BIFROST and path.relative_to(target).parts[0] == "bh":
                    layer += found
                else:
                    count += found
        if count != expected:
            site_mismatch(f"native adaptation for {rel} matched {count} times, expected {expected}: {_reason}")
        applied += count + layer
    return applied

SITE_MISMATCHES: list[str] = []

VECTOR_ELEMENT_ARG_RE = r"(\.\w+\()(port\.runtime\.As3\.index\((?:this\.)?(?:{fields}), [^()]*\))\)"

def apply_vector_element_downcasts(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    aliased = as3_to_haxe.aliased_classes(state.VERSION)
    fields = sorted({name for name, rows in as3_field_declarations(state.scripts_path()).items()
                     if rows and all((m := re.fullmatch(r"Vector\.<(\w+)>", kind))
                                     and (re.fullmatch(r"class_\d+", m.group(1)) or m.group(1) in aliased)
                                     for _cls, kind in rows)})
    if not fields:
        return 0
    pattern = re.compile(VECTOR_ELEMENT_ARG_RE.format(fields="|".join(map(re.escape, fields))))
    applied = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists():
            continue
        text, found = pattern.subn(r"\1cast(\2))", path.read_text(encoding="utf-8"))
        if found:
            path.write_text(text, encoding="utf-8", newline="\n")
            applied += found
    return applied

def site_mismatch(message: str) -> None:
    if state.VERSION == "10.11":
        raise ValueError(message)
    SITE_MISMATCHES.append(message)
    print(f"site mismatch ({state.VERSION}): {message}")

GAME_TYPE_ENUM_FUNCTIONS = ("createEnum", "createEnumIndex", "enumConstructor", "enumParameters", "allEnums")

GAME_TYPE_REF_RE = re.compile(r"(?<![\w.$])Type\.(?=(?:" + "|".join(GAME_TYPE_ENUM_FUNCTIONS) + r")\()")

GAME_TYPE_REFLECTION_RE = re.compile(
    r"\n      public static function (?:getClass|getClassName|createInstance)\(.*?(?=\n      public static function )",
    re.S)

def stage_game_type(target: Path, generated: Path) -> int:
    text = (generated / "Type.hx").read_text(encoding="utf-8")
    text = re.sub(r"\bclass Type\b", "class GameType", text, count=1)
    text, removed = GAME_TYPE_REFLECTION_RE.subn("", text)
    if removed != 3:
        raise ValueError(f"game Type: expected 3 reflection functions, found {removed}")
    text = GAME_TYPE_REF_RE.sub("GameType.", text)
    text = text.replace("param1:Class<Dynamic>", "param1:Dynamic")
    text, applied = re.subn(r"\b_loc4_\.apply\(param1,param3\)", "Reflect.callMethod(param1,_loc4_,param3)", text)
    if applied != 1:
        raise ValueError(f"game Type: expected 1 Function.apply in createEnum, found {applied}")
    (target / "GameType.hx").write_text(text, encoding="utf-8", newline="\n")
    sites = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if rel == Path("GameType.hx") or not (generated / rel).exists() or (state.RUNTIME / rel).exists():
            continue
        code = path.read_text(encoding="utf-8")
        code, found = GAME_TYPE_REF_RE.subn("GameType.", code)
        if found:
            path.write_text(code, encoding="utf-8", newline="\n")
            sites += found
    return sites

GAME_DS_CLASSES = ("EnumValueMap", "BalancedTree", "TreeNode")

GAME_DS_PACKAGE = "port.gameds"

def stage_game_ds(target: Path, generated: Path) -> int:
    names = "|".join(GAME_DS_CLASSES)
    out_dir = target / Path(*GAME_DS_PACKAGE.split("."))
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in GAME_DS_CLASSES:
        text = (generated / "haxe" / "ds" / f"{name}.hx").read_text(encoding="utf-8")
        text = text.replace("package haxe.ds;", f"package {GAME_DS_PACKAGE};", 1)
        text = GAME_TYPE_REF_RE.sub("GameType.", text)
        text = text.replace(" implements IMap\n", "\n")
        (out_dir / f"{name}.hx").write_text(text, encoding="utf-8", newline="\n")
    reference = re.compile(rf"\bhaxe\.ds\.({names})\b")
    generic = re.compile(rf"\b({names})<Dynamic, Dynamic>")
    count = 0
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or rel.parts[:2] == ("haxe", "ds"):
            continue
        code = path.read_text(encoding="utf-8")
        if not re.search(rf"\b({names})\b", code):
            continue
        code, found = reference.subn(rf"{GAME_DS_PACKAGE}.\1", code)
        code, typed = generic.subn(r"\1", code)
        if found or typed:
            path.write_text(code, encoding="utf-8", newline="\n")
            count += found + typed
    return count

def without_script_code(text: str) -> str:
    lines = text.split("\n")
    in_class = False
    for index, line in enumerate(lines):
        if re.match(r"\s+(?:final\s+)?class\s", line):
            in_class = True
        elif in_class and line and not line[0].isspace() and line[0] != "}":
            return "\n".join(lines[:index]).rstrip() + "\n"
    return text

def stage_boot_classes(src: Path, generated: Path) -> None:
    for rel in (Path("flash") / "Boot.hx", Path("flash") / "Lib.hx"):
        text = without_script_code((generated / rel).read_text(encoding="utf-8"))
        if rel.name == "Lib.hx":
            text = text.replace("package flash;\n", "package flash;\n\nimport port.runtime.As3.navigateToURL;\n", 1)
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text, encoding="utf-8", newline="\n")

NATIVE_FIXES_ADDED = (Path("GameType.hx"),) + tuple(Path(*GAME_DS_PACKAGE.split("."), f"{name}.hx")
                                                     for name in GAME_DS_CLASSES)

IMAP_FIELD_RE = re.compile(r"\bvar ([A-Za-z_]\w*):([\w.<>, ]+?)\s*[;=]")

def obfuscated_fields(text: str) -> list[re.Match]:
    renamed = as3_to_haxe.version_aliases(state.VERSION) if state.VERSION != "10.11" else {}
    known = as3_to_haxe.version_aliases("10.11")
    return [m for m in IMAP_FIELD_RE.finditer(text)
            if re.fullmatch(r"var_\d+", m.group(1))
            or (m.group(1) not in known and re.fullmatch(r"var_\d+", renamed.get(m.group(1), "")))]

IMAP_HAS_NEXT_RE = re.compile(r"(?<![\w.])((?:this|[A-Za-z_]\w*)(?:\.[A-Za-z_]\w*)*)\.iterator\(\)\.hasNext\(\)")

def apply_hl_imap_calls(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    files = []
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or (state.RUNTIME_HL / rel).exists():
            continue
        files.append(path)
    types: dict[str, set[str]] = {}
    texts = {path: path.read_text(encoding="utf-8") for path in files}
    for text in texts.values():
        for m in obfuscated_fields(text):
            types.setdefault(m.group(1), set()).add(m.group(2).strip())
    count = 0
    for path, text in list(texts.items()):
        new, n = IMAP_HAS_NEXT_RE.subn(lambda m: f"port.runtime.As3.imapHasNext({m.group(1)})", text)
        if n:
            texts[path] = new
            path.write_text(new, encoding="utf-8", newline="\n")
            count += n
    fields = sorted(name for name, kinds in types.items() if kinds == {"IMap"})
    if not fields:
        return count
    call = re.compile(r"(?<![\w.])((?:(?:this|[A-Za-z_]\w*)\.)*(?:" + "|".join(fields)
                      + r"))\.(exists|method_4935)\(")
    for path, text in texts.items():
        new, n = call.subn(lambda m: "port.runtime.As3." + ("imapExists" if m.group(2) == "exists" else "imapGet")
                           + f"({m.group(1)}, ", text)
        if n:
            path.write_text(new, encoding="utf-8", newline="\n")
            count += n
    return count

NUMBER_VECTOR_TYPES = {"Vector<Float>", "Vector<Int>", "Vector<UInt>"}

def apply_hl_vector_pushes(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.NATIVE_GENERATED
    texts = {}
    for path in sorted(target.rglob("*.hx")):
        rel = path.relative_to(target)
        if not (generated / rel).exists() or (state.RUNTIME / rel).exists() or (state.RUNTIME_HL / rel).exists():
            continue
        texts[path] = path.read_text(encoding="utf-8")
    types: dict[str, set[str]] = {}
    for text in texts.values():
        for m in obfuscated_fields(text):
            types.setdefault(m.group(1), set()).add(m.group(2).replace(" ", ""))
    fields = sorted(name for name, kinds in types.items() if len(kinds) == 1 and kinds <= NUMBER_VECTOR_TYPES)
    if not fields:
        return 0
    call = re.compile(r"(?<![\w.])((?:(?:this|[A-Za-z_]\w*)\.)*(?:" + "|".join(fields) + r"))\.push\((?!\s*\))")
    count = 0
    for path, text in texts.items():
        new, n = call.subn(lambda m: f"port.runtime.As3.vectorPush({m.group(1)}, ", text)
        if n:
            path.write_text(new, encoding="utf-8", newline="\n")
            count += n
    return count

def native_fixes_key(converted: Path) -> str:
    digest = hashlib.sha256()
    stamp = converted / ".convert-key"
    for data in (stamp.read_bytes() if stamp.exists() else b"<no key>",
                 state.VERSION.encode("utf-8"),
                 (workspace_paths.tools_dir() / "port_haxe_compile.py").read_bytes(),
                 *(p.read_bytes() for p in sorted(Path(__file__).parent.glob("*.py"))),
                 (workspace_paths.tools_dir() / "port_dyncalls.py").read_bytes(),
                 repr(state.RAW).encode("utf-8"),
                 "\n".join(sorted(p.relative_to(state.RUNTIME).as_posix() for p in state.RUNTIME.rglob("*.hx"))).encode("utf-8"),
                 str(state.OPENFL_SRC).encode("utf-8")):
        digest.update(hashlib.sha256(data).digest())
    for path in sorted(state.RUNTIME_HL.rglob("*.hx")):
        digest.update(path.relative_to(state.RUNTIME_HL).as_posix().encode("utf-8") + b"\0"
                      + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()

def apply_native_fixes(converted: Path | None = None, final: Path | None = None, *, force: bool = False) -> dict | None:
    converted = converted or state.NATIVE_CONVERTED
    final = final or state.NATIVE_GENERATED
    try:
        final.resolve().relative_to(state.ROOT / "build")
    except ValueError:
        raise ValueError(f"refusing to replace a tree outside build/: {final}")
    key = native_fixes_key(converted)
    stamp = final / state.NATIVE_FIXES_KEY_FILE
    if not force and stamp.exists() and stamp.read_text(encoding="utf-8").strip() == key:
        return None
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="bh-port-fixes-") as td, staged_text_cache(Path(td)):
        src = Path(td) / "src"
        src.mkdir(parents=True)
        copy_filtered_generated_tree(src, converted)
        stage_boot_classes(src, converted)
        for source in sorted(state.RUNTIME_HL.rglob("*.hx")):
            staged = src / source.relative_to(state.RUNTIME_HL)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        counts = {"adaptations": apply_hl_adaptations(src, converted),
                  "negations": apply_hl_negation(src, converted),
                  "roundings": apply_hl_math_rounding(src, converted),
                  "math_functions": apply_hl_math_functions(src, converted),
                  "imap_calls": apply_hl_imap_calls(src, converted),
                  "vector_pushes": apply_hl_vector_pushes(src, converted)}
        counts["vector_downcasts"] = apply_vector_element_downcasts(src, converted)
        counts["type_sites"] = stage_game_type(src, converted) + stage_game_ds(src, converted)
        counts["short_calls"] = apply_short_dynamic_calls(src, converted)
        runtime ={p.relative_to(state.RUNTIME) for p in state.RUNTIME.rglob("*.hx")}
        runtime |= {p.relative_to(state.RUNTIME_HL) for p in state.RUNTIME_HL.rglob("*.hx")}
        boot = {Path("flash") / "Boot.hx", Path("flash") / "Lib.hx"}
        shutil.rmtree(final, ignore_errors=True)
        kept = 0
        for source in sorted(converted.rglob("*")):
            rel = source.relative_to(converted)
            if source.is_dir() or rel in runtime or rel.name == ".convert-key":
                continue
            out = final / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            if source.suffix == ".hx" and (rel in boot or not should_skip_generated_source(rel)):
                out.write_text((src / rel).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
            else:
                shutil.copy2(source, out)
            kept += 1
        for rel in NATIVE_FIXES_ADDED:
            (final / rel).parent.mkdir(parents=True, exist_ok=True)
            (final / rel).write_text((src / rel).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    counts["files"] = kept
    (final / "native-fixes.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
    if state.VERSION != "10.11":
        report = state.PORT_BUILD / "site-mismatches.txt"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text("".join(line + "\n" for line in SITE_MISMATCHES), encoding="utf-8")
        print(f"{len(SITE_MISMATCHES)} native adaptation counts differ from 10.11's -> {report}")
    if not SITE_MISMATCHES or state.VERSION != "10.11":
        stamp.write_text(key + "\n", encoding="utf-8")
    print(f"native fixes in {time.monotonic() - started:.1f} s: {kept} game files, {counts['adaptations']} native "
          f"adaptations, {counts['negations']} negations, {counts['roundings']} Math roundings, "
          f"{counts['math_functions']} Math functions as AIR's, {counts['type_sites']} references to the game's own "
          f"Type/enum map, {counts['short_calls']} short dynamic calls padded -> {final}")
    return counts

def migrate_native_tree() -> None:
    if not state.NATIVE_CONVERTED.exists() and (state.NATIVE_GENERATED / ".convert-key").exists() \
            and not (state.NATIVE_GENERATED / state.NATIVE_FIXES_KEY_FILE).exists():
        state.NATIVE_GENERATED.rename(state.NATIVE_CONVERTED)
        print(f"moved the converted native tree to {state.NATIVE_CONVERTED}")
