"""Package the self-contained Windows Setup executable (`dist/DopamineBH-Setup-x64.exe`).

The installer embeds ONLY open-source DopamineBH files plus the compiled
`dopamine-studio-windows.exe` binary inside a solid gzip `DBH1` archive compiled
into `launcher/installer-windows`. Proprietary Ubisoft/BMG files and build
artifacts are strictly rejected before packing.
"""
from __future__ import annotations

import platform
import shutil
from functools import partial
from pathlib import Path

from pipeline.installer_common import (
    BUNDLE_MAGIC,
    FORBIDDEN_EXTENSIONS,
    PAYLOAD_DIRS,
    ROOT_FILES,
    SKIP_DIR_NAMES,
    SKIP_EXTENSIONS,
    SKIP_FILE_NAMES,
    build_installer_binary,
    collect_payload_files as _collect_payload_files,
    pack_dbh1_bundle,
)

STUDIO_BINARY_NAME = "dopamine-studio-windows.exe"
INSTALLER_BINARY_NAME = "DopamineBH-Setup-x64.exe"

collect_payload_files = partial(
    _collect_payload_files,
    studio_name=STUDIO_BINARY_NAME,
)

__all__ = [
    "BUNDLE_MAGIC",
    "FORBIDDEN_EXTENSIONS",
    "INSTALLER_BINARY_NAME",
    "PAYLOAD_DIRS",
    "ROOT_FILES",
    "SKIP_DIR_NAMES",
    "SKIP_EXTENSIONS",
    "SKIP_FILE_NAMES",
    "STUDIO_BINARY_NAME",
    "collect_payload_files",
    "pack_dbh1_bundle",
    "build_windows_installer",
]


def build_windows_installer(
    root: Path,
    *,
    out_exe: Path | None = None,
    rebuild_launcher: bool = True,
) -> Path:
    """Compile `dopamine-studio-windows.exe`, pack payload, and build `DopamineBH-Setup-x64.exe`."""
    if platform.system() != "Windows":
        raise RuntimeError("Windows installer build (`dopamine.py installer`) must run on Windows x86_64.")

    root = root.resolve()
    built_exe = build_installer_binary(
        root,
        studio_crate="dopamine-studio-windows",
        studio_binary_name=STUDIO_BINARY_NAME,
        installer_crate="dopamine-installer-windows",
        installer_binary_name=INSTALLER_BINARY_NAME,
        os_label="Windows",
        payload_filename="payload.dbh1.gz",
        rebuild_launcher=rebuild_launcher,
        total_steps=3,
    )

    dest = (out_exe or (root / "dist" / INSTALLER_BINARY_NAME)).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built_exe, dest)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Windows installer ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
