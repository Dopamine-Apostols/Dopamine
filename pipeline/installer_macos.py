"""Package the self-contained macOS installer disk image (`dist/DopamineBH-Setup-macos-<arch>.dmg`).

The `.dmg` contains a signed `Install DopamineBH Studio.app` bundle whose binary embeds
ONLY open-source DopamineBH files plus the compiled `dopamine-studio-macos` binary inside
a solid gzip `DBH1` archive compiled into `launcher/installer-macos`. Proprietary
Ubisoft/BMG files and build artifacts are strictly rejected before packing.
"""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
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

STUDIO_BINARY_NAME = "dopamine-studio-macos"
INSTALLER_BINARY_NAME = "DopamineBH-Setup-macos"
INSTALLER_APP_NAME = "Install DopamineBH Studio.app"

collect_payload_files = partial(
    _collect_payload_files,
    studio_name=STUDIO_BINARY_NAME,
)

__all__ = [
    "APP_VERSION",
    "BUNDLE_MAGIC",
    "FORBIDDEN_EXTENSIONS",
    "INSTALLER_APP_NAME",
    "INSTALLER_BINARY_NAME",
    "PAYLOAD_DIRS",
    "ROOT_FILES",
    "SKIP_DIR_NAMES",
    "SKIP_EXTENSIONS",
    "SKIP_FILE_NAMES",
    "STUDIO_BINARY_NAME",
    "workspace_version",
    "default_dmg_name",
    "collect_payload_files",
    "pack_dbh1_bundle",
    "render_installer_info_plist",
    "create_installer_app_bundle",
    "build_macos_installer",
]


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
    hdiutil = shutil.which("hdiutil")
    if not hdiutil:
        raise RuntimeError("`hdiutil` not found on PATH; required to package .dmg disk images.")

    root = root.resolve()
    built_bin = build_installer_binary(
        root,
        studio_crate="dopamine-studio-macos",
        studio_binary_name=STUDIO_BINARY_NAME,
        installer_crate="dopamine-installer-macos",
        installer_binary_name=INSTALLER_BINARY_NAME,
        os_label="macOS",
        payload_filename="payload.dbh1.gz",
        rebuild_launcher=rebuild_launcher,
        total_steps=5,
    )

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
