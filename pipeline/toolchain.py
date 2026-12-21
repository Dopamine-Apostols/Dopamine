"""Portable cross-platform toolchain bootstrapper for DopamineBH.

Downloads and verifies Haxe 4.3.7, HashLink 1.15.0 source, Heaps 2.1.0, format, hlsdl/hldx,
OpenFL/Lime (for Flash API metadata), Temurin JRE 21, and FFDec into `.tools/` (gitignored),
plus the Bespoke Sans font Studio uses for its titles and text.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import ssl
import subprocess
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from pipeline import paths

ROOT = Path(__file__).resolve().parents[1]
_INITIAL_TOOLS = paths.tools_root(ROOT)
DATA_ROOT = paths.data_root(ROOT)
TOOLS = _INITIAL_TOOLS
DOWNLOADS = _INITIAL_TOOLS / "downloads"

HAXE_VERSION = "4.3.7"
HL_VERSION = "1.15"
FFDEC_VERSION = "26.2.1"
FORMAT_COMMIT = "775a06f0a7aa64cbd060b5c3ba62f65d7fed684a"

# Bespoke Sans (Indian Type Foundry) is under the ITF Free Font License, which forbids
# redistributing the files through a repository: every install fetches its own copy from
# Fontshare. Studio reads these files at startup and falls back to its bundled Nunito.
BESPOKE_URL = "https://api.fontshare.com/v2/fonts/download/bespoke-sans"
BESPOKE_DIR = _INITIAL_TOOLS / "fonts" / "bespoke-sans"
BESPOKE_FILES = ("BespokeSans-Bold.otf", "BespokeSans-Extrabold.otf")


def tools_dir() -> Path:
    return TOOLS if TOOLS != _INITIAL_TOOLS else paths.tools_root(ROOT)


def downloads_dir() -> Path:
    return DOWNLOADS if DOWNLOADS != (_INITIAL_TOOLS / "downloads") else (tools_dir() / "downloads")


def bespoke_dir() -> Path:
    return BESPOKE_DIR if BESPOKE_DIR != (_INITIAL_TOOLS / "fonts" / "bespoke-sans") else (tools_dir() / "fonts" / "bespoke-sans")

PINNED_SHA256: dict[str, str] = {
    f"haxe-{HAXE_VERSION}-linux64.tar.gz": "a156b3d039daa572f1f9329870ee753e3c39b7514fe8c818069323579659acca",
    f"haxe-{HAXE_VERSION}-osx.tar.gz": "1d355cb28bc25784b33acce023caeb28d50ccb14e953134a62b889697947efdc",
    f"haxe-{HAXE_VERSION}-win64.zip": "29f7acb0fb9fc66a2b9f6bd9453af3474ccb14ebd9fd0142f351d7311c4010c9",
    f"hashlink-{HL_VERSION}.tar.gz": "3c3e3d47ed05139163310cbe49200de8fb220cd343a979cd1f39afd91e176973",
    "heaps-2,1,0.zip": "147c174644f977c70438b6eed30c57b8e654dc41c02dc6f89656427c1b3d3b81",
    f"format-{FORMAT_COMMIT}.zip": "14f5eed1af4f96b2b26272d8d32a320b63d068de719a102289025a97951f16d7",
    "hlsdl-1,15,0.zip": "9940f93f229be94b9a31d241e91f76e3a655f5cd96bf69be29a0042655b49ac9",
    "hldx-1,15,0.zip": "25d27f14fce515f694c99b61c4401d1e607b81c02b88623f7f5d343983561464",
    "openfl-9,5,2.zip": "873fa3739d80cc9ac0f48d3e27cc5684bfd60331f68caf647979de6ff437d273",
    "lime-8,3,2.zip": "ab44323146dff6512458fcb03b1c32cb9c492c64f2c0e574de9d5d929b929dff",
    f"ffdec_{FFDEC_VERSION}.zip": "0333b56998a55bd83f4e0deb678a811fcdc45607582b4f5dd438309c8c3ad5ce",
    "bespoke-sans.zip": "f6640d321b424f960401227702a9875e98278820e8129ca9b9cedaa58f87cdf5",
}


_USER_AGENT = "DopamineBH-Toolchain/1.0"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _find_curl() -> str | None:
    if platform.system() == "Windows":
        # Prefer System32 curl.exe (Windows SChannel) over Git/MSYS2 OpenSSL curl.
        sys_curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
        if sys_curl.is_file():
            return str(sys_curl)
        return shutil.which("curl.exe") or shutil.which("curl")
    return shutil.which("curl")


def _urlopen_certifi(req: urllib.request.Request, timeout: int):
    try:
        import certifi  # type: ignore
    except ImportError:
        return None
    ctx = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def _fetch_bytes(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        try:
            resp = _urlopen_certifi(req, timeout)
            if resp is not None:
                with resp:
                    return resp.read()
        except urllib.error.URLError:
            pass
        curl = _find_curl()
        if not curl:
            raise
        return subprocess.check_output(
            [curl, "-fsSL", "--max-time", str(timeout), "-A", _USER_AGENT, url]
        )


def _download(url: str, dst: Path, sha256: str | None = None) -> Path:
    expected = (sha256 if sha256 is not None else PINNED_SHA256.get(dst.name))
    if expected is not None:
        expected = expected.lower()
    if dst.exists() and dst.stat().st_size > 0:
        if expected is None or _sha256_file(dst) == expected:
            return dst
        dst.unlink(missing_ok=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    print(f"Downloading {url} -> {dst.name}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        try:
            with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
                shutil.copyfileobj(resp, out, 1 << 20)
        except urllib.error.URLError as exc:
            if not isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise
            fetched = False
            try:
                resp = _urlopen_certifi(req, 180)
                if resp is not None:
                    with resp, tmp.open("wb") as out:
                        shutil.copyfileobj(resp, out, 1 << 20)
                    fetched = True
            except urllib.error.URLError:
                pass
            if not fetched:
                curl = _find_curl()
                if not curl:
                    raise
                subprocess.run(
                    [curl, "-fsSL", "--max-time", "180", "-A", _USER_AGENT, "-o", str(tmp), url],
                    check=True,
                )
        actual = _sha256_file(tmp)
        if expected is not None and actual != expected:
            tmp.unlink(missing_ok=True)
            raise ValueError(
                f"SHA-256 mismatch for {dst.name}: expected {expected}, got {actual}"
            )
        tmp.replace(dst)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return dst


def haxe_bin() -> Path:
    from pipeline import platforms
    return tools_dir() / "haxe" / f"haxe{platforms.current().exe_suffix}"


def java_bin() -> Path:
    from pipeline import platforms
    cand = tools_dir() / "jre" / platforms.current().jre_bin_rel()
    if cand.exists():
        return cand
    sys_java = shutil.which("java")
    return Path(sys_java) if sys_java else cand


def ffdec_jar() -> Path:
    return tools_dir() / "ffdec" / "ffdec.jar"


def ensure_haxelib_shim() -> Path:
    bin_dir = tools_dir() / "bin"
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


def _safe_extract_path(dest_root: Path, rel: Path, raw_name: str) -> Path:
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        raise ValueError(f"Unsafe archive path (traversal rejected): {raw_name}")
    out = (dest_root / rel).resolve()
    if not out.is_relative_to(dest_root):
        raise ValueError(f"Unsafe archive path (escapes destination): {raw_name}")
    return out


def _extract_zip_strip1(arc: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    dest_root = dest.resolve()
    with zipfile.ZipFile(arc) as zf:
        infos = zf.infolist()
        if not infos:
            return
        first_parts = Path(infos[0].filename).parts
        top = first_parts[0] if first_parts else ""
        has_common_top = bool(top) and all(
            Path(i.filename).parts and Path(i.filename).parts[0] == top for i in infos
        )
        for info in infos:
            if info.is_dir():
                continue
            raw_path = Path(info.filename)
            if raw_path.is_absolute() or raw_path.drive or ".." in raw_path.parts:
                raise ValueError(f"Unsafe zip entry path: {info.filename}")
            parts = raw_path.parts
            rel = Path(*parts[1:]) if (has_common_top and len(parts) > 1) else Path(*parts)
            if not rel.parts:
                continue
            out = _safe_extract_path(dest_root, rel, info.filename)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(info))


def _extract_tar_strip1(arc: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    dest_root = dest.resolve()
    with tarfile.open(arc) as tf:
        members = tf.getmembers()
        if not members:
            return
        first_parts = Path(members[0].name).parts
        if not first_parts:
            return
        top = first_parts[0]
        for m in members:
            raw_path = Path(m.name)
            if raw_path.is_absolute() or raw_path.drive or ".." in raw_path.parts:
                raise ValueError(f"Unsafe tar entry path: {m.name}")
            parts = raw_path.parts
            if len(parts) <= 1 or parts[0] != top:
                continue
            rel = Path(*parts[1:])
            out = _safe_extract_path(dest_root, rel, m.name)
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
            elif m.issym():
                link_target = Path(m.linkname)
                if link_target.is_absolute() or link_target.drive:
                    raise ValueError(f"Unsafe absolute symlink in tar: {m.name} -> {m.linkname}")
                resolved_target = (out.parent / link_target).resolve()
                if not resolved_target.is_relative_to(dest_root):
                    raise ValueError(f"Unsafe escaping symlink in tar: {m.name} -> {m.linkname}")
                if platform.system() != "Windows":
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
    tdir = tools_dir()
    mapping = {
        "heaps": tdir / "haxelib" / "heaps" / "2,1,0",
        "format": tdir / "haxelib" / "format" / f"format-{FORMAT_COMMIT}",
        "hlsdl": tdir / "haxelib" / "hlsdl" / "1,15,0" / "sdl_release",
        "hldx": tdir / "haxelib" / "hldx" / "1,15,0" / "directx_release",
        "openfl": tdir / "haxelib" / "openfl" / "9,5,2",
        "lime": tdir / "haxelib" / "lime" / "8,3,2",
        "hlopenal": tdir / "hashlink-src" / "libs" / "openal",
    }
    return mapping[name]


def ensure_ui_fonts() -> Path | None:
    """Fetch Bespoke Sans Bold and Extrabold (plus the license) into `.tools/fonts/bespoke-sans`.

    Never fatal: without network Studio keeps its fallback font. Returns the folder when both
    weights are present.
    """
    bdir = bespoke_dir()
    if all((bdir / name).is_file() for name in BESPOKE_FILES):
        return bdir
    arc = downloads_dir() / "bespoke-sans.zip"
    try:
        _download(BESPOKE_URL, arc)
        with zipfile.ZipFile(arc) as zf:
            for info in zf.infolist():
                name = Path(info.filename).name
                if info.is_dir() or name not in (*BESPOKE_FILES, "FFL.txt"):
                    continue
                bdir.mkdir(parents=True, exist_ok=True)
                (bdir / name).write_bytes(zf.read(info))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        arc.unlink(missing_ok=True)
        print(f"Bespoke Sans not downloaded ({e}); Studio keeps its fallback font.", flush=True)
        return None
    if all((bdir / name).is_file() for name in BESPOKE_FILES):
        print(f"Studio font ready: {bdir}", flush=True)
        return bdir
    print("Bespoke Sans archive did not contain the expected weights; Studio keeps its fallback font.",
          flush=True)
    return None


def ensure_haxe() -> Path:
    """Download and extract portable Haxe into `.tools/haxe` (without HashLink/Heaps/JRE/FFDec)."""
    from pipeline import platforms

    plat = platforms.current()
    dl_dir = downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)
    hb = haxe_bin()
    if not hb.exists():
        arc_name = plat.haxe_archive_name(HAXE_VERSION)
        arc = _download(
            f"https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/{arc_name}",
            dl_dir / arc_name,
        )
        dest = tools_dir() / "haxe"
        if arc_name.endswith(".zip"):
            _extract_zip_strip1(arc, dest)
        else:
            dest.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(dest), "--strip-components=1"], check=True)
    return hb


def ensure_toolchain() -> dict[str, Path]:
    sys_name = platform.system()
    arch = platform.machine().lower()
    tdir = tools_dir()
    dl_dir = downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    # 1. Haxe 4.3.7
    ensure_haxe()

    # 2. HashLink 1.15 source
    hl_src = tdir / "hashlink-src"
    if not (hl_src / "src" / "gc.c").exists():
        arc = _download(
            f"https://github.com/HaxeFoundation/hashlink/archive/refs/tags/{HL_VERSION}.tar.gz",
            dl_dir / f"hashlink-{HL_VERSION}.tar.gz",
        )
        if sys_name == "Windows":
            _extract_tar_strip1(arc, hl_src)
        else:
            hl_src.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(hl_src), "--strip-components=1"], check=True)

    # 3. Haxe libraries
    zips = [
        ("heaps", "2,1,0", "https://lib.haxe.org/files/3.0/heaps-2,1,0.zip", tdir / "haxelib" / "heaps" / "2,1,0"),
        ("format", FORMAT_COMMIT, f"https://github.com/HaxeFoundation/format/archive/{FORMAT_COMMIT}.zip", tdir / "haxelib" / "format"),
        ("hlsdl", "1,15,0", "https://lib.haxe.org/files/3.0/hlsdl-1,15,0.zip", tdir / "haxelib" / "hlsdl" / "1,15,0"),
        ("openfl", "9,5,2", "https://lib.haxe.org/files/3.0/openfl-9,5,2.zip", tdir / "haxelib" / "openfl" / "9,5,2"),
        ("lime", "8,3,2", "https://lib.haxe.org/files/3.0/lime-8,3,2.zip", tdir / "haxelib" / "lime" / "8,3,2"),
    ]
    if sys_name == "Windows":
        zips.append(("hldx", "1,15,0", "https://lib.haxe.org/files/3.0/hldx-1,15,0.zip", tdir / "haxelib" / "hldx" / "1,15,0"))

    for name, ver, url, dest in zips:
        if not dest.exists() or not any(dest.iterdir()):
            arc = _download(url, dl_dir / f"{name}-{ver}.zip")
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(arc) as zf:
                zf.extractall(dest)

    # 4. Temurin JRE 21 (if not present)
    if not java_bin().exists():
        from pipeline import platforms

        adopt_os = platforms.current().adoptium_os
        adopt_arch = "aarch64" if "arm" in arch or "aarch64" in arch else "x64"
        ext = "zip" if adopt_os == "windows" else "tar.gz"
        meta_url = (
            f"https://api.adoptium.net/v3/assets/latest/21/hotspot"
            f"?image_type=jre&os={adopt_os}&architecture={adopt_arch}&vendor=eclipse"
        )
        assets = json.loads(_fetch_bytes(meta_url, timeout=60).decode("utf-8"))
        pkg = assets[0]["binary"]["package"]
        url = pkg["link"]
        jre_sha256 = pkg["checksum"]
        arc = _download(url, dl_dir / f"temurin21-jre-{adopt_os}-{adopt_arch}.{ext}", sha256=jre_sha256)
        jre_dir = tdir / "jre"
        jre_dir.mkdir(parents=True, exist_ok=True)
        if ext == "zip":
            _extract_zip_strip1(arc, jre_dir)
        else:
            subprocess.run(["tar", "-xzf", str(arc), "-C", str(jre_dir), "--strip-components=1"], check=True)

    # 5. FFDec (pinned to 26.2.1 so recovered_edits.py line offsets match deterministically)
    if not ffdec_jar().exists():
        url = f"https://github.com/jindrapetrik/jpexs-decompiler/releases/download/version{FFDEC_VERSION}/ffdec_{FFDEC_VERSION}.zip"
        arc = _download(url, dl_dir / f"ffdec_{FFDEC_VERSION}.zip")
        ffdec_dir = tdir / "ffdec"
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
    tdir = tools_dir()
    bdir = bespoke_dir()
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
    ui_dir = paths.ui_assets_dir(ROOT)
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "tools_dir": str(tdir),
        "haxe": str(hb) if hb.exists() else None,
        "haxe_version": haxe_ver,
        "java": str(jb) if jb.exists() else None,
        "ffdec": str(ffdec_jar()) if ffdec_jar().exists() else None,
        "hashlink_src": (tdir / "hashlink-src" / "src" / "gc.c").exists(),
        "heaps": haxelib_dir("heaps").exists(),
        "hlsdl": haxelib_dir("hlsdl").exists(),
        "hldx": haxelib_dir("hldx").exists(),
        "clang": cc,
        "cargo": shutil.which("cargo"),
        "studio_font": str(bdir) if all((bdir / n).is_file() for n in BESPOKE_FILES) else None,
        "ui_assets": sorted(p.name for p in ui_dir.glob("*.png")) if ui_dir else [],
    }


if __name__ == "__main__":
    print(json.dumps(doctor(), indent=2))
