"""Tests for Online Training rollback determinism, input hooks, discovery, presence, and UX."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pipeline.tests import _helpers

ROOT = _helpers.ROOT


class TestOnlineTrainingSync(unittest.TestCase):
    def test_two_peer_weapon_and_hero_swap_determinism_in_haxe(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _helpers.write_files(
                d,
                {
                    "flash/utils/ByteArray.hx": """package flash.utils;
class ByteArray {
    public var bytes:Array<Int> = [];
    public var position:Int = 0;
    public var length(get, never):Int;
    public var bytesAvailable(get, never):Int;
    public function new() {}
    function get_length():Int return bytes.length;
    function get_bytesAvailable():Int return bytes.length - position;
    public function writeByte(v:Int):Void { bytes.push(v & 0xff); position = bytes.length; }
    public function writeShort(v:Int):Void { writeByte((v >> 8) & 0xff); writeByte(v & 0xff); }
    public function writeInt(v:Int):Void {
        writeByte((v >>> 24) & 0xff); writeByte((v >>> 16) & 0xff);
        writeByte((v >>> 8) & 0xff); writeByte(v & 0xff);
    }
    public function writeUnsignedInt(v:UInt):Void writeInt(cast v);
    public function readUnsignedByte():Int return bytes[position++] & 0xff;
    public function readUnsignedShort():Int { var a = readUnsignedByte(); var b = readUnsignedByte(); return (a << 8) | b; }
    public function readInt():Int {
        var a = readUnsignedByte(); var b = readUnsignedByte();
        var c = readUnsignedByte(); var d = readUnsignedByte();
        return (a << 24) | (b << 16) | (c << 8) | d;
    }
    public function readUnsignedInt():UInt return cast readInt();
    public function clone():ByteArray { var r = new ByteArray(); r.bytes = bytes.copy(); r.position = 0; return r; }
}
""",
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toInt(v:Dynamic):Int return v == null ? 0 : Std.int(v);
    public static function toUInt(v:Dynamic):UInt return cast toInt(v);
    public static function toFloat(v:Dynamic):Float return v == null ? 0.0 : (v : Float);
    public static function toBool(v:Dynamic):Bool return v == true || v == 1;
    public static function coerceString(v:Dynamic):String return v == null ? "" : Std.string(v);
    public static function index(a:Dynamic, i:Int):Dynamic return a[i];
    public static function imapGet(m:Dynamic, k:Dynamic):Dynamic return m != null ? m.get(k) : null;
    public static function getTimer():Int return 0;
}
""",
                    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static var logs:Array<String> = [];
    public static function log(s:String):Void logs.push(s);
}
""",
                    "bh/platform/DummyDrift.hx": """package bh.platform;
class DummyDrift {
    public static var mode:Int = 0;
    public static function show(msg:String, ms:Int):Void {}
}
""",
                    "bh/platform/DummyRecovery.hx": """package bh.platform;
class DummyRecovery {
    public static var mode:Int = 0;
}
""",
                    "bh/platform/BotHumaniser.hx": """package bh.platform;
class BotHumaniser {
    public static var mode:UInt = 0;
    public static var playstyle:UInt = 0;
}
""",
                    "bh/platform/Hook.hx": """package bh.platform;
class Hook {
    var fns:Array<Dynamic> = [];
    public function new(_name:String) {}
    public function add(fn:Dynamic):Void fns.push(fn);
    public function fire1(a:Dynamic):Void for (f in fns) f(a);
    public function fire3(a:Dynamic, b:Dynamic, c:Dynamic):Void for (f in fns) f(a, b, c);
    public function fireUntilHandled2(a:Dynamic, b:Dynamic):Bool {
        for (f in fns) if (f(a, b)) return true;
        return false;
    }
}
""",
                    "bh/platform/Hooks.hx": """package bh.platform;
class Hooks {
    public static final inputSampled = new Hook("inputSampled");
    public static final matchEnded = new Hook("matchEnded");
    public static final trainingRowValue = new Hook("trainingRowValue");
    public static final trainingRowState = new Hook("trainingRowState");
}
""",
                    "ScreenTrainingMenu.hx": """class ScreenTrainingMenu {
    public static var BOT_ATTACK_LABELS:Array<Int> = [10,11,12,13,14,9,3,4,5,6,7,8];
    public static var var_3973:Array<Int> = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15];
    public static var BOT_CPU_LABELS:Array<Int> = [9999,0,1,8,2,4,9,10,6,5,8888];
    public static var BOT_JUMP_LABELS:Array<Int> = [9999,0,8,4,8888];
    public static var BOT_DODGE_LABELS:Array<Int> = [9999,1,2,3,11,7,8,8888];
}
""",
                    "InputState.hx": """class InputState {
    public var mInputTime:UInt;
    public var mInputData:UInt;
    public function new(t:UInt, d:UInt) { mInputTime = t; mInputData = d; }
}
""",
                    "ItemData.hx": """class ItemData {
    public static var sItemIdCounter:UInt = 0;
    public var mItemType:Dynamic;
    public var var_12167:UInt;
    public var mOwnerEntityID:UInt;
    public function new(it:Dynamic, _t:UInt = 0, id:UInt = 0, own:UInt = 0) {
        mItemType = it;
        var_12167 = id != 0 ? id : (++sItemIdCounter);
        mOwnerEntityID = own;
    }
    public function DestroyItemData():Void {}
}
""",
                    "Entity.hx": """class Entity {
    public static inline var PLAYER:UInt = 1;
    public static inline var LOCAL:UInt = 8;
    public static inline var BOT:UInt = 32;
    public static inline var DUMMY:UInt = 128;
}
""",
                    "HeroType.hx": """class HeroType {
    public static var var_10900:Array<Dynamic> = [];
    public static var gHeroTypesByID:Array<Dynamic> = [];
    public static var var_2206:haxe.ds.IntMap<Dynamic> = new haxe.ds.IntMap();
    public static function method_5755(h:Dynamic, _:Dynamic):Int return h.var_12455;
    public static function method_2114(id:Int, _:Int):Int return id;
}
""",
                    "ColorSchemeType.hx": """class ColorSchemeType {
    public static var NO_COLOR_SCHEME:Dynamic = {mColorSchemeID: 0};
    public static var gColorSchemeById:Array<Dynamic> = [{mColorSchemeID: 0}, {mColorSchemeID: 1}];
}
""",
                    "Class_709.hx": """class Class_709 {
    public var var_5222:Dynamic;
    public function new() {}
}
""",
                    "ScreenManager.hx": """class ScreenManager {
    public static var owner:Dynamic = null;
    public static var screenTrainingMenu:Dynamic = null;
}
""",
                    "TestOnlineTrainingMain.hx": _helpers.load_fixture("TestOnlineTrainingMain.hx"),
                },
            )
            res = _helpers.run_haxe_interp(
                haxe_bin,
                "TestOnlineTrainingMain",
                [ROOT / "engine" / "official" / "runtime", d],
            )
            self.assertEqual(res.returncode, 0, f"Online training Haxe test failed:\n{res.stdout}\n{res.stderr}")

    def test_training_menu_ui_input_mode_patch_is_wired(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        gamecore_patches = [new for rel, _old, new in nc_layer.GAME_PATCHES if rel == "GameCore.hx"]
        self.assertTrue(
            any("method_5075" in p and "ScreenManager.screenTrainingMenu.isActive" in p for p in gamecore_patches),
            "GameCore.method_5075 must route keyboard/controller input to UI when ScreenTrainingMenu is active",
        )

    def test_dummy_drift_and_recovery_emit_input_sampled(self) -> None:
        for rel in (
            "engine/official/runtime/bh/platform/DummyDrift.hx",
            "engine/official/runtime/bh/platform/DummyRecovery.hx",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("state.var_14156 =", src, f"{rel} must keep PlayerInput.var_14156 in sync")
            self.assertIn("Hooks.inputSampled.fire3", src, f"{rel} must emit Hooks.inputSampled so P2PSession syncs dummy inputs")

    def test_online_training_discovery_presence_and_ui_in_haxe(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _helpers.write_files(
                d,
                {
                    "flash/events/Event.hx": """package flash.events;
class Event {
    public static inline var CHANGE = "change";
    public function new(_t:String, _b:Bool = false, _c:Bool = false) {}
}
""",
                    "flash/events/MouseEvent.hx": """package flash.events;
class MouseEvent extends Event {
    public static inline var CLICK = "click";
    public static inline var MOUSE_WHEEL = "mouseWheel";
    public var delta:Int = 0;
}
""",
                    "flash/events/FocusEvent.hx": """package flash.events;
class FocusEvent extends Event {
    public static inline var FOCUS_IN = "focusIn";
    public static inline var FOCUS_OUT = "focusOut";
}
""",
                    "flash/display/Graphics.hx": """package flash.display;
class Graphics {
    public function new() {}
    public function clear():Void {}
    public function beginFill(_c:Int, _a:Float = 1.0):Void {}
    public function endFill():Void {}
    public function lineStyle(_t:Float = 0, _c:Int = 0, _a:Float = 1.0):Void {}
    public function moveTo(_x:Float, _y:Float):Void {}
    public function lineTo(_x:Float, _y:Float):Void {}
    public function drawRect(_x:Float, _y:Float, _w:Float, _h:Float):Void {}
    public function drawRoundRect(_x:Float, _y:Float, _w:Float, _h:Float, _ew:Float, _eh:Float):Void {}
}
""",
                    "flash/display/DisplayObject.hx": """package flash.display;
class DisplayObject {
    public var x:Float = 0;
    public var y:Float = 0;
    public var width:Float = 100;
    public var height:Float = 20;
    public var scaleX:Float = 1;
    public var scaleY:Float = 1;
    public var visible:Bool = true;
    public var parent:Dynamic = null;
    public var stage:Stage = null;
    public var listeners:Map<String, Array<Dynamic->Void>> = new Map();
    public function new() {}
    public function addEventListener(t:String, fn:Dynamic->Void):Void {
        if (!listeners.exists(t)) listeners.set(t, []);
        listeners.get(t).push(fn);
    }
    public function removeEventListener(t:String, _fn:Dynamic->Void):Void {
        listeners.remove(t);
    }
    public function dispatch(t:String, ?ev:Dynamic):Void {
        if (listeners.exists(t)) for (fn in listeners.get(t)) fn(ev);
    }
}
""",
                    "flash/display/InteractiveObject.hx": "package flash.display;\nclass InteractiveObject extends DisplayObject {}\n",
                    "flash/display/Sprite.hx": """package flash.display;
class Sprite extends InteractiveObject {
    public var graphics:Graphics = new Graphics();
    public var buttonMode:Bool = false;
    public var useHandCursor:Bool = false;
    public var mouseChildren:Bool = true;
    public var mouseEnabled:Bool = true;
    public var children:Array<DisplayObject> = [];
    public var numChildren(get, never):Int;
    function get_numChildren():Int return children.length;
    public function addChild(c:DisplayObject):DisplayObject {
        if (c.parent != null) c.parent.removeChild(c);
        c.parent = this;
        c.stage = stage;
        children.push(c);
        return c;
    }
    public function removeChild(c:DisplayObject):DisplayObject {
        children.remove(c);
        c.parent = null;
        c.stage = null;
        return c;
    }
    public function removeChildAt(i:Int):DisplayObject {
        return removeChild(children[i]);
    }
}
""",
                    "flash/display/Stage.hx": """package flash.display;
class Stage extends Sprite {
    public var stageWidth:Int = 1280;
    public var stageHeight:Int = 720;
    public var focus:InteractiveObject = null;
    public function new() { super(); stage = this; }
}
""",
                    "flash/text/TextFieldType.hx": "package flash.text;\nenum TextFieldType { DYNAMIC; INPUT; }\n",
                    "flash/text/TextFieldAutoSize.hx": "package flash.text;\nenum TextFieldAutoSize { NONE; LEFT; CENTER; RIGHT; }\n",
                    "flash/text/TextFormat.hx": """package flash.text;
class TextFormat {
    public function new(?_f:String, ?_s:Float, ?_c:Int, ?_b:Bool) {}
}
""",
                    "flash/text/TextField.hx": """package flash.text;
class TextField extends flash.display.InteractiveObject {
    public var type:TextFieldType = TextFieldType.DYNAMIC;
    public var selectable:Bool = false;
    public var mouseEnabled:Bool = true;
    public var multiline:Bool = false;
    public var wordWrap:Bool = false;
    public var maxChars:Int = 0;
    public var defaultTextFormat:TextFormat = null;
    public var autoSize:TextFieldAutoSize = TextFieldAutoSize.NONE;
    public var text:String = "";
    public var embedFonts:Bool = false;
}
""",
                    "flash/utils/ByteArray.hx": """package flash.utils;
class ByteArray {
    public var bytes:Array<Int> = [];
    public var position:Int = 0;
    public var length(get, never):Int;
    public function new() {}
    function get_length():Int return bytes.length;
    public function writeByte(v:Int):Void { bytes.push(v & 0xff); position = bytes.length; }
    public function readUnsignedByte():Int return bytes[position++] & 0xff;
}
""",
                    "Entity.hx": """class Entity {
    public static inline var PLAYER:UInt = 1;
    public static inline var LOCAL:UInt = 8;
    public static inline var BOT:UInt = 32;
    public static inline var DUMMY:UInt = 128;
}
""",
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toInt(v:Dynamic):Int return v == null ? 0 : Std.int(v);
    public static function toUInt(v:Dynamic):UInt return cast toInt(v);
    public static function toFloat(v:Dynamic):Float return v == null ? 0.0 : (v : Float);
    public static function toBool(v:Dynamic):Bool return v == true || v == 1;
    public static function coerceString(v:Dynamic):String return v == null ? "" : Std.string(v);
    public static function index(a:Dynamic, i:Int):Dynamic return a[i];
    public static function imapGet(m:Dynamic, k:Dynamic):Dynamic return m != null ? m.get(k) : null;
}
""",
                    "port/runtime/NcLog.hx": """package port.runtime;
class NcLog {
    public static var lines:Array<String> = [];
    public static function say(s:String):Void lines.push(s);
}
""",
                    "port/runtime/NcSteam.hx": """package port.runtime;
class NcSteam {
    public static var isOpen:Bool = true;
    public static var friendList:Array<{id:String, name:String, playing:Bool, online:Bool}> = [];
    public static var sent:Array<{id:String, msg:String, ch:Int, reliable:Bool}> = [];
    public static var inbox:Array<{from:String, data:haxe.io.Bytes}> = [];
    public static var closedIds:Array<String> = [];
    public static function open():Bool return isOpen;
    public static function pump():Void {}
    public static function status():String return "ok";
    public static function link(_id:String):String return "state 0";
    public static function me():{id:String, name:String} return {id: "999", name: "HostMe"};
    public static function friends():Array<{id:String, name:String, playing:Bool, online:Bool}> return friendList;
    public static function send(id:String, data:haxe.io.Bytes, ch:Int, reliable:Bool):Int {
        sent.push({id: id, msg: data.toString(), ch: ch, reliable: reliable});
        return 1;
    }
    public static function receive(ch:Int):{from:String, data:haxe.io.Bytes} {
        if (ch == 0 && inbox.length > 0) return inbox.shift();
        return null;
    }
    public static function request():String return null;
    public static function accept(_id:String):Bool return true;
    public static function close(id:String):Bool { closedIds.push(id); return true; }
    public static function connection(_id:String):Int return 0;
}
""",
                    "port/runtime/services/Launch.hx": """package port.runtime.services;
class Launch {
    public static var dir:String = "";
    public static function storageDirectory():String return dir;
}
""",
                    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static function log(_s:String):Void {}
    public static function dataPath(name:String):String return haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), name]);
}
""",
                    "bh/platform/Layers.hx": """package bh.platform;
class Layers {
    public static function screens():Dynamic return null;
    public static function put(layer:flash.display.DisplayObject, _h:Dynamic, s:flash.display.Stage, _b:Bool = false):Void {
        if (s != null && layer.parent != s) s.addChild(layer);
    }
}
""",
                    "bh/platform/UiKit.hx": """package bh.platform;
import flash.display.Graphics;
import flash.display.Sprite;
import flash.text.TextField;
class UiKit {
    public static inline var TEAL:Int = 0x4FE3D0;
    public static inline var WHITE:Int = 0xFFFFFF;
    public static inline var GREY:Int = 0x7F8C99;
    public static inline var LIGHT:Int = 0xC8D2DC;
    public static inline var CYAN:Int = 0x3EF0CF;
    public static inline var YELLOW:Int = 0xFFD21F;
    public static inline var ORANGE:Int = 0xFF8C1A;
    public static inline var INK:Int = 0x0B2552;
    public static inline var CAPTION:Int = 0xA9C6F0;
    public static inline var DIM:Int = 0x7F96BD;
    public static inline var WELL:Int = 0x04163A;
    public static inline var EDGE:Int = 0x7CB8FF;
    public static inline var BOLD = "B";
    public static inline var HEAVY = "H";
    public static inline var MEDIUM = "M";
    public static function text(p:Sprite, s:String, x:Float, y:Float, _sz:Float, _c:Int, _f:String, _w:Float = 0, _ctr:Bool = false):TextField {
        var t = new TextField(); t.text = s; t.x = x; t.y = y; p.addChild(t); return t;
    }
    public static function fit(t:TextField, _w:Float):TextField return t;
    public static function panel(_g:Graphics, _x:Float, _y:Float, _w:Float, _h:Float, _c:Float = 15, _s:Float = 4, _a:Float = 0.95):Void {}
    public static function plate(_g:Graphics, _x:Float, _y:Float, _w:Float, _h:Float, _c:Int, _a:Float = 1, _cut:Float = 8, _s:Float = 3.5):Void {}
    public static function chip(p:Sprite, s:String, x:Float, y:Float, _c:Int, _h:Float = 20):Float { text(p, s, x, y, 11, INK, HEAVY); return 40; }
    public static function keyCap(p:Sprite, s:String, x:Float, y:Float, _h:Float = 19):Float { text(p, s, x, y, 11, INK, HEAVY); return 22; }
    public static function button(p:Sprite, s:String, x:Float, y:Float, w:Float, h:Float, _f:Int = WHITE, _sz:Float = 16, onClick:Null<Void->Void> = null):Sprite {
        var b = new Sprite(); b.x = x; b.y = y; text(b, s, 0, 0, _sz, INK, HEAVY);
        if (onClick != null) b.addEventListener(flash.events.MouseEvent.CLICK, function(_:Dynamic) onClick());
        p.addChild(b); return b;
    }
}
""",
                    "bh/platform/Hook.hx": """package bh.platform;
class Hook {
    var fns:Array<Dynamic> = [];
    public function new(_n:String) {}
    public function add(fn:Dynamic):Void fns.push(fn);
    public function fire1(a:Dynamic):Void for (f in fns) f(a);
    public function fireUntilHandled1(a:Dynamic):Bool {
        for (f in fns) if (f(a)) return true;
        return false;
    }
}
""",
                    "bh/platform/Hooks.hx": """package bh.platform;
class Hooks {
    public static final gameCreated = new Hook("gameCreated");
    public static final keyDown = new Hook("keyDown");
    public static final uiInput = new Hook("uiInput");
    public static final dropdownBuilt = new Hook("dropdownBuilt");
    public static final pauseMenuPausing = new Hook("pauseMenuPausing");
    public static final trainingRowValue = new Hook("trainingRowValue");
    public static final trainingRowState = new Hook("trainingRowState");
}
""",
                    "bh/platform/DummyDrift.hx": """package bh.platform;
class DummyDrift {
    public static var mode:Int = 0;
    public static var shown:Array<String> = [];
    public static function show(msg:String, _ms:Int = 1800):Void shown.push(msg);
}
""",
                    "bh/platform/GameReview.hx": "package bh.platform;\nclass GameReview { public static function isOpen():Bool return false; }\n",
                    "bh/platform/ProfileAnalyzer.hx": "package bh.platform;\nclass ProfileAnalyzer { public static function isOpen():Bool return false; }\n",
                    "bh/platform/net/P2PSession.hx": """package bh.platform.net;
class P2PSession {
    public static var ready:Bool = true;
    public static var pipe:Dynamic = null;
    public static var pathName:String = "Steam";
    public static var ping:Int = 12;
    public static var inputDelay:Int = 1;
    public static var rollbackCount:Int = 0;
    public static var deepestRollback:Int = 0;
    public static var waitCount:Int = 0;
    public static var desyncCount:Int = 0;
    public static var peerLost:Bool = false;
    public static var onCommand:Dynamic = null;
    public static var onSimCommand:Dynamic = null;
    public static var onBeforeRollback:Dynamic = null;
    public static var onDesync:Dynamic = null;
    public static function isActive():Bool return false;
    public static function register():Void {}
    public static function start(_r:Int, _s:Int):Void {}
    public static function stop():Void {}
    public static function hasPendingPause():Bool return false;
    public static function scheduleCommand(_c:Dynamic, _id:Int, _a1:Int, _a2:Int, _ef:Int):Void {}
    public static function pipeReceived(_b:flash.utils.ByteArray):Void {}
}
""",
                    "bh/platform/net/PeerTraining.hx": """package bh.platform.net;
class PeerTraining {
    public static var launchedLevel:Int = -1;
    public static var blockedReason:Null<String> = null;
    public static function myId():Int return 1;
    public static function inMatch():Bool return false;
    public static function notReady():Null<String> return blockedReason;
    public static function levelId():Int return 101;
    public static function currentMap():String return "Small Brawlhaven";
    public static function maps():Array<{id:Int, name:String}> {
        return [{id: 101, name: "Small Brawlhaven"}, {id: 102, name: "Demon Island"}, {id: 103, name: "Mammoth Fortress"}];
    }
    public static function localRecords(_c:Dynamic, ?name:String):Array<Dynamic> return [[2, 3, 0, 0, 0, 0, name, 1], [3, 3, 0, 0, 0, 0, "Dummy", 2]];
    public static function currentRecords():Array<Dynamic> return localRecords(null, "Host");
    public static function apply(_c:Dynamic, _r:Array<Dynamic>, _s:Int = 0, _td:Bool = true):Void {}
    public static function launch(_c:Dynamic, _r:Int, _seed:Int, lvl:Int, _s:Int = 0, _td:Bool = true):Bool {
        launchedLevel = lvl;
        return true;
    }
    public static function leaveMatch():Void {}
    public static function stopIfIdle():Void {}
    public static function offlineId(_id:Int):Void {}
    public static function describe():String return "ok";
}
""",
                    "bh/platform/net/TrainingSync.hx": """package bh.platform.net;
class TrainingSync {
    public static inline var CMD_PAUSE:Int = 1;
    public static var usable:Bool = false;
    public static var paused:Bool = false;
    public static var pauseCalls:Array<String> = [];
    public static function init():Void {}
    public static function reset():Void {}
    public static function displayTeamDamage():Bool return bh.platform.OnlineTraining.teamDamage;
    public static function setTeamDamage(on:Bool):Void bh.platform.OnlineTraining.teamDamage = on;
    public static function pauseKey(_c:Dynamic, keyName:String, _held:Int):Bool {
        pauseCalls.push(keyName);
        return true;
    }
}
""",
                    "Friend.hx": """class Friend {
    public var mCharName:String = "";
    public var mSteamIDString:String = "";
    public function new() {}
}
""",
                    "UIDropdownMenu.hx": """class UIDropdownMenu {
    public var mOptionNames:Array<String> = [];
    public var mbActive:Bool = true;
    public var mbRedraw:Bool = true;
    public var callbacks:Array<Bool->Void> = [];
    public function new() {}
    public function LoadOption(n:String, _s:String, cb:Bool->Void, _a:Bool, _b:Bool, _c:Bool):Void {
        mOptionNames.push(n);
        callbacks.push(cb);
    }
    public function UpdateOptions():Void {}
    public function UpdateFrame():Void {}
}
""",
                    "HubScreenFriends.hx": """class HubScreenFriends {
    public var mDropdownMenu:UIDropdownMenu = new UIDropdownMenu();
    public var mSelectedFriend:Friend = new Friend();
    public function new() {}
}
""",
                    "ScreenManager.hx": """class ScreenManager {
    public static var owner:Dynamic = null;
    public static var screenMainMenu:Dynamic = {isActive: true, HasFocus: function() return true};
    public static var screenSocialHub:Dynamic = {isActive: false};
    public static var screenPause:Dynamic = null;
    public static var screenTrainingMenu:Dynamic = null;
}
""",
                    "TestOnlineTrainingUxMain.hx": _helpers.load_fixture(
                        "TestOnlineTrainingUxMain.hx",
                        {"__STORAGE_DIR__": json.dumps(str(d))},
                    ),
                },
            )
            res = _helpers.run_haxe_interp(
                haxe_bin,
                "TestOnlineTrainingUxMain",
                [ROOT / "engine" / "official" / "runtime", d],
                extra_env={"DOPAMINE_OPEN_ONLINE_TRAINING": "1"},
            )
            self.assertEqual(res.returncode, 0, f"Online training UX Haxe test failed:\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
