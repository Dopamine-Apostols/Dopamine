"""Portable cross-platform toolchain bootstrapper for DopamineBH.

Downloads and verifies Haxe 4.3.7, HashLink 1.15.0 source, Heaps 2.1.0, format, hlsdl/hldx,
OpenFL/Lime (for Flash API metadata), Temurin JRE 21, and FFDec into `.tools/` (gitignored),
plus the Bespoke Sans font Studio uses for its titles and text.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
DOWNLOADS = TOOLS / "downloads"

HAXE_VERSION = "4.3.7"
HL_VERSION = "1.15"
FFDEC_VERSION = "26.2.1"
FORMAT_COMMIT = "775a06f0a7aa64cbd060b5c3ba62f65d7fed684a"

# Bespoke Sans (Indian Type Foundry) is under the ITF Free Font License, which forbids
# redistributing the files through a repository: every install fetches its own copy from
# Fontshare. Studio reads these files at startup and falls back to its bundled Nunito.
BESPOKE_URL = "https://api.fontshare.com/v2/fonts/download/bespoke-sans"
BESPOKE_DIR = TOOLS / "fonts" / "bespoke-sans"
BESPOKE_FILES = ("BespokeSans-Bold.otf", "BespokeSans-Extrabold.otf")


def _download(url: str, dst: Path) -> Path:
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    print(f"Downloading {url} -> {dst.name}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DopamineBH-Toolchain/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out, length=1 << 20)
    tmp.replace(dst)
    return dst


def haxe_bin() -> Path:
    from pipeline import platforms
    return TOOLS / "haxe" / f"haxe{platforms.current().exe_suffix}"


def java_bin() -> Path:
    from pipeline import platforms
    cand = TOOLS / "jre" / platforms.current().jre_bin_rel()
    if cand.exists():
        return cand
    sys_java = shutil.which("java")
    return Path(sys_java) if sys_java else cand


def ffdec_jar() -> Path:
    pinned = TOOLS / "bifrost-kit" / "air" / ".tools" / "ffdec" / "ffdec.jar"
    if pinned.exists():
        return pinned
    return TOOLS / "ffdec" / "ffdec.jar"


def ensure_haxelib_shim() -> Path:
    bin_dir = TOOLS / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Windows":
        shim = bin_dir / "haxelib.cmd"
        if not shim.exists():
            shim.write_text("@exit /b 0\r\n", encoding="utf-8")
    else:
        shim = bin_dir / "haxelib"
        if not shim.exists():
            shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            shim.chmod(0o755)
    return bin_dir


def _extract_zip_strip1(arc: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(arc) as zf:
        infos = zf.infolist()
        if not infos:
            return
        top = Path(infos[0].filename).parts[0]
        has_common_top = all(Path(i.filename).parts and Path(i.filename).parts[0] == top for i in infos)
        for info in infos:
            if info.is_dir():
                continue
            parts = Path(info.filename).parts
            rel = Path(*parts[1:]) if (has_common_top and len(parts) > 1) else Path(*parts)
            if not rel.parts:
                continue
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(info))


def _extract_tar_strip1(arc: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(arc) as tf:
        members = tf.getmembers()
        if not members:
            return
        top = Path(members[0].name).parts[0]
        for m in members:
            parts = Path(m.name).parts
            if len(parts) <= 1 or parts[0] != top:
                continue
            rel = Path(*parts[1:])
            out = dest / rel
            if m.isdir():
                out.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                out.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                if src is not None:
                    with src, out.open("wb") as dst_f:
                        shutil.copyfileobj(src, dst_f)
                if platform.system() != "Windows":
                    try:
                        out.chmod(m.mode & 0o777)
                    except OSError:
                        pass
            elif m.issym() and platform.system() != "Windows":
                out.parent.mkdir(parents=True, exist_ok=True)
                if out.is_symlink() or out.exists():
                    out.unlink()
                out.symlink_to(m.linkname)


def haxe_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    hb = haxe_bin()
    bin_dir = ensure_haxelib_shim()
    env = dict(os.environ)
    env["HAXE_STD_PATH"] = str(hb.parent / "std")
    env["PATH"] = str(bin_dir) + os.pathsep + str(hb.parent) + os.pathsep + env.get("PATH", "")
    if extra:
        env.update(extra)
    return env


def haxelib_dir(name: str) -> Path:
    mapping = {
        "heaps": TOOLS / "haxelib" / "heaps" / "2,1,0",
        "format": TOOLS / "haxelib" / "format" / f"format-{FORMAT_COMMIT}",
        "hlsdl": TOOLS / "haxelib" / "hlsdl" / "1,15,0" / "sdl_release",
        "hldx": TOOLS / "haxelib" / "hldx" / "1,15,0" / "directx_release",
        "openfl": TOOLS / "haxelib" / "openfl" / "9,5,2",
        "lime": TOOLS / "haxelib" / "lime" / "8,3,2",
        "hlopenal": TOOLS / "hashlink-src" / "libs" / "openal",
    }
    return mapping[name]


def ensure_ui_fonts() -> Path | None:
    """Fetch Bespoke Sans Bold and Extrabold (plus the license) into `.tools/fonts/bespoke-sans`.

    Never fatal: without network Studio keeps its fallback font. Returns the folder when both
    weights are present.
    """
    if all((BESPOKE_DIR / name).is_file() for name in BESPOKE_FILES):
        return BESPOKE_DIR
    arc = DOWNLOADS / "bespoke-sans.zip"
    try:
        _download(BESPOKE_URL, arc)
        with zipfile.ZipFile(arc) as zf:
            for info in zf.infolist():
                name = Path(info.filename).name
                if info.is_dir() or name not in (*BESPOKE_FILES, "FFL.txt"):
                    continue
                BESPOKE_DIR.mkdir(parents=True, exist_ok=True)
                (BESPOKE_DIR / name).write_bytes(zf.read(info))
    except (OSError, zipfile.BadZipFile) as e:
        arc.unlink(missing_ok=True)
        print(f"Bespoke Sans not downloaded ({e}); Studio keeps its fallback font.", flush=True)
        return None
    if all((BESPOKE_DIR / name).is_file() for name in BESPOKE_FILES):
        print(f"Studio font ready: {BESPOKE_DIR}", flush=True)
        return BESPOKE_DIR
    print("Bespoke Sans archive did not contain the expected weights; Studio keeps its fallback font.",
          flush=True)
    return None


def ensure_haxe() -> Path:
    """Download and extract portable Haxe into `.tools/haxe` (without HashLink/Heaps/JRE/FFDec)."""
    sys_name = platform.system()
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    hb = haxe_bin()
    if not hb.exists():
        if sys_name == "Darwin":
            arc = _download(
                f"https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/haxe-{HAXE_VERSION}-osx.tar.gz",
                DOWNLOADS / f"haxe-{HAXE_VERSION}-osx.tar.gz",
            )
            dest = TOOLS / "haxe"
            dest.mkdir(parents=True, exist_ok=True)
            with tarfile.open(arc) as tf:
                members = tf.getmembers()
                top = members[0].name.split("/")[0]
                for m in members:
                    parts = Path(m.name).parts
                    if len(parts) > 1 and parts[0] == top:
                        m.name = str(Path(*parts[1:]))
                        tf.extract(m, dest)
        elif sys_name == "Windows":
            arc = _download(
                f"https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/haxe-{HAXE_VERSION}-win64.zip",
                DOWNLOADS / f"haxe-{HAXE_VERSION}-win64.zip",
            )
            _extract_zip_strip1(arc, TOOLS / "haxe")
        else:
            arc = _download(
                f"https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/haxe-{HAXE_VERSION}-linux64.tar.gz",
                DOWNLOADS / f"haxe-{HAXE_VERSION}-linux64.tar.gz",
            )
            dest = TOOLS / "haxe"
            dest.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(dest), "--strip-components=1"], check=True)
    return hb


def ensure_toolchain() -> dict[str, Path]:
    sys_name = platform.system()
    arch = platform.machine().lower()
    DOWNLOADS.mkdir(parents=True, exist_ok=True)

    # 1. Haxe 4.3.7
    ensure_haxe()

    # 2. HashLink 1.15 source
    hl_src = TOOLS / "hashlink-src"
    if not (hl_src / "src" / "gc.c").exists():
        arc = _download(
            f"https://github.com/HaxeFoundation/hashlink/archive/refs/tags/{HL_VERSION}.tar.gz",
            DOWNLOADS / f"hashlink-{HL_VERSION}.tar.gz",
        )
        if sys_name == "Windows":
            _extract_tar_strip1(arc, hl_src)
        else:
            hl_src.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(hl_src), "--strip-components=1"], check=True)

    # 3. Haxe libraries
    zips = [
        ("heaps", "2,1,0", "https://lib.haxe.org/files/3.0/heaps-2,1,0.zip", TOOLS / "haxelib" / "heaps" / "2,1,0"),
        ("format", FORMAT_COMMIT, f"https://github.com/HaxeFoundation/format/archive/{FORMAT_COMMIT}.zip", TOOLS / "haxelib" / "format"),
        ("hlsdl", "1,15,0", "https://lib.haxe.org/files/3.0/hlsdl-1,15,0.zip", TOOLS / "haxelib" / "hlsdl" / "1,15,0"),
        ("openfl", "9,5,2", "https://lib.haxe.org/files/3.0/openfl-9,5,2.zip", TOOLS / "haxelib" / "openfl" / "9,5,2"),
        ("lime", "8,3,2", "https://lib.haxe.org/files/3.0/lime-8,3,2.zip", TOOLS / "haxelib" / "lime" / "8,3,2"),
    ]
    if sys_name == "Windows":
        zips.append(("hldx", "1,15,0", "https://lib.haxe.org/files/3.0/hldx-1,15,0.zip", TOOLS / "haxelib" / "hldx" / "1,15,0"))

    for name, ver, url, dest in zips:
        if not dest.exists() or not any(dest.iterdir()):
            arc = _download(url, DOWNLOADS / f"{name}-{ver}.zip")
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(arc) as zf:
                zf.extractall(dest)

    # 4. Temurin JRE 21 (if not present)
    if not java_bin().exists():
        adopt_os = {"Darwin": "mac", "Windows": "windows", "Linux": "linux"}.get(sys_name, "linux")
        adopt_arch = "aarch64" if "arm" in arch or "aarch64" in arch else "x64"
        ext = "zip" if adopt_os == "windows" else "tar.gz"
        url = f"https://api.adoptium.net/v3/binary/latest/21/ga/{adopt_os}/{adopt_arch}/jre/hotspot/normal/eclipse"
        arc = _download(url, DOWNLOADS / f"temurin21-jre-{adopt_os}-{adopt_arch}.{ext}")
        jre_dir = TOOLS / "jre"
        jre_dir.mkdir(parents=True, exist_ok=True)
        if ext == "zip":
            _extract_zip_strip1(arc, jre_dir)
        else:
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(jre_dir), "--strip-components=1"], check=True)

    # 5. FFDec (pinned to 26.2.1 so recovered_edits.py line offsets match deterministically)
    if not ffdec_jar().exists():
        url = f"https://github.com/jindrapetrik/jpexs-decompiler/releases/download/version{FFDEC_VERSION}/ffdec_{FFDEC_VERSION}.zip"
        arc = _download(url, DOWNLOADS / f"ffdec_{FFDEC_VERSION}.zip")
        ffdec_dir = TOOLS / "ffdec"
        ffdec_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(arc) as zf:
            zf.extractall(ffdec_dir)

    return {
        "haxe": haxe_bin(),
        "java": java_bin(),
        "ffdec": ffdec_jar(),
        "hashlink_src": hl_src,
    }


def doctor() -> dict[str, object]:
    hb = haxe_bin()
    jb = java_bin()
    haxe_ver = None
    if hb.exists():
        try:
            env = dict(os.environ, HAXE_STD_PATH=str(hb.parent / "std"))
            haxe_ver = subprocess.check_output([str(hb), "--version"], env=env, text=True).strip()
        except Exception:
            pass
    from pipeline import platforms
    plat = platforms.current()
    cc = shutil.which("clang")
    if cc is None:
        raw_cc = plat.c_compiler()
        cc = shutil.which(raw_cc) or (raw_cc if Path(raw_cc).is_file() else None)
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "haxe": str(hb) if hb.exists() else None,
        "haxe_version": haxe_ver,
        "java": str(jb) if jb.exists() else None,
        "ffdec": str(ffdec_jar()) if ffdec_jar().exists() else None,
        "hashlink_src": (TOOLS / "hashlink-src" / "src" / "gc.c").exists(),
        "heaps": haxelib_dir("heaps").exists(),
        "hlsdl": haxelib_dir("hlsdl").exists(),
        "hldx": haxelib_dir("hldx").exists(),
        "clang": cc,
        "cargo": shutil.which("cargo"),
        "studio_font": str(BESPOKE_DIR) if all((BESPOKE_DIR / n).is_file() for n in BESPOKE_FILES) else None,
        "ui_assets": sorted(p.name for p in (ROOT / "ui-assets").glob("*.png")),
    }


if __name__ == "__main__":
    print(json.dumps(doctor(), indent=2))
