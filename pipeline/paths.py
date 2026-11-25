"""Cross-platform Brawlhalla installation discovery and inspection.

Supports:
  - macOS:   ~/Library/Application Support/Steam/steamapps/common/Brawlhalla/Brawlhalla.app/Contents/Resources
  - Windows: Steam Registry + Program Files Steam libraries
  - Linux:   ~/.steam/steam, ~/.local/share/Steam, Flatpak Steam
  - Custom:  Any directory containing BrawlhallaAir.swf (or Brawlhalla.app/Contents/Resources/BrawlhallaAir.swf)
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import zlib
from dataclasses import dataclass
from pathlib import Path


STEAM_APP_ID = "291550"
VERSION_RE = re.compile(rb"\b1[01]\.\d\d(?:\.\d+)?\b")


@dataclass
class InstallInfo:
    root_dir: Path
    resources_dir: Path
    swf_path: Path
    swf_sha256: str
    swf_size: int
    game_version: str
    platform_kind: str  # "macos-app" | "windows" | "generic"
    has_steam_air: bool
    has_sound_engine: bool


def resolve_resources_dir(path: Path) -> Path | None:
    p = path.expanduser().resolve()
    candidates = [
        p,
        p / "Brawlhalla.app" / "Contents" / "Resources",
        p / "Contents" / "Resources",
    ]
    for c in candidates:
        if (c / "BrawlhallaAir.swf").is_file():
            return c
    return None


def _parse_libraryfolders_vdf(vdf_path: Path) -> list[Path]:
    found: list[Path] = []
    if not vdf_path.is_file():
        return found
    try:
        for line in vdf_path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = [s.strip() for s in line.strip().split('"') if s.strip()]
            if len(parts) >= 2 and parts[0] == "path":
                found.append(Path(parts[-1].replace("\\\\", "\\")))
    except OSError:
        pass
    return found


def steam_libraries() -> list[Path]:
    home = Path.home()
    roots: list[Path] = []
    sys_name = platform.system()
    if sys_name == "Darwin":
        roots.append(home / "Library" / "Application Support" / "Steam")
    elif sys_name == "Windows":
        roots += [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam",
        ]
    else:
        roots += [
            home / ".steam" / "steam",
            home / ".local" / "share" / "Steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
        ]

    libs: list[Path] = []
    seen: set[str] = set()
    for r in roots:
        for cand in [r] + _parse_libraryfolders_vdf(r / "steamapps" / "libraryfolders.vdf"):
            key = str(cand).lower()
            if key not in seen and cand.exists():
                seen.add(key)
                libs.append(cand)
    return libs


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_swf_version(swf_path: Path) -> str:
    try:
        data = swf_path.read_bytes()
        raw = zlib.decompress(data[8:]) if data[:3] == b"CWS" else data[8:]
        matches = sorted(set(m.decode("ascii") for m in VERSION_RE.findall(raw)), key=len, reverse=True)
        return matches[0] if matches else "unknown"
    except Exception:
        return "unknown"


def inspect_install(path: Path) -> InstallInfo | None:
    res = resolve_resources_dir(path)
    if res is None:
        return None
    swf = res / "BrawlhallaAir.swf"
    if (res.parent.name == "Contents") and res.parent.parent.suffix == ".app":
        kind = "macos-app"
        root = res.parent.parent.parent
    elif (res / "Brawlhalla.exe").exists():
        kind = "windows"
        root = res
    else:
        kind = "generic"
        root = res

    ext_root = res / "META-INF" / "AIR" / "extensions"
    has_steam = (ext_root / "SteamAir").is_dir()
    has_sound = (ext_root / "SoundEngineExtension").is_dir()
    return InstallInfo(
        root_dir=root,
        resources_dir=res,
        swf_path=swf,
        swf_sha256=sha256_file(swf),
        swf_size=swf.stat().st_size,
        game_version=detect_swf_version(swf),
        platform_kind=kind,
        has_steam_air=has_steam,
        has_sound_engine=has_sound,
    )


def find_installs(extra: Path | None = None) -> list[InstallInfo]:
    candidates: list[Path] = []
    if extra is not None:
        candidates.append(extra)
    env_dir = os.environ.get("DOPAMINE_GAME_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    for lib in steam_libraries():
        candidates.append(lib / "steamapps" / "common" / "Brawlhalla")

    results: list[InstallInfo] = []
    seen: set[str] = set()
    for c in candidates:
        info = inspect_install(c)
        if info is not None:
            key = str(info.resources_dir)
            if key not in seen:
                seen.add(key)
                results.append(info)
    return results


def default_data_dir() -> Path:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return Path.home() / "Library" / "Application Support" / "DopamineBH"
    if sys_name == "Windows":
        return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "DopamineBH"
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "DopamineBH"
