package bh.platform;

import flash.display.CapsStyle;
import flash.display.DisplayObject;
import flash.display.GradientType;
import flash.display.Graphics;
import flash.display.JointStyle;
import flash.display.LineScaleMode;
import flash.display.Shape;
import flash.display.Sprite;
import flash.geom.Matrix;
import flash.text.TextField;

private typedef CmdCap = {
    bit:UInt,
    bg:Shape,
    t:Null<TextField>,
    w:Float,
    angle:Float
};

class PadDisplay {
    public static inline var W:Int = 231;
    public static inline var H:Int = 136;
    static inline var PAD:Int = 6;
    static inline var TITLE:Int = 16;
    static inline var CANVAS_W:Float = 400.0;
    static inline var CANVAS_H:Float = 340.0;
    static inline var SCALE:Float = (H - TITLE - 4) / CANVAS_H;

    static inline var OFF:Int = 0x1A2B3A;
    static inline var ON:Int = UiKit.TEAL;
    static final BUTTONS:Array<String> = ["A", "B", "X", "Y", "LB", "RB", "BACK", "START", "LS", "RS"];
    static final ALL_IDS:Array<String> = [
        "A", "B", "X", "Y", "LB", "RB", "BACK", "START", "LS", "RS",
        "LT", "RT", "UP", "DOWN", "LEFT", "RIGHT", "LSX", "LSY", "RSX", "RSY", "DPAD"
    ];
    static final INIT_VALUES:Array<String> = [
        "A", "B", "X", "Y", "LB", "RB", "BACK", "START", "LS", "RS",
        "LT", "RT", "D0", "D1", "D2", "D3"
    ];
    static final COMMANDS:Array<Array<Dynamic>> = [
        [[1, -90], [2, 90], [4, 180], [8, 0]],
        [[16, "JUMP"]],
        [[128, "LIGHT"], [64, "HEAVY"]],
        [[256, "DODGE"], [512, "THROW"]]
    ];
    static inline var STICK_TRAVEL:Float = 9.0;

    public var box:Sprite;
    public var title:TextField;

    var ids:Map<String, String> = new Map();
    var values:Map<String, Float> = new Map();
    var lit:Map<String, Array<DisplayObject>> = new Map();
    var knobs:Map<String, Sprite> = new Map();
    var padKind:String = "xbox";
    var invertY:Bool = false;
    var bits:UInt = 0;
    var commandCaps:Array<CmdCap> = [];

    public function new(state:Dynamic) {
        box = new Sprite();
        box.graphics.beginFill(0x000000, 0.55);
        box.graphics.drawRoundRect(0, 0, W, H, 10, 10);
        box.graphics.endFill();

        var ci:Dynamic = InputDisplay.controllerInput(state);
        var type:Dynamic = null;
        try {
            type = ci != null ? ci.method_7958() : null;
            padKind = kindOf(type);
            invertY = type != null && port.runtime.As3.toBool(type.mbInvertYAxis);
            if (type != null && type.buttons != null) {
                for (n in ALL_IDS) {
                    var id:Dynamic = port.runtime.As3.imapGet(type.buttons, n);
                    if (id != null) {
                        var s = Std.string(id);
                        if (s.length > 0 && s != "null") ids.set(n, s);
                    }
                }
            }
        } catch (_:Dynamic) {}

        var pad = new Sprite();
        pad.scaleX = pad.scaleY = SCALE;
        pad.x = 2;
        pad.y = TITLE + 2;
        box.addChild(pad);
        draw(pad, PadLooks.layers(padKind));

        title = UiKit.text(box, "", PAD, 2, 11, UiKit.LIGHT, UiKit.BOLD);
        var left:Float = pad.x + Math.ceil(CANVAS_W * SCALE) + 4;
        var rowsH:Float = COMMANDS.length * 12 + (COMMANDS.length - 1) * 4;
        var y:Float = Math.round(TITLE + (H - TITLE - rowsH) / 2);
        for (row in COMMANDS) {
            var x:Float = left;
            for (c in row) {
                var cap = new Sprite();
                var labelVal:Dynamic = c[1];
                var t:Null<TextField> = Std.isOfType(labelVal, String)
                    ? UiKit.text(cap, Std.string(labelVal), 2, 0, 8, UiKit.GREY, UiKit.BOLD)
                    : null;
                var bg = new Shape();
                cap.addChildAt(bg, 0);
                var cw:Float = t != null ? Math.ceil(t.width) + 4 : 14;
                cap.x = x;
                cap.y = y;
                x += cw + 2;
                box.addChild(cap);
                var entry:CmdCap = {
                    bit: port.runtime.As3.toUInt(c[0]),
                    bg: bg,
                    t: t,
                    w: cw,
                    angle: t == null ? port.runtime.As3.toFloat(labelVal) : Math.NaN
                };
                commandCaps.push(entry);
                paintCommand(entry, false);
            }
            y += 16;
        }
        try {
            if (ci != null) poll(ci.mController, 0);
        } catch (_:Dynamic) {}
    }

    static function kindOf(type:Dynamic):String {
        if (type == null) return "xbox";
        var name = Std.string(type.mDisplayName).toLowerCase();
        var style = type.var_15628 != null ? Std.string(type.var_15628) : "";
        if (name.indexOf("ps5") >= 0 || name.indexOf("dualsense") >= 0) return "dualsense";
        if (StringTools.startsWith(style, "PS")) return "dualshock";
        if (style == "SwitchPro") return "switch";
        return "xbox";
    }

    function draw(pad:Sprite, layers:Array<Dynamic>):Void {
        var key:Null<String> = null;
        var g:Null<Graphics> = null;
        for (layer in layers) {
            var on = layer.state == "on";
            var knobName:Null<String> = layer.knob != null ? Std.string(layer.knob) : null;
            var partName:String = on && layer.part != null ? Std.string(layer.part) : "";
            var k = (knobName != null ? knobName : "") + "|" + partName;
            if (k != key) {
                key = k;
                var s = new Shape();
                var parent:Sprite = pad;
                if (knobName != null) {
                    var existing = knobs.get(knobName);
                    if (existing == null) {
                        existing = new Sprite();
                        knobs.set(knobName, existing);
                        pad.addChild(existing);
                    }
                    parent = existing;
                }
                parent.addChild(s);
                if (on) {
                    s.visible = false;
                    var arr = lit.get(partName);
                    if (arr == null) {
                        arr = [];
                        lit.set(partName, arr);
                    }
                    arr.push(s);
                }
                g = s.graphics;
            }
            if (g != null) paint(g, layer);
        }
        for (n in INIT_VALUES) {
            values.set(n, 0.0);
        }
    }

    static function paint(g:Graphics, layer:Dynamic):Void {
        var path = parse(Std.string(layer.d));
        var cmds:Array<Array<Dynamic>> = path.cmds;
        var dx:Float = layer.shadow == true ? 3.0 : 0.0;
        var dy:Float = layer.shadow == true ? 4.0 : 0.0;
        if (layer.stroke != null) {
            g.lineStyle(
                port.runtime.As3.toFloat(layer.lw),
                port.runtime.As3.toInt(layer.stroke),
                1.0,
                false,
                LineScaleMode.NORMAL,
                CapsStyle.ROUND,
                JointStyle.ROUND
            );
        } else {
            g.lineStyle();
        }
        var filled = true;
        if (layer.grad != null) {
            var b:Array<Float> = path.bounds;
            var m = new Matrix();
            m.createGradientBox(Math.max(1.0, b[2] - b[0]), Math.max(1.0, b[3] - b[1]), Math.PI / 2.0, b[0] + dx, b[1] + dy);
            var grad:Array<Dynamic> = layer.grad;
            g.beginGradientFill(
                GradientType.LINEAR,
                [port.runtime.As3.toInt(grad[0]), port.runtime.As3.toInt(grad[1])],
                [1.0, 1.0],
                [0, 255],
                m
            );
        } else if (layer.fill != null) {
            g.beginFill(port.runtime.As3.toInt(layer.fill), layer.alpha != null ? port.runtime.As3.toFloat(layer.alpha) : 1.0);
        } else {
            filled = false;
        }
        for (c in cmds) {
            var op:String = c[0];
            if (op == "M") {
                g.moveTo((c[1] : Float) + dx, (c[2] : Float) + dy);
            } else if (op == "L" || op == "Z") {
                g.lineTo((c[1] : Float) + dx, (c[2] : Float) + dy);
            } else if (op == "C") {
                g.cubicCurveTo(
                    (c[1] : Float) + dx, (c[2] : Float) + dy,
                    (c[3] : Float) + dx, (c[4] : Float) + dy,
                    (c[5] : Float) + dx, (c[6] : Float) + dy
                );
            }
        }
        if (filled) g.endFill();
        g.lineStyle();
    }

    static function parse(d:String):{cmds:Array<Array<Dynamic>>, bounds:Array<Float>} {
        var tokens:Array<String> = [];
        var word = "";
        for (ci in 0...(d.length + 1)) {
            var ch = ci < d.length ? d.charAt(ci) : " ";
            if (ch == " " || ch == "," || ch == "M" || ch == "L" || ch == "C" || ch == "Z") {
                if (word.length > 0) tokens.push(word);
                word = "";
                if (ch != " " && ch != ",") tokens.push(ch);
            } else {
                word += ch;
            }
        }
        var out:Array<Array<Dynamic>> = [];
        var b:Array<Float> = [Math.POSITIVE_INFINITY, Math.POSITIVE_INFINITY, Math.NEGATIVE_INFINITY, Math.NEGATIVE_INFINITY];
        var startX:Float = 0.0;
        var startY:Float = 0.0;
        var i = 0;
        while (i < tokens.length) {
            var t = tokens[i++];
            var n = (t == "M" || t == "L") ? 2 : (t == "C" ? 6 : 0);
            var c:Array<Dynamic> = [t];
            for (j in 0...n) {
                var v = Std.parseFloat(tokens[i++]);
                if (Math.isNaN(v)) v = 0.0;
                c.push(v);
                if ((j & 1) == 0) {
                    if (v < b[0]) b[0] = v;
                    if (v > b[2]) b[2] = v;
                } else {
                    if (v < b[1]) b[1] = v;
                    if (v > b[3]) b[3] = v;
                }
            }
            if (t == "M") {
                startX = c[1];
                startY = c[2];
            } else if (t == "Z") {
                c.push(startX);
                c.push(startY);
            }
            out.push(c);
        }
        return {cmds: out, bounds: b};
    }

    public function poll(controller:Dynamic, commands:UInt):Void {
        var map:Dynamic = null;
        try {
            map = controller != null ? controller.mSampledDownState : null;
        } catch (_:Dynamic) {
            return;
        }
        if (map == null) return;

        for (n in BUTTONS) {
            setPart(n, num(map, n) > 0.3 ? 1.0 : 0.0);
        }
        setPart("LT", Math.round(Math.max(0.0, Math.min(1.0, num(map, "LT"))) * 20.0) / 20.0);
        setPart("RT", Math.round(Math.max(0.0, Math.min(1.0, num(map, "RT"))) * 20.0) / 20.0);

        var d:UInt = 0;
        if (num(map, "UP") >= 0.1) d |= 1;
        if (num(map, "DOWN") >= 0.1) d |= 2;
        if (num(map, "LEFT") >= 0.1) d |= 4;
        if (num(map, "RIGHT") >= 0.1) d |= 8;
        if (ids.exists("DPAD")) {
            var h = num(map, "DPAD");
            d |= h == 0.714 ? 4 : (h == -0.429 ? 8 : (h == -1.0 ? 1 : (h == 0.143 ? 2 : (h == -0.714 ? (1 | 8) : (h == 0.429 ? (4 | 2) : (h == 1.0 ? (1 | 4) : (h == -0.143 ? (2 | 8) : 0)))))));
        }
        for (i in 0...4) {
            setPart("D" + i, (d & (1 << i)) != 0 ? 1.0 : 0.0);
        }
        stickTo("L", num(map, "LSX"), num(map, "LSY"));
        stickTo("R", num(map, "RSX"), num(map, "RSY"));

        var changed:UInt = (bits ^ commands) & 0x3DF;
        if (changed != 0) {
            bits = commands;
            for (c in commandCaps) {
                if ((changed & c.bit) != 0) {
                    paintCommand(c, (commands & c.bit) != 0);
                }
            }
        }
    }

    function num(map:Dynamic, name:String):Float {
        var id = ids.get(name);
        if (id == null) return 0.0;
        var raw:Dynamic = port.runtime.As3.imapGet(map, id);
        if (raw == null) return 0.0;
        var v = port.runtime.As3.toFloat(raw);
        return Math.isNaN(v) ? 0.0 : v;
    }

    function setPart(name:String, v:Float):Void {
        if (values.get(name) == v) return;
        values.set(name, v);
        var list = lit.get(name);
        if (list == null) return;
        for (s in list) {
            s.visible = v > 0.02;
            s.alpha = v;
        }
    }

    function stickTo(side:String, x:Float, y:Float):Void {
        if (invertY) y = -y;
        var knob = knobs.get(side);
        if (knob == null) return;
        var r = Math.sqrt(x * x + y * y);
        if (r > 1.0) {
            x /= r;
            y /= r;
        }
        knob.x = Math.round(x * STICK_TRAVEL);
        knob.y = Math.round(-y * STICK_TRAVEL);
    }

    static function paintCommand(c:CmdCap, on:Bool):Void {
        var bg = c.bg;
        bg.graphics.clear();
        bg.graphics.beginFill(on ? ON : OFF, on ? 1.0 : 0.9);
        bg.graphics.drawRoundRect(0, 0, c.w, 12, 4, 4);
        bg.graphics.endFill();
        if (c.t == null) {
            var a = c.angle * Math.PI / 180.0;
            var cx = c.w / 2.0;
            bg.graphics.beginFill(on ? UiKit.NAVY_TEXT : UiKit.GREY);
            bg.graphics.moveTo(cx + Math.cos(a) * 4.0, 6.0 + Math.sin(a) * 4.0);
            bg.graphics.lineTo(cx + Math.cos(a + 2.4) * 4.0, 6.0 + Math.sin(a + 2.4) * 4.0);
            bg.graphics.lineTo(cx + Math.cos(a - 2.4) * 4.0, 6.0 + Math.sin(a - 2.4) * 4.0);
            bg.graphics.endFill();
            return;
        }
        c.t.textColor = on ? UiKit.NAVY_TEXT : UiKit.GREY;
    }
}
