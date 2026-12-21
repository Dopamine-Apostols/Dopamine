"""Shared payload collection, hygiene checks, DBH1 packing, and Cargo build helpers.

Used by `pipeline.installer_windows`, `pipeline.installer_linux`, and
`pipeline.installer_macos` so all three self-contained installers enforce the
same open-source hygiene gate and `DBH1` archive format without cross-OS
imports.
"""
from __future__ import annotations

import gzip
import os
import shutil
import struct
import subprocess
from pathlib import Path

BUNDLE_MAGIC = b"DBH1"

ROOT_FILES = (
    "dopamine.py",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_LICENSES.md",
)

PAYLOAD_DIRS = (
    "docs",
    "pipeline",
    "native",
    "engine",
)

SKIP_DIR_NAMES = frozenset({
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    "target",
})

SKIP_FILE_NAMES = frozenset({
    ".DS_Store",
    "Thumbs.db",
})

SKIP_EXTENSIONS = frozenset({
    ".pyc",
    ".pyo",
})

# Strict hygiene gate: never allow proprietary game files, compiled binaries, or
# macOS .app bundles inside source payload directories (only the explicit Studio
# binary passed to `collect_payload_files` is packed).
FORBIDDEN_EXTENSIONS = frozenset({
    ".swf",
    ".swz",
    ".anm",
    ".bnk",
    ".wem",
    ".abc",
    ".as",
    ".asasm",
    ".hl",
    ".hdll",
    ".dll",
    ".dylib",
    ".so",
    ".a",
    ".o",
    ".obj",
    ".lib",
    ".pdb",
    ".dmg",
    ".flatpak",
    ".exe",
    ".app",
})


def collect_payload_files(
    root: Path,
    studio_bin: Path,
    *,
    studio_name: str,
) -> list[tuple[str, Path]]:
    """Collect open-source workspace files + built Studio binary for installer packing."""
    root = root.resolve()
    studio_bin = studio_bin.resolve()
    if not studio_bin.is_file():
        raise FileNotFoundError(f"Studio binary not found: {studio_bin}")
    if not studio_name:
        raise ValueError("studio_name must be non-empty")

    entries: list[tuple[str, Path]] = [
        (studio_name, studio_bin),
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
            cur_path = Path(cur_dir)
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES)
            for dname in dirnames:
                if dname.lower().endswith(".app"):
                    raise ValueError(
                        "Refusing to pack forbidden .app bundle into installer payload: "
                        f"{(cur_path / dname).relative_to(root)}"
                    )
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


def pack_dbh1_bundle(files: list[tuple[str, Path]], out_gz: Path) -> dict[str, int]:
    """Write a deterministic gzip-compressed `DBH1` archive matching `bundle.rs`."""
    out_gz.parent.mkdir(parents=True, exist_ok=True)
    raw_total = 0
    with open(out_gz, "wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=raw_fh, mtime=0) as gz:
            gz.write(BUNDLE_MAGIC)
            gz.write(struct.pack("<I", len(files)))
            for rel, src in files:
                rel_bytes = rel.encode("utf-8")
                if not rel_bytes or len(rel_bytes) > 4096:
                    raise ValueError(f"Invalid bundle relative path: {rel!r}")
                data = src.read_bytes()
                raw_total += len(data)
                gz.write(struct.pack("<I", len(rel_bytes)))
                gz.write(rel_bytes)
                gz.write(struct.pack("<Q", len(data)))
                gz.write(data)
    return {
        "file_count": len(files),
        "raw_bytes": raw_total,
        "compressed_bytes": out_gz.stat().st_size,
    }


def build_installer_binary(
    root: Path,
    *,
    studio_crate: str,
    studio_binary_name: str,
    installer_crate: str,
    installer_binary_name: str,
    os_label: str,
    payload_filename: str = "payload.dbh1.gz",
    rebuild_launcher: bool = True,
    total_steps: int = 3,
) -> Path:
    """Compile Studio binary, pack its DBH1 payload, and build the Rust installer binary."""
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError(f"`cargo` not found on PATH; install Rust to build the {os_label} installer.")

    root = root.resolve()
    launcher_dir = root / "launcher"
    studio_bin = launcher_dir / "target" / "release" / studio_binary_name

    if rebuild_launcher or not studio_bin.is_file():
        print(f"=== [1/{total_steps}] Building {studio_crate} (release) ===", flush=True)
        res = subprocess.run(
            [cargo, "build", "--release", "-p", studio_crate],
            cwd=launcher_dir,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build {studio_crate} (exit {res.returncode}).")

    print(f"=== [2/{total_steps}] Packing open-source payload + Studio binary ===", flush=True)
    files = collect_payload_files(root, studio_bin, studio_name=studio_binary_name)
    payload_gz = root / "build" / "installer" / payload_filename
    stats = pack_dbh1_bundle(files, payload_gz)
    print(
        f"Packed {stats['file_count']} files "
        f"({stats['raw_bytes'] / (1024 * 1024):.2f} MB raw -> "
        f"{stats['compressed_bytes'] / (1024 * 1024):.2f} MB gzip) -> {payload_gz}",
        flush=True,
    )

    print(f"=== [3/{total_steps}] Compiling self-contained {installer_binary_name} ===", flush=True)
    env = dict(os.environ)
    env["DOPAMINE_INSTALLER_PAYLOAD"] = str(payload_gz.resolve())
    res = subprocess.run(
        [cargo, "build", "--release", "-p", installer_crate],
        cwd=launcher_dir,
        env=env,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build {installer_crate} (exit {res.returncode}).")

    built_bin = launcher_dir / "target" / "release" / installer_binary_name
    if not built_bin.is_file():
        raise FileNotFoundError(f"Expected compiled installer at {built_bin}")
    return built_bin
