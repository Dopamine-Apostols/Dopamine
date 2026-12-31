"""Unit tests for AS3-to-Haxe state, lexer, and hoisting passes."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from tools.as3_to_haxe_passes import hoisting, lexer, state


class TestStateModule(unittest.TestCase):
    """Tests for state.py loaders, path helpers, and caches."""

    def setUp(self) -> None:
        self._saved_attrs = {
            "RAW": state.RAW,
            "ROOT": state.ROOT,
            "VERSION": state.VERSION,
            "TEMP_RECEIVERS_PATH": state.TEMP_RECEIVERS_PATH,
            "HOISTED_LOCALS_PATH": state.HOISTED_LOCALS_PATH,
            "ELEMENT_TYPES_PATH": state.ELEMENT_TYPES_PATH,
            "FIELD_INIT_ORDER_PATH": state.FIELD_INIT_ORDER_PATH,
            "_TEMP_RECEIVERS": state._TEMP_RECEIVERS,
            "_HOISTED_LOCALS": state._HOISTED_LOCALS,
            "_ELEMENT_TYPES": state._ELEMENT_TYPES,
            "_FIELD_INIT_ORDER": state._FIELD_INIT_ORDER,
            "_MOVIECLIP_API": state._MOVIECLIP_API,
            "_UINT_MEMBERS": state._UINT_MEMBERS,
        }
        state.version_aliases.cache_clear()

    def tearDown(self) -> None:
        for attr, value in self._saved_attrs.items():
            setattr(state, attr, value)
        state.version_aliases.cache_clear()

    def test_convert_stats_add_and_raw_stats_defaults(self) -> None:
        a = state.ConvertStats(files=2, unsupported=Counter({"e4x": 1, "with": 2}))
        b = state.ConvertStats(files=3, unsupported=Counter({"with": 1, "ns": 4}))
        a.add(b)
        self.assertEqual(a.files, 5)
        self.assertEqual(a.unsupported, Counter({"e4x": 1, "with": 3, "ns": 4}))

        raw = state.RawStats()
        self.assertEqual((raw.files, raw.marked_lines, raw.imports), (0, 0, 0))

    def test_source_roots_and_iter_as_files_normal_and_raw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "src" / "as3" / "10.11" / "scripts"
            platform = root / "src" / "platform" / "as3"
            for rel in ("A.as", "sub/B.as", "bh/PlatformHook.as", "ignored.txt"):
                p = scripts / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("package {}", encoding="utf-8")
            (platform / "Mod.as").parent.mkdir(parents=True, exist_ok=True)
            (platform / "Mod.as").write_text("package {}", encoding="utf-8")

            state.RAW = False
            self.assertEqual(state.source_roots(root, "10.11"), [scripts, platform])
            found = state.iter_as_files(root, "10.11")
            self.assertEqual(
                [p.relative_to(root).as_posix() for p in found],
                [
                    "src/as3/10.11/scripts/A.as",
                    "src/as3/10.11/scripts/bh/PlatformHook.as",
                    "src/as3/10.11/scripts/sub/B.as",
                    "src/platform/as3/Mod.as",
                ],
            )

            state.RAW = True
            self.assertEqual(state.source_roots(root, "10.11"), [scripts])
            raw_found = state.iter_as_files(root, "10.11")
            self.assertEqual(
                [p.relative_to(root).as_posix() for p in raw_found],
                [
                    "src/as3/10.11/scripts/A.as",
                    "src/as3/10.11/scripts/sub/B.as",
                ],
            )

            # Missing version directory yields empty list without error.
            self.assertEqual(state.iter_as_files(root, "99.99"), [])

    def test_json_table_loaders_explicit_file_and_error_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cases = [
                (state.load_temp_receivers, "TEMP_RECEIVERS_PATH", "_TEMP_RECEIVERS", {"C/m": {"f": ["this"]}}),
                (state.load_hoisted_locals, "HOISTED_LOCALS_PATH", "_HOISTED_LOCALS", {"C/m": {"1": "int"}}),
                (state.load_element_types, "ELEMENT_TYPES_PATH", "_ELEMENT_TYPES", {"fields": {}}),
                (state.load_field_init_order, "FIELD_INIT_ORDER_PATH", "_FIELD_INIT_ORDER", {"C": ["a", "b"]}),
            ]
            for loader, path_attr, cache_attr, sample in cases:
                with self.subTest(loader=loader.__name__):
                    # Explicit override caches and returns value.
                    self.assertEqual(loader(sample), sample)
                    self.assertEqual(loader(), sample)

                    # Read from disk when cache is cleared.
                    json_path = base / f"{path_attr}.json"
                    json_path.write_text(json.dumps(sample), encoding="utf-8")
                    setattr(state, path_attr, json_path)
                    setattr(state, cache_attr, None)
                    self.assertEqual(loader(), sample)

                    # Corrupt JSON falls back to empty dict.
                    json_path.write_text("{not-json", encoding="utf-8")
                    setattr(state, cache_attr, None)
                    self.assertEqual(loader(), {})

                    # Missing file falls back to empty dict.
                    setattr(state, path_attr, base / "missing.json")
                    setattr(state, cache_attr, None)
                    self.assertEqual(loader(), {})

    def test_movieclip_api_parses_flash_externs_and_caches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            std = root / ".tools" / "haxe" / "std" / "flash"
            files = {
                "display/MovieClip.hx": "extern class MovieClip { var currentFrame:Int; function play():Void; }",
                "display/Sprite.hx": "extern class Sprite { function get_graphics():Dynamic; function set_buttonMode(v:Bool):Bool; }",
                "display/DisplayObjectContainer.hx": "extern class DisplayObjectContainer { function addChild(c:Dynamic):Dynamic; }",
                "display/InteractiveObject.hx": "extern class InteractiveObject { var mouseEnabled:Bool; }",
                "display/DisplayObject.hx": "extern class DisplayObject { var x:Float; var y:Float; }",
                "events/EventDispatcher.hx": "extern class EventDispatcher { function dispatchEvent(e:Dynamic):Bool; }",
            }
            for rel, content in files.items():
                p = std / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")

            state.ROOT = root
            state._MOVIECLIP_API = None
            api = state.movieclip_api()
            for expected in (
                "currentFrame", "play", "graphics", "buttonMode",
                "addChild", "mouseEnabled", "x", "y", "dispatchEvent",
                "hasOwnProperty", "toString", "valueOf", "constructor",
            ):
                self.assertIn(expected, api)
            # Subsequent call returns cached set instance.
            self.assertIs(state.movieclip_api(), api)

    def test_load_uint_members_explicit_and_scanned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "src" / "as3" / "10.11" / "scripts"
            (scripts / "Foo.as").parent.mkdir(parents=True, exist_ok=True)
            (scripts / "Foo.as").write_text(
                "var pureUint:uint = 0;\n"
                "var mixed:uint = 0;\n"
                "var _loc1_:uint = 0;\n"
                "var onlyInt:int = 0;\n",
                encoding="utf-8",
            )
            (scripts / "Bar.as").write_text("var mixed:int = 1;\n", encoding="utf-8")
            (scripts / "bh" / "Ignored.as").parent.mkdir(parents=True, exist_ok=True)
            (scripts / "bh" / "Ignored.as").write_text("var bhOnly:uint = 0;\n", encoding="utf-8")

            state.ROOT = root
            state.VERSION = "10.11"
            state._UINT_MEMBERS = None
            scanned = state.load_uint_members()
            self.assertEqual(scanned, {"pureUint"})

            explicit = state.load_uint_members({"a", "b"})
            self.assertEqual(explicit, {"a", "b"})
            self.assertEqual(state.load_uint_members(), {"a", "b"})

    def test_version_build_dir_aliases_and_aliased_classes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state.ROOT = root
            self.assertEqual(state.version_build_dir("10.12"), root / "build" / "port-haxe" / "10.12")
            self.assertEqual(state.version_aliases("10.12"), {})
            state.version_aliases.cache_clear()

            sym_dir = root / "client" / "symbols"
            sym_dir.mkdir(parents=True, exist_ok=True)
            (sym_dir / "10.11.aliases.json").write_text(
                json.dumps({"aliases": [{"alias": "Known", "renamed": "pkg.class_1"}]}),
                encoding="utf-8",
            )
            (sym_dir / "10.12.aliases.json").write_text(
                json.dumps({
                    "aliases": [
                        {"alias": "Known", "renamed": "pkg.class_1"},
                        {"alias": "NewObf", "renamed": "pkg.class_99"},
                        {"alias": "NamedClass", "renamed": "pkg.Player"},
                    ]
                }),
                encoding="utf-8",
            )

            self.assertEqual(state.version_aliases("10.11"), {"Known": "class_1"})
            self.assertEqual(
                state.version_aliases("10.12"),
                {"Known": "class_1", "NewObf": "class_99", "NamedClass": "Player"},
            )
            self.assertEqual(state.aliased_classes("10.11"), set())
            self.assertEqual(state.aliased_classes("10.12"), {"NewObf"})


class TestLexerModule(unittest.TestCase):
    """Tests for lexer.py tokenization, scanning, and expression helpers."""

    def test_strip_platform_lines_success_noop_and_errors(self) -> None:
        plain = "package {\n   var x:int = 1;\n}\n"
        self.assertEqual(lexer.strip_platform_lines(plain), (plain, 0, 0))

        src = (
            "import bh.platform.ReplayHook;\n"
            "import bh.mods.SkinLoader;\n"
            "var a:int = 1;\n"
            "ReplayHook.init(); // bh-platform:replay-init\n"
            'var s:String = "ReplayHook bh.platform.x";\n'
            "// SkinLoader comment\n"
        )
        out, marked, imports = lexer.strip_platform_lines(src, "Game.as")
        self.assertEqual((marked, imports), (1, 2))
        self.assertNotIn("ReplayHook.init()", out)
        self.assertNotIn("import bh.platform", out)
        self.assertIn('var s:String = "ReplayHook bh.platform.x";', out)

        leaked_sym = (
            "import bh.platform.ReplayHook;\n"
            "ReplayHook.tick();\n"
        )
        with self.assertRaisesRegex(ValueError, r"Game\.as.*ReplayHook"):
            lexer.strip_platform_lines(leaked_sym, "Game.as")

        leaked_pkg = (
            "var a:int = 1; // bh-platform:x\n"
            "bh.mods.Loader.run();\n"
        )
        with self.assertRaisesRegex(ValueError, r"bh\.\*"):
            lexer.strip_platform_lines(leaked_pkg, "Mod.as")

    def test_split_code_strings_comments_regex_and_unterminated(self) -> None:
        code = (
            'var a = "he\\"llo";\n'
            "var b = 'it\\'s';\n"
            "var c = a / b;\n"
            "var r = /foo\\/bar[a/b]/gi;\n"
            "// line comment\n"
            "/* block * comment */ x = 1;"
        )
        spans = lexer.split_code(code)
        reconstructed = "".join(s for _, s in spans)
        self.assertEqual(reconstructed, code)
        noncode = [s for is_code, s in spans if not is_code]
        self.assertEqual(
            noncode,
            [
                '"he\\"llo"',
                "'it\\'s'",
                "/foo\\/bar[a/b]/gi",
                "// line comment\n",
                "/* block * comment */",
            ],
        )

        # Unterminated string, line comment, block comment, and regex at newline/EOF.
        self.assertEqual(lexer.split_code('x = "unterminated'), [(True, "x = "), (False, '"unterminated')])
        self.assertEqual(lexer.split_code("x // eof comment"), [(True, "x "), (False, "// eof comment")])
        self.assertEqual(lexer.split_code("x /* eof block"), [(True, "x "), (False, "/* eof block")])
        self.assertEqual(lexer.split_code("x = /abc\ny"), [(True, "x = "), (False, "/abc"), (True, "\ny")])
        self.assertEqual(lexer.split_code("x = /abc"), [(True, "x = "), (False, "/abc")])

    def test_is_regex_start_and_skip_regex_literal(self) -> None:
        self.assertTrue(lexer.is_regex_start("/a/", 0))
        self.assertTrue(lexer.is_regex_start("x =   /a/", 6))
        self.assertFalse(lexer.is_regex_start("x / 2", 2))
        self.assertFalse(lexer.is_regex_start("foo() / 2", 6))

        self.assertEqual(lexer.skip_regex_literal("/a\\/b[c/d]/gim + 1", 0), 14)
        self.assertEqual(lexer.skip_regex_literal("/unclosed\nnext", 0), 9)
        self.assertEqual(lexer.skip_regex_literal("/eof", 0), 4)

    def test_transform_protect_and_restore_noncode(self) -> None:
        src = 'var x = "x" + /* x */ x; var r = /x/g;'
        out = lexer.transform_code(src, lambda s: s.replace("x", "y"))
        self.assertEqual(out, 'var y = "x" + /* x */ y; var r = /x/g;')

        masked, protected = lexer.protect_noncode(src, prefix="__P_")
        self.assertEqual(masked, "var x = __P_0__ + __P_1__ x; var r = __P_2__;")
        self.assertEqual(protected, ['"x"', "/* x */", "/x/g"])
        self.assertEqual(lexer.restore_noncode(masked, protected, prefix="__P_"), src)

    def test_unwrap_package_named_unnamed_tail_and_unclosed(self) -> None:
        self.assertEqual(lexer.unwrap_package("class Foo {}"), ("", "class Foo {}"))

        named = (
            "package com.demo\n"
            "{\n"
            "   public class Foo {}\n"
            "}\n"
            "import flash.utils.ByteArray;\n"
            "class Helper {}\n"
        )
        pkg, body = lexer.unwrap_package(named)
        self.assertEqual(pkg, "com.demo")
        self.assertTrue(body.startswith("import flash.utils.ByteArray;\n"))
        self.assertIn("public class Foo {}", body)
        self.assertIn("class Helper {}", body)

        unnamed = "package {\n   class Bar {}\n}"
        self.assertEqual(lexer.unwrap_package(unnamed), ("", "   class Bar {}\n"))

        unclosed = "package a.b {\n   class Unclosed {"
        self.assertEqual(lexer.unwrap_package(unclosed), ("a.b", "\n   class Unclosed {"))

    def test_find_outer_close_and_regex_literal_end(self) -> None:
        src = (
            '{\n'
            '   var s = "a}b\\"";\n'
            "   // }\n"
            "   /* } * */\n"
            "   var r = /a\\/}[}]}/gi;\n"
            "   return /x}/i;\n"
            "   var d = a / b;\n"
            "   if (true) { var k = 1; }\n"
            "} tail"
        )
        close = lexer.find_outer_close(src, 0)
        self.assertEqual(src[close:], "} tail")
        self.assertEqual(lexer.find_outer_close("{ unclosed", 0), -1)

        self.assertEqual(lexer.regex_literal_end("/a\\/b[c/d]/gi;", 0), 13)
        self.assertEqual(lexer.regex_literal_end("/unclosed\n", 0), -1)
        self.assertEqual(lexer.regex_literal_end("/eof", 0), -1)

    def test_enclosing_block_and_matching_bracket(self) -> None:
        span = "top; { a; { inner; } target; }"
        self.assertEqual(lexer._enclosing_block(span, span.index("top")), -1)
        self.assertEqual(lexer._enclosing_block(span, span.index("target")), span.index("{"))
        self.assertEqual(lexer._enclosing_block(span, span.index("inner")), span.index("{ inner"))

        self.assertEqual(lexer._matching_bracket("([{}])", 0), 5)
        self.assertEqual(lexer._matching_bracket("([)]", 0), -1)
        self.assertEqual(lexer._matching_bracket("([", 0), -1)

    def test_split_top_level_commas_and_operator(self) -> None:
        expr = 'a, f(1, 2), [3, 4], {k: "x,\\"y"}, \'p,q\') , z'
        self.assertEqual(
            [p.strip() for p in lexer.split_top_level_commas(expr)],
            ["a", "f(1, 2)", "[3, 4]", '{k: "x,\\"y"}', "'p,q')", "z"],
        )

        or_expr = 'a || (b || c) || "x || y\\"z" || d) || e'
        self.assertEqual(
            [p.strip() for p in lexer.split_top_level_operator(or_expr, "||")],
            ["a", "(b || c)", '"x || y\\"z"', "d)", "e"],
        )

    def test_line_indent_and_is_identifier_char(self) -> None:
        text = "  first\n\t  second\nthird"
        self.assertEqual(lexer.line_indent(text, 4), "  ")
        self.assertEqual(lexer.line_indent(text, text.index("second")), "\t  ")
        self.assertEqual(lexer.line_indent(text, text.index("third")), "")

        self.assertTrue(lexer.is_identifier_char("a"))
        self.assertTrue(lexer.is_identifier_char("9"))
        self.assertTrue(lexer.is_identifier_char("_"))
        self.assertTrue(lexer.is_identifier_char("$"))
        self.assertFalse(lexer.is_identifier_char("."))

    def test_find_expression_start_and_parse_atom_left(self) -> None:
        cases = [
            ("foo + 1", "+", "foo"),
            ("a.b.c + 1", "+", "a.b.c"),
            ("obj.fn(1, 2).arr[0] + 1", "+", "obj.fn(1, 2).arr[0]"),
            ("getFn()(x) + 1", "+", "getFn()(x)"),
            ("!~flag && ok", "&&", "!~flag"),
            ("(a + b).prop == 1", "==", "(a + b).prop"),
            ("arr[i].val = 1", "=", "arr[i].val"),
        ]
        for text, op, expected in cases:
            with self.subTest(text=text):
                op_idx = text.index(op)
                start = lexer.find_expression_start(text, op_idx)
                self.assertEqual(text[start:op_idx].strip(), expected)

        # Edge cases: leading space only, unmatched bracket, leading dot, chained parens + dot.
        self.assertEqual(lexer.find_expression_start("   + 1", 3), -1)
        self.assertEqual(lexer.find_expression_start("a) + 1", 3), -1)
        self.assertEqual(lexer.parse_atom_left("", -1), -1)
        self.assertEqual(lexer.parse_atom_left("(.foo)", 4), 2)
        self.assertEqual(lexer.parse_atom_left("(.foo())", 6), 2)
        self.assertEqual(lexer.parse_atom_left("(a + b).foo()", 12), 0)
        self.assertEqual(lexer.parse_atom_left("(a + b).foo", 10), 0)
        self.assertEqual(lexer.find_expression_start("(.a) + 1", 5), 0)
        self.assertEqual(lexer.find_expression_start("+ .a + 1", 5), 3)
        self.assertEqual(lexer.find_matching_left("foo)", 3), -1)

    def test_find_expression_end_and_parse_atom_right(self) -> None:
        cases = [
            ("x = (a + b) + 1", 3, "(a + b)"),
            ("x = [1, 2] + 1", 3, "[1, 2]"),
            ("x = 3.14 + 1", 3, "3.14"),
            ("x = a.b[0][1] + 1", 3, "a.b[0][1]"),
            ("x = arr[unclosed", 3, "arr"),
        ]
        for text, idx, expected in cases:
            with self.subTest(text=text):
                end = lexer.find_expression_end(text, idx)
                self.assertEqual(text[idx:end].strip(), expected)

        self.assertEqual(lexer.find_expression_end("x =   ", 3), 6)
        self.assertEqual(lexer.find_expression_end("x = (unclosed", 3), 4)
        self.assertEqual(lexer.parse_atom_right("abc", 3), -1)
        self.assertEqual(lexer.parse_atom_right("+1", 0), -1)
        self.assertEqual(lexer.find_matching_right("abc", 0), -1)
        self.assertEqual(lexer.find_matching_right("(abc", 0), -1)

    def test_block_keyword_and_strip_wrapping_parens(self) -> None:
        s1 = "while (a && (b)) {"
        self.assertEqual(lexer._block_keyword(s1, s1.index("{")), "while")
        s2 = "else {"
        self.assertEqual(lexer._block_keyword(s2, s2.index("{")), "else")
        s3 = "bad) {"
        self.assertEqual(lexer._block_keyword(s3, s3.index("{")), "")

        self.assertEqual(lexer.strip_wrapping_parens("((a + b))"), "a + b")
        self.assertEqual(lexer.strip_wrapping_parens(" (a) + (b) "), "(a) + (b)")

    def test_find_logical_rhs_end(self) -> None:
        text = "f(a, b) + [1, 2], next"
        self.assertEqual(text[:lexer.find_logical_rhs_end(text, 0)], "f(a, b) + [1, 2]")
        text2 = "a + b) rest"
        self.assertEqual(text2[:lexer.find_logical_rhs_end(text2, 0)], "a + b")
        text3 = "a + b"
        self.assertEqual(lexer.find_logical_rhs_end(text3, 0), len(text3))

    def test_ternary_and_logical_or_helpers(self) -> None:
        self.assertEqual(
            lexer.split_ternary_skipping_strings('a ? "x:y?\\"" : \'p?q\''),
            ("a ", ' "x:y?\\"" ', " 'p?q'"),
        )
        self.assertEqual(
            lexer.split_ternary_skipping_strings("f(x ? 1 : 2) ? b : c"),
            ("f(x ? 1 : 2) ", " b ", " c"),
        )
        self.assertIsNone(lexer.split_ternary_skipping_strings("a ? b ? c : d : e"))
        self.assertIsNone(lexer.split_ternary_skipping_strings("a ? b : c : d"))
        self.assertIsNone(lexer.split_ternary_skipping_strings("a ? b"))

        self.assertEqual(lexer.logical_or_value("plain"), "plain")
        self.assertEqual(
            lexer.logical_or_value("a || b || c"),
            "port.runtime.As3.logicalOr(port.runtime.As3.logicalOr(a, b), c)",
        )
        self.assertEqual(
            lexer.logical_or_value("c1 || c2 ? x || y : z"),
            "(c1 || c2) ? port.runtime.As3.logicalOr(x, y) : z",
        )
        self.assertEqual(
            lexer.logical_or_value("cond ? x : y || z"),
            "cond ? x : port.runtime.As3.logicalOr(y, z)",
        )

    def test_string_led_concat_conditional_python_literal_nested_fn_and_parens(self) -> None:
        self.assertTrue(lexer.is_string_led_concatenation('"hi " + name'))
        self.assertTrue(lexer.is_string_led_concatenation("'hi ' + a + b"))
        self.assertTrue(lexer.is_string_led_concatenation("__AS3_NONCODE_0__ + x"))
        self.assertFalse(lexer.is_string_led_concatenation('"only"'))
        self.assertFalse(lexer.is_string_led_concatenation('x + "hi"'))
        self.assertFalse(lexer.is_string_led_concatenation('"a" + b == c'))

        self.assertEqual(lexer.split_top_level_conditional("a(1) ? b : c"), ("a(1) ", " b ", " c"))
        self.assertIsNone(lexer.split_top_level_conditional('a ? "b" : c'))
        self.assertIsNone(lexer.split_top_level_conditional("a ? b ? c : d"))
        self.assertIsNone(lexer.split_top_level_conditional("a ? b : c : d"))
        self.assertIsNone(lexer.split_top_level_conditional("a + b"))

        self.assertEqual(lexer.python_string_literal('a\\b"c'), '"a\\\\b\\"c"')

        body = "var f = function() { if (a) { b(); } }; var g = function(x) { return x; };"
        spans = lexer.nested_function_spans(body)
        self.assertEqual(len(spans), 2)
        self.assertEqual(body[spans[0][0]:spans[0][1]], "function() { if (a) { b(); } }")
        self.assertEqual(body[spans[1][0]:spans[1][1]], "function(x) { return x; }")
        self.assertEqual(lexer.nested_function_spans("function noBrace()"), [])
        self.assertEqual(lexer.nested_function_spans("function unclosed() {"), [])

        self.assertEqual(lexer.paren_balance_outside_strings('foo((1), "((", \'\\\'(\', "\\\\")'), 0)
        self.assertEqual(lexer.paren_balance_outside_strings("foo(a, (b"), 2)
        self.assertEqual(lexer.paren_balance_outside_strings("a))"), -2)


class TestHoistingModule(unittest.TestCase):
    """Tests for hoisting.py transformations and analysis passes."""

    def setUp(self) -> None:
        self._saved_state = {
            "_TEMP_RECEIVERS": state._TEMP_RECEIVERS,
            "_HOISTED_LOCALS": state._HOISTED_LOCALS,
            "_ELEMENT_TYPES": state._ELEMENT_TYPES,
            "_FIELD_INIT_ORDER": state._FIELD_INIT_ORDER,
            "ELEMENT_TYPED_CONTAINERS": state.ELEMENT_TYPED_CONTAINERS,
        }
        self._saved_hoisting = {
            "RESTORE_CATCH_VARIABLES": hoisting.RESTORE_CATCH_VARIABLES,
            "RESTORE_STATIC_INCREMENTS": hoisting.RESTORE_STATIC_INCREMENTS,
            "ORDER_FIELD_INITIALIZERS": hoisting.ORDER_FIELD_INITIALIZERS,
            "RESTORE_TEMP_RECEIVERS": hoisting.RESTORE_TEMP_RECEIVERS,
            "POSITIONAL_DOUBLE_LITERALS": hoisting.POSITIONAL_DOUBLE_LITERALS,
            "TRY_SCOPE_HOISTED_LOCALS": hoisting.TRY_SCOPE_HOISTED_LOCALS,
            "RESCOPE_HOISTED_LOCALS": hoisting.RESCOPE_HOISTED_LOCALS,
            "ELSE_WRAP_HOISTED_LOCALS": hoisting.ELSE_WRAP_HOISTED_LOCALS,
            "CHAINED_FIELD_INITIALIZERS": hoisting.CHAINED_FIELD_INITIALIZERS,
            "FIELD_INIT_RECEIVER_ANCHORS": hoisting.FIELD_INIT_RECEIVER_ANCHORS,
            "QUALIFIED_INITIALIZERS_STAY": hoisting.QUALIFIED_INITIALIZERS_STAY,
        }
        state.load_temp_receivers({})
        state.load_hoisted_locals({})
        state.load_element_types({})
        state.load_field_init_order({})

    def tearDown(self) -> None:
        for attr, value in self._saved_state.items():
            setattr(state, attr, value)
        for attr, value in self._saved_hoisting.items():
            setattr(hoisting, attr, value)

    def test_haxe_type_and_object_member_use(self) -> None:
        m = re.search(r"Boolean", "var x:Boolean;")
        self.assertIsNotNone(m)
        self.assertEqual(hoisting.haxe_type(m), "Bool")

        self.assertTrue(hoisting.object_member_use("x.foo()", "x"))
        self.assertTrue(hoisting.object_member_use("x[0] = 1", "x"))
        self.assertFalse(hoisting.object_member_use("obj.x.foo()", "x"))
        self.assertFalse(hoisting.object_member_use("ax.foo()", "x"))

    def test_cast_promoted_local_downcasts(self) -> None:
        body = (
            "   var _loc1_:Base;\n"
            "   var _loc2_:Dynamic;\n"
            "   var _loc3_:Sub;\n"
            "   var _loc4_:Dynamic;\n"
            "   _loc5_ = _loc1_;\n"
            "   _loc5_ = _loc2_;\n"
            "   _loc5_ = _loc3_;\n"
            "   if (_loc4_ is Sub) {\n"
            "      _loc5_ = _loc4_;\n"
            "   }\n"
        )
        self.assertEqual(hoisting.cast_promoted_local_downcasts(body, {}), body)
        out = hoisting.cast_promoted_local_downcasts(body, {"_loc5_": "Sub"})
        self.assertIn("   _loc5_ = cast _loc1_;", out)
        self.assertIn("   _loc5_ = _loc2_;", out)
        self.assertIn("   _loc5_ = _loc3_;", out)
        self.assertIn("      _loc5_ = cast _loc4_;", out)

    def test_drop_string_literal_wrappers(self) -> None:
        src = (
            'var a = Std.string("hi");\n'
            "var b = Std.string('ok');\n"
            'var c = Std.string("n=" + x);\n'
            'var d = Std.string(val);\n'
            'var e = Std.string(fn(Std.string("nested")));\n'
            'var f = Std.string(unclosed;'
        )
        out = hoisting.drop_string_literal_wrappers(src)
        self.assertIn('var a = "hi";', out)
        self.assertIn("var b = 'ok';", out)
        self.assertIn('var c = "n=" + x;', out)
        self.assertIn("var d = Std.string(val);", out)
        self.assertIn('var e = Std.string(fn("nested"));', out)
        self.assertIn("var f = Std.string(unclosed;", out)

    def test_restore_catch_variables_and_guards(self) -> None:
        src = (
            "function foo():void {\n"
            "   var _loc2_:* = null as Error;\n"
            "   try { a(); }\n"
            "   catch(_loc_e_1:Error) {\n"
            "      _loc2_ = _loc_e_1;\n"
            "      trace(_loc2_);\n"
            "   }\n"
            "   try { b(); }\n"
            "   catch(_loc_e_2:Error) {\n"
            "      _loc2_ = _loc_e_2;\n"
            "      trace(_loc2_);\n"
            "   }\n"
            "}\n"
        )
        out = hoisting.restore_catch_variables(src)
        self.assertNotIn("var _loc2_:* = null as Error;", out)
        self.assertEqual(out.count("catch(_loc2_:Error)"), 2)
        self.assertNotIn("_loc_e_", out)

        # Disabled flag returns unchanged.
        hoisting.RESTORE_CATCH_VARIABLES = False
        self.assertEqual(hoisting.restore_catch_variables(src), src)
        hoisting.RESTORE_CATCH_VARIABLES = True

        # Mismatched catch types, extra _loc_e_ use, or outside reference to _loc2_ must not rewrite.
        mismatched = (
            "function f():void {\n"
            "   var _loc2_:* = null as Error;\n"
            "   catch(_loc_e_1:Error) {\n      _loc2_ = _loc_e_1;\n   }\n"
            "   catch(_loc_e_2:TypeError) {\n      _loc2_ = _loc_e_2;\n   }\n"
            "}\n"
        )
        self.assertEqual(hoisting.restore_catch_variables(mismatched), mismatched)

        extra_e_use = (
            "function f():void {\n"
            "   var _loc2_:* = null as Error;\n"
            "   catch(_loc_e_1:Error) {\n      _loc2_ = _loc_e_1;\n      log(_loc_e_1);\n   }\n"
            "}\n"
        )
        self.assertEqual(hoisting.restore_catch_variables(extra_e_use), extra_e_use)

        outside_use = (
            "function f():void {\n"
            "   var _loc2_:* = null as Error;\n"
            "   catch(_loc_e_1:Error) {\n      _loc2_ = _loc_e_1;\n   }\n"
            "   return _loc2_;\n"
            "}\n"
        )
        self.assertEqual(hoisting.restore_catch_variables(outside_use), outside_use)

    def test_restore_unused_catch_variables(self) -> None:
        src = (
            "function f():void {\n"
            "   var _loc2_:* = null as Error;\n"
            "   try { work(); }\n"
            "   catch(_loc_e_1:Error) {\n"
            "      fallback();\n"
            "   }\n"
            "}\n"
            "function g():void {\n"
            "   var _loc3_:* = null;\n"
            "   try { work(); }\n"
            "   catch(_loc_e_2:*) {\n"
            "      fallback();\n"
            "   }\n"
            "}\n"
        )
        out = hoisting.restore_unused_catch_variables(src)
        self.assertIn("catch(_loc2_:Error)", out)
        self.assertIn("catch(_loc3_:*)", out)
        self.assertNotIn("var _loc2_", out)
        self.assertNotIn("var _loc3_", out)

        hoisting.RESTORE_CATCH_VARIABLES = False
        self.assertEqual(hoisting.restore_unused_catch_variables(src), src)
        hoisting.RESTORE_CATCH_VARIABLES = True

        # Non-matching cases: catch var used, multiple catches, decl after catch, garbage before {.
        skip_cases = [
            "function f():void {\n   var _loc2_:* = null as Error;\n   catch(_loc_e_1:Error) { log(_loc_e_1); }\n}\n",
            "function f():void {\n   var _loc2_:* = null as Error;\n   catch(_loc_e_1:Error) {} catch(_loc_e_2:Error) {}\n}\n",
            "function f():void {\n   catch(_loc_e_1:Error) {}\n   var _loc2_:* = null as Error;\n}\n",
            "function f():void {\n   var _loc2_:* = null as Error;\n   catch(_loc_e_1:Error) junk {}\n}\n",
        ]
        for case in skip_cases:
            self.assertEqual(hoisting.restore_unused_catch_variables(case), case)

    def test_restore_static_increments_inline_prefix_postfix_and_stores(self) -> None:
        src = (
            "function f():void {\n"
            "   var _temp_1:*;\n"
            "   var x:int = (_temp_1 = Counter, _temp_1.n = int(_temp_1.n + 1));\n"
            "   var y:int = (_temp_1 = Counter, _temp_1.n = uint(_temp_1.n - 1));\n"
            "}\n"
            "function g():void {\n"
            "   var _loc1_:int;\n"
            "   var _temp_2:* = class_10;\n"
            "   var a:int = _temp_2.hits = int(_temp_2.hits + 1);\n"
            "   _temp_2.hits = (_loc1_ = int(_temp_2.hits)) + 1;\n"
            "   this.saved = _loc1_;\n"
            "   _temp_2.flag = true;\n"
            "}\n"
            "function h():void {\n"
            "   var _temp_3:* = Foo;\n"
            "   _temp_3.v = int(_temp_3.v - 1);\n"
            "   trace(_temp_3.other);\n"
            "}\n"
        )
        out = hoisting.restore_static_increments(src)
        self.assertIn("var x:int = (++Counter.n);", out)
        self.assertIn("var y:int = (--Counter.n);", out)
        self.assertNotIn("var _temp_1:*;", out)
        self.assertIn("var a:int = ++class_10.hits;", out)
        self.assertIn("this.saved = class_10.hits++;", out)
        self.assertIn("class_10.flag = true;", out)
        self.assertNotIn("var _loc1_:int;", out)
        self.assertNotIn("var _temp_2:*", out)
        # h() has standalone statement (not after = ( , [) and a read of _temp_3.other -> preserved.
        self.assertIn("var _temp_3:* = Foo;", out)
        self.assertIn("_temp_3.v = int(_temp_3.v - 1);", out)

        hoisting.RESTORE_STATIC_INCREMENTS = False
        self.assertEqual(hoisting.restore_static_increments(src), src)

    def test_common_block_declaration(self) -> None:
        decl_re = re.compile(r"var (?P<name>_loc1_):int(?: = (?P<default>\d+))?;")
        body = (
            "var _loc1_:int = 0;\n"
            "if (ok)\n"
            "{\n"
            "   setup();\n"
            "   _loc1_ = 5;\n"
            "   use(_loc1_);\n"
            "}\n"
        )
        decl = decl_re.search(body)
        self.assertIsNotNone(decl)
        res = hoisting._common_block_declaration(body, decl, keep_default=False)
        self.assertIsNotNone(res)
        pos, indent, init = res
        self.assertEqual(body[pos:body.find("\n", pos)], "   _loc1_ = 5;")
        self.assertEqual(indent, "   ")
        self.assertEqual(init, "")

        res_default = hoisting._common_block_declaration(body, decl, keep_default=True)
        self.assertEqual(res_default[2], " = 0")

        # Rejected cases: unused, read before store, self-ref store, inside switch, do-while line.
        for bad in (
            "var _loc1_:int;\n",
            "var _loc1_:int;\nif (a) {\n   use(_loc1_);\n}\n",
            "var _loc1_:int;\nif (a) {\n   _loc1_ = _loc1_ + 1;\n}\n",
            "var _loc1_:int;\nswitch (x) {\n   _loc1_ = 1;\n}\n",
            "var _loc1_:int;\n{\n   do { a(); }\n   while (b) { _loc1_ = 1; }\n}\n",
        ):
            m = decl_re.search(bad)
            self.assertIsNone(hoisting._common_block_declaration(bad, m), bad)

    def test_move_instance_field_initializers_and_ordering(self) -> None:
        # Without constructor -> synthesizes new().
        no_ctor = (
            "class Foo {\n"
            "   public var keep:Int = 5;\n"
            "   public var ref:Int = this.keep;\n"
            "   public var other:Int = Other.mVal;\n"
            "}\n"
        )
        out = hoisting.move_instance_field_initializers(no_ctor, "Foo")
        self.assertIn("public var keep:Int = 5;", out)
        self.assertIn("public var other:Int = Other.mVal;", out)
        self.assertIn("public var ref:Int;", out)
        self.assertIn("public function new()", out)
        self.assertIn("ref = this.keep;", out)

        # QUALIFIED_INITIALIZERS_STAY=False moves Other.mVal too.
        hoisting.QUALIFIED_INITIALIZERS_STAY = False
        self.assertTrue(hoisting.instance_initializer_needs_constructor("Other.mVal"))
        hoisting.QUALIFIED_INITIALIZERS_STAY = True
        self.assertFalse(hoisting.instance_initializer_needs_constructor("Other.mVal"))
        self.assertTrue(hoisting.instance_initializer_needs_constructor("mVal"))
        self.assertTrue(hoisting.instance_initializer_needs_constructor("a = 1"))

        # With constructor and field_init_order: anchors moved and chained literal fields,
        # and reverts unanchored literal fields back to field declarations.
        state.load_field_init_order({"Bar": ["first", "second", "third", "orphan"]})
        with_ctor = (
            "class Bar {\n"
            "   public var second:Int = mSeed;\n"
            "   public var third:Int = 99;\n"
            "   public var orphan:Int = 7;\n"
            "   public function new() {\n"
            "      first = 1;\n"
            "   }\n"
            "}\n"
        )
        out2 = hoisting.move_instance_field_initializers(with_ctor, "Bar")
        self.assertIn("public var second:Int;", out2)
        self.assertIn("public var third:Int;", out2)
        self.assertIn("public var orphan:Int;", out2)
        ctor_body = out2[out2.index("function new()"):]
        self.assertLess(ctor_body.index("first = 1;"), ctor_body.index("second = mSeed;"))
        self.assertLess(ctor_body.index("second = mSeed;"), ctor_body.index("third = 99;"))
        self.assertLess(ctor_body.index("third = 99;"), ctor_body.index("orphan = 7;"))

        # Literal move whose predecessor cannot be anchored in ctor reverts back to field decl.
        state.load_field_init_order({"Baz": ["missingAnchor", "movedExpr", "litAfter"]})
        revert_src = (
            "class Baz {\n"
            "   public var movedExpr:Int = mSeed;\n"
            "   public var litAfter:Int = 42;\n"
            "   public function new() {\n"
            "      super();\n"
            "   }\n"
            "}\n"
        )
        reverted = hoisting.move_instance_field_initializers(revert_src, "Baz")
        self.assertIn("public var movedExpr:Int;", reverted)
        self.assertIn("public var litAfter:Int = 42;", reverted)
        self.assertIn("movedExpr = mSeed;", reverted)

        # No-op cases.
        self.assertEqual(hoisting.move_instance_field_initializers(no_ctor, None), no_ctor)
        self.assertEqual(hoisting.move_instance_field_initializers(no_ctor, "Missing"), no_ctor)

    def test_order_field_initializers(self) -> None:
        state.load_field_init_order({"class_5": ["a", "b", "c"]})
        src = (
            "class Class_5 {\n"
            "   public var a:Int = 1;\n"
            "   public var b:Int = 2;\n"
            "   public var c:Int = 3;\n"
            "}\n"
        )
        out = hoisting.order_field_initializers(src, "Class_5")
        self.assertLess(out.index("var c:Int = 3;"), out.index("var b:Int = 2;"))
        self.assertLess(out.index("var b:Int = 2;"), out.index("var a:Int = 1;"))
        # Already ordered -> idempotent.
        self.assertEqual(hoisting.order_field_initializers(out, "Class_5"), out)

        hoisting.ORDER_FIELD_INITIALIZERS = False
        self.assertEqual(hoisting.order_field_initializers(src, "Class_5"), src)

    def test_field_init_order_helpers_and_place_field_initializers(self) -> None:
        state.load_field_init_order({"class_9": ["a", "b", "c", "d"]})
        self.assertEqual(hoisting.original_field_init_order("Class_9"), ["a", "b", "c", "d"])
        self.assertEqual(hoisting.original_field_init_order(None), [])

        order = ["a", "b", "c", "d"]
        self.assertEqual(hoisting.field_init_predecessor(order, "b"), "a")
        self.assertIsNone(hoisting.field_init_predecessor(order, "a"))
        self.assertIsNone(hoisting.field_init_predecessor(["a", "a"], "a"))
        # Chained initializer `c = b = 1` skips `b` and finds predecessor `a`.
        self.assertEqual(hoisting.field_init_predecessor(order, "c", "b = 1"), "a")
        self.assertIsNone(hoisting.field_init_predecessor(order, "c", "d = 1"))
        self.assertTrue(hoisting.field_init_is_first(order, "b", "a = 0"))
        self.assertFalse(hoisting.field_init_is_first(["a", "a"], "a", "0"))

        ctor = "\n   this.a = 1;\n"
        anchor = hoisting.field_init_anchor(ctor, "a", "   ")
        self.assertIsNotNone(anchor)
        self.assertEqual(anchor.group(0), "   this.a = 1;")

        # place_field_initializers places `first` at head when no super(), then chains `b`, leaving `x` leading.
        ctor_out, leading = hoisting.place_field_initializers(
            "\n   b = 2;\n",
            [("a", "1"), ("c", "3"), ("x", "9")],
            ["a", "b", "c"],
            default_indent="   ",
        )
        self.assertEqual(leading, [("x", "9")])
        self.assertLess(ctor_out.index("a = 1;"), ctor_out.index("b = 2;"))
        self.assertLess(ctor_out.index("b = 2;"), ctor_out.index("c = 3;"))

        # Empty ctor with no default_indent returns untouched.
        self.assertEqual(hoisting.place_field_initializers("", [("a", "1")], order), ("", [("a", "1")]))

    def test_restore_temp_receivers(self) -> None:
        state.load_temp_receivers({
            "Foo/bar": {
                "hp": [["@0", "++"]],
                "mp": [["@1", "+"], ["@2", "-"]],
                "score": ["@3"],
                "slot": [["arr[i]", "++"]],
                "bad": [["@99", "++"]],
                "noneHead": [[None, "++"]],
            }
        })
        src = (
            "class Foo {\n"
            "   function bar(p:Hero, ...rest):void {\n"
            "      var _loc3_:Obj = getObj();\n"
            "      _temp_1.hp++;\n"
            "      p.mp += 1;\n"
            "      _temp_2.mp -= 2;\n"
            "      _temp_3.score += 5;\n"
            "      _temp_4.slot++;\n"
            "      _temp_5.bad++;\n"
            "      _temp_6.noneHead++;\n"
            '      var s:String = "_temp_1.hp++";\n'
            "   }\n"
            "   function declOnly():void;\n"
            "}\n"
        )
        out = hoisting.restore_temp_receivers(src)
        self.assertIn("this.hp++;", out)
        self.assertIn("rest.mp -= 2;", out)
        self.assertIn("_loc3_.score += 5;", out)
        self.assertIn("_temp_4 = arr[i];\n      _temp_4.slot++;", out)
        # @99 is not declared in body and None head is unresolved -> left untouched.
        self.assertIn("_temp_5.bad++;", out)
        self.assertIn("_temp_6.noneHead++;", out)
        # String literal preserved.
        self.assertIn('"_temp_1.hp++"', out)

        # Conflict across fields rejects _temp_1.
        conflict_body = (
            "   other.a += 1;\n   _temp_1.a -= 1;\n"
            "   other.b += 1;\n   _temp_1.b -= 1;\n"
        )
        self.assertEqual(
            hoisting._restore_method_temp_receivers(
                conflict_body,
                {
                    "a": [["other", "+"], ["x", "-"]],
                    "b": [["other", "+"], ["y", "-"]],
                },
                "",
            ),
            conflict_body,
        )
        # Non-orphan mismatch rejects site.
        mismatch_body = "   other.a += 1;\n   _temp_1.a -= 1;\n"
        self.assertEqual(
            hoisting._restore_method_temp_receivers(
                mismatch_body, {"a": [["expected", "+"], ["@0", "-"]]}, ""
            ),
            mismatch_body,
        )
        # Op mismatch rejects site.
        self.assertEqual(
            hoisting._restore_method_temp_receivers(
                mismatch_body, {"a": [["other", "*"], ["@0", "-"]]}, ""
            ),
            mismatch_body,
        )
        # Length mismatch (with non-unanimous heads) rejects site.
        self.assertEqual(
            hoisting._restore_method_temp_receivers(
                mismatch_body, {"a": [["other", "+"], ["@0", "-"], ["third", "+"]]}, ""
            ),
            mismatch_body,
        )
        # Disabled flag returns text untouched.
        hoisting.RESTORE_TEMP_RECEIVERS = False
        self.assertEqual(hoisting.restore_temp_receivers(src), src)

    def test_restore_and_cast_container_element_types(self) -> None:
        state.load_element_types({
            "fields": {
                "mItems": {"class": "Bag", "type": "Array", "element": "Item"},
                "mOther": {"class": "Other", "type": "StringMap", "element": "Int"},
            },
            "class_fields": {
                "Bag/mLocalMap": {"class": "Bag", "type": "IntMap", "element": "String"},
            },
            "locals": {
                "Bag/run": {
                    "1": "Item",
                    "2": "EnumValue",
                    "3": "Vector<Int>",
                },
            },
            "params": {
                "methods": {"Bag/run": {"1": "Item"}},
                "calls": {"consume": ["1", "2"]},
            },
        })
        src = (
            "class Bag {\n"
            "      public var mItems:Array<Dynamic>;\n"
            "      private var mLocalMap:IntMap<Dynamic>;\n"
            "      public var mWrongKind:StringMap<Dynamic>;\n"
            "   function run(param1:Array<Dynamic>):Void {\n"
            "      var _loc1_:Array<Dynamic> = getRaw();\n"
            "      var _loc2_:Array<Dynamic> = [];\n"
            "      var _loc3_:Array<Dynamic> = [];\n"
            "      var _loc4_:Array<Dynamic> = this.mItems;\n"
            "      var _loc5_:IntMap<Dynamic> = mLocalMap;\n"
            "      var _loc6_:Array<Dynamic> = this.mItems;\n"
            "      _loc6_ = null;\n"
            "      mItems = makeRaw();\n"
            "      mLocalMap = new IntMap();\n"
            "      consume(rawArg, null);\n"
            "   }\n"
            "   function consume(a:Array<Item>, b:Array<Item>):Void {}\n"
            "}\n"
        )
        typed = hoisting.restore_container_element_types(src, "Bag")
        self.assertIn("public var mItems:Array<Item>;", typed)
        self.assertIn("private var mLocalMap:IntMap<String>;", typed)
        self.assertIn("function run(param1:Array<Item>):Void", typed)
        self.assertIn("var _loc1_:Array<Item> = getRaw();", typed)
        # Wide element (EnumValue) and Vector<...> stay Dynamic.
        self.assertIn("var _loc2_:Array<Dynamic> = [];", typed)
        self.assertIn("var _loc3_:Array<Dynamic> = [];", typed)
        # Local copies from own/global fields specialize unless reassigned.
        self.assertIn("var _loc4_:Array<Item> = this.mItems;", typed)
        self.assertIn("var _loc5_:IntMap<String> = mLocalMap;", typed)
        self.assertIn("var _loc6_:Array<Dynamic> = this.mItems;", typed)

        casted = hoisting.cast_container_element_stores(typed, "Bag")
        self.assertIn("var _loc1_:Array<Item> = cast (getRaw());", casted)
        self.assertIn("mItems = cast (makeRaw());", casted)
        self.assertIn("mLocalMap = new IntMap();", casted)
        self.assertIn("consume(cast (rawArg), null);", casted)
        # Function declaration of consume is NOT treated as a call site.
        self.assertIn("function consume(a:Array<Item>, b:Array<Item>):Void", casted)

        state.ELEMENT_TYPED_CONTAINERS = False
        self.assertEqual(hoisting.restore_container_element_types(src, "Bag"), src)
        self.assertEqual(hoisting.cast_container_element_stores(typed, "Bag"), typed)

    def test_restore_double_literal_stores(self) -> None:
        state.load_element_types({
            "double_stores": {
                "Hero/tick": {"x": ["0"], "y": ["1"]},
                "Hero/withClosure": {"x": ["0"]},
            },
            "double_store_int_owners": {"x": ["class_7"]},
            "double_store_receiver_fields": {"mOther": "pkg.Class_7", "mGood": "Hero"},
        })
        src = (
            "class Hero {\n"
            "   function tick(p:Class_7, ok:Hero):Void {\n"
            "      var loc:Class_7 = p;\n"
            "      x = 0;\n"
            "      this.x = 0;\n"
            "      ok.x = 0;\n"
            "      mGood.x = 0;\n"
            "      loc.x = 0;\n"
            "      p.x = 0;\n"
            "      mOther.x = 0;\n"
            "      a.mOther.x = 0;\n"
            "      unknown.x = 0;\n"
            "      y = 1;\n"
            "   }\n"
            "   function withClosure():Void { var f = function() { x = 0; }; }\n"
            "}\n"
        )
        out = hoisting.restore_double_literal_stores(src, "Hero")
        self.assertIn("      x = 0.0;", out)
        self.assertIn("      this.x = 0.0;", out)
        self.assertIn("      ok.x = 0.0;", out)
        self.assertIn("      mGood.x = 0.0;", out)
        self.assertIn("      y = 1.0;", out)
        # Blocked receivers stay integer literals.
        self.assertIn("      loc.x = 0;", out)
        self.assertIn("      p.x = 0;", out)
        self.assertIn("      mOther.x = 0;", out)
        self.assertIn("      a.mOther.x = 0;", out)
        self.assertIn("      unknown.x = 0;", out)
        # Function containing nested closure is skipped.
        self.assertIn("var f = function() { x = 0; };", out)

    def test_numeric_literal_tokens_double_literals_and_uint_markers(self) -> None:
        tokens = hoisting.numeric_literal_tokens("a = -1 + 0x10 - 2 + 3.5 + 1e2;")
        self.assertEqual([v for v, _, _ in tokens], [-1.0, 16.0, 2.0, 3.5, 100.0])

        state.load_element_types({
            "double_literals": {
                "MathBox/calc": {
                    "values": [1.0, 16.0, 2.5, 7.0],
                    "doubles": [0, 1, 2],
                    "uints": [3],
                },
                "MathBox/mismatch": {
                    "values": [99.0],
                    "doubles": [0],
                },
            },
            "uint_consts": {
                "MathBox/stores": {"42": 2, "99": 1},
            },
        })
        src = (
            "class MathBox {\n"
            "   function calc():Void {\n"
            '      var s:String = "1 0x10 7";\n'
            "      var a = 1 + 0x10 + 2.5;\n"
            "      var u = 7;\n"
            "   }\n"
            "   function mismatch():Void { var a = 1; }\n"
            "   function stores():Void {\n"
            "      a = 42;\n"
            "      b = port.runtime.As3.toUInt(42);\n"
            "      c = 99;\n"
            "      d = 99;\n"
            "   }\n"
            "}\n"
        )
        out = hoisting.restore_double_literals(src, "MathBox")
        self.assertIn("var a = 1.0 + 16.0 + 2.5;", out)
        self.assertIn("var u = 0007;", out)
        self.assertIn('var s:String = "1 0x10 7";', out)
        self.assertIn("function mismatch():Void { var a = 1; }", out)

        marked = hoisting.restore_uint_literal_markers(
            out + ' var t = "0009"; var z = port.runtime.As3.toUInt(00012);'
        )
        self.assertIn("var u = port.runtime.As3.uintConst(7);", marked)
        self.assertIn("var z = port.runtime.As3.uintConst(12);", marked)
        self.assertIn('var t = "0009";', marked)
        # Fast path without UINT_MARKER.
        self.assertEqual(hoisting.restore_uint_literal_markers("var x = 1;"), "var x = 1;")

        consts = hoisting.restore_uint_constant_stores(src, "MathBox")
        self.assertIn("a = port.runtime.As3.uintConst(42);", consts)
        self.assertIn("b = port.runtime.As3.uintConst(42);", consts)
        # Count mismatch (2 occurrences vs expected 1) leaves 99 untouched.
        self.assertIn("c = 99;", consts)

    def test_uninitialize_hoisted_locals_basic_if_else_and_try_scoping(self) -> None:
        state.load_hoisted_locals({
            "Demo/basic": {"1": "int", "2": "nan", "3": "Foo", "4": "*", "5": "uint"},
            "Demo/tryFn": {"1": "Foo"},
            "Demo/badType": {"1": "int"},
            "Demo/otherTyped": {"1": "Foo"},
        })
        src = (
            "class Demo {\n"
            "   function basic(cond:Boolean):void {\n"
            "      var _loc1_:int = 0;\n"
            "      var _loc2_:Number = NaN;\n"
            "      var _loc3_:* = null as Foo;\n"
            "      var _loc4_:* = null;\n"
            "      var _loc5_:uint = 0;\n"
            "      if (cond) {\n"
            "         _loc1_ = 10;\n"
            "         _loc2_ = 1.5;\n"
            "         _loc3_ = makeFoo();\n"
            "         _loc4_ = 1;\n"
            "      } else {\n"
            "         _loc1_ = 20;\n"
            "         _loc2_ = 2.5;\n"
            "         _loc3_ = makeFoo2();\n"
            "         _loc4_ = 2;\n"
            "      }\n"
            "      use(_loc1_, _loc2_, _loc3_, _loc4_, _loc5_);\n"
            "   }\n"
            "   function tryFn():void {\n"
            "      var _loc1_:* = null as Foo;\n"
            "      try\n"
            "      {\n"
            "         _loc1_ = makeFoo();\n"
            "         use(_loc1_);\n"
            "      }\n"
            "      catch(e:Error)\n"
            "      {\n"
            "         _loc1_ = fallbackFoo();\n"
            "         log(_loc1_);\n"
            "      }\n"
            "   }\n"
            "   function badType():void {\n"
            "      var _loc1_:Number = NaN;\n"
            "      if (a) { _loc1_ = 1; }\n"
            "   }\n"
            "   function otherTyped(param1:Bar):void {\n"
            "      var _loc1_:* = null as Foo;\n"
            "      if (a) {\n"
            "         _loc1_ = param1;\n"
            "         use(_loc1_);\n"
            "      }\n"
            "   }\n"
            "}\n"
        )
        out = hoisting.uninitialize_hoisted_locals(src)
        self.assertIn("var _loc1_:int;", out)
        self.assertIn("var _loc2_:Number;", out)
        self.assertIn("var _loc3_:Foo/*hoisted*/;", out)
        self.assertIn("var _loc4_:*;", out)
        # _loc5_ is read without prior store -> stays initialized, but uint kind doesn't abort others.
        self.assertIn("var _loc5_:uint = 0;", out)

        # tryFn moves _loc1_ declaration into both try and catch blocks.
        try_fn = out[out.index("function tryFn"):out.index("function badType")]
        self.assertEqual(try_fn.count("var _loc1_:Foo/*hoisted*/;"), 2)

        # badType and otherTyped remain unchanged.
        self.assertIn("var _loc1_:Number = NaN;", out[out.index("function badType"):])
        self.assertIn("var _loc1_:* = null as Foo;", out[out.index("function otherTyped"):])

    def test_uninitialize_hoisted_locals_rescope_and_else_wrap(self) -> None:
        state.load_hoisted_locals({
            "Demo/rescopeFn": {"1": "int", "2": "int"},
            "Demo/elseWrapFn": {"1": "int"},
        })
        src = (
            "class Demo {\n"
            "   function rescopeFn(cond:Boolean):void {\n"
            "      var _loc1_:int = 0;\n"
            "      var _loc2_:int = 0;\n"
            "      var _loc3_:int = 0;\n"
            "      if (cond)\n"
            "      {\n"
            "         _loc1_ = 1;\n"
            "         use(_loc1_);\n"
            "      }\n"
            "      _loc2_ = 5;\n"
            "      _loc3_ = 7;\n"
            "      if (cond)\n"
            "      {\n"
            "         use(_loc2_, _loc3_);\n"
            "      }\n"
            "      else\n"
            "      {\n"
            "         log(_loc2_);\n"
            "      }\n"
            "      if (cond)\n"
            "      {\n"
            "         _loc2_ = 9;\n"
            "         use(_loc2_);\n"
            "      }\n"
            "   }\n"
            "   function elseWrapFn(cond:Boolean):void {\n"
            "      var _loc1_:int = 0;\n"
            "      var _loc2_:int = 0;\n"
            "      _loc2_ = 1;\n"
            "      if (cond)\n"
            "      {\n"
            "         return;\n"
            "      }\n"
            "      do\n"
            "      {\n"
            "         step(_loc2_);\n"
            "      } while (more());\n"
            "      _loc1_ = 42;\n"
            "      use(_loc1_);\n"
            "   }\n"
            "}\n"
        )
        out = hoisting.uninitialize_hoisted_locals(src)
        rescope_part = out[out.index("function rescopeFn"):out.index("function elseWrapFn")]
        self.assertIn("var _loc1_:int;", rescope_part)
        self.assertIn("var _loc2_:int = 5;", rescope_part)
        self.assertIn("var _loc3_:int = 7;", rescope_part)
        self.assertIn("var _loc2_:int = 9;", rescope_part)
        self.assertNotIn("var _loc2_:int = 0;", rescope_part)
        self.assertNotIn("var _loc3_:int = 0;", rescope_part)
        # Top-level segment wrapped in its own block with indented statements.
        self.assertIn("      {\n         var _loc2_:int = 5;", rescope_part)

        # In elseWrapFn, `do` blocks _rescope_hoisted_body, so _else_wrap_hoisted_body wraps after `if (...) { return; }`.
        else_part = out[out.index("function elseWrapFn"):]
        self.assertIn("var _loc1_:int;", else_part)
        self.assertIn("else\n      {", else_part)

        # Rejection cases for _rescope_hoisted_body:
        # 1) overlapping group where same var would be re-declared in same block.
        overlap_body = (
            "\n"
            "   var _loc1_:int = 0;\n"
            "   var _loc2_:int = 0;\n"
            "   _loc1_ = 1;\n"
            "   _loc2_ = 2;\n"
            "   use(_loc1_);\n"
            "   _loc1_ = 3;\n"
            "   use(_loc1_, _loc2_);\n"
            "   if (a)\n"
            "   {\n"
            "      _loc1_ = 4;\n"
            "      use(_loc1_);\n"
            "   }\n"
        )
        self.assertIsNone(hoisting._rescope_hoisted_body(overlap_body, {"1": "int"}, 1))

        # 2) switch block is not a plain block.
        switch_body = (
            "\n"
            "   var _loc1_:int = 0;\n"
            "   _loc1_ = 1;\n"
            "   use(_loc1_);\n"
            "   switch (x)\n"
            "   {\n"
            "      _loc1_ = 2;\n"
            "   }\n"
        )
        self.assertIsNone(hoisting._rescope_hoisted_body(switch_body, {"1": "int"}, 1))

        # 3) _else_wrap_hoisted_body skips when tail contains a top-level var declaration.
        var_tail_body = (
            "\n"
            "   var _loc1_:int = 0;\n"
            "   if (cond)\n"
            "   {\n"
            "      return;\n"
            "   }\n"
            "   var extra:int = 1;\n"
            "   _loc1_ = extra;\n"
            "   use(_loc1_);\n"
        )
        self.assertIsNone(hoisting._else_wrap_hoisted_body(var_tail_body, {"1": "int"}))

    def test_maybe_read_unstored_edge_cases(self) -> None:
        # Read without store.
        self.assertTrue(hoisting._maybe_read_unstored("\n   use(_loc1_);\n", "_loc1_", 0))
        # Unused returns False.
        self.assertFalse(hoisting._maybe_read_unstored("\n   other();\n", "_loc1_", 0))
        # Store in `if` only without `else`, then read after -> True.
        if_only = "\n   if (a) {\n      _loc1_ = 1;\n   }\n   use(_loc1_);\n"
        self.assertTrue(hoisting._maybe_read_unstored(if_only, "_loc1_", 0))
        # Store in `if` and read-before-store in `else`, then read after -> True.
        bad_else = "\n   if (a) {\n      _loc1_ = 1;\n   } else {\n      use(_loc1_);\n   }\n   use(_loc1_);\n"
        self.assertTrue(hoisting._maybe_read_unstored(bad_else, "_loc1_", 0))
        # Store in `if`, unrelated `else`, then store and read after -> False.
        re_stored = "\n   if (a) {\n      _loc1_ = 1;\n   } else {\n      noop();\n   }\n   _loc1_ = 2;\n   use(_loc1_);\n"
        self.assertFalse(hoisting._maybe_read_unstored(re_stored, "_loc1_", 0))
        # Store inside `while`, then read after -> True.
        while_only = "\n   while (a) {\n      _loc1_ = 1;\n   }\n   use(_loc1_);\n"
        self.assertTrue(hoisting._maybe_read_unstored(while_only, "_loc1_", 0))

    def test_default_constructor_interface_members_and_primitive_nulls(self) -> None:
        cls = "class MyType extends Base {\n   public var x:Int;\n}\n"
        with_super = hoisting.add_default_constructor(cls, "MyType", class_extends=True)
        self.assertIn("public function new()\n   {\n      super();\n   }", with_super)
        # Idempotent when constructor already exists.
        self.assertEqual(hoisting.add_default_constructor(with_super, "MyType", class_extends=True), with_super)

        no_ext = hoisting.add_default_constructor("class Plain {\n}\n", "Plain", class_extends=False)
        self.assertIn("public function new()\n   {\n   }", no_ext)
        self.assertEqual(hoisting.add_default_constructor("class Plain {}", None), "class Plain {}")

        iface = "interface Class_122 {\n   function foo():Void;\n}\n"
        patched = hoisting.add_known_interface_dynamic_members(iface, "class_122")
        self.assertIn("var mHeldByPower:Class_5;", patched)
        self.assertEqual(hoisting.add_known_interface_dynamic_members(patched, "Class_122"), patched)
        self.assertEqual(hoisting.add_known_interface_dynamic_members(iface, "Other"), iface)

        nulls = (
            'var a:Int = null;\n'
            'var b:UInt = null;\n'
            'var c:Float = null;\n'
            'var d:Bool = null;\n'
            'var s:String = "x:Int = null; y:Bool = null;";\n'
        )
        norm = hoisting.normalize_primitive_null_defaults(nulls)
        self.assertIn("var a:Int = 0;", norm)
        self.assertIn("var b:UInt = 0;", norm)
        self.assertIn("var c:Float = 0;", norm)
        self.assertIn("var d:Bool = false;", norm)
        self.assertIn('"x:Int = null; y:Bool = null;"', norm)


if __name__ == "__main__":
    unittest.main()
