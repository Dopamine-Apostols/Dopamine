"""Comprehensive unit tests for pipeline/steam_attest.py."""
from __future__ import annotations

import ctypes
import hashlib
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pipeline import paths, platforms, steam_attest

MAC_SAMPLE_FILES = [
    "MacOS/Brawlhalla",
    "Resources/BrawlhallaAir.swf",
    "Resources/Dynamic.swz",
    "Resources/Engine.swz",
    "Resources/Game.swz",
    "Resources/Init.swz",
    "Resources/META-INF/AIR/extensions/RawData/RawData",
]

WIN_SAMPLE_FILES = [
    "Brawlhalla.exe",
    "BrawlhallaAir.swf",
    "Dynamic.swz",
    "Engine.swz",
    "Game.swz",
    "Init.swz",
    "META-INF/AIR/extensions/DnaManager/DnaManager.dll",
    "META-INF/AIR/extensions/RawData/RawData.dll",
    "META-INF/AIR/extensions/SteamAir/SteamAir.dll",
]


def _xor_encode(text: str) -> bytes:
    return bytes(c ^ steam_attest.XOR_KEY for c in text.encode("ascii"))


def _encode_records(records: list[str], *, terminate: bool = True) -> bytes:
    out = bytearray()
    for rec in records:
        enc = _xor_encode(rec)
        out += b"\x01" + struct.pack(">H", len(enc)) + enc
    if terminate:
        out += b"\x00"
    return bytes(out)


def _encode_pe_stack_movs(payload: bytes) -> bytes:
    """Encode payload bytes using all x86-64 MSVC stack-immediate mov forms."""
    out = bytearray()
    i = 0
    n = len(payload)
    form_idx = 0
    # Cycle through all 5 4-byte forms, then 2-byte and 1-byte forms at the tail.
    while i < n:
        rem = n - i
        if rem >= 4:
            chunk = payload[i:i + 4]
            kind = form_idx % 5
            if kind == 0:
                # C7 44 24 disp8 imm32
                out += bytes([0xC7, 0x44, 0x24, i & 0xFF]) + chunk
            elif kind == 1:
                # C7 84 24 disp32 imm32
                out += bytes([0xC7, 0x84, 0x24]) + struct.pack("<I", i) + chunk
            elif kind == 2:
                # C7 04 24 imm32
                out += bytes([0xC7, 0x04, 0x24]) + chunk
            elif kind == 3:
                # C7 45 disp8 imm32
                out += bytes([0xC7, 0x45, i & 0xFF]) + chunk
            else:
                # C7 85 disp32 imm32
                out += bytes([0xC7, 0x85]) + struct.pack("<I", i) + chunk
            i += 4
            form_idx += 1
        elif rem >= 2:
            chunk = payload[i:i + 2]
            if form_idx % 2 == 0:
                # 66 C7 44 24 disp8 imm16
                out += bytes([0x66, 0xC7, 0x44, 0x24, i & 0xFF]) + chunk
            else:
                # 66 C7 45 disp8 imm16
                out += bytes([0x66, 0xC7, 0x45, i & 0xFF]) + chunk
            i += 2
            form_idx += 1
        else:
            chunk = payload[i:i + 1]
            if form_idx % 2 == 0:
                # C6 44 24 disp8 imm8
                out += bytes([0xC6, 0x44, 0x24, i & 0xFF]) + chunk
            else:
                # C6 45 disp8 imm8
                out += bytes([0xC6, 0x45, i & 0xFF]) + chunk
            i += 1
            form_idx += 1
    return bytes(out)


def _build_synthetic_pe(
    exports: list[str],
    *,
    pe32_plus: bool = True,
    zero_export_rva: bool = False,
    unmapped_export_dir: bool = False,
    unmapped_names_rva: bool = False,
    extra_unmapped_name_rva: bool = False,
    truncate_names_table: bool = False,
) -> bytes:
    """Build a minimal valid PE32/PE32+ DLL with an export directory."""
    pe_off = 0x80
    opt_off = pe_off + 24
    opt_sz = 0xF0 if pe32_plus else 0xE0
    sec_off = opt_off + opt_sz
    raw_sec_off = 0x400
    sec_vrva = 0x1000

    # Layout inside .rdata section (RVA 0x1000, file offset 0x400):
    #   +0x000: IMAGE_EXPORT_DIRECTORY (40 bytes)
    #   +0x040: AddressOfNames (4 * count bytes)
    #   +0x200: Null-terminated ASCII export strings
    export_dir_rva = sec_vrva
    names_table_rel = 0x40
    names_table_rva = sec_vrva + names_table_rel
    strings_rel = 0x200

    sec_buf = bytearray(0x800)
    name_rvas: list[int] = []
    cursor = strings_rel
    for sym in exports:
        raw_sym = sym.encode("ascii") + b"\x00"
        if cursor + len(raw_sym) > len(sec_buf):
            sec_buf.extend(b"\x00" * (cursor + len(raw_sym) - len(sec_buf) + 64))
        sec_buf[cursor:cursor + len(raw_sym)] = raw_sym
        name_rvas.append(sec_vrva + cursor)
        cursor += len(raw_sym)

    if extra_unmapped_name_rva:
        name_rvas.append(0x99990000)

    nnames = len(name_rvas)
    if truncate_names_table:
        # Claim far more names than fit in the file so the loop hits the bounds break.
        nnames = 5000

    struct.pack_into("<I", sec_buf, 24, nnames)
    struct.pack_into("<I", sec_buf, 32, 0x88880000 if unmapped_names_rva else names_table_rva)

    for idx, rva in enumerate(name_rvas):
        struct.pack_into("<I", sec_buf, names_table_rel + idx * 4, rva)

    blob = bytearray(raw_sec_off + len(sec_buf))
    blob[0:2] = b"MZ"
    struct.pack_into("<I", blob, 0x3C, pe_off)
    blob[pe_off:pe_off + 4] = b"PE\x00\x00"
    machine = 0x8664 if pe32_plus else 0x014C
    struct.pack_into("<HH", blob, pe_off + 4, machine, 1)
    struct.pack_into("<H", blob, pe_off + 20, opt_sz)
    struct.pack_into("<H", blob, opt_off, 0x20B if pe32_plus else 0x10B)

    dd_off = opt_off + (112 if pe32_plus else 96)
    exp_rva_val = 0 if zero_export_rva else (0x77770000 if unmapped_export_dir else export_dir_rva)
    struct.pack_into("<II", blob, dd_off, exp_rva_val, 40)

    # Section header: name[8], VirtualSize, VirtualAddress, SizeOfRawData, PointerToRawData
    struct.pack_into("<8sIIII", blob, sec_off, b".rdata\x00\x00", len(sec_buf), sec_vrva, len(sec_buf), raw_sec_off)
    blob[raw_sec_off:raw_sec_off + len(sec_buf)] = sec_buf
    return bytes(blob)


def _make_c_manifest(mac_files: list[str], win_files: list[str]) -> str:
    mac_body = "\n".join(f'    "{f}",' for f in mac_files)
    win_body = "\n".join(f'    "{f}",' for f in win_files)
    return (
        f"#define DS_UD_LEN     {3 + 33 * len(mac_files)}\n"
        f"#define DS_FILE_COUNT {len(mac_files)}\n"
        f"#define DS_WIN_FILE_COUNT {len(win_files)}\n"
        "static const char *DS_FILES[DS_FILE_COUNT] = {\n"
        f"{mac_body}\n"
        "};\n"
        "static const char *DS_WIN_FILES[DS_WIN_FILE_COUNT] = {\n"
        f"{win_body}\n"
        "};\n"
    )


def _make_install_info(root_dir: Path, resources_dir: Path, kind: str = "windows") -> paths.InstallInfo:
    swf = resources_dir / "BrawlhallaAir.swf"
    if not swf.exists():
        swf.parent.mkdir(parents=True, exist_ok=True)
        swf.write_bytes(b"FWS-stub")
    return paths.InstallInfo(
        root_dir=root_dir,
        resources_dir=resources_dir,
        swf_path=swf,
        swf_sha256="0" * 64,
        swf_size=swf.stat().st_size,
        game_version="10.01",
        platform_kind=kind,
        has_steam_air=True,
        has_sound_engine=True,
    )


def _make_fake_platform(name: str, steam_roots: list[Path] | None = None, exe_suffix: str = "", cc: str = "cc"):
    plat = mock.MagicMock()
    plat.name = name
    plat.steam_roots.return_value = list(steam_roots or [])
    plat.exe_suffix = exe_suffix
    plat.c_compiler.return_value = cc
    return plat


class BinaryLocatorTests(unittest.TestCase):
    def test_find_steam_binary_and_framework_macos(self):
        with tempfile.TemporaryDirectory() as td:
            res = Path(td)
            fw_bin = (
                res / "META-INF" / "AIR" / "extensions" / "SteamAir"
                / "META-INF" / "ANE" / "MacOS-x86-64" / "SteamAir.framework"
                / "Versions" / "A" / "SteamAir"
            )
            fw_bin.parent.mkdir(parents=True, exist_ok=True)
            fw_bin.write_bytes(b"macho")

            path, kind = steam_attest.find_steam_binary(res)
            self.assertEqual(path, fw_bin)
            self.assertEqual(kind, "macos")
            self.assertEqual(steam_attest.find_framework(res), fw_bin)

    def test_find_steam_binary_windows_fallback_when_framework_incomplete(self):
        with tempfile.TemporaryDirectory() as td:
            res = Path(td)
            base = res / "META-INF" / "AIR" / "extensions" / "SteamAir"
            # Empty SteamAir.framework without Versions/A/SteamAir
            (base / "SteamAir.framework").mkdir(parents=True, exist_ok=True)
            win_dll = base / "META-INF" / "ANE" / "Windows-x86-64" / "SteamAir.dll"
            win_dll.parent.mkdir(parents=True, exist_ok=True)
            win_dll.write_bytes(b"MZ")

            path, kind = steam_attest.find_steam_binary(res)
            self.assertEqual(path, win_dll)
            self.assertEqual(kind, "windows")
            self.assertEqual(steam_attest.find_framework(res), win_dll)

    def test_find_steam_binary_not_found(self):
        with tempfile.TemporaryDirectory() as td:
            path, kind = steam_attest.find_steam_binary(Path(td))
            self.assertIsNone(path)
            self.assertEqual(kind, "macos")
            self.assertIsNone(steam_attest.find_framework(Path(td)))

    def test_find_lib_macos_candidates_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            res = Path(td)
            ane = res / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "MacOS-x86-64"
            self.assertIsNone(steam_attest.find_lib(res, kind="macos"))

            # Secondary location inside SteamAir.framework
            inner = ane / "SteamAir.framework" / "Versions" / "A" / "libsteam_api.dylib"
            inner.parent.mkdir(parents=True, exist_ok=True)
            inner.write_bytes(b"dylib")
            self.assertEqual(steam_attest.find_lib(res, kind="macos"), inner)

            # Primary location takes precedence
            outer = ane / "libsteam_api.dylib"
            outer.write_bytes(b"dylib")
            self.assertEqual(steam_attest.find_lib(res, kind="macos"), outer)

            # kind=None auto-detects from find_steam_binary
            fw_bin = ane / "SteamAir.framework" / "Versions" / "A" / "SteamAir"
            fw_bin.write_bytes(b"macho")
            self.assertEqual(steam_attest.find_lib(res), outer)

    def test_find_lib_windows_env_override_and_platform_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = root / "game"
            res.mkdir()
            env_lib = root / "override.so"
            env_lib.write_bytes(b"so")

            clean_env = {
                k: v for k, v in os.environ.items()
                if k not in ("DOPAMINE_BH_STEAM_DLL", "DOPAMINE_BH_STEAM_SO", "DOPAMINE_BH_STEAM_DYLIB")
            }

            # Env override wins
            with mock.patch.dict(os.environ, {**clean_env, "DOPAMINE_BH_STEAM_SO": str(env_lib)}, clear=True):
                self.assertEqual(steam_attest.find_lib(res, kind="windows"), env_lib)

            # Linux platform discovers steamclient.so under steam_roots or home
            fake_home = root / "home"
            steam_root = root / "steam_root"
            root_so = steam_root / "linux64" / "steamclient.so"
            root_so.parent.mkdir(parents=True, exist_ok=True)
            root_so.write_bytes(b"elf")
            linux_plat = _make_fake_platform("linux", steam_roots=[steam_root])
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(platforms, "current", return_value=linux_plat),
                mock.patch.object(Path, "home", return_value=fake_home),
            ):
                self.assertEqual(steam_attest.find_lib(res, kind="windows"), root_so)

            # Linux fallback to ~/.steam/sdk64/steamclient.so when steam_roots empty
            home_so = fake_home / ".steam" / "sdk64" / "steamclient.so"
            home_so.parent.mkdir(parents=True, exist_ok=True)
            home_so.write_bytes(b"elf")
            linux_empty = _make_fake_platform("linux", steam_roots=[])
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(platforms, "current", return_value=linux_empty),
                mock.patch.object(Path, "home", return_value=fake_home),
            ):
                self.assertEqual(steam_attest.find_lib(res, kind="windows"), home_so)

            # Windows platform discovers steamclient64.dll and steam_api64.dll
            win_root = root / "win_steam"
            win_client = win_root / "steamclient64.dll"
            win_client.parent.mkdir(parents=True, exist_ok=True)
            win_client.write_bytes(b"MZ")
            win_plat = _make_fake_platform("windows", steam_roots=[win_root])
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(platforms, "current", return_value=win_plat),
            ):
                self.assertEqual(steam_attest.find_lib(res, kind="windows"), win_client)

                # Local steam_api64.dll in resources_dir has higher priority than steamclient64.dll
                local_dll = res / "steam_api64.dll"
                local_dll.write_bytes(b"MZ")
                self.assertEqual(steam_attest.find_lib(res, kind="windows"), local_dll)

            # Nothing found -> None
            empty_res = root / "empty_game"
            empty_res.mkdir()
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(platforms, "current", return_value=_make_fake_platform("windows", [])),
            ):
                self.assertIsNone(steam_attest.find_lib(empty_res, kind="windows"))


class ManifestDecodeTests(unittest.TestCase):
    def test_parse_records_valid_and_error_cases(self):
        blob = _encode_records(["MacOS/Brawlhalla", "Resources/Init.swz"])
        self.assertEqual(steam_attest._parse_records(blob, 0), ["MacOS/Brawlhalla", "Resources/Init.swz"])

        # Empty table (immediate 0x00 terminator)
        self.assertIsNone(steam_attest._parse_records(b"\x00", 0))
        # Out-of-bounds start
        self.assertIsNone(steam_attest._parse_records(b"", 0))
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00\x03abc\x00", 10))
        # Wrong tag byte
        self.assertIsNone(steam_attest._parse_records(b"\x02\x00\x04test\x00", 0))
        # Truncated length header
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00", 0))
        # Length < 3 or > 300 or truncated body
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00\x02ab\x00", 0))
        self.assertIsNone(steam_attest._parse_records(b"\x01\x01\x2d" + b"a" * 301 + b"\x00", 0))
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00\x08abc", 0))
        # Non-ASCII after XOR (0x90 ^ 0x1C = 0x8C -> UnicodeDecodeError)
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00\x04\x90\x90\x90\x90\x00", 0))
        # Non-printable ASCII control character after XOR (0x01 ^ 0x1C = 0x1D -> ord 1 < 32)
        self.assertIsNone(steam_attest._parse_records(b"\x01\x00\x04\x1d\x1d\x1d\x1d\x00", 0))
        # Unterminated after 128 records
        many = _encode_records(["abc"] * 130, terminate=False)
        self.assertIsNone(steam_attest._parse_records(many, 0))

    def test_score_macos_and_windows(self):
        self.assertEqual(steam_attest._score(MAC_SAMPLE_FILES, "macos"), (1, 1, 7))
        self.assertEqual(steam_attest._score(["Other/Bin"], "macos"), (0, 0, 1))
        self.assertEqual(steam_attest._score(WIN_SAMPLE_FILES, "windows"), (1, 1, 9))
        self.assertEqual(steam_attest._score(["Other.dll"], "windows"), (0, 0, 1))

    def test_extract_pe_stack_tables_all_instruction_forms_and_breaks(self):
        # Include backslashes to verify normalization to forward slashes
        win_records = [r.replace("/", "\\") for r in WIN_SAMPLE_FILES[:3]]
        raw_table = _encode_records(win_records, terminate=False)
        code = _encode_pe_stack_movs(raw_table)

        # Also test trailing 2-byte and 1-byte variants explicitly across both op2 forms
        tail2_a = _encode_records(["Brawlhalla.exe", "ab/cd"], terminate=False)
        # Ensure we hit both 66 C7 44 24 / 66 C7 45 and C6 44 24 / C6 45 forms directly
        explicit_chunks = bytearray()
        # Use 6 chunks of 4 bytes then 2-byte (44 24), 2-byte (45), 1-byte (44 24), 1-byte (45)
        padded_rec = _encode_records(["Brawlhalla.exe", "BrawlhallaAir.swf"], terminate=False)
        # Build with exact sequence of forms so every single branch in _extract_pe_stack_tables executes
        pos = 0
        # 5x 4-byte forms
        for form in (0, 1, 2, 3, 4):
            ch = padded_rec[pos:pos + 4]
            if form == 0:
                explicit_chunks += bytes([0xC7, 0x44, 0x24, 0x10]) + ch
            elif form == 1:
                explicit_chunks += bytes([0xC7, 0x84, 0x24]) + struct.pack("<I", 0x100) + ch
            elif form == 2:
                explicit_chunks += bytes([0xC7, 0x04, 0x24]) + ch
            elif form == 3:
                explicit_chunks += bytes([0xC7, 0x45, 0x20]) + ch
            elif form == 4:
                explicit_chunks += bytes([0xC7, 0x85]) + struct.pack("<I", 0x200) + ch
            pos += 4
        # 2-byte 66 C7 44 24
        explicit_chunks += bytes([0x66, 0xC7, 0x44, 0x24, 0x24]) + padded_rec[pos:pos + 2]
        pos += 2
        # 2-byte 66 C7 45
        explicit_chunks += bytes([0x66, 0xC7, 0x45, 0x26]) + padded_rec[pos:pos + 2]
        pos += 2
        # 1-byte C6 44 24
        explicit_chunks += bytes([0xC6, 0x44, 0x24, 0x28]) + padded_rec[pos:pos + 1]
        pos += 1
        # 1-byte C6 45
        explicit_chunks += bytes([0xC6, 0x45, 0x29]) + padded_rec[pos:pos + 1]
        pos += 1
        # Remaining bytes via C6 45
        while pos < len(padded_rec):
            explicit_chunks += bytes([0xC6, 0x45, pos & 0xFF]) + padded_rec[pos:pos + 1]
            pos += 1
        # Terminate run with invalid C7, 66 C7, C6 op2 sequences to exercise break paths
        noise = (
            b"\xC7\x44\x00\x00\x00\x00\x00\x00"  # C7 44 without 0x24 -> break
            b"\x66\xC7\x99\x00\x00\x00\x00"      # 66 C7 bad op2 -> break
            b"\xC6\x99\x00\x00\x00\x00"          # C6 bad op2 -> break
            b"\x90" * 16
        )

        blob = b"MZ" + b"\x90" * 16 + code + b"\x90" * 8 + bytes(explicit_chunks) + noise + tail2_a[:4]
        found = steam_attest._extract_pe_stack_tables(blob)
        self.assertIn(WIN_SAMPLE_FILES[:3], found)
        self.assertIn(["Brawlhalla.exe", "BrawlhallaAir.swf"], found)

    def test_extract_manifest_macos_needle_prefers_best_score(self):
        with tempfile.TemporaryDirectory() as td:
            fw = Path(td) / "SteamAir"
            short_table = _encode_records(["MacOS/Brawlhalla", "Resources/Init.swz"])
            full_table = _encode_records(MAC_SAMPLE_FILES)
            fw.write_bytes(b"\xCF\xFA\xED\xFE" + b"\x00" * 32 + short_table + b"\x00" * 16 + full_table)

            self.assertEqual(steam_attest.extract_manifest(fw), MAC_SAMPLE_FILES)

    def test_extract_manifest_macos_manifest_offset_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            fw = Path(td) / "SteamAir"
            custom = ["Alt/App", "Alt/Game.swz"]
            buf = bytearray(steam_attest.MANIFEST_OFFSET + 256)
            buf[0:4] = b"\xCF\xFA\xED\xFE"
            enc = _encode_records(custom)
            buf[steam_attest.MANIFEST_OFFSET:steam_attest.MANIFEST_OFFSET + len(enc)] = enc
            fw.write_bytes(bytes(buf))

            self.assertEqual(steam_attest.extract_manifest(fw), custom)

    def test_extract_manifest_brute_force_fallback_filters_noise(self):
        with tempfile.TemporaryDirectory() as td:
            fw = Path(td) / "SteamAir"
            # Prefix with false-positive 0x01 bytes: bad length, non-ascii, no slash/exe
            noise = (
                b"\x01\x00\x01x"                        # n < 3
                + b"\x01\x00\x04\x90\x90\x90\x90"        # UnicodeDecodeError
                + _encode_records(["plainword"])          # no '/' or '\\' or '.exe'
            )
            good = _encode_records(["sub\\asset.swz", "other\\file.swz"])
            fw.write_bytes(b"\xCF\xFA\xED\xFE" + noise + good)

            self.assertEqual(steam_attest.extract_manifest(fw), ["sub/asset.swz", "other/file.swz"])

    def test_extract_manifest_pe_stack_and_needle_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            dll = Path(td) / "SteamAir.dll"
            win_back = [f.replace("/", "\\") for f in WIN_SAMPLE_FILES]
            stack_code = _encode_pe_stack_movs(_encode_records(win_back[:2], terminate=False))
            needle_table = _encode_records(win_back)
            dll.write_bytes(b"MZ" + b"\x00" * 64 + stack_code + b"\x90" * 16 + needle_table)

            self.assertEqual(steam_attest.extract_manifest(dll), WIN_SAMPLE_FILES)

            empty_bin = Path(td) / "empty.bin"
            empty_bin.write_bytes(b"not a manifest at all")
            with self.assertRaises(ValueError):
                steam_attest.extract_manifest(empty_bin)


class HashingMacAndUserdataTests(unittest.TestCase):
    def test_sha256_word_reversed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.bin"
            data = b"DopamineBH SteamAir attestation payload"
            p.write_bytes(data)
            std = hashlib.sha256(data).digest()
            got = steam_attest.sha256_word_reversed(p)
            self.assertEqual(len(got), 32)
            for off in range(0, 32, 4):
                self.assertEqual(got[off:off + 4], std[off:off + 4][::-1])

    def test_valid_mac_bytes_filters_zero_multicast_local_and_vm_ouis(self):
        self.assertFalse(steam_attest._valid_mac_bytes((0x00, 0x11, 0x22)))  # short
        self.assertFalse(steam_attest._valid_mac_bytes((0, 0, 0, 0, 0, 0)))  # all zero
        self.assertFalse(steam_attest._valid_mac_bytes((0x01, 0x11, 0x22, 0x33, 0x44, 0x55)))  # multicast
        self.assertFalse(steam_attest._valid_mac_bytes((0x02, 0x11, 0x22, 0x33, 0x44, 0x55)))  # locally administered
        for oui in steam_attest._VM_OUIS:
            self.assertFalse(steam_attest._valid_mac_bytes(oui + (0x12, 0x34, 0x56)))
        self.assertTrue(steam_attest._valid_mac_bytes((0x10, 0x20, 0x30, 0x40, 0x50, 0x60)))

    def test_detect_linux_mac_env_route_and_sysfs_fallback(self):
        with mock.patch.dict(os.environ, {"DOPAMINE_STEAM_MAC": "aabbccddeeff9999"}):
            self.assertEqual(steam_attest.detect_linux_mac(), "aabbccddeeff")

        clean_env = {k: v for k, v in os.environ.items() if k != "DOPAMINE_STEAM_MAC"}

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proc_route = root / "proc" / "net" / "route"
            sys_net = root / "sys" / "class" / "net"
            proc_route.parent.mkdir(parents=True, exist_ok=True)
            sys_net.mkdir(parents=True, exist_ok=True)

            real_path = Path

            def fake_path(arg, *more):
                if arg == "/proc/net/route":
                    return proc_route.joinpath(*more)
                if arg == "/sys/class/net":
                    return sys_net.joinpath(*more)
                return real_path(arg, *more)

            def write_iface(name: str, addr: str) -> None:
                p = sys_net / name / "address"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(addr + "\n", encoding="utf-8")

            # Setup interfaces: lo, vm0 (VM OUI), bad0 (malformed), eth0 (valid), eth1 (default route valid)
            write_iface("lo", "00:00:00:00:00:00")
            write_iface("aa_vm0", "00:50:56:11:22:33")
            write_iface("ab_bad", "not-a-mac")
            write_iface("ac_short", "aa:bb:cc")
            write_iface("eth0", "10:20:30:40:50:60")
            write_iface("eth1", "04:aa:bb:cc:dd:ee")

            # Default route points to eth1 -> prefers eth1 over eth0
            proc_route.write_text(
                "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
                "eth1\t00000000\t0101A8C0\t0003\t0\t0\t100\t00000000\n",
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(steam_attest, "Path", side_effect=fake_path),
            ):
                self.assertEqual(steam_attest.detect_linux_mac(), "04aabbccddee")

            # Default route points to VM interface -> falls back to sorted /sys/class/net (eth0)
            proc_route.write_text(
                "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
                "aa_vm0\t00000000\t0101A8C0\t0003\t0\t0\t100\t00000000\n",
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(steam_attest, "Path", side_effect=fake_path),
            ):
                self.assertEqual(steam_attest.detect_linux_mac(), "102030405060")

            # Corrupt route flags hex handled gracefully, still falls back to sysfs
            proc_route.write_text(
                "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
                "eth1\t00000000\t0101A8C0\tZZZZ\t0\t0\t100\t00000000\n",
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(steam_attest, "Path", side_effect=fake_path),
            ):
                self.assertEqual(steam_attest.detect_linux_mac(), "102030405060")

            # Remove valid interfaces -> returns ""
            (sys_net / "eth0" / "address").unlink()
            (sys_net / "eth1" / "address").unlink()
            proc_route.unlink()
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(steam_attest, "Path", side_effect=fake_path),
            ):
                self.assertEqual(steam_attest.detect_linux_mac(), "")

    def test_detect_windows_mac_env_non_win32_and_mocked_iphlpapi(self):
        with mock.patch.dict(os.environ, {"DOPAMINE_STEAM_MAC": "001122334455aa"}):
            self.assertEqual(steam_attest.detect_windows_mac(), "001122334455")

        clean_env = {k: v for k, v in os.environ.items() if k != "DOPAMINE_STEAM_MAC"}
        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(sys, "platform", "linux"),
        ):
            self.assertEqual(steam_attest.detect_windows_mac(), "")

        # Stage 1: GetBestInterface + GetIfEntry succeeds
        class FakeIphlpapiStage1:
            def GetBestInterface(self, _dest, best_if_ptr):
                best_if_ptr._obj.value = 7
                return 0

            def GetIfEntry(self, row):
                idx = struct.unpack_from("<I", row.raw, 0x200)[0]
                assert idx == 7
                struct.pack_into("<I", row, 0x210, 6)
                row[0x214:0x21A] = bytes([0x10, 0x20, 0x30, 0x40, 0x50, 0x60])
                return 0

        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(ctypes, "WinDLL", return_value=FakeIphlpapiStage1(), create=True),
        ):
            self.assertEqual(steam_attest.detect_windows_mac(), "102030405060")

        # Stage 2: GetBestInterface fails; GetAdaptersAddresses overflows once, then returns
        # 3 adapters: loopback (if_type=24), VM OUI Up, real NIC Down (oper_status=2) -> pass 1 selects it.
        class FakeIphlpapiStage2:
            def __init__(self, fail_gaa: bool = False, include_valid: bool = True):
                self.calls = 0
                self.fail_gaa = fail_gaa
                self.include_valid = include_valid

            def GetBestInterface(self, _dest, _best_if_ptr):
                return 1

            def GetAdaptersAddresses(self, _family, _flags, _reserved, buf, size_ptr):
                self.calls += 1
                if self.fail_gaa:
                    return 5
                if self.calls == 1:
                    size_ptr._obj.value = 512
                    return 111  # ERROR_BUFFER_OVERFLOW
                base = ctypes.addressof(buf)
                # Node 0 at offset 0: loopback (if_type=24) -> next at 0x80
                struct.pack_into("<Q", buf, 0x00 + 0x08, base + 0x80)
                buf[0x00 + 0x50:0x00 + 0x56] = bytes([0x10, 0x11, 0x12, 0x13, 0x14, 0x15])
                struct.pack_into("<I", buf, 0x00 + 0x58, 6)
                struct.pack_into("<I", buf, 0x00 + 0x68, 24)
                struct.pack_into("<I", buf, 0x00 + 0x6C, 1)

                # Node 1 at offset 0x80: VM OUI Up -> next at 0x100 (or 0 if no valid)
                next1 = (base + 0x100) if self.include_valid else 0
                struct.pack_into("<Q", buf, 0x80 + 0x08, next1)
                buf[0x80 + 0x50:0x80 + 0x56] = bytes([0x00, 0x50, 0x56, 0xAA, 0xBB, 0xCC])
                struct.pack_into("<I", buf, 0x80 + 0x58, 6)
                struct.pack_into("<I", buf, 0x80 + 0x68, 6)
                struct.pack_into("<I", buf, 0x80 + 0x6C, 1)

                if self.include_valid:
                    # Node 2 at offset 0x100: real NIC Down (oper_status=2) -> next 0
                    struct.pack_into("<Q", buf, 0x100 + 0x08, 0)
                    buf[0x100 + 0x50:0x100 + 0x56] = bytes([0x08, 0x11, 0x22, 0x33, 0x44, 0x55])
                    struct.pack_into("<I", buf, 0x100 + 0x58, 6)
                    struct.pack_into("<I", buf, 0x100 + 0x68, 6)
                    struct.pack_into("<I", buf, 0x100 + 0x6C, 2)
                return 0

        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(ctypes, "WinDLL", return_value=FakeIphlpapiStage2(), create=True),
        ):
            self.assertEqual(steam_attest.detect_windows_mac(), "081122334455")

        # Stage 2 with no valid adapters -> ""
        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(ctypes, "WinDLL", return_value=FakeIphlpapiStage2(include_valid=False), create=True),
        ):
            self.assertEqual(steam_attest.detect_windows_mac(), "")

        # Stage 2 when GetAdaptersAddresses fails -> ""
        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(ctypes, "WinDLL", return_value=FakeIphlpapiStage2(fail_gaa=True), create=True),
        ):
            self.assertEqual(steam_attest.detect_windows_mac(), "")

    def test_detect_host_mac_dispatches_by_platform(self):
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(steam_attest, "detect_windows_mac", return_value="winmac"),
            mock.patch.object(steam_attest, "detect_linux_mac", return_value="linmac"),
        ):
            self.assertEqual(steam_attest.detect_host_mac(), "winmac")

        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(steam_attest, "detect_windows_mac", return_value="winmac"),
            mock.patch.object(steam_attest, "detect_linux_mac", return_value="linmac"),
        ):
            self.assertEqual(steam_attest.detect_host_mac(), "linmac")

    def test_build_userdata_macos_windows_and_missing_file(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            f1 = base / "MacOS" / "Brawlhalla"
            f2 = base / "Resources" / "Init.swz"
            f1.parent.mkdir(parents=True)
            f2.parent.mkdir(parents=True)
            f1.write_bytes(b"binary-one")
            f2.write_bytes(b"binary-two")

            ud_mac = steam_attest.build_userdata(base, ["MacOS/Brawlhalla", "Resources/Init.swz"], kind="macos")
            self.assertEqual(ud_mac[:2], b"em")
            self.assertEqual(len(ud_mac), 3 + 33 * 2)
            self.assertEqual(ud_mac[2:3], b"\x01")
            self.assertEqual(ud_mac[3:35], steam_attest.sha256_word_reversed(f1))
            self.assertEqual(ud_mac[35:36], b"\x01")
            self.assertEqual(ud_mac[36:68], steam_attest.sha256_word_reversed(f2))
            self.assertEqual(ud_mac[-1:], b"\x00")

            # Windows with explicit MAC and backslash path
            ud_win = steam_attest.build_userdata(
                base, ["MacOS\\Brawlhalla", "Resources\\Init.swz"], kind="windows", mac="aabbccddeeff"
            )
            self.assertEqual(ud_win[:2], b"eW")
            self.assertEqual(len(ud_win), 3 + 33 * 2 + 2 + 12)
            self.assertEqual(ud_win[-14:-12], struct.pack(">H", 12))
            self.assertEqual(ud_win[-12:], b"aabbccddeeff")

            # Windows with mac=None calls detect_host_mac()
            with mock.patch.object(steam_attest, "detect_host_mac", return_value=""):
                ud_win_nomac = steam_attest.build_userdata(base, ["MacOS/Brawlhalla"], kind="windows")
            self.assertEqual(len(ud_win_nomac), 3 + 33 + 2)
            self.assertEqual(ud_win_nomac[-2:], b"\x00\x00")

            # Missing file raises FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                steam_attest.build_userdata(base, ["does/not/exist.swz"], kind="macos")


class CManifestIOTests(unittest.TestCase):
    def test_parse_and_rewrite_c_manifest_macos_and_windows(self):
        with tempfile.TemporaryDirectory() as td:
            c_file = Path(td) / "dopamine_steam.c"
            c_file.write_text(_make_c_manifest(MAC_SAMPLE_FILES, WIN_SAMPLE_FILES), encoding="utf-8")

            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="macos"), MAC_SAMPLE_FILES)
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="windows"), WIN_SAMPLE_FILES)

            new_mac = MAC_SAMPLE_FILES[:3]
            self.assertTrue(steam_attest.rewrite_c_manifest(new_mac, c_path=c_file, kind="macos"))
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="macos"), new_mac)
            text = c_file.read_text(encoding="utf-8")
            self.assertIn("#define DS_FILE_COUNT 3", text)
            self.assertIn(f"#define DS_UD_LEN     {3 + 33 * 3}", text)
            # Windows array untouched
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="windows"), WIN_SAMPLE_FILES)

            new_win = WIN_SAMPLE_FILES[:4]
            self.assertTrue(steam_attest.rewrite_c_manifest(new_win, c_path=c_file, kind="windows"))
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="windows"), new_win)
            text2 = c_file.read_text(encoding="utf-8")
            self.assertIn("#define DS_WIN_FILE_COUNT 4", text2)
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="macos"), new_mac)

    def test_parse_and_rewrite_c_manifest_missing_arrays_raise(self):
        with tempfile.TemporaryDirectory() as td:
            c_file = Path(td) / "empty.c"
            c_file.write_text("/* no arrays here */\n", encoding="utf-8")

            for kind in ("macos", "windows"):
                with self.assertRaises(ValueError):
                    steam_attest.parse_c_manifest(c_file, kind=kind)
                with self.assertRaises(ValueError):
                    steam_attest.rewrite_c_manifest(["a"], c_path=c_file, kind=kind)

    def test_parse_real_repo_c_manifest(self):
        mac = steam_attest.parse_c_manifest(steam_attest.C_MANIFEST, kind="macos")
        win = steam_attest.parse_c_manifest(steam_attest.C_MANIFEST, kind="windows")
        self.assertGreaterEqual(len(mac), 1)
        self.assertGreaterEqual(len(win), 1)
        self.assertEqual(mac[0], "MacOS/Brawlhalla")
        self.assertEqual(win[0], "Brawlhalla.exe")


class SymbolValidationTests(unittest.TestCase):
    def test_pe_exports_pe32_plus_pe32_and_malformed_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Valid PE32+ (64-bit) with an extra unmapped name RVA that gets skipped
            dll64 = root / "ok64.dll"
            dll64.write_bytes(
                _build_synthetic_pe(["Alpha", "Beta"], pe32_plus=True, extra_unmapped_name_rva=True)
            )
            self.assertEqual(steam_attest._pe_exports(dll64), {"Alpha", "Beta"})

            # Valid PE32 (32-bit, magic 0x10B)
            dll32 = root / "ok32.dll"
            dll32.write_bytes(_build_synthetic_pe(["Gamma"], pe32_plus=False))
            self.assertEqual(steam_attest._pe_exports(dll32), {"Gamma"})

            # Truncated names table breaks cleanly after reading available entries
            trunc_names = root / "trunc_names.dll"
            trunc_names.write_bytes(_build_synthetic_pe(["Delta"], truncate_names_table=True))
            self.assertIn("Delta", steam_attest._pe_exports(trunc_names))

            # Zero export RVA
            zero_exp = root / "zero.dll"
            zero_exp.write_bytes(_build_synthetic_pe([], zero_export_rva=True))
            self.assertEqual(steam_attest._pe_exports(zero_exp), set())

            # Unmapped export directory RVA
            unmapped_exp = root / "unmapped_exp.dll"
            unmapped_exp.write_bytes(_build_synthetic_pe(["X"], unmapped_export_dir=True))
            self.assertEqual(steam_attest._pe_exports(unmapped_exp), set())

            # Unmapped names table RVA
            unmapped_names = root / "unmapped_names.dll"
            unmapped_names.write_bytes(_build_synthetic_pe(["X"], unmapped_names_rva=True))
            self.assertEqual(steam_attest._pe_exports(unmapped_names), set())

            # Non-MZ and missing PE signature and non-existent file
            not_mz = root / "notmz.dll"
            not_mz.write_bytes(b"NO" + b"\x00" * 100)
            self.assertEqual(steam_attest._pe_exports(not_mz), set())

            bad_pe = root / "badpe.dll"
            b = bytearray(0x100)
            b[0:2] = b"MZ"
            struct.pack_into("<I", b, 0x3C, 0x40)
            b[0x40:0x44] = b"XXXX"
            bad_pe.write_bytes(bytes(b))
            self.assertEqual(steam_attest._pe_exports(bad_pe), set())

            self.assertEqual(steam_attest._pe_exports(root / "missing.dll"), set())

    def test_check_symbols_windows_dll_variants(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Complete steam_api64.dll
            full_syms = list(steam_attest.REQUIRED_WINDOWS_SYMBOLS) + [
                "SteamAPI_InitFlat",
                "SteamAPI_SteamUser_v023",
            ]
            api_ok = root / "steam_api64.dll"
            api_ok.write_bytes(_build_synthetic_pe(full_syms))
            exported, missing = steam_attest.check_symbols(api_ok)
            self.assertEqual(missing, [])
            self.assertEqual(set(exported), set(full_syms))

            # Incomplete steam_api64.dll missing Init & SteamUser variants + Shutdown
            partial = [s for s in steam_attest.REQUIRED_WINDOWS_SYMBOLS if s != "SteamAPI_Shutdown"]
            api_bad = root / "partial_api64.dll"
            api_bad.write_bytes(_build_synthetic_pe(partial))
            _, missing_bad = steam_attest.check_symbols(api_bad)
            self.assertIn("SteamAPI_Shutdown", missing_bad)
            self.assertIn("SteamAPI_InitFlat|SteamAPI_InitSafe|SteamAPI_Init", missing_bad)
            self.assertIn("SteamAPI_SteamUser_v023|SteamAPI_SteamUser_v021", missing_bad)

            # steamclient64.dll checks REQUIRED_LINUX_SYMBOLS
            client_ok = root / "steamclient64.dll"
            client_ok.write_bytes(_build_synthetic_pe(list(steam_attest.REQUIRED_LINUX_SYMBOLS)))
            _, missing_client = steam_attest.check_symbols(client_ok)
            self.assertEqual(missing_client, [])

            client_bad = root / "steamclient64_missing" / "steamclient64.dll"
            client_bad.parent.mkdir()
            client_bad.write_bytes(_build_synthetic_pe(["CreateInterface"]))
            _, missing_client_bad = steam_attest.check_symbols(client_bad)
            self.assertIn("Steam_CreateSteamPipe", missing_client_bad)

    def test_check_symbols_so_dylib_and_unknown_extension(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            so_path = root / "steamclient.so"
            so_path.write_bytes(b"elf")
            so_stdout = "\n".join(f"0000000000001000 T {s}" for s in steam_attest.REQUIRED_LINUX_SYMBOLS) + "\n\n"
            with mock.patch.object(
                subprocess, "run", return_value=subprocess.CompletedProcess(["nm"], 0, so_stdout, "")
            ) as m_run:
                exported, missing = steam_attest.check_symbols(so_path)
            self.assertEqual(missing, [])
            self.assertEqual(set(exported), set(steam_attest.REQUIRED_LINUX_SYMBOLS))
            self.assertEqual(m_run.call_args[0][0], ["nm", "-D", str(so_path)])

            # .dylib strips leading underscore
            dylib_path = root / "libsteam_api.dylib"
            dylib_path.write_bytes(b"macho")
            kept = steam_attest.REQUIRED_SYMBOLS[:-1]
            dylib_stdout = "\n".join(f"0000000000002000 T _{s}" for s in kept) + "\n   \n"
            with mock.patch.object(
                subprocess, "run", return_value=subprocess.CompletedProcess(["nm"], 0, dylib_stdout, "")
            ) as m_run:
                exported, missing = steam_attest.check_symbols(dylib_path)
            self.assertEqual(missing, [steam_attest.REQUIRED_SYMBOLS[-1]])
            self.assertIn("SteamAPI_Init", exported)
            self.assertEqual(m_run.call_args[0][0], ["nm", "-gU", str(dylib_path)])

            # Unknown suffix
            other = root / "lib.unknown"
            other.write_bytes(b"x")
            self.assertEqual(steam_attest.check_symbols(other), ([], []))


class SyncCompileAndRunToolTests(unittest.TestCase):
    def test_sync_install_missing_matching_changed_and_write_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = root / "game"
            res.mkdir()
            c_file = root / "dopamine_steam.c"
            c_file.write_text(_make_c_manifest(MAC_SAMPLE_FILES, WIN_SAMPLE_FILES[:2]), encoding="utf-8")
            info = _make_install_info(root, res)

            # No SteamAir binary
            r0 = steam_attest.sync_install(info, write=True, c_path=c_file)
            self.assertFalse(r0["ok"])
            self.assertIn("not found", r0["error"])

            # Add SteamAir.dll with WIN_SAMPLE_FILES and steam_api64.dll
            dll = res / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "Windows-x86-64" / "SteamAir.dll"
            dll.parent.mkdir(parents=True, exist_ok=True)
            dll.write_bytes(b"MZ" + b"\x00" * 64 + _encode_records(WIN_SAMPLE_FILES))

            api_dll = res / "steam_api64.dll"
            api_dll.write_bytes(_build_synthetic_pe(list(steam_attest.REQUIRED_WINDOWS_SYMBOLS) + ["SteamAPI_Init", "SteamAPI_SteamUser_v021"]))

            # Changed with write=False does not rewrite C manifest
            with mock.patch.object(steam_attest, "find_lib", return_value=api_dll):
                r1 = steam_attest.sync_install(info, write=False, c_path=c_file)
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["kind"], "windows")
            self.assertTrue(r1["changed"])
            self.assertFalse(r1["written"])
            self.assertEqual(r1["missing"], [])
            self.assertEqual(len(steam_attest.parse_c_manifest(c_file, kind="windows")), 2)

            # Changed with write=True rewrites C manifest
            with mock.patch.object(steam_attest, "find_lib", return_value=api_dll):
                r2 = steam_attest.sync_install(info, write=True, c_path=c_file)
            self.assertTrue(r2["changed"])
            self.assertTrue(r2["written"])
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="windows"), WIN_SAMPLE_FILES)

            # Now matches -> changed=False, written=False; lib=None handled cleanly
            with mock.patch.object(steam_attest, "find_lib", return_value=None):
                r3 = steam_attest.sync_install(info, write=True, c_path=c_file)
            self.assertTrue(r3["ok"])
            self.assertFalse(r3["changed"])
            self.assertFalse(r3["written"])
            self.assertIsNone(r3["lib"])
            self.assertEqual(r3["missing"], [])

    def test_compile_tool_unix_and_windows_flags(self):
        with tempfile.TemporaryDirectory() as td:
            out_bin = Path(td) / "bin" / "steam_ticket"
            unix_plat = _make_fake_platform("linux", exe_suffix="", cc="gcc")
            with (
                mock.patch.object(platforms, "current", return_value=unix_plat),
                mock.patch.object(subprocess, "run") as m_run,
            ):
                got = steam_attest.compile_tool(out=out_bin)
            self.assertEqual(got, out_bin)
            cmd = m_run.call_args[0][0]
            self.assertEqual(cmd[0], "gcc")
            self.assertIn("-ldl", cmd)
            self.assertNotIn("-liphlpapi", cmd)
            self.assertTrue(m_run.call_args[1]["check"])

            win_plat = _make_fake_platform("windows", exe_suffix=".exe", cc="x86_64-w64-mingw32-gcc")
            with (
                mock.patch.object(platforms, "current", return_value=win_plat),
                mock.patch.object(paths, "build_root", return_value=Path(td) / "build"),
                mock.patch.object(subprocess, "run") as m_run,
            ):
                got_win = steam_attest.compile_tool()
            self.assertEqual(got_win, Path(td) / "build" / "steam_ticket.exe")
            cmd_w = m_run.call_args[0][0]
            self.assertIn("-liphlpapi", cmd_w)
            self.assertIn("-lws2_32", cmd_w)
            self.assertIn("-ladvapi32", cmd_w)
            self.assertNotIn("-ldl", cmd_w)

    def test_run_tool_parsing_and_flatpak_helper_injection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tool = root / "steam_ticket"
            base = root / "game"
            helper = root / "build" / "client" / "dopamine-steam-helper"
            helper.parent.mkdir(parents=True)
            helper.write_bytes(b"#!/bin/sh\n")
            helper.chmod(0o755)

            proc = subprocess.CompletedProcess(
                [str(tool)], 0, "info: ok\nuserdata: deadbeef\nticket_len: 128\n", ""
            )
            clean_env = {k: v for k, v in os.environ.items() if k != "DOPAMINE_STEAM_HELPER"}
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(paths, "is_flatpak", return_value=True),
                mock.patch.object(paths, "build_root", return_value=root / "build"),
                mock.patch.object(os, "access", return_value=True),
                mock.patch.object(subprocess, "run", return_value=proc) as m_run,
            ):
                res = steam_attest.run_tool(tool, base, seconds=15)

            self.assertTrue(res["ok"])
            self.assertEqual(res["rc"], 0)
            self.assertEqual(res["userdata"], "deadbeef")
            self.assertEqual(res["ticket_len"], 128)
            env_passed = m_run.call_args[1]["env"]
            self.assertEqual(env_passed["DOPAMINE_BH_OFFICIAL_DIR"], str(base))
            self.assertEqual(env_passed["DOPAMINE_STEAM_HELPER"], str(helper))
            self.assertEqual(m_run.call_args[1]["timeout"], 35)

            # Non-zero exit and non-flatpak
            proc_fail = subprocess.CompletedProcess([str(tool)], 2, "", "steam not running")
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(paths, "is_flatpak", return_value=False),
                mock.patch.object(subprocess, "run", return_value=proc_fail),
            ):
                res_fail = steam_attest.run_tool(tool, base)
            self.assertFalse(res_fail["ok"])
            self.assertEqual(res_fail["rc"], 2)
            self.assertIsNone(res_fail["userdata"])
            self.assertIsNone(res_fail["ticket_len"])
            self.assertEqual(res_fail["stderr"], "steam not running")


class DoctorCLITests(unittest.TestCase):
    def _setup_windows_install(self, root: Path, files: list[str]) -> tuple[paths.InstallInfo, Path, Path]:
        res = root / "game"
        res.mkdir(parents=True, exist_ok=True)
        for rel in files:
            p = res / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(f"data:{rel}".encode("utf-8"))
        dll = res / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "Windows-x86-64" / "SteamAir.dll"
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"MZ" + b"\x00" * 64 + _encode_records(files))
        api_dll = res / "steam_api64.dll"
        api_dll.write_bytes(
            _build_synthetic_pe(list(steam_attest.REQUIRED_WINDOWS_SYMBOLS) + ["SteamAPI_InitFlat", "SteamAPI_SteamUser_v023"])
        )
        c_file = root / "dopamine_steam.c"
        c_file.write_text(_make_c_manifest(MAC_SAMPLE_FILES, files), encoding="utf-8")
        return _make_install_info(root, res), c_file, api_dll

    def test_doctor_error_paths(self):
        # 1. No installs found
        err = io.StringIO()
        with mock.patch.object(paths, "find_installs", return_value=[]), redirect_stderr(err):
            rc = steam_attest.doctor()
        self.assertEqual(rc, 1)
        self.assertIn("no Brawlhalla install found", err.getvalue())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = root / "game"
            res.mkdir()
            info = _make_install_info(root, res)

            # 2. SteamAir binary not found
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor()
            self.assertEqual(rc, 1)
            self.assertIn("SteamAir binary not found", err.getvalue())

            # 3. extract_manifest raises ValueError
            dll = res / "META-INF" / "AIR" / "extensions" / "SteamAir" / "META-INF" / "ANE" / "Windows-x86-64" / "SteamAir.dll"
            dll.parent.mkdir(parents=True, exist_ok=True)
            dll.write_bytes(b"MZ" + b"\x00" * 64)
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor()
            self.assertEqual(rc, 1)
            self.assertIn("no SteamAir attestation table found", err.getvalue())

            # 4. parse_c_manifest raises ValueError
            dll.write_bytes(b"MZ" + b"\x00" * 64 + _encode_records(["Brawlhalla.exe", "BrawlhallaAir.swf"]))
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", side_effect=ValueError("DS_WIN_FILES missing")),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor()
            self.assertEqual(rc, 1)
            self.assertIn("DS_WIN_FILES missing", err.getvalue())

            # 5. build_userdata fails (missing attested file Brawlhalla.exe)
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=["Brawlhalla.exe", "BrawlhallaAir.swf"]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor()
            self.assertEqual(rc, 1)
            self.assertIn("FAIL: attestation:", err.getvalue())

            # 6. find_lib returns None -> platform-specific expected lib name
            (res / "Brawlhalla.exe").write_bytes(b"exe")
            for plat_name, want_name in (("linux", "steamclient.so"), ("windows", "steam_api64.dll")):
                err = io.StringIO()
                with (
                    mock.patch.object(paths, "find_installs", return_value=[info]),
                    mock.patch.object(steam_attest, "parse_c_manifest", return_value=["Brawlhalla.exe", "BrawlhallaAir.swf"]),
                    mock.patch.object(steam_attest, "detect_host_mac", return_value="102030405060"),
                    mock.patch.object(steam_attest, "find_lib", return_value=None),
                    mock.patch.object(platforms, "current", return_value=_make_fake_platform(plat_name)),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(err),
                ):
                    rc = steam_attest.doctor()
                self.assertEqual(rc, 1)
                self.assertIn(want_name, err.getvalue())

            # 7. check_symbols reports missing symbols
            bad_lib = res / "steam_api64.dll"
            bad_lib.write_bytes(_build_synthetic_pe(["OnlyOne"]))
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=["Brawlhalla.exe", "BrawlhallaAir.swf"]),
                mock.patch.object(steam_attest, "detect_host_mac", return_value="102030405060"),
                mock.patch.object(steam_attest, "find_lib", return_value=bad_lib),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor()
            self.assertEqual(rc, 1)
            self.assertIn("is missing:", err.getvalue())

    def test_doctor_manifest_mismatch_pending_and_write(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = ["Brawlhalla.exe", "BrawlhallaAir.swf"]
            info, c_file, api_dll = self._setup_windows_install(root, files)
            # Make C manifest out of date
            c_file.write_text(_make_c_manifest(MAC_SAMPLE_FILES, ["Brawlhalla.exe"]), encoding="utf-8")

            # Without --write -> rc 2
            out = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "C_MANIFEST", c_file),
                mock.patch.object(steam_attest, "parse_c_manifest", side_effect=lambda kind="macos": steam_attest._array_re(kind).search(c_file.read_text("utf-8")) and ["Brawlhalla.exe"]),
                mock.patch.object(steam_attest, "detect_host_mac", return_value="102030405060"),
                mock.patch.object(steam_attest, "find_lib", return_value=api_dll),
                redirect_stdout(out),
            ):
                rc = steam_attest.doctor(write=False)
            self.assertEqual(rc, 2)
            self.assertIn("RESULT: manifest changed", out.getvalue())

            # With --write -> rewrites C manifest on disk and returns 0
            out2 = io.StringIO()
            orig_rw = steam_attest.rewrite_c_manifest
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=["Brawlhalla.exe"]),
                mock.patch.object(
                    steam_attest,
                    "rewrite_c_manifest",
                    side_effect=lambda f, kind="macos": orig_rw(f, c_path=c_file, kind=kind),
                ) as m_rw,
                mock.patch.object(steam_attest, "detect_host_mac", return_value="102030405060"),
                mock.patch.object(steam_attest, "find_lib", return_value=api_dll),
                redirect_stdout(out2),
            ):
                rc2 = steam_attest.doctor(write=True)
            self.assertEqual(rc2, 0)
            m_rw.assert_called_once_with(files, kind="windows")
            self.assertEqual(steam_attest.parse_c_manifest(c_file, kind="windows"), files)
            self.assertIn("RESULT: attestation OK", out2.getvalue())

    def test_doctor_macos_base_dir_fallback_and_build_and_ticket_flows(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # macOS install where info.resources_dir.parent does NOT have MacOS/Brawlhalla,
            # forcing fallback to info.root_dir / "Brawlhalla.app" / "Contents"
            res = root / "isolated_res"
            res.mkdir(parents=True)
            app_contents = root / "Brawlhalla.app" / "Contents"
            mac_files = ["MacOS/Brawlhalla", "Resources/BrawlhallaAir.swf"]
            for rel in mac_files:
                p = app_contents / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(f"mac:{rel}".encode("utf-8"))

            fw = (
                res / "META-INF" / "AIR" / "extensions" / "SteamAir"
                / "META-INF" / "ANE" / "MacOS-x86-64" / "SteamAir.framework"
                / "Versions" / "A" / "SteamAir"
            )
            fw.parent.mkdir(parents=True, exist_ok=True)
            fw.write_bytes(b"\xCF\xFA\xED\xFE" + _encode_records(mac_files))

            dylib = fw.parent / "libsteam_api.dylib"
            dylib.write_bytes(b"dylib")
            info = _make_install_info(root, res, kind="macos-app")
            expected_ud = steam_attest.build_userdata(app_contents, mac_files, kind="macos")

            # 1. --build + --ticket success with matching userdata
            from pipeline import build_client

            out = io.StringIO()
            err = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=mac_files),
                mock.patch.object(steam_attest, "check_symbols", return_value=(list(steam_attest.REQUIRED_SYMBOLS), [])),
                mock.patch.object(build_client, "build_all") as m_build,
                mock.patch.object(steam_attest, "compile_tool", return_value=root / "tool"),
                mock.patch.object(
                    steam_attest,
                    "run_tool",
                    return_value={"ok": True, "rc": 0, "userdata": expected_ud.hex(), "ticket_len": 240, "stdout": "", "stderr": ""},
                ),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                rc = steam_attest.doctor(game=root, build=True, ticket=True)
            self.assertEqual(rc, 0)
            m_build.assert_called_once_with(game_dir=root, force=False)
            self.assertIn("RESULT: online ticket path is ready", out.getvalue())
            self.assertEqual(err.getvalue(), "")

            # 2. --ticket success with differing userdata triggers WARN on stderr
            out2 = io.StringIO()
            err2 = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=mac_files),
                mock.patch.object(steam_attest, "check_symbols", return_value=(list(steam_attest.REQUIRED_SYMBOLS), [])),
                mock.patch.object(steam_attest, "compile_tool", return_value=root / "tool"),
                mock.patch.object(
                    steam_attest,
                    "run_tool",
                    return_value={"ok": True, "rc": 0, "userdata": "00112233", "ticket_len": 120, "stdout": "", "stderr": ""},
                ),
                redirect_stdout(out2),
                redirect_stderr(err2),
            ):
                rc2 = steam_attest.doctor(ticket=True)
            self.assertEqual(rc2, 0)
            self.assertIn("WARN: C tool userdata differs from Python userdata", err2.getvalue())

            # 3. --ticket failure returns 1
            err3 = io.StringIO()
            with (
                mock.patch.object(paths, "find_installs", return_value=[info]),
                mock.patch.object(steam_attest, "parse_c_manifest", return_value=mac_files),
                mock.patch.object(steam_attest, "check_symbols", return_value=(list(steam_attest.REQUIRED_SYMBOLS), [])),
                mock.patch.object(steam_attest, "compile_tool", return_value=root / "tool"),
                mock.patch.object(
                    steam_attest,
                    "run_tool",
                    return_value={"ok": False, "rc": 1, "userdata": None, "ticket_len": None, "stdout": "", "stderr": "ticket err"},
                ),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err3),
            ):
                rc3 = steam_attest.doctor(ticket=True)
            self.assertEqual(rc3, 1)
            self.assertIn("FAIL: no ticket", err3.getvalue())
            self.assertIn("ticket err", err3.getvalue())


if __name__ == "__main__":
    unittest.main()
