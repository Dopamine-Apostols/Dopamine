"""Unit tests for AS3-to-Haxe declaration and audited rewrite passes.

Targets:
- engine/tools/as3_to_haxe_passes/declarations.py
- engine/tools/as3_to_haxe_passes/audited_rewrites.py
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = str(ROOT / "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

from tools.as3_to_haxe_passes import audited_rewrites, declarations, hoisting, state  # noqa: E402


# ---------------------------------------------------------------------------
# declarations.py tests
# ---------------------------------------------------------------------------


class TestUnwrapBoolStringConcats(unittest.TestCase):
    def test_unwraps_boolean_param_and_local(self) -> None:
        src = (
            "class Foo {\n"
            "   function bar(flag:Boolean):String {\n"
            "      var ready:Boolean = true;\n"
            "      var label:String = \"x\";\n"
            '      var a:String = "flag=" + ("" + flag);\n'
            '      var b:String = "ready=" + ("" + ready);\n'
            '      var c:String = "label=" + ("" + label);\n'
            '      var d:String = "keep=" + (" " + flag);\n'
            '      var e:String = "// " + ("" + flag);\n'
            "      return a + b + c + d + e;\n"
            "   }\n"
            "}\n"
        )
        out = declarations.unwrap_bool_string_concats(src)
        self.assertIn('"flag=" + flag;', out)
        self.assertIn('"ready=" + ready;', out)
        # Non-boolean local must stay wrapped
        self.assertIn('"label=" + ("" + label);', out)
        # Non-empty inner string literal must stay wrapped
        self.assertIn('"keep=" + (" " + flag);', out)
        # String literal starting with double quote containing slashes still unwraps
        self.assertIn('"// " + flag;', out)

    def test_respects_flag_and_skips_nested_and_interface_methods(self) -> None:
        src = (
            "interface IBar {\n"
            "   function proto(flag:Boolean):String;\n"
            "}\n"
            "class Outer {\n"
            "   function outer(flag:Boolean):String {\n"
            "      var fn:Function = function():void {};\n"
            '      return "f=" + ("" + flag);\n'
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.unwrap_bool_string_concats(src), src)

        simple = 'function f(b:Boolean):String { return "v=" + ("" + b); }'
        with mock.patch.object(declarations, "UNWRAP_BOOL_STRING_CONCATS", False):
            self.assertEqual(declarations.unwrap_bool_string_concats(simple), simple)


class TestInlinePostfixIndexTemps(unittest.TestCase):
    def test_inlines_array_subscript_and_callee_and_receiver_calls(self) -> None:
        src = (
            "function test():void {\n"
            "   var _temp_1:* = items;\n"
            "   _loc2_ = (_loc3_ = _loc2_) + 1;\n"
            "   res = _temp_1[_loc3_];\n"
            "   var _temp_2:* = obj.sub;\n"
            '   var _temp_3:* = "tag";\n'
            "   _loc4_ = (_loc5_ = _loc4_) - 1;\n"
            "   helper(_temp_2,_temp_3,_loc5_,extra);\n"
            "   var _temp_4:* = target.list;\n"
            "   var _temp_5:* = 42;\n"
            "   _loc6_ = (_loc7_ = _loc6_) + 1;\n"
            "   out = _temp_4.push(_temp_5,_loc7_);\n"
            "}\n"
        )
        out = declarations.inline_postfix_index_temps(src)
        self.assertIn("_loc2_ = (_loc3_ = _loc2_) + 1;\n   res = items[_loc3_];", out)
        self.assertIn('_loc4_ = (_loc5_ = _loc4_) - 1;\n   helper(obj.sub,"tag",_loc5_,extra);', out)
        self.assertIn("_loc6_ = (_loc7_ = _loc6_) + 1;\n   out = target.list.push(42,_loc7_);", out)
        self.assertNotIn("_temp_", out)

    def test_guards_against_impure_reused_or_mismatched_temps(self) -> None:
        impure = (
            "function f():void {\n"
            "   var _temp_1:* = getArr();\n"
            "   i = (j = i) + 1;\n"
            "   x = _temp_1[j];\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(impure), impure)

        reused = (
            "function f():void {\n"
            "   var _temp_1:* = arr;\n"
            "   i = (j = i) + 1;\n"
            "   x = _temp_1[j];\n"
            "   y = _temp_1;\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(reused), reused)

        index_in_callee = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   i = (j = i) + 1;\n"
            "   i.call(_temp_1,j);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(index_in_callee), index_in_callee)

        bad_receiver = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   i = (j = i) + 1;\n"
            "   _temp_1 + j;\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(bad_receiver), bad_receiver)

        arg_order_mismatch = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   i = (j = i) + 1;\n"
            "   foo(j,_temp_1);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(arg_order_mismatch), arg_order_mismatch)

        interface_and_nested = (
            "interface I { function proto():void; }\n"
            "function outer():void {\n"
            "   var inner = function():void {};\n"
            "   var _temp_1:* = items;\n"
            "   i = (j = i) + 1;\n"
            "   x = _temp_1[j];\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_postfix_index_temps(interface_and_nested), interface_and_nested)

        with mock.patch.object(declarations, "INLINE_POSTFIX_INDEX_TEMPS", False):
            self.assertEqual(declarations.inline_postfix_index_temps(impure), impure)


class TestInlineCallSpillTemps(unittest.TestCase):
    def test_inlines_compound_and_call_spills_with_pure_and_impure_receivers(self) -> None:
        src = (
            "function run():void {\n"
            "   var _temp_1:* = this.stats;\n"
            "   _temp_1.score += 10;\n"
            "   var _temp_2:* = obj.mgr;\n"
            "   var _temp_3:* = a + b;\n"
            "   res = _temp_2.apply(_temp_3, 1);\n"
            "   var _temp_4:* = getMgr();\n"
            "   _temp_4.reset();\n"
            "}\n"
        )
        out = declarations.inline_call_spill_temps(src)
        self.assertIn("   this.stats.score += 10;\n", out)
        self.assertIn("   res = obj.mgr.apply(a + b, 1);\n", out)
        self.assertIn("   (getMgr()).reset();\n", out)
        self.assertNotIn("_temp_", out)

    def test_guards_and_disabled_flag(self) -> None:
        wrong_receiver_temp = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   _temp_2.go(_temp_1);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_call_spill_temps(wrong_receiver_temp), wrong_receiver_temp)

        nested_temp_ref = (
            "function f():void {\n"
            "   var _temp_1:* = obj;\n"
            "   var _temp_2:* = _temp_1.x;\n"
            "   _temp_1.go(_temp_2);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_call_spill_temps(nested_temp_ref), nested_temp_ref)

        reused_compound = (
            "function f():void {\n"
            "   var _temp_1:* = a.b;\n"
            "   _temp_1.x += 1;\n"
            "   use(_temp_1);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_call_spill_temps(reused_compound), reused_compound)

        reused_call_temp = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   _temp_1.go();\n"
            "   use(_temp_1);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_call_spill_temps(reused_call_temp), reused_call_temp)

        args_mismatch = (
            "function f():void {\n"
            "   var _temp_1:* = a;\n"
            "   var _temp_2:* = b;\n"
            "   _temp_1.go(other, _temp_2);\n"
            "}\n"
        )
        self.assertEqual(declarations.inline_call_spill_temps(args_mismatch), args_mismatch)

        proto = "interface I { function f():void; }\n"
        self.assertEqual(declarations.inline_call_spill_temps(proto), proto)

        with mock.patch.object(declarations, "INLINE_CALL_SPILL_TEMPS", False):
            self.assertEqual(declarations.inline_call_spill_temps(args_mismatch), args_mismatch)


class TestSinkChainTempLocals(unittest.TestCase):
    def test_sinks_number_chain_temp_same_block_and_inner_statement_block(self) -> None:
        src = (
            "function calc():void {\n"
            "   var _loc1_:int = 0;\n"
            "   var _loc2_:Number = NaN;\n"
            "   var _loc3_:int = 0;\n"
            "   var _loc4_:String = null;\n"
            "   _loc1_ = 1;\n"
            "   this.a.x = this.b.y = 2;\n"
            "   _loc3_ = _loc1_ + 1;\n"
            "   if (_loc3_ > 0)\n"
            "   {\n"
            '      _loc4_ = "ok";\n'
            "      trace(_loc4_);\n"
            "   }\n"
            "}\n"
        )
        out = declarations.sink_chain_temp_locals(src)
        self.assertNotIn("var _loc2_:Number", out)
        # _loc3_ sunk immediately after chain assignment
        self.assertIn("   this.a.x = this.b.y = 2;\n   var _loc3_:int = 0;\n   _loc3_ = _loc1_ + 1;", out)
        # _loc4_ sunk inside the if block
        self.assertIn('   {\n      var _loc4_:String = null;\n      _loc4_ = "ok";', out)

    def test_sinks_static_increment_uint_temp_into_try_else_blocks(self) -> None:
        src = (
            "function inc():void {\n"
            "   var _loc1_:uint = 0;\n"
            "   var _loc2_:int = 0;\n"
            "   var _loc3_:int = 0;\n"
            "   foo(++ClassA.counter);\n"
            "   try\n"
            "   {\n"
            "      _loc2_ = 1;\n"
            "   }\n"
            "   catch(e:Error)\n"
            "   {\n"
            "      _loc3_ = 2;\n"
            "   }\n"
            "}\n"
        )
        out = declarations.sink_chain_temp_locals(src)
        self.assertNotIn("var _loc1_:uint", out)
        self.assertIn("   try\n   {\n      var _loc2_:int = 0;\n      _loc2_ = 1;", out)
        self.assertIn("   catch(e:Error)\n   {\n      var _loc3_:int = 0;\n      _loc3_ = 2;", out)

    def test_rejects_invalid_shapes_and_preserves_body(self) -> None:
        # Non-_loc leading var
        non_loc = (
            "function f():void {\n"
            "   var x:int = 0;\n"
            "   var _loc2_:Number = NaN;\n"
            "   this.a.x = this.b.y = 1;\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(non_loc), non_loc)

        # Two unused temp locals -> ambiguous, must not sink
        two_temps = (
            "function f():void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:Number = NaN;\n"
            "   this.a.x = this.b.y = 1;\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(two_temps), two_temps)

        # Higher reg referenced before chain assignment -> cannot sink
        early_ref = (
            "function f():void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:int = 0;\n"
            "   _loc2_ = 5;\n"
            "   this.a.x = this.b.y = 1;\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(early_ref), early_ref)

        # Out-of-order sinking positions (higher reg used in earlier block than lower reg)
        out_of_order = (
            "function f():void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:int = 0;\n"
            "   var _loc3_:int = 0;\n"
            "   this.a.x = this.b.y = 1;\n"
            "   if (a)\n"
            "   {\n"
            "      _loc3_ = 1;\n"
            "   }\n"
            "   if (b)\n"
            "   {\n"
            "      _loc2_ = 2;\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(out_of_order), out_of_order)

        # Block with code on opening brace line -> rejected
        inline_brace = (
            "function f():void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:int = 0;\n"
            "   this.a.x = this.b.y = 1;\n"
            "   if (a) { _loc2_ = 1;\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(inline_brace), inline_brace)

        # Body-level var _locN_ ordering mismatch with temp reg
        body_var_mismatch = (
            "function f():void {\n"
            "   var _loc2_:Number = NaN;\n"
            "   this.a.x = this.b.y = 1;\n"
            "   var _loc1_:int = 3;\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(body_var_mismatch), body_var_mismatch)

        # Non-statement enclosing block around chain
        non_stmt_block = (
            "function f():void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:int = 0;\n"
            "   switch (x) {\n"
            "      this.a.x = this.b.y = 1;\n"
            "      _loc2_ = 3;\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_chain_temp_locals(non_stmt_block), non_stmt_block)

        # Interface declaration & nested function
        proto = "interface I { function f():void; }\n"
        self.assertEqual(declarations.sink_chain_temp_locals(proto), proto)


class TestSinkHoistedLocals(unittest.TestCase):
    def test_sinks_ref_primitive_and_catch_locals(self) -> None:
        src = (
            "class Demo {\n"
            "   function run(cond:Boolean):void {\n"
            "      var _loc1_:* = null as Foo;\n"
            "      var _loc2_:* = null as Error;\n"
            "      var _loc3_:int = 0;\n"
            "      var other:int = 1;\n"
            "      if (cond)\n"
            "      {\n"
            "         _loc1_ = makeFoo();\n"
            "         use(_loc1_);\n"
            "      }\n"
            "      try\n"
            "      {\n"
            "         _loc3_ = 5;\n"
            "         use(_loc3_);\n"
            "      }\n"
            "      catch(_loc_e1_:Error)\n"
            "      {\n"
            "         _loc2_ = _loc_e1_;\n"
            "         log(_loc2_);\n"
            "      }\n"
            "   }\n"
            "}\n"
        )
        out = declarations.sink_hoisted_locals(src)
        self.assertNotIn("var _loc1_:* = null as Foo;", out)
        self.assertIn("         var _loc1_:Foo;\n         _loc1_ = makeFoo();", out)
        self.assertNotIn("var _loc2_:* = null as Error;", out)
        self.assertIn("catch(_loc2_:Error)", out)
        self.assertNotIn("_loc2_ = _loc_e1_;", out)
        self.assertNotIn("var _loc3_:int = 0;", out)
        self.assertIn("         var _loc3_:int;\n         _loc3_ = 5;", out)

    def test_sinks_common_block_and_respects_defaults_and_skips(self) -> None:
        # _loc29_ in class_274.method_7616 is in SINK_HOISTED_DEFAULTS -> falls back to
        # _common_block_declaration (since first assign is in inner if(b) and later use is in outer if(a))
        # and keeps `= 0` default initializer.
        src_default = (
            "class class_274 {\n"
            "   function method_7616(a:Boolean, b:Boolean):void {\n"
            "      var _loc29_:int = 0;\n"
            "      if (a)\n"
            "      {\n"
            "         if (b)\n"
            "         {\n"
            "            _loc29_ = 1;\n"
            "         }\n"
            "         use(_loc29_);\n"
            "      }\n"
            "   }\n"
            "}\n"
        )
        out_default = declarations.sink_hoisted_locals(src_default)
        self.assertNotIn("      var _loc29_:int = 0;\n      if (a)", out_default)
        self.assertIn("         var _loc29_:int = 0;\n         if (b)", out_default)

        # Skipped local in hoisting.SINK_HOISTED_SKIPS aborts sinking for ref local (returns original body)
        src_skip = (
            "class GameCore {\n"
            "   function method_7719(c:Boolean):void {\n"
            "      var _loc14_:* = null as Foo;\n"
            "      if (c)\n"
            "      {\n"
            "         _loc14_ = getFoo();\n"
            "      }\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_hoisted_locals(src_skip), src_skip)

    def test_guards_catch_mismatch_switch_self_ref_and_nested_fn(self) -> None:
        # Unused primitive local is simply kept (continues), unused ref local aborts
        unused_prim = (
            "function f(c:Boolean):void {\n"
            "   var _loc1_:Number = NaN;\n"
            "   var _loc2_:Boolean = false;\n"
            "   if (c)\n"
            "   {\n"
            "      _loc2_ = true;\n"
            "   }\n"
            "}\n"
        )
        out = declarations.sink_hoisted_locals(unused_prim)
        self.assertIn("var _loc1_:Number = NaN;", out)
        self.assertIn("      var _loc2_:Boolean;\n      _loc2_ = true;", out)

        # Self-referencing assignment cannot sink
        self_ref = (
            "function f(c:Boolean):void {\n"
            "   var _loc1_:* = null as Foo;\n"
            "   if (c)\n"
            "   {\n"
            "      _loc1_ = wrap(_loc1_);\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_hoisted_locals(self_ref), self_ref)

        # Catch type mismatch -> catch header is NOT rewritten to catch(_loc1_:Error);
        # falls back to sinking var declaration inside catch body via _common_block_declaration
        catch_mismatch = (
            "function f():void {\n"
            "   var _loc1_:* = null as CustomErr;\n"
            "   try {} catch(_loc_e1_:Error)\n"
            "   {\n"
            "      _loc1_ = _loc_e1_;\n"
            "   }\n"
            "}\n"
        )
        out_mismatch = declarations.sink_hoisted_locals(catch_mismatch)
        self.assertIn("catch(_loc_e1_:Error)", out_mismatch)
        self.assertIn("      var _loc1_:CustomErr;\n      _loc1_ = _loc_e1_;", out_mismatch)

        # Unused ref local aborts sinking and leaves body unchanged
        unused_ref = (
            "function f():void {\n"
            "   var _loc1_:* = null as Foo;\n"
            "   doWork();\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_hoisted_locals(unused_ref), unused_ref)

        # Nested function & interface method skipped
        nested = (
            "interface I { function proto():void; }\n"
            "function f():void {\n"
            "   var _loc1_:int = 0;\n"
            "   var g = function():void {};\n"
            "   if (true) { _loc1_ = 1; }\n"
            "}\n"
        )
        self.assertEqual(declarations.sink_hoisted_locals(nested), nested)


class TestTypeAndVectorConversions(unittest.TestCase):
    def test_promote_pseudo_typed_null_as_locals(self) -> None:
        src = (
            "class class_637 {\n"
            "   function method_6511():void {\n"
            "      var _loc1_:* = null as StringMap;\n"
            "      var _loc2_:* = null as ds.IntMap;\n"
            "      var _loc3_:* = null as Vector.<String>;\n"
            "      var _loc4_:* = null as Foo;\n"
            "      var _loc5_:* = null as haxe.ds.IntMap;\n"
            "   }\n"
            "   function unclosed(\n"
            "   function noBrace():void;\n"
            "}\n"
        )
        out = declarations.promote_pseudo_typed_null_as_locals(src)
        self.assertIn("var _loc1_:StringMap = null;", out)
        self.assertIn("var _loc2_:ds.IntMap = null;", out)
        self.assertIn("var _loc3_:Vector<String> = null;", out)
        self.assertIn("var _loc4_:* = null as Foo;", out)
        # Regex supports at most one package segment (`pkg.Type`)
        self.assertIn("var _loc5_:* = null as haxe.ds.IntMap;", out)

    def test_convert_types_and_vector_syntax(self) -> None:
        src = (
            "class Demo {\n"
            "   var a:*;\n"
            "   var b:Vector.<Vector.<int>>;\n"
            "   var c:Array;\n"
            "   var d:StringMap;\n"
            "   var e:StringMap<Int>;\n"
            "   function f(x:Number, y:Boolean, z:uint):void {\n"
            '      var s:String = "Boolean Array *";\n'
            "      if (x == Array || Array != y) {\n"
            "         var m = asType(x, IMap);\n"
            "         var flags = Array.NUMERIC;\n"
            "      }\n"
            "   }\n"
            "}\n"
        )
        out = declarations.convert_types(src)
        self.assertIn("var a:Dynamic;", out)
        self.assertIn("var b:Vector<Vector<Int>>;", out)
        self.assertIn("var c:Array<Dynamic>;", out)
        self.assertIn("var d:StringMap<Dynamic>;", out)
        self.assertIn("var e:StringMap<Int>;", out)
        self.assertIn("function f(x:Float, y:Bool, z:UInt):Void", out)
        self.assertIn('"Boolean Array *"', out)
        self.assertIn("if (x == Array || Array != y)", out)
        self.assertIn(r'asType(x, \"IMap\")', out)
        self.assertIn(f"{state.AS3_HELPER}.ARRAY_NUMERIC", out)

    def test_convert_type_text_and_unterminated_generics(self) -> None:
        self.assertEqual(declarations.convert_type_text("*"), "Dynamic")
        self.assertEqual(declarations.convert_type_text("Vector.<uint>"), "Vector<UInt>")
        self.assertEqual(declarations.convert_vector_type_syntax("Vector.<int"), "Vector.<int")
        self.assertEqual(declarations.find_generic_type_end("int>", 0), 3)
        self.assertEqual(declarations.find_generic_type_end("int", 0), -1)

    def test_vector_casts_and_dynamic_new(self) -> None:
        self.assertEqual(declarations.vector_casts("Vector<String>(arr)"), "Vector.ofArray(arr)")
        self.assertEqual(declarations.vector_casts("Vector<UInt>(arr)"), "Vector.ofArray((arr : Array<UInt>))")
        self.assertEqual(
            declarations.vector_casts("Vector<Float>(Vector<Int>(arr))"),
            "Vector.ofArray((Vector.ofArray(arr) : Array<Float>))",
        )
        self.assertEqual(declarations.vector_casts("new Vector<Int>(10)"), "new Vector<Int>(10)")
        self.assertEqual(declarations.vector_casts("var x:Vector<Int>;"), "var x:Vector<Int>;")
        self.assertEqual(declarations.vector_casts("Vector<Int"), "Vector<Int")

        self.assertEqual(
            declarations.convert_dynamic_new("new cls(); new class_12(); new MyClass();"),
            f"{state.AS3_HELPER}.newInstance(cls); new class_12(); new MyClass();",
        )


class TestMemberSyntaxAndGettersSetters(unittest.TestCase):
    def test_convert_member_syntax_class_and_interface(self) -> None:
        src = (
            "public dynamic final class Widget {\n"
            "   protected const MAX:Int = 10;\n"
            "   internal var count:Int = 0;\n"
            "   public final function Widget() {\n"
            "      super();\n"
            "      for (var k:String in map) {}\n"
            "      for (var dk:Object in dict) {}\n"
            "      if (a === b && c !== d) {}\n"
            "      var v = new Vector<Int>(3);\n"
            "      var c2 = Vector<String>(arr);\n"
            "      var inst = new factory();\n"
            "   }\n"
            "   final public function foo (... args) : Void {}\n"
            "   public function get val() : Int { return count; }\n"
            "   public function set val(v:Int) : Void { count = v; }\n"
            "   public function get readOnly() : Int { return 1; }\n"
            "   override public function get inherited() : Int { return 2; }\n"
            "}\n"
        )
        out = declarations.convert_member_syntax(src, "Widget", class_extends=False)
        self.assertIn("class Widget {", out)
        self.assertNotIn("public dynamic final class", out)
        self.assertIn("public final MAX:Int = 10;", out)
        self.assertIn("public var count:Int = 0;", out)
        self.assertIn("public function new()", out)
        self.assertNotIn("super();", out)
        self.assertIn("for (k in map)", out)
        self.assertIn(f"for (dk{state.FOR_IN_DYNAMIC_KEY_MARK} in dict)", out)
        self.assertIn("if (a == b && c != d)", out)
        self.assertIn("new Vector<Int>(3)", out)
        self.assertIn("Vector.ofArray(arr)", out)
        self.assertIn(f"{state.AS3_HELPER}.newInstance(factory)", out)
        self.assertIn("public function foo(...args:Dynamic):Void", out)
        self.assertIn("public var val(get, set):Int;", out)
        self.assertIn("public function get_val():Int", out)
        self.assertIn("public function set_val(v:Int):Void", out)
        self.assertIn("public var readOnly(get, never):Int;", out)
        # Override getter must NOT emit a duplicate property declaration
        self.assertNotIn("var inherited(", out)

        # When class_extends=True, super(); must be preserved
        out_ext = declarations.convert_member_syntax(src, "Widget", class_extends=True)
        self.assertIn("super();", out_ext)

    def test_interface_getter_properties_and_setter_returns(self) -> None:
        iface = "public interface IFoo {\n   function get size():Int;\n}\n"
        out_iface = declarations.convert_member_syntax(iface, "IFoo")
        self.assertIn("   var size(get, never):Int;\n   function get_size():Int;", out_iface)

        setters = (
            "class Box {\n"
            "   public function set_a(v:Int):Void {\n"
            "      _a = v;\n"
            "   }\n"
            "   public function set_b(val:String):Void {\n"
            "      if (val == null) return;\n"
            "      _b = val;\n"
            "      return;\n"
            "   }\n"
            "   public function set_broken(x:Int):Void {\n"
        )
        out_set = declarations.convert_property_setter_returns(setters)
        self.assertIn("public function set_a(v:Int):Int {", out_set)
        self.assertIn("      return v;\n   }", out_set)
        self.assertIn("public function set_b(val:String):String {", out_set)
        self.assertIn("if (val == null) return val;", out_set)
        self.assertIn("_b = val;\n      return val;\n   }", out_set)
        # Unclosed brace left intact
        self.assertIn("public function set_broken(x:Int):Void {", out_set)


class TestDeclarationsCleanupPasses(unittest.TestCase):
    def test_remove_self_assignments(self) -> None:
        src = (
            "   _loc1_ = _loc1_;\n"
            "   param2 = param2;\n"
            "   this.x = this.x;\n"
            "   a = b;\n"
        )
        out = declarations.remove_self_assignments(src)
        self.assertIn("   _loc1_ = cast _loc1_;\n", out)
        self.assertIn("   param2 = cast param2;\n", out)
        self.assertNotIn("this.x = this.x;", out)
        self.assertIn("a = b;\n", out)

        with mock.patch.object(declarations, "SELF_ASSIGNMENT_CASTS", False):
            out_no_cast = declarations.remove_self_assignments(
                "   _loc1_ = _loc1_;\n   keep1 = 1;\n   param2 = param2;\n   keep2 = 2;\n"
            )
            self.assertNotIn("_loc1_", out_no_cast)
            self.assertNotIn("param2", out_no_cast)
            self.assertIn("keep1 = 1;", out_no_cast)
            self.assertIn("keep2 = 2;", out_no_cast)

    def test_coerce_float_math_int_initializers(self) -> None:
        src = (
            "var a:Int = Math.abs(x - y);\n"
            "var b:UInt = Math.pow(2, n);\n"
            "var c:Int = Math.sqrt(z);\n"
            "var d:Int = Math.abs(x) + 1;\n"
            "var e:Int = Math.abs(unclosed;\n"
        )
        out = declarations.coerce_float_math_int_initializers(src)
        self.assertIn(f"var a:Int = {state.AS3_HELPER}.toInt(Math.abs(x - y));", out)
        self.assertIn(f"var b:UInt = {state.AS3_HELPER}.toUInt(Math.pow(2, n));", out)
        self.assertIn(f"var c:Int = {state.AS3_HELPER}.toInt(Math.sqrt(z));", out)
        self.assertIn("var d:Int = Math.abs(x) + 1;", out)
        self.assertIn("var e:Int = Math.abs(unclosed;", out)

    def test_convert_nonconstant_parameter_defaults(self) -> None:
        src = (
            "class C {\n"
            f"   function f<T>(a:Float = Math.NaN, b:UInt = {state.AS3_HELPER}.MAX_VALUE, c:Int = Foo.LIMIT, d:Int = 5):Void {{\n"
            "      body();\n"
            "   }\n"
            "   function proto(a:Float = Math.NaN):Void;\n"
            "   function plain(x:Int = 1):Void {}\n"
            "}\n"
        )
        out = declarations.convert_nonconstant_parameter_defaults(src)
        self.assertIn("function f<T>(?a:Float, ?b:UInt, ?c:Int, d:Int = 5):Void {", out)
        self.assertIn("      if (a == null) a = Math.NaN;", out)
        self.assertIn(f"      if (b == null) b = {state.AS3_HELPER}.MAX_VALUE;", out)
        self.assertIn("      if (c == null) c = Foo.LIMIT;", out)
        self.assertIn("function proto(a:Float = Math.NaN):Void;", out)
        self.assertIn("function plain(x:Int = 1):Void {}", out)

    def test_initialize_reference_locals(self) -> None:
        src = (
            "   var a:Foo;\n"
            "   var b:Int;\n"
            "   var c:display.Sprite;\n"
            "   var c2:flash.display.Sprite;\n"
            "   var d:Vector<Int>;\n"
            "   var e:Bar;\n"
            "   e = new Bar();\n"
        )
        with mock.patch.object(state, "SINK_HOISTED_LOCALS", False):
            out = declarations.initialize_reference_locals(src)
            self.assertIn("   var a:Foo = null;", out)
            self.assertIn("   var b:Int;", out)
            self.assertIn("   var c:display.Sprite = null;", out)
            # Multi-dot package paths are not matched by the single-dot regex
            self.assertIn("   var c2:flash.display.Sprite;", out)
            self.assertIn("   var d:Vector<Int> = null;", out)
            self.assertIn("   var e:Bar = null;", out)

        with mock.patch.object(state, "SINK_HOISTED_LOCALS", True):
            out_sink = declarations.initialize_reference_locals(src)
            self.assertIn("   var a:Foo = null;", out_sink)
            # Immediately assigned on next line -> skipped when SINK_HOISTED_LOCALS is True
            self.assertIn("   var e:Bar;\n   e = new Bar();", out_sink)

    def test_normalize_reserved_identifiers(self) -> None:
        src = (
            "class Net {\n"
            "   public final MAX:Int = 1;\n"
            "   function connect(inline:Int, port:Int):Void {\n"
            "      var final:Int = inline;\n"
            "      var obj = {\"final\": 1};\n"
            "      var x = this.inline + port.runtime.As3.toInt(port) + PrivateServer.port;\n"
            "      try {} catch (enum:Error) { use(enum); }\n"
            "   }\n"
            "}\n"
        )
        out = declarations.normalize_reserved_identifiers(src)
        self.assertIn("public final MAX:Int = 1;", out)
        self.assertIn("function connect(inline_:Int, port_:Int):Void", out)
        self.assertIn("var final_:Int = inline_;", out)
        self.assertIn('{"final_": 1}', out)
        self.assertIn("this.inline + port.runtime.As3.toInt(port_) + PrivateServer.port_", out)
        self.assertIn("catch (enum_:Error) { use(enum_); }", out)

    def test_split_multi_var_declarations(self) -> None:
        src = (
            "   public static var a:Int = fn(1, 2), b = 3, c:Float = 4.5;\n"
            "   var single:Int = 1;\n"
            "   var onlyCommaInCall:Int = fn(1, 2);\n"
            "   var untyped = 1, other = 2;\n"
            "   var noInit:Int, second:Int = 2;\n"
        )
        out = declarations.split_multi_var_declarations(src)
        self.assertIn("   public static var a:Int = fn(1, 2);\n", out)
        self.assertIn("   public static var b:Int = 3;\n", out)
        self.assertIn("   public static var c:Float = 4.5;\n", out)
        self.assertIn("   var single:Int = 1;\n", out)
        self.assertIn("   var onlyCommaInCall:Int = fn(1, 2);\n", out)
        self.assertIn("   var untyped = 1, other = 2;\n", out)
        self.assertIn("   var noInit:Int, second:Int = 2;\n", out)


class TestLoopConversions(unittest.TestCase):
    def test_convert_for_each_loops_typed_untyped_hoisted_and_edge_cases(self) -> None:
        src = (
            "class Loops {\n"
            "   function run():Void {\n"
            "      for each (var item:Enemy in getList(a, b)) {\n"
            "         item.hit();\n"
            "      }\n"
            "      for each (var dyn:Object in bag) {\n"
            "         use(dyn);\n"
            "      }\n"
            "      for each (var h:* in items) {\n"
            "         check(h);\n"
            "      }\n"
            "      after(h);\n"
            "      for each (var single in flat)\n"
            "         step(single);\n"
            "      for each (badheader) {}\n"
            "   }\n"
            "   function nextFn():Void { use(item); }\n"
            "}\n"
        )
        out = declarations.convert_for_each_loops(src)
        self.assertIn(
            f"for (item in ({state.AS3_HELPER}.values(getList(a, b)) : Iterator<Enemy>))",
            out,
        )
        self.assertIn(
            f"for (__each_dyn in {state.AS3_HELPER}.values(bag)) {{\n         var dyn:Dynamic = __each_dyn;",
            out,
        )
        self.assertIn(
            f"var h:Dynamic;\n      for (__each_h in {state.AS3_HELPER}.values(items)) {{\n         h = __each_h;",
            out,
        )
        self.assertIn(f"for (single in {state.AS3_HELPER}.values(flat))", out)
        self.assertIn("for each (badheader) {}", out)

        # parse_for_each_header direct edge cases
        self.assertIsNone(declarations.parse_for_each_header("var x in "))
        self.assertIsNone(declarations.parse_for_each_header("123 in items"))
        self.assertEqual(declarations.parse_for_each_header("var x:Foo in arr"), ("x", "arr"))
        # Unclosed paren in for each
        self.assertEqual(declarations.convert_for_each_loops("for each (var x in y"), "for each (var x in y")

    def test_convert_c_style_for_loops_continues_nested_and_reused_var(self) -> None:
        src = (
            "function f():Void {\n"
            "   for (var i:Int = 0; i < 10; i++) {\n"
            "      if (skip) {\n"
            "         continue;\n"
            "      }\n"
            "      while (inner) {\n"
            "         continue;\n"
            "      }\n"
            "      for (var j:Int = 0; j < 2; j++) {\n"
            "         work(i, j);\n"
            "      }\n"
            "   }\n"
            "   for (i = 0; i < 5; i++) {\n"
            "      more(i);\n"
            "   }\n"
            "   for (k in items) {}\n"
            "   for (var x:Int = 0; x < 1; x++) single();\n"
            "}\n"
        )
        out = declarations.convert_c_style_for_loops(src)
        # First loop var hoisted because reused in second for (i = 0; ...)
        self.assertIn("   var i:Int;\n{\n      i = 0;\n      while(i < 10)", out)
        # Outer continue gets i++ inserted
        self.assertIn("i++;\n         continue;", out)
        # Inner while's continue must NOT get i++ inserted
        self.assertIn("while (inner) {\n         continue;\n      }", out)
        # Second loop without `var` declares `var i:Dynamic;`
        self.assertIn("      var i:Dynamic;\n      i = 0;\n      while(i < 5)", out)
        # Haxe for-in and braceless C-for left alone
        self.assertIn("for (k in items) {}", out)
        self.assertIn("for (var x:Int = 0; x < 1; x++) single();", out)


class TestMiscDeclarationHelpers(unittest.TestCase):
    def test_restore_literal_comparisons(self) -> None:
        h = state.AS3_HELPER
        src = (
            f'if (a == {h}.toBool("yes") && b != {h}.toBool(\'no\') && c <= {h}.toBool(obj.flag)) {{}}\n'
            f"if (!{h}.logicalOr({h}.hasKey(m1, k1), !({h}.hasKey(m2), k2))) {{}}\n"
        )
        out = declarations.restore_literal_comparisons(src)
        self.assertIn('if (a == "yes" && b != \'no\' && c <= obj.flag)', out)
        self.assertIn(f"if (!({h}.hasKey(m1, k1)) || !({h}.hasKey(m2, k2)))", out)

    def test_restore_audited_function_vector_types(self) -> None:
        # Multi-field class sharing the same Initialize method
        src = (
            "class class_697 {\n"
            "   var var_11827:Vector.<Function>;\n"
            "   var var_7499:Vector.<Function>;\n"
            "   function Initialize():void {\n"
            "      var_11827 = new Vector.<Function>();\n"
            "      var_7499 = new Vector.<Function>();\n"
            "   }\n"
            "}\n"
        )
        out = declarations.restore_audited_function_vector_types(src)
        self.assertIn("var var_11827:Vector.<AS3Function>;", out)
        self.assertIn("var var_7499:Vector.<AS3Function>;", out)
        self.assertIn("var_11827 = new Vector.<AS3Function>();", out)
        self.assertIn("var_7499 = new Vector.<AS3Function>();", out)

        # Unknown class or missing method or mismatched count -> unchanged
        self.assertEqual(declarations.restore_audited_function_vector_types("class Other {}"), "class Other {}")
        missing_method = "class ArchiveLoader { var var_14576:Vector.<Function>; }"
        self.assertEqual(declarations.restore_audited_function_vector_types(missing_method), missing_method)
        missing_assign = "class ArchiveLoader { var var_14576:Vector.<Function>; function method_6703() {} }"
        self.assertEqual(declarations.restore_audited_function_vector_types(missing_assign), missing_assign)

    def test_recover_boot_document_init_happy_and_errors(self) -> None:
        src = (
            "class BootDocument extends MovieClip {\n"
            "   override public function init()\n"
            "   {\n"
            '      throw new Error("BH_SPLICE BootDocument.init");\n'
            "      // header comment\n"
            "      // var _loc1_:int = 0;\n"
            "      // non-var line ignored before init\n"
            "      // if(!Alpha.init__)\n"
            "      // {\n"
            "      //    §§push(Alpha);\n"
            "      //    §§pop().ready = true;\n"
            "      // }\n"
            "      // GameApp.main();\n"
            "   }\n"
            "}\n"
        )
        out = declarations.recover_boot_document_init(src)
        self.assertIn("public static function staticInit() : void", out)
        self.assertIn("var _loc1_:int = 0;", out)
        self.assertIn('port.runtime.FlashBoot.initStage = "Alpha";', out)
        self.assertIn("Alpha.ready = true;", out)
        self.assertNotIn("GameApp.main();", out)
        self.assertNotIn("BH_SPLICE", out)

        # Non-BootDocument unchanged
        self.assertEqual(declarations.recover_boot_document_init("class Other {}"), "class Other {}")

        # Error cases: nested push, pop without push, unexpected pseudo-op, unbalanced push
        def make_boot(inner: str) -> str:
            return (
                "class BootDocument {\n"
                "   override public function init() {\n"
                '      throw new Error("BH_SPLICE BootDocument.init");\n'
                "      // skip\n"
                "      // if(!A.init__)\n"
                "      // {\n"
                f"{inner}"
                "      // }\n"
                "   }\n"
                "}\n"
            )

        with self.assertRaisesRegex(ValueError, "nested §§push"):
            declarations.recover_boot_document_init(make_boot("      // §§push(A);\n      // §§push(B);\n"))
        with self.assertRaisesRegex(ValueError, "§§pop without §§push"):
            declarations.recover_boot_document_init(make_boot("      // §§pop().x = 1;\n"))
        with self.assertRaisesRegex(ValueError, "unexpected pseudo-op"):
            declarations.recover_boot_document_init(make_boot("      // §§dup();\n"))
        with self.assertRaisesRegex(ValueError, "unbalanced §§push"):
            declarations.recover_boot_document_init(make_boot("      // §§push(A);\n"))

    def test_apply_recovered_methods_with_tempdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec_dir = Path(tmp)
            (rec_dir / "Foo.bar.as").write_text("   public function bar():void {\n      return 42;\n   }\n", encoding="utf-8")
            src = (
                "class Foo {\n"
                "   public function bar():void {\n"
                '      throw new Error("BH_SPLICE pkg.Foo.bar");\n'
                "   }\n"
                "   public function missing():void {\n"
                '      throw new Error("BH_SPLICE Foo.missing");\n'
                "   }\n"
                "}\n"
            )
            out = declarations.apply_recovered_methods(src, directory=rec_dir)
            self.assertIn("return 42;", out)
            self.assertNotIn("BH_SPLICE pkg.Foo.bar", out)
            self.assertIn("BH_SPLICE Foo.missing", out)

            broken = 'class Foo { function bar() { } throw new Error("BH_SPLICE Foo.bar"); }'
            with self.assertRaisesRegex(ValueError, "stub method not found"):
                declarations.apply_recovered_methods(broken, directory=rec_dir)

    def test_convert_dynamic_clip_fields(self) -> None:
        # Fast path when MovieClip not mentioned
        self.assertEqual(declarations.convert_dynamic_clip_fields("class A { var x:Int; }"), "class A { var x:Int; }")

        fake_api = {"x", "y", "gotoAndStop", "toString"}
        src = (
            "class Hud {\n"
            "   public function init(mc:MovieClip, raw:flash.display.MovieClip):Void {\n"
            "      mc.gotoAndStop(1);\n"
            "      mc.titleText = \"Hi\";\n"
            "      raw.x = 5;\n"
            "      raw.customSlot = 9;\n"
            '      var note = "mc.customSlot";\n'
            "   }\n"
            "   public function other(mc:Sprite):Void {\n"
            "      mc.customSlot = 1;\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(declarations, "movieclip_api", return_value=fake_api):
            out = declarations.convert_dynamic_clip_fields(src)
        self.assertIn("mc.gotoAndStop(1);", out)
        self.assertIn(f'{state.AS3_HELPER}.dyn(mc).titleText = "Hi";', out)
        self.assertIn("raw.x = 5;", out)
        self.assertIn(f"{state.AS3_HELPER}.dyn(raw).customSlot = 9;", out)
        # String literal preserved
        self.assertIn('"mc.customSlot"', out)
        # In other(), mc is Sprite, not MovieClip -> untouched
        self.assertIn("public function other(mc:Sprite):Void {\n      mc.customSlot = 1;", out)


# ---------------------------------------------------------------------------
# audited_rewrites.py tests
# ---------------------------------------------------------------------------


class TestMinedAndAuditedReferenceLocals(unittest.TestCase):
    def test_mined_reference_matches(self) -> None:
        self.assertFalse(audited_rewrites.mined_reference_matches(None, "Sprite"))
        self.assertTrue(audited_rewrites.mined_reference_matches("Sprite", "Sprite"))
        self.assertTrue(audited_rewrites.mined_reference_matches("flash.display.Sprite", "Sprite"))
        self.assertFalse(audited_rewrites.mined_reference_matches("flash.display.Sprite", "flash.display.MovieClip"))
        with mock.patch.object(audited_rewrites, "MINED_QUALIFIED_REFERENCE_LOCALS", False):
            self.assertFalse(audited_rewrites.mined_reference_matches("flash.display.Sprite", "Sprite"))

    def test_promote_mined_pseudo_typed_reference_locals(self) -> None:
        fake_table = {
            "references": {
                "Demo/run": {
                    "1": "flash.display.Sprite",
                    "2": "Object",
                    "3": "Object",
                    "4": "Object",
                },
                "class_104/method_4034": {
                    "9": "Sprite",
                },
            }
        }
        src = (
            "class Demo {\n"
            "   function proto():void;\n"
            "   function run():void {\n"
            "      var _loc1_:* = null as Sprite;\n"
            "      var _loc2_:* = null as Object;\n"
            "      var _loc3_:* = null as Object;\n"
            f"      var _loc4_:Object{state.HOISTED_MARK};\n"
            "      var _loc5_:DisplayObject = null;\n"
            "      _loc1_ = _loc5_;\n"
            "      _loc3_.prop = 1;\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            out = audited_rewrites.promote_mined_pseudo_typed_reference_locals(src)
        self.assertIn("var _loc1_:Sprite = null;", out)
        # Downcast inserted because _loc5_ is DisplayObject != Sprite
        self.assertIn("_loc1_ = cast _loc5_;", out)
        # _loc2_ has no member access -> promoted to As3Object
        self.assertIn(f"var _loc2_:{state.AS3_HELPER}.As3Object = null;", out)
        # _loc3_ has member access (_loc3_.prop) -> NOT promoted
        self.assertIn("var _loc3_:* = null as Object;", out)
        # Hoisted _loc4_ has no member access -> promoted to As3Object/*hoisted*/
        self.assertIn(f"var _loc4_:{state.AS3_HELPER}.As3Object{state.HOISTED_MARK};", out)

        # Skipped entry in MINED_PSEUDO_TYPED_SKIPS is preserved
        skipped = (
            "class class_104 {\n"
            "   function method_4034():void {\n"
            "      var _loc9_:* = null as Sprite;\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            self.assertEqual(audited_rewrites.promote_mined_pseudo_typed_reference_locals(skipped), skipped)

        with mock.patch.object(audited_rewrites, "MINED_PSEUDO_TYPED_REFERENCE_LOCALS", False):
            with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
                self.assertEqual(audited_rewrites.promote_mined_pseudo_typed_reference_locals(src), src)

    def test_restore_audited_pseudo_typed_reference_locals(self) -> None:
        src = (
            "class CompanionType {\n"
            "   function method_8827():void {\n"
            "      var _loc6_:* = null as Xml;\n"
            "   }\n"
            "   function broken() {\n"
        )
        out = audited_rewrites.restore_audited_pseudo_typed_reference_locals(src)
        self.assertIn("var _loc6_:Xml = null;", out)
        self.assertIn("function broken() {", out)


class TestAuditedSpecificRestores(unittest.TestCase):
    def test_restore_audited_native_date_construction(self) -> None:
        src = (
            "class class_641 {\n"
            "   function method_6948():UInt {\n"
            "      var _loc2_:Dynamic = new Date();\n"
            "      return 0;\n"
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.restore_audited_native_date_construction(src)
        self.assertIn("var _loc2_:Dynamic = port.runtime.As3.newDate();", out)

        # Guards: wrong class, duplicate new Date(), wrong signature
        self.assertEqual(
            audited_rewrites.restore_audited_native_date_construction(src.replace("class_641", "Other")),
            src.replace("class_641", "Other"),
        )
        dup = src.replace("return 0;", "var x = new Date(); return 0;")
        self.assertEqual(audited_rewrites.restore_audited_native_date_construction(dup), dup)
        wrong_sig = "class class_641 { function other():UInt {} }"
        self.assertEqual(audited_rewrites.restore_audited_native_date_construction(wrong_sig), wrong_sig)

    def test_restore_audited_bombsketball_relational_branch(self) -> None:
        src = (
            "class BombsketballState {\n"
            "   function method_7010():Class<Dynamic> {\n"
            "      if(_loc24_.var_10228.method_113(_loc24_.var_13590) <= 2800) {}\n"
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.restore_audited_bombsketball_relational_branch(src)
        self.assertIn("if(!(_loc24_.var_10228.method_113(_loc24_.var_13590) > 2800))", out)

        self.assertEqual(
            audited_rewrites.restore_audited_bombsketball_relational_branch("class Other {}"),
            "class Other {}",
        )
        dup = src.replace("{}", "{ var x = _loc24_.var_10228.method_113(_loc24_.var_13590); }")
        self.assertEqual(audited_rewrites.restore_audited_bombsketball_relational_branch(dup), dup)

    def test_relational_branches_error_messages_and_audited_needle(self) -> None:
        rel_src = (
            "class class_235 {\n"
            "   function method_7552():Void {\n"
            "      if(var_4583[_loc2_] <= param1) {}\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "if(!(var_4583[_loc2_] > param1))",
            audited_rewrites.restore_audited_relational_branches(rel_src),
        )

        err_src = (
            "class GameCore {\n"
            "   function method_2673(param1:Dynamic):Void {\n"
            "      _loc2_ = param1.message;\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "_loc2_ = (cast param1:flash.errors.Error).message;",
            audited_rewrites.restore_audited_native_error_messages(err_src),
        )

        # Idempotent prefix replacement & audited_needle fallbacks
        table = {("C", "m"): (("foo(x)", "foo(x).bar()", 1),)}
        already = "class C { function m() { foo(x).bar(); } }"
        self.assertEqual(audited_rewrites.apply_audited_method_rewrites(already, table), already)

        # audited_needle: stringArg fallback, drop_string_literal_wrappers fallback, and combined fallback
        sa = state.STRING_ARG_CALL
        self.assertEqual(
            audited_rewrites.audited_needle(f"{sa}(x)", "Std.string(x)", 1),
            f"{sa}(x)",
        )
        self.assertEqual(
            audited_rewrites.audited_needle('"a" + x', 'Std.string("a" + x)', 1),
            '"a" + x',
        )
        self.assertEqual(
            audited_rewrites.audited_needle(f'"a" + {sa}(x)', 'Std.string("a" + Std.string(x))', 1),
            f'"a" + {sa}(x)',
        )

    def test_remove_audited_unused_number_local(self) -> None:
        src = (
            "class class_389 {\n"
            "   function method_8359():void {\n"
            "      var _loc3_:Number = NaN;\n"
            "      doWork();\n"
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.remove_audited_unused_number_local(src)
        self.assertNotIn("var _loc3_:Number = NaN;", out)
        self.assertIn("doWork();", out)

        used = src.replace("doWork();", "doWork(_loc3_);")
        self.assertEqual(audited_rewrites.remove_audited_unused_number_local(used), used)
        self.assertEqual(audited_rewrites.remove_audited_unused_number_local("class Other {}"), "class Other {}")

    def test_restore_known_string_array_literal_comparisons(self) -> None:
        h = state.AS3_HELPER
        src = (
            "class Class_454 {\n"
            '   public static var var_6566:Array<Dynamic> = ["Idle", "Selected", "Emote", "Attack", "Movement"];\n'
            "   public var var_2196:UInt;\n"
            "   function check():Bool {\n"
            f'      return {h}.index(Class_454.var_6566, var_2196) == "Emote";\n'
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.restore_known_string_array_literal_comparisons(src)
        self.assertIn('(cast Class_454.var_6566[var_2196] : String) == "Emote"', out)

        # Missing field decl -> unchanged
        no_key = src.replace("public var var_2196:UInt;", "")
        self.assertEqual(audited_rewrites.restore_known_string_array_literal_comparisons(no_key), no_key)

    def test_restore_audited_expression_semantics_early_and_late(self) -> None:
        early_src = (
            "class SoccerState {\n"
            "   function method_7010():Void {\n"
            "      _loc14_ = _loc19_ <= _loc20_.var_10228.method_113(_loc20_.var_10836) + _loc12_;\n"
            "   }\n"
            "}\n"
        )
        # Early method rewritten when late_only=False, skipped when late_only=True
        out_early = audited_rewrites.restore_audited_expression_semantics(early_src, late_only=False)
        self.assertIn("!(_loc19_ > _loc20_.var_10228.method_113(_loc20_.var_10836) + _loc12_);", out_early)
        self.assertEqual(
            audited_rewrites.restore_audited_expression_semantics(early_src, late_only=True),
            early_src,
        )

        # Late method with uppercase Class_454 prefix normalized to class_454
        late_src = (
            "class Class_454 {\n"
            "   function method_4451():Void {\n"
            "      method_610(var_3041.method_4935(Class_453.ColorType));\n"
            "   }\n"
            "   function broken(\n"
            "   function noBody():Void;\n"
            "   function unclosed():Void {\n"
        )
        out_late = audited_rewrites.restore_audited_expression_semantics(late_src, late_only=True)
        self.assertIn(
            "method_610((cast var_3041.method_4935(Class_453.ColorType) : Class_674));",
            out_late,
        )

    def test_restore_audited_static_string_literals_and_uints(self) -> None:
        h = state.AS3_HELPER
        src = (
            f'   public static var A:String = {h}.coerceString("ok");\n'
            f"   static var B:UInt = {h}.toUInt(42);\n"
            f"   private static var C:UInt = {h}.toUInt(2147483648);\n"
            f"   static var D:UInt = {h}.toUInt(4294967296);\n"
            "   public static var E:UInt = cast 2147483649;\n"
        )
        out = audited_rewrites.restore_audited_static_string_literals(src)
        self.assertIn('   public static var A:String = "ok";\n', out)
        self.assertIn("   static var B:UInt = 42;\n", out)
        self.assertIn("   private static var C:UInt = 0x80000000;\n", out)
        # Out-of-range uint literal stays wrapped
        self.assertIn(f"   static var D:UInt = {h}.toUInt(4294967296);\n", out)
        self.assertIn("   public static var E:UInt = 0x80000001;\n", out)

    def test_remove_children_display_objects_and_math_floor(self) -> None:
        rc_src = (
            "class class_680 {\n"
            "   function new() {\n"
            "      mContainer.removeChildren();\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "(cast mContainer : flash.display.DisplayObjectContainer).removeChildren();",
            audited_rewrites.restore_audited_remove_children_receiver_coercions(rc_src),
        )

        do_src = (
            "class class_511 {\n"
            "   function method_5767():Void {\n"
            "      _loc1_ = owner.main.stage.focus;\n"
            "      method_8418(var_2114.clip,_loc1_);\n"
            "   }\n"
            "}\n"
        )
        out_do = audited_rewrites.restore_audited_display_object_boundaries(do_src)
        self.assertIn("_loc1_ = (cast owner.main.stage.focus : flash.display.DisplayObject);", out_do)
        self.assertIn("method_8418((cast var_2114.clip : flash.display.DisplayObject),_loc1_);", out_do)

        mf_src = (
            "class class_494 {\n"
            "   function method_6480():Void {\n"
            "      var _loc2_:Float = Math.floor(class_727.var_7091);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "var _loc2_:Float = Math.ffloor(class_727.var_7091);",
            audited_rewrites.restore_audited_math_floor_number_initializers(mf_src),
        )

        mf_use = (
            "class class_50 {\n"
            "   function method_2015():Void {\n"
            "      var _loc10_:Float = param1 / 60 - Math.floor(param1 / 60);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "var _loc10_:Float = param1 / 60 - Math.ffloor(param1 / 60);",
            audited_rewrites.restore_audited_math_floor_number_initializers(mf_use),
        )

        # Malformed signatures (unclosed paren, no brace, unclosed brace) handled gracefully
        malformed = "class class_680 { function a(\n function b():Void;\n function c() {\n"
        self.assertEqual(audited_rewrites.restore_audited_remove_children_receiver_coercions(malformed), malformed)
        self.assertEqual(audited_rewrites.restore_audited_display_object_boundaries(malformed), malformed)
        self.assertEqual(audited_rewrites.restore_audited_math_floor_number_initializers(malformed), malformed)
        self.assertEqual(audited_rewrites.restore_audited_typed_array_reads(malformed), malformed)
        self.assertEqual(audited_rewrites.restore_audited_array_boundaries(malformed), malformed)
        self.assertEqual(audited_rewrites.restore_audited_typed_map_reads(malformed), malformed)

        # Already-applied idempotent expression rewrite (replacement starts with needle)
        late_applied = (
            "class class_454 {\n"
            "   function method_4451():Void {\n"
            "      method_610((cast var_3041.method_4935(Class_453.ColorType) : Class_674));\n"
            "   }\n"
            "}\n"
        )
        self.assertEqual(audited_rewrites.restore_audited_expression_semantics(late_applied), late_applied)

    def test_typed_array_reads_array_boundaries_and_typed_map_reads(self) -> None:
        h = state.AS3_HELPER
        arr_src = (
            "class class_317 {\n"
            "   function method_4029():Void {\n"
            f"      var a = {h}.index(_loc2_.mCache, _loc3_);\n"
            f"      var b = {h}.index(other, 0);\n"
            f"      var c = {h}.index(unclosed;\n"
            "   }\n"
            "}\n"
        )
        out_arr = audited_rewrites.restore_audited_typed_array_reads(arr_src)
        self.assertIn("var a = (cast _loc2_.mCache[_loc3_] : class_84);", out_arr)
        self.assertIn(f"var b = {h}.index(other, 0);", out_arr)
        self.assertIn(f"var c = {h}.index(unclosed;", out_arr)

        str_arr_src = (
            "class class_328 {\n"
            "   function method_2194():Void {\n"
            f"      var s = {h}.index(_loc3_, 1);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            f"var s = {h}.coerceString(_loc3_[1]);",
            audited_rewrites.restore_audited_typed_array_reads(str_arr_src),
        )

        # Array boundary reads require exact expected count (2)
        bnd_src = (
            "class GameCore {\n"
            "   function method_8653(param2:Int):Void {\n"
            f"      var a = {h}.index(var_106, param2);\n"
            f"      var b = {h}.index(var_106, param2);\n"
            "   }\n"
            "}\n"
        )
        out_bnd = audited_rewrites.restore_audited_array_boundaries(bnd_src)
        self.assertEqual(out_bnd.count("(cast var_106[param2] : Array<Dynamic>)"), 2)

        bnd_wrong_count = bnd_src.replace(f"      var b = {h}.index(var_106, param2);\n", "")
        self.assertEqual(audited_rewrites.restore_audited_array_boundaries(bnd_wrong_count), bnd_wrong_count)

        # Typed map rewrites & reads
        map_rw_src = (
            "class Controller {\n"
            "   function method_8392(param1:String):Void {\n"
            "      var c = _loc2_.getReserved(param1);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "(cast _loc2_.getReserved(param1) : GameInputControl)",
            audited_rewrites.restore_audited_typed_map_reads(map_rw_src),
        )

        map_rd_src = (
            "class CostumeType {\n"
            "   function method_5801():Void {\n"
            "      var s = _loc13_.getReserved(_loc11_);\n"
            "   }\n"
            "}\n"
        )
        self.assertIn(
            "(cast _loc13_.getReserved(_loc11_) : String)",
            audited_rewrites.restore_audited_typed_map_reads(map_rd_src),
        )


class TestMinedMapAndArrayReadRewrites(unittest.TestCase):
    def test_restore_typed_imap_reads_locals_fields_nested_and_copies(self) -> None:
        h = state.AS3_HELPER
        fake_table = {
            "maps": {
                "fieldMap": "Foo",
                "outerMap": hoisting.IMAP_ELEMENT,
            },
            "fields": {
                "strField": {"type": "StringMap", "element": "Bar"},
            },
            "locals": {
                "Demo/run": {
                    "1": "Enemy",
                    "2": "Vector<Int>",
                    "3": "EnumValue",
                    "4": "Array<Dynamic>",
                },
                "StoreType/method_7344": {
                    "13": "Enemy",  # in hoisting.ELEMENT_TYPE_SKIPS
                },
            },
            "nested_specs": {
                "fields": {"outerMap": "IntMap"},
                "locals": {},
            },
        }
        src = (
            "class Demo {\n"
            "   function run(param3:IMap):Void {\n"
            "      var _loc1_:IMap = null;\n"
            "      var _loc2_:StringMap<Dynamic> = null;\n"
            "      var _loc4_:Dynamic = null;\n"
            "      var _loc5_:StringMap<Baz> = null;\n"
            "      var _loc6_:Dynamic = null;\n"
            "      var a = _loc1_.getReserved(k);\n"
            "      var b = _loc2_.method_4935(k);\n"
            "      var c = param3.getReserved(k);\n"
            "      var d = _loc4_.getReserved(k);\n"
            f"      var e = {h}.index(_loc5_.h, k);\n"
            f"      var f = {h}.index(strField.h, k);\n"
            "      var g = outerMap.getReserved(k).h;\n"
            "      _loc6_ = fieldMap;\n"
            "      var i = _loc6_.getReserved(k);\n"
            "      var already = (cast _loc1_.getReserved(k) : Enemy);\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            out = audited_rewrites.restore_typed_imap_reads(src, "Demo")
        self.assertIn("var a = (cast _loc1_.getReserved(k) : Enemy);", out)
        # Vector<Int> uses loose cast
        self.assertIn("var b = ((cast _loc2_.method_4935(k) : Vector<Int>) : Dynamic);", out)
        # EnumValue param uses loose cast
        self.assertIn("var c = ((cast param3.getReserved(k) : EnumValue) : Dynamic);", out)
        # WIDE_ELEMENTS in assignment context uses loose cast
        self.assertIn("var d = ((cast _loc4_.getReserved(k) : Array<Dynamic>) : Dynamic);", out)
        # Local typed StringMap<Baz>.h read
        self.assertIn(f"var e = (cast {h}.index(_loc5_.h, k) : Baz);", out)
        # Field StringMap.h read
        self.assertIn(f"var f = (cast {h}.index(strField.h, k) : Bar);", out)
        # Nested IntMap wraps outerMap.getReserved(k) in intMap(...) before .h
        self.assertIn(
            f"{h}.intMap(((cast outerMap.getReserved(k) : {hoisting.IMAP_ELEMENT}) : Dynamic)).h;",
            out,
        )
        # Copied local _loc6_ = fieldMap resolves via _copied_map_element
        self.assertIn("var i = (cast _loc6_.getReserved(k) : Foo);", out)
        # Already cast read is not double-cast
        self.assertIn("var already = (cast _loc1_.getReserved(k) : Enemy);", out)

        # Skipped method in TYPED_IMAP_READ_SKIPS
        skip_method = "class class_25 { function method_7496() { var x = fieldMap.getReserved(k); } }"
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            self.assertEqual(audited_rewrites.restore_typed_imap_reads(skip_method, "class_25"), skip_method)

        # Skipped register in hoisting.ELEMENT_TYPE_SKIPS
        skip_reg = "class StoreType { function method_7344() { var _loc13_:IMap = null; var x = _loc13_.getReserved(k); } }"
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            self.assertEqual(audited_rewrites.restore_typed_imap_reads(skip_reg, "StoreType"), skip_reg)

        # Disabled flag or empty table
        with mock.patch.object(audited_rewrites, "TYPED_IMAP_READS", False):
            self.assertEqual(audited_rewrites.restore_typed_imap_reads(src, "Demo"), src)
        with mock.patch.object(audited_rewrites, "load_element_types", return_value={}):
            self.assertEqual(audited_rewrites.restore_typed_imap_reads(src, "Demo"), src)

    def test_copied_map_element_block_safety(self) -> None:
        maps = {"m": "Foo"}
        # Safe inside a block opened after store with no reassignment in block
        body_ok = " _loc1_ = m; if (cond) { x = _loc1_.getReserved(k); }"
        at_ok = body_ok.index("_loc1_.getReserved")
        self.assertEqual(audited_rewrites._copied_map_element(body_ok, "_loc1_", at_ok, maps), "Foo")

        # Unsafe: reassigned later in same opened block
        body_reassign = " _loc1_ = m; if (cond) { x = _loc1_.getReserved(k); _loc1_ = other; }"
        at_re = body_reassign.index("_loc1_.getReserved")
        self.assertIsNone(audited_rewrites._copied_map_element(body_reassign, "_loc1_", at_re, maps))

        # Unsafe: store was inside an inner block that closed before read
        body_closed = " if (cond) { _loc1_ = m; } x = _loc1_.getReserved(k);"
        at_cl = body_closed.index("_loc1_.getReserved")
        self.assertIsNone(audited_rewrites._copied_map_element(body_closed, "_loc1_", at_cl, maps))

    def test_restore_imap_local_stores(self) -> None:
        src = (
            "class Demo {\n"
            "   function run():Void {\n"
            "      var _loc2_:IMap = makeMap(a, b);\n"
            "      _loc2_ = null;\n"
            "      _loc2_ = (cast x : IMap);\n"
            "      _loc2_ = otherMap;\n"
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.restore_imap_local_stores(src, "Demo")
        self.assertIn(f"var _loc2_:IMap = (cast (makeMap(a, b)) : {hoisting.IMAP_ELEMENT});", out)
        self.assertIn("_loc2_ = null;", out)
        self.assertIn("_loc2_ = (cast x : IMap);", out)
        self.assertIn(f"_loc2_ = (cast (otherMap) : {hoisting.IMAP_ELEMENT});", out)

        # Skipped method and disabled flag
        skip_src = "class class_81 { function method_2948() { var _loc2_:IMap = otherMap; } }"
        self.assertEqual(audited_rewrites.restore_imap_local_stores(skip_src, "class_81"), skip_src)
        with mock.patch.object(audited_rewrites, "IMAP_LOCAL_STORES", False):
            self.assertEqual(audited_rewrites.restore_imap_local_stores(src, "Demo"), src)

    def test_restore_uint_pre_increments(self) -> None:
        h = state.AS3_HELPER
        src = f"call(x = {h}.toUInt(x + 1), y = {h}.toUInt(y - 1), z = {h}.toUInt(w + 1))"
        out = audited_rewrites.restore_uint_pre_increments(src)
        self.assertEqual(out, f"call(++x, --y, z = {h}.toUInt(w + 1))")
        with mock.patch.object(audited_rewrites, "UINT_PRE_INCREMENTS", False):
            self.assertEqual(audited_rewrites.restore_uint_pre_increments(src), src)

    def test_restore_wide_array_reads(self) -> None:
        h = state.AS3_HELPER
        fake_table = {
            "fields": {
                "enumArr": {"type": "Array", "element": "EnumValue"},
                "intArr": {"type": "Array", "element": "Int"},
            },
            "locals": {
                "Demo/run": {
                    "1": "Array<Dynamic>",
                    "2": "EnumValue",
                },
            },
        }
        src = (
            "class Demo {\n"
            "   function run(param2:Array<Dynamic>):Void {\n"
            "      var _loc1_:Array<Dynamic> = null;\n"
            f"      var a = {h}.index(this.enumArr, 0);\n"
            f"      var b = {h}.index(_loc1_, 1);\n"
            f"      var c = {h}.index(param2, 2);\n"
            f"      var d = {h}.index(intArr, 3);\n"
            f"      var e = (cast {h}.index(this.enumArr, 0) : EnumValue);\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            out = audited_rewrites.restore_wide_array_reads(src, "Demo")
        self.assertIn(f"var a = ((cast {h}.index(this.enumArr, 0) : EnumValue) : Dynamic);", out)
        self.assertIn(f"var b = ((cast {h}.index(_loc1_, 1) : Array<Dynamic>) : Dynamic);", out)
        self.assertIn(f"var c = ((cast {h}.index(param2, 2) : EnumValue) : Dynamic);", out)
        self.assertIn(f"var d = {h}.index(intArr, 3);", out)
        self.assertIn(f"var e = (cast {h}.index(this.enumArr, 0) : EnumValue);", out)

        with mock.patch.object(audited_rewrites, "WIDE_ARRAY_READS", False):
            self.assertEqual(audited_rewrites.restore_wide_array_reads(src, "Demo"), src)
        self.assertEqual(audited_rewrites.restore_wide_array_reads(src, None), src)

    def test_restore_map_spec_receiver_casts(self) -> None:
        h = state.AS3_HELPER
        fake_table = {
            "map_specs": {
                "fields": {"globalStrMap": "StringMap"},
                "class_fields": {"class_10/localIntMap": "IntMap"},
                "locals": {
                    "Class_10/run": {
                        "1": "IntMap",
                        "2": "IntMap",
                    },
                },
            }
        }
        src = (
            "class Class_10 {\n"
            "   function run(param1:IMap):Void {\n"
            "      var _loc2_:IMap = null;\n"
            "      var _loc3_:IMap = null;\n"
            "      var _loc4_:IMap = null;\n"
            "      _loc2_ = new IntMap();\n"
            f"      _loc3_ = (cast (globalStrMap) : {hoisting.IMAP_ELEMENT});\n"
            "      _loc4_ = globalStrMap;\n"
            "      _loc4_ = unknown();\n"
            "      var a = param1.h;\n"
            "      var b = _loc2_.h;\n"
            "      var c = _loc3_.h;\n"
            "      var d = _loc4_.h;\n"
            "      var e = this.localIntMap.h;\n"
            "      var f = Class_10.localIntMap.h;\n"
            "      var g = globalStrMap.h;\n"
            "      globalStrMap.h = null;\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value=fake_table):
            out = audited_rewrites.restore_map_spec_receiver_casts(src, "Class_10")
        self.assertIn(f"var a = {h}.intMap(param1).h;", out)
        self.assertIn(f"var b = {h}.intMap(_loc2_).h;", out)
        self.assertIn(f"var c = {h}.stringMap(_loc3_).h;", out)
        # _loc4_ has mixed/unknown stores -> NOT wrapped
        self.assertIn("var d = _loc4_.h;", out)
        self.assertIn(f"var e = {h}.intMap(this.localIntMap).h;", out)
        self.assertIn(f"var f = {h}.intMap(Class_10.localIntMap).h;", out)
        self.assertIn(f"var g = {h}.stringMap(globalStrMap).h;", out)
        # Assignment to .h is NOT matched
        self.assertIn("globalStrMap.h = null;", out)

        with mock.patch.object(audited_rewrites, "MAP_SPEC_RECEIVER_CASTS", False):
            self.assertEqual(audited_rewrites.restore_map_spec_receiver_casts(src, "Class_10"), src)


class TestNativeHelpersAndRingVectors(unittest.TestCase):
    def test_convert_native_is_type_checks(self) -> None:
        h = state.AS3_HELPER
        src = (
            f"var a = {h}.isType(getObj(1, 2), flash.display.Sprite);\n"
            f'var b = {h}.isType(x, "Array<Dynamic>");\n'
            f'var c = {h}.isType(x, "Array");\n'
            f"var d = {h}.isType(x, Int);\n"
            f"var e = {h}.isType(x, Dynamic);\n"
            f"var f = {h}.isType(noComma);\n"
        )
        out = audited_rewrites.convert_native_is_type_checks(src)
        self.assertIn("var a = Std.isOfType(getObj(1, 2), flash.display.Sprite);", out)
        self.assertIn("var b = Std.isOfType(x, Array);", out)
        self.assertIn("var c = Std.isOfType(x, Array);", out)
        # Primitive/helper types stay as As3.isType
        self.assertIn(f"var d = {h}.isType(x, Int);", out)
        self.assertIn(f"var e = {h}.isType(x, Dynamic);", out)
        self.assertIn(f"var f = {h}.isType(noComma);", out)

        with mock.patch.object(audited_rewrites, "NATIVE_IS_TYPE_CHECKS", False):
            self.assertEqual(audited_rewrites.convert_native_is_type_checks(src), src)

    def test_convert_native_rawdata_stores_and_receiver_temps(self) -> None:
        raw_src = "   this.mat.rawData = vec;\n"
        temp_src = (
            "   var _temp_1:Dynamic = this.obj;\n"
            "   var _temp_2:Dynamic = other;\n"
            "   _temp_2 = changed;\n"
        )
        with mock.patch.object(state, "ELEMENT_TYPED_CONTAINERS", True):
            self.assertEqual(audited_rewrites.convert_native_rawdata_stores(raw_src), raw_src)
            self.assertEqual(audited_rewrites.type_native_receiver_temps(temp_src), temp_src)

        with mock.patch.object(state, "ELEMENT_TYPED_CONTAINERS", False):
            self.assertEqual(
                audited_rewrites.convert_native_rawdata_stores(raw_src),
                f"   {state.AS3_HELPER}.setRawData(this.mat, vec);\n",
            )
            out_temp = audited_rewrites.type_native_receiver_temps(temp_src)
            self.assertIn("   var _temp_1 = this.obj;\n", out_temp)
            # Reassigned _temp_2 keeps :Dynamic
            self.assertIn("   var _temp_2:Dynamic = other;\n", out_temp)

    def test_convert_native_array_splices(self) -> None:
        h = state.AS3_HELPER
        src = (
            "class Splicer {\n"
            "   var items:Array<Int>;\n"
            "   function run(param1:flash.Vector<Float>):Void {\n"
            "      var _loc1_:Array<String> = null;\n"
            "      var _loc2_:Dynamic = null;\n"
            f"      {h}.arraySplice(items, 0, 1);\n"
            f"      {h}.arraySplice(knownField, 1, 2);\n"
            f"      {h}.arraySplice(_loc1_, 2, 3);\n"
            f"      {h}.arraySplice(param1, 3, 4);\n"
            f"      {h}.arraySplice(_loc2_, 0, 1);\n"
            f"      {h}.arraySplice(items, 0);\n"
            f"      {h}.arraySplice(getArr(), 0, 1);\n"
            "   }\n"
            "}\n"
        )
        with mock.patch.object(audited_rewrites, "load_element_types", return_value={"arrays": ["knownField"]}):
            out = audited_rewrites.convert_native_array_splices(src)
        self.assertIn("items.splice(0,1);", out)
        self.assertIn("knownField.splice(1,2);", out)
        self.assertIn("_loc1_.splice(2,3);", out)
        self.assertIn("param1.splice(3,4);", out)
        # Untyped local, wrong arg count, and call receiver stay as arraySplice
        self.assertIn(f"{h}.arraySplice(_loc2_, 0, 1);", out)
        self.assertIn(f"{h}.arraySplice(items, 0);", out)
        self.assertIn(f"{h}.arraySplice(getArr(), 0, 1);", out)

        with mock.patch.object(audited_rewrites, "NATIVE_ARRAY_SPLICES", False):
            self.assertEqual(audited_rewrites.convert_native_array_splices(src), src)

    def test_restore_known_ring_vector_accesses(self) -> None:
        h = state.AS3_HELPER
        src = (
            "class Class_129 extends Class_128 {\n"
            "   function rw(param1:UInt, param2:Int):Int {\n"
            f"      var k = {h}.index(var_10867, param1);\n"
            f"      {h}.setIndex(var_906, ({h}.toUInt(GameApp.var_13575 + {h}.index(var_10867, param1) + mOffset1)) % 128, param2);\n"
            f"      {h}.setIndex(var_906, (var_10867[param1] + mOffset2) % 128, param3);\n"
            f"      var bad = {h}.index(var_906, (var_10867[param1] + evil) % 128);\n"
            f"      return {h}.index(var_906, (var_10867[param1] + mOffset2) % 128);\n"
            "   }\n"
            "}\n"
        )
        out = audited_rewrites.restore_known_ring_vector_accesses(src)
        self.assertIn("var k = var_10867[param1];", out)
        self.assertIn(
            f"var_906[({h}.toUInt(GameApp.var_13575 + var_10867[param1] + mOffset1)) % 128] = param2;",
            out,
        )
        # param3 != param2 -> not rewritten
        self.assertIn(f"{h}.setIndex(var_906, (var_10867[param1] + mOffset2) % 128, param3);", out)
        # Unknown token `evil` -> not rewritten
        self.assertIn(f"var bad = {h}.index(var_906, (var_10867[param1] + evil) % 128);", out)
        self.assertIn("return var_906[(var_10867[param1] + mOffset2) % 128];", out)

        # Unrelated class -> unchanged
        other = src.replace("Class_129 extends Class_128", "Class_999 extends Class_128")
        self.assertEqual(audited_rewrites.restore_known_ring_vector_accesses(other), other)


if __name__ == "__main__":
    unittest.main()
