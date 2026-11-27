"""Automate the SteamAir file-attestation manifest for DopamineBH online play.

One command does what the manual M1/M3 work did:
  * locate the official Brawlhalla install,
  * re-extract the 7-file list from the installed SteamAir.framework,
  * compare it with native/common/dopamine_steam.c and optionally rewrite it,
  * check the official libsteam_api.dylib exports,
  * build and run the standalone ticket tool.

Run:  python3 dopamine.py steam-doctor [--write] [--ticket] [--build]
"""
from __future__ import annotations

import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

from . import paths

ROOT = Path(__file__).resolve().parent.parent

XOR_KEY = 0x1C
MANIFEST_OFFSET = 0x77E0
STEAM_APP_ID = "291550"
STEAM_AIR_ID = "202149"

REQUIRED_SYMBOLS = [
    "SteamAPI_Init",
    "SteamAPI_Shutdown",
    "SteamAPI_RunCallbacks",
    "SteamAPI_SteamUser_v021",
    "SteamAPI_SteamApps_v008",
    "SteamAPI_SteamFriends_v017",
    "SteamAPI_ISteamUser_RequestEncryptedAppTicket",
    "SteamAPI_ISteamUser_GetEncryptedAppTicket",
    "SteamAPI_ISteamUser_GetSteamID",
    "SteamAPI_ISteamApps_GetAppOwner",
    "SteamAPI_ISteamFriends_GetPersonaName",
    "SteamAPI_ISteamApps_GetCurrentGameLanguage",
]

C_MANIFEST = ROOT / "native" / "common" / "dopamine_steam.c"


# ---------------------------------------------------------------- framework

def find_framework(resources_dir: Path) -> Path | None:
    """Return the SteamAir Mach-O binary inside the installed framework."""
    base = resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir"
    for fw in sorted(base.rglob("SteamAir.framework")):
        binary = fw / "Versions" / "A" / "SteamAir"
        if binary.is_file():
            return binary
    return None


def find_lib(resources_dir: Path) -> Path | None:
    base = resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "MacOS-x86-64"
    for cand in (
        base / "libsteam_api.dylib",
        base / "SteamAir.framework" / "Versions" / "A" / "libsteam_api.dylib",
    ):
        if cand.is_file():
            return cand
    return None


def _decode(blob: bytes, start: int) -> str | None:
    try:
        text = bytes(c ^ XOR_KEY for c in blob[start:start + 512]).decode("ascii")
    except UnicodeDecodeError:
        return None
    return text


def _parse_records(blob: bytes, start: int) -> list[str] | None:
    i, out = start, []
    for _ in range(128):
        if i >= len(blob):
            return None
        if blob[i] == 0x00:
            return out or None
        if blob[i] != 0x01 or i + 3 > len(blob):
            return None
        n = struct.unpack(">H", blob[i + 1:i + 3])[0]
        if n < 3 or n > 300 or i + 3 + n > len(blob):
            return None
        try:
            s = bytes(c ^ XOR_KEY for c in blob[i + 3:i + 3 + n]).decode("ascii")
        except UnicodeDecodeError:
            return None
        if not all(32 <= ord(c) < 127 for c in s):
            return None
        out.append(s)
        i += 3 + n
    return None


def _score(records: list[str]) -> tuple[int, int, int]:
    return (
        1 if len(records) == 7 else 0,
        1 if records and records[0] == "MacOS/Brawlhalla" else 0,
        len(records),
    )


def extract_manifest(framework: Path) -> list[str]:
    """Decode the 235-byte XOR table, searching for it rather than trusting an offset."""
    blob = framework.read_bytes()
    first = b"MacOS/Brawlhalla"
    needle = b"\x01" + struct.pack(">H", len(first)) + bytes(c ^ XOR_KEY for c in first)

    candidates: list[list[str]] = []
    pos = blob.find(needle)
    while pos >= 0:
        rec = _parse_records(blob, pos)
        if rec:
            candidates.append(rec)
        pos = blob.find(needle, pos + 1)

    if not candidates and MANIFEST_OFFSET + 3 < len(blob):
        rec = _parse_records(blob, MANIFEST_OFFSET)
        if rec:
            candidates.append(rec)

    if not candidates:
        for i in range(len(blob) - 3):
            if blob[i] != 0x01:
                continue
            n = struct.unpack(">H", blob[i + 1:i + 3])[0]
            if n < 3 or n > 300 or i + 3 + n > len(blob):
                continue
            try:
                s = bytes(c ^ XOR_KEY for c in blob[i + 3:i + 3 + n]).decode("ascii")
            except UnicodeDecodeError:
                continue
            if not all(32 <= ord(c) < 127 for c in s) or "/" not in s:
                continue
            rec = _parse_records(blob, i)
            if rec:
                candidates.append(rec)

    if not candidates:
        raise ValueError("no SteamAir attestation table found in the framework")
    return max(candidates, key=_score)


# ------------------------------------------------------------------ hashing

def sha256_word_reversed(path: Path) -> bytes:
    """Valve stores each 32-bit SHA-256 word little-endian: reverse each 4-byte group."""
    digest = hashlib.sha256(path.read_bytes()).digest()
    return b"".join(digest[i:i + 4][::-1] for i in range(0, 32, 4))


def build_userdata(contents_dir: Path, files: list[str]) -> bytes:
    ud = bytearray(b"\x65\x6d")
    for rel in files:
        target = contents_dir / rel
        if not target.is_file():
            raise FileNotFoundError(target)
        ud += b"\x01"
        ud += sha256_word_reversed(target)
    ud += b"\x00"
    if len(ud) != 3 + 33 * len(files):
        raise ValueError(f"unexpected userdata length {len(ud)}")
    return bytes(ud)


# ------------------------------------------------------------- C manifest IO

_ARRAY_RE = re.compile(r"(static const char \*DS_FILES\[DS_FILE_COUNT\] = \{)(.*?)(\};)", re.S)


def parse_c_manifest(c_path: Path = C_MANIFEST) -> list[str]:
    text = c_path.read_text(encoding="utf-8")
    m = _ARRAY_RE.search(text)
    if not m:
        raise ValueError(f"DS_FILES array not found in {c_path}")
    return re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2))


def rewrite_c_manifest(files: list[str], c_path: Path = C_MANIFEST) -> bool:
    text = c_path.read_text(encoding="utf-8")
    m = _ARRAY_RE.search(text)
    if not m:
        raise ValueError(f"DS_FILES array not found in {c_path}")
    body = "\n" + "".join(f'    "{f}",\n' for f in files)
    text = text[:m.start(2)] + body + text[m.end(2):]
    text = re.sub(r"#define DS_FILE_COUNT \d+", f"#define DS_FILE_COUNT {len(files)}", text)
    text = re.sub(r"#define DS_UD_LEN\s+\d+", f"#define DS_UD_LEN     {3 + 33 * len(files)}", text)
    c_path.write_text(text, encoding="utf-8", newline="\n")
    return True


# ------------------------------------------------------------------- checks

def sync_install(info, write: bool = True) -> dict:
    """Build-time hook: make the C manifest match the installed framework.

    Returns a report; raises ValueError when the framework cannot be read.
    """
    framework = find_framework(info.resources_dir)
    if framework is None:
        return {"ok": False, "error": "SteamAir.framework not found"}
    manifest = extract_manifest(framework)
    current = parse_c_manifest()
    changed = current != manifest
    if changed and write:
        rewrite_c_manifest(manifest)
    lib = find_lib(info.resources_dir)
    missing: list[str] = []
    if lib is not None:
        _, missing = check_symbols(lib)
    return {
        "ok": True,
        "framework": str(framework),
        "manifest": manifest,
        "changed": changed,
        "written": changed and write,
        "lib": str(lib) if lib else None,
        "missing": missing,
    }


def check_symbols(lib: Path) -> tuple[list[str], list[str]]:
    out = subprocess.run(["nm", "-gU", str(lib)], capture_output=True, text=True, check=False)
    exported: set[str] = set()
    for line in out.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        name = parts[-1]
        if name.startswith("_"):
            name = name[1:]
        exported.add(name)
    missing = [s for s in REQUIRED_SYMBOLS if s not in exported]
    return sorted(exported), missing


def compile_tool(out: Path | None = None) -> Path:
    out = out or (ROOT / "build" / "steam_ticket")
    native = ROOT / "native"
    cmd = [
        "clang", "-O2", "-Wall", "-Wextra",
        f"-I{native / 'common'}",
        str(native / "common" / "dopamine_steam.c"),
        str(native / "tools" / "steam_ticket.c"),
        "-o", str(out), "-ldl",
    ]
    subprocess.run(cmd, check=True)
    return out


def run_tool(tool: Path, contents_dir: Path, seconds: int = 40) -> dict:
    env = {"DOPAMINE_BH_OFFICIAL_DIR": str(contents_dir)}
    import os
    env = {**os.environ, **env}
    proc = subprocess.run([str(tool)], capture_output=True, text=True, env=env, timeout=seconds + 20)
    userdata = None
    ticket_len = None
    for line in proc.stdout.splitlines():
        if line.startswith("userdata:"):
            userdata = line.split(":", 1)[1].strip()
        elif line.startswith("ticket_len:"):
            ticket_len = int(line.split(":", 1)[1].strip())
    return {
        "ok": proc.returncode == 0,
        "rc": proc.returncode,
        "userdata": userdata,
        "ticket_len": ticket_len,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


# ------------------------------------------------------------------ command

def doctor(game: Path | None = None, write: bool = False, ticket: bool = False,
           build: bool = False) -> int:
    installs = paths.find_installs(game)
    if not installs:
        print("FAIL: no Brawlhalla install found; pass --game <path>", file=sys.stderr)
        return 1
    info = installs[0]
    print(f"install : {info.resources_dir}")
    print(f"version : {info.game_version}")

    framework = find_framework(info.resources_dir)
    if framework is None:
        print("FAIL: SteamAir.framework not found", file=sys.stderr)
        return 1
    print(f"framework: {framework}")

    try:
        manifest = extract_manifest(framework)
    except ValueError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    print(f"manifest: {len(manifest)} files")
    for i, rel in enumerate(manifest, 1):
        print(f"  {i}. {rel}")

    try:
        current = parse_c_manifest()
    except ValueError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    pending = False
    if current == manifest:
        print("manifest: matches native/common/dopamine_steam.c")
    else:
        print("manifest: MISMATCH with native/common/dopamine_steam.c")
        print(f"  C has {len(current)} files, install has {len(manifest)}")
        if write:
            rewrite_c_manifest(manifest)
            print("manifest: rewrote native/common/dopamine_steam.c (rebuild required)")
        else:
            print("manifest: re-run with --write to update the C source")
            pending = True

    contents = info.resources_dir.parent
    if not (contents / "MacOS" / "Brawlhalla").is_file():
        contents = info.root_dir / "Brawlhalla.app" / "Contents"
    try:
        ud = build_userdata(contents, manifest)
        print(f"userdata: {len(ud)} bytes")
        print(f"userdata_hex: {ud.hex()}")
        print(f"userdata_sha256: {hashlib.sha256(ud).hexdigest()}")
    except (OSError, ValueError) as e:
        print(f"FAIL: attestation: {e}", file=sys.stderr)
        return 1

    lib = find_lib(info.resources_dir)
    if lib is None:
        print("FAIL: libsteam_api.dylib not found", file=sys.stderr)
        return 1
    _, missing = check_symbols(lib)
    if missing:
        print(f"FAIL: {lib} is missing: {', '.join(missing)}", file=sys.stderr)
        return 1
    print(f"symbols: OK ({lib.name})")

    if pending:
        print("RESULT: manifest changed; re-run with --write --build")
        return 2

    if build:
        from . import build_client
        print("build: rebuilding client...")
        build_client.build_all(game_dir=game, force=False)

    if ticket:
        print("ticket: building standalone tool...")
        tool = compile_tool()
        print("ticket: requesting...")
        res = run_tool(tool, contents)
        if not res["ok"] or not res["ticket_len"]:
            print("FAIL: no ticket", file=sys.stderr)
            print(res["stderr"], file=sys.stderr)
            return 1
        print(f"ticket: {res['ticket_len']} bytes")
        if res["userdata"]:
            print(f"ticket_userdata_sha256: {hashlib.sha256(bytes.fromhex(res['userdata'])).hexdigest()}")
        print("RESULT: online ticket path is ready")
        return 0

    print("RESULT: attestation OK (run with --ticket to request a real ticket)")
    return 0
