"""Linux platform backend (x86_64 & ARM64, OpenGL + Winelib Wine64 Wwise audio helper)."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .base import PlatformBackend, RunCmdFn

WINE_HELPER_WRAPPER = """#!/bin/sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
WINE_DIR="$SCRIPT_DIR/wine-audio"

WINE_BIN="${DOPAMINE_WINE:-}"
if [ -z "$WINE_BIN" ]; then
    if command -v wine >/dev/null 2>&1; then
        WINE_BIN="$(command -v wine)"
    else
        for cand in \\
            "$HOME/.local/share/Steam/compatibilitytools.d"/*/files/bin/wine \\
            "/usr/share/steam/compatibilitytools.d"/*/files/bin/wine \\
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
"""


class LinuxPlatform(PlatformBackend):
    name = "linux"
    system = "Linux"
    exe_suffix = ""
    default_renderer = "opengl"
    heaps_driver = "sdl"
    adoptium_os = "linux"

    @property
    def default_audio_mode(self) -> str:
        return "async-helper"

    def c_compiler(self) -> str:
        return os.environ.get("CC") or ("clang" if shutil.which("clang") else "cc")

    def cxx_compiler(self) -> str:
        return os.environ.get("CXX") or ("clang++" if shutil.which("clang++") else "c++")

    def steam_roots(self) -> list[Path]:
        home = Path.home()
        return [
            home / ".steam" / "steam",
            home / ".local" / "share" / "Steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
        ]

    def default_data_dir(self) -> Path:
        return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "DopamineBH"

    def haxe_archive_name(self, version: str) -> str:
        return f"haxe-{version}-linux64.tar.gz"

    def jre_bin_rel(self) -> Path:
        return Path("bin") / "java"

    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        del arch
        return [
            "-O3", "-std=c11", "-fPIC", "-DLIBHL_EXPORTS", "-DHL_STATIC",
            "-D_GNU_SOURCE",
            f"-I{staged / 'src'}", f"-I{staged / 'include'}",
        ]

    def sdl2_cflags(self) -> list[str]:
        if shutil.which("pkg-config"):
            try:
                out = subprocess.check_output(["pkg-config", "--cflags", "sdl2"], text=True).strip()
                if out:
                    return shlex.split(out)
            except Exception:
                pass
        return ["-I/usr/include/SDL2"]

    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        return [
            "-O3", "-fPIC", "-D_GNU_SOURCE",
            f"-I{hl_src_patched / 'src'}",
            f"-I{native_dir / 'common'}",
            f"-I{native_dir}",
            "-DDOPAMINE_HL_NATIVE",
        ]

    def hlc_compile_flags(self, hlc_dir: Path, hl_src_patched: Path, cc: str) -> list[str]:
        warn_suppress = "-Wno-everything" if "clang" in Path(cc).name.lower() else "-w"
        return [
            "-O2",
            warn_suppress,
            "-DHL_THREADS",
            f"-I{hlc_dir}",
            f"-I{hl_src_patched / 'src'}",
        ]

    def _build_wine_audio_helper(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> Path | None:
        winegcc = shutil.which("winegcc")
        winebuild = shutil.which("winebuild")
        if not winegcc or not winebuild:
            print(
                "  | note: winegcc/winebuild not found; skipping Linux Wwise audio helper "
                "(install wine for game audio)",
                flush=True,
            )
            return None

        common_dir = native_dir / "common"
        linux_dir = native_dir / "linux"
        wine_dir = out_dir / "wine-audio"
        unix_dir = wine_dir / "x86_64-unix"
        wine_dir.mkdir(parents=True, exist_ok=True)
        unix_dir.mkdir(parents=True, exist_ok=True)

        spec_file = linux_dir / "dopamine_air.spec"
        air_dll_target = wine_dir / "dopamine_air.dll"
        air_so = wine_dir / "dopamine_air.dll.so"
        air_fake_pe = wine_dir / "Adobe AIR.dll"
        helper_exe_target = wine_dir / "DopamineBH-Audio.exe"

        # 1. MS-ABI Winelib FRE shim (no spaces in output name to avoid winegcc nm quoting bug)
        run_cmd(
            [
                winegcc, "-m64", "-O2", "-shared",
                str(spec_file),
                f"-I{common_dir}",
                str(common_dir / "dopamine_fre.c"),
                "-o", str(air_dll_target),
            ],
            cwd=cwd,
        )
        shutil.copy2(air_so, unix_dir / "dopamine_air.dll.so")

        # 2. Fake PE module named "Adobe AIR.dll" pointing to builtin dopamine_air.dll.so
        run_cmd(
            [
                winebuild, "--dll", "--fake-module", "-m64",
                "-E", str(spec_file),
                "-o", str(air_fake_pe),
            ],
            cwd=cwd,
        )

        # 3. Winelib audio helper (loopback TCP IPC + COM/WASAPI + POSIX->Wine path translation)
        run_cmd(
            [
                winegcc, "-m64", "-O2",
                f"-I{common_dir}",
                str(linux_dir / "audio_helper_linux_wine.c"),
                "-lole32", "-lws2_32",
                "-o", str(helper_exe_target),
            ],
            cwd=cwd,
        )

        # 4. Headless launcher wrapper invoked by native/linux/ane_linux.c
        helper_wrapper = out_dir / "dopamine-audio-helper"
        helper_wrapper.write_text(WINE_HELPER_WRAPPER, encoding="utf-8")
        helper_wrapper.chmod(0o755)
        return helper_wrapper

    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        results: dict[str, Path] = {}
        cc = self.c_compiler()
        common_dir = native_dir / "common"

        fre_so = out_dir / "libAdobeAIR.so"
        run_cmd(
            [
                cc, "-O3", "-shared", "-fPIC",
                "-Wl,-soname,libAdobeAIR.so",
                f"-I{common_dir}",
                str(common_dir / "dopamine_fre.c"),
                "-o", str(fre_so),
            ],
            cwd=cwd,
        )
        results["fre_shim"] = fre_so

        audio_helper = self._build_wine_audio_helper(out_dir, native_dir, run_cmd, cwd)
        if audio_helper is not None:
            results["audio_helper"] = audio_helper
        return results

    def link_prefix_flags(self) -> list[str]:
        return []

    def link_flags(self, out_dir: Path) -> list[str]:
        flags: list[str] = []
        fre_so = out_dir / "libAdobeAIR.so"
        if fre_so.exists():
            flags += [str(fre_so), "-Wl,-rpath,$ORIGIN"]
        flags += [
            "-Wl,--export-dynamic",
            "-lSDL2", "-lGL", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lstdc++",
        ]
        return flags

    def test_native_flags(self, native_dir: Path) -> list[str]:
        return [
            "-O2", "-std=c11", "-D_GNU_SOURCE",
            f"-I{native_dir / 'common'}",
            "-lm", "-lpthread", "-ldl",
        ]

    def launch_env_extras(
        self,
        resources_dir: Path,
        client_dir: Path,
        env: dict[str, str],
        *,
        offline: bool,
        cfg: dict | None = None,
    ) -> None:
        del resources_dir, client_dir
        if not offline:
            env.setdefault("SteamAppId", "291550")
            env.setdefault("SteamGameId", "291550")
        lcfg = (cfg or {}).get("linux") or {}
        sdl_driver = str(lcfg.get("sdlVideoDriver", "auto")).strip().lower()
        if sdl_driver in ("wayland", "x11"):
            env["SDL_VIDEODRIVER"] = sdl_driver
        wine_bin = str(lcfg.get("wineBinary", "")).strip()
        if wine_bin:
            env["DOPAMINE_WINE"] = wine_bin
        wine_pfx = str(lcfg.get("winePrefix", "")).strip()
        if wine_pfx:
            env["DOPAMINE_WINEPREFIX"] = wine_pfx

    def wrap_launch_cmd(self, cmd: list[str], cfg: dict | None = None) -> list[str]:
        lcfg = (cfg or {}).get("linux") or {}
        if lcfg.get("gamemode"):
            gm = shutil.which("gamemoderun")
            if gm:
                return [gm, *cmd]
        return cmd
