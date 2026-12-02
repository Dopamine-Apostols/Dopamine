"""Package the self-contained macOS installer disk image (`dist/DopamineBH-Setup-macos-<arch>.dmg`).

The `.dmg` contains a signed `Install DopamineBH Studio.app` bundle whose binary embeds
ONLY open-source DopamineBH files plus the compiled `dopamine-studio-macos` binary inside
a solid gzip `DBH1` archive compiled into `launcher/installer-macos`. Proprietary
Ubisoft/BMG files and build artifacts are strictly rejected before packing.
"""
from __future__ import annotations

import gzip
import os
import platform
import re
import shutil
import struct
import subprocess
from pathlib import Path

BUNDLE_MAGIC = b"DBH1"
STUDIO_BINARY_NAME = "dopamine-studio-macos"
INSTALLER_BINARY_NAME = "DopamineBH-Setup-macos"
INSTALLER_APP_NAME = "Install DopamineBH Studio.app"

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
# inside source payload directories (only the explicit Studio binary is packed).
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
    ".app",
})


def workspace_version(root: Path) -> str:
    cargo_toml = root / "launcher" / "Cargo.toml"
    if cargo_toml.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', cargo_toml.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return "0.0.0"


APP_VERSION = workspace_version(Path(__file__).resolve().parent.parent)


def default_dmg_name(machine: str | None = None) -> str:
    mach = (machine or platform.machine()).lower()
    arch = "arm64" if mach in ("arm64", "aarch64") else "x86_64"
    return f"DopamineBH-Setup-macos-{arch}.dmg"


def collect_payload_files(root: Path, studio_bin: Path) -> list[tuple[str, Path]]:
    """Collect open-source workspace files + built macOS Studio binary for installer packing."""
    root = root.resolve()
    studio_bin = studio_bin.resolve()
    if not studio_bin.is_file():
        raise FileNotFoundError(f"Studio binary not found: {studio_bin}")

    entries: list[tuple[str, Path]] = [
        (STUDIO_BINARY_NAME, studio_bin),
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
            for dname in dirnames:
                if dname.lower().endswith(".app"):
                    raise ValueError(
                        f"Refusing to pack forbidden .app bundle into installer payload: {(cur_path / dname).relative_to(root)}"
                    )
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES)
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


def render_installer_info_plist(version: str = APP_VERSION) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "    <key>CFBundleDevelopmentRegion</key>\n"
        "    <string>en</string>\n"
        "    <key>CFBundleDisplayName</key>\n"
        "    <string>Install DopamineBH Studio</string>\n"
        "    <key>CFBundleExecutable</key>\n"
        f"    <string>{INSTALLER_BINARY_NAME}</string>\n"
        "    <key>CFBundleIdentifier</key>\n"
        "    <string>com.dopaminebh.installer</string>\n"
        "    <key>CFBundleInfoDictionaryVersion</key>\n"
        "    <string>6.0</string>\n"
        "    <key>CFBundleName</key>\n"
        "    <string>Install DopamineBH Studio</string>\n"
        "    <key>CFBundlePackageType</key>\n"
        "    <string>APPL</string>\n"
        "    <key>CFBundleShortVersionString</key>\n"
        f"    <string>{version}</string>\n"
        "    <key>CFBundleVersion</key>\n"
        f"    <string>{version}</string>\n"
        "    <key>LSMinimumSystemVersion</key>\n"
        "    <string>13.0</string>\n"
        "    <key>NSHighResolutionCapable</key>\n"
        "    <true/>\n"
        "</dict>\n"
        "</plist>\n"
    )


def create_installer_app_bundle(
    installer_bin: Path,
    app_path: Path,
    *,
    version: str = APP_VERSION,
    sign: bool = True,
) -> Path:
    """Wrap the compiled installer binary into a signed `Install DopamineBH Studio.app` bundle."""
    installer_bin = installer_bin.resolve()
    if not installer_bin.is_file():
        raise FileNotFoundError(f"Installer binary not found: {installer_bin}")

    if app_path.exists():
        shutil.rmtree(app_path)
    contents = app_path / "Contents"
    macos_dir = contents / "MacOS"
    macos_dir.mkdir(parents=True, exist_ok=True)

    (contents / "Info.plist").write_text(render_installer_info_plist(version), encoding="utf-8")
    dst_bin = macos_dir / INSTALLER_BINARY_NAME
    shutil.copy2(installer_bin, dst_bin)
    if platform.system() != "Windows":
        dst_bin.chmod(0o755)

    if sign and platform.system() == "Darwin":
        codesign = shutil.which("codesign")
        if not codesign:
            raise RuntimeError("`codesign` not found; Xcode Command Line Tools required.")
        res = subprocess.run([codesign, "--force", "--deep", "--sign", "-", str(app_path)])
        if res.returncode != 0:
            raise RuntimeError(f"codesign failed for {app_path} (exit {res.returncode}).")
        ver = subprocess.run([codesign, "--verify", "--deep", "--strict", str(app_path)])
        if ver.returncode != 0:
            raise RuntimeError(f"codesign verification failed for {app_path} (exit {ver.returncode}).")

    return app_path


def build_macos_installer(
    root: Path,
    *,
    out_dmg: Path | None = None,
    rebuild_launcher: bool = True,
) -> Path:
    """Compile `dopamine-studio-macos`, pack payload, wrap `.app`, and build `.dmg`."""
    if platform.system() != "Darwin":
        raise RuntimeError("macOS installer build (`dopamine.py installer`) must run on macOS.")
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("`cargo` not found on PATH; install Rust to build the macOS installer.")
    hdiutil = shutil.which("hdiutil")
    if not hdiutil:
        raise RuntimeError("`hdiutil` not found on PATH; required to package .dmg disk images.")

    root = root.resolve()
    launcher_dir = root / "launcher"
    studio_bin = launcher_dir / "target" / "release" / STUDIO_BINARY_NAME

    if rebuild_launcher or not studio_bin.is_file():
        print("=== [1/5] Building dopamine-studio-macos (release) ===", flush=True)
        res = subprocess.run(
            [cargo, "build", "--release", "-p", "dopamine-studio-macos"],
            cwd=launcher_dir,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build dopamine-studio-macos (exit {res.returncode}).")

    print("=== [2/5] Packing open-source payload + Studio binary ===", flush=True)
    files = collect_payload_files(root, studio_bin)
    payload_gz = root / "build" / "installer" / "payload.dbh1.gz"
    stats = pack_dbh1_bundle(files, payload_gz)
    print(
        f"Packed {stats['file_count']} files "
        f"({stats['raw_bytes'] / (1024 * 1024):.2f} MB raw -> "
        f"{stats['compressed_bytes'] / (1024 * 1024):.2f} MB gzip) -> {payload_gz}",
        flush=True,
    )

    print("=== [3/5] Compiling self-contained DopamineBH-Setup-macos ===", flush=True)
    env = dict(os.environ)
    env["DOPAMINE_INSTALLER_PAYLOAD"] = str(payload_gz.resolve())
    res = subprocess.run(
        [cargo, "build", "--release", "-p", "dopamine-installer-macos"],
        cwd=launcher_dir,
        env=env,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build dopamine-installer-macos (exit {res.returncode}).")

    built_bin = launcher_dir / "target" / "release" / INSTALLER_BINARY_NAME
    if not built_bin.is_file():
        raise FileNotFoundError(f"Expected compiled installer at {built_bin}")

    print("=== [4/5] Assembling & signing Install DopamineBH Studio.app ===", flush=True)
    stage_dir = root / "build" / "installer" / "dmg-stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    app_path = create_installer_app_bundle(
        built_bin,
        stage_dir / INSTALLER_APP_NAME,
        version=workspace_version(root),
        sign=True,
    )
    print(f"Signed installer bundle: {app_path}", flush=True)

    print("=== [5/5] Packaging compressed UDZO disk image (.dmg) ===", flush=True)
    dest = (out_dmg or (root / "dist" / default_dmg_name())).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dmg_res = subprocess.run(
        [
            hdiutil,
            "create",
            "-volname",
            "DopamineBH Studio Setup",
            "-srcfolder",
            str(stage_dir),
            "-ov",
            "-format",
            "UDZO",
            str(dest),
        ]
    )
    if dmg_res.returncode != 0:
        raise RuntimeError(f"hdiutil create failed (exit {dmg_res.returncode}).")

    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"macOS installer ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
