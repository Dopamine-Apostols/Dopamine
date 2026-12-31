"""Unit tests for engine/tools/as3_to_haxe_passes/coercions.py."""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = str(ROOT / "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

from tools.as3_to_haxe_passes import coercions, hoisting, state  # noqa: E402

H = state.AS3_HELPER


class TestNumericAndReturnHelpers(unittest.TestCase):
    def test_fix_numeric_value_property_coercion(self) -> None:
        src = f"var a = {H}.toFloat(x).value + {H}.toFloat(y.z).value;"
        expected = f"var a = {H}.toFloat((x).value) + {H}.toFloat((y.z).value);"
        self.assertEqual(coercions.fix_numeric_value_property_coercion(src), expected)

        # Without .value suffix or with unmatched paren: leave intact and still fix later ones
        mixed = f"{H}.toFloat(a) + {H}.toFloat(b).value"
        self.assertEqual(
            coercions.fix_numeric_value_property_coercion(mixed),
            f"{H}.toFloat(a) + {H}.toFloat((b).value)",
        )
        unclosed = f"{H}.toFloat(a"
        self.assertEqual(coercions.fix_numeric_value_property_coercion(unclosed), unclosed)

    def test_fix_malformed_logical_or_bool_call(self) -> None:
        src = f"var ok = {H}.toBool({H}.logicalOr(left) && left > 0, right);"
        expected = f"var ok = (({H}.toBool(left) && left > 0) || {H}.toBool(right));"
        self.assertEqual(coercions.fix_malformed_logical_or_bool_call(src), expected)

    def test_convert_known_screen_assignment_casts(self) -> None:
        src = "var_8863 = param1;\nvar_6263 = param1;\nvar_9999 = param1;"
        expected = "var_8863 = cast param1;\nvar_6263 = cast param1;\nvar_9999 = param1;"
        self.assertEqual(coercions.convert_known_screen_assignment_casts(src), expected)

    def test_convert_uint_returns(self) -> None:
        src = (
            f"function f():UInt {{\n"
            f"   if (a) return {H}.index(arr, i);\n"
            f"   return -{H}.index(arr, j);\n"
            f"}}\n"
            f"function g():Int {{ return {H}.index(arr, k); }}\n"
            f"function broken():UInt {{ return {H}.index(arr, 0);"
        )
        out = coercions.convert_uint_returns(src)
        self.assertIn(f"return {H}.toUInt({H}.index(arr, i));", out)
        self.assertIn(f"return {H}.toUInt(-{H}.index(arr, j));", out)
        self.assertIn(f"function g():Int {{ return {H}.index(arr, k); }}", out)
        self.assertIn(f"function broken():UInt {{ return {H}.index(arr, 0);", out)

    def test_convert_dynamic_comparator_returns(self) -> None:
        src = (
            "arr.sort(function(a:Dynamic, b:Dynamic):Int { return a.score - b.score; });\n"
            "arr.sort(function(a:Dynamic):Int { return a.x.y + a.z.w; });\n"
            "arr.sort(function(a:Int, b:Int):Int { return a.x - b.x; });\n"
            "arr.sort(function(a:Dynamic):Int { return a.x * a.y;"
        )
        out = coercions.convert_dynamic_comparator_returns(src)
        self.assertIn(f"return {H}.toInt(a.score - b.score);", out)
        self.assertIn(f"return {H}.toInt(a.x.y + a.z.w);", out)
        self.assertIn("function(a:Int, b:Int):Int { return a.x - b.x; }", out)
        self.assertIn("function(a:Dynamic):Int { return a.x * a.y;", out)

    def test_fix_type_frontier_value_shapes(self) -> None:
        snippet = "\n".join([
            "if(by.best == null || c.hits > by.best.hits || c.hits == by.best.hits && c.damage > by.best.damage)",
            "pl.attacks.length > 0 ? a : b",
            "var _loc23_:Bool = (_loc12_.var_9222 != null ? _loc12_.var_9222.var_13464 : param2.var_10228.method_113(param2.var_10836)) <= param3.var_10228.method_113(param3.var_10836);",
            "var_14893.var_11297 = _loc3_.var_10477 % 12;",
            "if (_loc42_.length != _loc15_.numRegister)",
            "if (param1 != 0 && param2 != 0 && param3 != 0 && param4 != 0 && ok)",
            "if ((_loc17_.var_11835 & 0xFFFF) == param1)",
            "if ((port.runtime.As3.index(param3.var_12798, _loc8_).var_11835 & 0xFFFF) == param1.var_13881.var_12172)",
            "if (_loc17_.var_14823 == param2)",
            "if (_loc18_.var_11095 == param3 && _loc19_.var_11095 == param4)",
            "if (var_5913 % 10 >= var_6558.var_8279.var_3377 || var_5913 % 10 < var_6558.var_8279.var_3377)",
            f"if ({H}.toUInt({H}.index({H}.index(var_9966, param1), param2)) + {H}.mathMax2(50,{H}.toFloat({H}.index({H}.index(var_106, param1), param2))) > _loc3_)",
            "if (back.var_960 != extra && v < NAMES.length && c.mID == controllerID)",
            "if (taken.length >= MAX_STEPS || at >= steps.length || n > MAX_FILES || n > PART_SIZE || m > MAX_MODS)",
            "if ((_loc11_ != null ? _loc11_.var_14656 : (_loc12_ != null ? _loc12_.var_12098 : 0)) == param1)",
            "if (_loc11_.var_14656 == param1 || _loc12_.var_12098 == param1)",
        ])
        out = coercions.fix_type_frontier_value_shapes(snippet)
        self.assertIn(f'{H}.compare(c.hits, ">", by.best.hits)', out)
        self.assertIn(f'{H}.compare(c.damage, ">", by.best.damage)', out)
        self.assertIn(f"{H}.toInt(pl.attacks.length) > 0 ?", out)
        self.assertIn(f"{H}.toBool(_loc12_.var_9222.var_13464)", out)
        self.assertIn(f"var_14893.var_11297 = {H}.toInt(_loc3_.var_10477 % 12);", out)
        self.assertIn(f'{H}.compare(_loc42_.length, "!=", _loc15_.numRegister)', out)
        self.assertIn(f'{H}.compare(param1, "!=", 0) &&', out)
        self.assertIn(f'{H}.compare(param4, "!=", 0) &&', out)
        self.assertIn(f'{H}.compare((_loc17_.var_11835 & 0xFFFF), "==", param1)', out)
        self.assertIn(f'{H}.compare(_loc18_.var_11095, "==", param3)', out)
        self.assertIn(f'{H}.compare(var_5913 % 10, ">=", var_6558.var_8279.var_3377)', out)
        self.assertIn(f'{H}.compare(back.var_960, "!=", extra)', out)
        self.assertIn(f'{H}.compare(m, ">", MAX_MODS)', out)
        self.assertIn(f'{H}.compare(_loc12_.var_12098, "==", param1)', out)


class TestBooleanAndComparisonGrouping(unittest.TestCase):
    def test_fix_logical_and_value_comparison_grouping(self) -> None:
        self.assertEqual(
            coercions.fix_logical_and_value_comparison_grouping("if ((a && b) == null)\n"),
            "if (a && b == null)\n",
        )
        self.assertEqual(
            coercions.fix_logical_and_value_comparison_grouping("if (x != (a && b))\n"),
            "if (x != a && b)\n",
        )
        # Ternary inside parens or single operand or no && stays untouched
        self.assertEqual(
            coercions.fix_logical_and_value_comparison_grouping("if ((a ? b : c && d) == 0)\n"),
            "if ((a ? b : c && d) == 0)\n",
        )
        self.assertEqual(
            coercions.fix_logical_and_value_comparison_grouping("if ((a) == null)\n"),
            "if ((a) == null)\n",
        )
        self.assertEqual(
            coercions.fix_logical_and_value_comparison_grouping("if ((a && b\n"),
            "if ((a && b\n",
        )

    def test_fix_logical_and_numeric_tail(self) -> None:
        self.assertEqual(
            coercions.fix_logical_and_numeric_tail(f"if (ok && {H}.toInt(x))\n"),
            f"if (ok && {H}.toInt(x) != 0)\n",
        )
        self.assertEqual(
            coercions.fix_logical_and_numeric_tail(f"if (ok && {H}.toUInt(x) && {H}.toFloat(y))\n"),
            f"if (ok && {H}.toUInt(x) && {H}.toFloat(y) != 0)\n",
        )
        # Already compared or arithmetic: unchanged
        for line in (
            f"if (ok && {H}.toInt(x) == 1)\n",
            f"if (ok && {H}.toInt(x) > 0)\n",
            f"if (ok && {H}.toInt(x) + 1 > 0)\n",
            "plain line\n",
            f"if (ok && {H}.toInt(x\n",
        ):
            self.assertEqual(coercions.fix_logical_and_numeric_tail(line), line)

    def test_fix_bool_relational_comparison_grouping(self) -> None:
        self.assertEqual(
            coercions.fix_bool_relational_comparison_grouping("var r = flag == (a) < (b);\n"),
            "var r = flag == (a < b);\n",
        )
        self.assertEqual(
            coercions.fix_bool_relational_comparison_grouping("var r = flag != (x + 1) >= (y - 1);\n"),
            "var r = flag != (x + 1 >= y - 1);\n",
        )
        # No relational op, missing right paren group, or unclosed parens: unchanged
        for line in (
            "var r = flag == (a) + (b);\n",
            "var r = flag == (a) < b;\n",
            "var r = flag == (a < b;\n",
            "var r = flag == (a) < (b;\n",
            "var r = a < b;\n",
        ):
            self.assertEqual(coercions.fix_bool_relational_comparison_grouping(line), line)

    def test_fix_malformed_if_not_bitwise_comparison(self) -> None:
        self.assertEqual(
            coercions.fix_malformed_if_not_bitwise_comparison("if!(a && (b & 1) != 0) {}"),
            "if(!(a && (b & 1) != 0)) {}",
        )
        self.assertEqual(
            coercions.fix_malformed_if_not_bitwise_comparison("if!(a && (b | 2) != 0) {}"),
            "if(!(a && (b | 2) != 0)) {}",
        )
        # Non-matching patterns remain untouched
        self.assertEqual(
            coercions.fix_malformed_if_not_bitwise_comparison("if!(a && b) {}"),
            "if!(a && b) {}",
        )
        self.assertEqual(
            coercions.fix_malformed_if_not_bitwise_comparison("if!(a && (b & 1) != 0"),
            "if!(a && (b & 1) != 0",
        )

    def test_fix_boolean_numeric_comparisons(self) -> None:
        self.assertEqual(
            coercions.fix_boolean_numeric_comparisons("if ((a && b) == 0)\n"),
            "if (!(a && b))\n",
        )
        self.assertEqual(
            coercions.fix_boolean_numeric_comparisons("if ((a || b) != 0)\n"),
            "if ((a || b))\n",
        )
        self.assertEqual(
            coercions.fix_boolean_numeric_comparisons("if (count == 0)\n"),
            "if (count == 0)\n",
        )
        self.assertEqual(
            coercions.fix_boolean_numeric_comparisons(" == 0\n"),
            " == 0\n",
        )

    def test_fix_logical_bitwise_operand_truthiness(self) -> None:
        self.assertEqual(
            coercions.fix_logical_bitwise_operand_truthiness("if (ok && (flags & MASK))\n"),
            "if (ok && (flags & MASK) != 0)\n",
        )
        self.assertEqual(
            coercions.fix_logical_bitwise_operand_truthiness("if (ok && ((a + b) ^ c))\n"),
            "if (ok && ((a + b) ^ c) != 0)\n",
        )
        # Already compared, non-bitwise, or contains comparison/logical op at top level
        for line in (
            "if (ok && (flags & MASK) != 0)\n",
            "if (ok && (a == b & 1))\n",
            "if (ok && (a + b))\n",
            "if (ok && flag)\n",
            "if (ok && (flags & MASK\n",
        ):
            self.assertEqual(coercions.fix_logical_bitwise_operand_truthiness(line), line)

    def test_fix_logical_null_comparisons(self) -> None:
        self.assertEqual(
            coercions.fix_logical_null_comparisons(f"if ((a || {H}.toBool(b)) == null)\n"),
            "if ((a || b == null))\n",
        )
        self.assertEqual(
            coercions.fix_logical_null_comparisons(f"if ((a || b || {H}.toBool(c)) != null)\n"),
            "if ((a || b || c != null))\n",
        )
        # Non-matching cases
        for line in (
            "if (x == null)\n",
            "if ((a || b) == null)\n",
            f"if ((a || {H}.toBool(b) && c) == null)\n",
            " == null\n",
        ):
            self.assertEqual(coercions.fix_logical_null_comparisons(line), line)

    def test_convert_numeric_not_expressions(self) -> None:
        self.assertEqual(
            coercions.convert_numeric_not_expressions("var z = !(a + b) && !(c & 1);"),
            f"var z = !{H}.toBool(a + b) && !{H}.toBool(c & 1);",
        )
        self.assertEqual(
            coercions.convert_numeric_not_expressions("var z = !(a && b) || !(c || d);"),
            "var z = !(a && b) || !(c || d);",
        )

    def test_convert_parenthesized_logical_values(self) -> None:
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("var x = (a || b);"),
            f"var x = ({H}.logicalOr(a, b));",
        )
        # Conditions, calls, negations, and top-level ternaries stay boolean; nested value parens convert
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("if (a || b) foo(c || d);"),
            "if (a || b) foo(c || d);",
        )
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("var x = !(a || b);"),
            "var x = !(a || b);",
        )
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("var x = (flag ? a : b || c);"),
            "var x = (flag ? a : b || c);",
        )
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("if (x == (a || b))"),
            f"if (x == ({H}.logicalOr(a, b)))",
        )
        self.assertEqual(
            coercions.convert_parenthesized_logical_values("var x = (a || b"),
            "var x = (a || b",
        )


class TestTypedInitializersAndAssignments(unittest.TestCase):
    def test_convert_typed_var_initializers(self) -> None:
        cases = [
            ("var a:Int = x / 2;", f"var a:Int = {H}.toInt(x / 2);"),
            ("var a:Int = 5;", "var a:Int = 5;"),
            ("var a:Int = obj.count;", "var a:Int = obj.count;"),
            ("var a:Int = obj.x + 1;", f"var a:Int = {H}.toInt(obj.x + 1);"),
            ("var a:Int = c ? 1 : 2;", f"var a:Int = {H}.toInt(c ? 1 : 2);"),
            (f"var a:Int = {H}.index(arr, 0);", f"var a:Int = {H}.toInt({H}.index(arr, 0));"),
            (f"var a:Int = {H}.mathMax2(x, y);", f"var a:Int = {H}.toInt({H}.mathMax2(x, y));"),
            ("var u:UInt = 3000000000;", f"var u:UInt = {H}.toUInt(3000000000);"),
            (f"var f:Float = {H}.toInt(a) || 1.0;", f"var f:Float = {H}.toFloat({H}.logicalOr({H}.toInt(a), 1.0));"),
            (f"var f:Float = {H}.logicalOr(a, 1.0);", f"var f:Float = {H}.toFloat({H}.logicalOr(a, 1.0));"),
            ("var f:Float = 1.5;", "var f:Float = 1.5;"),
            ("var b:Bool = obj;", f"var b:Bool = {H}.toBool(obj);"),
            ("var b:Bool = true;", "var b:Bool = true;"),
            ("var b:Bool = x == y;", "var b:Bool = x == y;"),
            ("var b:Bool = re.test(s);", "var b:Bool = re.test(s);"),
            ("var b:Bool = function() { return 1; };", "var b:Bool = function() { return 1; };"),
            (f"var a:Int = {H}.toInt(x);", f"var a:Int = {H}.toInt(x);"),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self.assertEqual(coercions.convert_typed_var_initializers(src), expected)

    def test_convert_reference_typed_initializers_and_assignments(self) -> None:
        with mock.patch.object(state, "ALIASED_CLASSES", "HeroAlias"), \
             mock.patch.object(state, "DEOBFUSCATED_CLASSES", "CostumeType"):
            src = (
                "function run():Void {\n"
                "   var s:Sprite = getObj();\n"
                "   var n:Sprite = null;\n"
                "   var m:Sprite = new Sprite();\n"
                "   var t1:Sprite = flag ? makeSprite(1) : makeSprite(2);\n"
                "   var t2:Sprite = flag ? a : b;\n"
                "   var plain:String = getStr();\n"
                "   var alias:HeroAlias = getHero();\n"
                "   var cls:CostumeType = null;\n"
                "   s = otherObj;\n"
                "   s = null;\n"
                "   s = new Sprite();\n"
                "   s = cast other;\n"
                "   cls = getCostume();\n"
                "   cls = new CostumeType();\n"
                "}\n"
            )
            out = coercions.convert_reference_typed_initializers(src)
            self.assertIn("var s:Sprite = cast(getObj());", out)
            self.assertIn("var n:Sprite = null;", out)
            self.assertIn("var m:Sprite = new Sprite();", out)
            # Matching ternary call arms not cast
            self.assertIn("var t1:Sprite = flag ? makeSprite(1) : makeSprite(2);", out)
            # Non-matching ternary arms wrapped in parens inside cast(...)
            self.assertIn("var t2:Sprite = cast((flag ? a : b));", out)
            self.assertIn("var plain:String = getStr();", out)
            self.assertIn("var alias:HeroAlias = cast(getHero());", out)
            self.assertIn("   s = cast(otherObj);", out)
            self.assertIn("   s = null;", out)
            self.assertIn("   s = new Sprite();", out)
            self.assertIn("   s = cast other;", out)
            self.assertIn("   cls = cast(getCostume());", out)
            # convert_class_typed_assignments casts non-null/non-cast assignments to class-typed locals
            self.assertIn("   cls = cast(new CostumeType());", out)

    def test_reference_typed_helpers_edge_cases(self) -> None:
        self.assertFalse(coercions.reference_typed_ternary_has_matching_call_arms("a"))
        self.assertFalse(coercions.reference_typed_ternary_has_matching_call_arms("a ? b"))
        self.assertIsNone(coercions.ternary_arm_callee("foo"))
        self.assertIsNone(coercions.ternary_arm_callee("foo(1) + 2"))
        self.assertEqual(coercions.ternary_arm_callee("a.b(1, 2)"), "a.b")

        # Direct test of convert_reference_typed_assignment
        span = "var s:Sprite = null;\n   s = dynVal;\nvar u:Unrelated = null;\n   u = dynVal;\n   missing = dynVal;\n"
        pattern = re.compile(r"(?P<indent>^[ \t]*)(?P<name>[A-Za-z_]\w*)\s*=\s*(?P<expr>[^;\n]+);", re.M)
        matches = list(pattern.finditer(span))
        cast_types = state.AS3_CAST_CALL_TYPES
        self.assertEqual(
            coercions.convert_reference_typed_assignment(span, matches[0], cast_types),
            "   s = cast(dynVal);",
        )
        self.assertEqual(
            coercions.convert_reference_typed_assignment(span, matches[1], cast_types),
            "   u = dynVal;",
        )
        self.assertEqual(
            coercions.convert_reference_typed_assignment(span, matches[2], cast_types),
            "   missing = dynVal;",
        )
        # Unclosed function bodies handled gracefully
        self.assertEqual(
            coercions.convert_reference_typed_assignments_scoped("function f() { var s:Sprite;", cast_types),
            "function f() { var s:Sprite;",
        )
        self.assertEqual(
            coercions.convert_reference_typed_assignments_scoped("function f();", cast_types),
            "function f();",
        )
        self.assertEqual(
            coercions.convert_class_typed_assignments("function f() { var c:Class_1;"),
            "function f() { var c:Class_1;",
        )
        self.assertEqual(
            coercions.convert_class_typed_assignments("function f();"),
            "function f();",
        )


class TestLogicalOrAndKnownArgumentCoercions(unittest.TestCase):
    def test_convert_default_logical_or_calls(self) -> None:
        src = f"var a = Std.string(x || y); var b = {H}.toInt(Std.string(p || q)); var c = {H}.toFloat(z"
        out = coercions.convert_default_logical_or_calls(src)
        self.assertEqual(
            out,
            f"var a = Std.string({H}.logicalOr(x, y)); "
            f"var b = {H}.toInt(Std.string({H}.logicalOr(p, q))); "
            f"var c = {H}.toFloat(z",
        )

    def test_convert_call_argument_logical_or(self) -> None:
        src = "foo(a || b, c == d || e); if (x || y) bar(p || q); broken(a || b"
        out = coercions.convert_call_argument_logical_or(src)
        self.assertEqual(
            out,
            f"foo({H}.logicalOr(a, b), c == d || e); if (x || y) bar({H}.logicalOr(p, q)); broken(a || b",
        )

    def test_convert_known_argument_coercions(self) -> None:
        with mock.patch.object(state, "ALIASED_CLASSES", "HeroEnum"), \
             mock.patch.object(coercions, "load_element_types", return_value={
                 "strings": ["knownStr"],
                 "string_methods": ["getLabel"],
             }):
            src = (
                "function method_4897(a:Dynamic, b:Int, c:Int):Void {}\n"
                "obj.method_4897(a, idx, c);\n"
                "obj.method_4623(a, 'lit', knownStr);\n"
                "obj.method_4623(a, b);\n"
                "obj.method_823(val);\n"
                "obj.method_1467(a || b);\n"
                "obj.method_4016(obj.getLabel());\n"
                "Class_714.method_9120(ctx, key);\n"
                "Class_16.method_3885(a, b, spr);\n"
                "obj.method_3079(cast already);\n"
                "UiKit.text(panel, label);\n"
                "Type.allEnums(Class_12);\n"
                "Type.createEnum(HeroEnum, name);\n"
                "Type.createEnumIndex(class_5, 0);\n"
                "Type.enumConstructor(ev);\n"
                "var s1:String = dynVal;\n"
                "var s2:String = 'ok';\n"
                f"var s3:String = {H}.asType(dynVal, String);\n"
                "function retStr(p:String):String {\n"
                "   if (ok) return p;\n"
                "   return dynVal;\n"
                "}\n"
            )
            out = coercions.convert_known_argument_coercions(src)
            self.assertIn("function method_4897(a:Dynamic, b:Int, c:Int):Void {}", out)
            self.assertIn(f"obj.method_4897(a, {H}.toInt(idx), c);", out)
            self.assertIn(f"obj.method_4623({state.STRING_ARG_CALL}(a), 'lit', knownStr);", out)
            self.assertIn("obj.method_4623(a, b);", out)
            self.assertIn(f"obj.method_823({state.STRING_ARG_CALL}(val));", out)
            self.assertIn(f"obj.method_1467({state.STRING_ARG_CALL}({H}.logicalOr(a, b)));", out)
            self.assertIn("obj.method_4016(obj.getLabel());", out)
            self.assertIn(f"Class_714.method_9120(ctx,{state.STRING_ARG_CALL}(key));", out)
            self.assertIn("Class_16.method_3885(a, b,cast spr);", out)
            self.assertIn("obj.method_3079(cast already);", out)
            self.assertIn(f"UiKit.text(panel,{state.STRING_ARG_CALL}(label));", out)
            self.assertIn("Type.allEnums(untyped Class_12);", out)
            self.assertIn("Type.createEnum(untyped HeroEnum, name);", out)
            self.assertIn("Type.createEnumIndex(untyped class_5, 0);", out)
            self.assertIn("Type.enumConstructor(cast ev);", out)
            self.assertIn(f"var s1:String = {H}.coerceString(dynVal);", out)
            self.assertIn("var s2:String = 'ok';", out)
            self.assertIn(f"var s3:String = {H}.asType(dynVal, String);", out)
            self.assertIn("if (ok) return p;", out)
            self.assertIn(f"return {H}.coerceString(dynVal);", out)

    def test_string_arg_and_declared_string_expression_edge_cases(self) -> None:
        with mock.patch.object(coercions, "load_element_types", return_value={
            "strings": ["title"],
            "string_methods": ["getName"],
        }):
            self.assertEqual(coercions.string_arg("null"), "null")
            self.assertEqual(coercions.string_arg("__AS3_NONCODE_3__"), "__AS3_NONCODE_3__")
            self.assertEqual(coercions.string_arg('"hi" + x'), '"hi" + x')
            self.assertTrue(coercions.is_declared_string_expression("a.title"))
            self.assertTrue(coercions.is_declared_string_expression("a[0].getName()"))
            self.assertFalse(coercions.is_declared_string_expression("_loc1_"))
            self.assertFalse(coercions.is_declared_string_expression("param1"))
            self.assertFalse(coercions.is_declared_string_expression("123"))
            self.assertFalse(coercions.is_declared_string_expression("a.getName()()"))
            self.assertFalse(coercions.is_declared_string_expression("a[0"))
            self.assertFalse(coercions.is_declared_string_expression("a + b"))
            with mock.patch.object(coercions, "DECLARED_STRING_ARGUMENTS", False):
                self.assertFalse(coercions.is_declared_string_expression("title"))
            with mock.patch.object(state, "STRING_ARG_MACRO", False):
                self.assertEqual(coercions.string_arg("other"), "Std.string(other)")

        # Unclosed paren in named call / method_4623 / string return
        self.assertEqual(coercions.convert_named_call_args("foo(a", "foo", {0: coercions.cast_arg}), "foo(a")
        self.assertEqual(coercions.convert_method_4623_args("x.method_4623(a, b"), "x.method_4623(a, b")
        self.assertEqual(coercions.convert_string_returns("function f():String { return a;"), "function f():String { return a;")


class TestFunctionScopedAssignmentsAndBooleanBranchHelpers(unittest.TestCase):
    def test_convert_function_scoped_typed_assignments(self) -> None:
        src = (
            "public var fStr:String;\n"
            "private static var fInt:Int;\n"
            "var fUInt:UInt;\n"
            "var fFloat:Float;\n"
            "var fBool:Bool;\n"
            "function work(pStr:String, pInt:Int):Void {\n"
            "   var s:String = '';\n"
            "   var i:Int = 0;\n"
            "   var u:UInt = 0;\n"
            "   var f:Float = 0;\n"
            "   var b:Bool = false;\n"
            "   s += numVal;\n"
            "   i += 3;\n"
            "   i /= 2;\n"
            "   i |= mask;\n"
            "   u |= 3000000000;\n"
            "   f *= scale;\n"
            "   b += 1;\n"
            "   fStr = ok ? pStr : null;\n"
            "   fUInt = ok ? 1 : port.runtime.As3.toUInt(x);\n"
            "   fInt = ok ? 1 : 2;\n"
            "   s = dynVal;\n"
            "   s = pStr;\n"
            "   s = pStr.toLowerCase();\n"
            f"   s = {H}.asType(dynVal, String);\n"
            "   s = null;\n"
            "   b = dynVal;\n"
            "   b = a == c;\n"
            "   i = 42;\n"
            "   i = dynVal;\n"
            "   u = 5;\n"
            "   f = ok ? 1.0 : 2.5;\n"
            "   f = dynVal;\n"
            "   f = cast already;\n"
            "}\n"
        )
        out = coercions.convert_function_scoped_typed_assignments(src)
        self.assertIn(f"   s += {state.STRING_ARG_CALL}(numVal);", out)
        self.assertIn("   i += 3;", out)
        self.assertIn(f"   i = {H}.toInt({H}.numeric('/', i, 2));", out)
        self.assertIn(f"   i = {H}.toInt(i | (mask));", out)
        self.assertIn(f"   u = {H}.toUInt(u | {H}.toUInt(3000000000));", out)
        self.assertIn(f"   f = {H}.toFloat({H}.numeric('*', f, scale));", out)
        self.assertIn("   b += 1;", out)
        self.assertIn("   fStr = cast (ok ? pStr : null);", out)
        self.assertIn("   fUInt = ok ? 1 : port.runtime.As3.toUInt(x);", out)
        self.assertIn("   fInt = cast (ok ? 1 : 2);", out)
        self.assertIn(f"   s = {H}.coerceString(dynVal);", out)
        self.assertIn("   s = pStr;", out)
        self.assertIn("   s = pStr.toLowerCase();", out)
        self.assertIn(f"   s = {H}.asType(dynVal, String);", out)
        self.assertIn("   s = null;", out)
        self.assertIn(f"   b = {H}.toBool(dynVal);", out)
        self.assertIn("   b = a == c;", out)
        self.assertIn("   i = 42;", out)
        self.assertIn(f"   i = {H}.toInt(dynVal);", out)
        self.assertIn(f"   u = {H}.toUInt(5);", out)
        self.assertIn("   f = ok ? 1.0 : 2.5;", out)
        self.assertIn(f"   f = {H}.toFloat(dynVal);", out)
        self.assertIn("   f = cast already;", out)

        # Edge cases: empty types, unbalanced braces in expr, unclosed function
        self.assertEqual(coercions.apply_function_typed_assignments("x = 1;", {}), "x = 1;")
        self.assertEqual(
            coercions.apply_function_typed_assignments("i = foo(1, 2;\n", {"i": "Int"}),
            "i = foo(1, 2;\n",
        )
        self.assertEqual(
            coercions.convert_function_scoped_typed_assignments("function broken(a:Int"),
            "function broken(a:Int",
        )
        self.assertEqual(
            coercions.convert_function_scoped_typed_assignments("function noBody(a:Int):Void;"),
            "function noBody(a:Int):Void;",
        )
        self.assertEqual(
            coercions.convert_function_scoped_typed_assignments("function unclosed():Void { x = 1;"),
            "function unclosed():Void { x = 1;",
        )

    def test_ternary_helper_flags(self) -> None:
        self.assertTrue(coercions.typed_ternary_arm_matches(f"{H}.toInt(x)", "Int", {}))
        self.assertTrue(coercions.typed_ternary_arm_matches("true", "Bool", {}))
        self.assertTrue(coercions.typed_ternary_arm_matches("c ? 1 : (d ? 2 : 3)", "Int", {}))
        self.assertFalse(coercions.typed_field_ternary_can_cast("plain", "Int", {}))
        self.assertTrue(coercions.literal_ternary("a ? 1 : (b ? -2.5 : 3)"))
        self.assertFalse(coercions.literal_ternary("a ? x : 1"))
        with mock.patch.object(coercions, "LITERAL_TERNARY_FLOATS", False):
            self.assertFalse(coercions.literal_ternary("a ? 1 : 2"))
            self.assertFalse(coercions.uint_literal_ternary(f"a ? 1 : {H}.toUInt(x)"))

    def test_remove_redundant_boolean_branch_helpers(self) -> None:
        src = (
            "var fieldFlag:Bool;\n"
            "function isReady():Bool { return true; }\n"
            "function check(paramFlag:Bool, dyn:Dynamic):Void {\n"
            f"   if ({H}.toBool(paramFlag) && {H}.toBool(this.fieldFlag) && {H}.toBool(isReady())) {{}}\n"
            f"   while ({H}.toBool(a == b) || {H}.toBool(!dyn) || {H}.toBool({H}.isType(dyn, Sprite))) {{}}\n"
            f"   var r = {H}.toBool(true && false) ? 1 : 2;\n"
            f"   var kept1 = {H}.toBool(paramFlag);\n"
            f"   if ({H}.toBool(dyn)) {{}}\n"
            f'   var str = "if ({H}.toBool(paramFlag))";\n'
            "}\n"
            "function bad1(a:Int\n"
            "function bad2():Void;\n"
        )
        out = coercions.remove_redundant_boolean_branch_helpers(src)
        self.assertIn("if ((paramFlag) && (this.fieldFlag) && (isReady())) {}", out)
        self.assertIn(f"while ((a == b) || (!dyn) || ({H}.isType(dyn, Sprite))) {{}}", out)
        self.assertIn("var r = (true && false) ? 1 : 2;", out)
        self.assertIn(f"var kept1 = {H}.toBool(paramFlag);", out)
        self.assertIn(f"if ({H}.toBool(dyn)) {{}}", out)
        self.assertIn(f'var str = "if ({H}.toBool(paramFlag))";', out)


class TestDowncastsReturnsAndPseudoStrings(unittest.TestCase):
    def test_convert_type_tested_downcasts_and_typed_null_conditionals(self) -> None:
        src = (
            "var a:Sprite = cast((Std.isOfType(x, Sprite) ? x : null));\n"
            f"var b:MovieClip = cast((ok && {H}.isType(y.z, MovieClip) ? y.z : null));\n"
            "var _loc1_:Sprite = cast((flag ? getSprite() : null));\n"
            "var _loc2_:Sprite = cast((flag ? getSprite() : other));\n"
            "var c:Sprite = cast((Std.isOfType(x, Sprite ? x : null));\n"
        )
        out = coercions.convert_type_tested_downcasts(src)
        self.assertIn("var a:Sprite = Std.isOfType(x, Sprite) ? (cast x : Sprite) : null;", out)
        self.assertIn(f"var b:MovieClip = ok && {H}.isType(y.z, MovieClip) ? (cast y.z : MovieClip) : null;", out)
        self.assertIn("var _loc1_:Sprite = flag ? (cast getSprite() : Sprite) : null;", out)
        self.assertIn("var _loc2_:Sprite = cast((flag ? getSprite() : other));", out)
        self.assertIn("var c:Sprite = cast((Std.isOfType(x, Sprite ? x : null));", out)

        with mock.patch.object(coercions, "TYPE_TESTED_DOWNCASTS", False):
            self.assertEqual(coercions.convert_type_tested_downcasts(src), src)

    def test_convert_type_tested_returns(self) -> None:
        src = (
            "function getSprite():Sprite {\n"
            "   var _loc1_:DisplayObject = getChild();\n"
            "   var _loc2_:Sprite = null;\n"
            "   if (Std.isOfType(_loc1_, Sprite)) return _loc1_;\n"
            f"   if ({H}.isType(_loc1_.child, Sprite)) return _loc1_.child;\n"
            "   if (ok) return _loc2_;\n"
            "   return _loc3_;\n"
            "}\n"
            "function lateTest():Sprite {\n"
            "   var _loc1_:DisplayObject = getChild();\n"
            "   if (early) return _loc1_;\n"
            "   if (Std.isOfType(_loc1_, Sprite)) {}\n"
            "}\n"
        )
        out = coercions.convert_type_tested_returns(src)
        self.assertIn("if (Std.isOfType(_loc1_, Sprite)) return cast _loc1_;", out)
        self.assertIn(f"if ({H}.isType(_loc1_.child, Sprite)) return cast _loc1_.child;", out)
        self.assertIn("if (ok) return _loc2_;", out)
        self.assertIn("return _loc3_;", out)
        self.assertIn("if (early) return _loc1_;", out)

    def test_convert_pseudo_string_local_assignments(self) -> None:
        src = (
            "class Class_5 {\n"
            "   function run():Void {\n"
            f"      var _loc1_:Dynamic = {H}.asType(null, String);\n"
            f"      var _loc2_:Dynamic = {H}.asType(null, String);\n"
            "      _loc1_ = rawVal;\n"
            f"      _loc2_ = {H}.coerceString(done);\n"
            "   }\n"
            "   function unclosed():Void {\n"
            "}\n"
        )
        with mock.patch.object(coercions, "load_element_types", return_value={
            "string_locals": {"class_5/run": [1]},
        }):
            out = coercions.convert_pseudo_string_local_assignments(src)
        self.assertIn("var _loc1_:String = null;", out)
        self.assertIn(f"var _loc2_:Dynamic = {H}.asType(null, String);", out)
        self.assertIn(f"      _loc1_ = {H}.coerceString(rawVal);", out)
        self.assertIn(f"      _loc2_ = {H}.coerceString(done);", out)

        # Verify MINED_STRING_LOCAL_SKIPS prevents rewriting CostumeType/method_5047/_loc14_
        skip_src = (
            "class CostumeType {\n"
            "   function method_5047():Void {\n"
            f"      var _loc14_:Dynamic = {H}.asType(null, String);\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(coercions, "load_element_types", return_value={
            "string_locals": {"CostumeType/method_5047": [14]},
        }):
            skip_out = coercions.convert_pseudo_string_local_assignments(skip_src)
        self.assertIn(f"var _loc14_:Dynamic = {H}.asType(null, String);", skip_out)

    def test_is_large_integer_literal(self) -> None:
        self.assertFalse(coercions.is_large_integer_literal("2147483647"))
        self.assertTrue(coercions.is_large_integer_literal("2147483648"))
        self.assertFalse(coercions.is_large_integer_literal("0xFFFFFFFF"))


class TestComparisonChainsAndFlashAbstracts(unittest.TestCase):
    def test_convert_logical_boolean_assignments(self) -> None:
        src = (
            "flag = a && b;\n"
            f"flag2 = {H}.index(arr, 0) && (x & 1);\n"
            "flag3 = a == 1 && true;\n"
            "flag4 = cond ? a && b : false;\n"
        )
        out = coercions.convert_logical_boolean_assignments(src)
        self.assertIn(f"flag = {H}.toBool(a) && {H}.toBool(b);", out)
        self.assertIn(f"flag2 = {H}.toBool({H}.index(arr, 0)) && {H}.toBool((x & 1));", out)
        self.assertIn("flag3 = a == 1 && true;", out)
        self.assertIn("flag4 = cond ? a && b : false;", out)

    def test_convert_comparison_chain_booleans_and_ternaries(self) -> None:
        self.assertEqual(
            coercions.convert_comparison_chain_booleans("var r = a < b != c < d;"),
            "var r = (a < b) != (c < d);",
        )
        self.assertEqual(
            coercions.convert_comparison_chain_booleans("var r = a > 0 == b > 0;"),
            "var r = (a > 0) == (b > 0);",
        )
        self.assertEqual(
            coercions.convert_comparison_chain_booleans("var r = flag == a < b;"),
            "var r = flag == (a < b);",
        )
        self.assertEqual(
            coercions.convert_comparison_chain_booleans("var r = a < b != flag;"),
            "var r = (a < b) != flag;",
        )
        # Chained ternary parenthesization
        chained = 'var r = x == 1 ? "a" : x == 2 ? "b" : x == 3 ? "c" : "d";'
        self.assertEqual(
            coercions.parenthesize_simple_chained_ternaries(chained),
            'var r = x == 1 ? "a" : (x == 2 ? "b" : (x == 3 ? "c" : "d"));',
        )

    def test_ternary_and_logical_and_grouping_fixes(self) -> None:
        # fix_ternary_comparison_grouping patterns
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = a ? (b)) == c : d;\n"),
            "var x = a ? (b) == c : d;\n",
        )
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = (a ? 1 : 2;\n"),
            "var x = a ? 1 : 2;\n",
        )
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = a < b) == c ? 1 : 2;\n"),
            "var x = (a < b) == c ? 1 : 2;\n",
        )
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = a ? 1 : 2) == 3;\n"),
            "var x = (a ? 1 : 2)) == 3;\n",
        )
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = a ? 1 : 2) + 3;\n"),
            "var x = (a ? 1 : 2)) + 3;\n",
        )
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = (a ? (b) : (c))) == 1;\n"),
            "var x = ((a ? (b) : (c))) == 1;\n",
        )
        # Balanced top-level ternary is not re-wrapped
        self.assertEqual(
            coercions.fix_ternary_comparison_grouping("var x = a ? 1 : (2) == 3;\n"),
            "var x = a ? 1 : (2) == 3;\n",
        )

        # fix_unmatched_logical_and_ternary_grouping
        self.assertEqual(
            coercions.fix_unmatched_logical_and_ternary_grouping("var x = a && (b ? c : d;\n"),
            "var x = a && b ? c : d;\n",
        )
        self.assertEqual(
            coercions.fix_unmatched_logical_and_ternary_grouping("if (a && (b) ? c : d)\n"),
            "if (a && (b) ? c : d)\n",
        )

        # fix_logical_and_ternary_result_comparison
        self.assertEqual(
            coercions.fix_logical_and_ternary_result_comparison("if (a && b ? c : d) == 1)\n"),
            "if (a && (b ? c : d) == 1)\n",
        )
        self.assertEqual(
            coercions.fix_logical_and_ternary_result_comparison("if (a && (b ? c : d) == 1)\n"),
            "if (a && (b ? c : d) == 1)\n",
        )

        # paren_depth_at & find_token_at_depth with escaped strings and nested brackets
        text = 'foo("a\\"(", [1, 2]) : end'
        self.assertEqual(coercions.paren_depth_at(text, len(text)), 0)
        self.assertEqual(coercions.find_token_at_depth(text, ":", 0, 0), text.index(":"))
        self.assertEqual(coercions.find_token_at_depth("a(b)", ")", 2, 1), 3)
        self.assertEqual(coercions.find_token_at_depth("abc", ":", 0, 0), -1)

    def test_convert_flash_abstract_compatibility(self) -> None:
        src = "\n".join([
            "var c:UInt = 4294967295;",
            'var bmp = new Bitmap(bd, "auto", true);',
            'tf.align = "center";',
            'spr.blendMode = "add";',
            'if (spr.blendMode != "normal") {}',
            "spr.filters = arr;",
            "var t = new Class_84(a, Context3DTextureFormat.BGRA);",
            "tex.Replace(b, Context3DTextureFormat.COMPRESSED);",
            "ctx.createRectangleTexture(w, h, fmt, false);",
            "var e = new KeyboardEvent(t, true, false, cc, kc, loc);",
            "stage.nativeWindow.close();",
            "if (p == Context3DProfile.BASELINE) {}",
            "ctx.requestContext3D(mode, prof);",
            "var pr = Context3DProfile.STANDARD;",
        ])
        out = coercions.convert_flash_abstract_compatibility(src)
        self.assertIn("var c:UInt = cast 4294967295;", out)
        self.assertIn('var bmp = new Bitmap(bd, cast "auto", true);', out)
        self.assertIn('tf.align = cast "center";', out)
        self.assertIn('spr.blendMode = cast "add";', out)
        self.assertIn('if (Std.string(spr.blendMode) != "normal") {}', out)
        self.assertIn("spr.filters = cast arr;", out)
        self.assertIn("var t = new Class_84(a, (cast Context3DTextureFormat.BGRA : String));", out)
        self.assertIn("tex.Replace(b, (cast Context3DTextureFormat.COMPRESSED : String));", out)
        self.assertIn("ctx.createRectangleTexture(w, h, cast fmt, false);", out)
        self.assertIn("var e = new KeyboardEvent(t, true, false, cc, kc, cast loc);", out)
        self.assertIn(f"{H}.nativeWindow(stage).close();", out)
        self.assertIn("if (p == (cast Context3DProfile.BASELINE : String)) {}", out)
        self.assertIn("ctx.requestContext3D(mode, cast prof);", out)
        self.assertIn("var pr = (cast Context3DProfile.STANDARD : String);", out)


class TestTruthinessNormalization(unittest.TestCase):
    def test_convert_ternary_truthiness(self) -> None:
        src = (
            "var x = obj ? 1 : 2;\n"
            "return a && b ? p || q : r;\n"
            "var y = a == b ? 1 : 2;\n"
            "var z = (a + b) ? 1 : 2;\n"
        )
        out = coercions.convert_ternary_truthiness(src)
        self.assertIn(f"var x = {H}.toBool(obj) ? 1 : 2;", out)
        self.assertIn(f"return {H}.toBool(a) && {H}.toBool(b) ? {H}.logicalOr(p, q) : r;", out)
        self.assertIn("var y = a == b ? 1 : 2;", out)
        self.assertIn("var z = (a + b) ? 1 : 2;", out)
        self.assertEqual(coercions.find_ternary_condition_start("a ? 1 : 2", 2), 0)
        self.assertEqual(coercions.find_ternary_condition_start("foo(a == b ? 1 : 2)", 11), 4)
        self.assertEqual(coercions.convert_ternary_branch_logical_or("c ? a : b"), "c ? a : b")

    def test_convert_truthy_conditions_and_logical_or_in_boolean(self) -> None:
        src = (
            f"if ({H}.logicalOr(a, b) && !(c & 1) && !(d + e) && !flag) {{}}\n"
            f"while (obj.prop && {H}.index(arr, 0)) {{}}\n"
            f"if (foo({H}.logicalOr(a, b)) && x == ({H}.logicalOr(p, q)) && arr[{H}.logicalOr(i, 0)]) {{}}\n"
            f"if ({H}.logicalOr(a, b) == null && {H}.hasKey(m, k) && a + b) {{}}\n"
            f"if ({H}.logicalOr(a == 1, true) && {H}.logicalOr(onlyOne)) {{}}\n"
            "if (unclosed"
        )
        out = coercions.convert_truthy_conditions(src)
        self.assertIn(
            f"if (({H}.toBool(a) || {H}.toBool(b)) && !{H}.toBool(c & 1) "
            f"&& !{H}.toBool(d + e) && !{H}.toBool(flag)) {{}}",
            out,
        )
        self.assertIn(f"while ({H}.toBool(obj.prop) && {H}.toBool({H}.index(arr, 0))) {{}}", out)
        # logicalOr in call arg, bracket index, or comparison stays intact
        self.assertIn(f"foo({H}.logicalOr(a, b))", out)
        self.assertIn(f"x == ({H}.logicalOr(p, q))", out)
        self.assertIn(f"arr[{H}.logicalOr(i, 0)]", out)
        self.assertIn(f"if ({H}.logicalOr(a, b) == null && {H}.hasKey(m, k) && a + b)", out)
        self.assertIn(f"(a == 1 || true) && {H}.toBool({H}.logicalOr(onlyOne))", out)

    def test_convert_logical_operand_truthiness(self) -> None:
        src = f"a && b; true && x; {H}.toBool(c) && d; x == y && z;"
        out = coercions.convert_logical_operand_truthiness(src)
        self.assertEqual(
            out,
            f"{H}.toBool(a) && b; true && x; {H}.toBool(c) && d; x == y && z;",
        )

    def test_is_inside_condition(self) -> None:
        s = "if (a && b) foo(c);"
        self.assertTrue(coercions.is_inside_condition(s, 4, 5))
        self.assertFalse(coercions.is_inside_condition(s, 16, 17))


class TestE4XArrayLayerBitwiseAndOperators(unittest.TestCase):
    def test_convert_xml_literals(self) -> None:
        src = 'var n = <item id={idVal} name=__AS3_NONCODE_0__/>;'
        self.assertEqual(
            coercions.convert_xml_literals(src),
            f'var n = {H}.xmlNode("item", (["id", idVal, "name", __AS3_NONCODE_0__] : Array<Dynamic>));',
        )

    def test_convert_e4x_attributes_and_typed_children(self) -> None:
        src = (
            "function parse(root:XML):Void {\n"
            "   var node:XML = root.childNode;\n"
            "   var skip1 = node.name();\n"
            "   var skip2 = node.text;\n"
            "   node.@[k] = v;\n"
            "   node.@id = 1;\n"
            "   var a = node.@[k];\n"
            "   var b = node.@id;\n"
            "   var d = root..item;\n"
            "   var c = desc.variable + desc.accessor;\n"
            "   for (el in (it : Iterator<XML>)) { trace(el.sub); }\n"
            "}\n"
        )
        out = coercions.convert_e4x_attributes(src)
        self.assertIn(f'{H}.xmlChild(root, "childNode")', out)
        self.assertIn("node.name()", out)
        self.assertIn("node.text", out)
        self.assertIn(f"{H}.setXmlAttribute(node, k, v)", out)
        self.assertIn(f'{H}.setXmlAttribute(node, "id", 1)', out)
        self.assertIn(f"{H}.xmlAttribute(node, k)", out)
        self.assertIn(f'{H}.xmlAttribute(node, "id")', out)
        self.assertIn(f'{H}.xmlDescendants(root, "item")', out)
        self.assertIn(
            f'{H}.xmlConcat({H}.xmlChild(desc, "variable"), {H}.xmlChild(desc, "accessor"))',
            out,
        )
        self.assertIn(f'{H}.xmlChild(el, "sub")', out)

    def test_force_mixed_array_literals(self) -> None:
        self.assertEqual(
            coercions.force_mixed_array_literals("var a = [{x: 1}, {y: 2}];"),
            "var a = ([{x: 1}, {y: 2}] : Array<Dynamic>);",
        )
        self.assertEqual(
            coercions.force_mixed_array_literals("foo([__AS3_NONCODE_0__, 1]);"),
            "foo(([__AS3_NONCODE_0__, 1] : Array<Dynamic>));",
        )
        self.assertEqual(
            coercions.force_mixed_array_literals("foo([arr[0], item]);"),
            "foo(([arr[0], item] : Array<Dynamic>));",
        )
        # Homogeneous array and indexing stay untouched
        self.assertEqual(
            coercions.force_mixed_array_literals("foo([1, 2]); arr[0];"),
            "foo([1, 2]); arr[0];",
        )

    def test_convert_layer_idioms(self) -> None:
        src = (
            "var hi = Math.max.apply(null, vals);\n"
            "var lo = Math.min.apply(null, vals);\n"
            "var a = new Array(10);\n"
            "var b = new Array<Dynamic>(1, 2);\n"
            "var c = new Array();\n"
            "var v = describeType(obj).factory.variable;\n"
            "var m = describeType(obj).factory.method;\n"
        )
        out = coercions.convert_layer_idioms(src)
        self.assertIn(f"var hi = {H}.mathApply(true, vals);", out)
        self.assertIn(f"var lo = {H}.mathApply(false, vals);", out)
        self.assertIn(f"var a = {H}.newArray(10);", out)
        self.assertIn(f"var b = {H}.newArray(1, 2);", out)
        self.assertIn("var c = new Array();", out)
        self.assertIn(f'{H}.xmlChild({H}.xmlChild(describeType(obj), "factory"), "variable")', out)
        self.assertIn(f'{H}.xmlChild({H}.xmlChild(describeType(obj), "factory"), "method")', out)

    def test_convert_wide_bitwise_literals(self) -> None:
        src = (
            "function setColor(c:UInt, a:Int):Void {}\n"
            "var x = val & 4294967295;\n"
            "var y = 2147483648 | val;\n"
            "var small = val & 1000000000;\n"
            "setColor(4294967295, 4294967295);\n"
        )
        out = coercions.convert_wide_bitwise_literals(src)
        self.assertIn("var x = val & 0xFFFFFFFF;", out)
        self.assertIn("var y = 0x80000000 | val;", out)
        self.assertIn("var small = val & 1000000000;", out)
        self.assertIn("setColor(0xFFFFFFFF, 4294967295);", out)

    def test_convert_mathmax_compound_position_and_object_literal_index(self) -> None:
        self.assertEqual(
            coercions.convert_mathmax_compound_position(f"buf.position += {H}.mathMax2(0, n);"),
            f"buf.position += {H}.toInt({H}.mathMax2(0, n));",
        )
        self.assertEqual(
            coercions.convert_object_literal_index("var v = {a: 1, b: 2}[k];"),
            f"var v = {H}.index({{a: 1, b: 2}}, k);",
        )
        self.assertEqual(
            coercions.convert_object_literal_index("return {a: 1}[k];"),
            f"return {H}.index({{a: 1}}, k);",
        )
        # Block closing brace followed by [ should not be rewritten
        self.assertEqual(
            coercions.convert_object_literal_index("if (ok) {}[0];"),
            "if (ok) {}[0];",
        )

    def test_typeof_reserved_property_and_delete(self) -> None:
        self.assertEqual(
            coercions.convert_typeof_operators("var t = typeof obj.val;"),
            f"var t = {H}.typeOf(obj.val);",
        )
        self.assertEqual(
            coercions.convert_reserved_property_access("var x = a.b.cast; var y = arr[0].cast;"),
            'var x = Reflect.field(a.b, "cast"); var y = Reflect.field(arr[0], "cast");',
        )
        src = "delete xml.@[k];\ndelete map.items[idx];\ndelete obj.prop;"
        self.assertEqual(
            coercions.convert_delete_operators(src),
            f'{H}.deleteXmlAttribute(xml, k);\n{H}.deleteField(map.items, idx);\n{H}.deleteField(obj, "prop");',
        )


class TestHoistingTempLocalsAndReturns(unittest.TestCase):
    def test_declare_temp_locals_and_split_recursive_function_vars(self) -> None:
        src = (
            "function run():Void {\n"
            "   var _temp_1:Dynamic = null;\n"
            "   _temp_10 = 1;\n"
            "   _temp_2 = 2;\n"
            "}\n"
        )
        out = coercions.declare_temp_locals(src)
        self.assertIn("var _temp_2:Dynamic = null;\n   var _temp_10:Dynamic = null;", out)
        self.assertEqual(out.count("var _temp_1:Dynamic"), 1)

        rec = '   var walk:Int->Int = function(n:Int) { return walk(n - 1); };\n   var s = "var x:Int = function";'
        rec_out = coercions.split_recursive_function_vars(rec)
        self.assertIn("   var walk:Int->Int;\n   walk = function(n:Int)", rec_out)
        self.assertIn('var s = "var x:Int = function";', rec_out)

    def test_hoist_block_scoped_vars(self) -> None:
        src = (
            "function f():Void {\n"
            "   var top:Int = 0;\n"
            "   if (cond) {\n"
            "      var hoisted:Int = 1;\n"
            "      var noInit:String;\n"
            "      var localOnly:Int = 2;\n"
            "      var nested = function() { var inner:Int = 3; };\n"
            "   }\n"
            "   trace(hoisted, noInit, top);\n"
            "}\n"
        )
        out = coercions.hoist_block_scoped_vars(src)
        self.assertIn("var hoisted:Int;", out)
        self.assertIn("var noInit:String;", out)
        self.assertIn("hoisted = 1;", out)
        self.assertNotIn("var hoisted:Int = 1;", out)
        self.assertIn("var localOnly:Int = 2;", out)
        self.assertIn("var inner:Int = 3;", out)

        # Verify _referenced_before_redeclaration with SINK_HOISTED_LOCALS and RESCOPE_HOISTED_LOCALS
        with mock.patch.object(state, "SINK_HOISTED_LOCALS", True):
            self.assertFalse(coercions._referenced_before_redeclaration("   var foo:Int = 1;", "foo"))
            self.assertTrue(coercions._referenced_before_redeclaration("   foo = 1;", "foo"))
        with mock.patch.object(state, "SINK_HOISTED_LOCALS", False), \
             mock.patch.object(hoisting, "RESCOPE_HOISTED_LOCALS", True):
            self.assertFalse(coercions._referenced_before_redeclaration("   var _loc1_:Int = 1;", "_loc1_"))
            self.assertTrue(coercions._referenced_before_redeclaration("   var named:Int = 1;", "named"))

    def test_add_missing_return_defaults(self) -> None:
        src = (
            "function a():Int {\n"
            "   if (ok) { return 1; }\n"
            "}\n"
            "function b():Bool {\n"
            "   doWork();\n"
            "}\n"
            "function c():Float {\n"
            "   doWork();\n"
            "}\n"
            "function d():String {\n"
            "   doWork();\n"
            "}\n"
            "function e():Void {\n"
            "   doWork();\n"
            "}\n"
            "function f():Int {\n"
            "   try {\n"
            "      return 1;\n"
            "   } catch (err:Dynamic) {\n"
            "      log(err);\n"
            "   }\n"
            "}\n"
            "function g():Int {\n"
            "   return 5; // trailing comment\n"
            "}\n"
            "function h():Int {\n"
            "   try {\n"
            "      doWork();\n"
            "   } catch (err:Dynamic) {\n"
            "      log(err);\n"
            "   }\n"
            "}\n"
        )
        out = coercions.add_missing_return_defaults(src)
        self.assertIn("function a():Int {\n   if (ok) { return 1; }\n\n   return 0;\n}", out)
        self.assertIn("return false;", out)
        self.assertIn("return Math.NaN;", out)
        self.assertIn("return null;", out)
        self.assertNotIn("function e():Void {\n   doWork();\n\n   return", out)
        # Terminal catch gets default return inserted inside catch block when try already returns
        self.assertIn("log(err);\n      return 0;\n   }", out)
        # When try does NOT return, default return is appended after catch block
        self.assertIn("function h():Int {\n   try {\n      doWork();\n   } catch (err:Dynamic) {\n      log(err);\n   }\n\n   return 0;\n}", out)
        self.assertIn("return 5; // trailing comment\n}", out)

    def test_convert_bare_returns_void_nulls_is_guarded_and_fill_bare(self) -> None:
        # Bare returns & terminal switch void default
        switch_src = (
            "function pick(k:Int):String {\n"
            "   if (k < 0) return;\n"
            "   if (k == 99) untyped return;\n"
            "   switch (k) {\n"
            "      case 1: return 'one';\n"
            "      default: return;\n"
            "   }\n"
            "}\n"
            "function v():Void { return; }\n"
        )
        switch_out = coercions.convert_bare_returns_in_value_functions(switch_src)
        self.assertIn("if (k < 0) return null;", switch_out)
        self.assertIn("if (k == 99) untyped return;", switch_out)
        self.assertIn("#if flash untyped return; #else return null; #end", switch_out)
        self.assertIn("function v():Void { return; }", switch_out)

        # convert_void_return_nulls
        void_src = "function v():Void { return null; }\nvar fn = function():Void { return null; };\nfunction s():String { return null; }"
        void_out = coercions.convert_void_return_nulls(void_src)
        self.assertEqual(
            void_out,
            "function v():Void { return; }\nvar fn = function():Void { return; };\nfunction s():String { return null; }",
        )

        # convert_is_guarded_returns
        guard_src = (
            f"if({H}.toBool({H}.isType(obj, Sprite)))\n"
            "{\n"
            "   return obj;\n"
            "}"
        )
        self.assertEqual(
            coercions.convert_is_guarded_returns(guard_src),
            f"if({H}.toBool({H}.isType(obj, Sprite)))\n{{\n   return {H}.asType(obj, Sprite);\n}}",
        )

        # fill_bare_typed_returns (including nested untyped function and Void)
        fill_src = (
            "function outer():Int {\n"
            "   var cb = function() { return; };\n"
            "   var inner = function():Bool { return; };\n"
            "   if (done) return;\n"
            "   return 1;\n"
            "}\n"
            "function noop():Void { return; }\n"
        )
        fill_out = coercions.fill_bare_typed_returns(fill_src)
        self.assertIn("var cb = function() { return; };", fill_out)
        self.assertIn("var inner = function():Bool { return false; };", fill_out)
        self.assertIn("if (done) return 0;", fill_out)
        self.assertIn("function noop():Void { return; }", fill_out)
        self.assertEqual(coercions.fill_bare_typed_returns("function f():Int { return 1; }"), "function f():Int { return 1; }")


class TestUnsupportedAndCrossTreeParamCoercions(unittest.TestCase):
    def test_collect_unsupported(self) -> None:
        src = (
            "import foo.Bar as Baz;\n"
            '// ignore "for each" and typeof x in comments\n'
            "§§push(1);\n"
            "for each (var x in arr) {}\n"
            "function get prop():Int { return 1; }\n"
            "namespace ns;\n"
            "var xml = <tag/>;\n"
            "var a = x as Foo;\n"
            "var b = x is Foo;\n"
            "delete obj.k;\n"
            "var r = /abc/gi;\n"
            'var o = {"k": 1};\n'
            "var attr = xml.@id;\n"
            "var t = typeof x;\n"
            "loop1:\n"
            "break loop1;\n"
            "with (obj) {}\n"
        )
        counts = coercions.collect_unsupported(src)
        for key in (
            "pseudo_ops",
            "for_each",
            "getter_setter",
            "namespace",
            "xml_literal",
            "as_operator",
            "is_operator",
            "delete_operator",
            "e4x_attribute",
            "typeof_operator",
            "labeled_break",
            "with_statement",
        ):
            self.assertEqual(counts[key], 1, f"expected 1 for {key}, got {counts[key]}")
        # label regex uses ^...$ without re.MULTILINE, so it matches standalone label text
        self.assertEqual(coercions.collect_unsupported("   loop1:\n")["label"], 1)
        # split_code classifies string/regex literals as non-code before pattern scanning
        self.assertEqual(counts["regex_literal"], 0)
        self.assertEqual(counts["quoted_object_keys"], 0)

    def test_layer_int_params_and_coerce_layer_int_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(coercions.layer_int_params(root), "")
            layer_dir = root / "src" / "platform" / "as3" / "bh"
            layer_dir.mkdir(parents=True)
            (layer_dir / "Util.as").write_text(
                "package bh {\n"
                "  public class Util {\n"
                "    public static function draw(x:int, label:String, color:uint):void {}\n"
                "    public static function noop(s:String):void {}\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            spec = coercions.layer_int_params(root)
            self.assertEqual(spec, "Util.draw:0,2")

            with mock.patch.object(state, "TREE_INT_PARAMS", spec):
                src = (
                    "Util.draw(val, 'a', cond ? c1 : c2);\n"
                    f"Util.draw(10, 'b', {H}.toUInt(c));\n"
                    "draw(a / 2, 'c', plain);\n"
                    "draw(Math.floor(x), 'd', 0xFF);\n"
                )
                out = coercions.coerce_layer_int_arguments(src, own_class="Util")
                self.assertIn(f"Util.draw({H}.toInt(val), 'a', {H}.toInt((cond ? c1 : c2)));", out)
                self.assertIn(f"Util.draw(10, 'b', {H}.toUInt(c));", out)
                # Bare calls to own_class only coerce args containing '/' or 'Math.'
                self.assertIn(f"draw({H}.toInt(a / 2), 'c', plain);", out)
                self.assertIn(f"draw({H}.toInt(Math.floor(x)), 'd', 0xFF);", out)

            with mock.patch.object(state, "TREE_INT_PARAMS", ""):
                self.assertEqual(coercions.coerce_layer_int_arguments("Util.draw(x, y, z);"), "Util.draw(x, y, z);")

    def test_tree_string_params_and_coerce_string_parameter_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "class_12.as"
            f2 = root / "Helper.as"
            f1.write_text(
                "public class class_12 {\n"
                "  public static function fmt(s:String, n:int):void {}\n"
                "}\n",
                encoding="utf-8",
            )
            f2.write_text(
                "public class Helper {\n"
                "  public static function dup(a:String):void {}\n"
                "  public static function dup(a:int, b:String):void {}\n"
                "}\n",
                encoding="utf-8",
            )
            spec = coercions.tree_string_params([f1, f2])
            self.assertEqual(spec, "class_12.fmt:0")

            with mock.patch.object(state, "TREE_STRING_PARAMS", spec):
                src = (
                    "Class_12.fmt(raw, 1);\n"
                    'class_12.fmt("lit", 2);\n'
                    "class_12.fmt(null, 3);\n"
                    "arr.map(Class_12.fmt);\n"
                )
                out = coercions.coerce_string_parameter_arguments(src)
                self.assertIn(f"Class_12.fmt({H}.stringParam(raw), 1);", out)
                self.assertIn('class_12.fmt("lit", 2);', out)
                self.assertIn("class_12.fmt(null, 3);", out)
                self.assertIn(
                    f"arr.map(function(v:Dynamic):Dynamic return Class_12.fmt({H}.stringParam(v)));",
                    out,
                )

            with mock.patch.object(state, "TREE_STRING_PARAMS", ""):
                self.assertEqual(coercions.coerce_string_parameter_arguments("Class_12.fmt(x, 1);"), "Class_12.fmt(x, 1);")


if __name__ == "__main__":
    unittest.main()
