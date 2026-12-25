"""macOS platform backend (Apple Silicon ARM64 & Intel x86_64)."""
from __future__ import annotations

import os
from pathlib import Path

from .base import PlatformBackend, RunCmdFn

STEAM_APP_ID = "202149"


def _brew_root() -> str:
    return "/opt/homebrew" if Path("/opt/homebrew").exists() else "/usr/local"


def _brew_prefix(pkg: str) -> Path | None:
    for base in (Path("/opt/homebrew/opt"), Path("/usr/local/opt")):
        p = base / pkg
        if p.exists():
            return p
    return None


class MacOSPlatform(PlatformBackend):
    name = "macos"
    system = "Darwin"
    exe_suffix = ""
    heaps_driver = "sdl"
    adoptium_os = "mac"

    @property
    def clang_arch(self) -> str:
        return "arm64" if self.machine in ("arm64", "aarch64") else "x86_64"

    @property
    def default_renderer(self) -> str:
        return "metal" if self.clang_arch == "arm64" else "opengl"

    @property
    def default_audio_mode(self) -> str:
        return "async-helper" if self.clang_arch == "arm64" else "native"

    @property
    def updater_asset_name(self) -> str:
        return f"DopamineBH-Updater-macos-{self.clang_arch}"

    def hxml_extra_defines(self) -> list[str]:
        return ["dopamine_metal"]

    def native_c_sources(self, native_dir: Path) -> list[Path]:
        return super().native_c_sources(native_dir) + [native_dir / "macos" / "metal_driver.m"]

    def native_test_sources(self, native_dir: Path) -> list[Path]:
        return super().native_test_sources(native_dir) + [native_dir / "macos" / "metal_driver.m"]

    def c_compiler(self) -> str:
        return "clang"

    def cxx_compiler(self) -> str:
        return "clang++"

    def steam_roots(self) -> list[Path]:
        return [Path.home() / "Library" / "Application Support" / "Steam"]

    def default_data_dir(self) -> Path:
        return Path.home() / "Library" / "Application Support" / "DopamineBH"

    def haxe_archive_name(self, version: str) -> str:
        return f"haxe-{version}-osx.tar.gz"

    def jre_bin_rel(self) -> Path:
        return Path("Contents") / "Home" / "bin" / "java"

    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        brew = _brew_root()
        flags = [
            "-O3", "-DNDEBUG", "-std=c11", "-fPIC", "-fno-strict-aliasing",
            "-fvisibility=hidden", "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC", "-DHL_STATIC",
            f"-I{staged / 'src'}", f"-I{staged / 'include'}",
            "-arch", arch, f"-I{brew}/include", "-DGL_SILENCE_DEPRECATION",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and arch == "arm64":
            flags.append("-mcpu=native")
        return flags

    def sdl2_cflags(self) -> list[str]:
        return [f"-I{_brew_root()}/include/SDL2"]

    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        flags = [
            "-arch", self.clang_arch,
            "-O3", "-DNDEBUG", "-fPIC", "-fno-strict-aliasing",
            "-fvisibility=hidden", "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC",
            f"-I{hl_src_patched / 'src'}",
            f"-I{native_dir / 'common'}",
            f"-I{native_dir}",
            f"-I{_brew_root()}/include",
            "-DDOPAMINE_HL_NATIVE",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and self.clang_arch == "arm64":
            flags.append("-mcpu=native")
        return flags

    def hlc_compile_flags(self, hlc_dir: Path, hl_src_patched: Path, cc: str) -> list[str]:
        flags = [
            "-arch", self.clang_arch,
            "-O3",
            "-DNDEBUG",
            "-fno-strict-aliasing",
            "-fvisibility=hidden",
            "-ffunction-sections",
            "-fdata-sections",
            "-Wno-everything",
            "-DHL_THREADS",
            "-DLIBHL_STATIC",
            f"-I{hlc_dir}",
            f"-I{hl_src_patched / 'src'}",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and self.clang_arch == "arm64":
            flags.append("-mcpu=native")
        return flags

    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        results: dict[str, Path] = {}
        common_dir = native_dir / "common"
        macos_dir = native_dir / "macos"

        fw_bin = out_dir / "Adobe AIR.framework" / "Versions" / "1.0" / "Adobe AIR_64"
        fw_bin.parent.mkdir(parents=True, exist_ok=True)
        # Universal (arm64 + x86_64) FRE shim so both native arm64 SteamAir and x86_64 Wwise resolve @rpath
        run_cmd(
            [
                "clang", "-O3", "-dynamiclib", "-arch", "arm64", "-arch", "x86_64",
                "-install_name", "@rpath/Adobe AIR.framework/Versions/1.0/Adobe AIR_64",
                f"-I{common_dir}",
                str(common_dir / "dopamine_fre.c"),
                "-o", str(fw_bin),
            ],
            cwd=cwd,
        )
        results["fre_shim"] = fw_bin

        audio_helper = out_dir / "dopamine-audio-helper"
        run_cmd(
            [
                "clang", "-O3", "-arch", "x86_64",
                f"-I{common_dir}",
                str(macos_dir / "audio_helper_macos.c"),
                str(fw_bin),
                "-Wl,-rpath,@executable_path",
                "-o", str(audio_helper),
                "-ldl", "-lpthread",
            ],
            cwd=cwd,
        )
        results["audio_helper"] = audio_helper
        return results

    def link_prefix_flags(self) -> list[str]:
        return ["-arch", self.clang_arch]

    def link_flags(self, out_dir: Path) -> list[str]:
        flags: list[str] = []
        fw_bin = out_dir / "Adobe AIR.framework" / "Versions" / "1.0" / "Adobe AIR_64"
        if fw_bin.exists():
            flags.append(str(fw_bin))
        for pkg in ("sdl2-compat", "sdl2", "libpng", "jpeg-turbo", "libuv", "zlib"):
            p = _brew_prefix(pkg)
            if p and (p / "lib").is_dir():
                flags += [f"-L{p / 'lib'}", f"-Wl,-rpath,{p / 'lib'}"]
        flags += [
            "-Wl,-dead_strip",
            "-Wl,-rpath,@executable_path",
            "-lSDL2", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lc++",
            "-framework", "OpenGL",
            "-framework", "Metal",
            "-framework", "QuartzCore",
            "-framework", "Cocoa",
            "-framework", "IOKit",
            "-framework", "CoreFoundation",
            "-framework", "CoreVideo",
            "-framework", "Security",
            "-framework", "AppKit",
        ]
        return flags

    def test_native_flags(self, native_dir: Path) -> list[str]:
        return [
            "-arch", self.clang_arch,
            "-O2", "-fobjc-arc",
            f"-I{native_dir / 'common'}",
            f"-I{native_dir / 'macos'}",
            "-Wl,-rpath,@executable_path/../client",
            "-lm", "-lpthread", "-ldl",
            "-framework", "Foundation",
            "-framework", "Metal",
            "-framework", "QuartzCore",
            "-framework", "IOKit",
            "-framework", "CoreFoundation",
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
        if not offline:
            env.setdefault("SteamAppId", STEAM_APP_ID)
            env.setdefault("SteamGameId", STEAM_APP_ID)
        steam_ane = resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "MacOS-x86-64"
        steam_fw = steam_ane / "SteamAir.framework"
        extra_paths = [str(client_dir)]
        for p in (steam_fw, steam_ane):
            if p.is_dir():
                extra_paths.append(str(p))
        cur = env.get("DYLD_FALLBACK_LIBRARY_PATH", "")
        env["DYLD_FALLBACK_LIBRARY_PATH"] = ":".join(extra_paths + ([cur] if cur else []))
        mcfg = (cfg or {}).get("macos") or {}
        renderer = str((cfg or {}).get("renderer", self.default_renderer))
        if mcfg.get("metalHud") and renderer == "metal":
            env["MTL_HUD_ENABLED"] = "1"
