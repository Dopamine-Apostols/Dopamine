from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))
from tools import as3_to_haxe, port_version_names, workspace_paths
from tools.port_haxe_compile_passes import abc_repair, conversion_tables, hl_native, staging, state

_PASS_MODULES = (state, staging, abc_repair, conversion_tables, hl_native)
_PASS_EXPORTS = (
    (state, ('ROOT', 'PORT', 'HAXE', 'RUNTIME', 'RUNTIME_FLASH', 'RUNTIME_HL', 'RUNTIME_PRIVATE', 'GENERATED', 'NATIVE_CONVERTED', 'NATIVE_GENERATED', 'NATIVE_FIXES_KEY_FILE', 'PORT_BUILD', 'FULL_FLASH_SWF', 'RAW', 'BIFROST', 'BIFROST_TREE', 'TREE_KIND_FILE', 'VERSION', 'symbols_path', 'scripts_path', 'base_swf', 'FULL_FLASH_REPORT', 'FULL_FLASH_MARKDOWN', 'ORIGINAL_COMPARE_CACHE', 'ORIGINAL_FACT_NAMES', 'GENERATED_STDLIB_DIRS', 'GENERATED_STDLIB_KEPT_DIRS', 'GENERATED_STDLIB_FILES', 'FULL_INCLUDE_MACRO', 'FLASH_KEEP_MACRO', 'ERROR_RE', 'PORT_CLASS_RE', 'OPENFL_SRC', 'LIME_SRC', 'HL_FULL_INCLUDE_MACRO', 'HL_MAIN')),
    (staging, ('REPRESENTATIVE_AS3', 'MAIN_HX', 'require_haxe', 'copy_runtime', 'should_skip_generated_source', 'staged_text_cache', 'copy_filtered_generated_tree', 'PLAIN_FIELD_EXTERNS', '_FLASH_PROPERTY_RE', 'plain_field_extern', 'write_plain_field_externs', 'extern_from_stub', 'write_flash_native_externs', 'write_representative_project', 'representative_compile', 'haxe_error_summary', 'load_port_haxe_aliases', 'comparison_cache_key', 'load_original_comparison')),
    (abc_repair, ('COMPILED_ONLY_ALIASES', 'METHOD_KEY_RE', 'SCRIPT_KEY_RE', 'PORT_SURFACE_PREFIXES', 'HAXE_SURFACE_PREFIXES', 'HAXE_ROOT_SURFACE', 'PACKAGE_LOCAL_QNAME_CASE_FIXES', 'STRING_DEFAULT_SIGNATURE_REPAIRS', 'string_default_signature_replacements', 'restorable_signature_keys', '_encode_u30', '_encode_u32', '_ensure_optional_numeric_constants', '_rewrite_abc_string_indices', 'repair_package_local_qname_case_blocks', '_read_abc_trait_layout', '_abc_trait_body_layout', '_abc_layout', '_encode_enum_const_trait', '_local_instruction_index', 'repair_string_default_signature_blocks', 'repair_enum_instance_trait_blocks', 'ENUM_VALUE_OPS', 'ENUM_INDEX_OPS', '_branch_targets', 'repair_enum_script_init_blocks', '_literal_number', 'repair_native_script_init_blocks', '_method_info_region', '_method_locations', '_constant_indices', '_rewrite_abc_signatures', '_swf_body', '_swf_tags', 'restore_swf_stage_tags', '_rewrite_swf_abc_blocks', 'restore_package_local_qnames', 'restore_enum_instance_traits', 'restore_enum_script_initializers', 'restore_native_script_initializers', 'restore_string_default_signatures', 'restore_original_signatures', 'method_key_class', 'replace_method_key_class', 'align_port_haxe_methods', 'residual_category', 'residual_focus', 'add_residual_categories', 'append_residual_categories')),
    (conversion_tables, ('INITPROPERTY_RE', 'field_init_order_table', 'HOISTED_PROLOGUE_KINDS', 'hoisted_locals_table', '_RMW_OPS', '_receiver_expression', '_rmw_op', 'temp_receivers_table', '_STACK_PUSH', '_STACK_UNARY', '_STACK_BINARY', '_FIELD_READ_RE', '_ELEMENT_COERCE_RE', '_VECTOR_ELEMENT_COERCE_RE', 'MINED_ARRAY_REFERENCE_LOCALS', 'MINED_CONSTRUCTOR_REFERENCE_LOCALS', '_REFERENCE_STORE_RE', 'MINED_VECTOR_REFERENCE_LOCALS', '_VECTOR_REFERENCE_STORE_RE', 'ELEMENT_CONTAINERS', '_MAP_RECEIVER_COERCES', '_MAP_SPEC_COERCES', '_stack_effect', '_INT_CONSUMERS', '_consumer', '_int_consumed', '_join', '_expression_start', '_read_field', '_own_field_read', 'WIDE_ELEMENT_TYPES', 'element_types_table', 'double_store_int_owners', 'game_as3_files', 'as3_class_parents', 'as3_field_declarations', 'as3_method_return_declarations', 'as3_method_parameters', 'container_parameters', 'string_returning_methods', 'CONVERSION_TABLES_KEY', 'conversion_tables_key', 'load_cached_conversion_tables', 'write_field_init_order')),
    (hl_native, ('NET_GUARD_SITES', 'NET_CLASSES_RE', 'apply_net_guard', 'check_native_net_engine', 'STORAGE_SITES', 'apply_port_storage', 'HL_OPENFL_OWNED', 'FLASH_REFERENCE_RE', '_OPENFL_DECL_RE', '_type_params', 'write_openfl_flash_shims', 'HL_ADAPTATIONS', 'HL_LIBRARY_PATCHES', 'apply_hl_library_patches', 'apply_short_dynamic_calls', 'apply_hl_probes', 'UNARY_MINUS_RE', 'OPERAND_HEAD_RE', 'negation_operand_end', 'apply_hl_negation', 'MATH_ROUNDING_RE', 'apply_hl_math_rounding', 'MATH_FUNCTIONS_RE', 'apply_hl_math_functions', 'apply_hl_adaptations', 'SITE_MISMATCHES', 'VECTOR_ELEMENT_ARG_RE', 'apply_vector_element_downcasts', 'site_mismatch', 'GAME_TYPE_ENUM_FUNCTIONS', 'GAME_TYPE_REF_RE', 'GAME_TYPE_REFLECTION_RE', 'stage_game_type', 'GAME_DS_CLASSES', 'GAME_DS_PACKAGE', 'stage_game_ds', 'without_script_code', 'stage_boot_classes', 'NATIVE_FIXES_ADDED', 'IMAP_FIELD_RE', 'obfuscated_fields', 'IMAP_HAS_NEXT_RE', 'apply_hl_imap_calls', 'NUMBER_VECTOR_TYPES', 'apply_hl_vector_pushes', 'native_fixes_key', 'apply_native_fixes', 'migrate_native_tree')),
)


def _sync_exports() -> None:
    ns = globals()
    for mod, names in _PASS_EXPORTS:
        for name in names:
            ns[name] = getattr(mod, name)


_sync_exports()


def use_version(version: str) -> None:
    state.VERSION = version
    state.GENERATED = state.ROOT / "build" / "port-haxe" / version / "src"
    state.NATIVE_CONVERTED = state.ROOT / "build" / "port-haxe" / f"{version}-native" / "converted"
    state.NATIVE_GENERATED = state.ROOT / "build" / "port-haxe" / f"{version}-native" / "src"
    state.PORT_BUILD = state.ROOT / "build" / "port-haxe" / version
    state.FULL_FLASH_SWF = state.PORT_BUILD / "BrawlhallaAir.haxe.swf"
    state.FULL_FLASH_REPORT = state.PORT_BUILD / "method-compare.json"
    state.FULL_FLASH_MARKDOWN = state.PORT_BUILD / "method-compare.md"
    state.ORIGINAL_COMPARE_CACHE = state.PORT_BUILD / "original-compare-cache.pickle"
    if version != "10.11":
        for submod in _PASS_MODULES:
            port_version_names.apply_version_to_module(submod, version)
        port_version_names.apply_version_to_module(sys.modules[__name__], version)
        for mod_name in ("tools.compare_methods", "compare_methods"):
            mod = sys.modules.get(mod_name)
            if mod is not None and hasattr(mod, "use_version"):
                mod.use_version(version)
    _sync_exports()
    as3_to_haxe.use_version(version)

def full_flash_args(work: Path, swf: Path, *, emit_output: bool) -> list[str]:
    args = [
        str(HAXE),
        "--cwd", str(work),
        "--class-path", "src",
        "--macro", FULL_INCLUDE_MACRO,
        "--main", "port.runtime.FlashBoot",
        "--swf", str(swf),
        "--swf-version", "32",
        "--macro", FLASH_KEEP_MACRO,
    ]
    for define in os.environ.get("PORT_HAXE_DEFINES", "").split():
        args.extend(["-D", define])
    if not emit_output:
        args.append("--no-output")
    return args

def full_flash_compile(*, emit_output: bool = False, out: Path | None = None, mods: list[str] | None = None) -> int:
    require_haxe()
    write_field_init_order()
    convert_tree(GENERATED)
    out = out or FULL_FLASH_SWF
    if emit_output:
        out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bh-port-full-") as td, staged_text_cache(Path(td)):
        work = Path(td)
        src = work / "src"
        build = work / "build"
        src.mkdir(parents=True)
        build.mkdir()
        copied = copy_filtered_generated_tree(src)
        guarded = apply_net_guard(src, GENERATED, flash=True)
        stored = apply_port_storage(src, GENERATED)
        if mods:
            write_mod_list(src, mods)
        for source in sorted(RUNTIME_FLASH.rglob("*.hx")):
            staged = src / source.relative_to(RUNTIME_FLASH)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        if "port_smoke" in os.environ.get("PORT_HAXE_DEFINES", ""):
            apply_hl_probes(src, call="port.runtime.SmokeDriver.probe")
        native_removed, native_externs = write_flash_native_externs(src)
        externs = write_plain_field_externs(src)
        swf = out if emit_output else build / "full.swf"
        result = subprocess.run(
            full_flash_args(work, swf, emit_output=emit_output),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print(f"full Flash compile ({tree_kind()} tree) staged {copied} generated files plus runtime helpers,"
              f" {guarded} network sites behind the guard, {stored} save-data sites on the port's own storage,"
              f" and {externs} plain-field Flash externs; {native_removed} runtime stand-ins left to the std"
              f" externs, {native_externs} AIR stand-ins staged as externs")
        if result.stdout:
            print(result.stdout.rstrip())
            print(haxe_error_summary(result.stdout))
        if result.returncode == 0:
            print("full Flash Haxe compile OK")
            if emit_output:
                try:
                    restore_package_local_qnames(out)
                    restore_enum_instance_traits(out)
                    restore_enum_script_initializers(out)
                    restore_native_script_initializers(out)
                    restore_string_default_signatures(out)
                    restore_original_signatures(out)
                    restore_swf_stage_tags(out)
                except (OSError, ValueError, KeyError, IndexError) as error:
                    print(f"emitted ABC restoration failed: {error}", file=sys.stderr)
                    return 1
                print(f"output: {out}")
        return result.returncode

def tree_kind() -> str:
    return "bifrost" if BIFROST else "raw" if RAW else "platform"

def use_bifrost() -> None:
    if not (state.BIFROST_TREE / "src" / "as3").exists():
        raise FileNotFoundError(f"no Bifrost tree in {state.BIFROST_TREE}: run python tools/bifrost_build.py tree")
    state.BIFROST, state.RAW = True, False
    state.NATIVE_CONVERTED = state.BIFROST_TREE / "build" / "native-converted"
    state.NATIVE_GENERATED = state.BIFROST_TREE / "build" / "native-src"
    _sync_exports()

def convert_tree(output: Path, *, native: bool = False) -> None:
    args = (["convert", "--output", str(output), "--version", VERSION] + (["--native"] if native else [])
            + (["--raw"] if RAW else []))
    if BIFROST:
        args += ["--root", str(BIFROST_TREE)]
    only = [Path(p) for p in os.environ.get("PORT_CONVERT_ONLY", "").split(os.pathsep) if p.strip()]
    if only and output.exists():
        for source in only:
            rc = as3_to_haxe.main(args + ["--file", str(source)])
            if rc:
                raise RuntimeError(f"as3_to_haxe convert {source} failed ({rc})")
        (output / as3_to_haxe.CONVERT_KEY_FILE).write_text(f"partial-{time.time_ns()}\n", encoding="utf-8")
        print(f"converted only {len(only)} files into {output}")
        return
    rc = as3_to_haxe.main(args)
    if rc:
        raise RuntimeError(f"as3_to_haxe convert failed ({rc})")
    (output / TREE_KIND_FILE).write_text(tree_kind() + "\n", encoding="utf-8")

def check_tree_kind(output: Path) -> None:
    marker = output / TREE_KIND_FILE
    found = marker.read_text(encoding="utf-8").strip() if marker.exists() else "platform (unmarked)"
    if found != tree_kind():
        raise ValueError(f"{output} holds the {found} tree, this build wants {tree_kind()}: convert again")

def write_mod_list(target: Path, mods: list[str]) -> None:
    from tools import apply_platform

    converted, stats = as3_to_haxe.convert_text(apply_platform.mod_list(mods), "bh/platform/ModList.as")
    if stats.unsupported:
        raise ValueError(f"ModList: unsupported constructs {stats.unsupported}")
    out = target / "bh" / "platform" / "ModList.hx"
    out.write_text(converted, encoding="utf-8", newline="\n")
    print(f"mods built in: {', '.join(mods)}")

def compare_existing(out: Path | None = None) -> int:
    from tools import compare_methods

    out = out or FULL_FLASH_SWF
    if not out.exists():
        print(f"missing compiled Haxe SWF {out}: run build-flash first", file=sys.stderr)
        return 2

    original = base_swf()
    if not original.exists():
        print(f"missing comparison baseline {original}: run tools/export_as3.py first", file=sys.stderr)
        return 2
    symbols = symbols_path()
    ns_aliases = compare_methods.load_class_names(symbols)
    haxe_aliases = load_port_haxe_aliases()
    haxe_ns_aliases = {**ns_aliases, **haxe_aliases}
    original_methods, _cache_hit = load_original_comparison(compare_methods, original, symbols, ns_aliases)
    haxe_methods = compare_methods.collect(compare_methods.swf_blocks(out), haxe_aliases, haxe_ns_aliases)
    haxe_methods = align_port_haxe_methods(original_methods, haxe_methods)
    report = compare_methods.compare(
        original_methods,
        haxe_methods,
    )
    report["inputs"] = {"original": str(original), "compiled": str(out), "aliases": haxe_aliases}
    add_residual_categories(report)
    FULL_FLASH_REPORT.parent.mkdir(parents=True, exist_ok=True)
    FULL_FLASH_REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    FULL_FLASH_MARKDOWN.write_text(append_residual_categories(compare_methods.markdown(report), report), encoding="utf-8")
    t = report["totals"]
    print(
        f"{t['original']} original methods, {t['compiled']} Haxe methods: "
        + ", ".join(f"{s} {t.get(s, 0)}" for s in ("equal", "equivalent", "splice", "signature", "code", "missing", "extra"))
        + f" -> {FULL_FLASH_REPORT}"
    )
    for item in report["causes"][:10]:
        print(f"  {item['count']:6d}  {item['cause']}")
    return 0

def hl_check_args(work: Path, hl: Path, *, emit_output: bool, main: str | None = None) -> list[str]:
    args = [
        str(HAXE),
        "--cwd", str(work),
        "--class-path", "src",
        "--class-path", str(OPENFL_SRC),
        "--class-path", str(LIME_SRC),
        "--class-path", "lib-patches",
        "-D", "openfl=9.5.2",
        "-D", "lime=8.3.2",
        "--macro", "lime._internal.macros.DefineMacro.run()",
        "--macro", "openfl.utils._internal.ExtraParamsMacro.include()",
        "--macro", "allowPackage('flash')",
        "--macro", HL_FULL_INCLUDE_MACRO,
        "--hl", str(hl),
    ]
    if main:
        args.extend(["--main", main])
    for define in os.environ.get("PORT_HAXE_DEFINES", "").split():
        args.extend(["-D", define])
    if BIFROST:
        args.extend(["-D", "bifrost"])
    if not emit_output:
        args.append("--no-output")
    return args

def hl_check(*, convert: bool = True, out: Path | None = None, main: str | None = None,
             extra: list[Path] | None = None, export: tuple[Path, Path] | None = None) -> int:
    require_haxe()
    if not OPENFL_SRC.exists() or not LIME_SRC.exists():
        raise FileNotFoundError("Missing pinned OpenFL/Lime: run python tools/setup_openfl.py")
    migrate_native_tree()
    if convert:
        write_field_init_order()
        convert_tree(NATIVE_CONVERTED, native=True)
    check_tree_kind(NATIVE_CONVERTED)
    fixes = apply_native_fixes()
    if fixes is None:
        fixes = json.loads((NATIVE_GENERATED / "native-fixes.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="bh-port-hl-") as td, staged_text_cache(Path(td)):
        started = time.monotonic()
        work = Path(td)
        src = work / "src"
        src.mkdir(parents=True)
        copied = copy_filtered_generated_tree(src, NATIVE_GENERATED)
        for rel in (Path("flash") / "Boot.hx", Path("flash") / "Lib.hx"):
            (src / rel).write_text((NATIVE_GENERATED / rel).read_text(encoding="utf-8"), encoding="utf-8",
                                   newline="\n")
        for source in sorted(RUNTIME_HL.rglob("*.hx")):
            staged = src / source.relative_to(RUNTIME_HL)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        for source in extra or []:
            (src / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        shims, missing = write_openfl_flash_shims(src)
        adapted, short_calls = fixes["adaptations"], fixes["short_calls"]
        negations, roundings, math_functions = fixes["negations"], fixes["roundings"], fixes["math_functions"]
        guarded = stored = 0
        check_native_net_engine(src)
        type_sites = fixes["type_sites"]
        adapted += apply_hl_library_patches(work / "lib-patches")
        apply_hl_probes(src)
        if export is not None:
            game_out, engine_out = export
            for folder in (game_out / "src", engine_out / "runtime", engine_out / "lib-patches"):
                shutil.rmtree(folder, ignore_errors=True)
            game_files = engine_files = 0
            for path in sorted(src.rglob("*")):
                if path.is_dir():
                    continue
                rel = path.relative_to(src)
                converted = NATIVE_GENERATED / rel
                if converted.exists():
                    if path.read_text(encoding="utf-8") != converted.read_text(encoding="utf-8") \
                            and not os.environ.get("PORT_HL_PROBES"):
                        raise ValueError(f"staging changed the converted game file {rel.as_posix()}")
                    dest, game_files = game_out / "src" / rel, game_files + 1
                else:
                    dest, engine_files = engine_out / "runtime" / rel, engine_files + 1
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
            shutil.copytree(work / "lib-patches", engine_out / "lib-patches")
            print(f"exported {game_files} game files as converted to {game_out}; {engine_files} runtime files and"
                  f" {adapted - fixes['adaptations']} library patches to {engine_out}")
            return 0
        if out is not None:
            out.parent.mkdir(parents=True, exist_ok=True)
        staged_at = time.monotonic()
        limit = float(os.environ.get("PORT_HAXE_TIMEOUT", "300"))
        try:
            result = subprocess.run(hl_check_args(work, out or work / "check.hl", emit_output=out is not None,
                                                  main=main), text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limit)
        except subprocess.TimeoutExpired:
            print(f"HashLink Haxe compile stopped after {limit:.0f} s (PORT_HAXE_TIMEOUT): a macro that does not "
                  "finish? A normal compile takes ~20-30 s.")
            return 1
        print(f"HashLink build times: staging {staged_at - started:.1f} s, Haxe {time.monotonic() - staged_at:.1f} s")
        print(f"HashLink check ({tree_kind()} tree) staged {copied} generated files plus runtime helpers and {shims} OpenFL aliases,"
              f" {adapted} native adaptations, {short_calls} short dynamic calls padded, {negations} negations, {roundings} Math roundings, {math_functions} Math functions as AIR's,"
              f" {guarded} network sites behind the guard, {stored} save-data sites,"
              f" {type_sites} references to the game's own Type/enum map;"
              f" Flash names with no OpenFL class or stand-in: {', '.join(missing) or 'none'}")
        if result.stdout:
            print(result.stdout.rstrip())
            print(haxe_error_summary(result.stdout))
        if result.returncode == 0:
            print("HashLink Haxe check OK" + (f"; output: {out}" if out is not None else ""))
        if out is not None:
            kept = out.parent / "staged"
            shutil.rmtree(kept, ignore_errors=True)
            shutil.copytree(src, kept)
        return result.returncode

def compare_flash(out: Path | None = None) -> int:
    out = out or FULL_FLASH_SWF
    rc = full_flash_compile(emit_output=True, out=out)
    return rc if rc != 0 else compare_existing(out)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=("representative", "full-flash", "build-flash", "compare-existing", "compare-flash", "check-hl",
                 "build-hl"),
    )
    parser.add_argument("--out", type=Path, help="output SWF for build-flash/compare-existing/compare-flash; check-hl: also emit HashLink bytecode here")
    parser.add_argument("--mod", action="append", default=[],
                        help="build-flash: platform mod to register (bh/mods/<mod>), e.g. autopilot for the boot check")
    parser.add_argument("--with-platform", action="store_true",
                        help="convert the AIR build's tree (src/platform, hook lines) instead of the raw game; "
                             "needed for --mod")
    parser.add_argument("--bifrost", action="store_true",
                        help="Bifrost's tree (tools/bifrost_build.py tree) instead of the raw game, converted into "
                             "build/bifrost/root/build (the raw game's trees are not touched)")
    parser.add_argument("--smoke", action="store_true",
                        help="TEST build: compile in port.runtime.SmokeDriver (-D port_smoke), which reads "
                             "Documents\\Bifrost\\bh-port-smoke\\commands.txt; never the product")
    parser.add_argument("--no-convert", action="store_true",
                        help="check-hl/build-hl: use the existing converted tree instead of converting again")
    parser.add_argument("--low-priority", action="store_true",
                        help="run at below-normal priority (Windows; haxe and java inherit it): a compile beside a"
                             " soak or replay run leaves the game's frames alone")
    parser.add_argument("--version", default=workspace_paths.default_version(),
                        help="the game version (11.00), built in build/port-haxe/<ver> and <ver>-native")
    parser.add_argument("--engine", choices=("openfl", "heaps"), default="openfl",
                        help="check-hl: heaps type-checks the exported raw game against the new engine's flash.* "
                             "stand-ins over Heaps (tools/port_heaps_stubs.py; E1), with no OpenFL or Lime")
    args = parser.parse_args(argv)
    if args.low_priority and sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x4000)
    state.RAW = not args.with_platform
    _sync_exports()
    if args.version != VERSION:
        use_version(args.version)
    if args.bifrost:
        if args.with_platform or args.mod:
            parser.error("--bifrost is Bifrost's own tree: not with --with-platform or --mod")
        use_bifrost()
    if args.mod and RAW:
        parser.error("--mod builds in an AIR-build platform mod: it needs --with-platform")
    if args.smoke:
        os.environ["PORT_HAXE_DEFINES"] = (os.environ.get("PORT_HAXE_DEFINES", "") + " port_smoke").strip()
    if args.engine == "heaps":
        if args.command != "check-hl":
            parser.error("--engine heaps: check-hl only (E1 type-checks; the Heaps build comes with E2+)")
        from tools import port_heaps_stubs
        return port_heaps_stubs.dump() or port_heaps_stubs.stubs(check=True)
    if args.command == "check-hl":
        return hl_check(convert=not args.no_convert, out=args.out)
    if args.command == "build-hl":
        if args.out is None:
            parser.error("build-hl needs --out <absolute path>.hl")
        return hl_check(convert=not args.no_convert, out=args.out, main=HL_MAIN)
    if args.command == "representative":
        representative_compile()
        print("representative Haxe compile OK")
        return 0
    if args.command == "full-flash":
        return full_flash_compile()
    if args.command == "build-flash":
        return full_flash_compile(emit_output=True, out=args.out, mods=args.mod)
    if args.command == "compare-existing":
        return compare_existing(args.out)
    if args.command == "compare-flash":
        return compare_flash(args.out)
    raise AssertionError(args.command)

if workspace_paths.default_version() != VERSION:
    use_version(workspace_paths.default_version())

if __name__ == "__main__":
    raise SystemExit(main())
