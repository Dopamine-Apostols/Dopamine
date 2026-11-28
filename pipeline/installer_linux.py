"""Package the self-contained Linux Setup executable (`dist/DopamineBH-Setup-linux-x86_64`).

The installer embeds ONLY open-source DopamineBH files plus the compiled
`dopamine-studio-linux` binary inside a solid gzip `DBH1` archive compiled
into `launcher/installer-linux`. Proprietary Ubisoft/BMG files and build
artifacts are strictly rejected before packing.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

from pipeline.installer_windows import (
    BUNDLE_MAGIC,
    FORBIDDEN_EXTENSIONS,
    PAYLOAD_DIRS,
    ROOT_FILES,
    SKIP_DIR_NAMES,
    SKIP_EXTENSIONS,
    SKIP_FILE_NAMES,
    pack_dbh1_bundle,
)

__all__ = [
    "BUNDLE_MAGIC",
    "FORBIDDEN_EXTENSIONS",
    "collect_payload_files",
    "pack_dbh1_bundle",
    "build_linux_installer",
]


def collect_payload_files(root: Path, studio_bin: Path) -> list[tuple[str, Path]]:
    """Collect open-source workspace files + built Linux Studio binary for installer packing."""
    root = root.resolve()
    studio_bin = studio_bin.resolve()
    if not studio_bin.is_file():
        raise FileNotFoundError(f"Studio binary not found: {studio_bin}")

    entries: list[tuple[str, Path]] = [
        ("dopamine-studio-linux", studio_bin),
    ]

    for rel in ROOT_FILES:
        p = root / rel
        if p.is_file():
            entries.append((rel, p))
        elif rel == "dopamine.py":
            raise FileNotFoundError(f"Required entrypoint missing: {p}")

    for dir_name in PAYLOAD_DIRS:
        base = root / dir_name
        if not base.is_dir():
            continue
        for cur_dir, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES)
            cur_path = Path(cur_dir)
            for fname in sorted(filenames):
                if fname in SKIP_FILE_NAMES:
                    continue
                fpath = cur_path / fname
                ext = fpath.suffix.lower()
                if ext in SKIP_EXTENSIONS:
                    continue
                if ext in FORBIDDEN_EXTENSIONS:
                    raise ValueError(
                        f"Refusing to pack forbidden file into installer payload: {fpath.relative_to(root)}"
                    )
                rel = fpath.relative_to(root).as_posix()
                entries.append((rel, fpath))

    entries.sort(key=lambda item: item[0])
    return entries


def build_linux_installer(
    root: Path,
    *,
    out_bin: Path | None = None,
    rebuild_launcher: bool = True,
) -> Path:
    """Compile `dopamine-studio-linux`, pack payload, and build `DopamineBH-Setup-linux-x86_64`."""
    if platform.system() != "Linux":
        raise RuntimeError("Linux installer build (`dopamine.py installer`) must run on Linux.")
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("`cargo` not found on PATH; install Rust to build the Linux installer.")

    root = root.resolve()
    launcher_dir = root / "launcher"
    studio_bin = launcher_dir / "target" / "release" / "dopamine-studio-linux"

    if rebuild_launcher or not studio_bin.is_file():
        print("=== [1/3] Building dopamine-studio-linux (release) ===", flush=True)
        res = subprocess.run(
            [cargo, "build", "--release", "-p", "dopamine-studio-linux"],
            cwd=launcher_dir,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build dopamine-studio-linux (exit {res.returncode}).")

    print("=== [2/3] Packing open-source payload + Studio binary ===", flush=True)
    files = collect_payload_files(root, studio_bin)
    payload_gz = root / "build" / "installer" / "payload-linux.dbh1.gz"
    stats = pack_dbh1_bundle(files, payload_gz)
    print(
        f"Packed {stats['file_count']} files "
        f"({stats['raw_bytes'] / (1024 * 1024):.2f} MB raw -> "
        f"{stats['compressed_bytes'] / (1024 * 1024):.2f} MB gzip) -> {payload_gz}",
        flush=True,
    )

    print("=== [3/3] Compiling self-contained DopamineBH-Setup-linux-x86_64 ===", flush=True)
    env = dict(os.environ)
    env["DOPAMINE_INSTALLER_PAYLOAD"] = str(payload_gz.resolve())
    res = subprocess.run(
        [cargo, "build", "--release", "-p", "dopamine-installer-linux"],
        cwd=launcher_dir,
        env=env,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build dopamine-installer-linux (exit {res.returncode}).")

    built_bin = launcher_dir / "target" / "release" / "DopamineBH-Setup-linux-x86_64"
    if not built_bin.is_file():
        raise FileNotFoundError(f"Expected compiled installer at {built_bin}")

    dest = (out_bin or (root / "dist" / "DopamineBH-Setup-linux-x86_64")).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built_bin, dest)
    dest.chmod(0o755)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Linux installer ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
