"""Platform backend registry for DopamineBH.

All OS-specific build flags, native source lists, helper binaries, Steam discovery paths,
and launch environment overrides live strictly inside `pipeline/platforms/<os>.py`.
"""
from __future__ import annotations

import platform as _platform

from .base import LaunchBlocked, PlatformBackend
from .linux import LinuxPlatform
from .macos import MacOSPlatform
from .windows import WindowsPlatform

__all__ = [
    "LaunchBlocked",
    "PlatformBackend",
    "MacOSPlatform",
    "LinuxPlatform",
    "WindowsPlatform",
    "get_platform",
    "current",
]


def get_platform(system: str | None = None, machine: str | None = None) -> PlatformBackend:
    sys_name = system or _platform.system()
    mach = (machine or _platform.machine()).lower()
    if sys_name == "Darwin":
        return MacOSPlatform(mach)
    if sys_name == "Windows":
        return WindowsPlatform(mach)
    return LinuxPlatform(mach)


def current() -> PlatformBackend:
    return get_platform()
