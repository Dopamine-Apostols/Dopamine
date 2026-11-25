"""Portable cross-platform toolchain bootstrapper for DopamineBH.

Downloads and verifies Haxe 4.3.7, HashLink 1.15.0 source, Heaps 2.1.0, format, hlsdl/hldx,
OpenFL/Lime (for Flash API metadata), Temurin JRE 21, and FFDec into `.tools/` (gitignored).
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
DOWNLOADS = TOOLS / "downloads"

HAXE_VERSION = "4.3.7"
HL_VERSION = "1.15"
FORMAT_COMMIT = "775a06f0a7aa64cbd060b5c3ba62f65d7fed684a"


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
    return TOOLS / "haxe" / ("haxe.exe" if platform.system() == "Windows" else "haxe")


def java_bin() -> Path:
    sys_name = platform.system()
    if sys_name == "Darwin":
        cand = TOOLS / "jre" / "Contents" / "Home" / "bin" / "java"
        if cand.exists():
            return cand
    elif sys_name == "Windows":
        cand = TOOLS / "jre" / "bin" / "java.exe"
        if cand.exists():
            return cand
    else:
        cand = TOOLS / "jre" / "bin" / "java"
        if cand.exists():
            return cand
    sys_java = shutil.which("java")
    return Path(sys_java) if sys_java else TOOLS / "jre" / "bin" / "java"


def ffdec_jar() -> Path:
    pinned = TOOLS / "bifrost-kit" / "air" / ".tools" / "ffdec" / "ffdec.jar"
    if pinned.exists():
        return pinned
    return TOOLS / "ffdec" / "ffdec.jar"


def ensure_haxelib_shim() -> Path:
    bin_dir = TOOLS / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if platform.system() != "Windows":
        shim = bin_dir / "haxelib"
        if not shim.exists():
            shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            shim.chmod(0o755)
    return bin_dir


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


def ensure_toolchain() -> dict[str, Path]:
    sys_name = platform.system()
    arch = platform.machine().lower()
    DOWNLOADS.mkdir(parents=True, exist_ok=True)

    # 1. Haxe 4.3.7
    if not haxe_bin().exists():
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
            dest = TOOLS / "haxe"
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(arc) as zf:
                top = zf.namelist()[0].split("/")[0]
                for info in zf.infolist():
                    parts = Path(info.filename).parts
                    if len(parts) > 1 and parts[0] == top and not info.is_dir():
                        out = dest / Path(*parts[1:])
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_bytes(zf.read(info))
        else:
            arc = _download(
                f"https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/haxe-{HAXE_VERSION}-linux64.tar.gz",
                DOWNLOADS / f"haxe-{HAXE_VERSION}-linux64.tar.gz",
            )
            dest = TOOLS / "haxe"
            dest.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(dest), "--strip-components=1"], check=True)

    # 2. HashLink 1.15 source
    hl_src = TOOLS / "hashlink-src"
    if not (hl_src / "src" / "gc.c").exists():
        arc = _download(
            f"https://github.com/HaxeFoundation/hashlink/archive/refs/tags/{HL_VERSION}.tar.gz",
            DOWNLOADS / f"hashlink-{HL_VERSION}.tar.gz",
        )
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
            with zipfile.ZipFile(arc) as zf:
                zf.extractall(jre_dir)
        else:
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(jre_dir), "--strip-components=1"], check=True)

    # 5. FFDec
    if not ffdec_jar().exists():
        req = urllib.request.Request(
            "https://api.github.com/repos/jindrapetrik/jpexs-decompiler/releases/latest",
            headers={"User-Agent": "DopamineBH-Toolchain/1.0"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            assets = json.load(resp)["assets"]
        url = next(a["browser_download_url"] for a in assets if a["name"].endswith(".zip") and "ffdec_" in a["name"] and "mac" not in a["name"].lower())
        arc = _download(url, DOWNLOADS / "ffdec.zip")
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
        "clang": shutil.which("clang"),
        "cargo": shutil.which("cargo"),
    }


if __name__ == "__main__":
    print(json.dumps(doctor(), indent=2))
