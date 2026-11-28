"""Package the self-contained Windows Setup executable (`dist/DopamineBH-Setup-x64.exe`).

The installer embeds ONLY open-source DopamineBH files plus the compiled
`dopamine-studio-windows.exe` binary inside a solid gzip `DBH1` archive compiled
into `launcher/installer-windows`. Proprietary Ubisoft/BMG files and build
artifacts are strictly rejected before packing.
"""
from __future__ import annotations

import gzip
import os
import platform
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

# Strict hygiene gate: never allow proprietary game files or compiled binaries
# inside source payload directories (only the explicit root Studio .exe is packed).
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
    ".exe",
})


def collect_payload_files(root: Path, studio_exe: Path) -> list[tuple[str, Path]]:
    """Collect open-source workspace files + built Studio binary for installer packing."""
    root = root.resolve()
    studio_exe = studio_exe.resolve()
    if not studio_exe.is_file():
        raise FileNotFoundError(f"Studio binary not found: {studio_exe}")

    entries: list[tuple[str, Path]] = [
        ("dopamine-studio-windows.exe", studio_exe),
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


def build_windows_installer(
    root: Path,
    *,
    out_exe: Path | None = None,
    rebuild_launcher: bool = True,
) -> Path:
    """Compile `dopamine-studio-windows.exe`, pack payload, and build `DopamineBH-Setup-x64.exe`."""
    if platform.system() != "Windows":
        raise RuntimeError("Windows installer build (`dopamine.py installer`) must run on Windows x86_64.")
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("`cargo` not found on PATH; install Rust to build the Windows installer.")

    root = root.resolve()
    launcher_dir = root / "launcher"
    studio_exe = launcher_dir / "target" / "release" / "dopamine-studio-windows.exe"

    if rebuild_launcher or not studio_exe.is_file():
        print("=== [1/3] Building dopamine-studio-windows (release) ===", flush=True)
        res = subprocess.run(
            [cargo, "build", "--release", "-p", "dopamine-studio-windows"],
            cwd=launcher_dir,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build dopamine-studio-windows (exit {res.returncode}).")

    print("=== [2/3] Packing open-source payload + Studio binary ===", flush=True)
    files = collect_payload_files(root, studio_exe)
    payload_gz = root / "build" / "installer" / "payload.dbh1.gz"
    stats = pack_dbh1_bundle(files, payload_gz)
    print(
        f"Packed {stats['file_count']} files "
        f"({stats['raw_bytes'] / (1024 * 1024):.2f} MB raw -> "
        f"{stats['compressed_bytes'] / (1024 * 1024):.2f} MB gzip) -> {payload_gz}",
        flush=True,
    )

    print("=== [3/3] Compiling self-contained DopamineBH-Setup-x64.exe ===", flush=True)
    env = dict(os.environ)
    env["DOPAMINE_INSTALLER_PAYLOAD"] = str(payload_gz.resolve())
    res = subprocess.run(
        [cargo, "build", "--release", "-p", "dopamine-installer-windows"],
        cwd=launcher_dir,
        env=env,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build dopamine-installer-windows (exit {res.returncode}).")

    built_exe = launcher_dir / "target" / "release" / "DopamineBH-Setup-x64.exe"
    if not built_exe.is_file():
        raise FileNotFoundError(f"Expected compiled installer at {built_exe}")

    dest = (out_exe or (root / "dist" / "DopamineBH-Setup-x64.exe")).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built_exe, dest)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Windows installer ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
