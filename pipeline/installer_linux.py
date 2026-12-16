"""Package the self-contained Linux Setup executable (`dist/DopamineBH-Setup-linux-x86_64`).

The installer embeds ONLY open-source DopamineBH files plus the compiled
`dopamine-studio-linux` binary inside a solid gzip `DBH1` archive compiled
into `launcher/installer-linux`. Proprietary Ubisoft/BMG files and build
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

STUDIO_BINARY_NAME = "dopamine-studio-linux"
INSTALLER_BINARY_NAME = "DopamineBH-Setup-linux-x86_64"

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
    "build_linux_installer",
]


def build_linux_installer(
    root: Path,
    *,
    out_bin: Path | None = None,
    rebuild_launcher: bool = True,
) -> Path:
    """Compile `dopamine-studio-linux`, pack payload, and build `DopamineBH-Setup-linux-x86_64`."""
    if platform.system() != "Linux":
        raise RuntimeError("Linux installer build (`dopamine.py installer`) must run on Linux.")

    root = root.resolve()
    built_bin = build_installer_binary(
        root,
        studio_crate="dopamine-studio-linux",
        studio_binary_name=STUDIO_BINARY_NAME,
        installer_crate="dopamine-installer-linux",
        installer_binary_name=INSTALLER_BINARY_NAME,
        os_label="Linux",
        payload_filename="payload-linux.dbh1.gz",
        rebuild_launcher=rebuild_launcher,
        total_steps=3,
    )

    dest = (out_bin or (root / "dist" / INSTALLER_BINARY_NAME)).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built_bin, dest)
    dest.chmod(0o755)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Linux installer ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
