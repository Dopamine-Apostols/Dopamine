from __future__ import annotations

import argparse
from collections import Counter
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from tools import as3_to_haxe, workspace_paths
from tools.as3_to_haxe_passes import late_fixups, state


class _StateIsolatedTestCase(unittest.TestCase):
    """Snapshot and restore all mutable converter globals around every test."""

    _EXTRA_STATE_ATTRS = (
        "RAW_STATS",
        "_UINT_MEMBERS",
        "_HOISTED_LOCALS",
        "_TEMP_RECEIVERS",
        "_ELEMENT_TYPES",
        "_FIELD_INIT_ORDER",
        "_MOVIECLIP_API",
    )

    def setUp(self) -> None:
        self._saved_state: dict[str, object] = {}
        for name in (*as3_to_haxe._STATE_VAR_NAMES, *self._EXTRA_STATE_ATTRS):
            self._saved_state[name] = getattr(state, name)
        self._saved_subclass_scan = dict(late_fixups._SUBCLASS_SCAN)

        state._UINT_MEMBERS = set()
        state._HOISTED_LOCALS = {}
        state._TEMP_RECEIVERS = {}
        state._ELEMENT_TYPES = {}
        state._FIELD_INIT_ORDER = {}
        state._MOVIECLIP_API = {"gotoAndStop", "play", "stop", "toString"}
        state.RAW = False
        state.RAW_STATS = state.RawStats()
        state.FILE_CACHE_KEY = ""
        late_fixups._SUBCLASS_SCAN.clear()
        as3_to_haxe._sync_exports()

    def tearDown(self) -> None:
        for name, value in self._saved_state.items():
            setattr(state, name, value)
        state.version_aliases.cache_clear()
        late_fixups._SUBCLASS_SCAN.clear()
        late_fixups._SUBCLASS_SCAN.update(self._saved_subclass_scan)
        as3_to_haxe._sync_exports()


class TestLateFixupsStringAndUintConcat(_StateIsolatedTestCase):
    def test_single_concat_operand_variants(self) -> None:
        self.assertEqual(late_fixups._single_concat_operand("123", 0), -1)
        expr = "obj.items[0].get(1, 2).name + 1"
        end = late_fixups._single_concat_operand(expr, 0)
        self.assertEqual(expr[:end], "obj.items[0].get(1, 2).name")
        self.assertEqual(late_fixups._single_concat_operand("foo(1, 2", 0), -1)

    def test_untype_string_concat_operands(self) -> None:
        helper = state.AS3_HELPER
        src = (
            'var a = ("" + value);\n'
            'var b = ("hi" + value);\n'
            'var c = ("" + a + b);\n'
            f'var d = "p" + {helper}.index(arr, 0);\n'
            f'var e = "p" + {helper}.index(arr, 0) * 2;\n'
            'var f = "p" + other;\n'
            'var g = ("" + Std.string(x));\n'
            'var h = ("" + null) + ("" + true) + ("" + false) + ("" + this);\n'
            'var i = ("" + "lit");\n'
            f'var j = ("" + {helper}.coerceString(x));\n'
            f'var k = ("" + ("p" + {helper}.index(arr, 0)));\n'
            'var l = /* note */ + other;\n'
            '// ("" + commentVal)\n'
        )
        out = late_fixups.untype_string_concat_operands(src)
        self.assertIn('var a = ("" + (untyped value));', out)
        self.assertIn('var b = ("hi" + value);', out)
        self.assertIn('var c = ("" + a + b);', out)
        self.assertIn(f'var d = "p" + (untyped {helper}.index(arr, 0));', out)
        self.assertIn(f'var e = "p" + {helper}.index(arr, 0) * 2;', out)
        self.assertIn('var f = "p" + other;', out)
        self.assertIn('var g = ("" + Std.string(x));', out)
        self.assertIn('var h = ("" + null) + ("" + true) + ("" + false) + ("" + this);', out)
        self.assertIn('var i = ("" + "lit");', out)
        self.assertIn(f'var j = ("" + {helper}.coerceString(x));', out)
        self.assertIn('var l = /* note */ + other;', out)
        self.assertIn('// ("" + commentVal)', out)

    def test_restore_uint_clamp_ternary_arms(self) -> None:
        state.load_uint_members({"score", "hp"})
        src = (
            "var a = (score < 100 ? 100 : score) + 1;\n"
            "var b = (hp >= 0 ? 0 : hp) * 2;\n"
            "var c = (other < 100 ? 100 : other) - 1;\n"
        )
        out = late_fixups.restore_uint_clamp_ternary_arms(src)
        self.assertIn("(score < 100 ? 100 : (untyped score)) + 1;", out)
        self.assertIn("(hp >= 0 ? 0 : (untyped hp)) * 2;", out)
        self.assertIn("(other < 100 ? 100 : other) - 1;", out)

    def test_convert_uint_string_concats(self) -> None:
        state.load_uint_members({"uField"})
        src = (
            "class Demo {\n"
            "  function proto(param1:UInt):Void;\n"
            "  function work(param1:UInt, param2:Int):Void {\n"
            "    var _loc1_:UInt = 0;\n"
            "    var _loc2_:Int = 0;\n"
            '    var a = "" + param1;\n'
            '    var b = "" + _loc1_;\n'
            '    var c = "" + _loc2_;\n'
            '    var d = "" + param2.uField;\n'
            '    var e = "" + param2.otherField;\n'
            '    var f = "x" + "" + param1;\n'
            "  }\n"
            "}\n"
        )
        out = late_fixups.convert_uint_string_concats(src)
        self.assertIn("var a = Std.string(param1);", out)
        self.assertIn("var b = Std.string(_loc1_);", out)
        self.assertIn('var c = "" + _loc2_;', out)
        self.assertIn("var d = Std.string(param2.uField);", out)
        self.assertIn('var e = "" + param2.otherField;', out)
        self.assertIn('var f = "x" + "" + param1;', out)

    def test_convert_uint_string_concats_respects_skips(self) -> None:
        src = (
            "class Class_451 {\n"
            "  function method_5877(param1:UInt):Void {\n"
            '    var a = "" + param1;\n'
            "  }\n"
            "}\n"
        )
        self.assertEqual(late_fixups.convert_uint_string_concats(src), src)

    def test_convert_empty_vector_constructors(self) -> None:
        helper = state.AS3_HELPER
        src = (
            "var a = new Vector<Int>();\n"
            "var b = new Vector<Int>(10);\n"
            "var c = new Vector<String>(5, true);\n"
            "var d = new Vector<Vector<Int>>(new Vector<Int>().length);\n"
            "var e = new Vector<Int>(1, 2, 3);\n"
            "var f = new Vector<Int>;\n"
            "var g = new Vector<Int>(1;\n"
            "var h = new Vector<Int;\n"
        )
        out = late_fixups.convert_empty_vector_constructors(src)
        self.assertIn("var a = (Vector.create() : Vector<Int>);", out)
        self.assertIn(f"var b = (Vector.sized({helper}.vectorLength(10)) : Vector<Int>);", out)
        self.assertIn(
            f"var c = (Vector.sizedFixed({helper}.vectorLength(5), true) : Vector<String>);",
            out,
        )
        self.assertIn(
            f"var d = (Vector.sized({helper}.vectorLength((Vector.create() : Vector<Int>).length)) : Vector<Vector<Int>>);",
            out,
        )
        self.assertIn("var e = new Vector<Int>(1, 2, 3);", out)
        self.assertIn("var f = new Vector<Int>;", out)
        self.assertIn("var g = new Vector<Int>(1;", out)
        self.assertIn("var h = new Vector<Int;", out)


class TestLateFixupsParenAndMultilineContinuations(_StateIsolatedTestCase):
    def test_fix_autopilot_test_community_ternary(self) -> None:
        src = (
            'testCommunity(port.runtime.As3.index(c.args, 0)) == "get" ? '
            "port.runtime.As3.toInt(port.runtime.As3.index(c.args, 1)) : -1;\n"
            "foo(a ? b : -1)))));\n"
        )
        out = late_fixups.fix_autopilot_test_community_ternary(src)
        self.assertIn(
            'testCommunity((port.runtime.As3.index(c.args, 0) == "get" ? '
            "port.runtime.As3.toInt(port.runtime.As3.index(c.args, 1)) : -1));",
            out,
        )
        self.assertIn("foo(a ? b : -1))));", out)

    def test_statement_paren_balances(self) -> None:
        lines = [
            "foo(\n",
            "  bar));\n",
            "if (a) {\n",
            "  x = (1\n",
        ]
        self.assertEqual(late_fixups.statement_paren_balances(lines), [-1, -1, 0, 1])

    def test_fix_multiline_push_continuations_and_helpers(self) -> None:
        src = (
            'out.push(a + b) +\n'
            '  "c");\n'
            'foo(a ? b : c) + "d");\n'
            'bar((a)) +\n'
            '  "x"));\n'
            '(a ? b : c)) + "x"\n'
            'var s = Std.string(a ? b : c) + "d");\n'
            'x = (a ? b : c) + d);\n'
        )
        out = late_fixups.fix_multiline_push_continuations(src)
        self.assertIn("out.push(a + b +\n", out)
        self.assertIn('foo(a ? b : c + "d");\n', out)
        self.assertIn("bar((a) +\n", out)
        self.assertIn('(a ? b : c) + "x"\n', out)
        self.assertIn('var s = Std.string(a ? b : c + "d");\n', out)
        self.assertIn("x = (a ? b : c + d);\n", out)

    def test_fix_open_concat_early_close_guards(self) -> None:
        self.assertEqual(late_fixups.fix_open_concat_early_close("out.push(a)) +"), "out.push(a)) +")
        self.assertEqual(late_fixups.fix_open_concat_early_close("foo(a))"), "foo(a))")
        self.assertEqual(late_fixups.fix_open_concat_early_close("foo(a))) +"), "foo(a))) +")
        self.assertEqual(late_fixups.fix_open_concat_early_close("foo(a) +"), "foo(a) +")
        self.assertEqual(late_fixups.fix_open_concat_early_close("foo((a)) +"), "foo((a) +")

    def test_fix_parenthesized_ternary_continuation_guards(self) -> None:
        self.assertEqual(late_fixups.fix_parenthesized_ternary_continuation("a ? b : c)) +"), "a ? b : c)) +")
        self.assertEqual(late_fixups.fix_parenthesized_ternary_continuation("(a + b)) +"), "(a + b)) +")
        self.assertEqual(late_fixups.fix_parenthesized_ternary_continuation("(a ? b : c) +"), "(a ? b : c) +")
        self.assertEqual(late_fixups.fix_parenthesized_ternary_continuation("(a ? b : c) )"), "(a ? b : c) )")
        self.assertEqual(late_fixups.fix_parenthesized_ternary_continuation("(a ? b : c)) + x"), "(a ? b : c) + x")

    def test_fix_assignment_and_std_string_ternary_concat(self) -> None:
        self.assertEqual(late_fixups.fix_assignment_ternary_concat("x = 1;"), "x = 1;")
        self.assertEqual(
            late_fixups.fix_assignment_ternary_concat("x = (a ? b : (c ? d : e)) + f: g;"),
            "x = a ? b : (c ? d : e) + f : g;",
        )
        self.assertEqual(
            late_fixups.fix_assignment_ternary_concat('x = (a ? b : "refused: ")) + err;'),
            'x = (a ? b : "refused: ") + err;',
        )
        self.assertEqual(
            late_fixups.fix_assignment_ternary_concat("x = (a ? b : c) + d;"),
            "x = (a ? b : c) + d;",
        )
        self.assertEqual(
            late_fixups.fix_std_string_ternary_concat(f"s = {state.STRING_ARG_CALL}(a ? b : c) + d);"),
            f"s = {state.STRING_ARG_CALL}(a ? b : c + d);",
        )
        self.assertEqual(
            late_fixups.fix_std_string_ternary_concat("s = Std.string(a ? b : c);"),
            "s = Std.string(a ? b : c);",
        )

    def test_fix_chained_ternary_concat_closers(self) -> None:
        src = 'x = (a ? "out" : "in")))) + " legend";\ny = (a ? "out" : "in")))) + " legend ";\n'
        out = late_fixups.fix_chained_ternary_concat_closers(src)
        self.assertIn(': "in"))) + " legend";', out)
        self.assertIn(': "in"))) + " legend ";', out)

    def test_fix_multiline_false_branch_ternary_concat(self) -> None:
        src = (
            'x = ((a ? "1" : "2") +\n'
            '  (b ? "3" : "4") +\n'
            '  "end";\n'
        )
        out = late_fixups.fix_multiline_false_branch_ternary_concat(src)
        self.assertIn('  (b ? "3" : "4")) +\n', out)

    def test_fix_set_index_trailing_arithmetic(self) -> None:
        helper = state.AS3_HELPER
        src = (
            "plain = 1;\n"
            f"{helper}.setIndex(a, 0, v;\n"
            f"{helper}.setIndex(a, 0, v);\n"
            f"{helper}.setIndex(a, 0, v) + 2);\n"
        )
        out = late_fixups.fix_set_index_trailing_arithmetic(src)
        self.assertIn(f"{helper}.setIndex(a, 0, v + 2);", out)
        self.assertIn(f"{helper}.setIndex(a, 0, v);", out)

    def test_fix_nested_string_ternary_returns(self) -> None:
        src = (
            'return cond ? "a" : (x != null ? Std.string(x) : "b");\n'
            'return ((a ? "x" : "y");\n'
        )
        out = late_fixups.fix_nested_string_ternary_returns(src)
        self.assertIn('return cond ? "a" : ((x != null ? Std.string(x) : "b"));', out)
        self.assertIn('return ((a ? "x" : "y"));', out)

    def test_fix_std_string_false_branch_concat(self) -> None:
        src = (
            'var x = (Std.string((a ? b : c) + "d");\n'
            f'var y = ({state.STRING_ARG_CALL}((a ? b : c) + "d");\n'
        )
        out = late_fixups.fix_std_string_false_branch_concat(src)
        self.assertIn('var x = (Std.string(a ? b : c + "d");', out)
        self.assertIn(f'var y = ({state.STRING_ARG_CALL}(a ? b : c + "d");', out)

    def test_fix_early_call_close_before_concat_edge_cases(self) -> None:
        self.assertEqual(late_fixups.fix_early_call_close_before_concat("foo(a) + b;"), "foo(a) + b;")
        self.assertEqual(late_fixups.fix_early_call_close_before_concat('(a ? b : c) + "x");'), '(a ? b : c) + "x");')
        self.assertEqual(late_fixups.fix_early_call_close_before_concat('port.foo(a ? b : c) + "x");'), 'port.foo(a ? b : c) + "x");')
        self.assertEqual(late_fixups.fix_early_call_close_before_concat('foo(a ? b : c) + bar(1));'), 'foo(a ? b : c + bar(1));')
        self.assertEqual(late_fixups.fix_early_call_close_before_concat('foo(a ? b : c) + "x")'), 'foo(a ? b : c) + "x")')


class TestLateFixupsGroupingAndCastRepairs(_StateIsolatedTestCase):
    def test_fix_malformed_equality_ternaries(self) -> None:
        helper = state.AS3_HELPER
        src = (
            f'if({helper}.index(a, 0) =(= "hi" || x =(= null || y =(= (c ? 1 : 2)))\n'
            "var a = x =(= y.z ? 1 : 2;\n"
            "var b = x =(= -3.5 ? 1 : 2;\n"
        )
        out = late_fixups.fix_malformed_equality_ternaries(src)
        self.assertIn(f'{helper}.index(a, 0) == "hi" ||', out)
        self.assertIn("x == null ||", out)
        self.assertIn("y == (c ? 1 : 2)", out)
        self.assertIn("x == y.z ?", out)
        self.assertIn("x == -3.5 ?", out)

    def test_fix_regex_exec_and_unclosed_initializers_and_returns(self) -> None:
        helper = state.AS3_HELPER
        self.assertEqual(
            late_fixups.fix_regex_exec_assignment_grouping(f'm = ({helper}.re("a", "g").exec(s);\n'),
            f'm = {helper}.re("a", "g").exec(s);\n',
        )
        self.assertEqual(
            late_fixups.fix_unclosed_var_ternary_initializer("var x:Int = (a ? 1 : 2;\nthis.y = (a ? 1 : 2;\n"),
            "var x:Int = (a ? 1 : 2);\nthis.y = (a ? 1 : 2);\n",
        )
        multiline_var = "var x:String = (\n  a ? \"yes\"\n  : \"no\";\n"
        self.assertEqual(
            late_fixups.fix_unclosed_multiline_var_ternary_initializer(multiline_var),
            "var x:String = (\n  a ? \"yes\"\n  : \"no\");\n",
        )
        multiline_ret = "return (\n  a ? 1\n  : 2;\nreturn (\n  new Foo(\n    1);\n"
        self.assertEqual(
            late_fixups.fix_unclosed_multiline_return_grouping(multiline_ret),
            "return (\n  a ? 1\n  : 2);\nreturn (\n  new Foo(\n    1));\n",
        )
        self.assertEqual(
            late_fixups.fix_unclosed_std_string_ternaries("var s = Std.string((a ? b : c);\n"),
            "var s = Std.string((a ? b : c));\n",
        )

    def test_fix_logical_or_ternary_helpers(self) -> None:
        helper = state.AS3_HELPER
        src = (
            f"var a = {helper}.logicalOr(x, y ? 1 : 2);\n"
            f"var b = ({helper}.logicalOr(x, y ? 1 : 2);\n"
            f"var c = {helper}.logicalOr(x, y);\n"
            f"var d = {helper}.logicalOr(x, y\n"
        )
        out = late_fixups.fix_logical_or_ternary_helpers(src)
        self.assertIn("var a = ((x || y) ? 1 : 2);", out)
        self.assertIn("var b = ((x || y) ? 1 : 2);", out)
        self.assertIn(f"var c = {helper}.logicalOr(x, y);", out)
        self.assertIn(f"var d = {helper}.logicalOr(x, y", out)

    def test_fix_bitwise_ternary_and_continuations(self) -> None:
        helper = state.AS3_HELPER
        src = (
            "x = a & b) == 0 ? 1 : 2;\n"
            "y = a & (b + c) | d) != 0 && flag ? 1 : 2;\n"
            "z = ((a & b == 0 ? 1 : 2);\n"
            f"w = cond ? a : {helper}.arrayConcat(b, c;\n"
        )
        out = late_fixups.fix_bitwise_ternary_concat_condition(src)
        self.assertIn("x = (a & b) == 0 ? 1 : 2;", out)
        self.assertIn("y = (a & (b + c) | d) != 0 && flag ? 1 : 2;", out)
        self.assertIn("z = (a & b == 0 ? 1 : 2);", out)
        self.assertIn(f"w = cond ? a : {helper}.arrayConcat(b, c);", out)

        cont = '(a ? b : c)) +\n  "tail";\n(a ? b : c)) +\n  other;\n'
        cont_out = late_fixups.fix_multiline_ternary_string_continuation(cont)
        self.assertIn('(a ? b : c) +\n  "tail";', cont_out)
        self.assertIn("(a ? b : c)) +\n  other;", cont_out)

    def test_fix_numeric_sum_and_nested_call_and_multiline_concats(self) -> None:
        helper = state.AS3_HELPER
        self.assertEqual(
            late_fixups.fix_numeric_sum_string_concat(
                f'({helper}.toInt(a) + {helper}.toFloat(b) + "px"'
            ),
            f'({helper}.toInt(a) + {helper}.toFloat(b)) + "px"',
        )
        self.assertEqual(
            late_fixups.fix_nested_call_concat_closer('escape(foo(bar) + "</"'),
            'escape(foo(bar)) + "</"',
        )
        assign_ml = (
            "x = (a +\n"
            '  (b ? "c" : "d");\n'
            "y = (a +\n"
            f"  {helper}.logicalOr(b, c);\n"
        )
        assign_out = late_fixups.fix_unclosed_multiline_assignment_concat(assign_ml)
        self.assertIn('  (b ? "c" : "d"));\n', assign_out)
        self.assertIn(f"  {helper}.logicalOr(b, c));\n", assign_out)

        call_ml = (
            "trace(a +\n"
            '  (b ? "c" : "d");\n'
            "skip = trace(a +\n"
            '  (b ? "c" : "d");\n'
            "trace(a +\n"
            "  function() { return 1; }\n"
            '  (b ? "c" : "d");\n'
        )
        call_out = late_fixups.fix_unclosed_multiline_call_concat(call_ml)
        self.assertTrue(call_out.startswith('trace(a +\n  (b ? "c" : "d"));\n'))
        self.assertIn('skip = trace(a +\n  (b ? "c" : "d");\n', call_out)
        self.assertIn('function() { return 1; }\n  (b ? "c" : "d");\n', call_out)

    def test_fix_bitwise_branches_and_extra_closers(self) -> None:
        helper = state.AS3_HELPER
        self.assertEqual(
            late_fixups.fix_ternary_bitwise_branches("x = a ? b | c : 0x10 & mask ? y ^ 1 : 0;"),
            "x = a ? (b | c) : 0x10 & mask ? (y ^ 1) : 0;",
        )
        self.assertEqual(
            late_fixups.fix_ternary_bitwise_comparison_grouping("x = (a ? b : c) & 1) != 0;\n"),
            "x = ((a ? b : c) & 1) != 0;\n",
        )
        self.assertEqual(
            late_fixups.fix_bitwise_ternary_chain_grouping("x = a ? 1 : 2) | (b ? 3 : 4;\n"),
            "x = (a ? 1 : 2) | (b ? 3 : 4);\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_ternary_call_closer(
                "foo(a ? b : c));\n"
                "return foo(a ? b : c));\n"
                "x = obj.method_4623(a ? b : c));\n"
                "outer(\n"
                "  foo(a ? b : c));\n"
            ),
            "foo(a ? b : c);\n"
            "return foo(a ? b : c);\n"
            "x = obj.method_4623(a ? b : c);\n"
            "outer(\n"
            "  foo(a ? b : c));\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_set_index_closer(f"{helper}.setIndex(a, 0, b));\n"),
            f"{helper}.setIndex(a, 0, b);\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_assignment_closer(
                "var x:Int = a + b);\n"
                "x = (a ? 1 : 2)) + 3;\n"
                "s += Std.string(a ? b : c));\n"
                f"y = {helper}.toInt(a) % b);\n"
            ),
            "var x:Int = a + b;\n"
            "x = (a ? 1 : 2) + 3;\n"
            "s += Std.string(a ? b : c);\n"
            f"y = {helper}.toInt(a) % b);\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_ternary_argument_closer(
                "foo(a ? b : c)), bar;\n"
                "foo(a ? b : c\n"
                ")), bar;\n"
            ),
            "foo(a ? b : c), bar);\n"
            "foo(a ? b : c\n"
            "), bar);\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_ternary_field_assignment_closer("(a ? b : c).flag = true);\n"),
            "(a ? b : c).flag = true;\n",
        )
        self.assertEqual(
            late_fixups.fix_extra_return_ternary_closer("return (a ? b : c));\n"),
            "return (a ? b : c);\n",
        )
        self.assertEqual(
            late_fixups.fix_return_ternary_concat_closer('return (a ? b : c)) + "x";\n'),
            'return (a ? b : c) + "x";\n',
        )

    def test_fix_ternary_field_access_and_numeric_and_cast_groupings(self) -> None:
        helper = state.AS3_HELPER
        field_src = (
            f"x={helper}.hasKey(m, k) ? a : b).val;\n"
            "return cond ? a : b).val;\n"
            'var s = "x = a ? b : c).val";\n'
        )
        field_out = late_fixups.fix_ternary_field_access_grouping(field_src)
        self.assertIn(f"x=({helper}.hasKey(m, k) ? a : b).val;", field_out)
        self.assertIn("return (cond ? a : b).val;", field_out)
        self.assertIn('var s = "x = a ? b : c).val";', field_out)

        num_src = (
            "var x:Float = (a ? 1 : 2)) + 3;\n"
            "_loc1_ = a ? 1 : 2) * 3;\n"
            f"var y:Int = (a ? {helper}.mathMax(1, 2 : 3;\n"
        )
        num_out = late_fixups.fix_numeric_ternary_arithmetic_grouping(num_src)
        self.assertIn("var x:Float = (a ? 1 : 2) + 3;", num_out)
        self.assertIn("_loc1_ = (a ? 1 : 2) * 3;", num_out)
        self.assertIn(f"{helper}.mathMax(1, 2 : 3));", num_out)

        branch_src = (
            "plain = 1;\n"
            f"x = cond ? {helper}.toInt({helper}.toInt(a)) + b): c;\n"
            f"y = {helper}.toInt((cond ? 1 : 2;\n"
        )
        branch_out = late_fixups.fix_numeric_cast_ternary_branch_grouping(branch_src)
        self.assertIn(f"x = cond ? {helper}.toInt({helper}.toInt(a) + b): c;", branch_out)
        self.assertIn(f"y = {helper}.toInt((cond ? 1 : 2));", branch_out)

        self.assertEqual(
            late_fixups.fix_numeric_cast_division_ternary_grouping(
                f"x = {helper}.toFloat(a)) / (b ? 1 : 2;\n"
            ),
            f"x = {helper}.toFloat(a) / (b ? 1 : 2);\n",
        )
        self.assertEqual(
            late_fixups.fix_numeric_cast_shift_grouping(
                f"x = {helper}.toUInt(a ? b : c)) >>> 4)\n"
            ),
            f"x = {helper}.toUInt(a ? b : c) >>> 4)\n",
        )
        self.assertEqual(
            late_fixups.fix_numeric_cast_shift_division_grouping(
                f"x = {helper}.toFloat((a)) >> 2)) / 255;\n"
            ),
            f"x = {helper}.toFloat((a) >> 2)) / 255;\n",
        )
        self.assertEqual(
            late_fixups.fix_ternary_boolean_tail_grouping("ok = a ? b : c) && d;\n"),
            "ok = (a ? b : c) && d;\n",
        )
        self.assertEqual(
            late_fixups.fix_condition_logical_or_grouping(
                f"if(a && b == null || {helper}.toBool(c)))\n"
            ),
            f"if(a && (b == null || {helper}.toBool(c)))\n",
        )
        self.assertEqual(
            late_fixups.fix_reference_ternary_cast_grouping(
                f"var f:Foo = ({helper}.asType(a ? b : c), Foo);\n"
                f"var g:Foo = {helper}.asType(a ? b : c), Foo;\n"
            ),
            f"var f:Foo = {helper}.asType(a ? b : c, Foo);\n"
            f"var g:Foo = {helper}.asType(a ? b : c, Foo);\n",
        )

    def test_find_top_level_token_and_modulo_and_unclosed_casts(self) -> None:
        expr = r'''f("a, \"b\"", 'c, \'d\'', [1, 2], {k: 3}), target'''
        idx = late_fixups.find_top_level_token(expr, ",")
        self.assertEqual(expr[idx:], ", target")
        self.assertEqual(late_fixups.find_top_level_token(expr, "?", idx), -1)

        helper = state.AS3_HELPER
        mod_src = (
            f"x = {helper}.toInt(a + b) % 4);\n"
            f"y = foo({helper}.toInt(a) % 4);\n"
            f"z = foo({helper}.toInt(a), b) % 4);\n"
        )
        mod_out = late_fixups.fix_numeric_cast_modulo(mod_src)
        self.assertIn(f"x = {helper}.toInt((a + b) % 4);", mod_out)
        self.assertIn(f"y = foo({helper}.toInt(a) % 4);", mod_out)
        self.assertIn(f"z = foo({helper}.toInt(a), b) % 4);", mod_out)

        self.assertEqual(
            late_fixups.fix_unclosed_numeric_casts(f"x = {helper}.toInt((a + b);\n"),
            f"x = {helper}.toInt((a + b));\n",
        )


class TestLateFixupsPathsInheritanceAndRuntime(_StateIsolatedTestCase):
    def test_output_path_for_all_roots_and_renames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            game = root / "src" / "as3" / "10.11" / "scripts"
            plat = root / "src" / "platform" / "as3"

            self.assertEqual(
                late_fixups.output_path_for(game / "com" / "Foo.as", root, "10.11", out),
                out / "com" / "Foo.hx",
            )
            self.assertEqual(
                late_fixups.output_path_for(plat / "bh" / "Bar.as", root, "10.11", out),
                out / "bh" / "Bar.hx",
            )
            self.assertEqual(
                late_fixups.output_path_for(root / "external" / "Xml.as", root, "10.11", out),
                out / "LegacyXml.hx",
            )
            # Non-renamed external files leave rel as str before .with_suffix(".hx")
            with self.assertRaises(AttributeError):
                late_fixups.output_path_for(root / "external" / "Baz.as", root, "10.11", out)
            self.assertEqual(
                late_fixups.output_path_for(game / "Xml.as", root, "10.11", out),
                out / "LegacyXml.hx",
            )
            self.assertEqual(
                late_fixups.output_path_for(game / "class_42.as", root, "10.11", out),
                out / "Class_42.hx",
            )

    def test_hoist_block_vars_used_after(self) -> None:
        sample = (
            "package bh.demo {\n"
            "  public class Sample {\n"
            "    public function run(flag:Boolean):int {\n"
            "      var top:int = 1;\n"
            "      for (var idx:int = 0; idx < 3; idx++) {}\n"
            "      var fn:Function = function():void {\n"
            "        if (flag) {\n"
            "          var closureVar:int = 9;\n"
            "        }\n"
            "        trace(closureVar);\n"
            "      };\n"
            "      if (flag) {\n"
            "        var usedInit:int = 5;\n"
            "        var usedUninit:Number;\n"
            "        var usedRef:String = \"ok\";\n"
            "        var localOnly:int = 2;\n"
            "        usedUninit = 1.5;\n"
            "      }\n"
            "      return top + usedInit + int(usedUninit) + usedRef.length;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        non_platform = Path("/tmp/src/as3/10.11/scripts/Sample.as")
        self.assertEqual(late_fixups.hoist_block_vars_used_after(non_platform, sample), sample)

        platform = Path("/tmp/src/platform/as3/bh/demo/Sample.as")
        out = late_fixups.hoist_block_vars_used_after(platform, sample)
        self.assertIn("var usedInit:int = 0;", out)
        self.assertIn("var usedUninit:Number = NaN;", out)
        self.assertIn("var usedRef:String = null;", out)
        self.assertIn("usedInit = 5;", out)
        self.assertNotIn("var usedUninit:Number;\n", out)
        self.assertIn("var localOnly:int = 2;", out)
        self.assertIn("for (var idx:int = 0;", out)
        self.assertIn("var closureVar:int = 9;", out)

    def test_qualify_inherited_statics_and_as3_class_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plat = Path(tmp) / "src" / "platform" / "as3"
            grand_file = plat / "pkg" / "grand" / "GrandBase.as"
            base_file = plat / "pkg" / "sub" / "Base.as"
            child_file = plat / "pkg" / "sub" / "Child.as"
            grand_file.parent.mkdir(parents=True)
            base_file.parent.mkdir(parents=True)

            grand_file.write_text(
                "package pkg.grand {\n"
                "  public class GrandBase {\n"
                "    public static const GRAND_CONST:int = 7;\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            base_file.write_text(
                "package pkg.sub {\n"
                "  import pkg.grand.GrandBase;\n"
                "  public class Base extends GrandBase {\n"
                "    public static var BASE_VAR:int = 1;\n"
                "    public static const SHADOWED:int = 2;\n"
                "    public static function helperFn():int { return 3; }\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            child_src = (
                "package pkg.sub {\n"
                "  public class Child extends Base {\n"
                "    private var SHADOWED:int = 9;\n"
                "    public function test(p:int):Object {\n"
                '      var s:String = "BASE_VAR";\n'
                "      var a:int = BASE_VAR + GRAND_CONST + helperFn() + SHADOWED;\n"
                "      return { BASE_VAR: a };\n"
                "    }\n"
                "  }\n"
                "}\n"
            )
            child_file.write_text(child_src, encoding="utf-8")

            self.assertEqual(late_fixups._as3_class_file(child_file, child_src, "Base"), base_file)
            self.assertIsNone(late_fixups._as3_class_file(child_file, child_src, "NoSuchClass"))

            # Non-platform file untouched
            non_plat = Path(tmp) / "other" / "Child.as"
            self.assertEqual(late_fixups.qualify_inherited_statics(non_plat, child_src), child_src)

            out = late_fixups.qualify_inherited_statics(child_file, child_src)
            self.assertIn("pkg.sub.Base.BASE_VAR", out)
            self.assertIn("pkg.grand.GrandBase.GRAND_CONST", out)
            self.assertIn("pkg.sub.Base.helperFn()", out)
            self.assertNotIn("pkg.sub.Base.SHADOWED", out)
            self.assertIn('var s:String = "BASE_VAR";', out)
            self.assertIn("{ BASE_VAR: a }", out)

            # Missing base / no statics leaves source unchanged
            orphan_src = "package pkg.sub {\n  public class Orphan extends MissingBase {}\n}\n"
            self.assertEqual(late_fixups.qualify_inherited_statics(child_file, orphan_src), orphan_src)

    def test_rename_shadowing_private_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plat = Path(tmp) / "src" / "platform" / "as3" / "bh"
            plat.mkdir(parents=True)
            parent_file = plat / "Parent.as"
            child_file = plat / "Child.as"
            parent_src = (
                "package bh {\n"
                "  public class Parent {\n"
                "    protected var shared:int = 1;\n"
                "    private var downShadow:int = 2;\n"
                "    private var uniquePriv:int = 3;\n"
                "    public function readParent():int { return this.downShadow + uniquePriv; }\n"
                "  }\n"
                "}\n"
            )
            child_src = (
                "package bh {\n"
                "  public class Child extends Parent {\n"
                "    private var shared:int = 10;\n"
                "    public var downShadow:int = 20;\n"
                "    public function copy(other:Child):Object {\n"
                "      this.shared = other.shared + shared;\n"
                '      var label:String = "shared";\n'
                "      return { shared: this.shared };\n"
                "    }\n"
                "  }\n"
                "}\n"
            )
            parent_file.write_text(parent_src, encoding="utf-8")
            child_file.write_text(child_src, encoding="utf-8")

            child_out = late_fixups.rename_shadowing_private_fields(child_file, child_src)
            self.assertIn("private var shared_Child:int = 10;", child_out)
            self.assertIn("this.shared_Child = other.shared_Child + shared_Child;", child_out)
            self.assertIn('var label:String = "shared";', child_out)
            self.assertIn("{ shared: this.shared_Child }", child_out)

            parent_out = late_fixups.rename_shadowing_private_fields(parent_file, parent_src)
            self.assertIn("private var downShadow_Parent:int = 2;", parent_out)
            self.assertIn("return this.downShadow_Parent + uniquePriv;", parent_out)
            self.assertIn("private var uniquePriv:int = 3;", parent_out)

            # Non-platform or no-class or missing base / no shadow returns unchanged
            self.assertEqual(
                late_fixups.rename_shadowing_private_fields(Path(tmp) / "other" / "Child.as", child_src),
                child_src,
            )
            clean_src = "package bh {\n  public class Clean extends MissingBase {\n    private var solo:int = 1;\n  }\n}\n"
            self.assertEqual(late_fixups.rename_shadowing_private_fields(plat / "Clean.as", clean_src), clean_src)

    def test_copy_runtime_sources_and_render_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_port = tmp_path / "port"
            rt_file = fake_port / "runtime" / "haxe" / "port" / "runtime" / "As3.hx"
            rt_file.parent.mkdir(parents=True)
            rt_file.write_text("package port.runtime;\nclass As3 {}\n", encoding="utf-8")
            out_dir = tmp_path / "out"

            with mock.patch.object(workspace_paths, "port_dir", return_value=fake_port):
                copied = late_fixups.copy_runtime_sources(tmp_path, out_dir)
            self.assertEqual(copied, [out_dir / "port" / "runtime" / "As3.hx"])
            self.assertTrue((out_dir / "port" / "runtime" / "As3.hx").is_file())

            with mock.patch.object(workspace_paths, "port_dir", return_value=tmp_path / "missing"):
                self.assertEqual(late_fixups.copy_runtime_sources(tmp_path, out_dir), [])

        empty_stats = state.ConvertStats(files=3)
        self.assertEqual(
            late_fixups.render_summary(empty_stats),
            "3 files converted\nunsupported constructs: none found",
        )
        non_empty = state.ConvertStats(files=2, unsupported=Counter({"switch_fallthrough": 4, "with_stmt": 1}))
        self.assertEqual(
            late_fixups.render_summary(non_empty),
            "2 files converted\nunsupported constructs:\n  switch_fallthrough: 4\n  with_stmt: 1",
        )


class TestAs3ToHaxeConversionAndCache(_StateIsolatedTestCase):
    def test_convert_expressions_core_rewrites(self) -> None:
        helper = state.AS3_HELPER
        src = (
            'var r = /a\\"b/gi;\n'
            "var u = undefined;\n"
            "var n = NaN;\n"
            "var inf = Infinity;\n"
            "var chk = isNaN(n);\n"
            "var mx = Int.MAX_VALUE + UInt.MAX_VALUE + Float.MAX_VALUE;\n"
            "var mn = Int.MIN_VALUE + UInt.MIN_VALUE + Float.MIN_VALUE;\n"
            "if (a =(= null)) {}\n"
            "if((a || b == null ? 1 : 2)) {}\n"
            f"var p = x =(= {helper}.toBool(flag) ? 1 : 2;\n"
            "var q = x =(= obj.val ? 1 : 2;\n"
            "var t = x =(= -1 ? 1 : 2;\n"
            'testCommunity(port.runtime.As3.index(c.args, 0)) == "get" ? '
            "port.runtime.As3.toInt(port.runtime.As3.index(c.args, 1)) : -1;\n"
        )
        out = as3_to_haxe.convert_expressions(src)
        self.assertIn(f'{helper}.re("a\\"b", "gi")', out)
        self.assertIn("var u = null;", out)
        self.assertIn("var n = Math.NaN;", out)
        self.assertIn("var inf = Math.POSITIVE_INFINITY;", out)
        self.assertIn("Math.isNaN(n)", out)
        self.assertIn(f"{helper}.INT_MAX_VALUE", out)
        self.assertIn(f"{helper}.UINT_MAX_VALUE", out)
        self.assertIn(f"{helper}.FLOAT_MAX_VALUE", out)
        self.assertIn(f"{helper}.INT_MIN_VALUE", out)
        self.assertIn(f"{helper}.UINT_MIN_VALUE", out)
        self.assertIn(f"{helper}.FLOAT_MIN_VALUE", out)
        self.assertIn("== null", out)
        self.assertIn(f"if(({helper}.toBool(a) || b == null) ?", out)
        self.assertIn("== flag ?", out)
        self.assertIn("== obj.val ?", out)
        self.assertIn("== -1 ?", out)

    def test_convert_text_end_to_end_synthetic_classes(self) -> None:
        state.load_uint_members({"score"})
        as3_src = (
            "package demo.pkg {\n"
            "  import flash.utils.Dictionary;\n"
            "  import flash.utils.ByteArray;\n"
            "  public class Fighter {\n"
            "    public var dict:Dictionary = new Dictionary();\n"
            "    public var vec:Vector.<int> = new Vector.<int>();\n"
            "    public function run(param1:uint, raw:Object):String {\n"
            "      var isU:Boolean = raw is uint;\n"
            "      var isB:Boolean = raw is ByteArray;\n"
            "      var asB:ByteArray = raw as ByteArray;\n"
            "      var ch:String = String.fromCharCode(65);\n"
            '      var s:String = "" + param1;\n'
            '      var t:String = ("" + ch);\n'
            "      if (!isU && !isB && asB == null) {\n"
            '        throw "bad: " + s;\n'
            "      }\n"
            "      return s + t;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        state.SINK_HOISTED_LOCALS = True
        as3_to_haxe._sync_exports()
        converted, stats = as3_to_haxe.convert_text(as3_src, "Fighter.as")
        self.assertTrue(converted.startswith("package demo.pkg;\n"))
        self.assertIn("new flash.utils.Dictionary()", converted)
        self.assertIn("(Vector.create() : Vector<Int>)", converted)
        self.assertIn("port.runtime.As3.isUInt(", converted)
        self.assertIn("port.runtime.As3.isByteArray(", converted)
        self.assertIn("port.runtime.As3.asByteArray(", converted)
        self.assertIn("port.runtime.NativeString.fromCharCode(65)", converted)
        self.assertIn("Std.string(param1)", converted)
        self.assertIn("port.runtime.RawString", converted)
        self.assertEqual(stats.files, 1)

        # Default package and unsupported construct tracking (switch fallthrough + labeled break across loop)
        default_pkg_src = (
            "package {\n"
            "  public class EdgeCases {\n"
            "    public function check(x:int):int {\n"
            "      loop1:\n"
            "      switch (x) {\n"
            "        case 1:\n"
            "          while (x > 0) {\n"
            "            break loop1;\n"
            "          }\n"
            "          x++;\n"
            "        case 2:\n"
            "          return x;\n"
            "      }\n"
            "      x = x + 1;\n"
            "      return x;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        conv2, stats2 = as3_to_haxe.convert_text(default_pkg_src, "EdgeCases.as")
        self.assertTrue(conv2.startswith("package;\n"))
        self.assertGreater(stats2.unsupported["switch_fallthrough"], 0)
        self.assertGreater(stats2.unsupported["labeled_break_across_loop"], 0)

    def test_file_cache_key_and_convert_cache_key_and_convert_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "src" / "as3" / "10.11" / "scripts" / "demo"
            scripts.mkdir(parents=True)
            src_file = scripts / "Sample.as"
            src_file.write_text(
                "package demo {\n"
                "  import bh.platform.Hook;\n"
                "  public class Sample {\n"
                "    public function f():int {\n"
                "      Hook.ping(); // bh-platform:hook\n"
                "      return 42;\n"
                "    }\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            recovered_dir = root / "src" / "as3-recovered" / "10.11"
            recovered_dir.mkdir(parents=True)
            (recovered_dir / "note.txt").write_text("rec1", encoding="utf-8")

            state.ROOT = root
            state.RECOVERED_METHODS_DIR = recovered_dir
            state.FIELD_INIT_ORDER_PATH = root / "missing1.json"
            state.HOISTED_LOCALS_PATH = root / "missing2.json"
            state.TEMP_RECEIVERS_PATH = root / "missing3.json"
            state.ELEMENT_TYPES_PATH = root / "missing4.json"
            state.FILE_CACHE_DIR = root / "build" / "cache"
            as3_to_haxe._sync_exports()

            k1 = as3_to_haxe.file_cache_key()
            self.assertEqual(len(k1), 64)
            (recovered_dir / "note.txt").write_text("rec2", encoding="utf-8")
            k2 = as3_to_haxe.file_cache_key()
            self.assertNotEqual(k1, k2)

            ck1 = as3_to_haxe.convert_cache_key([src_file])
            state.VERSION = "10.99"
            as3_to_haxe._sync_exports()
            ck2 = as3_to_haxe.convert_cache_key([src_file])
            self.assertNotEqual(ck1, ck2)
            state.VERSION = "10.11"
            as3_to_haxe._sync_exports()

            # Cached conversion: miss -> hit -> corrupt recovery
            out_dir = root / "build" / "out"
            state.RAW = True
            state.RAW_STATS = state.RawStats()
            state.FILE_CACHE_KEY = k2
            as3_to_haxe._sync_exports()

            stats_miss = as3_to_haxe.convert_file(src_file, root, "10.11", out_dir)
            self.assertEqual(stats_miss.files, 1)
            self.assertEqual(state.RAW_STATS.files, 1)
            self.assertEqual(state.RAW_STATS.marked_lines, 1)
            self.assertEqual(state.RAW_STATS.imports, 1)
            out_hx = out_dir / "demo" / "Sample.hx"
            self.assertTrue(out_hx.is_file())
            self.assertNotIn("Hook.ping", out_hx.read_text(encoding="utf-8"))

            # Reset RAW_STATS and remove output to prove cache hit writes output & updates RAW_STATS
            out_hx.unlink()
            state.RAW_STATS = state.RawStats()
            as3_to_haxe._sync_exports()
            with mock.patch.object(as3_to_haxe, "_convert_file_text", side_effect=AssertionError("must hit cache")):
                stats_hit = as3_to_haxe.convert_file(src_file, root, "10.11", out_dir)
            self.assertEqual(stats_hit.files, 1)
            self.assertTrue(out_hx.is_file())
            self.assertEqual(state.RAW_STATS.files, 1)
            self.assertEqual(state.RAW_STATS.marked_lines, 1)
            self.assertEqual(state.RAW_STATS.imports, 1)

            # Corrupt pickle cache file should fall back cleanly to reconversion
            cache_files = list(state.FILE_CACHE_DIR.rglob("*.pickle"))
            self.assertEqual(len(cache_files), 1)
            cache_files[0].write_bytes(b"not-a-valid-pickle")
            stats_rec = as3_to_haxe.convert_file(src_file, root, "10.11", out_dir)
            self.assertEqual(stats_rec.files, 1)

    def test_workers_state_init_use_version_and_parallel(self) -> None:
        self.assertEqual(as3_to_haxe.convert_workers(10), 1)
        with mock.patch.dict(os.environ, {state.CONVERT_WORKERS_ENV: "4"}):
            self.assertEqual(as3_to_haxe.convert_workers(60), 4)
        with mock.patch.dict(os.environ, {state.CONVERT_WORKERS_ENV: "0"}):
            self.assertEqual(as3_to_haxe.convert_workers(60), 1)
        with mock.patch.dict(os.environ, {state.CONVERT_WORKERS_ENV: ""}):
            self.assertGreaterEqual(as3_to_haxe.convert_workers(60), 1)

        saved = as3_to_haxe._convert_state()
        self.assertIn("VERSION", saved)
        saved_alt = dict(saved, VERSION="10.99", RAW=True)
        with mock.patch.object(as3_to_haxe, "use_version") as mock_use_version:
            as3_to_haxe._convert_worker_init(saved_alt)
        mock_use_version.assert_called_once_with("10.99")
        self.assertTrue(state.RAW)

        # Exercise use_version with synthetic version-names and aliases JSON
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vnames = root / "build" / "version-names" / "10.11_to_10.99.json"
            vnames.parent.mkdir(parents=True)
            vnames.write_text(
                json.dumps({"carried": {"class_1": "Hero", "class_2": "class_99", "foo": "bar"}}),
                encoding="utf-8",
            )
            aliases = root / "client" / "symbols" / "10.99.aliases.json"
            aliases.parent.mkdir(parents=True)
            aliases.write_text(
                json.dumps({"aliases": [{"alias": "CustomAlias", "renamed": "pkg.class_77"}]}),
                encoding="utf-8",
            )
            state.ROOT = root
            state.VERSION = "10.11"
            state.version_aliases.cache_clear()
            as3_to_haxe._sync_exports()

            with mock.patch("tools.port_version_names.apply_version_to_module") as mock_apply:
                as3_to_haxe.use_version("10.99")
            self.assertGreater(mock_apply.call_count, 0)
            self.assertEqual(state.VERSION, "10.99")
            self.assertIn("Hero", state.DEOBFUSCATED_CLASSES)
            self.assertIn("CustomAlias", state.ALIASED_CLASSES)

            # Exercise convert_parallel + _convert_one via an in-process dummy pool
            scripts = root / "src" / "as3" / "10.11" / "scripts"
            scripts.mkdir(parents=True)
            f1 = scripts / "A.as"
            f1.write_text(
                "package {\n  import bh.platform.X;\n  public class A {\n"
                "    public function g():void { X.y(); // bh-platform:x\n }\n  }\n}\n",
                encoding="utf-8",
            )
            out_dir = root / "build" / "par_out"
            state.VERSION = "10.11"
            state.RAW = True
            state.RAW_STATS = state.RawStats()
            state.FILE_CACHE_KEY = ""
            as3_to_haxe._sync_exports()

            class _DummyPool:
                def __init__(self, max_workers, initializer, initargs):
                    self.max_workers = max_workers
                    self.initializer = initializer
                    self.initargs = initargs

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def map(self, fn, iterable, chunksize=1):
                    return [fn(item) for item in iterable]

            agg = state.ConvertStats()
            with mock.patch("concurrent.futures.ProcessPoolExecutor", _DummyPool):
                as3_to_haxe.convert_parallel([f1], root, "10.11", out_dir, 2, agg)
            self.assertEqual(agg.files, 1)
            self.assertTrue((out_dir / "A.hx").is_file())
            self.assertEqual(state.RAW_STATS.files, 2)


class TestAs3ToHaxeCLI(_StateIsolatedTestCase):
    def _make_workspace(self, tmp: Path) -> tuple[Path, Path, Path]:
        scripts = tmp / "src" / "as3" / "10.11" / "scripts"
        (scripts / "demo").mkdir(parents=True)
        (scripts / "bh").mkdir(parents=True)
        platform = tmp / "src" / "platform" / "as3" / "bh"
        platform.mkdir(parents=True)

        sample = scripts / "demo" / "Sample.as"
        sample.write_text(
            "package demo {\n"
            "  import bh.platform.Mod;\n"
            "  public class Sample {\n"
            "    public static function greet(name:String):String {\n"
            "      Mod.mark(); // bh-platform:mark\n"
            "      return name;\n"
            "    }\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        bh_file = scripts / "bh" / "GameHook.as"
        bh_file.write_text(
            "package bh {\n  public class GameHook {}\n}\n",
            encoding="utf-8",
        )
        plat_file = platform / "Mod.as"
        plat_file.write_text(
            "package bh {\n  public class Mod {\n"
            "    public static function mark(n:int = 0):void {}\n"
            "  }\n}\n",
            encoding="utf-8",
        )
        fake_port = tmp / "port"
        rt = fake_port / "runtime" / "haxe" / "port" / "runtime" / "As3.hx"
        rt.parent.mkdir(parents=True)
        rt.write_text("package port.runtime;\nclass As3 {}\n", encoding="utf-8")

        state.ROOT = tmp
        state.RECOVERED_METHODS_DIR = tmp / "src" / "as3-recovered" / "10.11"
        state.FIELD_INIT_ORDER_PATH = tmp / "build" / "port-haxe" / "10.11" / "field-init-order.json"
        state.HOISTED_LOCALS_PATH = tmp / "build" / "port-haxe" / "10.11" / "hoisted-locals.json"
        state.TEMP_RECEIVERS_PATH = tmp / "build" / "port-haxe" / "10.11" / "temp-receivers.json"
        state.ELEMENT_TYPES_PATH = tmp / "build" / "port-haxe" / "10.11" / "element-types.json"
        state.FILE_CACHE_DIR = tmp / "build" / "file-cache"
        as3_to_haxe._sync_exports()
        return sample, fake_port, tmp / "build" / "out"

    def test_cli_convert_cache_hit_no_cache_raw_native_file_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str).resolve()
            sample, fake_port, out_dir = self._make_workspace(tmp)

            with mock.patch.object(workspace_paths, "port_dir", return_value=fake_port):
                # 1. Full convert (relative output under build/)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp), "--output", "build/out",
                    ])
                self.assertEqual(rc, 0)
                self.assertIn("3 files converted", buf.getvalue())
                self.assertIn("runtime helpers: 1 files", buf.getvalue())
                self.assertTrue((out_dir / state.CONVERT_KEY_FILE).is_file())
                self.assertTrue((out_dir / "demo" / "Sample.hx").is_file())
                self.assertTrue((out_dir / "bh" / "GameHook.hx").is_file())

                # 2. Second convert hits top-level conversion cache
                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    rc2 = as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp), "--output", str(out_dir),
                    ])
                self.assertEqual(rc2, 0)
                self.assertIn("conversion cache hit", buf2.getvalue())

                # 3. --no-cache clears build/out and reconverts; --native sets ELEMENT_TYPED_CONTAINERS=False
                stale = out_dir / "stale.hx"
                stale.write_text("stale", encoding="utf-8")
                buf3 = io.StringIO()
                with contextlib.redirect_stdout(buf3):
                    rc3 = as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp),
                        "--output", str(out_dir), "--no-cache", "--native",
                    ])
                self.assertEqual(rc3, 0)
                self.assertFalse(stale.exists())
                self.assertFalse(state.ELEMENT_TYPED_CONTAINERS)

                # 4. --raw excludes src/platform and bh/ tree and prints raw stats
                raw_out = tmp / "build" / "raw_out"
                buf4 = io.StringIO()
                with contextlib.redirect_stdout(buf4):
                    rc4 = as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp),
                        "--output", str(raw_out), "--raw", "--no-cache",
                    ])
                self.assertEqual(rc4, 0)
                self.assertIn("1 files converted", buf4.getvalue())
                self.assertIn("raw game: 1 marked platform lines and 1 platform imports", buf4.getvalue())
                self.assertFalse((raw_out / "bh" / "GameHook.hx").exists())

                # 5. Single --file mode converts only that file without clearing output or writing key
                single_out = tmp / "build" / "single_out"
                single_out.mkdir(parents=True)
                keep = single_out / "keep.txt"
                keep.write_text("keep", encoding="utf-8")
                buf5 = io.StringIO()
                with contextlib.redirect_stdout(buf5):
                    rc5 = as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp),
                        "--output", str(single_out), "--file", str(sample),
                    ])
                self.assertEqual(rc5, 0)
                self.assertTrue(keep.exists())
                self.assertTrue((single_out / "demo" / "Sample.hx").is_file())
                self.assertFalse((single_out / state.CONVERT_KEY_FILE).exists())

                # 6. Refuses to clear existing output outside build/
                outside = tmp / "not_build"
                outside.mkdir()
                with self.assertRaisesRegex(ValueError, "refusing to clear output outside build/"):
                    as3_to_haxe.main([
                        "convert", "--version", "10.11", "--root", str(tmp),
                        "--output", str(outside), "--no-cache",
                    ])

                # 7. Parallel dispatch branch (workers > 1)
                par_out = tmp / "build" / "par_cli"
                with (
                    mock.patch.object(as3_to_haxe, "convert_workers", return_value=2),
                    mock.patch.object(as3_to_haxe, "convert_parallel") as mock_par,
                ):
                    buf7 = io.StringIO()
                    with contextlib.redirect_stdout(buf7):
                        rc7 = as3_to_haxe.main([
                            "convert", "--version", "10.11", "--root", str(tmp),
                            "--output", str(par_out), "--no-cache",
                        ])
                self.assertEqual(rc7, 0)
                mock_par.assert_called_once()

    def test_cli_summary_check_and_version_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str).resolve()
            self._make_workspace(tmp)

            # summary
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = as3_to_haxe.main(["summary", "--version", "10.11", "--root", str(tmp)])
            self.assertEqual(rc, 0)
            self.assertIn("3 files converted", buf.getvalue())

            # check success
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = as3_to_haxe.main(["check", "--version", "10.11", "--root", str(tmp)])
            self.assertEqual(rc_ok, 0)
            self.assertIn("3 files converted", buf_ok.getvalue())

            # check failure: no AS3 files
            empty_root = tmp / "empty"
            empty_root.mkdir()
            err_empty = io.StringIO()
            with contextlib.redirect_stderr(err_empty):
                rc_empty = as3_to_haxe.command_check(argparse.Namespace(root=empty_root, version="10.11"))
            self.assertEqual(rc_empty, 1)
            self.assertIn("no AS3 files found", err_empty.getvalue())

            # check failure: converted output missing package header
            err_bad = io.StringIO()
            with (
                mock.patch.object(as3_to_haxe, "convert_text", return_value=("class Bad {}", state.ConvertStats(files=1))),
                contextlib.redirect_stderr(err_bad),
            ):
                rc_bad = as3_to_haxe.command_check(argparse.Namespace(root=tmp, version="10.11"))
            self.assertEqual(rc_bad, 1)
            self.assertIn("does not start with a Haxe package declaration", err_bad.getvalue())

            # main triggers use_version when args.version != state.VERSION
            with (
                mock.patch.object(as3_to_haxe, "use_version") as mock_uv,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc_v = as3_to_haxe.main(["summary", "--version", "10.99", "--root", str(empty_root)])
            self.assertEqual(rc_v, 0)
            mock_uv.assert_called_once_with("10.99")


if __name__ == "__main__":
    unittest.main()
