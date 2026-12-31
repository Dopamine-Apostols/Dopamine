"""Unit tests for engine/tools version matching, symbol porting, build staging, and workspace paths."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import types
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
for _p in (str(_ROOT), str(_ENGINE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools import (
    port_platform,
    port_version_build,
    port_version_names,
    version_match,
    workspace_paths,
)


def _body(sig: str = "() -> void", code: list[str] | None = None, exceptions: str = "[]") -> dict:
    return {"sig": sig, "code": code, "exceptions": exceptions}


def _symbol_map_payload(
    *,
    input_sha256: str = "sha-default",
    blocks: list[dict] | None = None,
) -> dict:
    if blocks is None:
        blocks = [
            {
                "index": 0,
                "classes": [[1, "_-SrcA", "class_1"]],
                "members": [
                    ["instance", 1, "method", "_-SrcM", "method_1"],
                    ["static", 1, "slot", "_-SrcV", "var_1"],
                ],
                "strings": [[10, "_-SrcStr", "const_1"]],
                "namespaces": [[20, "_-SrcNs", "namespace_1"]],
            }
        ]
    return {"input_sha256": input_sha256, "blocks": blocks}


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestWorkspacePaths(unittest.TestCase):
    _ENV_KEYS = (
        "BH_PORT_SOURCE_ROOT",
        "BH_PORT_ROOT",
        "BH_PORT_STAGE_DIR",
        "BH_PORT_VERSION",
        "BH_PORT_OUT_DIR",
    )

    def _clean_env(self, overrides: dict[str, str] | None = None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in self._ENV_KEYS}
        if overrides:
            env.update(overrides)
        return env

    def test_default_roots_and_dirs(self) -> None:
        with mock.patch.dict(os.environ, self._clean_env(), clear=True):
            expected_src = Path(workspace_paths.__file__).resolve().parents[1]
            self.assertEqual(workspace_paths.source_root(), expected_src)
            self.assertEqual(workspace_paths.work_root(), expected_src)
            self.assertEqual(workspace_paths.tools_dir(), expected_src / "tools")
            self.assertIsNone(workspace_paths.stage_dir())
            self.assertEqual(workspace_paths.port_dir(), expected_src / "port")
            self.assertEqual(workspace_paths.data_runtime_dir(), expected_src / "data" / "runtime")
            self.assertEqual(workspace_paths.default_version(), "10.11")
            self.assertEqual(
                workspace_paths.out_dir(),
                expected_src / "build" / "version-out" / "10.11",
            )
            self.assertEqual(workspace_paths.heaps_build_dir(), expected_src / "build" / "port-heaps")
            self.assertEqual(workspace_paths.game_test_dir(), expected_src / "build" / "game-test" / "port")
            self.assertEqual(workspace_paths.bifrost_build_dir(), expected_src / "build" / "bifrost")
            self.assertEqual(
                workspace_paths.default_openfl_engine(),
                expected_src / "build" / "version-out" / "10.11" / "bh-port-engine-openfl",
            )
            self.assertEqual(
                workspace_paths.default_raw_game_src(),
                expected_src / "build" / "version-out" / "10.11" / "bh-raw-game" / "src",
            )

    def test_env_overrides_and_stage_redirection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            src = base / "src_engine"
            work = base / "work_root"
            stage = base / "stage_dir"
            out = base / "custom_out"
            env = self._clean_env(
                {
                    "BH_PORT_SOURCE_ROOT": str(src),
                    "BH_PORT_ROOT": str(work),
                    "BH_PORT_STAGE_DIR": str(stage),
                    "BH_PORT_VERSION": "11.01.36",
                    "BH_PORT_OUT_DIR": str(out),
                }
            )
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(workspace_paths.source_root(), src)
                self.assertEqual(workspace_paths.work_root(), work)
                self.assertEqual(workspace_paths.tools_dir(), src / "tools")
                self.assertEqual(workspace_paths.stage_dir(), stage)
                self.assertEqual(workspace_paths.port_dir(), stage / "port")
                self.assertEqual(workspace_paths.data_runtime_dir(), stage / "data" / "runtime")
                self.assertEqual(workspace_paths.default_version(), "11.01.36")
                # None uses BH_PORT_OUT_DIR; explicit version ignores BH_PORT_OUT_DIR
                self.assertEqual(workspace_paths.out_dir(), out)
                self.assertEqual(
                    workspace_paths.out_dir("10.12"),
                    work / "build" / "version-out" / "10.12",
                )
                self.assertEqual(
                    workspace_paths.heaps_build_dir(),
                    work / "build" / "port-heaps-11.01.36",
                )
                self.assertEqual(
                    workspace_paths.game_test_dir(),
                    work / "build" / "game-test" / "port-11.01.36",
                )
                self.assertEqual(
                    workspace_paths.bifrost_build_dir(),
                    work / "build" / "bifrost-11.01.36",
                )

    def test_storage_naming_across_versions(self) -> None:
        with mock.patch.dict(os.environ, self._clean_env(), clear=True):
            # 10.11 baseline
            self.assertEqual(workspace_paths.storage_version("10.11"), "10.11")
            self.assertEqual(workspace_paths.storage_folder_name("10.11"), "BhPort")
            self.assertEqual(workspace_paths.storage_prefix("10.11"), "bhport_")
            self.assertEqual(workspace_paths.smoke_dir_name("10.11"), "bh-port-smoke")
            # 11.x pins to SAVES_VERSION ("11.00")
            self.assertEqual(workspace_paths.storage_version("11.04.99"), workspace_paths.SAVES_VERSION)
            self.assertEqual(workspace_paths.storage_folder_name("11.04.99"), "BhPort-11.00")
            self.assertEqual(workspace_paths.storage_prefix("11.04.99"), "bhport1100_")
            self.assertEqual(workspace_paths.smoke_dir_name("11.04.99"), "bh-port-smoke-11.00")
            # Other 10.x truncates to major.minor
            self.assertEqual(workspace_paths.storage_version("10.12.7"), "10.12")
            self.assertEqual(workspace_paths.storage_folder_name("10.12.7"), "BhPort-10.12")
            self.assertEqual(workspace_paths.storage_prefix("10.12.7"), "bhport1012_")
            self.assertEqual(workspace_paths.smoke_dir_name("10.12.7"), "bh-port-smoke-10.12")

    def test_checked_output_valid_escape_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            allowed = Path(td).resolve() / "allowed"
            allowed.mkdir()
            good = allowed / "sub" / "file.txt"
            self.assertEqual(workspace_paths.checked_output(good, allowed), good.absolute())

            # Outside allowed directory
            outside = allowed.parent / "other" / "file.txt"
            with self.assertRaisesRegex(ValueError, "Output must remain under"):
                workspace_paths.checked_output(outside, allowed)

            # Parent traversal escaping allowed
            traversal = allowed / ".." / "escape.txt"
            with self.assertRaisesRegex(ValueError, "Output must remain under"):
                workspace_paths.checked_output(traversal, allowed)

            # Symlink inside allowed pointing to valid target inside allowed is still rejected
            real_sub = allowed / "real"
            real_sub.mkdir()
            link_sub = allowed / "link_sub"
            try:
                os.symlink(real_sub, link_sub)
            except OSError:
                self.skipTest("symlinks unavailable in this environment")
            with self.assertRaisesRegex(ValueError, "Output path contains a link"):
                workspace_paths.checked_output(link_sub / "out.txt", allowed)


class TestVersionMatchCore(unittest.TestCase):
    def test_key_parts_valid_and_invalid(self) -> None:
        self.assertEqual(
            version_match.key_parts("_-ClsA/i/method _-M1"),
            ("_-ClsA", "i", "method", "_-M1"),
        )
        self.assertEqual(
            version_match.key_parts("Hero/s/getter health#2++"),
            ("Hero", "s", "getter", "health"),
        )
        self.assertEqual(
            version_match.key_parts("_-Cls/i/setter _-Val#0"),
            ("_-Cls", "i", "setter", "_-Val"),
        )
        self.assertIsNone(version_match.key_parts("invalid-key"))
        self.assertIsNone(version_match.key_parts("Cls/x/method foo"))
        self.assertIsNone(version_match.key_parts("Cls/i/slot foo"))

    def test_body_text_known_text_and_fingerprint(self) -> None:
        b1 = _body("(_-T1) -> _-T2", ["getlex _-T1", "callpropvoid _-M1"], "[]")
        b2 = _body("(_-X1) -> _-X2", ["getlex _-X1", "callpropvoid _-N1"], "[]")
        self.assertEqual(version_match.body_text(b1), "(§) -> §\ngetlex §\ncallpropvoid §\n[]")
        self.assertEqual(version_match.fingerprint(b1), version_match.fingerprint(b2))

        translated = version_match.body_text(b1, translate={"_-T1": "_-X1"})
        self.assertEqual(translated, "(_-X1) -> §\ngetlex _-X1\ncallpropvoid §\n[]")

        known = version_match.known_text(b2, {"_-X1"})
        self.assertEqual(known, translated)

        raw = version_match.body_text_raw(_body("() -> void", None, "[]"))
        self.assertEqual(raw, "() -> void\n[]")

    def test_fresh_pattern_detects_new_real_classes(self) -> None:
        src = {"_-OldCls/i/method _-M": _body(), "Shared/i/method run": _body()}
        dst_same = {"_-NewCls/i/method _-N": _body(), "Shared/i/method run": _body()}
        self.assertIs(version_match.fresh_pattern(src, dst_same), version_match.OBF)

        dst_fresh = {
            "FreshHero/i/method _-N": _body(),
            "Shared/i/method run": _body(),
        }
        pat = version_match.fresh_pattern(src, dst_fresh)
        self.assertIsNot(pat, version_match.OBF)
        self.assertEqual(pat.findall("getlex FreshHero call _-Ab1 NotFreshHero"), ["FreshHero", "_-Ab1"])

    def test_zip_votes_and_resolve_uniqueness(self) -> None:
        votes: dict[str, Counter] = {}
        # Mismatched line count is ignored
        version_match.zip_votes(_body("() -> void", ["a _-A1"]), _body("() -> void", ["a _-B1", "nop"]), votes)
        self.assertEqual(votes, {})

        votes = {"_-A1": Counter(), "_-A2": Counter()}
        a = _body("(_-A1) -> void", ["push _-A1", "diff _-A1", "pop _-A2"])
        b = _body("(_-B1) -> void", ["push _-B1", "other _-B2", "pop _-B9"])
        version_match.zip_votes(a, b, votes)
        # sig matches (1) + push line matches (1) = 2; diff/other skeleton mismatch skipped
        self.assertEqual(votes["_-A1"]["_-B1"], 2)
        self.assertNotIn("_-B2", votes["_-A1"])
        self.assertEqual(votes["_-A2"]["_-B9"], 1)

        # resolve enforces min_votes, share, and 1-to-1 target uniqueness
        conflict_votes = {
            "_-X1": Counter({"_-T": 5}),
            "_-X2": Counter({"_-T": 3}),  # loses _-T to _-X1
            "_-X3": Counter({"_-U": 2, "_-V": 2}),  # 0.5 < 0.6 share -> rejected
            "_-X4": Counter({"_-W": 1}),  # below min_votes=2 -> rejected
            "_-X5": Counter({"_-Z": 3, "_-Q": 1}),  # 0.75 >= 0.6 -> accepted
        }
        self.assertEqual(version_match.resolve(conflict_votes), {"_-X1": "_-T", "_-X5": "_-Z"})

    def test_match_end_to_end_fp_iterative_opcodes_changed_and_unanimous(self) -> None:
        # 1. Seed method with unique fingerprint establishes _-ClsA -> _-ClsB and _-SeedM -> _-SeedN
        #    and votes for _-FieldA -> _-FieldB (repeated twice so votes >= 2)
        seed_src = _body(
            "(_-ClsA) -> void",
            ["getlex _-FieldA", "setlocal1", "getlex _-FieldA", "returnvoid"],
        )
        seed_dst = _body(
            "(_-ClsB) -> void",
            ["getlex _-FieldB", "setlocal1", "getlex _-FieldB", "returnvoid"],
        )

        # 2. Two methods with IDENTICAL fingerprints in src & dst, disambiguated in round 2
        #    using the known mapping _-FieldA -> _-FieldB (known_text == body_text).
        dup1_src = _body("() -> int", ["getlex _-FieldA", "callprop _-HelperA", "returnvalue"])
        dup2_src = _body("() -> int", ["getlex _-OtherA", "callprop _-OtherHA", "returnvalue"])
        dup1_dst = _body("() -> int", ["getlex _-FieldB", "callprop _-HelperB", "returnvalue"])
        dup2_dst = _body("() -> int", ["getlex _-OtherB", "callprop _-OtherHB", "returnvalue"])

        # 3. Method paired via pair_by_opcodes (different constant literal so fingerprint differs,
        #    >= 8 opcodes, unique opcode sequence within class).
        ops_src = _body(
            "() -> void",
            [
                "getlocal0",
                "pushscope",
                "pushint 10",
                "getlex _-OpSymA",
                "getlex _-OpSymA",
                "setlocal1",
                "getlocal1",
                "pop",
                "returnvoid",
            ],
        )
        ops_dst = _body(
            "() -> void",
            [
                "getlocal0",
                "pushscope",
                "pushint 99",
                "getlex _-OpSymB",
                "getlex _-OpSymB",
                "setlocal1",
                "getlocal1",
                "pop",
                "returnvoid",
            ],
        )

        # 4. Changed method (real name "update" on mapped class): body changed slightly,
        #    so not paired by fp/text/opcodes, picked up by changed_pairs + aligned_votes + resolve_unanimous
        chg_src = _body(
            "() -> void",
            [
                "pushbyte 1",
                "getlex _-FieldA",
                "callprop _-AlignedA",
                "setlocal2",
                "returnvoid",
            ],
        )
        chg_dst = _body(
            "() -> void",
            [
                "pushbyte 1",
                "pushbyte 2",  # extra line prevents exact match / opcode match
                "getlex _-FieldB",
                "callprop _-AlignedB",
                "setlocal2",
                "returnvoid",
            ],
        )

        src = {
            "_-ClsA/i/method _-SeedM": seed_src,
            "_-ClsA/i/method _-Dup1": dup1_src,
            "_-ClsA/i/method _-Dup2": dup2_src,
            "_-ClsA/i/method _-OpM": ops_src,
            "_-ClsA/i/method update": chg_src,
            "_-ClsA/s/getter onlyInSrc": _body("() -> int", ["pushbyte 1", "returnvalue"]),
            "unparsed_key": _body("() -> void", ["nop"]),
        }
        dst = {
            "_-ClsB/i/method _-SeedN": seed_dst,
            "_-ClsB/i/method _-Dup1B": dup1_dst,
            "_-ClsB/i/method _-Dup2B": dup2_dst,
            "_-ClsB/i/method _-OpMB": ops_dst,
            "_-ClsB/i/method update": chg_dst,
        }

        names, pairs = version_match.match(src, dst)
        self.assertEqual(pairs["_-ClsA/i/method _-SeedM"], "_-ClsB/i/method _-SeedN")
        self.assertEqual(pairs["_-ClsA/i/method _-Dup1"], "_-ClsB/i/method _-Dup1B")
        self.assertEqual(pairs["_-ClsA/i/method _-OpM"], "_-ClsB/i/method _-OpMB")
        self.assertEqual(names["_-ClsA"], "_-ClsB")
        self.assertEqual(names["_-FieldA"], "_-FieldB")
        self.assertEqual(names["_-HelperA"], "_-HelperB")
        self.assertEqual(names["_-OpSymA"], "_-OpSymB")
        self.assertEqual(names["_-AlignedA"], "_-AlignedB")

    def test_aligned_votes_and_resolve_unanimous_edge_cases(self) -> None:
        # Block shorter than MIN_ALIGNED (3) must not vote; known tokens must not re-vote
        a = _body("() -> void", ["getlex _-KnownA", "call _-ShortA", "diff_a"])
        b = _body("() -> void", ["getlex _-KnownB", "call _-ShortB", "diff_b"])
        votes: dict[str, Counter] = {"_-ShortA": Counter()}
        version_match.aligned_votes(a, b, votes, {"_-KnownA": "_-KnownB"})
        # sig + 2 lines = 3 matching lines -> votes for _-ShortA, ignores _-KnownA
        self.assertEqual(votes["_-ShortA"]["_-ShortB"], 1)
        self.assertNotIn("_-KnownA", votes)

        # resolve_unanimous rejects shared claims, multi-choice counters, and taken targets
        u_votes = {
            "_-Unique": Counter({"_-TargetU": 1}),
            "_-Clash1": Counter({"_-Shared": 1}),
            "_-Clash2": Counter({"_-Shared": 1}),
            "_-Multi": Counter({"_-M1": 1, "_-M2": 1}),
            "_-TakenSrc": Counter({"_-AlreadyTaken": 1}),
            "_-AlreadyMapped": Counter({"_-Other": 1}),
        }
        res = version_match.resolve_unanimous(
            u_votes,
            {"_-AlreadyMapped": "_-AlreadyTaken"},
        )
        self.assertEqual(res, {"_-AlreadyMapped": "_-AlreadyTaken", "_-Unique": "_-TargetU"})

    def test_changed_pairs_and_pair_by_opcodes_guards(self) -> None:
        # changed_pairs skips paired keys, unparseable keys, and unmapped obf parts
        src = {
            "_-C1/i/method run": _body(),
            "_-C1/i/method _-Unknown": _body(),
            "RealCls/i/method tick": _body(),
            "badkey": _body(),
        }
        dst = {
            "_-C2/i/method run": _body(),
            "RealCls/i/method tick": _body(),
        }
        out = version_match.changed_pairs(src, dst, {"RealCls/i/method tick": "RealCls/i/method tick"}, {"_-C1": "_-C2"})
        self.assertEqual(out, {"_-C1/i/method run": "_-C2/i/method run"})

        # pair_by_opcodes ignores methods shorter than MIN_OPCODES (8)
        short = _body("() -> void", ["nop"] * 7)
        dst_by_class = {("RealCls", "i", "method"): ["RealCls/i/method _-B"]}
        pairs: dict[str, str] = {}
        added = version_match.pair_by_opcodes(
            {"RealCls/i/method _-A": short},
            {"RealCls/i/method _-B": short},
            pairs,
            {},
            dst_by_class,
        )
        self.assertEqual(added, 0)
        self.assertEqual(pairs, {})

    def test_packets_and_traits_matching(self) -> None:
        # packet_target without anchors returns n directly
        self.assertEqual(version_match.packet_target([], 7, {7}, {7}), 7)
        # With anchors: contiguous range with matching delta interpolates
        anchors = [(10, 20), (13, 23)]
        self.assertEqual(
            version_match.packet_target(anchors, 11, {10, 11, 12, 13}, {20, 21, 22, 23}),
            21,
        )
        # Outside anchors -> None
        self.assertIsNone(version_match.packet_target(anchors, 5, {5, 10, 13}, {15, 20, 23}))
        self.assertIsNone(version_match.packet_target(anchors, 15, {10, 13, 15}, {20, 23, 25}))
        # Non-contiguous or mismatched span -> None
        self.assertIsNone(version_match.packet_target([(10, 20), (13, 24)], 11, {10, 11, 12, 13}, {20, 21, 22, 23, 24}))
        self.assertIsNone(version_match.packet_target(anchors, 11, {10, 11, 13}, {20, 21, 22, 23}))

        # match_packets interpolates _-P11 -> _-Q21, skips real names, already mapped, ambiguous, and taken
        src_pkts = {"_-P10": 10, "_-P11": 11, "_-P12": 12, "_-P13": 13, "RealPkt": 11}
        dst_pkts = {"_-Q20": 20, "_-Q21": 21, "_-Q22a": 22, "_-Q22b": 22, "_-Q23": 23}
        names = {"_-P10": "_-Q20", "_-P13": "_-Q23"}
        found = version_match.match_packets(src_pkts, dst_pkts, names)
        self.assertEqual(found, {"_-P11": "_-Q21"})

        # apply_packets overrides conflicting target claims
        applied = version_match.apply_packets({"_-Old": "_-Q21", "_-Keep": "_-K"}, {"_-P11": "_-Q21"})
        self.assertEqual(applied, {"_-Keep": "_-K", "_-P11": "_-Q21"})

        # class_traits + match_traits
        sym_a = _symbol_map_payload(
            blocks=[
                {
                    "index": 0,
                    "classes": [[1, "_-CA", "class_1"], [2, "RealBad", "RealBad"], [3, "ShapeDiff", "ShapeDiff"]],
                    "members": [
                        ["instance", 1, "method", "knownReal", "knownReal"],
                        ["instance", 1, "slot", "_-TraitA", "var_1"],
                        ["static", 1, "slot", "_-TraitAmb", "var_2"],
                        ["other", 1, "slot", "_-Ignored", "var_9"],
                        ["instance", 2, "method", "anchor", "anchor"],
                        ["instance", 2, "slot", "_-Mismatch", "var_3"],
                        ["instance", 3, "slot", "_-OnlyShape", "var_4"],
                    ],
                }
            ]
        )
        sym_b = _symbol_map_payload(
            blocks=[
                {
                    "index": 0,
                    "classes": [[1, "_-CB", "class_9"], [2, "RealBad", "RealBad"]],
                    "members": [
                        ["instance", 1, "method", "knownReal", "knownReal"],
                        ["instance", 1, "slot", "_-TraitB", "var_9"],
                        ["static", 1, "slot", "_-TraitB2", "var_8"],
                        ["instance", 2, "method", "differentAnchor", "differentAnchor"],
                        ["instance", 2, "slot", "_-MismatchB", "var_7"],
                    ],
                }
            ]
        )
        traits_a = version_match.class_traits(sym_a)
        traits_b = version_match.class_traits(sym_b)
        self.assertEqual(len(traits_a["_-CA"]), 3)
        matched = version_match.match_traits(traits_a, traits_b, {"_-CA": "_-CB"})
        self.assertEqual(matched, {"_-TraitA": "_-TraitB", "_-TraitAmb": "_-TraitB2"})

    def test_swf_digest_and_match_versions_cache_and_enrichment(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            swf_a = root / "versions" / "10.11" / "BrawlhallaAir.swf"
            swf_b = root / "versions" / "11.01" / "BrawlhallaAir.swf"
            swf_a.parent.mkdir(parents=True)
            swf_b.parent.mkdir(parents=True)
            swf_a.write_bytes(b"SWF-A-BYTES")
            swf_b.write_bytes(b"SWF-B-BYTES")
            sha_a = hashlib.sha256(b"SWF-A-BYTES").hexdigest()
            sha_b = hashlib.sha256(b"SWF-B-BYTES").hexdigest()

            sym_a_path = root / "client" / "symbols" / "10.11.json"
            sym_b_path = root / "client" / "symbols" / "11.01.json"

            # swf_digest reads swf when present, falls back to symbol_map, raises if neither
            self.assertEqual(version_match.swf_digest(swf_a, sym_a_path), sha_a)
            missing_swf = root / "versions" / "9.99" / "BrawlhallaAir.swf"
            fallback_sym = _write_json(root / "client" / "symbols" / "9.99.json", {"input_sha256": "fallback-sha"})
            self.assertEqual(version_match.swf_digest(missing_swf, fallback_sym), "fallback-sha")
            with self.assertRaises(FileNotFoundError):
                version_match.swf_digest(missing_swf, root / "client" / "symbols" / "nope.json")

            # Symbol maps + packet maps for enrichment
            _write_json(
                sym_a_path,
                _symbol_map_payload(
                    input_sha256=sha_a,
                    blocks=[
                        {
                            "index": 0,
                            "classes": [[1, "_-CA", "class_1"]],
                            "members": [
                                ["instance", 1, "method", "anchor", "anchor"],
                                ["instance", 1, "slot", "_-TraitSrc", "var_1"],
                            ],
                        }
                    ],
                ),
            )
            _write_json(
                sym_b_path,
                _symbol_map_payload(
                    input_sha256=sha_b,
                    blocks=[
                        {
                            "index": 0,
                            "classes": [[1, "_-CB", "class_2"]],
                            "members": [
                                ["instance", 1, "method", "anchor", "anchor"],
                                ["instance", 1, "slot", "_-TraitDst", "var_2"],
                            ],
                        }
                    ],
                ),
            )
            _write_json(
                root / "client" / "symbols" / "10.11.packets.json",
                {"swf_sha256": sha_a, "packets": {"_-PktSrc": 5}, "handlers": {"_-HdlSrc": 1}},
            )
            _write_json(
                root / "client" / "symbols" / "11.01.packets.json",
                {"swf_sha256": sha_b, "packets": {"_-PktDst": 5}, "handlers": {"_-HdlDst": 1}},
            )

            # Fake compare_methods module so no real SWF parsing occurs
            fake_cm = types.ModuleType("tools.compare_methods")
            fake_cm.swf_blocks = mock.Mock(side_effect=lambda p: p.name)
            fake_cm.collect = mock.Mock(
                side_effect=[
                    {"_-CA/i/method _-MA": _body("(_-CA) -> void", ["getlex _-CA", "returnvoid"])},
                    {"_-CB/i/method _-MB": _body("(_-CB) -> void", ["getlex _-CB", "returnvoid"])},
                ]
            )
            with mock.patch.dict(sys.modules, {"tools.compare_methods": fake_cm}):
                names, pairs = version_match.match_versions("10.11", "11.01", root=root)
                self.assertEqual(names["_-CA"], "_-CB")
                self.assertEqual(names["_-TraitSrc"], "_-TraitDst")
                self.assertEqual(names["_-PktSrc"], "_-PktDst")
                self.assertEqual(names["_-HdlSrc"], "_-HdlDst")
                self.assertEqual(pairs["_-CA/i/method _-MA"], "_-CB/i/method _-MB")
                self.assertEqual(fake_cm.collect.call_count, 2)

                # Cache file created; deleting SWFs should still succeed via cache + symbol_map digests!
                cache = root / "build" / "version-match" / "10.11_to_11.01.json"
                self.assertTrue(cache.exists())
                swf_a.unlink()
                swf_b.unlink()
                fake_cm.collect.reset_mock()
                names_cached, pairs_cached = version_match.match_versions("10.11", "11.01", root=root)
                self.assertEqual(fake_cm.collect.call_count, 0)
                self.assertEqual(names_cached, names)
                self.assertEqual(pairs_cached, pairs)

                # Stale algorithm in cache + missing SWF raises FileNotFoundError
                stale = json.loads(cache.read_text(encoding="utf-8"))
                stale["algorithm"] = version_match.ALGORITHM - 1
                cache.write_text(json.dumps(stale), encoding="utf-8")
                with self.assertRaisesRegex(FileNotFoundError, "no cached match"):
                    version_match.match_versions("10.11", "11.01", root=root)


class TestPortPlatform(unittest.TestCase):
    def _setup_workspace(self, root: Path) -> None:
        _write_json(
            root / "client" / "symbols" / "10.11.json",
            _symbol_map_payload(
                blocks=[
                    {
                        "index": 0,
                        "classes": [
                            [1, "_-SrcCls", "class_1"],
                            [2, "_-srccls", "class_2"],  # case-collision in same block -> suffix "_"
                            [3, "RealCls", "RealCls"],
                            [4, "_-MissingDst", "class_4"],
                        ],
                        "members": [
                            ["instance", 1, "method", "_-SrcMeth", "method_10"],
                            ["instance", 1, "method", "_-UnmappedMeth", "method_11"],
                            ["instance", 1, "method", "_-NoDstRenamed", "method_12"],
                            ["instance", 3, "method", "realMeth", "realMeth"],
                        ],
                        "strings": [[1, "_-SrcStr", "const_5"]],
                        "namespaces": [[2, "_-SrcNs", "namespace_3"]],
                    }
                ]
            ),
        )
        _write_json(
            root / "client" / "symbols" / "11.01.json",
            _symbol_map_payload(
                blocks=[
                    {
                        "index": 2,
                        "classes": [
                            [1, "_-DstCls", "class_91"],
                            [2, "_-dstcls", "class_92"],
                            [3, "RealCls", "RealCls"],
                        ],
                        "members": [
                            ["instance", 1, "method", "_-DstMeth", "method_90"],
                            ["instance", 3, "method", "realMeth", "realMeth"],
                        ],
                        "strings": [[1, "_-DstStr", "const_95"]],
                        "namespaces": [[2, "_-DstNs", "namespace_93"]],
                    }
                ]
            ),
        )
        _write_json(
            root / "client" / "symbols" / "11.01.aliases.json",
            {"aliases": [{"renamed": "pkg.class_91", "alias": "AliasedHero"}]},
        )

    def test_symbol_map_loading_collisions_and_missing_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._setup_workspace(root)
            with mock.patch.object(port_platform, "ROOT", root):
                with self.assertRaisesRegex(port_platform.PortError, "missing"):
                    port_platform.SymbolMap("9.99")

                sm = port_platform.SymbolMap("10.11")
                self.assertEqual(sm.to_original["class_1"], "_-SrcCls")
                self.assertEqual(sm.to_renamed["_-SrcCls"], "class_1")
                self.assertEqual(sm.to_original["const_5"], "_-SrcStr")
                self.assertEqual(sm.to_original["namespace_3"], "_-SrcNs")
                # Case-insensitive collision adds underscore suffix
                self.assertEqual(sm.file["_-SrcCls"], "_-SrcCls")
                self.assertEqual(sm.file["_-srccls"], "_-srccls_")
                self.assertEqual(sm.block["_-SrcCls"], 0)

                aliases = port_platform.target_aliases("11.01")
                self.assertEqual(aliases, {"class_91": "AliasedHero"})
                self.assertEqual(port_platform.aliased("class_91", aliases), "AliasedHero")
                self.assertEqual(port_platform.aliased("class_92", aliases), "class_92")
                self.assertEqual(port_platform.target_aliases("10.11"), {})

    def test_porter_translations_and_failure_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._setup_workspace(root)
            with mock.patch.object(port_platform, "ROOT", root):
                src = port_platform.SymbolMap("10.11")
                dst = port_platform.SymbolMap("11.01")
                names = {
                    "_-SrcCls": "_-DstCls",
                    "_-srccls": "_-dstcls",
                    "_-SrcMeth": "_-DstMeth",
                    "_-NoDstRenamed": "_-GhostDst",
                    "_-MissingDst": "_-AbsentInDst",
                }
                porter = port_platform.Porter(src, dst, names)

                # Successful FFDec and real names
                self.assertEqual(porter.ffdec("class_1"), "class_91")
                self.assertEqual(porter.ffdec("method_10"), "method_90")
                self.assertEqual(porter.ffdec("realMeth"), "realMeth")

                # Failure branches in ffdec
                self.assertEqual(porter.ffdec("class_999"), "class_999")
                self.assertIn("not an FFDec name", porter.missing["class_999"])
                self.assertEqual(porter.ffdec("method_11"), "method_11")
                self.assertIn("has no match", porter.missing["method_11"])
                self.assertEqual(porter.ffdec("method_12"), "method_12")
                self.assertIn("target's symbol map lacks", porter.missing["method_12"])

                # Obfuscated success and failure
                self.assertEqual(porter.obfuscated("_-SrcCls"), "_-DstCls")
                self.assertEqual(porter.obfuscated("_-Unknown"), "_-Unknown")
                self.assertIn("no match", porter.missing["_-Unknown"])

                # class_file with suffixed stem, real class, and missing target block
                m_suff = port_platform.MOD_NAME.search("block-0/_-srccls_.class.asasm")
                assert m_suff is not None
                self.assertEqual(porter.class_file(m_suff), "block-2/_-dstcls_.class.asasm")

                m_real = port_platform.MOD_NAME.search("block-0/RealCls.class.asasm")
                assert m_real is not None
                self.assertEqual(porter.class_file(m_real), "block-2/RealCls.class.asasm")

                m_miss = port_platform.MOD_NAME.search("block-0/_-MissingDst.class.asasm")
                assert m_miss is not None
                self.assertEqual(porter.class_file(m_miss), "block-0/_-MissingDst.class.asasm")
                self.assertIn("isn't in the target's symbol map", porter.missing["block-0/_-MissingDst.class.asasm"])

    def test_port_tree_port_and_cli_main(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._setup_workspace(root)
            # Create src/platform and src/mods trees including binary file and patches.json
            plat_as = root / "src" / "platform" / "Hook.as"
            plat_as.parent.mkdir(parents=True)
            plat_as.write_text("var x:class_1 = method_10();", encoding="utf-8")
            (root / "src" / "platform" / "patches.json").write_text('{"anchor": "_-SrcMeth"}', encoding="utf-8")
            (root / "src" / "platform" / "icon.bin").write_bytes(b"\x00\x01class_1")

            mod_file = root / "src" / "mods" / "mod.asasm"
            mod_file.parent.mkdir(parents=True)
            mod_file.write_text('include "block-0/_-SrcCls.class.asasm"\ngetlex _-SrcMeth\n', encoding="utf-8")

            names = {"_-SrcCls": "_-DstCls", "_-SrcMeth": "_-DstMeth"}

            with (
                mock.patch.object(port_platform, "ROOT", root),
                mock.patch.object(version_match, "match_versions", return_value=(names, {})),
            ):
                # Pre-create output dir to exercise rmtree overwrite branch
                out_dir = root / "custom-port-out"
                (out_dir / "platform").mkdir(parents=True)
                (out_dir / "platform" / "stale.txt").write_text("old", encoding="utf-8")

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = port_platform.main(["--from", "10.11", "--to", "11.01", "--out", str(out_dir)])
                self.assertEqual(rc, 0)
                self.assertFalse((out_dir / "platform" / "stale.txt").exists())
                # Aliased class_91 -> AliasedHero
                self.assertEqual(
                    (out_dir / "platform" / "Hook.as").read_text(encoding="utf-8"),
                    "var x:AliasedHero = method_90();",
                )
                self.assertEqual(
                    (out_dir / "platform" / "patches.json").read_text(encoding="utf-8"),
                    '{"anchor": "_-DstMeth"}',
                )
                # Binary file untouched
                self.assertEqual((out_dir / "platform" / "icon.bin").read_bytes(), b"\x00\x01class_1")
                self.assertEqual(
                    (out_dir / "mods" / "mod.asasm").read_text(encoding="utf-8"),
                    'include "block-2/_-DstCls.class.asasm"\ngetlex _-DstMeth\n',
                )
                port_txt = (out_dir / "PORT.txt").read_text(encoding="utf-8")
                self.assertIn("not translated: 0", port_txt)

                # Unmapped name triggers exit code 1 and prints missing
                plat_as.write_text("var x:class_1 = method_11();", encoding="utf-8")
                buf_miss = io.StringIO()
                with redirect_stdout(buf_miss):
                    rc_miss = port_platform.main(["--from", "10.11", "--to", "11.01"])
                self.assertEqual(rc_miss, 1)
                self.assertIn("not translated method_11", buf_miss.getvalue())
                self.assertTrue((root / "build" / "port-11.01" / "PORT.txt").exists())

                # PortError triggers exit code 1 on stderr
                err_buf = io.StringIO()
                with redirect_stderr(err_buf):
                    rc_err = port_platform.main(["--from", "10.11", "--to", "9.99"])
                self.assertEqual(rc_err, 1)
                self.assertIn("port_platform FAILED", err_buf.getvalue())


class TestPortVersionNames(unittest.TestCase):
    def _write_basic_symbols(self, root: Path, ver: str, cls_orig: str, cls_ren: str, m_orig: str, m_ren: str) -> None:
        _write_json(
            root / "client" / "symbols" / f"{ver}.json",
            _symbol_map_payload(
                blocks=[
                    {
                        "index": 0,
                        "classes": [[1, cls_orig, cls_ren]],
                        "members": [
                            ["instance", 1, "method", m_orig, m_ren],
                            ["instance", 1, "method", "realHelper", "realHelper"],
                        ],
                    }
                ]
            ),
        )

    def test_version_key_via_version_table_and_matched_names(self) -> None:
        self.assertEqual(port_version_names.version_key("11.01.36"), (11, 1, 36))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "build" / "version-names"
            self._write_basic_symbols(root, "10.11", "_-A1", "class_1", "_-M1", "method_1")
            self._write_basic_symbols(root, "10.12", "_-A2", "class_2", "_-M2", "method_2")
            self._write_basic_symbols(root, "11.01", "_-A3", "class_3", "_-M3", "method_3")
            # 10.13 has symbol json but NO swf, so must not be selected by via_version
            self._write_basic_symbols(root, "10.13", "_-A4", "class_4", "_-M4", "method_4")

            swf_1012 = root / "versions" / "10.12" / "BrawlhallaAir.swf"
            swf_1012.parent.mkdir(parents=True)
            swf_1012.write_bytes(b"swf")

            with (
                mock.patch.object(port_version_names, "ROOT", root),
                mock.patch.object(port_version_names, "OUT", out),
                mock.patch.object(port_platform, "ROOT", root),
            ):
                self.assertEqual(port_version_names.via_version("10.11", "11.01"), "10.12")
                self.assertIsNone(port_version_names.via_version("10.11", "10.12"))

                # table_names returns {} when file missing, and loads unmapped obf pairs when present
                self.assertEqual(port_version_names.table_names("10.11", "10.12", {}), {})
                port_version_names.save_map(
                    out / "10.11_to_10.12.json",
                    "10.11",
                    "10.12",
                    {"class_1": "class_2", "method_1": "method_2"},
                    {},
                )
                self.assertEqual(
                    port_version_names.table_names("10.11", "10.12", {"_-A1": "_-A2"}),
                    {"_-M1": "_-M2"},
                )

                # matched_names chains 10.11 -> 10.12 -> 11.01 via 10.12
                def fake_match(src: str, dst: str, root: Path | None = None):
                    if (src, dst) == ("10.11", "11.01"):
                        return ({"_-A1": "_-A3"}, {})
                    if (src, dst) == ("10.11", "10.12"):
                        return ({"_-A1": "_-A2"}, {})  # _-M1 -> _-M2 comes from table_names!
                    if (src, dst) == ("10.12", "11.01"):
                        return ({"_-A2": "_-A3", "_-M2": "_-M3"}, {})
                    return ({}, {})

                with mock.patch.object(version_match, "match_versions", side_effect=fake_match):
                    res = port_version_names.matched_names("10.11", "11.01")
                    self.assertEqual(res, {"_-A1": "_-A3", "_-M1": "_-M3"})

    def test_build_map_carry_json_load_save_aliased_and_translate_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "build" / "version-names"
            self._write_basic_symbols(root, "10.11", "_-A1", "class_1", "_-M1", "method_1")
            self._write_basic_symbols(root, "11.01", "_-A3", "class_30", "_-M3", "method_30")
            # Extra carry.json fills unmapped method_1
            _write_json(
                root / "client" / "symbols" / "11.01.carry.json",
                {"names": {"method_1": "method_30"}},
            )
            _write_json(
                root / "client" / "symbols" / "11.01.aliases.json",
                {"aliases": [{"renamed": "class_30", "alias": "HeroClass"}]},
            )
            with (
                mock.patch.object(port_version_names, "ROOT", root),
                mock.patch.object(port_version_names, "OUT", out),
                mock.patch.object(port_platform, "ROOT", root),
                mock.patch.object(version_match, "match_versions", return_value=({"_-A1": "_-A3"}, {})),
            ):
                # load_map builds and saves on cache miss
                carried = port_version_names.load_map("10.11", "11.01")
                self.assertEqual(carried, {"class_1": "class_30", "method_1": "method_30"})
                saved_path = out / "10.11_to_11.01.json"
                self.assertTrue(saved_path.exists())
                # Second call hits disk cache (even if match_versions would fail)
                with mock.patch.object(version_match, "match_versions", side_effect=AssertionError("should use cache")):
                    self.assertEqual(port_version_names.load_map("10.11", "11.01"), carried)

                aliased = port_version_names.aliased_map(carried, "11.01")
                self.assertEqual(aliased, {"class_1": "HeroClass", "method_1": "method_30"})

                # carry() handles Class_ capitalization for both FFDec and aliased targets, and None
                self.assertEqual(port_version_names.carry("Class_1", carried), "Class_30")
                self.assertEqual(port_version_names.carry("Class_1", aliased), "HeroClass")
                self.assertIsNone(port_version_names.carry("Class_999", carried))

                missing: set[str] = set()
                txt = port_version_names.translate_text(
                    "Class_1.method_1(var_99)",
                    aliased,
                    missing,
                )
                self.assertEqual(txt, "HeroClass.method_30(var_99)")
                self.assertEqual(missing, {"var_99"})

    def test_translate_values_and_apply_version_to_module(self) -> None:
        carried = {"class_1": "class_9", "method_2": "method_8", "var_3": "var_7"}
        # _translate_value across all supported types + identity preservation when unchanged
        unchanged_tuple = ("plain", 42)
        self.assertIs(port_version_names._translate_value(unchanged_tuple, carried), unchanged_tuple)
        unchanged_list = ["plain", 42]
        self.assertIs(port_version_names._translate_value(unchanged_list, carried), unchanged_list)
        unchanged_re = re.compile(r"plain_\d+")
        self.assertIs(port_version_names._translate_value(unchanged_re, carried), unchanged_re)
        self.assertEqual(port_version_names._translate_value(123, carried), 123)

        self.assertEqual(port_version_names._translate_value(("class_1", 1), carried), ("class_9", 1))
        self.assertEqual(port_version_names._translate_value(["method_2"], carried), ["method_8"])
        self.assertEqual(port_version_names._translate_value({"var_3"}, carried), {"var_7"})
        self.assertEqual(port_version_names._translate_value(frozenset({"class_1"}), carried), frozenset({"class_9"}))
        self.assertEqual(
            port_version_names._translate_value({"class_1": "method_2"}, carried),
            {"class_9": "method_8"},
        )
        pat = port_version_names._translate_value(re.compile(r"(?:^|\W)class_1\.method_2\b", re.IGNORECASE), carried)
        self.assertEqual(pat.pattern, r"(?:^|\W)class_9\.method_8\b")
        self.assertTrue(pat.flags & re.IGNORECASE)

        # Build a synthetic module with functions, closures, defaults, wrapped funcs, classes, and globals
        mod = types.ModuleType("synthetic_port_mod")
        exec(
            """
import functools, re

VERSION = "class_1"
DEOBFUSCATED_CLASSES = {"class_1"}
ALIASED_CLASSES = {"class_1"}
STR_CONST = "Class_1.method_2"
TUPLE_CONST = ("class_1", "var_3")
LIST_CONST = ["method_2"]
SET_CONST = {"var_3"}
FROZEN_CONST = frozenset({"class_1"})
DICT_CONST = {"class_1": "var_3"}
PAT_CONST = re.compile(r"class_1")

def helper(arg="var_3"):
    def inner(v="class_1"):
        return (v in {"class_1", "method_2"}, ("class_1", "method_2"))
    return (arg, "method_2", inner())

@functools.lru_cache(maxsize=None)
def decorated():
    return "class_1"

class Box:
    def inst(self):
        return "class_1"
    @classmethod
    def clsm(cls):
        return "method_2"
    @staticmethod
    def statm():
        return "var_3"
""",
            mod.__dict__,
        )
        # Ensure __module__ matches mod.__name__
        for obj in list(mod.__dict__.values()):
            if isinstance(obj, (types.FunctionType, type)):
                obj.__module__ = mod.__name__
            if hasattr(obj, "__wrapped__") and isinstance(obj.__wrapped__, types.FunctionType):
                obj.__wrapped__.__module__ = mod.__name__
            if isinstance(obj, type):
                for attr in obj.__dict__.values():
                    fn = attr.__func__ if isinstance(attr, (classmethod, staticmethod)) else attr
                    if isinstance(fn, types.FunctionType):
                        fn.__module__ = mod.__name__

        # Foreign function should not be touched
        def foreign_fn():
            return "class_1"

        mod.foreign_fn = foreign_fn

        with (
            mock.patch.object(port_version_names, "load_map", return_value=carried),
            mock.patch.object(port_version_names, "aliased_map", side_effect=lambda c, v: c),
        ):
            # 10.11 is a no-op
            port_version_names.apply_version_to_module(mod, "10.11")
            self.assertEqual(mod.STR_CONST, "Class_1.method_2")

            # Apply 11.01
            port_version_names.apply_version_to_module(mod, "11.01")
            self.assertEqual(mod._BH_TRANSLATED_VERSION, "11.01")
            # Skipped reserved constants remain untouched
            self.assertEqual(mod.VERSION, "class_1")
            self.assertEqual(mod.DEOBFUSCATED_CLASSES, {"class_1"})
            self.assertEqual(mod.ALIASED_CLASSES, {"class_1"})
            # Globals translated
            self.assertEqual(mod.STR_CONST, "Class_9.method_8")
            self.assertEqual(mod.TUPLE_CONST, ("class_9", "var_7"))
            self.assertEqual(mod.LIST_CONST, ["method_8"])
            self.assertEqual(mod.SET_CONST, {"var_7"})
            self.assertEqual(mod.FROZEN_CONST, frozenset({"class_9"}))
            self.assertEqual(mod.DICT_CONST, {"class_9": "var_7"})
            self.assertEqual(mod.PAT_CONST.pattern, "class_9")
            # Functions, defaults, inner code, wrapped, and class methods translated
            self.assertEqual(mod.helper(), ("var_7", "method_8", (True, ("class_9", "method_8"))))
            self.assertEqual(mod.decorated(), "class_9")
            self.assertEqual(mod.Box().inst(), "class_9")
            self.assertEqual(mod.Box.clsm(), "method_8")
            self.assertEqual(mod.Box.statm(), "var_7")
            # Foreign function untouched
            self.assertEqual(mod.foreign_fn(), "class_1")

            # Re-applying same version is a no-op
            with mock.patch.object(port_version_names, "load_map", side_effect=AssertionError("should skip")):
                port_version_names.apply_version_to_module(mod, "11.01")

    def test_splice_methods_carry_recovered_and_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "build" / "version-names"
            self._write_basic_symbols(root, "10.11", "_-A1", "class_1", "_-M1", "method_1")
            self._write_basic_symbols(root, "11.01", "_-A2", "class_2", "_-M2", "method_2")

            # Source AS3 scripts with BH_SPLICE stubs
            src_as = root / "src" / "as3" / "10.11" / "scripts" / "class_1.as"
            src_as.parent.mkdir(parents=True)
            src_as.write_text(
                """package {
    public class class_1 {
        public function method_1():void {
            var x:class_1 = null;
            throw new Error("BH_SPLICE pkg.class_1.method_1");
        }
        public function method_changed():void {
            throw new Error("BH_SPLICE pkg.class_1.method_changed");
        }
        public function method_gone():void {
            throw new Error("BH_SPLICE pkg.class_1.method_gone");
        }
        public function method_unrec():void {
            throw new Error("BH_SPLICE pkg.class_1.method_unrec");
        }
    }
}
""",
                encoding="utf-8",
            )
            dst_as = root / "src" / "as3" / "11.01" / "scripts" / "class_2.as"
            dst_as.parent.mkdir(parents=True)
            dst_as.write_text(
                """package {
    public class class_2 {
        public function method_2():void {
            var x:class_2 = null;
            throw new Error("BH_SPLICE pkg.class_2.method_2");
        }
        public function method_changed():void {
            var added:int = 1;
            throw new Error("BH_SPLICE pkg.class_2.method_changed");
        }
        public function method_unrec():void {
            throw new Error("BH_SPLICE pkg.class_2.method_unrec");
        }
        public function method_brand_new():void {
            throw new Error("BH_SPLICE pkg.class_2.method_brand_new");
        }
    }
}
""",
                encoding="utf-8",
            )

            rec_dir = root / "src" / "as3-recovered" / "10.11"
            rec_dir.mkdir(parents=True)
            (rec_dir / "class_1.method_1.as").write_text("function method_1() { return class_1; }", encoding="utf-8")
            (rec_dir / "class_1.method_changed.as").write_text("function method_changed() {}", encoding="utf-8")
            (rec_dir / "class_1.method_gone.as").write_text("function method_gone() {}", encoding="utf-8")

            # Scan targets: one .py file, one dir with .hx and ignored .txt
            scan_dir = root / "scan_dir"
            scan_dir.mkdir()
            (scan_dir / "a.hx").write_text("Class_1.method_1(); var_999 = 1;", encoding="utf-8")
            (scan_dir / "skip.txt").write_text("var_888", encoding="utf-8")
            scan_file = root / "single.py"
            scan_file.write_text("x = 'class_1 method_777'", encoding="utf-8")

            with (
                mock.patch.object(port_version_names, "ROOT", root),
                mock.patch.object(port_version_names, "OUT", out),
                mock.patch.object(port_platform, "ROOT", root),
                mock.patch.object(
                    version_match,
                    "match_versions",
                    return_value=({"_-A1": "_-A2", "_-M1": "_-M2"}, {}),
                ),
            ):
                # 1. CLI: map
                buf_map = io.StringIO()
                with redirect_stdout(buf_map):
                    self.assertEqual(port_version_names.main(["map", "--from", "10.11", "--to", "11.01"]), 0)
                self.assertIn("2 names carried, 0 without a match", buf_map.getvalue())

                # 2. CLI: recovered
                buf_rec = io.StringIO()
                with redirect_stdout(buf_rec):
                    self.assertEqual(port_version_names.main(["recovered", "--from", "10.11", "--to", "11.01"]), 0)
                rec_out = buf_rec.getvalue()
                self.assertIn("carried: class_1.method_1.as -> class_2.method_2.as", rec_out)
                self.assertIn("the method changed", rec_out)
                self.assertIn("no stub in 11.01", rec_out)
                self.assertIn("class_2.method_brand_new: a stub new in 11.01", rec_out)
                # Unrecovered old stub is NOT reported as a brand-new stub
                self.assertNotIn("method_unrec", rec_out)
                self.assertEqual(
                    (root / "src" / "as3-recovered" / "11.01" / "class_2.method_2.as").read_text(encoding="utf-8"),
                    "function method_2() { return class_2; }",
                )

                # 3. CLI: scan (both file and dir)
                buf_scan = io.StringIO()
                with redirect_stdout(buf_scan):
                    self.assertEqual(
                        port_version_names.main(["scan", "--from", "10.11", "--to", "11.01", str(scan_dir), str(scan_file)]),
                        0,
                    )
                scan_out = buf_scan.getvalue()
                self.assertIn("var_999", scan_out)
                self.assertIn("method_777", scan_out)
                self.assertNotIn("var_888", scan_out)
                self.assertIn("2 distinct names without a match", scan_out)


class TestPortVersionBuild(unittest.TestCase):
    def _create_tree(self, work_root: Path, src_root: Path) -> None:
        # Port assets (text + binary + ignored .py + ignored .git)
        (src_root / "port" / "Main.hx").parent.mkdir(parents=True)
        (src_root / "port" / "Main.hx").write_text(
            'class Main { var c = Class_1.method_1; var s = "BhPort"; var p = "bhport_"; var k = "bh-port-smoke"; var d = "build" / "port-parity"; var m = var_77; }',
            encoding="utf-8",
        )
        (src_root / "port" / "asset.png").write_bytes(b"\x89PNG\r\nclass_1")
        (src_root / "port" / "ignore.py").write_text("class_1", encoding="utf-8")
        (src_root / "port" / ".git" / "HEAD").parent.mkdir(parents=True)
        (src_root / "port" / ".git" / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")

        # Runtime data: work_root shadows src_root on overlapping path
        (work_root / "data" / "runtime").mkdir(parents=True)
        (work_root / "data" / "runtime" / "cfg.json").write_text('{"cls": "class_1", "src": "work"}', encoding="utf-8")
        (work_root / "data" / "runtime" / "helper.py").write_text("skip", encoding="utf-8")

        (src_root / "data" / "runtime").mkdir(parents=True)
        (src_root / "data" / "runtime" / "cfg.json").write_text('{"cls": "class_1", "src": "source"}', encoding="utf-8")
        (src_root / "data" / "runtime" / "extra.txt").write_text("method_1", encoding="utf-8")

    def test_own_storage_source_files_stage_caching_and_pruning(self) -> None:
        # own_storage version normalization
        sample = 'a="BhPort" b="bhport_" c="bh-port-smoke" d="build" / "port-parity"'
        self.assertEqual(
            port_version_build.own_storage(sample, "11.02.9"),
            'a="BhPort-11.00" b="bhport1100_" c="bh-port-smoke-11.00" d="build" / "port-parity-11.00"',
        )
        self.assertEqual(
            port_version_build.own_storage(sample, "10.12.4"),
            'a="BhPort-10.12" b="bhport1012_" c="bh-port-smoke-10.12" d="build" / "port-parity-10.12"',
        )

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            work_root = base / "work"
            src_root = base / "src"
            out_stage = work_root / "build" / "version-tools"
            names_out = work_root / "build" / "version-names"
            self._create_tree(work_root, src_root)

            carried = {"class_1": "class_9", "method_1": "method_9"}
            with (
                mock.patch.object(port_version_build, "ROOT", work_root),
                mock.patch.object(port_version_build, "SOURCE_ROOT", src_root),
                mock.patch.object(port_version_build, "OUT", out_stage),
                mock.patch.object(port_version_names, "OUT", names_out),
                mock.patch.object(port_version_names, "load_map", return_value=carried),
                mock.patch.object(port_version_names, "aliased_map", side_effect=lambda c, v: c),
            ):
                files = port_version_build.source_files()
                rels = [rel.as_posix() for _, rel in files]
                self.assertEqual(
                    sorted(rels, key=str.lower),
                    sorted(
                        ["port/Main.hx", "port/asset.png", "data/runtime/cfg.json", "data/runtime/extra.txt"],
                        key=str.lower,
                    ),
                )
                # work_root wins over src_root for cfg.json
                cfg_src = dict((rel.as_posix(), p) for p, rel in files)["data/runtime/cfg.json"]
                self.assertEqual(cfg_src, work_root / "data" / "runtime" / "cfg.json")

                key1 = port_version_build.stage_key("11.01", files)
                # Adding aliases file changes stage_key
                _write_json(work_root / "client" / "symbols" / "11.01.aliases.json", {"aliases": []})
                key2 = port_version_build.stage_key("11.01", files)
                self.assertNotEqual(key1, key2)

                # Pre-create 3 old stage directories so staging prunes the oldest (KEEP_STAGES = 3)
                ver_stage_root = port_version_build.stage_dir("11.01")
                old_dirs = []
                for idx in range(3):
                    d = ver_stage_root / f"old_{idx}"
                    d.mkdir(parents=True)
                    (d / port_version_build.STAMP).write_text("{}", encoding="utf-8")
                    t = time.time() - (100 - idx * 10)
                    os.utime(d, (t, t))
                    old_dirs.append(d)

                buf = io.StringIO()
                with redirect_stdout(buf):
                    staged = port_version_build.stage("11.01")
                self.assertIn("staged 4 files for 11.01", buf.getvalue())
                self.assertTrue((staged / port_version_build.STAMP).exists())
                # Oldest pruned, 2 newest old + 1 new = KEEP_STAGES (3)
                self.assertFalse(old_dirs[0].exists())
                self.assertTrue(old_dirs[1].exists())
                self.assertTrue(old_dirs[2].exists())

                hx_text = (staged / "port" / "Main.hx").read_text(encoding="utf-8")
                self.assertIn("Class_9.method_9", hx_text)
                self.assertIn('"BhPort-11.00"', hx_text)
                self.assertIn('"bhport1100_"', hx_text)
                self.assertIn('"bh-port-smoke-11.00"', hx_text)
                self.assertIn('"build" / "port-parity-11.00"', hx_text)
                # Binary copied verbatim
                self.assertEqual((staged / "port" / "asset.png").read_bytes(), b"\x89PNG\r\nclass_1")
                # Work runtime file translated
                self.assertEqual(
                    json.loads((staged / "data" / "runtime" / "cfg.json").read_text(encoding="utf-8")),
                    {"cls": "class_9", "src": "work"},
                )
                stamp = json.loads((staged / port_version_build.STAMP).read_text(encoding="utf-8"))
                self.assertEqual(stamp["files"], 4)
                self.assertEqual(stamp["uncarried"], ["var_77"])

                # Cached hit without force skips load_map
                with mock.patch.object(port_version_names, "load_map", side_effect=AssertionError("cached")):
                    self.assertEqual(port_version_build.stage("11.01"), staged)

                # force=True re-stages over existing final dir
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(port_version_build.stage("11.01", force=True), staged)

    def test_run_raw_chain_and_cli_main(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            work_root = base / "work"
            src_root = base / "src"
            work_root.mkdir()
            (src_root / "tools").mkdir(parents=True)
            (src_root / "tools" / "port_haxe_compile.py").write_text("# stub\n", encoding="utf-8")
            (src_root / "tools" / "custom_tool.py").write_text("# stub\n", encoding="utf-8")
            staged_dir = work_root / "build" / "version-tools" / "11.01" / "abcdef"

            with (
                mock.patch.object(port_version_build, "ROOT", work_root),
                mock.patch.object(port_version_build, "SOURCE_ROOT", src_root),
                mock.patch.object(port_version_build, "stage", return_value=staged_dir) as mock_stage,
            ):
                # Missing tool script -> SystemExit
                with self.assertRaisesRegex(SystemExit, "no tool missing.py"):
                    port_version_build.run("11.01", "missing.py", [])

                # VERSIONED tool gets --version appended; PYTHONPATH prepended when existing
                with (
                    mock.patch.dict(os.environ, {"PYTHONPATH": "/existing/path"}, clear=False),
                    mock.patch.object(port_version_build.subprocess, "call", return_value=0) as mock_call,
                ):
                    rc = port_version_build.run("11.01", "port_haxe_compile.py", ["check-hl"])
                    self.assertEqual(rc, 0)
                    cmd = mock_call.call_args.args[0]
                    env = mock_call.call_args.kwargs["env"]
                    self.assertEqual(
                        cmd,
                        [sys.executable, str(src_root / "tools" / "port_haxe_compile.py"), "check-hl", "--version", "11.01"],
                    )
                    self.assertEqual(mock_call.call_args.kwargs["cwd"], work_root)
                    self.assertEqual(env["BH_PORT_ROOT"], str(work_root))
                    self.assertEqual(env["BH_PORT_SOURCE_ROOT"], str(src_root))
                    self.assertEqual(env["BH_PORT_STAGE_DIR"], str(staged_dir))
                    self.assertEqual(env["BH_PORT_VERSION"], "11.01")
                    self.assertEqual(env["BH_PORT_OUT_DIR"], str(port_version_build.out_dir("11.01")))
                    self.assertEqual(env["PYTHONPATH"], f"{src_root}{os.pathsep}/existing/path")

                # Non-VERSIONED tool does NOT get --version; empty PYTHONPATH sets only src_root
                env_no_pp = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
                with (
                    mock.patch.dict(os.environ, env_no_pp, clear=True),
                    mock.patch.object(port_version_build.subprocess, "call", return_value=7) as mock_call,
                ):
                    rc = port_version_build.run("11.01", "custom_tool.py", ["--flag"])
                    self.assertEqual(rc, 7)
                    self.assertEqual(
                        mock_call.call_args.args[0],
                        [sys.executable, str(src_root / "tools" / "custom_tool.py"), "--flag"],
                    )
                    self.assertEqual(mock_call.call_args.kwargs["env"]["PYTHONPATH"], str(src_root))

                # raw_chain: smoke=0 runs 2 steps, smoke>0 runs 3 steps, stops on failure
                with mock.patch.object(port_version_build, "run", return_value=0) as mock_run:
                    with redirect_stdout(io.StringIO()):
                        self.assertEqual(port_version_build.raw_chain("11.01", 0), 0)
                    self.assertEqual([c.args[1] for c in mock_run.call_args_list], ["port_raw_export.py", "port_heaps_stubs.py"])

                with mock.patch.object(port_version_build, "run", return_value=0) as mock_run:
                    with redirect_stdout(io.StringIO()):
                        self.assertEqual(port_version_build.raw_chain("11.01", 15), 0)
                    self.assertEqual(
                        [c.args[1] for c in mock_run.call_args_list],
                        ["port_raw_export.py", "port_heaps_stubs.py", "port_heaps.py"],
                    )

                with mock.patch.object(port_version_build, "run", side_effect=[0, 3]) as mock_run:
                    buf_fail = io.StringIO()
                    with redirect_stdout(buf_fail):
                        self.assertEqual(port_version_build.raw_chain("11.01", 15), 3)
                    self.assertEqual(mock_run.call_count, 2)
                    self.assertIn("port_heaps_stubs.py failed (3)", buf_fail.getvalue())

                # CLI main() branches
                with redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        port_version_build.main(["stage", "--version", "10.11"])
                    with self.assertRaises(SystemExit):
                        port_version_build.main(["run", "--version", "11.01"])

                mock_stage.reset_mock()
                self.assertEqual(port_version_build.main(["stage", "--version", "11.01", "--force"]), 0)
                mock_stage.assert_called_once_with("11.01", force=True)

                with mock.patch.object(port_version_build, "raw_chain", return_value=0) as mock_raw:
                    self.assertEqual(port_version_build.main(["raw", "--version", "11.01", "--smoke", "0"]), 0)
                    mock_raw.assert_called_once_with("11.01", 0.0)

                with mock.patch.object(port_version_build, "run", return_value=0) as mock_run:
                    self.assertEqual(
                        port_version_build.main(["run", "--version", "11.01", "--", "port_haxe_compile.py", "check-hl"]),
                        0,
                    )
                    mock_run.assert_called_once_with("11.01", "port_haxe_compile.py", ["check-hl"])


if __name__ == "__main__":
    unittest.main()
