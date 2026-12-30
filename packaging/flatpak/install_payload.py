#!/usr/bin/env python3
"""Install hygiene-checked open-source DopamineBH payload and metadata into a Flatpak prefix (/app)."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

APP_ID = "io.github.dopamine_apostols.DopamineBH"
STUDIO_BINARY_NAME = "dopamine-studio-linux"
EXECUTABLE_PAYLOAD_RELS = frozenset({STUDIO_BINARY_NAME, "dopamine.py"})
PREBUILT_WINE_AUDIO_REL = Path("prebuilt") / "wine-audio"
PREBUILT_WINE_AUDIO_FILES = ("Adobe AIR.dll", "DopamineBH-Audio.exe")


def _install_shell_script(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8").replace("\r\n", "\n")
    dst.write_text(text, encoding="utf-8", newline="\n")
    if os.name != "nt":
        dst.chmod(0o755)


def install_flatpak_tree(
    src_root: Path,
    studio_bin: Path,
    prefix: Path,
    *,
    packaging_dir: Path | None = None,
    prebuilt_wine_audio: Path | None = None,
) -> dict[str, int]:
    """Copy verified open-source payload + Studio binary + desktop/AppStream/icon metadata into `prefix`."""
    src_root = src_root.resolve()
    studio_bin = studio_bin.resolve()
    prefix = prefix.resolve()
    pkg_dir = (packaging_dir or (src_root / "packaging" / "flatpak")).resolve()

    if str(src_root) not in sys.path:
        sys.path.insert(0, str(src_root))
    from pipeline import installer_common

    files = installer_common.collect_payload_files(
        src_root,
        studio_bin,
        studio_name=STUDIO_BINARY_NAME,
    )

    app_share = prefix / "share" / "dopaminebh"
    if app_share.exists():
        shutil.rmtree(app_share)
    app_share.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    for rel, src in files:
        dst = app_share / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        total_bytes += src.stat().st_size
        if os.name != "nt" and rel in EXECUTABLE_PAYLOAD_RELS:
            dst.chmod(0o755)

    _install_shell_script(pkg_dir / "dopamine-studio.sh", prefix / "bin" / "dopamine-studio")
    _install_shell_script(pkg_dir / "dopamine-cli.sh", prefix / "bin" / "dopamine")

    desktop_dst = prefix / "share" / "applications" / f"{APP_ID}.desktop"
    desktop_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pkg_dir / f"{APP_ID}.desktop", desktop_dst)

    metainfo_dst = prefix / "share" / "metainfo" / f"{APP_ID}.metainfo.xml"
    metainfo_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pkg_dir / f"{APP_ID}.metainfo.xml", metainfo_dst)

    icon_dst = prefix / "share" / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"
    icon_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pkg_dir / f"{APP_ID}.svg", icon_dst)

    wine_audio_src = (
        prebuilt_wine_audio.resolve()
        if prebuilt_wine_audio is not None
        else (src_root / PREBUILT_WINE_AUDIO_REL)
    )
    wine_audio_bundled = 0
    if all((wine_audio_src / name).is_file() for name in PREBUILT_WINE_AUDIO_FILES):
        wine_audio_dst = prefix / "lib" / "dopaminebh" / "wine-audio"
        if wine_audio_dst.exists():
            shutil.rmtree(wine_audio_dst)
        wine_audio_dst.mkdir(parents=True, exist_ok=True)
        for name in PREBUILT_WINE_AUDIO_FILES:
            shutil.copy2(wine_audio_src / name, wine_audio_dst / name)
        wine_audio_bundled = len(PREBUILT_WINE_AUDIO_FILES)

    return {"file_count": len(files), "raw_bytes": total_bytes, "wine_audio_bundled": wine_audio_bundled}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Install DopamineBH Flatpak payload into /app")
    ap.add_argument("--root", type=Path, required=True, help="Source checkout or staged root")
    ap.add_argument("--studio-bin", type=Path, required=True, help="Compiled dopamine-studio-linux binary")
    ap.add_argument("--prefix", type=Path, default=Path("/app"), help="Flatpak install prefix (default: /app)")
    ap.add_argument("--packaging-dir", type=Path, default=None, help="Override packaging/flatpak directory")
    ap.add_argument(
        "--prebuilt-wine-audio",
        type=Path,
        default=None,
        help="Optional directory with prebuilt open-source Adobe AIR.dll and DopamineBH-Audio.exe",
    )
    args = ap.parse_args(argv)

    stats = install_flatpak_tree(
        args.root,
        args.studio_bin,
        args.prefix,
        packaging_dir=args.packaging_dir,
        prebuilt_wine_audio=args.prebuilt_wine_audio,
    )
    print(
        f"Installed {stats['file_count']} hygiene-checked payload files "
        f"({stats['raw_bytes'] / (1024 * 1024):.2f} MB) -> {args.prefix}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
