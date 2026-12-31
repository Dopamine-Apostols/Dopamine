"""Unit tests for engine/tools/as3_to_haxe_passes/expressions.py."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = str(ROOT / "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

from tools.as3_to_haxe_passes import expressions, state  # noqa: E402

H = state.AS3_HELPER


class TestNegatedLogicalAndRestCallbacks(unittest.TestCase):
    def test_convert_negated_logical_values_bare_and_parenthesized(self) -> None:
        self.assertEqual(
            expressions.convert_negated_logical_values(f"!{H}.logicalOr(a, b)"),
            f"!{H}.toBool({H}.logicalOr(a, b))",
        )
        self.assertEqual(
            expressions.convert_negated_logical_values(f"!({H}.logicalAnd(x, y))"),
            f"!{H}.toBool({H}.logicalAnd(x, y))",
        )

    def test_convert_negated_logical_values_nested(self) -> None:
        src = f"!{H}.logicalOr(!{H}.logicalAnd(a, b), c)"
        expected = f"!{H}.toBool({H}.logicalOr(!{H}.toBool({H}.logicalAnd(a, b)), c))"
        self.assertEqual(expressions.convert_negated_logical_values(src), expected)

    def test_convert_negated_logical_values_skips_trailing_expr_and_unclosed(self) -> None:
        trailing = f"!({H}.logicalOr(a, b) + 1)"
        self.assertEqual(expressions.convert_negated_logical_values(trailing), trailing)
        unclosed_call = f"!{H}.logicalOr(a, b"
        self.assertEqual(expressions.convert_negated_logical_values(unclosed_call), unclosed_call)
        unclosed_paren = f"!({H}.logicalOr(a, b)"
        self.assertEqual(expressions.convert_negated_logical_values(unclosed_paren), unclosed_paren)

    def test_convert_unused_rest_callbacks(self) -> None:
        src = "var f = function(...args) { return 1; };"
        self.assertEqual(
            expressions.convert_unused_rest_callbacks(src),
            "var f = function(?__rest1:Dynamic, ?__rest2:Dynamic, ?__rest3:Dynamic) { return 1; };",
        )

        typed = "function(x:Int, ...rest:Array):Void { trace(x); }"
        self.assertEqual(
            expressions.convert_unused_rest_callbacks(typed),
            "function(x:Int, ?__rest1:Dynamic, ?__rest2:Dynamic, ?__rest3:Dynamic):Void { trace(x); }",
        )

    def test_convert_unused_rest_callbacks_keeps_used_and_unclosed(self) -> None:
        used = "function(x:Int, ...args) { return args.length + x; }"
        self.assertEqual(expressions.convert_unused_rest_callbacks(used), used)
        unclosed = "function(...args) { return 1;"
        self.assertEqual(expressions.convert_unused_rest_callbacks(unclosed), unclosed)


class TestOperatorPrecedence(unittest.TestCase):
    def test_fix_as3_multiplicative_modulo_precedence(self) -> None:
        self.assertEqual(
            expressions.fix_as3_multiplicative_modulo_precedence("a * b % c"),
            "(a * b) % c",
        )
        self.assertEqual(
            expressions.fix_as3_multiplicative_modulo_precedence("obj.x / -2.5 * y % 4"),
            "(obj.x / -2.5 * y) % 4",
        )
        self.assertEqual(
            expressions.fix_as3_multiplicative_modulo_precedence("a % b"),
            "a % b",
        )

    def test_bitwise_operator_at(self) -> None:
        self.assertEqual(expressions._bitwise_operator_at(">>>= x", 0), ">>>=")
        self.assertEqual(expressions._bitwise_operator_at("=== x", 0), "===")
        self.assertEqual(expressions._bitwise_operator_at("<< x", 0), "<<")
        self.assertEqual(expressions._bitwise_operator_at("& x", 0), "&")
        self.assertIsNone(expressions._bitwise_operator_at("abc", 0))

    def test_fix_as3_bitwise_precedence_mixed_bitwise_and_comparisons(self) -> None:
        # Right child of higher precedence gets parenthesized; leftmost bitwise child (level <= 2) stays flat.
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a | b & c"),
            "a | (b & c)",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a & b | c"),
            "a & b | c",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a | b ^ c & d"),
            "a | (b ^ (c & d))",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a & b == c"),
            "a & (b == c)",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a == b & c"),
            "(a == b) & c",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a & 1 << 2 != 0"),
            "a & (1 << 2 != 0)",
        )

    def test_fix_as3_bitwise_precedence_boundaries_brackets_and_guards(self) -> None:
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("return a | b & c;"),
            "return a | (b & c);",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("x = a | b & c && d & e == 0"),
            "x = a | (b & c) && d & (e == 0)",
        )
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("foo(a | b & c, d ^ e & f)"),
            "foo(a | (b & c), d ^ (e & f))",
        )
        # Single bitwise kind without comparison stays untouched.
        self.assertEqual(
            expressions.fix_as3_bitwise_precedence("a & b & c"),
            "a & b & c",
        )
        # Generics (.<) and backslash guards skip regrouping.
        generic = "Vector.<Int> | a & b"
        self.assertEqual(expressions.fix_as3_bitwise_precedence(generic), generic)
        escaped = "a \\ b | c & d"
        self.assertEqual(expressions.fix_as3_bitwise_precedence(escaped), escaped)
        # Unclosed bracket is appended verbatim without raising.
        unclosed = "(a | b & c"
        self.assertEqual(expressions.fix_as3_bitwise_precedence(unclosed), unclosed)


class TestImportsAndTypeNames(unittest.TestCase):
    def test_convert_package_function_imports(self) -> None:
        src = (
            "import flash.utils.getTimer;\n"
            "import flash.display.Sprite;\n"
            'var s = "getTimer()";\n'
            "var t = getTimer() + obj.getTimer();\n"
            "function getTimer() {}\n"
        )
        expected = (
            "\n"
            "import flash.display.Sprite;\n"
            'var s = "getTimer()";\n'
            f"var t = {H}.getTimer() + obj.getTimer();\n"
            "function getTimer() {}\n"
        )
        self.assertEqual(expressions.convert_package_function_imports(src), expected)

        no_match = "import flash.display.Sprite;\nvar x = getTimer();\n"
        self.assertEqual(expressions.convert_package_function_imports(no_match), no_match)

    def test_convert_package_function_calls(self) -> None:
        src = (
            "var a = flash.utils.getTimer();\n"
            'var b = parseInt("10");\n'
            'var c = "parseInt(1)";\n'
            "var d = obj.parseInt(1);\n"
            "function parseInt(x) {}\n"
        )
        expected = (
            f"var a = {H}.getTimer();\n"
            f'var b = {H}.parseInt("10");\n'
            'var c = "parseInt(1)";\n'
            "var d = obj.parseInt(1);\n"
            "function parseInt(x) {}\n"
        )
        self.assertEqual(expressions.convert_package_function_calls(src), expected)

    def test_qualify_big_window_members(self) -> None:
        src = "var x = HEIGHT + LEFT + obj.TOP + labelOf(a) + obj.valueOf();\n"
        self.assertEqual(expressions.qualify_big_window_members(src, None), src)
        self.assertEqual(expressions.qualify_big_window_members(src, "Other"), src)

        self.assertEqual(
            expressions.qualify_big_window_members(src, "BigWindow"),
            "var x = bh.platform.BigWindow.HEIGHT + bh.platform.BigWindow.LEFT + obj.TOP + labelOf(a) + obj.valueOf();\n",
        )
        self.assertEqual(
            expressions.qualify_big_window_members(src, "SettingsWindow"),
            "var x = bh.platform.BigWindow.HEIGHT + bh.platform.BigWindow.LEFT + obj.TOP + bh.platform.SettingsWindow.labelOf(a) + obj.valueOf();\n",
        )
        self.assertEqual(
            expressions.qualify_big_window_members(src, "LobbySettingsScreen"),
            "var x = HEIGHT + LEFT + obj.TOP + bh.platform.SettingsWindow.labelOf(a) + obj.valueOf();\n",
        )

    def test_normalize_legacy_haxe_internal_imports(self) -> None:
        src = (
            "   import haxe.IMap;\n"
            "   import haxe.ds._IntMap.IntMapKeysIterator;\n"
            "   import flash.display.Sprite;\n"
        )
        expected = (
            "   import port.runtime.LegacyIMap as IMap;\n"
            "   import haxe.ds.IntMapKeysIterator;\n"
            "   import flash.display.Sprite;\n"
        )
        self.assertEqual(expressions.normalize_legacy_haxe_internal_imports(src), expected)

    def test_import_e4x_types(self) -> None:
        self.assertEqual(
            expressions.import_e4x_types("\n\nvar doc:XML = null;\n"),
            "\n\n   import port.runtime.E4X;\nvar doc:XML = null;\n",
        )
        self.assertEqual(
            expressions.import_e4x_types("var list:XMLList;\n"),
            "   import port.runtime.E4X;\nvar list:XMLList;\n",
        )
        comment_only = '// XML\nvar s = "XMLList";\nvar x = obj.XML;\n'
        self.assertEqual(expressions.import_e4x_types(comment_only), comment_only)

    def test_normalize_haxe_type_names(self) -> None:
        src = 'var a:class_42 = new class_7(); var s = "class_42";'
        self.assertEqual(
            expressions.normalize_haxe_type_names(src),
            'var a:Class_42 = new Class_7(); var s = "class_42";',
        )

    def test_rename_std_shadowing_types_and_output_stem(self) -> None:
        src = "var x:Xml = Parser.parse(s); var o = obj.Xml;"
        self.assertEqual(
            expressions.rename_std_shadowing_types(src, "game"),
            "var x:LegacyXml = Parser.parse(s); var o = obj.Xml;",
        )
        self.assertEqual(
            expressions.rename_std_shadowing_types(src, "haxe.xml"),
            "var x:LegacyXml = LegacyParser.parse(s); var o = obj.Xml;",
        )
        qualified = "import haxe.xml.Printer;\nvar p = Printer.print(x); throw new XmlParserException();"
        self.assertEqual(
            expressions.rename_std_shadowing_types(qualified, "game"),
            "import haxe.xml.LegacyPrinter;\nvar p = LegacyPrinter.print(x); throw new LegacyXmlParserException();",
        )

        self.assertEqual(expressions.std_shadow_output_stem(Path("Xml.as")), "LegacyXml")
        self.assertEqual(expressions.std_shadow_output_stem(Path("haxe/xml/Parser.as")), "LegacyParser")
        self.assertEqual(expressions.std_shadow_output_stem(Path("haxe/xml/Printer.as")), "LegacyPrinter")
        self.assertEqual(expressions.std_shadow_output_stem(Path("sub/Xml.as")), "Xml")
        self.assertEqual(expressions.std_shadow_output_stem(Path("Other.as")), "Other")


class TestTypeAndMembershipOperators(unittest.TestCase):
    def test_convert_parenthesized_new(self) -> None:
        self.assertEqual(
            expressions.convert_parenthesized_new("var x = new (cls)(a, b);"),
            f"var x = {H}.createInstance(cls, [a, b]);",
        )
        self.assertEqual(
            expressions.convert_parenthesized_new("new (getCls()) (new (Inner)(1))"),
            f"{H}.createInstance(getCls(), [{H}.createInstance(Inner, [1])])",
        )
        for bad in ("new (cls", "new (cls) x", "new (cls)(1, 2"):
            self.assertEqual(expressions.convert_parenthesized_new(bad), bad)

    def test_convert_as_is_operators_and_helpers(self) -> None:
        self.assertEqual(
            expressions.convert_as_is_operators("var s = obj as Sprite;"),
            f"var s = {H}.asType(obj, Sprite);",
        )
        self.assertEqual(
            expressions.convert_as_is_operators("if (obj is flash.display.MovieClip)"),
            f"if ({H}.isType(obj, flash.display.MovieClip))",
        )
        self.assertEqual(
            expressions.convert_as_is_operators("var v = x as Vector<Vector<Int>>;"),
            f'var v = {H}.asType(x, "Vector<Vector<Int>>");',
        )
        self.assertEqual(
            expressions.convert_as_is_operators("var m = x is IMap;"),
            f'var m = {H}.isType(x, "IMap");',
        )
        self.assertEqual(
            expressions.convert_as_is_operators("if (x as Int > 0)"),
            f"if ({H}.asType(x, Int) > 0)",
        )
        self.assertEqual(expressions.haxe_type_value("IMap"), '"IMap"')
        self.assertEqual(expressions.haxe_type_value("Vector<Int>"), '"Vector<Int>"')
        self.assertEqual(expressions.haxe_type_value("Sprite"), "Sprite")
        # Malformed / empty operands leave span unchanged.
        self.assertEqual(expressions.convert_as_is_operators(" as ;"), " as ;")

    def test_convert_in_operators(self) -> None:
        self.assertEqual(
            expressions.convert_in_operators("if (k in dict)"),
            f"if ({H}.hasKey(dict, k))",
        )
        self.assertEqual(
            expressions.convert_in_operators("for (k in dict) { trace(k); }"),
            "for (k in dict) { trace(k); }",
        )
        self.assertEqual(
            expressions.convert_in_operators("var ok = key in obj.map;"),
            f"var ok = {H}.hasKey(obj.map, key);",
        )
        self.assertEqual(expressions.convert_in_operators(" in ;"), " in ;")


class TestTryFinallyAndLabeledLoops(unittest.TestCase):
    def test_convert_try_finally_variants(self) -> None:
        # Plain try/finally without return -> finallyRun
        src1 = "try { work(); } finally { cleanup(); }"
        self.assertEqual(
            expressions.convert_try_finally(src1),
            f"{H}.finallyRun(function():Void {{ work(); \n}}, function():Void {{ cleanup(); \n}});",
        )

        # try/finally with return -> return finallyValue
        src2 = "try { return compute(); } finally { cleanup(); }"
        self.assertEqual(
            expressions.convert_try_finally(src2),
            f"return {H}.finallyValue(function():Dynamic {{ return compute(); \n}}, function():Void {{ cleanup(); \n}});",
        )

        # try/catch/finally without return -> finallyRun wrapping try+catch
        src3 = "try { work(); } catch (e:Error) { handle(e); } finally { cleanup(); }"
        self.assertEqual(
            expressions.convert_try_finally(src3),
            f"{H}.finallyRun(function():Void {{try\n{{ work(); \n}}catch (e:Error) {{ handle(e); }} \n}}, function():Void {{ cleanup(); \n}});",
        )

        # try/multiple catches/finally with return in catch -> return finallyValue
        src4 = "try { work(); } catch (e:Error) { log(e); } catch (d:Dynamic) { return -1; } finally { cleanup(); }"
        res4 = expressions.convert_try_finally(src4)
        self.assertTrue(res4.startswith(f"return {H}.finallyValue(function():Dynamic {{try\n"))
        self.assertIn("catch (e:Error) { log(e); } catch (d:Dynamic) { return -1; }", res4)
        self.assertIn("cleanup();", res4)

    def test_convert_try_finally_preserves_non_finally_and_malformed(self) -> None:
        no_finally = "try { work(); } catch (e:Dynamic) { handle(e); }"
        self.assertEqual(expressions.convert_try_finally(no_finally), no_finally)
        in_str = 'var s = "try { a(); } finally { b(); }";'
        self.assertEqual(expressions.convert_try_finally(in_str), in_str)
        for bad in (
            "try x();",
            "try { work();",
            "try { work(); } catch x finally { c(); }",
            "try { work(); } catch (e finally { c(); }",
            "try { work(); } catch (e) x finally { c(); }",
            "try { work(); } catch (e) { x; finally { c(); }",
            "try { work(); } finally x();",
            "try { work(); } finally { c();",
        ):
            self.assertEqual(expressions.convert_try_finally(bad), bad)

    def test_lower_switch_label_exits_across_loops(self) -> None:
        src = (
            "loop1:\n"
            "switch (state) {\n"
            "   case 1:\n"
            "      while (cond) {\n"
            "         if (done) {\n"
            "            break loop1;\n"
            "         }\n"
            "      }\n"
            "      break;\n"
            "}\n"
            'return "ok";\n'
        )
        out = expressions.lower_switch_label_exits_across_loops(src)
        self.assertIn('return "ok";\n         }', out)
        self.assertNotIn("break loop1;", out)

        # Direct break inside switch (not across an inner loop) is not rewritten.
        direct = (
            "loop1:\n"
            "switch (state) {\n"
            "   case 1:\n"
            "      break loop1;\n"
            "}\n"
            "return 0;\n"
        )
        self.assertEqual(expressions.lower_switch_label_exits_across_loops(direct), direct)

        # Non-simple follow-up statement prevents lowering.
        non_return = (
            "loop1:\n"
            "switch (state) {\n"
            "   case 1:\n"
            "      while (cond) { break loop1; }\n"
            "}\n"
            "cleanup();\n"
        )
        self.assertEqual(expressions.lower_switch_label_exits_across_loops(non_return), non_return)

        # Unclosed switch block is skipped safely.
        unclosed = "loop1:\nswitch (x) {\n   while (c) { break loop1; }\n"
        self.assertEqual(expressions.lower_switch_label_exits_across_loops(unclosed), unclosed)

    def test_convert_labeled_breaks(self) -> None:
        src = (
            "   loop1:\n"
            "   while (cond) {\n"
            "      if (a) break loop1;\n"
            "      if (b) continue loop1;\n"
            '      var s = "break loop1;";\n'
            "   }\n"
        )
        expected = (
            "   while (cond) {\n"
            "      if (a) break;\n"
            "      if (b) continue;\n"
            '      var s = "break loop1;";\n'
            "   }\n"
        )
        self.assertEqual(expressions.convert_labeled_breaks(src), expected)


class TestSwitchLowering(unittest.TestCase):
    def test_wrap_switch_statements_strips_terminal_breaks_without_shim(self) -> None:
        src = (
            "switch (x)\n"
            "{\n"
            "   case 1:\n"
            "      a();\n"
            "      break;\n"
            "   default:\n"
            "      b();\n"
            "      break;\n"
            "}\n"
        )
        out = expressions.wrap_switch_statements(src)
        self.assertNotIn("while(true)", out)
        self.assertNotIn("break;", out)
        self.assertIn("a();", out)
        self.assertIn("b();", out)

    def test_wrap_switch_statements_shims_mid_case_break_and_direct_continue(self) -> None:
        src = (
            "   switch (x)\n"
            "   {\n"
            "      case 1:\n"
            "         if (skip) {\n"
            "            continue;\n"
            "         }\n"
            "         if (stop) {\n"
            "            break;\n"
            "         }\n"
            "         while (inner) {\n"
            "            if (y) break;\n"
            "            continue;\n"
            "         }\n"
            "         work();\n"
            "         break;\n"
            "   }\n"
        )
        out = expressions.wrap_switch_statements(src)
        self.assertIn("var _switchContinue1:Bool = false;", out)
        self.assertIn("while(true)", out)
        self.assertIn("{ _switchContinue1 = true; break; }", out)
        self.assertIn("if(_switchContinue1)", out)
        # Inner while loop's break/continue remain intact (not direct switch jumps).
        self.assertIn("if (y) break;", out)

    def test_wrap_switch_statements_shim_without_continue_and_nested_and_malformed(self) -> None:
        src = (
            "switch (x) {\n"
            "   case 1:\n"
            "      if (stop) break;\n"
            "      switch (y) {\n"
            "         case 2:\n"
            "            doIt();\n"
            "            break;\n"
            "      }\n"
            "      break;\n"
            "}\n"
        )
        out = expressions.wrap_switch_statements(src)
        self.assertIn("while(true)", out)
        self.assertNotIn("_switchContinue", out)
        # Inner switch had only terminal break, so it should have its break stripped and no second while(true).
        self.assertEqual(out.count("while(true)"), 1)

        for bad in ("switch (x", "switch (x) x;", "switch (x) { case 1:"):
            self.assertEqual(expressions.wrap_switch_statements(bad), bad)

    def test_switch_case_bodies_and_strip_terminal_case_breaks_edge_cases(self) -> None:
        self.assertIsNone(expressions.switch_case_bodies("switch (x) { unclosed"))
        self.assertIsNone(expressions.switch_case_bodies("switch (x) { noLabels(); }"))
        self.assertIsNone(expressions.switch_case_bodies("switch (x) { stray(); \ncase 1:\n a();\n}"))
        no_bodies = "switch (x) { noLabels(); }"
        self.assertEqual(expressions.strip_terminal_case_breaks(no_bodies), no_bodies)

    def test_switch_fallthrough_cases(self) -> None:
        src = (
            "switch (x) {\n"
            "   case 0:\n"
            "   case 1:\n"
            "      fallThrough();\n"
            "   case 2:\n"
            "      done();\n"
            "      break;\n"
            "   case 3:\n"
            "      return 1;\n"
            "   case 4:\n"
            "      throw err;\n"
            "   case 5:\n"
            "      continue;\n"
            "   default:\n"
            "      lastCase();\n"
            "}\n"
            "switch (bad\n"
            "switch (ok) foo;\n"
            "switch (ok) {\n"
            "switch (empty) { x(); }\n"
        )
        self.assertEqual(expressions.switch_fallthrough_cases(src), ["case 1:"])

    def test_collapse_empty_integer_case_groups(self) -> None:
        src = (
            "switch (x) {\n"
            "   case 1:\n"
            "   case -2:\n"
            "   case 0:\n"
            "      a();\n"
            '   case "foo":\n'
            "   case 'bar':\n"
            "      b();\n"
            "   case FOO:\n"
            "   case BAR:\n"
            "      c();\n"
            "   case 10: // note\n"
            "   case 11:\n"
            "      d();\n"
            "}\n"
        )
        out = expressions.collapse_empty_integer_case_groups(src)
        self.assertIn("   case 1, -2, 0:\n", out)
        self.assertIn('   case "foo", \'bar\':\n', out)
        # Identifier cases are not grouped.
        self.assertIn("   case FOO:\n   case BAR:\n", out)
        # Case with trailing line comment is not merged across the comment boundary.
        self.assertIn("   case 10: // note\n   case 11:\n", out)


class TestRegexAndCoercionCalls(unittest.TestCase):
    def test_convert_regex_literals(self) -> None:
        self.assertEqual(
            expressions.convert_regex_literals(r'var r = /foo\/\"bar/gi;'),
            f'var r = {H}.re("foo\\\\/\\"bar", "gi");',
        )
        self.assertEqual(
            expressions.convert_regex_literals("return /^abc$/m;"),
            f'return {H}.re("^abc$", "m");',
        )

    def test_convert_regex_splits(self) -> None:
        src = f'var a = s.split({H}.re(",", "g"));'
        self.assertEqual(
            expressions.convert_regex_splits(src),
            f'var a = {H}.splitRe(s, {H}.re(",", "g"));',
        )
        negated = f'var b = !s.split({H}.re(",", ""));'
        self.assertEqual(
            expressions.convert_regex_splits(negated),
            f'var b = !{H}.splitRe(s, {H}.re(",", ""));',
        )
        # Protected regex marker path
        protected = [f'{H}.re("\\\\s+", "g")']
        self.assertEqual(
            expressions.convert_regex_splits("parts = text.split(__AS3_NONCODE_0__);", protected),
            f"parts = {H}.splitRe(text, __AS3_NONCODE_0__);",
        )
        # Non-regex split untouched
        plain = 'var c = s.split(",");'
        self.assertEqual(expressions.convert_regex_splits(plain), plain)

    def test_convert_coercion_calls_and_math_specialization(self) -> None:
        self.assertEqual(expressions.convert_coercion_calls("new String(x)"), "Std.string(x)")
        self.assertEqual(expressions.convert_coercion_calls("String(x)"), "Std.string(x)")
        self.assertEqual(expressions.convert_coercion_calls("new Int(x) + Int(y)"), f"{H}.toInt(x) + {H}.toInt(y)")
        self.assertEqual(expressions.convert_coercion_calls("new UInt(x) + UInt(y)"), f"{H}.toUInt(x) + {H}.toUInt(y)")
        self.assertEqual(expressions.convert_coercion_calls("new Float(x) + Float(y)"), f"{H}.toFloat(x) + {H}.toFloat(y)")
        self.assertEqual(expressions.convert_coercion_calls("new Bool(x) && Bool(y)"), f"{H}.toBool(x) && {H}.toBool(y)")
        self.assertEqual(expressions.convert_coercion_calls("XML(s)"), "new XML(s)")
        self.assertEqual(expressions.convert_coercion_calls("new XML(s)"), "new XML(s)")
        self.assertEqual(expressions.convert_coercion_calls("Dynamic(x)"), f"{H}.asObject(x)")
        self.assertEqual(expressions.convert_coercion_calls("new Dynamic()"), "{}")
        self.assertEqual(expressions.convert_coercion_calls("trace(a, b)"), f"{H}.nativeTrace(a, b)")
        self.assertEqual(expressions.convert_coercion_calls("obj.trace(a)"), "obj.trace(a)")
        self.assertEqual(expressions.convert_coercion_calls("function trace(a) {}"), "function trace(a) {}")

        self.assertEqual(
            expressions.convert_coercion_calls("Math.min(a, b) + Math.max(c, d, e)"),
            f"{H}.mathMin2(a, b) + {H}.mathMax(c, d, e)",
        )
        self.assertEqual(
            expressions.convert_coercion_calls("Math.max(f(1, 2), g(3))"),
            f"{H}.mathMax2(f(1, 2), g(3))",
        )

    def test_convert_class_cast_calls(self) -> None:
        with mock.patch.object(state, "TREE_CLASS_NAMES", "HeroType CostumeType"):
            src = (
                "import game.FooBar;\n"
                "var a:LocalType = null;\n"
                "var b = StaticRef.helper();\n"
                "function LocalMethod(x) {}\n"
                "var c1 = Sprite(x);\n"
                "var c2 = new Sprite(x);\n"
                "var c3 = Class_42(getObj());\n"
                "var c4 = FooBar(y);\n"
                "var c5 = LocalType(z);\n"
                "var c6 = StaticRef(w);\n"
                "var c7 = HeroType(h);\n"
                "var c8 = LocalMethod(m);\n"
                "var c9 = Math.abs(n);\n"
            )
            out = expressions.convert_class_cast_calls(src)
            self.assertIn(f"var c1 = {H}.asType(x, Sprite);", out)
            self.assertIn("var c2 = new Sprite(x);", out)
            self.assertIn(f"var c3 = {H}.asType(getObj(), Class_42);", out)
            self.assertIn(f"var c4 = {H}.asType(y, FooBar);", out)
            self.assertIn(f"var c5 = {H}.asType(z, LocalType);", out)
            self.assertIn(f"var c6 = {H}.asType(w, StaticRef);", out)
            self.assertIn(f"var c7 = {H}.asType(h, HeroType);", out)
            self.assertIn("var c8 = LocalMethod(m);", out)
            self.assertIn("var c9 = Math.abs(n);", out)

    def test_convert_flash_constants(self) -> None:
        src = 'ba.endian = "littleEndian"; bb.endian = "bigEndian"; ba.b.writeBytes(src, 0, 4);'
        expected = (
            "ba.endian = flash.utils.Endian.LITTLE_ENDIAN; "
            "bb.endian = flash.utils.Endian.BIG_ENDIAN; "
            "ba.getData().writeBytes(src, 0, 4);"
        )
        self.assertEqual(expressions.convert_flash_constants(src), expected)

    def test_convert_regex_string_replace(self) -> None:
        src = f'var out = name.replace({H}.re("a", "g"), "b)");'
        self.assertEqual(
            expressions.convert_regex_string_replace(src),
            f'var out = {H}.replace(name, {H}.re("a", "g"), "b)");',
        )


class TestCommaAndForInLoops(unittest.TestCase):
    def test_convert_comma_expressions(self) -> None:
        self.assertEqual(
            expressions.convert_comma_expressions("(a = 1, b = 2)"),
            f"({H}.comma(a = 1, b = 2))",
        )
        self.assertEqual(
            expressions.convert_comma_expressions("while (a = 1, b = 2, a < b)"),
            f"while ({H}.comma(a = 1, {H}.comma(b = 2, a < b)))",
        )
        self.assertEqual(
            expressions.convert_comma_expressions("if (i = 0, j = 1, i < j)"),
            f"if ({H}.comma(i = 0, {H}.comma(j = 1, i < j)))",
        )
        # Non-condition 3-part call args do not become comma helpers, but nested 2-part assignments do.
        self.assertEqual(
            expressions.convert_comma_expressions("foo(a = 1, (x = 2, y = 3), c)"),
            f"foo(a = 1, ({H}.comma(x = 2, y = 3)), c)",
        )
        # Typed parameters with ':' on LHS are not comma assignments.
        self.assertEqual(
            expressions.convert_comma_expressions("(x:Int = 1, y:Int = 2)"),
            "(x:Int = 1, y:Int = 2)",
        )
        # Unclosed paren preserved.
        self.assertEqual(expressions.convert_comma_expressions("(a = 1, b = 2"), "(a = 1, b = 2")

    def test_is_call_parenthesis(self) -> None:
        self.assertTrue(expressions.is_call_parenthesis("foo(1)", 3))
        self.assertTrue(expressions.is_call_parenthesis("arr[0](1)", 6))
        self.assertTrue(expressions.is_call_parenthesis("getFn()(1)", 7))
        self.assertFalse(expressions.is_call_parenthesis("return (1)", 7))
        self.assertFalse(expressions.is_call_parenthesis("if (1)", 3))
        self.assertFalse(expressions.is_call_parenthesis("while (1)", 6))
        self.assertFalse(expressions.is_call_parenthesis("switch (1)", 7))
        self.assertFalse(expressions.is_call_parenthesis("for (1)", 4))
        self.assertFalse(expressions.is_call_parenthesis(" (1)", 1))

    def test_convert_for_in_loops(self) -> None:
        self.assertEqual(
            expressions.convert_for_in_loops("for (k in obj) { use(k); }"),
            f"for(k in {H}.keys(obj)) {{ use(k); }}",
        )

        dyn_mark = state.FOR_IN_DYNAMIC_KEY_MARK
        block_src = f"   for (k{dyn_mark} in obj) {{\n      use(k);\n   }}"
        self.assertEqual(
            expressions.convert_for_in_loops(block_src),
            f"   for(__key_k in {H}.dynamicKeys(obj)) {{\n      var k:Dynamic = __key_k;\n      use(k);\n   }}",
        )

        single_src = f"for (k{dyn_mark} in obj) use(k);"
        self.assertEqual(
            expressions.convert_for_in_loops(single_src),
            f"for(k in {H}.dynamicKeys(obj)) use(k);",
        )

        # Already-lowered values() loop is untouched (and strips stray dynamic mark if present).
        values_src = f"for (v{dyn_mark} in {H}.values(obj)) {{ use(v); }}"
        self.assertEqual(
            expressions.convert_for_in_loops(values_src),
            f"for (v in {H}.values(obj)) {{ use(v); }}",
        )

        # C-style for loop and unclosed header remain unchanged.
        c_for = "for (i = 0; i < 10; i++) {}"
        self.assertEqual(expressions.convert_for_in_loops(c_for), c_for)
        unclosed = "for (k in obj"
        self.assertEqual(expressions.convert_for_in_loops(unclosed), unclosed)


class TestIndexAndFieldRewrites(unittest.TestCase):
    def test_convert_index_assignments_all_forms(self) -> None:
        # Chained store
        self.assertEqual(
            expressions.convert_index_assignments("  a[i] = b[j] = 5;"),
            f"  {H}.setIndex(b, j, 5);\n  {H}.setIndex(a, i, b[j]);",
        )
        # Prefix ++ / --
        self.assertEqual(
            expressions.convert_index_assignments("++arr[i]; --obj.arr[k];"),
            f"{H}.setIndex(arr, i, {H}.numeric('+', {H}.index(arr, i), 1)); "
            f"{H}.setIndex(obj.arr, k, {H}.numeric('-', {H}.index(obj.arr, k), 1));",
        )
        # Postfix 2D ++ / --
        self.assertEqual(
            expressions.convert_index_assignments("grid[r][c]++"),
            f"{H}.setIndex({H}.index(grid, r), c, {H}.index({H}.index(grid, r), c) + 1)",
        )
        # Postfix 1D ++ / --
        self.assertEqual(
            expressions.convert_index_assignments("arr[i]--"),
            f"{H}.setIndex(arr, i, {H}.index(arr, i) - 1)",
        )
        # Compound 1D and 2D
        self.assertEqual(
            expressions.convert_index_assignments("arr[i] += 2; grid[r][c] |= mask;"),
            f"{H}.setIndex(arr, i, {H}.index(arr, i) + 2); "
            f"{H}.setIndex({H}.index(grid, r), c, {H}.index({H}.index(grid, r), c) | mask);",
        )
        # Chained field-index assignment
        self.assertEqual(
            expressions.convert_index_assignments("root[0].mid[1].leaf[2] = val;"),
            f"{H}.setIndex({H}.index({H}.index(root, 0).mid, 1).leaf, 2, val);",
        )
        # 3D and 2D direct assignments + dotted-receiver 2D assignment (rollback path)
        self.assertEqual(
            expressions.convert_index_assignments("a[i][j][k] = 1; b[x][y] = 2; obj.grid[r][c] = 3;"),
            f"{H}.setIndex({H}.index({H}.index(a, i), j), k, 1); "
            f"{H}.setIndex({H}.index(b, x), y, 2); "
            f"{H}.setIndex(obj.grid[r], c, 3);",
        )
        # Complex target + RHS with nested braces/semicolon
        self.assertEqual(
            expressions.convert_index_assignments("getArr()[i] = function() { return 1; };"),
            f"{H}.setIndex(getArr(), i, function() {{ return 1; }});",
        )
        # Equality comparison is NOT rewritten to setIndex.
        self.assertEqual(expressions.convert_index_assignments("if (arr[i] == 3) {}"), "if (arr[i] == 3) {}")
        # Unclosed bracket or missing semicolon left untouched.
        self.assertEqual(expressions.convert_index_assignments("arr[i = 1;"), "arr[i = 1;")
        self.assertEqual(expressions.convert_index_assignments("arr[i] = 1"), "arr[i] = 1")

    def test_statement_semicolon_edge_cases(self) -> None:
        self.assertEqual(expressions.statement_semicolon("a + b); x;", 0), 6)
        self.assertEqual(expressions.statement_semicolon("a + b", 0), -1)

    def test_convert_length_assignments(self) -> None:
        src = "   arr.length = 0;\n   obj.items.length = n + 1;\n"
        expected = f"   {H}.setLength(arr, 0);\n   {H}.setLength(obj.items, n + 1);\n"
        self.assertEqual(expressions.convert_length_assignments(src), expected)

    def test_convert_index_reads(self) -> None:
        self.assertEqual(
            expressions.convert_index_reads("var x = a[i][j];"),
            f"var x = {H}.index({H}.index(a, i), j);",
        )
        self.assertEqual(
            expressions.convert_index_reads('var v = dict["k"];'),
            f'var v = {H}.index(dict, "k");',
        )
        # Skips array literals after return/throw/new, comments before '[', and assignment LHS.
        self.assertEqual(expressions.convert_index_reads("return [1, 2];"), "return [1, 2];")
        self.assertEqual(expressions.convert_index_reads("throw [err];"), "throw [err];")
        self.assertEqual(expressions.convert_index_reads("var x = /* c */ [1];"), "var x = /* c */ [1];")
        self.assertEqual(expressions.convert_index_reads("arr[i] = 5;"), "arr[i] = 5;")
        self.assertEqual(expressions.convert_index_reads("__AS3_NONCODE_0__[0]"), "__AS3_NONCODE_0__[0]")

    def test_convert_dynamic_field_access(self) -> None:
        src = "obj.add = 1; var x = obj.always[k]; var y = obj.add; obj.add(2);"
        expected = (
            f'{H}.setField(obj, "add", 1); '
            f'var x = {H}.index({H}.field(obj, "always"), k); '
            f'var y = {H}.field(obj, "add"); '
            "obj.add(2);"
        )
        self.assertEqual(expressions.convert_dynamic_field_access(src), expected)

    def test_convert_numeric_dynamic_operations(self) -> None:
        src = (
            "  draw(x += 4, y);\n"
            "  a.b -= 2;\n"
            f"  var v = {H}.index(arr, i) * scale + 1;\n"
            f"  var w = {H}.index(arr, i) + 2;\n"
            f"  var s = {H}.index(arr, i) + name;\n"
            f"  var n = {H}.index(arr, i) - (a + b);\n"
            f"  {H}.index(arr, i)++;\n"
        )
        expected = (
            f"  x = {H}.numeric('+', x, 4);\n"
            "  draw(x, y);\n"
            f"  a.b = {H}.numeric('-', a.b, 2);\n"
            f"  var v = {H}.numeric('*', {H}.index(arr, i), scale)+ 1;\n"
            f"  var w = {H}.numeric('+', {H}.index(arr, i), 2);\n"
            f"  var s = {H}.index(arr, i) + name;\n"
            f"  var n = {H}.numeric('-', {H}.index(arr, i), (a + b));\n"
            f"  {H}.index(arr, i)++;\n"
        )
        self.assertEqual(expressions.convert_numeric_dynamic_operations(src), expected)

        # Unclosed / empty RHS edge cases in wrap_index_numeric_operations
        unclosed = f"{H}.index(arr, i"
        self.assertEqual(expressions.wrap_index_numeric_operations(unclosed), unclosed)
        empty_rhs = f"{H}.index(arr, i) - ;"
        self.assertEqual(expressions.wrap_index_numeric_operations(empty_rhs), empty_rhs)


class TestStringArrayNumberMethods(unittest.TestCase):
    def test_convert_as3_string_methods(self) -> None:
        self.assertEqual(
            expressions.convert_as3_string_methods('s.indexOf("a", 1)'),
            f'{H}.valueIndexOf(s, "a", 1)',
        )
        self.assertEqual(
            expressions.convert_as3_string_methods("s.match(re)"),
            f"{H}.stringMatch(s, re)",
        )
        self.assertEqual(
            expressions.convert_as3_string_methods('s.replace("a", "b")'),
            f'{H}.stringReplace(s, "a", "b")',
        )
        self.assertEqual(
            expressions.convert_as3_string_methods("s.search(re)"),
            f"{H}.stringSearch(s, re)",
        )
        self.assertEqual(
            expressions.convert_as3_string_methods("return s.slice(1, 3);"),
            f"return {H}.stringSlice(s, 1, 3);",
        )
        self.assertEqual(
            expressions.convert_as3_string_methods("new Foo().substr(0, 4)"),
            f"{H}.stringSubstr(new Foo(), 0, 4)",
        )
        self.assertEqual(
            expressions.convert_as3_string_methods("s.slice()"),
            f"{H}.stringSlice(s)",
        )
        # Unclosed call skipped gracefully
        self.assertEqual(expressions.convert_as3_string_methods("s.slice(1"), "s.slice(1")

    def test_convert_as3_number_methods(self) -> None:
        self.assertEqual(
            expressions.convert_as3_number_methods("n.toFixed(2)"),
            f"{H}.numberToFixed(n, 2)",
        )
        self.assertEqual(
            expressions.convert_as3_number_methods("return n.toString(16);"),
            f"return {H}.valueToString(n, 16);",
        )
        self.assertEqual(
            expressions.convert_as3_number_methods("new Num().toString()"),
            f"{H}.valueToString(new Num())",
        )
        self.assertEqual(expressions.convert_as3_number_methods("n.toFixed(2"), "n.toFixed(2")

    def test_convert_as3_array_methods(self) -> None:
        self.assertEqual(
            expressions.convert_as3_array_methods("a.concat(b)"),
            f"{H}.arrayConcat(a, b)",
        )
        self.assertEqual(
            expressions.convert_as3_array_methods("a.concat(b, c)"),
            f"{H}.arrayConcat({H}.arrayConcat(a, b), c)",
        )
        self.assertEqual(
            expressions.convert_as3_array_methods("a.filter(function(x) { return x > 0; })"),
            f"{H}.arrayFilter(a, function(x) {{ return x > 0; }})",
        )
        # Non-function callback to filter/map is not rewritten.
        self.assertEqual(expressions.convert_as3_array_methods("a.filter(pred)"), "a.filter(pred)")
        self.assertEqual(
            expressions.convert_as3_array_methods("a.map(function(x) { return x; })"),
            f"{H}.arrayMap(a, function(x) {{ return x; }})",
        )
        self.assertEqual(expressions.convert_as3_array_methods("a.map(fn)"), "a.map(fn)")
        # push only rewritten for >= 2 args
        self.assertEqual(expressions.convert_as3_array_methods("a.push(1)"), "a.push(1)")
        self.assertEqual(
            expressions.convert_as3_array_methods("a.push(1, 2)"),
            f"{H}.arrayPush(a, 1, 2)",
        )
        self.assertEqual(
            expressions.convert_as3_array_methods("a.sort(cmp); a.sortOn('k', 16); a.splice(1, 2, x);"),
            f"{H}.arraySort(a, cmp); {H}.arraySortOn(a, 'k', 16); {H}.arraySplice(a, 1, 2, x);",
        )
        # Methods directly on AS3_HELPER are not rewritten.
        helper_call = f"{H}.sort(a)"
        self.assertEqual(expressions.convert_as3_array_methods(helper_call), helper_call)
        # Unclosed call skipped.
        self.assertEqual(expressions.convert_as3_array_methods("a.sort(cmp"), "a.sort(cmp")

    def test_convert_remove_child_calls(self) -> None:
        self.assertEqual(
            expressions.convert_remove_child_calls("stage.layer.removeChild(clip);"),
            f"{H}.removeChild(stage.layer, clip);",
        )
        # Single-identifier receiver is untouched.
        self.assertEqual(
            expressions.convert_remove_child_calls("layer.removeChild(clip);"),
            "layer.removeChild(clip);",
        )

    def test_convert_error_name_reads(self) -> None:
        src = f"var a = {H}.asType(e, Error).name; var b = error.name;"
        expected = f"var a = {H}.errorName({H}.asType(e, Error)); var b = {H}.errorName(error);"
        self.assertEqual(expressions.convert_error_name_reads(src), expected)


class TestTypedAndAuditedRestores(unittest.TestCase):
    def test_restore_declared_array_slices(self) -> None:
        table = {"arrays": ["items", "scores"]}
        with mock.patch.object(expressions, "load_element_types", return_value=table):
            src = (
                f"var a = {H}.stringSlice(obj.items, 0, 2);\n"
                f"var b = {H}.stringSlice(getObj().scores, 1);\n"
                f"var c = {H}.stringSlice(obj.items);\n"
                f"var d = {H}.stringSlice(_loc1_, 0, 2);\n"
                f"var e = {H}.stringSlice(obj.other, 0, 2);\n"
                f"var f = {H}.stringSlice(obj.items, 0\n"
            )
            out = expressions.restore_declared_array_slices(src)
            self.assertIn("var a = obj.items.slice(0, 2);", out)
            self.assertIn("var b = getObj().scores.slice(1);", out)
            self.assertIn(f"var c = {H}.stringSlice(obj.items);", out)
            self.assertIn(f"var d = {H}.stringSlice(_loc1_, 0, 2);", out)
            self.assertIn(f"var e = {H}.stringSlice(obj.other, 0, 2);", out)
            self.assertIn(f"var f = {H}.stringSlice(obj.items, 0", out)

        with mock.patch.object(expressions, "DECLARED_ARRAY_SLICES", False):
            unchanged = f"{H}.stringSlice(obj.items, 0, 2)"
            self.assertEqual(expressions.restore_declared_array_slices(unchanged), unchanged)

        with mock.patch.object(expressions, "load_element_types", return_value={}):
            unchanged = f"{H}.stringSlice(obj.items, 0, 2)"
            self.assertEqual(expressions.restore_declared_array_slices(unchanged), unchanged)

    def test_restore_typed_index_of_calls(self) -> None:
        table = {"arrays": ["knownArr"], "strings": ["knownStr"]}
        with mock.patch.object(expressions, "load_element_types", return_value=table):
            src = (
                "class Demo {\n"
                "   public var names:Array<String>;\n"
                "   public static var tags:Vector<String>;\n"
                "   function run(p:String, dyn:Dynamic):Void {\n"
                "      var local:String = '';\n"
                f"      var r1 = {H}.valueIndexOf(this.names, 'a');\n"
                f"      var r2 = {H}.valueIndexOf(Demo.tags, 'b', 1);\n"
                f"      var r3 = {H}.valueIndexOf(p, 'c');\n"
                f"      var r4 = {H}.valueIndexOf(local, 'd');\n"
                f"      var r5 = {H}.valueIndexOf(other.knownArr, 'e');\n"
                f"      var r6 = {H}.valueIndexOf(dyn, 'f');\n"
                f"      var r7 = {H}.valueIndexOf(local);\n"
                f"      var r8 = {H}.valueIndexOf(local, 'g'\n"
                "   }\n"
                "}\n"
            )
            out = expressions.restore_typed_index_of_calls(src)
            self.assertIn("var r1 = this.names.indexOf('a');", out)
            self.assertIn("var r2 = Demo.tags.indexOf('b', 1);", out)
            self.assertIn("var r3 = p.indexOf('c');", out)
            self.assertIn("var r4 = local.indexOf('d');", out)
            self.assertIn("var r5 = other.knownArr.indexOf('e');", out)
            self.assertIn(f"var r6 = {H}.valueIndexOf(dyn, 'f');", out)
            self.assertIn(f"var r7 = {H}.valueIndexOf(local);", out)

        # Malformed function headers are handled gracefully.
        for bad in ("function f(x", "function f(x):Void", "function f(x) {"):
            self.assertEqual(expressions.restore_typed_index_of_calls(bad), bad)

    def test_restore_typed_vector_index_reads(self) -> None:
        # Audited field read (case-insensitive class_64 vs Class_64)
        src1 = (
            "class Class_64 {\n"
            "   public var var_6931:Vector<Int>;\n"
            "   function method_1010(idx:Int, badKey:String):Void {\n"
            "      var u:UInt = 0;\n"
            f"      var a = {H}.index(this.var_6931, idx);\n"
            f"      var b = {H}.index(var_6931, 0);\n"
            f"      var c = {H}.index(var_6931, u);\n"
            f"      var d = {H}.index(var_6931, badKey);\n"
            f"      var e = {H}.index(var_6931, 0\n"
            "   }\n"
            "}\n"
        )
        out1 = expressions.restore_typed_vector_index_reads(src1)
        self.assertIn("var a = this.var_6931[idx];", out1)
        self.assertIn("var b = var_6931[0];", out1)
        self.assertIn("var c = var_6931[u];", out1)
        self.assertIn(f"var d = {H}.index(var_6931, badKey);", out1)

        # Exact audited vector read from audited_tables.AUDITED_EXACT_VECTOR_READS
        src2 = (
            "class Class_6 {\n"
            "   function method_2183(param1:Dynamic):Void {\n"
            f"      var x = {H}.index(param1.var_14733, _loc4_);\n"
            f"      var y = {H}.index(param1.other, _loc4_);\n"
            "   }\n"
            "}\n"
        )
        out2 = expressions.restore_typed_vector_index_reads(src2)
        self.assertIn("var x = param1.var_14733[_loc4_];", out2)
        self.assertIn(f"var y = {H}.index(param1.other, _loc4_);", out2)

        for bad in ("function f(x", "function f(x):Void", "function f(x) {"):
            self.assertEqual(expressions.restore_typed_vector_index_reads(bad), bad)

    def test_restore_typed_vector_sorts(self) -> None:
        src = (
            "class Demo {\n"
            "   public var vec:Vector<Int>;\n"
            "   public static var svec:Vector<String>;\n"
            "   function run(p:Vector<Float>):Void {\n"
            "      var loc:Vector<Int> = null;\n"
            "      var dyn:Dynamic = null;\n"
            f"      {H}.arraySort(this.vec, cmp);\n"
            f"      {H}.arraySort(Demo.svec, cmp);\n"
            f"      {H}.arraySort(p, cmp);\n"
            f"      {H}.arraySort(loc, cmp);\n"
            f"      {H}.arraySort(dyn, cmp);\n"
            f"      {H}.arraySort(loc);\n"
            f"      var x = {H}.arraySort(loc, cmp);\n"
            f"      {H}.arraySort(loc, cmp)\n"
            "   }\n"
            "}\n"
        )
        out = expressions.restore_typed_vector_sorts(src)
        self.assertIn("      this.vec.sort(cmp);\n", out)
        self.assertIn("      Demo.svec.sort(cmp);\n", out)
        self.assertIn("      p.sort(cmp);\n", out)
        self.assertIn("      loc.sort(cmp);\n", out)
        self.assertIn(f"      {H}.arraySort(dyn, cmp);\n", out)
        self.assertIn(f"      {H}.arraySort(loc);\n", out)
        self.assertIn(f"      var x = {H}.arraySort(loc, cmp);\n", out)

        for bad in ("function f(x", "function f(x):Void", "function f(x) {"):
            self.assertEqual(expressions.restore_typed_vector_sorts(bad), bad)

    def test_restore_typed_array_index_writes(self) -> None:
        src = (
            "class Demo {\n"
            "   public var arr:Array<Dynamic>;\n"
            "   public static var sarr:Array<Dynamic>;\n"
            "   function run(p:Array<Dynamic>, idx:Int, key:String):Void {\n"
            "      var loc:Array<Dynamic> = [];\n"
            "      var u:UInt = 1;\n"
            "      var dyn:Dynamic = null;\n"
            f"      {H}.setIndex(this.arr, 0, 'a');\n"
            f"      {H}.setIndex(Demo.sarr, idx, 'b');\n"
            f"      {H}.setIndex(p, u, 'c');\n"
            f"      {H}.setIndex(loc, -1, 'd');\n"
            f"      {H}.setIndex(loc, key, 'e');\n"
            f"      {H}.setIndex(dyn, 0, 'f');\n"
            f"      {H}.setIndex(loc, 0);\n"
            f"      var r = {H}.setIndex(loc, 0, 'g');\n"
            f"      {H}.setIndex(loc, 0, 'h')\n"
            "   }\n"
            "}\n"
        )
        out = expressions.restore_typed_array_index_writes(src)
        self.assertIn("      this.arr[0] = 'a';\n", out)
        self.assertIn("      Demo.sarr[idx] = 'b';\n", out)
        self.assertIn("      p[u] = 'c';\n", out)
        self.assertIn("      loc[-1] = 'd';\n", out)
        self.assertIn(f"      {H}.setIndex(loc, key, 'e');\n", out)
        self.assertIn(f"      {H}.setIndex(dyn, 0, 'f');\n", out)
        self.assertIn(f"      {H}.setIndex(loc, 0);\n", out)
        self.assertIn(f"      var r = {H}.setIndex(loc, 0, 'g');\n", out)

        for bad in ("function f(x", "function f(x):Void", "function f(x) {"):
            self.assertEqual(expressions.restore_typed_array_index_writes(bad), bad)

    def test_restore_audited_native_vector_methods(self) -> None:
        # 1. AUDITED_NATIVE_VECTOR_SPLICES with Class_259 -> class_259 normalization
        src_vec_splice = (
            "class Class_259 {\n"
            "   function method_7513():Void {\n"
            f"      {H}.arraySplice(var_2531, _loc3_,1);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "      var_2531.splice(_loc3_,1);\n",
            expressions.restore_audited_native_vector_methods(src_vec_splice),
        )

        # Count mismatch does NOT rewrite
        src_mismatch = (
            "class Class_259 {\n"
            "   function method_7513():Void {\n"
            f"      {H}.arraySplice(var_2531, _loc3_,1);\n"
            f"      {H}.arraySplice(var_2531, _loc3_,1);\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(
            expressions.restore_audited_native_vector_methods(src_mismatch),
            src_mismatch,
        )

        # 2. AUDITED_NATIVE_ARRAY_SPLICES
        src_arr_splice = (
            "class Class_112 {\n"
            "   function method_5096():Void {\n"
            f"      {H}.arraySplice(class_112.var_3036, _loc6_,1);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "      class_112.var_3036.splice(_loc6_,1);\n",
            expressions.restore_audited_native_vector_methods(src_arr_splice),
        )

        # 3. AUDITED_NATIVE_CONTAINER_CALLS
        src_container = (
            "class CostumeType {\n"
            "   function method_5801():Void {\n"
            f"      var a = {H}.arrayConcat(_loc5_.var_11472, param2.var_11472);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "      var a = _loc5_.var_11472.concat(param2.var_11472);\n",
            expressions.restore_audited_native_vector_methods(src_container),
        )

        # 4. AUDITED_NATIVE_VECTOR_SLICES
        src_slice = (
            "class Class_281 {\n"
            "   function method_4374():Void {\n"
            f"      var a = {H}.stringSlice(param3);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "      var a = param3.slice();\n",
            expressions.restore_audited_native_vector_methods(src_slice),
        )

        # Malformed function skipped
        bad = "function method_7513(x"
        self.assertEqual(expressions.restore_audited_native_vector_methods(bad), bad)


class TestLogicalValueAndGuardFixes(unittest.TestCase):
    def test_convert_dynamic_return_logical_or(self) -> None:
        src = (
            "function getVal(a:Dynamic, b:Dynamic):Dynamic {\n"
            "   if (ok) {\n"
            '      return a || "x;y";\n'
            "   }\n"
            "   return c ? a || b : d;\n"
            "   return p && q || r;\n"
            "   return a ||\n      b;\n"
            "}\n"
        )
        out = expressions.convert_dynamic_return_logical_or(src)
        self.assertIn(f'return {H}.logicalOr(a, "x;y");', out)
        self.assertIn("return c ? a || b : d;", out)
        self.assertIn("return p && q || r;", out)
        self.assertIn(f"return {H}.logicalOr(a, b);", out)

        # Unclosed function body is left alone
        unclosed = "function f():Dynamic { return a || b;"
        self.assertEqual(expressions.convert_dynamic_return_logical_or(unclosed), unclosed)

    def test_convert_logical_value_expressions_end_to_end(self) -> None:
        src = (
            "x ||= fallback;\n"
            "y = a || b;\n"
            "z = a == 1 || b == 2;\n"
            "t = cond ? a || b : c;\n"
            "var multi:Foo = p ||\n   q;\n"
            "var dyn:Dynamic = m || n;\n"
            "var obj = { k1: u || v, 'k2': fn(1) || w };\n"
            "call(arg || [], arg2 || {});\n"
            f"var s1 = {H}.stringArg(a || b);\n"
            f"var s2 = {H}.coerceString((x == 1 ? a : b) || c);\n"
            f"var s3 = {H}.stringParam(a == 1 || b);\n"
            f"use({H}.field(o, 'k') || def1 || def2);\n"
            f"use(!{H}.field(o, 'k') || def3);\n"
            f"var h3 = {H}.toInt(raw) || 10;\n"
            f"var h4 = {H}.toFloat({H}.toUInt(raw2) || 5);\n"
        )
        out = expressions.convert_logical_value_expressions(src)
        self.assertIn(f"x = {H}.logicalOr(x, fallback);", out)
        self.assertIn(f"y = {H}.logicalOr(a, b);", out)
        self.assertIn("z = a == 1 || b == 2;", out)
        self.assertIn("t = cond ? a || b : c;", out)
        self.assertIn(f"var multi:Foo = {H}.logicalOr(p, q);", out)
        self.assertIn(f"var dyn:Dynamic = {H}.logicalOr(m, n);", out)
        self.assertIn(f"k1: {H}.logicalOr(u, v)", out)
        self.assertIn(f"'k2': {H}.logicalOr(fn(1), w)", out)
        self.assertIn(f"call({H}.logicalOr(arg, []), {H}.logicalOr(arg2, {{}}));", out)
        self.assertIn(f"var s1 = {H}.stringArg({H}.logicalOr(a, b));", out)
        self.assertIn(f"var s2 = {H}.coerceString({H}.logicalOr((x == 1 ? a : b), c));", out)
        self.assertIn(f"var s3 = {H}.stringParam(a == 1 || b);", out)
        self.assertIn(f"use({H}.logicalOr({H}.field(o, 'k'), {H}.logicalOr(def1, def2)));", out)
        self.assertIn(f"use(!{H}.field(o, 'k') || def3);", out)
        self.assertIn(f"var h3 = {H}.logicalOr({H}.toInt(raw), 10);", out)
        self.assertIn(f"var h4 = {H}.toFloat({H}.logicalOr({H}.toUInt(raw2), 5));", out)

    def test_convert_helper_and_parenthesized_and_coercion_logical_or_edge_cases(self) -> None:
        # Excluded helper methods and boolean RHS skipped
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"{H}.toBool(x) || y"),
            f"{H}.toBool(x) || y",
        )
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"!({H}.field(o, 'k')) || y"),
            f"!({H}.field(o, 'k')) || y",
        )
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"a == {H}.field(o, 'k') || y"),
            f"a == {H}.field(o, 'k') || y",
        )
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"{H}.field(o, 'k') || true"),
            f"{H}.field(o, 'k') || true",
        )
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"{H}.field(o, 'k'"),
            f"{H}.field(o, 'k'",
        )
        self.assertEqual(
            expressions.convert_helper_call_logical_or(f"{H}.field + 1"),
            f"{H}.field + 1",
        )

        # Parenthesized helper logical or
        self.assertEqual(
            expressions.convert_parenthesized_helper_logical_or(f"({H}.field(o, 'k')) || fallback"),
            f"{H}.logicalOr({H}.field(o, 'k'), fallback)",
        )
        self.assertEqual(
            expressions.convert_parenthesized_helper_logical_or(f"!({H}.field(o, 'k')) || fallback"),
            f"!({H}.field(o, 'k')) || fallback",
        )
        self.assertEqual(
            expressions.convert_parenthesized_helper_logical_or(f"({H}.field(o, 'k')) || false"),
            f"({H}.field(o, 'k')) || false",
        )

        # Coercion logical or edge cases
        self.assertEqual(
            expressions.convert_coercion_logical_or(f"x = {H}.toInt({H}.toUInt(y) || 1)"),
            f"x = {H}.toInt({H}.logicalOr({H}.toUInt(y), 1))",
        )
        self.assertEqual(
            expressions.convert_coercion_logical_or(f"{H}.toInt(x"),
            f"{H}.toInt(x",
        )

    def test_convert_call_argument_default_or_and_object_literal_edge_cases(self) -> None:
        self.assertEqual(
            expressions.convert_call_argument_default_or("foo(x || __AS3_NONCODE_0__)"),
            f"foo({H}.logicalOr(x, __AS3_NONCODE_0__))",
        )
        # Non-call grouping paren is not rewritten.
        self.assertEqual(
            expressions.convert_call_argument_default_or("return (x || [])"),
            f"return ({H}.logicalOr(x, []))",
        )
        self.assertEqual(
            expressions.convert_call_argument_default_or(" + (x || [])"),
            " + (x || [])",
        )
        # Object literal skips non-or fields and unbalanced braces.
        self.assertEqual(
            expressions.convert_object_literal_logical_or("{ a: 1, b: (c || d) }"),
            "{ a: 1, b: (c || d) }",
        )

    def test_stringify_concat_ternary_numbers(self) -> None:
        self.assertEqual(
            expressions.stringify_concat_ternary_numbers('"v=" + (ok ? 42 : __AS3_NONCODE_0__)'),
            '"v=" + (ok ? Std.string(42) : __AS3_NONCODE_0__)',
        )
        self.assertEqual(
            expressions.stringify_concat_ternary_numbers('(ok ? __AS3_NONCODE_0__ : count) + "!"'),
            '(ok ? __AS3_NONCODE_0__ : Std.string(count)) + "!"',
        )
        self.assertEqual(
            expressions.stringify_concat_ternary_numbers(f'"v=" + (ok ? {H}.round(x) : __AS3_NONCODE_0__)'),
            f'"v=" + (ok ? Std.string({H}.round(x)) : __AS3_NONCODE_0__)',
        )
        self.assertEqual(
            expressions.stringify_concat_ternary_numbers('"v=" + (ok ? Math.floor(x) : __AS3_NONCODE_0__)'),
            '"v=" + (ok ? Std.string(Math.floor(x)) : __AS3_NONCODE_0__)',
        )
        self.assertEqual(
            expressions.stringify_concat_ternary_numbers('"v=" + (ok ? getVal(1) : __AS3_NONCODE_0__)'),
            '"v=" + (ok ? Std.string(getVal(1)) : __AS3_NONCODE_0__)',
        )
        # Binary expression branch is not wrapped; non-ternary parens and already wrapped stay untouched.
        bin_branch = '"v=" + (ok ? a + b : __AS3_NONCODE_0__)'
        self.assertEqual(expressions.stringify_concat_ternary_numbers(bin_branch), bin_branch)
        non_ternary = '"v=" + (a + b)'
        self.assertEqual(expressions.stringify_concat_ternary_numbers(non_ternary), non_ternary)
        already = '"v=" + (ok ? Std.string(x) : __AS3_NONCODE_0__)'
        self.assertEqual(expressions.stringify_concat_ternary_numbers(already), already)
        no_concat = "(ok ? 42 : __AS3_NONCODE_0__)"
        self.assertEqual(expressions.stringify_concat_ternary_numbers(no_concat), no_concat)
        in_call = 'fn(ok ? 42 : __AS3_NONCODE_0__) + "!"'
        self.assertEqual(expressions.stringify_concat_ternary_numbers(in_call), in_call)

    def test_fix_logical_bitwise_zero_comparisons(self) -> None:
        self.assertEqual(
            expressions.fix_logical_bitwise_zero_comparisons("((a && (b & 1)) != 0)"),
            "(a && (b & 1) != 0)",
        )
        self.assertEqual(
            expressions.fix_logical_bitwise_zero_comparisons("((a && (b & 1)) == 0)"),
            "!(a && (b & 1) != 0)",
        )
        self.assertEqual(
            expressions.fix_logical_bitwise_zero_comparisons("!((a && (b & 1)) == 0)"),
            "(a && (b & 1) != 0)",
        )
        self.assertEqual(
            expressions.fix_logical_bitwise_zero_comparisons("!((a && (b | 2)) != 0)"),
            "!(a && (b | 2) != 0)",
        )
        # Left side containing bitwise op is skipped.
        left_bit = "((a & 1 && (b & 2)) != 0)"
        self.assertEqual(expressions.fix_logical_bitwise_zero_comparisons(left_bit), left_bit)

    def test_fix_numeric_comparison_or_guard(self) -> None:
        p1 = f"i + ({H}.logicalOr(1 >= {H}.toInt(n), {H}.index(arr, i))) == null"
        p2 = f"i + (1 >= {H}.logicalOr({H}.toInt(n), {H}.index(arr, i))) == null"
        expected = f"i + 1 >= {H}.toInt(n) || {H}.index(arr, i) == null"
        self.assertEqual(expressions.fix_numeric_comparison_or_guard(p1), expected)
        self.assertEqual(expressions.fix_numeric_comparison_or_guard(p2), expected)

    def test_fix_casted_index_as_type(self) -> None:
        broken = f"{H}.asType({H}.index(arr, i, Sprite))"
        self.assertEqual(
            expressions.fix_casted_index_as_type(broken),
            f"{H}.asType({H}.index(arr, i), Sprite)",
        )
        normal = f"{H}.asType({H}.index(arr, i), Sprite)"
        self.assertEqual(expressions.fix_casted_index_as_type(normal), normal)
        lower_arg = f"{H}.asType({H}.index(arr, i, lower))"
        self.assertEqual(expressions.fix_casted_index_as_type(lower_arg), lower_arg)
        unclosed = f"{H}.asType({H}.index(arr, i, Sprite)"
        self.assertEqual(expressions.fix_casted_index_as_type(unclosed), unclosed)


if __name__ == "__main__":
    unittest.main()
