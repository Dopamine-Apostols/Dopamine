"""Base contract for OS-specific DopamineBH build and runtime backends."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

RunCmdFn = Callable[..., None]


class LaunchBlocked(RuntimeError):
    """Raised from `launch_env_extras` to refuse a launch. The message is shown to the user as is."""


class PlatformBackend(ABC):
    name: str
    system: str
    exe_suffix: str = ""
    default_renderer: str = "opengl"
    heaps_driver: str = "sdl"
    adoptium_os: str = "linux"

    def __init__(self, machine: str) -> None:
        self.machine = machine.lower()

    @property
    def arch_tag(self) -> str:
        return "arm64" if self.machine in ("arm64", "aarch64") else self.machine

    @property
    def client_binary_name(self) -> str:
        return f"DopamineBH{self.exe_suffix}"

    @property
    def launcher_crate_name(self) -> str:
        return f"dopamine-studio-{self.name}"

    @property
    def launcher_binary_name(self) -> str:
        return f"{self.launcher_crate_name}{self.exe_suffix}"

    @property
    def updater_asset_name(self) -> str:
        return f"DopamineBH-Updater-{self.name}-{self.arch_tag}{self.exe_suffix}"

    @property
    def default_audio_mode(self) -> str:
        return "native"

    def hxml_extra_defines(self) -> list[str]:
        return []

    def hxml_driver_haxelib(self) -> str:
        return "hldx" if self.heaps_driver == "dx" else "hlsdl"

    def archiver(self) -> str:
        return "ar"

    def hashlink_driver_sources(self, staged: Path) -> list[tuple[Path, bool, list[str]]]:
        extra = self.sdl2_cflags() + ["-w"]
        return [
            (staged / "libs" / "sdl" / "sdl.c", False, extra),
            (staged / "libs" / "sdl" / "gl.c", False, extra),
        ]

    def hashlink_ui_sources(self, staged: Path) -> list[Path]:
        return [staged / "libs" / "ui" / "ui_stub.c"]

    @abstractmethod
    def c_compiler(self) -> str:
        ...

    @abstractmethod
    def cxx_compiler(self) -> str:
        ...

    @abstractmethod
    def steam_roots(self) -> list[Path]:
        ...

    @abstractmethod
    def default_data_dir(self) -> Path:
        ...

    @abstractmethod
    def haxe_archive_name(self, version: str) -> str:
        ...

    @abstractmethod
    def jre_bin_rel(self) -> Path:
        ...

    @abstractmethod
    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        ...

    @abstractmethod
    def sdl2_cflags(self) -> list[str]:
        ...

    def native_c_sources(self, native_dir: Path) -> list[Path]:
        return [
            native_dir / "common" / "dopamine_perf.c",
            native_dir / "common" / "dopamine_ane.c",
            native_dir / "common" / "dopamine_steam.c",
            native_dir / "common" / "dopamine_discord.c",
            native_dir / self.name / f"perf_{self.name}.c",
            native_dir / self.name / f"ane_{self.name}.c",
            native_dir / self.name / f"discord_{self.name}.c",
        ]

    def native_test_sources(self, native_dir: Path) -> list[Path]:
        return [
            native_dir / "common" / "dopamine_fre.c",
            native_dir / "common" / "dopamine_perf.c",
            native_dir / "common" / "dopamine_discord.c",
            native_dir / self.name / f"perf_{self.name}.c",
            native_dir / self.name / f"discord_{self.name}.c",
            native_dir / "tests" / "test_native.c",
        ]

    @abstractmethod
    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        ...

    @abstractmethod
    def hlc_compile_flags(self, hlc_dir: Path, hl_src_patched: Path, cc: str) -> list[str]:
        ...

    @abstractmethod
    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        ...

    @abstractmethod
    def link_prefix_flags(self) -> list[str]:
        ...

    @abstractmethod
    def link_flags(self, out_dir: Path) -> list[str]:
        ...

    @abstractmethod
    def test_native_flags(self, native_dir: Path) -> list[str]:
        ...

    def launch_env_extras(
        self,
        resources_dir: Path,
        client_dir: Path,
        env: dict[str, str],
        *,
        offline: bool,
        cfg: dict | None = None,
    ) -> None:
        del resources_dir, client_dir, env, offline, cfg
        return None

    def wrap_launch_cmd(self, cmd: list[str], cfg: dict | None = None) -> list[str]:
        del cfg
        return cmd
