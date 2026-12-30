"""Windows platform backend (x86_64, Direct3D 11 via MSYS2 CLANG64 LLVM)."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .base import PlatformBackend, RunCmdFn


def _clang64_bin() -> Path | None:
    for cand in (
        Path(os.environ.get("MINGW_PREFIX", "")) / "bin" if os.environ.get("MINGW_PREFIX") else None,
        Path(r"C:\msys64\clang64\bin"),
    ):
        if cand is not None and cand.is_dir():
            return cand
    return None


def _find_tool(env_key: str, names: tuple[str, ...], fallback: str) -> str:
    env_val = os.environ.get(env_key)
    if env_val:
        return env_val
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    bin_dir = _clang64_bin()
    if bin_dir is not None:
        for name in names:
            cand = bin_dir / (name if name.lower().endswith(".exe") else f"{name}.exe")
            if cand.is_file():
                return str(cand)
    return fallback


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

    @property
    def updater_asset_name(self) -> str:
        return "DopamineBH-Updater-windows-x64.exe"

    def c_compiler(self) -> str:
        return _find_tool("CC", ("clang",), "clang")

    def cxx_compiler(self) -> str:
        return _find_tool("CXX", ("clang++",), "clang++")

    def archiver(self) -> str:
        return _find_tool("AR", ("llvm-ar", "ar"), "llvm-ar")

    def _sysroot_dir(self) -> Path | None:
        cc_path = Path(self.c_compiler())
        if cc_path.is_file() and cc_path.parent.name.lower() == "bin":
            root = cc_path.parent.parent
            if (root / "include").is_dir() and (root / "lib").is_dir():
                return root
        bin_dir = _clang64_bin()
        return bin_dir.parent if bin_dir is not None else None

    def steam_roots(self) -> list[Path]:
        roots: list[Path] = []
        if sys.platform == "win32":
            try:
                import winreg  # type: ignore

                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                    val, _ = winreg.QueryValueEx(k, "SteamPath")
                    if val:
                        roots.append(Path(val))
            except OSError:
                pass
        roots.extend([
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam",
        ])
        return roots

    def default_data_dir(self) -> Path:
        return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "DopamineBH"

    def haxe_archive_name(self, version: str) -> str:
        return f"haxe-{version}-win64.zip"

    def jre_bin_rel(self) -> Path:
        return Path("bin") / "java.exe"

    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        del arch
        flags = [
            "-O3", "-DNDEBUG", "-std=c11", "-fno-strict-aliasing",
            "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC", "-DHL_STATIC",
            "-DUNICODE", "-D_UNICODE", "-D_WIN32_WINNT=0x0A00",
            f"-I{staged / 'src'}", f"-I{staged / 'include'}",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1":
            flags.append("-march=native")
        sysroot = self._sysroot_dir()
        if sysroot is not None:
            flags.append(f"-I{sysroot / 'include'}")
        return flags

    def hashlink_driver_sources(self, staged: Path) -> list[tuple[Path, bool, list[str]]]:
        return [
            (staged / "libs" / "directx" / "directx.cpp", True, ["-w"]),
            (staged / "libs" / "directx" / "gamecontroller.c", False, ["-w", "-Wno-incompatible-pointer-types"]),
            (staged / "libs" / "directx" / "window.c", False, ["-w", "-Wno-incompatible-pointer-types"]),
        ]

    def hashlink_ui_sources(self, staged: Path) -> list[Path]:
        return [staged / "libs" / "ui" / "ui_win.c"]

    def sdl2_cflags(self) -> list[str]:
        return []

    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        flags = [
            "-O3", "-DNDEBUG", "-fno-strict-aliasing",
            "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC",
            "-D_WIN32_WINNT=0x0A00",
            f"-I{hl_src_patched / 'src'}",
            f"-I{native_dir / 'common'}",
            f"-I{native_dir}",
            "-DDOPAMINE_HL_NATIVE",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1":
            flags.append("-march=native")
        return flags

    def hlc_compile_flags(self, hlc_dir: Path, hl_src_patched: Path, cc: str) -> list[str]:
        warn_suppress = "-Wno-everything" if "clang" in Path(cc).name.lower() else "-w"
        flags = [
            "-O3",
            "-DNDEBUG",
            "-fno-strict-aliasing",
            "-ffunction-sections",
            "-fdata-sections",
            warn_suppress,
            "-DHL_THREADS",
            "-DLIBHL_STATIC",
            "-DUNICODE",
            "-D_UNICODE",
            "-DWIN32_LEAN_AND_MEAN",
            "-DNOMINMAX",
            "-D_WIN32_WINNT=0x0A00",
            f"-I{hlc_dir}",
            f"-I{hl_src_patched / 'src'}",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1":
            flags.append("-march=native")
        return flags

    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        cc = self.c_compiler()
        fre_dll = out_dir / "Adobe AIR.dll"
        fre_implib = out_dir / "libAdobeAIR.dll.a"
        common_dir = native_dir / "common"
        run_cmd(
            [
                cc, "-O3", "-shared",
                f"-I{common_dir}",
                str(common_dir / "dopamine_fre.c"),
                f"-Wl,--out-implib,{fre_implib}",
                "-o", str(fre_dll),
            ],
            cwd=cwd,
        )
        return {"fre_shim": fre_dll, "fre_implib": fre_implib}

    def link_prefix_flags(self) -> list[str]:
        flags = ["-municode", "-Wl,--gc-sections"]
        if os.environ.get("DOPAMINE_KEEP_SYMBOLS") != "1":
            flags.append("-Wl,--strip-all")
        return flags

    def link_flags(self, out_dir: Path) -> list[str]:
        flags: list[str] = []
        fre_implib = out_dir / "libAdobeAIR.dll.a"
        fre_dll = out_dir / "Adobe AIR.dll"
        if fre_implib.exists():
            flags.append(str(fre_implib))
        elif fre_dll.exists():
            flags.append(str(fre_dll))

        sysroot = self._sysroot_dir()
        if sysroot is not None:
            lib_dir = sysroot / "lib"
            flags.append(f"-L{lib_dir}")
            # Prefer static third-party archives when present so DopamineBH.exe runs standalone
            # without needing MSYS2 DLLs on PATH. Put libz.a before libturbojpeg.a (which bundles
            # internal zlib objects in libjpeg-turbo 3.x) and allow that benign duplicate.
            static_libs = ("libpng.a", "libz.a", "libturbojpeg.a", "libuv.a")
            if all((lib_dir / name).is_file() for name in static_libs):
                flags.append("-Wl,--allow-multiple-definition")
                flags.extend(str(lib_dir / name) for name in static_libs)
            else:
                flags += ["-lpng", "-lz", "-lturbojpeg", "-luv"]
            if (lib_dir / "libc++.a").is_file():
                flags += ["-Wl,-Bstatic", "-lc++", "-Wl,-Bdynamic"]
            else:
                flags.append("-lc++")
        else:
            flags += ["-lpng", "-lz", "-lturbojpeg", "-luv", "-lc++"]

        flags += [
            "-ld3d11", "-ldxgi", "-ld3dcompiler", "-lxinput9_1_0", "-ldinput8",
            "-ldbghelp", "-lws2_32", "-lwinmm", "-lpsapi", "-lshell32",
            "-luser32", "-lgdi32", "-lole32", "-loleaut32", "-luuid",
            "-liphlpapi", "-lcrypt32", "-limm32", "-ladvapi32", "-luserenv",
            "-lcomdlg32", "-lversion", "-lbcrypt", "-lsynchronization",
        ]
        return flags

    def test_native_flags(self, native_dir: Path) -> list[str]:
        return [
            "-O2", "-std=c11",
            "-D_WIN32_WINNT=0x0A00",
            f"-I{native_dir / 'common'}",
            "-lws2_32", "-lwinmm", "-lpsapi", "-lole32",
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
        del resources_dir
        if not offline:
            env.setdefault("SteamAppId", "291550")
            env.setdefault("SteamGameId", "291550")
        extra_paths = [str(client_dir)]
        bin_dir = _clang64_bin()
        if bin_dir is not None:
            extra_paths.append(str(bin_dir))
        cur = env.get("PATH", "")
        env["PATH"] = os.pathsep.join(extra_paths + ([cur] if cur else []))
        wcfg = (cfg or {}).get("windows") or {}
        prio = str(wcfg.get("gcThreadPriority", "normal")).strip().lower()
        if prio == "above-normal":
            env["HL_GC_THREAD_PRIORITY"] = "1"
        elif prio == "below-normal":
            env["HL_GC_THREAD_PRIORITY"] = "-1"
