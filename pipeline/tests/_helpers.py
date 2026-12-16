"""Shared helpers for DopamineBH pipeline unit tests."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.platforms import linux as linux_platform

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# The real sysfs reader, for TestHybridGpuOffload. pin_drm_gpus() pins the module attribute below.
REAL_LIST_DRM_GPUS = linux_platform.list_drm_gpus
_gpu_pin = mock.patch.object(linux_platform, "list_drm_gpus", return_value=[])
_gpu_pin_active = False


def pin_drm_gpus() -> None:
    """Stub Linux DRM GPU discovery so launch_env tests do not pick up the host machine's GPUs."""
    global _gpu_pin_active
    if not _gpu_pin_active:
        _gpu_pin.start()
        _gpu_pin_active = True


def unpin_drm_gpus() -> None:
    global _gpu_pin_active
    if _gpu_pin_active:
        _gpu_pin.stop()
        _gpu_pin_active = False


def native_steam_probe() -> linux_platform.SteamClientProbe:
    """A host with native Steam: keeps online-mode tests independent of the machine running them."""
    return linux_platform.SteamClientProbe(
        lib=Path("/native/Steam/linux64/steamclient.so"),
        lib_is_flatpak=False,
        flatpak_steam_running=False,
        flatpak_pid_isolated=False,
    )


def ensure_engine_tools_path() -> None:
    tools_dir = str(ROOT / "engine" / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)


def find_haxe_bin() -> Path | None:
    candidates = (
        (ROOT / ".tools" / "haxe" / "haxe.exe", ROOT / ".tools" / "haxe" / "haxe")
        if sys.platform == "win32"
        else (ROOT / ".tools" / "haxe" / "haxe", ROOT / ".tools" / "haxe" / "haxe.exe")
    )
    found = next((p for p in candidates if p.exists()), None)
    if found is None and os.environ.get("CI", "").lower() == "true":
        raise AssertionError(
            "Portable Haxe binary not found in .tools/haxe under CI=true; "
            "run 'python dopamine.py setup --haxe-only' before tests."
        )
    return found


def load_fixture(name: str, replacements: dict[str, str] | None = None) -> str:
    text = (FIXTURES_DIR / name).read_text(encoding="utf-8")
    if replacements:
        for token, value in replacements.items():
            text = text.replace(token, value)
    return text


def write_files(base: Path, files: dict[str, str]) -> None:
    for rel, code in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code, encoding="utf-8")


def run_haxe_interp(
    haxe_bin: Path,
    main: str,
    classpaths: list[Path],
    *,
    allow_flash: bool = True,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd: list[str] = [str(haxe_bin)]
    for cp in classpaths:
        cmd.extend(["-cp", str(cp)])
    if allow_flash:
        cmd.extend(["--macro", "allowPackage('flash')"])
    cmd.extend(["--main", main, "--interp"])
    env = dict(os.environ)
    std_dir = haxe_bin.parent / "std"
    if std_dir.is_dir():
        env["HAXE_STD_PATH"] = str(std_dir)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(cmd, capture_output=True, text=True, env=env)
