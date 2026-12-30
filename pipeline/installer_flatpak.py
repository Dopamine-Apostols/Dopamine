"""Package the Linux Flatpak single-file bundle (`dist/DopamineBH-linux-x86_64.flatpak`).

Enforces the exact same open-source-only hygiene gate as `pipeline.installer_common`:
only open-source DopamineBH files plus the compiled `dopamine-studio-linux` binary
and Flatpak metadata (`.desktop`, AppStream `.metainfo.xml`, `.svg` icon, and wrappers)
are staged for `flatpak-builder`. Proprietary Ubisoft/BMG files and build artifacts
are strictly rejected before staging.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from functools import partial
from pathlib import Path

from pipeline.installer_common import (
    FORBIDDEN_EXTENSIONS,
    PAYLOAD_DIRS,
    ROOT_FILES,
    SKIP_DIR_NAMES,
    SKIP_EXTENSIONS,
    SKIP_FILE_NAMES,
    collect_payload_files as _collect_payload_files,
)

FLATPAK_APP_ID = "io.github.dopamine_apostols.DopamineBH"
FLATPAK_RUNTIME = "org.freedesktop.Sdk"
FLATPAK_RUNTIME_VERSION = "25.08"
FLATHUB_REPO_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"
STUDIO_BINARY_NAME = "dopamine-studio-linux"
FLATPAK_BUNDLE_NAME = "DopamineBH-linux-x86_64.flatpak"
PREBUILT_WINE_AUDIO_REL = Path("prebuilt") / "wine-audio"
PREBUILT_WINE_AUDIO_FILES = ("Adobe AIR.dll", "DopamineBH-Audio.exe")

collect_payload_files = partial(
    _collect_payload_files,
    studio_name=STUDIO_BINARY_NAME,
)

__all__ = [
    "FLATPAK_APP_ID",
    "FLATPAK_BUNDLE_NAME",
    "FLATPAK_RUNTIME",
    "FLATPAK_RUNTIME_VERSION",
    "FLATHUB_REPO_URL",
    "FORBIDDEN_EXTENSIONS",
    "PAYLOAD_DIRS",
    "PREBUILT_WINE_AUDIO_FILES",
    "PREBUILT_WINE_AUDIO_REL",
    "ROOT_FILES",
    "SKIP_DIR_NAMES",
    "SKIP_EXTENSIONS",
    "SKIP_FILE_NAMES",
    "STUDIO_BINARY_NAME",
    "build_flatpak_bundle",
    "build_prebuilt_wine_audio",
    "collect_payload_files",
    "desktop_path",
    "icon_path",
    "manifest_path",
    "metainfo_path",
    "packaging_dir",
    "render_staged_manifest",
    "stage_flatpak_context",
    "validate_flatpak_metadata",
]


def packaging_dir(root: Path) -> Path:
    return root / "packaging" / "flatpak"


def manifest_path(root: Path) -> Path:
    return packaging_dir(root) / f"{FLATPAK_APP_ID}.yml"


def desktop_path(root: Path) -> Path:
    return packaging_dir(root) / f"{FLATPAK_APP_ID}.desktop"


def metainfo_path(root: Path) -> Path:
    return packaging_dir(root) / f"{FLATPAK_APP_ID}.metainfo.xml"


def icon_path(root: Path) -> Path:
    return packaging_dir(root) / f"{FLATPAK_APP_ID}.svg"


def _parse_desktop_entry(text: str) -> dict[str, str]:
    entries: dict[str, str] = {}
    in_desktop_entry = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_desktop_entry = line == "[Desktop Entry]"
            continue
        if in_desktop_entry and "=" in line:
            k, v = line.split("=", 1)
            entries[k.strip()] = v.strip()
    return entries


def validate_flatpak_metadata(root: Path) -> dict[str, str]:
    """Validate Flatpak manifest, desktop entry, AppStream metainfo, icon, and wrappers."""
    root = root.resolve()
    pkg = packaging_dir(root)
    for required in (
        manifest_path(root),
        desktop_path(root),
        metainfo_path(root),
        icon_path(root),
        pkg / "dopamine-studio.sh",
        pkg / "dopamine-cli.sh",
        pkg / "install_payload.py",
    ):
        if not required.is_file():
            raise FileNotFoundError(f"Required Flatpak packaging file missing: {required}")

    manifest_text = manifest_path(root).read_text(encoding="utf-8")
    for pattern, desc in (
        (rf"(?m)^id:\s*{re.escape(FLATPAK_APP_ID)}\s*$", "app id"),
        (rf"(?m)^runtime:\s*{re.escape(FLATPAK_RUNTIME)}\s*$", "runtime"),
        (rf"(?m)^runtime-version:\s*['\"]?{re.escape(FLATPAK_RUNTIME_VERSION)}['\"]?\s*$", "runtime-version"),
        (rf"(?m)^sdk:\s*{re.escape(FLATPAK_RUNTIME)}\s*$", "sdk"),
        (r"(?m)^command:\s*dopamine-studio\s*$", "command"),
        (r"sha256:\s*[0-9a-f]{64}", "pinned module sha256"),
        (r"install_payload\.py", "hygiene-checked payload installer"),
    ):
        if not re.search(pattern, manifest_text):
            raise ValueError(f"Flatpak manifest missing required {desc}: {manifest_path(root)}")

    desktop_entries = _parse_desktop_entry(desktop_path(root).read_text(encoding="utf-8"))
    if desktop_entries.get("Type") != "Application":
        raise ValueError("Flatpak .desktop entry must declare Type=Application")
    if desktop_entries.get("Exec") != "dopamine-studio":
        raise ValueError("Flatpak .desktop entry must declare Exec=dopamine-studio")
    if desktop_entries.get("Icon") != FLATPAK_APP_ID:
        raise ValueError(f"Flatpak .desktop entry must declare Icon={FLATPAK_APP_ID}")
    if not desktop_entries.get("Name"):
        raise ValueError("Flatpak .desktop entry missing Name")

    meta_root = ET.fromstring(metainfo_path(root).read_text(encoding="utf-8"))
    if meta_root.tag != "component" or meta_root.attrib.get("type") != "desktop-application":
        raise ValueError("AppStream metainfo root must be <component type='desktop-application'>")
    if (meta_root.findtext("id") or "").strip() != FLATPAK_APP_ID:
        raise ValueError(f"AppStream metainfo <id> must equal {FLATPAK_APP_ID}")
    if (meta_root.findtext("project_license") or "").strip() != "MIT":
        raise ValueError("AppStream metainfo <project_license> must be MIT")
    launchable = meta_root.find("launchable")
    if launchable is None or launchable.attrib.get("type") != "desktop-id" or (launchable.text or "").strip() != f"{FLATPAK_APP_ID}.desktop":
        raise ValueError(f"AppStream metainfo missing <launchable type='desktop-id'>{FLATPAK_APP_ID}.desktop</launchable>")
    if meta_root.find("content_rating") is None:
        raise ValueError("AppStream metainfo missing <content_rating>")
    release_el = meta_root.find("./releases/release")
    if release_el is None or not release_el.attrib.get("version"):
        raise ValueError("AppStream metainfo missing <releases><release version=...>")

    svg_root = ET.fromstring(icon_path(root).read_text(encoding="utf-8"))
    if not svg_root.tag.endswith("svg"):
        raise ValueError("Flatpak icon must be a valid SVG document")

    return {
        "app_id": FLATPAK_APP_ID,
        "runtime": FLATPAK_RUNTIME,
        "runtime_version": FLATPAK_RUNTIME_VERSION,
        "desktop_name": desktop_entries["Name"],
        "metainfo_version": release_el.attrib["version"],
    }


def render_staged_manifest(manifest_text: str) -> str:
    """Rewrite the checked-in manifest to consume the pre-staged clean Flatpak build directory."""
    updated, n_bin = re.subn(
        r"--studio-bin\s+\S+",
        f"--studio-bin {STUDIO_BINARY_NAME}",
        manifest_text,
        count=1,
    )
    if n_bin != 1:
        raise ValueError("Could not rewrite --studio-bin path in Flatpak manifest")
    updated, n_dir = re.subn(
        r"(?m)^(\s*path:\s*)\.\./\.\.\s*$",
        r"\g<1>.",
        updated,
        count=1,
    )
    if n_dir != 1:
        raise ValueError("Could not rewrite source dir path in Flatpak manifest")
    return updated


def build_prebuilt_wine_audio(root: Path, out_dir: Path) -> Path | None:
    """Cross-compile our open-source PE Wwise audio helper + Adobe AIR.dll when mingw-w64 is installed."""
    mingw_gcc = shutil.which("x86_64-w64-mingw32-gcc")
    if not mingw_gcc:
        print(
            "  | note: x86_64-w64-mingw32-gcc not found; Flatpak bundle will not include prebuilt "
            "Wwise PE audio helpers (install mingw-w64 / gcc-mingw-w64-x86-64 to bundle audio helpers)",
            flush=True,
        )
        return None
    from pipeline.platforms import linux as linux_platform

    def _run(cmd: list[str], cwd: Path | None = None) -> None:
        res = subprocess.run(cmd, cwd=cwd)
        if res.returncode != 0:
            raise RuntimeError(f"Command failed (exit {res.returncode}): {' '.join(cmd)}")

    root = root.resolve()
    out_dir = out_dir.resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    linux_platform.compile_mingw_wine_audio(mingw_gcc, root / "native", out_dir, _run, out_dir)
    return out_dir


def stage_flatpak_context(
    root: Path,
    studio_bin: Path,
    stage_dir: Path,
    *,
    prebuilt_wine_audio: Path | None = None,
) -> dict[str, object]:
    """Stage a strictly hygiene-checked open-source directory for `flatpak-builder`."""
    root = root.resolve()
    studio_bin = studio_bin.resolve()
    stage_dir = stage_dir.resolve()

    meta = validate_flatpak_metadata(root)
    files = collect_payload_files(root, studio_bin)

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    raw_bytes = 0
    for rel, src in files:
        dst = stage_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        raw_bytes += src.stat().st_size
        if os.name != "nt" and rel in (STUDIO_BINARY_NAME, "dopamine.py"):
            dst.chmod(0o755)

    pkg_dst = stage_dir / "packaging" / "flatpak"
    pkg_dst.mkdir(parents=True, exist_ok=True)
    for item in sorted(packaging_dir(root).iterdir()):
        if item.is_file():
            shutil.copy2(item, pkg_dst / item.name)

    if prebuilt_wine_audio is not None:
        prebuilt_src = prebuilt_wine_audio.resolve()
        if all((prebuilt_src / name).is_file() for name in PREBUILT_WINE_AUDIO_FILES):
            prebuilt_dst = stage_dir / PREBUILT_WINE_AUDIO_REL
            prebuilt_dst.mkdir(parents=True, exist_ok=True)
            for name in PREBUILT_WINE_AUDIO_FILES:
                shutil.copy2(prebuilt_src / name, prebuilt_dst / name)

    staged_manifest = stage_dir / f"{FLATPAK_APP_ID}.yml"
    manifest_src = manifest_path(root).read_text(encoding="utf-8")
    staged_manifest.write_text(
        render_staged_manifest(manifest_src),
        encoding="utf-8",
        newline="\n",
    )

    return {
        "stage_dir": stage_dir,
        "manifest": staged_manifest,
        "file_count": len(files),
        "raw_bytes": raw_bytes,
        "metadata": meta,
    }


def _resolve_flatpak_builder_cmd(flatpak: str) -> list[str] | None:
    """Return the argv prefix for `flatpak-builder`, falling back to `org.flatpak.Builder`."""
    flatpak_builder = shutil.which("flatpak-builder")
    if flatpak_builder:
        return [flatpak_builder]
    for scope in ("--user", "--system"):
        try:
            res = subprocess.run(
                [flatpak, "info", scope, "org.flatpak.Builder"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            continue
        if res.returncode == 0:
            return [flatpak, "run", scope, "org.flatpak.Builder"]
    return None


def _has_rust_sdk_extension(flatpak: str) -> bool:
    """Return True when org.freedesktop.Sdk.Extension.rust-stable//<version> is installed."""
    ref = f"{FLATPAK_RUNTIME}.Extension.rust-stable//{FLATPAK_RUNTIME_VERSION}"
    for scope in ("--user", "--system"):
        try:
            res = subprocess.run(
                [flatpak, "info", scope, ref],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            continue
        if res.returncode == 0:
            return True
    return False


def build_flatpak_bundle(
    root: Path,
    *,
    out_bundle: Path | None = None,
    rebuild_launcher: bool = True,
    runtime_repo: str = FLATHUB_REPO_URL,
    install_deps_from: str | None = None,
) -> Path:
    """Compile `dopamine-studio-linux`, stage clean open-source payload, and build `.flatpak` bundle.

    Note: `dopamine-studio-linux` is compiled on the host rather than inside the Flatpak sandbox,
    so distributable bundles targeting `org.freedesktop.Sdk//25.08` should be built on an older-glibc
    host such as Ubuntu 24.04 (glibc 2.39).
    """
    if platform.system() != "Linux":
        raise RuntimeError("Linux Flatpak packaging (`dopamine.py installer --format flatpak`) must run on Linux.")

    flatpak = shutil.which("flatpak")
    flatpak_builder_cmd = _resolve_flatpak_builder_cmd(flatpak) if flatpak else None
    if not flatpak or not flatpak_builder_cmd:
        raise RuntimeError(
            "`flatpak` and `flatpak-builder` (or the `org.flatpak.Builder` Flatpak) must be installed to build a .flatpak bundle."
        )

    root = root.resolve()
    launcher_dir = root / "launcher"
    flatpak_work = root / "build" / "flatpak"
    use_sdk_rust = _has_rust_sdk_extension(flatpak)
    if use_sdk_rust:
        sdk_target_dir = flatpak_work / "cargo-target"
        studio_bin = sdk_target_dir / "release" / STUDIO_BINARY_NAME
    else:
        sdk_target_dir = None
        studio_bin = launcher_dir / "target" / "release" / STUDIO_BINARY_NAME

    if rebuild_launcher or not studio_bin.is_file():
        if use_sdk_rust and sdk_target_dir is not None:
            cargo_home = Path(os.environ.get("CARGO_HOME") or (Path.home() / ".cargo")).resolve()
            cargo_home.mkdir(parents=True, exist_ok=True)
            sdk_target_dir.mkdir(parents=True, exist_ok=True)
            print(
                f"=== [1/4] Building dopamine-studio-linux (release, inside {FLATPAK_RUNTIME}//{FLATPAK_RUNTIME_VERSION}) ===",
                flush=True,
            )
            res = subprocess.run(
                [
                    flatpak, "run", "--devel",
                    "--share=network",
                    f"--filesystem={root}",
                    f"--filesystem={cargo_home}",
                    f"--env=CARGO_HOME={cargo_home}",
                    f"--env=CARGO_TARGET_DIR={sdk_target_dir}",
                    "--env=PATH=/usr/lib/sdk/rust-stable/bin:/usr/bin:/bin",
                    "--command=/usr/lib/sdk/rust-stable/bin/cargo",
                    f"{FLATPAK_RUNTIME}//{FLATPAK_RUNTIME_VERSION}",
                    "build", "--release", "-p", STUDIO_BINARY_NAME,
                    "--manifest-path", str(launcher_dir / "Cargo.toml"),
                ],
                cwd=launcher_dir,
            )
        else:
            cargo = shutil.which("cargo")
            if not cargo:
                raise RuntimeError("`cargo` not found on PATH; install Rust to build dopamine-studio-linux.")
            print("=== [1/4] Building dopamine-studio-linux (release) ===", flush=True)
            res = subprocess.run(
                [cargo, "build", "--release", "-p", STUDIO_BINARY_NAME],
                cwd=launcher_dir,
            )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build {STUDIO_BINARY_NAME} (exit {res.returncode}).")

    readelf = shutil.which("readelf")
    if readelf and studio_bin.is_file():
        try:
            ver_res = subprocess.run([readelf, "-V", str(studio_bin)], capture_output=True, text=True)
            if ver_res.returncode == 0:
                vers = [tuple(int(x) for x in m.split(".")) for m in re.findall(r"GLIBC_(\d+\.\d+)", ver_res.stdout)]
                if vers and max(vers) >= (2, 43):
                    hi = ".".join(str(x) for x in max(vers))
                    print(
                        f"WARNING: {studio_bin.name} requires GLIBC_{hi} (>= 2.43); "
                        f"it will fail to start inside {FLATPAK_RUNTIME}//{FLATPAK_RUNTIME_VERSION}. "
                        f"Install `org.freedesktop.Sdk.Extension.rust-stable//{FLATPAK_RUNTIME_VERSION}` or build on Ubuntu 24.04 (glibc 2.39).",
                        flush=True,
                    )
        except OSError:
            pass

    print("=== [2/4] Staging hygiene-checked Flatpak build context ===", flush=True)
    stage_dir = flatpak_work / "stage"
    build_dir = flatpak_work / "build-dir"
    repo_dir = flatpak_work / "repo"
    state_dir = flatpak_work / ".flatpak-builder"
    prebuilt_wine_audio = build_prebuilt_wine_audio(root, flatpak_work / "prebuilt-wine-audio")
    staged = stage_flatpak_context(
        root,
        studio_bin,
        stage_dir,
        prebuilt_wine_audio=prebuilt_wine_audio,
    )
    staged_manifest = Path(staged["manifest"])
    print(
        f"Staged {staged['file_count']} files "
        f"({int(staged['raw_bytes']) / (1024 * 1024):.2f} MB) -> {stage_dir}",
        flush=True,
    )

    print("=== [3/4] Running flatpak-builder ===", flush=True)
    if repo_dir.exists():
        shutil.rmtree(repo_dir)
    fb_cmd = [
        *flatpak_builder_cmd,
        "--user",
        "--disable-rofiles-fuse",
        "--force-clean",
        f"--state-dir={state_dir}",
        f"--repo={repo_dir}",
    ]
    if install_deps_from:
        fb_cmd.append(f"--install-deps-from={install_deps_from}")
    fb_cmd.extend([str(build_dir), str(staged_manifest)])
    res = subprocess.run(fb_cmd, cwd=stage_dir)
    if res.returncode != 0:
        raise RuntimeError(f"flatpak-builder failed (exit {res.returncode}).")

    print("=== [4/4] Exporting single-file .flatpak bundle ===", flush=True)
    dest = (out_bundle or (root / "dist" / FLATPAK_BUNDLE_NAME)).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    bundle_cmd = [
        flatpak,
        "build-bundle",
        f"--runtime-repo={runtime_repo}",
        str(repo_dir),
        str(dest),
        FLATPAK_APP_ID,
    ]
    res = subprocess.run(bundle_cmd, cwd=root)
    if res.returncode != 0:
        raise RuntimeError(f"flatpak build-bundle failed (exit {res.returncode}).")
    if not dest.is_file() or dest.stat().st_size == 0:
        raise RuntimeError(f"Expected non-empty Flatpak bundle at {dest}")

    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Linux Flatpak bundle ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return dest
