"""End-to-end cross-platform DopamineBH native client builder.

Converts the user's own legal BrawlhallaAir.swf locally on their machine into:
  1. Decompiled & aliased AS3 (FFDec + symbol bridge for macOS/Linux/Windows builds)
  2. Native Haxe sources (AS3 -> Haxe converter + OpenFL Flash API metadata)
  3. Heaps 2.1.0 Flash stand-ins + DopamineBH high-performance engine overlay
  4. HL/C AOT C output (--hl build/client/c/main.c)
  5. Optimizing-compiler native binary (clang -O3 -arch arm64 / native arch) linked
     against patched HashLink 1.15 (parallel GC + QoS) and DopamineBH native C runtime
     (precision frame pacer, FRE ABI shim, async Wwise audio helper, fast UDP ringbuffer).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import hashlink_patch, paths, symbol_bridge, toolchain

REF_VERSION = "11.01.36"
TOTAL_STEPS = 8


class BuildError(Exception):
    pass


def step(n: int, msg: str) -> None:
    print(f"step {n}/{TOTAL_STEPS}: {msg}", flush=True)


def run_cmd(cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None, log: Path | None = None) -> None:
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tail: list[str] = []
    f = log.open("a", encoding="utf-8", errors="replace") if log else None
    try:
        if f:
            f.write(f"\n--- {time.strftime('%H:%M:%S')} {' '.join(cmd)}\n")
        assert proc.stdout is not None
        for line in proc.stdout:
            if f:
                f.write(line)
            s = line.rstrip("\r\n")
            tail.append(s)
            if len(tail) > 40:
                tail.pop(0)
            print("  | " + s[:240], flush=True)
        code = proc.wait()
    finally:
        if f:
            f.close()
    if code != 0:
        raise BuildError(f"Command failed (exit {code}): {' '.join(cmd[:4])}\n" + "\n".join(tail[-25:]))


def _symlink_force(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        if link.is_symlink() or link.is_file():
            link.unlink()
        else:
            shutil.rmtree(link)
    link.symlink_to(target, target_is_directory=target.is_dir())


def _brew_prefix(pkg: str) -> Path | None:
    for base in (Path("/opt/homebrew/opt"), Path("/usr/local/opt")):
        p = base / pkg
        if p.exists():
            return p
    return None


def _c_compiler() -> str:
    if platform.system() == "Darwin":
        return "clang"
    return os.environ.get("CC") or ("clang" if shutil.which("clang") else "cc")


def _build_linux_wine_audio_helper(out_dir: Path, native_dir: Path) -> Path | None:
    """Build Linux Wine64 out-of-process Wwise audio helper using Winelib (winegcc + winebuild).

    Brawlhalla's Steam depot on Linux ships Windows x86_64 SoundEngineExtension.dll (Wwise).
    Compiling a lightweight Winelib Adobe AIR.dll FRE shim and DopamineBH-Audio.exe.so helper
    lets the native Linux ELF client play full Wwise music & SFX through PipeWire/PulseAudio
    without running the game engine under Wine/Proton.
    """
    winegcc = shutil.which("winegcc")
    winebuild = shutil.which("winebuild")
    if not winegcc or not winebuild:
        print(
            "  | note: winegcc/winebuild not found; skipping Linux Wwise audio helper "
            "(install wine for game audio)",
            flush=True,
        )
        return None

    wine_dir = out_dir / "wine-audio"
    unix_dir = wine_dir / "x86_64-unix"
    wine_dir.mkdir(parents=True, exist_ok=True)
    unix_dir.mkdir(parents=True, exist_ok=True)

    spec_file = native_dir / "dopamine_air.spec"
    air_dll_target = wine_dir / "dopamine_air.dll"
    air_so = wine_dir / "dopamine_air.dll.so"
    air_fake_pe = wine_dir / "Adobe AIR.dll"
    helper_exe_target = wine_dir / "DopamineBH-Audio.exe"

    # 1. Compile MS-ABI Winelib FRE shim (no spaces in output name to avoid winegcc nm quoting bug)
    run_cmd(
        [
            winegcc, "-m64", "-O2", "-shared",
            str(spec_file),
            f"-I{native_dir}",
            str(native_dir / "dopamine_fre.c"),
            "-o", str(air_dll_target),
        ],
        cwd=ROOT,
    )
    shutil.copy2(air_so, unix_dir / "dopamine_air.dll.so")

    # 2. Generate Wine fake PE module named "Adobe AIR.dll" pointing to builtin dopamine_air.dll.so
    run_cmd(
        [
            winebuild, "--dll", "--fake-module", "-m64",
            "-E", str(spec_file),
            "-o", str(air_fake_pe),
        ],
        cwd=ROOT,
    )

    # 3. Compile Winelib audio helper binary (loopback TCP IPC + COM/WASAPI + POSIX->Wine path translation)
    run_cmd(
        [
            winegcc, "-m64", "-O2",
            f"-I{native_dir}",
            str(native_dir / "dopamine_audio_helper.c"),
            "-lole32", "-lws2_32",
            "-o", str(helper_exe_target),
        ],
        cwd=ROOT,
    )

    # 4. Write headless launcher wrapper script invoked by native/dopamine_ane.c
    helper_wrapper = out_dir / "dopamine-audio-helper"
    helper_wrapper.write_text(
        """#!/bin/sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
WINE_DIR="$SCRIPT_DIR/wine-audio"

WINE_BIN="${DOPAMINE_WINE:-}"
if [ -z "$WINE_BIN" ]; then
    if command -v wine >/dev/null 2>&1; then
        WINE_BIN="$(command -v wine)"
    else
        for cand in \
            "$HOME/.local/share/Steam/compatibilitytools.d"/*/files/bin/wine \
            "/usr/share/steam/compatibilitytools.d"/*/files/bin/wine \
            "$HOME/.local/share/Steam/steamapps/common"/Proton*/files/bin/wine; do
            if [ -x "$cand" ]; then
                WINE_BIN="$cand"
                break
            fi
        done
    fi
fi

if [ -z "$WINE_BIN" ] || [ ! -x "$WINE_BIN" ]; then
    echo "dopamine-audio-helper: wine binary not found" >&2
    exit 127
fi

WINEPREFIX="${DOPAMINE_WINEPREFIX:-${XDG_CACHE_HOME:-$HOME/.cache}/dopaminebh/wineprefix}"
mkdir -p "$(dirname "$WINEPREFIX")"

export WINEPREFIX
export WINEARCH="${WINEARCH:-win64}"
export WINEDLLPATH="$WINE_DIR${WINEDLLPATH:+:$WINEDLLPATH}"
export WINEDEBUG="${WINEDEBUG:--all}"
export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:-mscoree,mshtml=}"
# Keep Wine 100% headless so no X11/Wayland dialogs or focus steals ever occur; PipeWire/PulseAudio uses XDG_RUNTIME_DIR.
unset DISPLAY
unset WAYLAND_DISPLAY

exec "$WINE_BIN" "$WINE_DIR/DopamineBH-Audio.exe.so" "$@"
""",
        encoding="utf-8",
    )
    helper_wrapper.chmod(0o755)
    return helper_wrapper


def build_native_helpers(out_dir: Path) -> dict[str, Path]:
    """Compile cross-platform FRE shim and out-of-process Wwise audio helper (macOS ARM64 & Linux)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    native_dir = ROOT / "native"
    results: dict[str, Path] = {}
    sys_name = platform.system()
    cc = _c_compiler()

    if sys_name == "Darwin":
        fw_bin = out_dir / "Adobe AIR.framework" / "Versions" / "1.0" / "Adobe AIR_64"
        fw_bin.parent.mkdir(parents=True, exist_ok=True)
        # Universal (arm64 + x86_64) FRE shim so both native arm64 SteamAir and x86_64 Wwise resolve @rpath
        run_cmd(
            [
                "clang", "-O3", "-dynamiclib", "-arch", "arm64", "-arch", "x86_64",
                "-install_name", "@rpath/Adobe AIR.framework/Versions/1.0/Adobe AIR_64",
                f"-I{native_dir}",
                str(native_dir / "dopamine_fre.c"),
                "-o", str(fw_bin),
            ],
            cwd=ROOT,
        )
        results["fre_shim"] = fw_bin

        audio_helper = out_dir / "dopamine-audio-helper"
        run_cmd(
            [
                "clang", "-O3", "-arch", "x86_64",
                f"-I{native_dir}",
                str(native_dir / "dopamine_audio_helper.c"),
                str(fw_bin),
                "-Wl,-rpath,@executable_path",
                "-o", str(audio_helper),
                "-ldl", "-lpthread",
            ],
            cwd=ROOT,
        )
        results["audio_helper"] = audio_helper
    elif sys_name == "Linux":
        fre_so = out_dir / "libAdobeAIR.so"
        run_cmd(
            [
                cc, "-O3", "-shared", "-fPIC",
                "-Wl,-soname,libAdobeAIR.so",
                f"-I{native_dir}",
                str(native_dir / "dopamine_fre.c"),
                "-o", str(fre_so),
            ],
            cwd=ROOT,
        )
        results["fre_shim"] = fre_so

        audio_helper = _build_linux_wine_audio_helper(out_dir, native_dir)
        if audio_helper is not None:
            results["audio_helper"] = audio_helper
    return results


def ensure_hashlink_libs() -> tuple[Path, Path, Path]:
    """Return (hl_patched_src_dir, libhl.a, libhl_libs.a)."""
    arch = platform.machine().lower()
    tag = "arm64" if arch in ("arm64", "aarch64") else arch
    out = ROOT / "build" / f"hashlink-{tag}"
    libhl = out / "libhl.a"
    libhl_libs = out / "libhl_libs.a"
    patched = out / "hl-src-patched"
    if not (libhl.exists() and libhl_libs.exists() and (patched / "src" / "hl.h").exists()):
        hashlink_patch.build_native_hl_static(ROOT / ".tools" / "hashlink-src", out)
    return patched, libhl, libhl_libs


def _sync_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    want: set[Path] = set()
    for p in src.rglob("*"):
        if "__pycache__" in p.parts:
            continue
        if p.is_file():
            rel = p.relative_to(src)
            want.add(rel)
            out = dst / rel
            if out.exists() and out.stat().st_size == p.stat().st_size and out.read_bytes() == p.read_bytes():
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out)
    for p in list(dst.rglob("*")):
        if p.is_file() and p.relative_to(dst) not in want:
            p.unlink()


def stage_work_tree(work: Path, info: paths.InstallInfo) -> str:
    """Create isolated local work tree linking DopamineBH's tools, engine, symbols, and .tools."""
    work.mkdir(parents=True, exist_ok=True)
    ver = info.game_version
    if ver == "unknown":
        ver = "11.01.local"

    _symlink_force(work / ".tools", ROOT / ".tools")
    for sub in ("tools", "port"):
        _sync_tree(ROOT / "engine" / sub, work / sub)

    # Copy reference symbols into work/client/symbols
    sym_dst = work / "client" / "symbols"
    sym_dst.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "engine" / "symbols").glob("*.json"):
        if not f.name.startswith("10.11_to_") and not f.name.endswith(".recovered.json"):
            shutil.copy2(f, sym_dst / f.name)

    # Copy 10.11_to_11.01.36.json if present
    vnames_dir = work / "build" / "version-names"
    vnames_dir.mkdir(parents=True, exist_ok=True)
    ref_vnames = ROOT / "engine" / "symbols" / f"10.11_to_{REF_VERSION}.json"
    if ref_vnames.exists():
        shutil.copy2(ref_vnames, vnames_dir / ref_vnames.name)

    # Copy user's BrawlhallaAir.swf into work/versions/<ver>/BrawlhallaAir.swf (gitignored build/work/)
    ver_dir = work / "versions" / ver
    ver_dir.mkdir(parents=True, exist_ok=True)
    swf_dst = ver_dir / "BrawlhallaAir.swf"
    if not swf_dst.exists() or swf_dst.stat().st_size != info.swf_size or paths.sha256_file(swf_dst) != info.swf_sha256:
        shutil.copy2(info.swf_path, swf_dst)

    return ver


def decompile_and_bridge(work: Path, ver: str, log: Path) -> dict[str, str]:
    """Run FFDec, bridge symbols onto REF_VERSION if needed, apply aliases + fixups + recovered edits."""
    java = str(toolchain.java_bin())
    ffdec = str(toolchain.ffdec_jar())
    env = dict(os.environ, DOPAMINE_JAVA=java, FFDEC_JAR=ffdec, PYTHONUTF8="1")

    # Pass 1: FFDec rename + export + build local symbol map (without fixups yet so we can bridge aliases)
    run_cmd(
        [sys.executable, "-u", str(work / "tools" / "export_as3.py"),
         "--version", ver, "--ffdec", ffdec, "--no-fixups", "--update-map"],
        cwd=work, env=env, log=log,
    )

    sym_dir = work / "client" / "symbols"
    local_sym = sym_dir / f"{ver}.json"
    ref_sym = ROOT / "engine" / "symbols" / f"{REF_VERSION}.json"
    ref_aliases = ROOT / "engine" / "symbols" / f"{REF_VERSION}.aliases.json"
    ref_vnames = ROOT / "engine" / "symbols" / f"10.11_to_{REF_VERSION}.json"
    ref_recovered = ROOT / "engine" / "symbols" / f"{REF_VERSION}.recovered.json"

    ref_to_local: dict[str, str] = {}
    local_aliases_path = sym_dir / f"{ver}.aliases.json"
    local_vnames_path = work / "build" / "version-names" / f"10.11_to_{ver}.json"
    local_recovered_path = work / "build" / f"recovered-{ver}.json"

    if ver == REF_VERSION:
        shutil.copy2(ref_recovered, local_recovered_path)
    else:
        # Join through original obfuscated identifiers
        if str(work) not in sys.path:
            sys.path.insert(0, str(work))
        from tools import symbol_evidence  # type: ignore

        renamed_swf = work / "build" / "as3" / ver / "ffdec" / "renamed.swf"
        swf_strings = symbol_evidence.swf_strings(renamed_swf)
        ref_to_local = symbol_bridge.build_ref_to_local(ref_sym, local_sym)

        aliases_data, n_ok, n_skip = symbol_bridge.bridge_aliases(ref_sym, ref_aliases, local_sym, ver, swf_strings)
        local_aliases_path.write_text(json.dumps(aliases_data, indent=1) + "\n", encoding="utf-8")

        vnames_data, n_map, n_drop = symbol_bridge.bridge_version_names(ref_vnames, ref_to_local, ver)
        local_vnames_path.write_text(json.dumps(vnames_data, indent=0, sort_keys=True) + "\n", encoding="utf-8")

        rec_data = symbol_bridge.bridge_recovered_edits(ref_recovered, ref_to_local, aliases_data)
        local_recovered_path.write_text(json.dumps(rec_data, indent=1) + "\n", encoding="utf-8")

        print(
            f"  | symbol bridge {REF_VERSION} -> {ver}: {len(ref_to_local)} symbols, "
            f"{n_ok} aliases ({n_skip} skipped), {n_map} version names ({n_drop} dropped), "
            f"{len(rec_data)} recovered edits",
            flush=True,
        )

    # Pass 2: Apply aliases + as3_fixups (cached FFDec output is reused automatically!)
    run_cmd(
        [sys.executable, "-u", str(work / "tools" / "export_as3.py"),
         "--version", ver, "--ffdec", ffdec],
        cwd=work, env=env, log=log,
    )

    # Apply recovered method edits
    export_aliased = work / "build" / "as3" / ver / "ffdec" / "export-aliased" / "scripts"
    recovered_out = work / "src" / "as3-recovered" / ver
    if recovered_out.exists():
        shutil.rmtree(recovered_out)
    run_cmd(
        [sys.executable, "-u", str(work / "tools" / "recovered_edits.py"),
         "apply", "--edits", str(local_recovered_path),
         "--ffdec", str(export_aliased), "--out", str(recovered_out)],
        cwd=work, env=env, log=log,
    )
    return ref_to_local


def convert_to_haxe_and_heaps(work: Path, ver: str, log: Path, *, force: bool = False) -> tuple[Path, Path, Path, Path]:
    """Convert AS3 -> Haxe and generate Heaps 2.1.0 Flash stand-ins & patched Heaps libs."""
    raw_game = work / "build" / "official-game"
    openfl_engine = work / "build" / "official-openfl"
    henv = toolchain.haxe_env({"PYTHONUTF8": "1", "BH_PORT_HEAPS_DRIVER": "sdl" if os.name != "nt" else "dx"})

    aliases_file = work / "client" / "symbols" / f"{ver}.aliases.json"
    aliases_key = paths.sha256_file(aliases_file) if aliases_file.exists() else "none"
    stamp_file = raw_game / ".dopamine-aliases.sha256"
    cache_ok = (
        not force
        and (raw_game / "bh-raw-game.txt").exists()
        and (openfl_engine / "runtime").is_dir()
        and stamp_file.exists()
        and stamp_file.read_text(encoding="utf-8").strip() == aliases_key
    )

    if not cache_ok:
        shutil.rmtree(raw_game, ignore_errors=True)
        shutil.rmtree(openfl_engine, ignore_errors=True)
        # Convert AS3 -> Haxe raw game + OpenFL runtime/lib-patches
        run_cmd(
            [
                sys.executable, "-u", str(work / "tools" / "port_version_build.py"),
                "run", "--version", ver, "--",
                "port_raw_export.py",
                "--out", str(raw_game),
                "--openfl-engine", str(openfl_engine),
                "--openfl-only", "--no-build", "--convert", "--game-only",
            ],
            cwd=work, env=henv, log=log,
        )
        stamp_file.write_text(aliases_key + "\n", encoding="utf-8")
    else:
        print(f"  | Reusing cached Haxe conversion in {raw_game} (pass --force to reconvert)", flush=True)
        # Sync from version-translated staged port/runtime (NOT raw 10.11 work/port/runtime!)
        run_cmd(
            [sys.executable, "-u", str(work / "tools" / "port_version_build.py"), "stage", "--version", ver],
            cwd=work, env=henv, log=log,
        )
        stages = sorted(
            (p for p in (work / "build" / "version-tools" / ver).iterdir() if p.is_dir() and (p / "STAGE.json").exists()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        staged_rt_root = (stages[0] / "port" / "runtime") if stages else (work / "port" / "runtime")
        for rt_sub in (staged_rt_root / "haxe", staged_rt_root / "haxe-hl"):
            if rt_sub.is_dir():
                for p in rt_sub.rglob("*.hx"):
                    dst = openfl_engine / "runtime" / p.relative_to(rt_sub)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, dst)
        any_rt = next((openfl_engine / "runtime").rglob("*.hx"), None)
        if any_rt is not None:
            os.utime(any_rt, None)

    # Write minimal OpenFL build.hxml into openfl_engine so port_heaps_stubs.py dump can extract Flash XML types
    openfl_src = toolchain.haxelib_dir("openfl") / "src"
    lime_src = toolchain.haxelib_dir("lime") / "src"
    game_src = (raw_game / "src").resolve()
    include_macro = f"include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{game_src.as_posix()}', 'runtime'])"
    (openfl_engine / "build.hxml").write_text(
        "\n".join([
            "--cwd .",
            f"--class-path {game_src.as_posix()}",
            "--class-path runtime",
            f"--class-path {openfl_src.as_posix()}",
            f"--class-path {lime_src.as_posix()}",
            "--class-path lib-patches",
            "-D openfl=9.5.2",
            "-D lime=8.3.2",
            "--macro lime._internal.macros.DefineMacro.run()",
            "--macro openfl.utils._internal.ExtraParamsMacro.include()",
            "--macro allowPackage('flash')",
            f"--macro {include_macro}",
            "--main port.runtime.NativeMain",
            "--hl bin/game.hl",
        ]) + "\n",
        encoding="utf-8",
    )
    # Symlink openfl_engine/lib/openfl so port_heaps_stubs.py finds OPENFL_SRC = ENGINE / "lib" / "openfl" / "src"
    _symlink_force(openfl_engine / "lib" / "openfl", toolchain.haxelib_dir("openfl"))

    # Run port_heaps_stubs.py dump + stubs (--stage-only) via port_version_build so 10.11 names are version-translated!
    heaps_out = work / "build" / f"port-heaps-{ver}" / "e1"
    if force or not (heaps_out / "types.xml").exists():
        run_cmd(
            [
                sys.executable, "-u", str(work / "tools" / "port_version_build.py"),
                "run", "--version", ver, "--",
                "port_heaps_stubs.py", "--game", str(game_src), "--openfl-engine", str(openfl_engine.resolve()), "dump",
            ],
            cwd=work, env=henv, log=log,
        )
    run_cmd(
        [
            sys.executable, "-u", str(work / "tools" / "port_version_build.py"),
            "run", "--version", ver, "--",
            "port_heaps_stubs.py", "--stage-only", "--game", str(game_src), "--openfl-engine", str(openfl_engine.resolve()), "stubs",
        ],
        cwd=work, env=henv, log=log,
    )

    return game_src, heaps_out / "stubs", heaps_out / "runtime", heaps_out / "heaps-patched"


def _patch_text(text: str, old: str, new: str, where: str, *, optional: bool = False) -> str:
    n = text.count(old)
    if n == 1:
        return text.replace(old, new)
    if optional:
        print(f"  | note: optional patch skipped in {where} (matched {n} times): {old.strip()[:70]}", flush=True)
        return text
    raise BuildError(f"anchor matched {n} times in {where}: {old.strip()[:80]}")


def assemble_official_overlay(
    work: Path,
    game_src: Path,
    stubs_dir: Path,
    runtime_dir: Path,
    ref_to_local: dict[str, str],
) -> Path:
    """Apply DopamineBH official runtime & engine/game patches into an overlay classpath."""
    overlay = work / "build" / "dopamine-overlay"
    shutil.rmtree(overlay, ignore_errors=True)
    overlay.mkdir(parents=True, exist_ok=True)

    # 1. Copy DopamineBH official runtime (DopaminePerf, DopaminePacer, NcWindow, NativeAne, NcSaves, etc.)
    off_runtime = ROOT / "engine" / "official" / "runtime"
    for p in sorted(off_runtime.rglob("*.hx")):
        dst = overlay / p.relative_to(off_runtime)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)

    # 2. Apply ENGINE_PATCHES from engine/tools/nc_layer.py
    sys.path.insert(0, str(ROOT / "engine" / "tools"))
    import nc_layer  # type: ignore

    for rel, old, new in nc_layer.ENGINE_PATCHES:
        target = overlay / rel
        source = target if target.exists() else stubs_dir / rel
        if not source.exists():
            source = runtime_dir / rel
        if not source.exists():
            raise BuildError(f"engine patch source missing: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_patch_text(source.read_text(encoding="utf-8"), old, new, rel), encoding="utf-8")

    # 3. Apply GAME_PATCHES (translating any 11.01.36 FFDec IDs onto local version via ref_to_local)
    game_patches: dict[str, list[tuple[str, str]]] = {}
    for rel, old, new in nc_layer.GAME_PATCHES:
        if ref_to_local:
            stem = Path(rel).stem
            mapped_stem = symbol_bridge.translate_ffdec_token(stem, ref_to_local)
            rel = str(Path(rel).with_name(mapped_stem + Path(rel).suffix))
            old = symbol_bridge.translate_ffdec_text(old, ref_to_local)
            new = symbol_bridge.translate_ffdec_text(new, ref_to_local)
        game_patches.setdefault(rel, []).append((old, new))

    logged = 0
    for path in sorted(game_src.rglob("*.hx")):
        rel = path.relative_to(game_src).as_posix()
        text = path.read_text(encoding="utf-8")
        changed = text
        for old, new in game_patches.pop(rel, []):
            if rel == "HttpCall.hx" and changed.count(old) != 1:
                m = re.search(r"\b(var_\d+)\((var_\d+)\.data,(var_\d+)\);", changed)
                if m:
                    old = m.group(0)
                    new = f"{m.group(1)}(port.runtime.AirCoerce.forCallee({m.group(1)}, 0, {m.group(2)}.data),{m.group(3)});"
            changed = _patch_text(changed, old, new, f"game {rel}", optional=(rel.startswith("Class_")))
        changed, count = nc_layer.log_lines(changed)
        logged += count
        if changed != text:
            target = overlay / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(changed, encoding="utf-8")

    if game_patches:
        print(f"  | note: skipped non-matching optional game patches: {sorted(game_patches)}", flush=True)
    print(f"  | overlay ready at {overlay} ({logged} checksum log hooks)", flush=True)
    return overlay


def prepare_clean_heaps_lib(work: Path, heaps_patched: Path) -> Path:
    """Copy Heaps 2.1.0 and remove any *.hl.hx shadowed by heaps-patched (Haxe platform-suffix rule)."""
    dst = work / "build" / "heaps-clean"
    if not dst.exists():
        shutil.copytree(toolchain.haxelib_dir("heaps"), dst)
    for patched_hl in heaps_patched.rglob("*.hl.hx"):
        rel = patched_hl.relative_to(heaps_patched)
        (dst / rel).unlink(missing_ok=True)
    return dst


def compile_hlc_and_link(
    work: Path,
    out_dir: Path,
    game_src: Path,
    stubs_dir: Path,
    runtime_dir: Path,
    heaps_patched: Path,
    overlay_dir: Path,
    hl_src_patched: Path,
    libhl: Path,
    libhl_libs: Path,
    log: Path,
) -> Path:
    """Compile Haxe -> HL/C (main.c) and AOT-compile + link native ARM64/x64 executable."""
    out_dir.mkdir(parents=True, exist_ok=True)
    hlc_dir = out_dir / "c"
    shutil.rmtree(hlc_dir, ignore_errors=True)
    hlc_dir.mkdir(parents=True, exist_ok=True)

    heaps_clean = prepare_clean_heaps_lib(work, heaps_patched)
    format_dir = toolchain.haxelib_dir("format")
    hlsdl_dir = toolchain.haxelib_dir("hlsdl")

    hxml_path = out_dir / "dopamine-hlc.hxml"
    hxml_lines = [
        f"--cwd {work.as_posix()}",
        f"--class-path {game_src.as_posix()}",
        f"--class-path {stubs_dir.as_posix()}",
        f"--class-path {runtime_dir.as_posix()}",
        "--macro allowPackage('flash')",
        f"--macro include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{game_src.as_posix()}'])",
        "--main port.engine.HeapsMain",
        f"--hl {(hlc_dir / 'main.c').as_posix()}",
        "-D hl-ver=1.15.0",
        "-D hlsdl=1.15.0",
        "-D heaps=2.1.0",
        "-D format=3.7.1",
        "-D bh_port_gc_marks",
        "-D openfl_big_endian",
        f"--class-path {heaps_clean.as_posix()}",
        f"--class-path {format_dir.as_posix()}",
        f"--class-path {hlsdl_dir.as_posix()}",
        f"--class-path {heaps_patched.as_posix()}",
        f"--class-path {overlay_dir.as_posix()}",
    ]
    hxml_path.write_text("\n".join(hxml_lines) + "\n", encoding="utf-8")

    # Step 7: Haxe -> HL/C
    step(7, "Compiling Haxe game + DopamineBH engine to HL/C AOT source")
    t0 = time.monotonic()
    run_cmd([str(toolchain.haxe_bin()), str(hxml_path)], cwd=work, env=toolchain.haxe_env(), log=log)
    c_files = list(hlc_dir.rglob("*.c"))
    print(f"  | Haxe -> HL/C finished in {time.monotonic() - t0:.1f}s ({len(c_files)} C units)", flush=True)

    # Step 8: Compile HL/C + DopamineBH native C + link with patched HashLink
    step(8, "Compiling native optimized binary (clang -O3) + linking patched HashLink")
    t1 = time.monotonic()
    bin_path = out_dir / ("DopamineBH.exe" if platform.system() == "Windows" else "DopamineBH")
    native_dir = ROOT / "native"
    arch = platform.machine().lower()
    sys_name = platform.system()

    cc = _c_compiler()
    # Compile DopamineBH native modules separately for clean warning hygiene & fast relink
    obj_dir = out_dir / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    common_flags = ["-O3", "-fPIC", f"-I{hl_src_patched / 'src'}", f"-I{native_dir}", "-DDOPAMINE_HL_NATIVE"]
    if sys_name == "Darwin":
        arch_flag = "arm64" if arch in ("arm64", "aarch64") else "x86_64"
        common_flags = ["-arch", arch_flag] + common_flags

    native_objs: list[Path] = []
    for src_name in ("dopamine_perf.c", "dopamine_ane.c"):
        obj = obj_dir / (Path(src_name).stem + ".o")
        run_cmd([cc, *common_flags, "-c", str(native_dir / src_name), "-o", str(obj)], cwd=ROOT, log=log)
        native_objs.append(obj)

    # Compile HL/C main.c (includes all generated hlc translation units)
    hlc_obj = obj_dir / "hlc_main.o"
    warn_suppress = "-Wno-everything" if "clang" in Path(cc).name.lower() else "-w"
    hlc_flags = [
        "-O2",  # O2 on mega-translation-unit gives near-O3 perf with 3x faster compile & lower RAM
        warn_suppress,
        "-DHL_THREADS",
        f"-I{hlc_dir}",
        f"-I{hl_src_patched / 'src'}",
    ]
    if sys_name == "Darwin":
        hlc_flags = ["-arch", "arm64" if arch in ("arm64", "aarch64") else "x86_64"] + hlc_flags

    run_cmd([cc, *hlc_flags, "-c", str(hlc_dir / "main.c"), "-o", str(hlc_obj)], cwd=ROOT, log=log)

    # Link final native binary
    link_cmd = [cc]
    if sys_name == "Darwin":
        link_cmd += ["-arch", "arm64" if arch in ("arm64", "aarch64") else "x86_64"]
    link_cmd += [
        str(hlc_obj),
        *[str(o) for o in native_objs],
        str(libhl_libs),
        str(libhl),
        "-o", str(bin_path),
    ]

    if sys_name == "Darwin":
        fw_bin = out_dir / "Adobe AIR.framework" / "Versions" / "1.0" / "Adobe AIR_64"
        if fw_bin.exists():
            link_cmd.append(str(fw_bin))
        for pkg in ("sdl2-compat", "sdl2", "libpng", "jpeg-turbo", "libuv", "zlib"):
            p = _brew_prefix(pkg)
            if p and (p / "lib").is_dir():
                link_cmd += [f"-L{p / 'lib'}", f"-Wl,-rpath,{p / 'lib'}"]
        link_cmd += [
            "-Wl,-rpath,@executable_path",
            "-lSDL2", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lc++",
            "-framework", "OpenGL",
            "-framework", "Cocoa",
            "-framework", "IOKit",
            "-framework", "CoreFoundation",
            "-framework", "CoreVideo",
            "-framework", "Security",
            "-framework", "AppKit",
        ]
    elif sys_name == "Linux":
        fre_so = out_dir / "libAdobeAIR.so"
        if fre_so.exists():
            link_cmd += [str(fre_so), "-Wl,-rpath,$ORIGIN"]
        link_cmd += [
            "-Wl,--export-dynamic",
            "-lSDL2", "-lGL", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lstdc++",
        ]

    run_cmd(link_cmd, cwd=ROOT, log=log)
    print(f"  | Native binary built in {time.monotonic() - t1:.1f}s -> {bin_path} ({bin_path.stat().st_size / (1024*1024):.1f} MB)", flush=True)
    return bin_path


def build_all(
    game_dir: Path | None = None,
    work_dir: Path | None = None,
    out_dir: Path | None = None,
    force: bool = False,
) -> Path:
    started = time.monotonic()
    work = (work_dir or (ROOT / "build" / "work")).resolve()
    out = (out_dir or (ROOT / "build" / "client")).resolve()
    log = work / "dopamine-build.log"

    step(1, "Discovering and validating local Brawlhalla installation")
    installs = paths.find_installs(game_dir)
    if not installs:
        raise BuildError("No Brawlhalla installation found. Pass --game <path-to-Brawlhalla>.")
    info = installs[0]
    print(f"  | Found Brawlhalla {info.game_version} ({info.platform_kind}) at {info.resources_dir}", flush=True)
    print(f"  | SWF SHA-256: {info.swf_sha256[:16]}... ({info.swf_size:,} bytes)", flush=True)

    step(2, "Building patched native HashLink runtime and DopamineBH C helpers")
    toolchain.ensure_haxelib_shim()
    hl_patched, libhl, libhl_libs = ensure_hashlink_libs()
    helpers = build_native_helpers(out)
    print(f"  | HashLink libs: {libhl.name}, {libhl_libs.name}; helpers: {', '.join(helpers)}", flush=True)

    step(3, "Staging local work directory and running FFDec decompiler")
    ver = stage_work_tree(work, info)

    step(4, "Bridging version symbols, applying aliases, fixups, and recovered edits")
    ref_to_local = decompile_and_bridge(work, ver, log)

    step(5, "Converting ActionScript 3 to native Haxe and generating Heaps Flash stand-ins")
    game_src, stubs_dir, runtime_dir, heaps_patched = convert_to_haxe_and_heaps(work, ver, log, force=force)

    step(6, "Applying DopamineBH engine overlay (precision pacer, P-core QoS, fast UDP, direct present)")
    overlay_dir = assemble_official_overlay(work, game_src, stubs_dir, runtime_dir, ref_to_local)

    bin_path = compile_hlc_and_link(
        work, out, game_src, stubs_dir, runtime_dir, heaps_patched, overlay_dir,
        hl_patched, libhl, libhl_libs, log,
    )

    manifest = {
        "game_version": info.game_version,
        "swf_sha256": info.swf_sha256,
        "resources_dir": str(info.resources_dir),
        "binary": str(bin_path),
        "arch": platform.machine(),
        "os": platform.system(),
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_seconds": round(time.monotonic() - started, 1),
    }
    (out / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"DopamineBH native build complete in {time.monotonic() - started:.1f}s -> {bin_path}", flush=True)
    return bin_path
