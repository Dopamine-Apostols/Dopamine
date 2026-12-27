package bh.platform;

import flash.display.Shape;
import flash.display.Sprite;
import flash.display.Stage;
import flash.geom.Point;
import flash.geom.Rectangle;
import flash.text.TextField;

private typedef KeyCap = {
    sprite:Sprite,
    bg:Shape,
    w:Float,
    label:TextField,
    action:TextField
};

private typedef InputPanel = {
    box:Sprite,
    title:TextField,
    caps:Null<Array<KeyCap>>,
    pad:Null<PadDisplay>,
    bits:UInt,
    device:UInt,
    state:Dynamic,
    other:Bool
};

private typedef KeyDef = {
    bit:UInt,
    actionId:Int,
    name:String,
    col:Float,
    row:Float,
    span:Float
};

class InputDisplay {
    public static final POSITIONS:Array<String> = ["Off", "Bottom left", "Bottom middle", "Bottom right", "Bottom, by side"];
    public static final SIZES:Array<Int> = [75, 100, 125, 150];
    public static final OTHERS:Array<String> = ["Off", "Your Teammate(s)", "All"];

    static inline var SPLIT:Int = 4;
    static inline var DIM:Float = 0.3;
    static inline var CELL:Int = 34;
    static inline var GAP:Int = 3;
    static inline var PAD:Int = 6;
    static inline var TITLE:Int = 16;
    static inline var MAX_OTHERS:Int = 3;
    static inline var LOCAL:UInt = 8;
    static inline var BOT:UInt = 32;
    static inline var OFF_COLOR:Int = 0x1A2B3A;
    static inline var ON_COLOR:Int = UiKit.TEAL;

    static final KEYS:Array<KeyDef> = [
        {bit: 1, actionId: 4, name: "UP", col: 1, row: 0, span: 1},
        {bit: 4, actionId: 1, name: "LEFT", col: 0, row: 1, span: 1},
        {bit: 2, actionId: 5, name: "DOWN", col: 1, row: 1, span: 1},
        {bit: 8, actionId: 2, name: "RIGHT", col: 2, row: 1, span: 1},
        {bit: 128, actionId: 6, name: "LIGHT", col: 3.4, row: 0, span: 1.3},
        {bit: 64, actionId: 9, name: "HEAVY", col: 4.7, row: 0, span: 1.3},
        {bit: 256, actionId: 7, name: "DODGE", col: 3.4, row: 1, span: 1.3},
        {bit: 512, actionId: 8, name: "THROW", col: 4.7, row: 1, span: 1.3},
        {bit: 16, actionId: 3, name: "JUMP", col: 0, row: 2, span: 6}
    ];

    static final PS_NAMES:Map<String, String> = [
        "A" => "CROSS", "B" => "CIRCLE", "X" => "SQUARE", "Y" => "TRIANGLE",
        "LB" => "L1", "RB" => "R1", "LT" => "L2", "RT" => "R2",
        "BACK" => "SHARE", "START" => "OPTIONS"
    ];

    static var stage:Null<Stage> = null;
    static var root:Null<Sprite> = null;
    static var listening = false;
    static var order:Array<InputPanel> = [];
    static var dimTick:Int = 0;
    static var logged:Int = 0;
    static var controllerField:Null<String> = null;

    public static function controllerInput(state:Dynamic):Dynamic {
        if (state == null) return null;
        if (controllerField != null) {
            try return Reflect.field(state, controllerField) catch (_:Dynamic) {}
        }
        try {
            var direct:Dynamic = Reflect.field(state, "mControllerInput");
            if (direct != null && Std.isOfType(direct, ControllerInput)) {
                controllerField = "mControllerInput";
                return direct;
            }
        } catch (_:Dynamic) {}
        var cls = Type.getClass(state);
        if (cls != null) {
            for (name in Type.getInstanceFields(cls)) {
                try {
                    var val:Dynamic = Reflect.field(state, name);
                    if (val != null && !Reflect.isFunction(val) && Std.isOfType(val, ControllerInput)) {
                        controllerField = name;
                        return val;
                    }
                } catch (_:Dynamic) {}
            }
        }
        return null;
    }

    public static var bodiesSeen:Array<Rectangle> = [];
    public static var position(get, set):Int;
    public static var size(get, set):Int;
    public static var others(get, set):Int;

    static var cachedPosition:Int = -1;
    static var cachedSize:Int = -1;
    static var cachedOthers:Int = -1;
    static final PT_FEET_IN:Point = new Point(0, 0);
    static final PT_HEAD_IN:Point = new Point(0, -160);
    static final PT_SIDE_IN:Point = new Point(55, 0);
    static final PT_FEET_OUT:Point = new Point();
    static final PT_HEAD_OUT:Point = new Point();
    static final PT_SIDE_OUT:Point = new Point();
    static var rectPool:Array<Rectangle> = [];

    public static function init():Void {
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.settingsAttached.add(function(_:Dynamic):Void {
            cachedPosition = -1;
            cachedSize = -1;
            cachedOthers = -1;
        });
        Hooks.matchStarted.add(start);
        Hooks.matchEnded.add(function(_:UInt):Void {
            stop();
        });
    }

    static function get_position():Int {
        if (cachedPosition >= 0) return cachedPosition;
        var v:Dynamic = ModSettings.value("inputDisplay");
        if (v == null) return cachedPosition = 0;
        var n = port.runtime.As3.toInt(v);
        return cachedPosition = (n < 0 ? 0 : (n >= POSITIONS.length ? POSITIONS.length - 1 : n));
    }

    static function set_position(p:Int):Int {
        cachedPosition = p < 0 ? 0 : (p >= POSITIONS.length ? POSITIONS.length - 1 : p);
        ModSettings.setValue("inputDisplay", p);
        if (cachedPosition == 0) {
            stop();
        } else if (Platform.matchRunning) {
            start();
            layout();
        }
        return cachedPosition;
    }

    static function get_size():Int {
        if (cachedSize >= 0) return cachedSize;
        var v:Dynamic = ModSettings.value("inputDisplaySize");
        if (v != null) {
            var n = port.runtime.As3.toInt(v);
            if (SIZES.indexOf(n) >= 0) return cachedSize = n;
        }
        return cachedSize = 100;
    }

    static function set_size(percent:Int):Int {
        cachedSize = SIZES.indexOf(percent) >= 0 ? percent : 100;
        ModSettings.setValue("inputDisplaySize", percent);
        layout();
        return cachedSize;
    }

    static function get_others():Int {
        if (cachedOthers >= 0) return cachedOthers;
        var v:Dynamic = ModSettings.value("inputDisplayOthers");
        if (v == null) {
            return cachedOthers = (ModSettings.flag("inputDisplayOpponents", false) ? 2 : 0);
        }
        var n = port.runtime.As3.toInt(v);
        return cachedOthers = (n < 0 ? 0 : (n > 2 ? 2 : n));
    }

    static function set_others(mode:Int):Int {
        cachedOthers = mode < 0 ? 0 : (mode > 2 ? 2 : mode);
        ModSettings.setValue("inputDisplayOthers", mode);
        var i = order.length - 1;
        while (i >= 0) {
            if (order[i].other) {
                removePanel(order[i]);
            }
            i--;
        }
        layout();
        return cachedOthers;
    }

    static function panelFor(state:Dynamic):Null<InputPanel> {
        for (p in order) {
            if (p.state == state) return p;
        }
        return null;
    }

    static function start():Void {
        if (position == 0 || stage == null || listening) return;
        if (root == null) {
            root = new Sprite();
            root.mouseEnabled = root.mouseChildren = false;
        }
        Layers.put(root, Layers.screens(), stage, true);
        Hooks.inputSampled.add(onSample);
        Hooks.simulationFrame.add(onFrame);
        listening = true;
    }

    static function stop():Void {
        if (listening) {
            Hooks.inputSampled.remove(onSample);
            Hooks.simulationFrame.remove(onFrame);
            listening = false;
        }
        if (root != null) {
            if (root.parent != null) root.parent.removeChild(root);
            root.removeChildren();
        }
        order = [];
        logged = 0;
    }

    static function onSample(state:Dynamic, time:UInt, bits:UInt):Void {
        var device:UInt = port.runtime.As3.toUInt(state.var_8366);
        var p = panelFor(state);
        if (p != null && device != 0 && p.device != device && (p.device == 2) != (device == 2)) {
            removePanel(p);
            p = null;
        }
        if (p == null) {
            if (device == 0) return;
            p = device == 2 ? makePad(state) : makePanel(state, device);
        } else if (p.device != device && device != 0) {
            relabel(p, state, device);
        }
        if (p.pad != null) {
            try {
                var ci:Dynamic = controllerInput(state);
                if (ci != null) {
                    p.pad.poll(ci.mController, shown(p, port.runtime.As3.toUInt(state.mCurrState)));
                }
            } catch (_:Dynamic) {}
        }
    }

    static function onFrame(core:Dynamic):Void {
        if (root != null) {
            root.visible = true;
        }
        if (others > 0) {
            addOthers(core, others == 1);
        }
        for (p in order) {
            if (p.pad == null) {
                paintBits(p, shown(p, port.runtime.As3.toUInt(p.state.mCurrState)));
            }
        }
        if (++dimTick % 4 == 0) {
            dim(core);
        }
    }

    static final BOX_MAT:flash.geom.Matrix = new flash.geom.Matrix();
    static final PANEL_W:Float = 6 * (CELL + GAP) - GAP + PAD * 2;
    static final PANEL_H:Float = 3 * (CELL + GAP) - GAP + PAD * 2 + TITLE;
    static final traceInputEnv:Bool = Sys.getEnv("BH_PORT_TRACE_INPUT") == "1";

    @:access(flash.display.DisplayObject)
    static function dim(core:Dynamic):Void {
        if (root == null || !root.visible || stage == null || order.length == 0) return;
        bodiesSeen.resize(0);
        var bodyCount = 0;
        try {
            var players:Dynamic = core.mEntities;
            var count = players != null ? port.runtime.As3.toInt(players.length) : 0;
            for (i in 0...count) {
                var ent:Dynamic = port.runtime.As3.index(players, i);
                var bodyObj:Dynamic = ent != null && ent.mGfx != null ? ent.mGfx.mTheDO3D : null;
                if (bodyObj != null && Std.isOfType(bodyObj, DisplayObject3D)) {
                    var body:DisplayObject3D = cast bodyObj;
                    if (port.runtime.As3.toBool(body.isActive) && body.parent != null) {
                        var feet:Point = body.localToGlobal(PT_FEET_IN, PT_FEET_OUT);
                        var head:Point = body.localToGlobal(PT_HEAD_IN, PT_HEAD_OUT);
                        var side:Point = body.localToGlobal(PT_SIDE_IN, PT_SIDE_OUT);
                        var half = Math.abs(side.x - feet.x);
                        if (feet.y > head.y && half > 0) {
                            var r = bodyCount < rectPool.length ? rectPool[bodyCount] : null;
                            if (r == null) {
                                r = new Rectangle();
                                rectPool.push(r);
                            }
                            r.setTo(feet.x - half, head.y, half * 2, feet.y - head.y);
                            bodiesSeen.push(r);
                            bodyCount++;
                        }
                    }
                }
            }
        } catch (_:Dynamic) {}
        for (p in order) {
            var box = p.box;
            var m = box.__concatenatedInto(BOX_MAT);
            var x0 = m.tx;
            var y0 = m.ty;
            var x1 = m.a * PANEL_W + m.c * PANEL_H + m.tx;
            var y1 = m.b * PANEL_W + m.d * PANEL_H + m.ty;
            var ax0 = x0 < x1 ? x0 : x1;
            var ax1 = x0 < x1 ? x1 : x0;
            var ay0 = y0 < y1 ? y0 : y1;
            var ay1 = y0 < y1 ? y1 : y0;
            var covered = false;
            for (b in bodiesSeen) {
                if (ax0 < b.x + b.width && ax1 > b.x && ay0 < b.y + b.height && ay1 > b.y) {
                    covered = true;
                    break;
                }
            }
            var targetAlpha = covered ? DIM : 1.0;
            if (box.alpha != targetAlpha) box.alpha = targetAlpha;
        }
    }

    static function sideOf(p:InputPanel):Int {
        try {
            var n = port.runtime.As3.toInt(p.state.mPlayerEnt.mEntID);
            var count = port.runtime.As3.toInt(p.state.owner.mEntities.length);
            var half = Std.int(count / 2);
            return n > (half > 1 ? half : 1) ? 1 : 0;
        } catch (_:Dynamic) {}
        return p.other ? 1 : 0;
    }

    static function addOthers(core:Dynamic, mates:Bool):Void {
        var countOthers = 0;
        for (p in order) if (p.other) countOthers++;
        var players:Dynamic = core != null ? core.mEntities : null;
        if (players == null || countOthers >= MAX_OTHERS) return;
        var len = port.runtime.As3.toInt(players.length);
        var team:UInt = 0;
        if (mates) {
            try {
                if ((port.runtime.As3.toUInt(core.mGameSettings.mFlags) & 1) != 0) {
                    for (i in 0...len) {
                        var ent:Dynamic = port.runtime.As3.index(players, i);
                        if (ent != null) {
                            var ef = port.runtime.As3.toUInt(ent.mEntFlags);
                            if ((ef & LOCAL) != 0 && (ef & BOT) == 0) {
                                team = port.runtime.As3.toUInt(ent.mTeam);
                                break;
                            }
                        }
                    }
                }
            } catch (_:Dynamic) {}
            if (team == 0) return;
        }
        for (i in 0...len) {
            if (countOthers >= MAX_OTHERS) break;
            var legend:Dynamic = port.runtime.As3.index(players, i);
            var state:Dynamic = legend != null ? legend.mPlayerInput : null;
            if (state == null || panelFor(state) != null) continue;
            var flags:UInt = port.runtime.As3.toUInt(legend.mEntFlags);
            if (((flags & LOCAL) != 0 && (flags & BOT) == 0) || (mates && port.runtime.As3.toUInt(legend.mTeam) != team)) {
                continue;
            }
            var p = makePanel(state, 0);
            p.other = true;
            countOthers++;
            Platform.log("input display: " + p.title.text + " panel (" + (mates ? "teammate" : "other player") + "'s inputs)");
        }
    }

    static function shown(p:InputPanel, bits:UInt):UInt {
        if ((bits & (128 | 512)) != (128 | 512)) return bits;
        var lightOnly = false;
        try {
            var state:Dynamic = p.state;
            if (p.device == 1) {
                lightOnly = port.runtime.As3.toBool(state.owner.mKeybindManager.mbLightAttackOnly);
            } else if (p.device == 2) {
                var ci:Dynamic = controllerInput(state);
                lightOnly = ci != null && port.runtime.As3.toBool(ci.mController.mMapping.mbLightAttackOnly);
            } else if (p.device == 3) {
                lightOnly = port.runtime.As3.toBool(state.mRawKeyboardInput.mKeybindManager.mbLightAttackOnly);
            }
        } catch (_:Dynamic) {}
        return lightOnly ? bits : (bits & (~512));
    }

    static function paintBits(p:InputPanel, bits:UInt):Void {
        var changed:UInt = (p.bits ^ bits) & 0x3DF;
        if (changed == 0) return;
        p.bits = bits;
        if (traceInputEnv && logged < 40) {
            logged++;
            Platform.log("input display: " + p.title.text + " shows 0x" + StringTools.hex(bits));
        }
        var caps = p.caps;
        if (caps == null) return;
        for (i in 0...KEYS.length) {
            if ((changed & KEYS[i].bit) != 0) {
                paintCap(caps[i], (bits & KEYS[i].bit) != 0);
            }
        }
    }

    static function makePanel(state:Dynamic, device:UInt):InputPanel {
        var box = new Sprite();
        var w:Float = 6 * (CELL + GAP) - GAP + PAD * 2;
        var h:Float = 3 * (CELL + GAP) - GAP + PAD * 2 + TITLE;
        box.graphics.beginFill(0x000000, 0.55);
        box.graphics.drawRoundRect(0, 0, w, h, 10, 10);
        box.graphics.endFill();
        var title = UiKit.text(box, "", PAD, 2, 11, UiKit.LIGHT, UiKit.BOLD);
        var caps:Array<KeyCap> = [];
        for (i in 0...KEYS.length) {
            var k = KEYS[i];
            var cap = new Sprite();
            cap.x = PAD + k.col * (CELL + GAP);
            cap.y = PAD + TITLE + k.row * (CELL + GAP);
            var bg = new Shape();
            cap.addChild(bg);
            var cw:Float = k.span * CELL + (k.span - 1) * GAP;
            var label = UiKit.text(cap, "", 0, 0, 12, UiKit.WHITE, UiKit.BOLD);
            var action = UiKit.text(cap, k.name, 0, 0, 8, UiKit.GREY, UiKit.BOLD);
            var entry:KeyCap = {sprite: cap, bg: bg, w: cw, label: label, action: action};
            caps.push(entry);
            paintCap(entry, false);
            box.addChild(cap);
        }
        var p:InputPanel = {box: box, title: title, caps: caps, pad: null, bits: 0, device: 0, state: state, other: false};
        order.push(p);
        root.addChild(box);
        relabel(p, state, device);
        layout();
        return p;
    }

    static function makePad(state:Dynamic):InputPanel {
        var pad = new PadDisplay(state);
        var p:InputPanel = {box: pad.box, title: pad.title, caps: null, pad: pad, bits: 0, device: 2, state: state, other: false};
        var name = "CONTROLLER";
        try {
            var ci:Dynamic = controllerInput(state);
            var type:Dynamic = ci != null ? ci.method_7958() : null;
            if (type != null && type.mDisplayName != null && Std.string(type.mDisplayName) != "") {
                name = Std.string(type.mDisplayName).toUpperCase();
            }
        } catch (_:Dynamic) {}
        pad.title.text = slotOf(state) + name;
        order.push(p);
        root.addChild(pad.box);
        layout();
        return p;
    }

    static function removePanel(p:InputPanel):Void {
        var i = order.indexOf(p);
        if (i >= 0) order.splice(i, 1);
        if (p.box.parent != null) p.box.parent.removeChild(p.box);
    }

    static function slotOf(state:Dynamic):String {
        try {
            return "P" + port.runtime.As3.toInt(state.mPlayerEnt.mEntID) + "  ";
        } catch (_:Dynamic) {}
        return "";
    }

    static function relabel(p:InputPanel, state:Dynamic, device:UInt):Void {
        p.device = device;
        if (device != 0) p.other = false;
        var slot = slotOf(state);
        var map:Dynamic = null;
        var pad:Dynamic = null;
        var playStation = false;
        var profile:Int = 0;
        var name = "KEYBOARD";
        try {
            profile = port.runtime.As3.toInt(state.owner.CONTEXT_GAMEPLAY);
            if (device == 1) {
                map = state.owner.mKeybindManager;
            } else if (device == 3) {
                map = state.mRawKeyboardInput.mKeybindManager;
                name = "KEYBOARD 2";
            } else if (device == 0) {
                name = (port.runtime.As3.toUInt(state.mPlayerEnt.mEntFlags) & BOT) != 0 ? "BOT" : "PLAYER";
            } else {
                name = "CONTROLLER";
                var ci:Dynamic = controllerInput(state);
                var type:Dynamic = ci != null ? ci.method_7958() : null;
                if (type != null && type.mDisplayName != null && Std.string(type.mDisplayName) != "") {
                    name = Std.string(type.mDisplayName).toUpperCase();
                }
                pad = ci != null ? ci.mController.mMapping : null;
                playStation = type != null && type.var_15628 != null && StringTools.startsWith(Std.string(type.var_15628), "PS");
            }
        } catch (_:Dynamic) {}
        p.title.text = slot + name;
        var caps = p.caps;
        if (caps == null) return;
        for (i in 0...KEYS.length) {
            var cap = caps[i];
            var k = KEYS[i];
            var key = "";
            if (map != null) {
                var names:Array<String> = [];
                for (second in 0...2) {
                    try {
                        var code = port.runtime.As3.toInt(map.method_950(k.actionId, profile, false, second == 1, false));
                        var name1 = code != 255 ? Std.string(map.GetReadableKey(code)) : "";
                        if (name1.length > 0 && name1 != "null" && names.indexOf(name1) < 0) {
                            names.push(name1);
                        }
                    } catch (_:Dynamic) {}
                }
                key = names.join(" ");
            } else if (pad != null && k.bit >= 16) {
                try {
                    var buttons:Array<Dynamic> = pad.GetButtonList(false, k.bit);
                    if (buttons != null && buttons.length > 0) {
                        var limit = playStation ? 1 : 2;
                        var shownBtns:Array<String> = [];
                        for (bi in 0...Std.int(Math.min(limit, buttons.length))) {
                            var b = Std.string(buttons[bi]);
                            var mapped = playStation ? PS_NAMES.get(b) : null;
                            shownBtns.push(mapped != null ? mapped : b);
                        }
                        key = shownBtns.join(" ");
                    }
                } catch (_:Dynamic) {}
            }
            var label = cap.label;
            var action = cap.action;
            var actionOnly = device == 0;
            if (actionOnly) {
                label.text = "";
                action.visible = true;
            } else if (key.length == 0 || key == "null") {
                label.text = (map != null || (pad != null && k.bit >= 16)) ? "-" : k.name;
                action.visible = label.text == "-";
            } else {
                label.text = key.toUpperCase();
                action.visible = true;
            }
            UiKit.fit(label, cap.w - 4);
            label.x = Math.round((cap.w - label.width) / 2);
            label.y = action.visible ? 3 : Math.round((CELL - label.height) / 2);
            action.x = Math.round((cap.w - action.width) / 2);
            action.y = actionOnly ? Math.round((CELL - action.height) / 2) : CELL - action.height - 1;
            paintCap(cap, (p.bits & k.bit) != 0);
        }
    }

    static function paintCap(cap:KeyCap, on:Bool):Void {
        var bg = cap.bg;
        bg.graphics.clear();
        bg.graphics.beginFill(on ? ON_COLOR : OFF_COLOR, on ? 1.0 : 0.9);
        bg.graphics.drawRoundRect(0, 0, cap.w, CELL, 6, 6);
        bg.graphics.endFill();
        if (cap.label != null) cap.label.textColor = on ? UiKit.NAVY_TEXT : UiKit.WHITE;
        if (cap.action != null) cap.action.textColor = on ? UiKit.NAVY_TEXT : UiKit.GREY;
    }

    static function layout():Void {
        if (root == null || stage == null || order.length == 0) return;
        var scale:Float = size / 100.0;
        for (p in order) {
            p.box.scaleX = scale;
            p.box.scaleY = scale;
        }
        var pos = position;
        if (pos == SPLIT) {
            var left:Float = 12.0;
            var right:Float = stage.stageWidth - 12.0;
            for (p in order) {
                p.box.y = stage.stageHeight - p.box.height - 12.0;
                if (sideOf(p) == 0) {
                    p.box.x = left;
                    left += p.box.width + 8.0;
                }
            }
            var i = order.length - 1;
            while (i >= 0) {
                if (sideOf(order[i]) == 1) {
                    right -= order[i].box.width;
                    order[i].box.x = right;
                    right -= 8.0;
                }
                i--;
            }
        } else {
            var total:Float = -8.0;
            for (p in order) total += p.box.width + 8.0;
            var x:Float = pos == 1 ? 12.0 : (pos == 2 ? Math.round((stage.stageWidth - total) / 2.0) : stage.stageWidth - total - 12.0);
            for (p in order) {
                p.box.x = x;
                p.box.y = stage.stageHeight - p.box.height - 12.0;
                x += p.box.width + 8.0;
            }
        }
        if (root.parent != null && root.parent.getChildIndex(root) != root.parent.numChildren - 1) {
            root.parent.setChildIndex(root, root.parent.numChildren - 1);
        }
    }
}
