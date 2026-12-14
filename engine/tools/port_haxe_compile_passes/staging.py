from __future__ import annotations

import contextlib
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import pickle
import re
import shutil
import subprocess
import tempfile

from tools import as3_to_haxe
from . import state

REPRESENTATIVE_AS3 = r"""package port.check {
   public class Sample {
      public function Sample() {}
      public function run(value:Object, map:Object, key:String, values:Array) : void {
         var text:String = value as String;
         var ok:Boolean = value is Array;
         delete map[key];
         delete value.token;
         if(!/^\d+$/.test(text)) {
            text = text.replace(/\r/g, "");
         }
         for each(var item:String in values) {
            text = item;
         }
         add(<HardCollision X1={1.0} Kind="solid"/>);
      }
      public function add(value:Object) : void {}
   }
}
"""

MAIN_HX = """class Main {
    static function main() {
        var sample = new port.check.Sample();
        sample.run("12", {}, "key", ["a", "b"]);
    }
}
"""

def require_haxe() -> None:
    if not state.HAXE.exists():
        raise FileNotFoundError(f"Missing pinned Haxe compiler: {state.HAXE}. Run python tools/setup_haxe.py")
    version = subprocess.check_output([str(state.HAXE), "--version"], text=True).strip()
    if version != "4.3.7":
        raise ValueError(f"Expected Haxe 4.3.7, found {version}")

def copy_runtime(target: Path) -> None:
    for base in (state.RUNTIME, state.RUNTIME_PRIVATE):
        for source in sorted(base.rglob("*.hx")):
            rel = source.relative_to(base)
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")

def should_skip_generated_source(rel: Path) -> bool:
    if rel.parent in state.GENERATED_STDLIB_KEPT_DIRS:
        return False
    if rel.parts and Path(rel.parts[0]) in state.GENERATED_STDLIB_DIRS:
        return True
    return rel in state.GENERATED_STDLIB_FILES

@contextlib.contextmanager
def staged_text_cache(root: Path):
    root_key = os.path.normcase(os.path.abspath(root)) + os.sep
    cache: dict[str, str] = {}
    original_read, original_write = Path.read_text, Path.write_text

    def key_of(path: Path) -> str | None:
        key = os.path.normcase(os.path.abspath(path))
        return key if key.startswith(root_key) else None

    def read_text(self, encoding=None, errors=None, newline=None):
        key = key_of(self)
        if key is not None and newline is None and key in cache:
            return cache[key]
        if newline is None:
            return original_read(self, encoding=encoding, errors=errors)
        return original_read(self, encoding=encoding, errors=errors, newline=newline)

    def write_text(self, data, encoding=None, errors=None, newline=None):
        written = original_write(self, data, encoding=encoding, errors=errors, newline=newline)
        key = key_of(self)
        if key is not None:
            cache[key] = data.replace("\r\n", "\n").replace("\r", "\n")
        return written

    Path.read_text, Path.write_text = read_text, write_text
    try:
        yield
    finally:
        Path.read_text, Path.write_text = original_read, original_write

def copy_filtered_generated_tree(target: Path, generated: Path | None = None) -> int:
    generated = generated or state.GENERATED
    if not generated.exists():
        raise FileNotFoundError(f"Missing generated Haxe tree: {generated}. Run python tools/as3_to_haxe.py convert")
    copied = 0
    for source in sorted(generated.rglob("*.hx")):
        rel = source.relative_to(generated)
        if should_skip_generated_source(rel):
            continue
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        copied += 1
    copy_runtime(target)
    return copied

PLAIN_FIELD_EXTERNS = True

_FLASH_PROPERTY_RE = re.compile(
    r"@:flash\.property\s+((?:@:\w+(?:\([^)]*\))?\s+)*)((?:static\s+)?)var\s+(\w+)\((get,set|get,never)\)(\s*:)")

def plain_field_extern(text: str) -> str:
    def plain(match: re.Match) -> str:
        access = "" if match.group(4) == "get,set" else "(default,null)"
        return f"{match.group(1)}{match.group(2)}var {match.group(3)}{access}{match.group(5)}"
    return _FLASH_PROPERTY_RE.sub(plain, text)

def write_plain_field_externs(target: Path) -> int:
    if not PLAIN_FIELD_EXTERNS:
        return 0
    std = state.HAXE.parent / "std" / "flash"
    written = 0
    for source in sorted(std.rglob("*.hx")):
        rel = source.relative_to(std.parent)
        if rel.parts[1] == "_std":
            continue
        out = target / rel
        if out.exists():
            continue
        text = source.read_text(encoding="utf-8")
        if "@:flash.property" not in text:
            continue
        plain = plain_field_extern(text)
        if plain == text:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(plain, encoding="utf-8", newline="\n")
        written += 1
    return written

def extern_from_stub(text: str) -> str:
    out: list[str] = []
    i = 0
    match = re.search(r"^(\s*(?:@:[^\n]*\n\s*)*)(class|interface)\b", text, re.M)
    if match is None or re.search(r"\bextern\s+(class|interface)\b", text):
        return text
    out.append(text[:match.start(2)] + "extern ")
    i = match.start(2)
    open_brace = text.index("{", i)
    out.append(text[i:open_brace + 1])
    i = open_brace + 1
    depth = 1
    member: list[str] = []
    while i < len(text) and depth > 0:
        ch = text[i]
        if ch == "{" and depth == 1:
            close = i
            nested = 0
            while close < len(text):
                if text[close] == "{":
                    nested += 1
                elif text[close] == "}":
                    nested -= 1
                    if nested == 0:
                        break
                close += 1
            out.append("".join(member).rstrip() + ";")
            member = []
            i = close + 1
            continue
        if ch == ";" and depth == 1:
            decl = "".join(member)
            decl = re.sub(r"(\bvar\s+\w+(?:\([^)]*\))?\s*:[^=;]+?)\s*=.*$", r"\1", decl, flags=re.S)
            out.append(decl + ";")
            member = []
            i += 1
            continue
        if ch == "}":
            depth -= 1
            if depth == 0:
                out.append("".join(member))
                out.append("}")
                out.append(text[i + 1:])
                break
        member.append(ch)
        i += 1
    extern = "".join(out)
    properties = re.findall(r"\bvar\s+(\w+)\s*\(\s*\w+\s*,\s*\w+\s*\)\s*:", extern)
    extern = re.sub(r"\bvar\s+(\w+)\s*\(\s*\w+\s*,\s*\w+\s*\)\s*:", r"var \1:", extern)
    for name in properties:
        extern = re.sub(rf"^[ \t]*(?:(?:public|private|static|inline|override)\s+)*function\s+(?:get|set)_{name}\b"
                        rf"[^;]*;[ \t]*\n?", "", extern, flags=re.M)
    return extern

def write_flash_native_externs(target: Path) -> tuple[int, int]:
    std = state.HAXE.parent / "std"
    removed = externalized = 0
    for source in sorted((state.RUNTIME / "flash").rglob("*.hx")):
        rel = source.relative_to(state.RUNTIME)
        staged = target / rel
        if not staged.exists():
            continue
        if (std / rel).exists():
            extern = plain_field_extern((std / rel).read_text(encoding="utf-8"))
            stub = staged.read_text(encoding="utf-8")
            missing = [
                (name, kind) for name, kind in re.findall(r"public\s+static\s+var\s+(\w+)\s*:\s*(\w+)", stub)
                if not re.search(rf"\b(?:var|final)\s+{name}\b", extern)
            ]
            if missing:
                close = extern.rindex("}")
                added = "".join(f"\tstatic var {name}(default,never) : {kind};\n" for name, kind in missing)
                extern = extern[:close] + added + extern[close:]
            staged.write_text(extern, encoding="utf-8", newline="\n")
            removed += 1
            continue
        text = staged.read_text(encoding="utf-8")
        extern = extern_from_stub(text)
        if extern != text:
            staged.write_text(extern, encoding="utf-8", newline="\n")
            externalized += 1
    return removed, externalized

def write_representative_project(target: Path) -> None:
    copy_runtime(target)
    converted, stats = as3_to_haxe.convert_text(REPRESENTATIVE_AS3)
    if stats.unsupported:
        raise ValueError(f"Representative AS3 still has unsupported constructs after conversion: {stats.unsupported}")
    sample = target / "port" / "check" / "Sample.hx"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text(converted, encoding="utf-8", newline="\n")
    (target / "Main.hx").write_text(MAIN_HX, encoding="utf-8", newline="\n")

def representative_compile() -> None:
    require_haxe()
    with tempfile.TemporaryDirectory(prefix="bh-port-haxe-") as td:
        work = Path(td)
        write_representative_project(work)
        subprocess.check_call([
            str(state.HAXE),
            "--cwd", str(work),
            "--class-path", str(work),
            "--main", "Main",
            "--interp",
        ])

def haxe_error_summary(output: str) -> str:
    counts: Counter[str] = Counter()
    first: dict[str, str] = {}
    for line in output.splitlines():
        match = state.ERROR_RE.match(line)
        if not match:
            continue
        message = match.group("message").strip()
        counts[message] += 1
        first.setdefault(message, line)
    if not counts:
        return "Haxe errors: no parsable diagnostics"
    lines = ["Haxe error census:"]
    for message, count in counts.most_common(12):
        lines.append(f"  {count}: {message}")
        lines.append(f"     first: {first[message]}")
    return "\n".join(lines)

def load_port_haxe_aliases(version: str | None = None) -> dict[str, str]:
    aliases: dict[str, str] = {}
    symbols = state.ROOT / "client" / "symbols" / f"{version or state.VERSION}.json"
    if symbols.exists():
        data = json.loads(symbols.read_text(encoding="utf-8"))
        for block in data.get("blocks", []):
            for row in block.get("classes", []):
                renamed = row[2]
                if state.PORT_CLASS_RE.fullmatch(renamed):
                    aliases[f"Class_{renamed.split('_', 1)[1]}"] = renamed
    readable = state.ROOT / "client" / "symbols" / f"{version or state.VERSION}.aliases.json"
    if readable.exists():
        data = json.loads(readable.read_text(encoding="utf-8"))
        for item in data.get("aliases", []):
            alias = item.get("alias")
            renamed = item.get("renamed")
            if alias and renamed:
                aliases[alias] = renamed.rsplit(".", 1)[-1]
    if "Xml" in aliases:
        aliases["XML"] = aliases["Xml"]
    aliases["Random_bhsrc"] = "Random"
    if "Xml" in aliases:
        aliases["LegacyXml"] = aliases["Xml"]
    aliases.update({"LegacyParser": "Parser", "LegacyPrinter": "Printer",
                    "LegacyXmlParserException": "XmlParserException"})
    return aliases

def comparison_cache_key(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(str(path.resolve()).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes() if path.exists() else b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()

def load_original_comparison(compare_methods, original: Path, symbols: Path,
                             ns_aliases: dict[str, str]) -> tuple[dict[str, dict], bool]:
    compare_file = Path(compare_methods.__file__)
    compare_pkg = compare_file.parent / "compare_methods_passes"
    compare_sources = [compare_file] + (sorted(compare_pkg.glob("*.py")) if compare_pkg.is_dir() else [])
    key = comparison_cache_key(original, symbols, *compare_sources)
    try:
        payload = pickle.loads(state.ORIGINAL_COMPARE_CACHE.read_bytes())
        if payload.get("key") == key and set(payload.get("facts", {})) == set(state.ORIGINAL_FACT_NAMES):
            for name in state.ORIGINAL_FACT_NAMES:
                target = getattr(compare_methods, name)
                target.clear()
                target.update(payload["facts"][name])
            if compare_methods._CANONICAL is not None:
                compare_methods._CANONICAL.clear()
            print(f"original comparison cache hit: {state.ORIGINAL_COMPARE_CACHE}")
            return payload["methods"], True
    except (OSError, EOFError, pickle.PickleError, AttributeError, ValueError, TypeError):
        pass

    original_blocks = compare_methods.swf_blocks(original)
    compare_methods.prepare(original_blocks, ns_aliases)
    methods = compare_methods.collect(original_blocks, ns_aliases=ns_aliases)
    facts = {name: getattr(compare_methods, name).copy() for name in state.ORIGINAL_FACT_NAMES}
    state.ORIGINAL_COMPARE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    state.ORIGINAL_COMPARE_CACHE.write_bytes(pickle.dumps({"key": key, "methods": methods, "facts": facts}, protocol=5))
    print(f"original comparison cache refreshed: {state.ORIGINAL_COMPARE_CACHE}")
    return methods, False
