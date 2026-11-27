"""Windows platform backend (x86_64, Direct3D 11/12)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from .base import PlatformBackend, RunCmdFn


class WindowsPlatform(PlatformBackend):
    name = "windows"
    system = "Windows"
    exe_suffix = ".exe"
    default_renderer = "dx11"
    heaps_driver = "dx"
    adoptium_os = "windows"

    @property
    def default_audio_mode(self) -> str:
        return "native"

    def c_compiler(self) -> str:
        return os.environ.get("CC") or ("clang" if shutil.which("clang") else "cl")

    def cxx_compiler(self) -> str:
        return os.environ.get("CXX") or ("clang++" if shutil.which("clang++") else "cl")

    def steam_roots(self) -> list[Path]:
        return [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam",
        ]

    def default_data_dir(self) -> Path:
        return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "DopamineBH"

    def haxe_archive_name(self, version: str) -> str:
        return f"haxe-{version}-win64.zip"

    def jre_bin_rel(self) -> Path:
        return Path("bin") / "java.exe"

    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        del arch
        return [
            "-O3", "-std=c11", "-DLIBHL_EXPORTS", "-DHL_STATIC",
            f"-I{staged / 'src'}", f"-I{staged / 'include'}",
        ]

    def sdl2_cflags(self) -> list[str]:
        return []

    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        return [
            "-O3",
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

    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        # shortcut: Windows Adobe AIR.dll shim uses clang/MinGW; add MSVC link step when tested on a Windows host
        cc = self.c_compiler()
        if cc == "cl":
            return {}
        fre_dll = out_dir / "Adobe AIR.dll"
        common_dir = native_dir / "common"
        run_cmd(
            [cc, "-O3", "-shared", f"-I{common_dir}", str(common_dir / "dopamine_fre.c"), "-o", str(fre_dll)],
            cwd=cwd,
        )
        return {"fre_shim": fre_dll}

    def link_prefix_flags(self) -> list[str]:
        return []

    def link_flags(self, out_dir: Path) -> list[str]:
        flags: list[str] = []
        fre_dll = out_dir / "Adobe AIR.dll"
        if fre_dll.exists():
            flags.append(str(fre_dll))
        flags += ["-lws2_32", "-lwinmm", "-lpsapi", "-lshell32", "-luser32"]
        return flags

    def test_native_flags(self, native_dir: Path) -> list[str]:
        return ["-O2", "-std=c11", f"-I{native_dir / 'common'}", "-lws2_32", "-lwinmm", "-lpsapi"]

    def launch_env_extras(
        self,
        resources_dir: Path,
        client_dir: Path,
        env: dict[str, str],
        *,
        offline: bool,
        cfg: dict | None = None,
    ) -> None:
        del resources_dir, client_dir, offline
        wcfg = (cfg or {}).get("windows") or {}
        prio = str(wcfg.get("gcThreadPriority", "normal")).strip().lower()
        if prio == "above-normal":
            env["HL_GC_THREAD_PRIORITY"] = "1"
        elif prio == "below-normal":
            env["HL_GC_THREAD_PRIORITY"] = "-1"
