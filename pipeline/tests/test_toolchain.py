"""Tests for pipeline.toolchain SHA-256 verification and archive extraction safety."""
from __future__ import annotations

import hashlib
import io
import ssl
import tarfile
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from pipeline import toolchain


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class ToolchainSecurityTests(unittest.TestCase):
    def test_download_verifies_sha256_and_removes_part_on_mismatch(self):
        payload = b"trusted-toolchain-payload"
        good_hash = hashlib.sha256(payload).hexdigest()
        bad_hash = "0" * 64

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dst_ok = root / "tool-ok.tar.gz"
            with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(payload)):
                out = toolchain._download("https://example.invalid/tool.tar.gz", dst_ok, sha256=good_hash)
            self.assertEqual(out, dst_ok)
            self.assertEqual(dst_ok.read_bytes(), payload)

            dst_bad = root / "tool-bad.tar.gz"
            with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(payload)):
                with self.assertRaises(ValueError):
                    toolchain._download("https://example.invalid/tool.tar.gz", dst_bad, sha256=bad_hash)
            self.assertFalse(dst_bad.exists())
            self.assertFalse(dst_bad.with_suffix(dst_bad.suffix + ".part").exists())

    def test_download_ssl_verify_error_falls_back_to_curl_and_verifies_sha256(self):
        payload = b"downloaded-via-curl"
        good_hash = hashlib.sha256(payload).hexdigest()
        ssl_err = urllib.error.URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))

        def fake_run(cmd, check=False):
            out_path = Path(cmd[cmd.index("-o") + 1])
            out_path.write_bytes(payload)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dst_ok = root / "tool.zip"
            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                 mock.patch.object(toolchain, "_urlopen_certifi", return_value=None), \
                 mock.patch.object(toolchain, "_find_curl", return_value="/usr/bin/curl"), \
                 mock.patch("subprocess.run", side_effect=fake_run) as run_mock:
                out = toolchain._download("https://example.invalid/tool.zip", dst_ok, sha256=good_hash)
            self.assertEqual(out, dst_ok)
            self.assertEqual(dst_ok.read_bytes(), payload)
            self.assertEqual(run_mock.call_count, 1)

            dst_bad = root / "tool-bad.zip"
            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                 mock.patch.object(toolchain, "_urlopen_certifi", return_value=None), \
                 mock.patch.object(toolchain, "_find_curl", return_value="/usr/bin/curl"), \
                 mock.patch("subprocess.run", side_effect=fake_run):
                with self.assertRaises(ValueError):
                    toolchain._download("https://example.invalid/tool.zip", dst_bad, sha256="0" * 64)
            self.assertFalse(dst_bad.exists())

    def test_fetch_bytes_ssl_fallback_and_non_ssl_passthrough(self):
        ssl_err = urllib.error.URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))
        with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
             mock.patch.object(toolchain, "_urlopen_certifi", return_value=None), \
             mock.patch.object(toolchain, "_find_curl", return_value="/usr/bin/curl"), \
             mock.patch("subprocess.check_output", return_value=b"[]"):
            self.assertEqual(toolchain._fetch_bytes("https://example.invalid/meta"), b"[]")

        net_err = urllib.error.URLError("offline")
        with mock.patch("urllib.request.urlopen", side_effect=net_err), \
             mock.patch.object(toolchain, "_find_curl", return_value="/usr/bin/curl") as curl_mock:
            with self.assertRaises(urllib.error.URLError):
                toolchain._fetch_bytes("https://example.invalid/meta")
            curl_mock.assert_not_called()

    def test_extract_zip_strip1_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dest = root / "out"

            good_zip = root / "good.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("top/bin/haxe", b"ok")
            toolchain._extract_zip_strip1(good_zip, dest)
            self.assertEqual((dest / "bin" / "haxe").read_bytes(), b"ok")

            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("top/../../evil.txt", b"pwned")
            with self.assertRaises(ValueError):
                toolchain._extract_zip_strip1(bad_zip, dest)
            self.assertFalse((root / "evil.txt").exists())

    def test_extract_tar_strip1_rejects_traversal_and_escaping_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dest = root / "out"

            # Path traversal member
            bad_tar = root / "trav.tar.gz"
            with tarfile.open(bad_tar, "w:gz") as tf:
                data = b"pwned"
                info = tarfile.TarInfo("top/../../evil.txt")
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            with self.assertRaises(ValueError):
                toolchain._extract_tar_strip1(bad_tar, dest)
            self.assertFalse((root / "evil.txt").exists())

            # Escaping symlink member
            sym_tar = root / "sym.tar.gz"
            with tarfile.open(sym_tar, "w:gz") as tf:
                first = tarfile.TarInfo("top/ok.txt")
                first.size = 2
                tf.addfile(first, io.BytesIO(b"ok"))
                sym = tarfile.TarInfo("top/escape")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "../../etc/passwd"
                tf.addfile(sym)
            with self.assertRaises(ValueError):
                toolchain._extract_tar_strip1(sym_tar, dest)
            self.assertFalse((dest / "escape").exists())


if __name__ == "__main__":
    unittest.main()
