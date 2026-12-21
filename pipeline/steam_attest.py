"""Automate the SteamAir file-attestation manifest for DopamineBH online play.

Supports both:
  * macOS SteamAir.framework (7 files, 'em' header, libsteam_api.dylib)
  * Windows/Linux Steam depot SteamAir.dll (9 files, 'eW' header + MAC, steamclient.so)

Run:  python3 dopamine.py steam-doctor [--write] [--ticket] [--build]
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

from . import paths, platforms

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

REQUIRED_LINUX_SYMBOLS = [
    "CreateInterface",
    "Steam_CreateSteamPipe",
    "Steam_BReleaseSteamPipe",
    "Steam_ConnectToGlobalUser",
    "Steam_ReleaseUser",
    "Steam_BGetCallback",
    "Steam_FreeLastCallback",
    "Steam_GetAPICallResult",
]

REQUIRED_WINDOWS_SYMBOLS = [
    "SteamAPI_Shutdown",
    "SteamAPI_SteamApps_v008",
    "SteamAPI_SteamFriends_v017",
    "SteamAPI_ISteamUser_RequestEncryptedAppTicket",
    "SteamAPI_ISteamUser_GetEncryptedAppTicket",
    "SteamAPI_ISteamUser_GetSteamID",
    "SteamAPI_ISteamApps_GetAppOwner",
    "SteamAPI_ISteamFriends_GetPersonaName",
    "SteamAPI_ISteamApps_GetCurrentGameLanguage",
]

_VM_OUIS = {
    (0x00, 0x50, 0x56), (0x00, 0x05, 0x69), (0x00, 0x0C, 0x29),
    (0x00, 0x1C, 0x14), (0x00, 0x03, 0xFF), (0x00, 0x0F, 0x4B),
    (0x00, 0x16, 0x3E),
}

C_MANIFEST = ROOT / "native" / "common" / "dopamine_steam.c"


# ---------------------------------------------------------------- binary locators

def find_framework(resources_dir: Path) -> Path | None:
    """Return the SteamAir Mach-O binary or Windows SteamAir.dll inside the install."""
    bin_path, _ = find_steam_binary(resources_dir)
    return bin_path


def find_steam_binary(resources_dir: Path) -> tuple[Path | None, str]:
    base = resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir"
    for fw in sorted(base.rglob("SteamAir.framework")):
        binary = fw / "Versions" / "A" / "SteamAir"
        if binary.is_file():
            return binary, "macos"
    win_dll = base / "META-INF" / "ANE" / "Windows-x86-64" / "SteamAir.dll"
    if win_dll.is_file():
        return win_dll, "windows"
    return None, "macos"


def find_lib(resources_dir: Path, kind: str | None = None) -> Path | None:
    if kind is None:
        _, kind = find_steam_binary(resources_dir)
    if kind == "macos":
        base = resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "MacOS-x86-64"
        for cand in (
            base / "libsteam_api.dylib",
            base / "SteamAir.framework" / "Versions" / "A" / "libsteam_api.dylib",
        ):
            if cand.is_file():
                return cand
        return None

    env_so = (
        os.environ.get("DOPAMINE_BH_STEAM_DLL")
        or os.environ.get("DOPAMINE_BH_STEAM_SO")
        or os.environ.get("DOPAMINE_BH_STEAM_DYLIB")
    )
    if env_so and Path(env_so).is_file():
        return Path(env_so)
    if platforms.current().name == "linux":
        home = Path.home()
        cands = [r / "linux64" / "steamclient.so" for r in platforms.current().steam_roots()]
        cands += [
            home / ".local" / "share" / "Steam" / "linux64" / "steamclient.so",
            home / ".steam" / "sdk64" / "steamclient.so",
            home / ".steam" / "steam" / "linux64" / "steamclient.so",
        ]
        for cand in cands:
            if cand.is_file():
                return cand
    win_cands = [
        resources_dir / "steam_api64.dll",
        resources_dir / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "Windows-x86-64" / "steam_api64.dll",
    ]
    if platforms.current().name == "windows":
        win_cands.extend(r / "steamclient64.dll" for r in platforms.current().steam_roots())
    for cand in win_cands:
        if cand.is_file():
            return cand
    return None


# -------------------------------------------------------------- manifest decode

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


def _score(records: list[str], kind: str) -> tuple[int, int, int]:
    if kind == "windows":
        return (
            1 if records and records[0] == "Brawlhalla.exe" else 0,
            1 if "BrawlhallaAir.swf" in records else 0,
            len(records),
        )
    return (
        1 if len(records) == 7 else 0,
        1 if records and records[0] == "MacOS/Brawlhalla" else 0,
        len(records),
    )


def _extract_pe_stack_tables(blob: bytes) -> list[list[str]]:
    """Decode x86-64 MSVC stack-immediate movl runs (C7 ...) building the XOR table."""
    candidates: list[list[str]] = []
    n = len(blob)
    i = 0
    while i < n - 8:
        if blob[i] == 0xC7 and blob[i + 1] in (0x04, 0x44, 0x84, 0x45, 0x85):
            pos = i
            chunks: list[bytes] = []
            while pos < n - 6:
                b0 = blob[pos]
                if b0 == 0xC7:
                    op2 = blob[pos + 1]
                    if op2 == 0x44 and pos + 8 <= n and blob[pos + 2] == 0x24:
                        chunks.append(blob[pos + 4:pos + 8])
                        pos += 8
                    elif op2 == 0x84 and pos + 11 <= n and blob[pos + 2] == 0x24:
                        chunks.append(blob[pos + 7:pos + 11])
                        pos += 11
                    elif op2 == 0x04 and pos + 7 <= n and blob[pos + 2] == 0x24:
                        chunks.append(blob[pos + 3:pos + 7])
                        pos += 7
                    elif op2 == 0x45 and pos + 7 <= n:
                        chunks.append(blob[pos + 3:pos + 7])
                        pos += 7
                    elif op2 == 0x85 and pos + 10 <= n:
                        chunks.append(blob[pos + 6:pos + 10])
                        pos += 10
                    else:
                        break
                elif b0 == 0x66 and pos + 6 <= n and blob[pos + 1] == 0xC7:
                    op2 = blob[pos + 2]
                    if op2 == 0x44 and pos + 7 <= n and blob[pos + 3] == 0x24:
                        chunks.append(blob[pos + 5:pos + 7])
                        pos += 7
                    elif op2 == 0x45 and pos + 6 <= n:
                        chunks.append(blob[pos + 4:pos + 6])
                        pos += 6
                    else:
                        break
                elif b0 == 0xC6 and pos + 4 <= n:
                    op2 = blob[pos + 1]
                    if op2 == 0x44 and pos + 5 <= n and blob[pos + 2] == 0x24:
                        chunks.append(blob[pos + 4:pos + 5])
                        pos += 5
                    elif op2 == 0x45 and pos + 4 <= n:
                        chunks.append(blob[pos + 3:pos + 4])
                        pos += 4
                    else:
                        break
                else:
                    break
            if len(chunks) >= 6:
                raw = b"".join(chunks) + b"\x00"
                rec = _parse_records(raw, 0)
                if rec:
                    candidates.append([r.replace("\\", "/") for r in rec])
            i = max(i + 1, pos)
        else:
            i += 1
    return candidates


def extract_manifest(framework: Path) -> list[str]:
    """Decode the XOR-0x1C attestation table from SteamAir.framework or SteamAir.dll."""
    blob = framework.read_bytes()
    is_pe = blob[:2] == b"MZ"
    kind = "windows" if is_pe else "macos"
    candidates: list[list[str]] = []

    if is_pe:
        candidates.extend(_extract_pe_stack_tables(blob))

    first = b"Brawlhalla.exe" if is_pe else b"MacOS/Brawlhalla"
    needle = b"\x01" + struct.pack(">H", len(first)) + bytes(c ^ XOR_KEY for c in first)
    pos = blob.find(needle)
    while pos >= 0:
        rec = _parse_records(blob, pos)
        if rec:
            candidates.append([r.replace("\\", "/") for r in rec])
        pos = blob.find(needle, pos + 1)

    if not candidates and not is_pe and MANIFEST_OFFSET + 3 < len(blob):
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
            if not all(32 <= ord(c) < 127 for c in s) or ("/" not in s and "\\" not in s and not s.endswith(".exe")):
                continue
            rec = _parse_records(blob, i)
            if rec:
                candidates.append([r.replace("\\", "/") for r in rec])

    if not candidates:
        raise ValueError(f"no SteamAir attestation table found in {framework.name}")
    return max(candidates, key=lambda r: _score(r, kind))


# ------------------------------------------------------------------ hashing

def sha256_word_reversed(path: Path) -> bytes:
    """Valve/SteamAir stores each 32-bit SHA-256 word little-endian."""
    digest = hashlib.sha256(path.read_bytes()).digest()
    return b"".join(digest[i:i + 4][::-1] for i in range(0, 32, 4))


def detect_linux_mac() -> str:
    env_mac = os.environ.get("DOPAMINE_STEAM_MAC")
    if env_mac is not None:
        return env_mac[:12]

    def read_iface(iface: str) -> str | None:
        addr = Path("/sys/class/net") / iface / "address"
        try:
            parts = addr.read_text(encoding="utf-8").strip().split(":")
            if len(parts) != 6:
                return None
            raw = tuple(int(x, 16) for x in parts)
        except (OSError, ValueError):
            return None
        if not any(raw) or (raw[0] & 3) != 0 or raw[:3] in _VM_OUIS:
            return None
        return "".join(f"{b:02x}" for b in raw)

    route = Path("/proc/net/route")
    if route.is_file():
        try:
            for line in route.read_text(encoding="utf-8").splitlines()[1:]:
                cols = line.split()
                if len(cols) >= 8 and cols[1] == "00000000" and cols[7] == "00000000" and (int(cols[3], 16) & 1):
                    mac = read_iface(cols[0])
                    if mac:
                        return mac
        except (OSError, ValueError):
            pass

    net_dir = Path("/sys/class/net")
    if net_dir.is_dir():
        for iface in sorted(p.name for p in net_dir.iterdir()):
            if iface == "lo":
                continue
            mac = read_iface(iface)
            if mac:
                return mac
    return ""


def _valid_mac_bytes(raw: tuple[int, ...]) -> bool:
    if len(raw) != 6 or not any(raw):
        return False
    if (raw[0] & 3) != 0 or raw[:3] in _VM_OUIS:
        return False
    return True


def detect_windows_mac() -> str:
    env_mac = os.environ.get("DOPAMINE_STEAM_MAC")
    if env_mac is not None:
        return env_mac[:12]
    if sys.platform != "win32":
        return ""

    import ctypes
    from ctypes import wintypes

    iphlpapi = ctypes.WinDLL("iphlpapi")

    # Stage 1 (matches SteamAir.dll 0x180002240): GetBestInterface(8.8.8.8) -> GetIfEntry.
    best_if = wintypes.DWORD(0)
    if iphlpapi.GetBestInterface(wintypes.DWORD(0x08080808), ctypes.byref(best_if)) == 0:
        # MIB_IFROW: wszName[256] (512B), dwIndex (+0x200), ..., dwPhysAddrLen (+0x210), bPhysAddr[8] (+0x214)
        row = ctypes.create_string_buffer(0x360)
        struct.pack_into("<I", row, 0x200, best_if.value)
        if iphlpapi.GetIfEntry(row) == 0:
            phys_len = struct.unpack_from("<I", row.raw, 0x210)[0]
            if phys_len == 6:
                mac_raw = tuple(row.raw[0x214:0x21A])
                if any(mac_raw):
                    return "".join(f"{b:02x}" for b in mac_raw)

    # Stage 2 (matches SteamAir.dll 0x180002100): GetAdaptersAddresses + VM OUI filter.
    GAA_FLAGS = 0x0002 | 0x0004 | 0x0010  # SKIP_ANYCAST | SKIP_MULTICAST | SKIP_DNS_SERVER
    buf_len = wintypes.ULONG(16384)
    buf = ctypes.create_string_buffer(buf_len.value)
    rc = iphlpapi.GetAdaptersAddresses(0, GAA_FLAGS, None, buf, ctypes.byref(buf_len))
    if rc == 111:  # ERROR_BUFFER_OVERFLOW
        buf = ctypes.create_string_buffer(buf_len.value)
        rc = iphlpapi.GetAdaptersAddresses(0, GAA_FLAGS, None, buf, ctypes.byref(buf_len))
    if rc != 0:
        return ""

    raw_mem = buf.raw
    base_addr = ctypes.addressof(buf)
    # 64-bit IP_ADAPTER_ADDRESSES_LH offsets (verified against SteamAir.dll 0x180002180):
    #   +0x08 Next (u64), +0x50 PhysicalAddress[8], +0x58 PhysicalAddressLength (u32),
    #   +0x68 IfType (u32), +0x6c OperStatus (u32)
    adapters: list[tuple[int, tuple[int, ...]]] = []
    off = 0
    visited: set[int] = set()
    while 0 <= off <= len(raw_mem) - 0x74 and off not in visited:
        visited.add(off)
        next_ptr = struct.unpack_from("<Q", raw_mem, off + 0x08)[0]
        mac_len = struct.unpack_from("<I", raw_mem, off + 0x58)[0]
        if_type = struct.unpack_from("<I", raw_mem, off + 0x68)[0]
        oper_status = struct.unpack_from("<I", raw_mem, off + 0x6C)[0]
        if mac_len == 6 and if_type != 24:  # 24 = IF_TYPE_SOFTWARE_LOOPBACK
            mac_raw = tuple(raw_mem[off + 0x50:off + 0x56])
            adapters.append((oper_status, mac_raw))
        if not next_ptr:
            break
        off = next_ptr - base_addr

    for pass_idx in range(2):
        for oper_status, mac_raw in adapters:
            if pass_idx == 0 and oper_status != 1:  # IfOperStatusUp
                continue
            if _valid_mac_bytes(mac_raw):
                return "".join(f"{b:02x}" for b in mac_raw)
    return ""


def detect_host_mac() -> str:
    return detect_windows_mac() if sys.platform == "win32" else detect_linux_mac()


def build_userdata(base_dir: Path, files: list[str], kind: str = "macos", mac: str | None = None) -> bytes:
    header = b"\x65\x57" if kind == "windows" else b"\x65\x6d"
    ud = bytearray(header)
    for rel in files:
        target = base_dir / rel.replace("\\", "/")
        if not target.is_file():
            raise FileNotFoundError(target)
        ud += b"\x01"
        ud += sha256_word_reversed(target)
    ud += b"\x00"
    if kind == "windows":
        mac_str = detect_host_mac() if mac is None else mac
        mac_bytes = mac_str.encode("ascii")
        ud += struct.pack(">H", len(mac_bytes))
        ud += mac_bytes
        expected = 3 + 33 * len(files) + 2 + len(mac_bytes)
    else:
        expected = 3 + 33 * len(files)
    if len(ud) != expected:
        raise ValueError(f"unexpected userdata length {len(ud)}")
    return bytes(ud)


# ------------------------------------------------------------- C manifest IO

_MAC_ARRAY_RE = re.compile(r"(static const char \*DS_FILES\[DS_FILE_COUNT\] = \{)(.*?)(\};)", re.S)
_WIN_ARRAY_RE = re.compile(r"(static const char \*DS_WIN_FILES\[DS_WIN_FILE_COUNT\] = \{)(.*?)(\};)", re.S)


def _array_re(kind: str) -> re.Pattern[str]:
    return _WIN_ARRAY_RE if kind == "windows" else _MAC_ARRAY_RE


def parse_c_manifest(c_path: Path = C_MANIFEST, kind: str = "macos") -> list[str]:
    text = c_path.read_text(encoding="utf-8")
    m = _array_re(kind).search(text)
    if not m:
        name = "DS_WIN_FILES" if kind == "windows" else "DS_FILES"
        raise ValueError(f"{name} array not found in {c_path}")
    return re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2))


def rewrite_c_manifest(files: list[str], c_path: Path = C_MANIFEST, kind: str = "macos") -> bool:
    text = c_path.read_text(encoding="utf-8")
    m = _array_re(kind).search(text)
    if not m:
        name = "DS_WIN_FILES" if kind == "windows" else "DS_FILES"
        raise ValueError(f"{name} array not found in {c_path}")
    body = "\n" + "".join(f'    "{f}",\n' for f in files)
    text = text[:m.start(2)] + body + text[m.end(2):]
    if kind == "windows":
        text = re.sub(r"#define DS_WIN_FILE_COUNT \d+", f"#define DS_WIN_FILE_COUNT {len(files)}", text)
    else:
        text = re.sub(r"#define DS_FILE_COUNT \d+", f"#define DS_FILE_COUNT {len(files)}", text)
        text = re.sub(r"#define DS_UD_LEN\s+\d+", f"#define DS_UD_LEN     {3 + 33 * len(files)}", text)
    c_path.write_text(text, encoding="utf-8", newline="\n")
    return True


# ------------------------------------------------------------------- checks

def _pe_exports(dll_path: Path) -> set[str]:
    try:
        blob = dll_path.read_bytes()
        if len(blob) < 0x40 or blob[:2] != b"MZ":
            return set()
        pe = struct.unpack_from("<I", blob, 0x3C)[0]
        if pe + 24 > len(blob) or blob[pe:pe + 4] != b"PE\x00\x00":
            return set()
        _mach, nsec = struct.unpack_from("<HH", blob, pe + 4)
        opt_sz = struct.unpack_from("<H", blob, pe + 20)[0]
        opt = pe + 24
        if opt + 2 > len(blob):
            return set()
        magic = struct.unpack_from("<H", blob, opt)[0]
        dd = opt + (112 if magic == 0x20B else 96)
        if dd + 8 > len(blob):
            return set()
        exp_rva, _exp_sz = struct.unpack_from("<II", blob, dd)
        if not exp_rva:
            return set()
        secs: list[tuple[int, int, int]] = []
        soff = opt + opt_sz
        if soff + nsec * 40 > len(blob):
            return set()
        for i in range(nsec):
            _name, vsz, vrva, rsz, rptr = struct.unpack_from("<8sIIII", blob, soff + i * 40)
            secs.append((vrva, max(vsz, rsz), rptr))

        def r2o(rva: int) -> int | None:
            for vrva, sz, rptr in secs:
                if vrva <= rva < vrva + sz:
                    return rptr + (rva - vrva)
            return None

        eo = r2o(exp_rva)
        if eo is None or eo + 40 > len(blob):
            return set()
        nnames, = struct.unpack_from("<I", blob, eo + 24)
        names_rva, = struct.unpack_from("<I", blob, eo + 32)
        no = r2o(names_rva)
        if no is None:
            return set()
        out: set[str] = set()
        for i in range(nnames):
            if no + i * 4 + 4 > len(blob):
                break
            nrva, = struct.unpack_from("<I", blob, no + i * 4)
            off = r2o(nrva)
            if off is None:
                continue
            end = blob.find(b"\x00", off)
            if end > off:
                out.add(blob[off:end].decode("ascii", "replace"))
        return out
    except (OSError, struct.error):
        return set()


def check_symbols(lib: Path) -> tuple[list[str], list[str]]:
    suf = lib.suffix.lower()
    if suf == ".dll":
        exported = _pe_exports(lib)
        if lib.name.lower() == "steamclient64.dll":
            missing = [s for s in REQUIRED_LINUX_SYMBOLS if s not in exported]
        else:
            missing = [s for s in REQUIRED_WINDOWS_SYMBOLS if s not in exported]
            if not any(s in exported for s in ("SteamAPI_InitFlat", "SteamAPI_InitSafe", "SteamAPI_Init")):
                missing.append("SteamAPI_InitFlat|SteamAPI_InitSafe|SteamAPI_Init")
            if not any(s in exported for s in ("SteamAPI_SteamUser_v023", "SteamAPI_SteamUser_v021")):
                missing.append("SteamAPI_SteamUser_v023|SteamAPI_SteamUser_v021")
        return sorted(exported), missing
    if suf == ".so":
        out = subprocess.run(["nm", "-D", str(lib)], capture_output=True, text=True, check=False)
        required = REQUIRED_LINUX_SYMBOLS
    elif suf == ".dylib":
        out = subprocess.run(["nm", "-gU", str(lib)], capture_output=True, text=True, check=False)
        required = REQUIRED_SYMBOLS
    else:
        return [], []
    exported = set()
    for line in out.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        name = parts[-1]
        if suf == ".dylib" and name.startswith("_"):
            name = name[1:]
        exported.add(name)
    missing = [s for s in required if s not in exported]
    return sorted(exported), missing


def sync_install(info, write: bool = True, c_path: Path = C_MANIFEST) -> dict:
    """Build-time hook: make the C manifest match the installed SteamAir binary."""
    steam_bin, kind = find_steam_binary(info.resources_dir)
    if steam_bin is None:
        return {"ok": False, "error": "SteamAir binary not found"}
    manifest = extract_manifest(steam_bin)
    current = parse_c_manifest(c_path=c_path, kind=kind)
    changed = current != manifest
    if changed and write:
        rewrite_c_manifest(manifest, c_path=c_path, kind=kind)
    lib = find_lib(info.resources_dir, kind=kind)
    missing: list[str] = []
    if lib is not None:
        _, missing = check_symbols(lib)
    return {
        "ok": True,
        "kind": kind,
        "framework": str(steam_bin),
        "manifest": manifest,
        "changed": changed,
        "written": changed and write,
        "lib": str(lib) if lib else None,
        "missing": missing,
    }


def compile_tool(out: Path | None = None) -> Path:
    plat = platforms.current()
    out = out or (paths.build_root(ROOT) / f"steam_ticket{plat.exe_suffix}")
    out.parent.mkdir(parents=True, exist_ok=True)
    native = ROOT / "native"
    cc = plat.c_compiler()
    cmd = [
        cc, "-O2", "-Wall", "-Wextra",
        f"-I{native / 'common'}",
        str(native / "common" / "dopamine_steam.c"),
        str(native / "tools" / "steam_ticket.c"),
        "-o", str(out),
    ]
    if plat.name == "windows":
        cmd += ["-liphlpapi", "-lws2_32", "-ladvapi32"]
    else:
        cmd.append("-ldl")
    subprocess.run(cmd, check=True)
    return out


def run_tool(tool: Path, base_dir: Path, seconds: int = 40) -> dict:
    env = {**os.environ, "DOPAMINE_BH_OFFICIAL_DIR": str(base_dir)}
    if paths.is_flatpak() and "DOPAMINE_STEAM_HELPER" not in env:
        helper = paths.build_root(ROOT) / "client" / "dopamine-steam-helper"
        if helper.is_file() and os.access(helper, os.X_OK):
            env["DOPAMINE_STEAM_HELPER"] = str(helper)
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

    steam_bin, kind = find_steam_binary(info.resources_dir)
    if steam_bin is None:
        print("FAIL: SteamAir binary not found", file=sys.stderr)
        return 1
    print(f"binary  : {steam_bin} ({kind})")

    try:
        manifest = extract_manifest(steam_bin)
    except ValueError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    print(f"manifest: {len(manifest)} files")
    for i, rel in enumerate(manifest, 1):
        print(f"  {i}. {rel}")

    try:
        current = parse_c_manifest(kind=kind)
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
            rewrite_c_manifest(manifest, kind=kind)
            print("manifest: rewrote native/common/dopamine_steam.c (rebuild required)")
        else:
            print("manifest: re-run with --write to update the C source")
            pending = True

    if kind == "macos":
        base_dir = info.resources_dir.parent
        if not (base_dir / "MacOS" / "Brawlhalla").is_file():
            base_dir = info.root_dir / "Brawlhalla.app" / "Contents"
    else:
        base_dir = info.resources_dir

    try:
        ud = build_userdata(base_dir, manifest, kind=kind)
        print(f"userdata: {len(ud)} bytes")
        print(f"userdata_hex: {ud.hex()}")
        print(f"userdata_sha256: {hashlib.sha256(ud).hexdigest()}")
    except (OSError, ValueError) as e:
        print(f"FAIL: attestation: {e}", file=sys.stderr)
        return 1

    lib = find_lib(info.resources_dir, kind=kind)
    if lib is None:
        want = "libsteam_api.dylib" if kind == "macos" else (
            "steam_api64.dll" if platforms.current().name == "windows" else "steamclient.so"
        )
        print(f"FAIL: {want} not found", file=sys.stderr)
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
        res = run_tool(tool, base_dir)
        if not res["ok"] or not res["ticket_len"]:
            print("FAIL: no ticket", file=sys.stderr)
            print(res["stderr"], file=sys.stderr)
            return 1
        print(f"ticket: {res['ticket_len']} bytes")
        if res["userdata"]:
            c_sha = hashlib.sha256(bytes.fromhex(res["userdata"])).hexdigest()
            print(f"ticket_userdata_sha256: {c_sha}")
            if c_sha != hashlib.sha256(ud).hexdigest():
                print("WARN: C tool userdata differs from Python userdata", file=sys.stderr)
        print("RESULT: online ticket path is ready")
        return 0

    print("RESULT: attestation OK (run with --ticket to request a real ticket)")
    return 0
