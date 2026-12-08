package bh.platform;

import flash.display.Bitmap;
import flash.display.BitmapData;
import flash.display.GradientType;
import flash.display.Graphics;
import flash.display.Sprite;
import flash.events.MouseEvent;
import flash.geom.Matrix;
import flash.text.Font;
import flash.text.TextField;
import flash.text.TextFieldAutoSize;
import flash.text.TextFormat;

/**
 * Shared look of the DopamineBH panels, taken from Brawlhalla's own menus (issue #22):
 * slanted plates, hard drop shadows, white/cyan/yellow buttons, BMG Bespoke Sans for
 * titles and numbers, BMG Author for small labels. Sizes are in the caller's design units.
 */
class UiKit {
    // Legacy colours, still used by the panels outside the issue #22 scope.
    public static inline var TEAL:Int = 0x4FE3D0;
    public static inline var WHITE:Int = 0xFFFFFF;
    public static inline var GREY:Int = 0x7F8C99;
    public static inline var LIGHT:Int = 0xC8D2DC;
    public static inline var NAVY_TEXT:Int = 0x0B2336;

    // Palette (issue #22 style guide).
    public static inline var ARENA:Int = 0x1468C2;
    public static inline var NIGHT:Int = 0x093A7C;
    public static inline var PANEL:Int = 0x0B2F63;
    public static inline var PANEL_TOP:Int = 0x0E3A7C;
    public static inline var PANEL_BOTTOM:Int = 0x08265A;
    public static inline var CONSOLE:Int = 0x061633;
    public static inline var CYAN:Int = 0x3EF0CF;
    public static inline var PINK:Int = 0xFF3E9A;
    public static inline var YELLOW:Int = 0xFFD21F;
    public static inline var ORANGE:Int = 0xFF8C1A;
    public static inline var TEAM_RED:Int = 0xF2264B;
    public static inline var TEAM_BLUE:Int = 0x3BA0FF;
    public static inline var TEAM_BLUE_PLATE:Int = 0x1F7FE0;
    public static inline var INK:Int = 0x0B2552;
    public static inline var CAPTION:Int = 0xA9C6F0;
    public static inline var SOFT:Int = 0xD6E6FF;
    public static inline var DIM:Int = 0x7F96BD;
    public static inline var WELL:Int = 0x04163A;
    public static inline var WELL_ALPHA:Float = 0.6;
    public static inline var CELL_OFF:Int = 0x061C42;
    public static inline var BAR_OFF:Int = 0x06214A;
    public static inline var EDGE:Int = 0x7CB8FF;
    public static inline var EDGE_ALPHA:Float = 0.28;
    public static inline var SHADOW:Int = 0x031434;
    public static inline var SHADOW_ALPHA:Float = 0.55;
    public static inline var KEY_FACE:Int = 0xE6EBF3;
    public static inline var KEY_EDGE:Int = 0xA3AFC4;
    public static inline var KEY_TEXT:Int = 0x22304C;

    // Fonts: Bespoke Sans for titles, buttons and numbers; Author for descriptions.
    public static inline var BOLD = "BMG Bespoke Sans Bold";
    public static inline var HEAVY = "BMG Bespoke Sans Extrabold";
    public static inline var MEDIUM = "BMG Author Medium";
    public static inline var STRONG = "BMG Author Bold";

    /** Horizontal offset of a slanted edge per unit of height (skewX(-14deg) in the mockup). */
    public static inline var SKEW:Float = 0.25;

    static var fontsChecked = false;
    static var gameFonts = false;
    static var embedded:Map<String, Bool> = new Map();

    static function fontsReady():Bool {
        if (!fontsChecked) {
            fontsChecked = true;
            try {
                var list:Array<Dynamic> = Font.enumerateFonts(false);
                if (list != null) {
                    for (f in list) {
                        if (f == null || f.fontName == null) continue;
                        embedded.set(f.fontName, true);
                        if (f.fontName == BOLD) gameFonts = true;
                    }
                }
            } catch (_:Dynamic) {}
        }
        return gameFonts;
    }

    /** The font to ask for: a missing heavy or strong weight falls back to the regular game font. */
    static function resolveFont(font:String):String {
        if (embedded.exists(font)) return font;
        return isAuthor(font) ? MEDIUM : BOLD;
    }

    static inline function isAuthor(font:String):Bool {
        return font == MEDIUM || font == STRONG;
    }

    public static function text(
        parent:Sprite,
        s:String,
        x:Float,
        y:Float,
        size:Float,
        color:Int,
        font:String,
        width:Float = 0,
        center:Bool = false
    ):TextField {
        var t = new TextField();
        t.selectable = false;
        t.mouseEnabled = false;
        t.embedFonts = fontsReady();
        t.defaultTextFormat = new TextFormat(t.embedFonts ? resolveFont(font) : "_sans", size, color, !t.embedFonts && !isAuthor(font));
        t.autoSize = TextFieldAutoSize.LEFT;
        if (width > 0) {
            t.multiline = true;
            t.wordWrap = true;
            t.width = width;
        }
        t.text = s;
        t.x = center ? x - t.width / 2 : x;
        t.y = y;
        parent.addChild(t);
        return t;
    }

    public static function fit(t:TextField, width:Float):TextField {
        var s = t.text;
        while (t.width > width && s.length > 1) {
            s = s.substr(0, s.length - 1);
            t.text = s + "...";
        }
        return t;
    }

    /** Text whose box is centred on (cx, cy), shrunk with "..." to maxWidth when given. */
    public static function textAt(
        parent:Sprite,
        s:String,
        cx:Float,
        cy:Float,
        size:Float,
        color:Int,
        font:String,
        maxWidth:Float = 0
    ):TextField {
        var t = text(parent, s, 0, 0, size, color, font);
        if (maxWidth > 0) fit(t, maxWidth);
        t.x = Math.round(cx - t.width / 2);
        t.y = Math.round(cy - t.height / 2);
        return t;
    }

    // ------------------------------------------------------------------ shapes

    /** Parallelogram: top-left and bottom-right corners pulled in by `cut`. */
    public static function slant(g:Graphics, x:Float, y:Float, w:Float, h:Float, color:Int, alpha:Float = 1.0, cut:Float = 8.0):Void {
        g.beginFill(color, alpha);
        g.moveTo(x + cut, y);
        g.lineTo(x + w, y);
        g.lineTo(x + w - cut, y + h);
        g.lineTo(x, y + h);
        g.lineTo(x + cut, y);
        g.endFill();
    }

    /** Slanted plate with a hard drop shadow `shadow` units down and right. */
    public static function plate(g:Graphics, x:Float, y:Float, w:Float, h:Float, color:Int, alpha:Float = 1.0, cut:Float = 8.0,
            shadow:Float = 3.5):Void {
        if (shadow > 0) slant(g, x + shadow, y + shadow, w, h, SHADOW, SHADOW_ALPHA, cut);
        slant(g, x, y, w, h, color, alpha, cut);
    }

    /** Polygon with the top-right and bottom-left corners cut at 45°. */
    public static function cutRect(g:Graphics, x:Float, y:Float, w:Float, h:Float, cut:Float):Void {
        g.moveTo(x, y);
        g.lineTo(x + w - cut, y);
        g.lineTo(x + w, y + cut);
        g.lineTo(x + w, y + h);
        g.lineTo(x + cut, y + h);
        g.lineTo(x, y + h - cut);
        g.lineTo(x, y);
    }

    /** Main panel: blue vertical gradient, thin light edge, two cut corners and a hard shadow. */
    public static function panel(g:Graphics, x:Float, y:Float, w:Float, h:Float, cut:Float = 15.0, shadow:Float = 4.0,
            alpha:Float = 0.95):Void {
        if (shadow > 0) {
            g.beginFill(SHADOW, SHADOW_ALPHA);
            cutRect(g, x + shadow, y + shadow, w, h, cut);
            g.endFill();
        }
        var m = new Matrix();
        m.createGradientBox(Math.max(1.0, w), Math.max(1.0, h), Math.PI / 2.0, x, y);
        g.lineStyle(1.5, EDGE, EDGE_ALPHA);
        g.beginGradientFill(GradientType.LINEAR, [PANEL_TOP, PANEL_BOTTOM], [alpha, alpha], [0, 255], m);
        cutRect(g, x, y, w, h, cut);
        g.endFill();
        g.lineStyle();
    }

    /** Darker inset area inside a panel (stat grids, list rows). */
    public static function well(g:Graphics, x:Float, y:Float, w:Float, h:Float, cut:Float = 8.0, alpha:Float = WELL_ALPHA):Void {
        slant(g, x, y, w, h, WELL, alpha, cut);
    }

    public static function diamond(g:Graphics, cx:Float, cy:Float, r:Float, color:Int):Void {
        g.beginFill(color, 1.0);
        g.moveTo(cx, cy - r);
        g.lineTo(cx + r, cy);
        g.lineTo(cx, cy + r);
        g.lineTo(cx - r, cy);
        g.lineTo(cx, cy - r);
        g.endFill();
    }

    /** Upward triangle marking the better value of a row. */
    public static function upMark(g:Graphics, cx:Float, cy:Float, size:Float, color:Int):Void {
        g.beginFill(color, 1.0);
        g.moveTo(cx, cy - size * 0.5);
        g.lineTo(cx + size * 0.55, cy + size * 0.45);
        g.lineTo(cx - size * 0.55, cy + size * 0.45);
        g.lineTo(cx, cy - size * 0.5);
        g.endFill();
    }

    /** Row of skewed segments (rank progress, ratings). */
    public static function segments(g:Graphics, x:Float, y:Float, w:Float, h:Float, count:Int, filled:Int, on:Int = CYAN,
            off:Int = BAR_OFF, gap:Float = 3.5):Void {
        if (count <= 0) return;
        var cut = h * SKEW;
        var segW = (w - gap * (count - 1)) / count;
        for (i in 0...count) {
            slant(g, x + i * (segW + gap), y, segW, h, i < filled ? on : off, 1.0, cut);
        }
    }

    /** Skewed bar filled to `frac` (0..1). */
    public static function meter(g:Graphics, x:Float, y:Float, w:Float, h:Float, frac:Float, on:Int = CYAN, off:Int = BAR_OFF):Void {
        var f = frac < 0 ? 0.0 : (frac > 1 ? 1.0 : frac);
        var cut = h * SKEW;
        slant(g, x, y, w, h, off, 1.0, cut);
        if (f > 0.005) slant(g, x, y, Math.max(cut * 2, w * f), h, on, 1.0, cut);
    }

    // ------------------------------------------------------------------ controls

    /** Width a slanted button needs for `label` at `size`, with side padding. */
    public static function buttonWidth(label:String, size:Float, pad:Float):Float {
        var probe = new Sprite();
        var t = text(probe, label, 0, 0, size, WHITE, HEAVY);
        return Math.round(t.width + pad * 2);
    }

    /**
     * Slanted button: white (secondary), yellow (main action) or cyan (active tab, drawn with a pink
     * offset shadow). The returned sprite is clickable when `onClick` is given.
     */
    public static function button(
        parent:Sprite,
        label:String,
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        fill:Int = WHITE,
        size:Float = 16,
        onClick:Null<Void->Void> = null,
        active:Bool = false,
        textColor:Int = INK
    ):Sprite {
        var b = new Sprite();
        b.x = x;
        b.y = y;
        var cut = h * 0.23;
        var g = b.graphics;
        if (active) {
            slant(g, 4.5, 4.0, w, h, PINK, 1.0, cut);
            slant(g, 0, 0, w, h, CYAN, 1.0, cut);
        } else {
            plate(g, 0, 0, w, h, fill, 1.0, cut, 3.5);
        }
        textAt(b, label, w / 2, h / 2, size, active ? INK : textColor, HEAVY, w - cut * 2 - 6);
        if (onClick != null) {
            b.buttonMode = true;
            b.useHandCursor = true;
            b.mouseChildren = false;
            b.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                if (e != null && e.stopPropagation != null) e.stopPropagation();
                onClick();
            });
        }
        parent.addChild(b);
        return b;
    }

    /**
     * Light key cap as the game draws input hints. Special labels: "UPDOWN" draws two arrows,
     * "LEFTRIGHT" two horizontal arrows. Returns the cap's width.
     */
    public static function keyCap(parent:Sprite, label:String, x:Float, y:Float, h:Float = 19.0):Float {
        var cap = new Sprite();
        cap.x = x;
        cap.y = y;
        parent.addChild(cap);
        var arrows = label == "UPDOWN" || label == "LEFTRIGHT";
        var t:Null<TextField> = arrows ? null : text(cap, label, 0, 0, h * 0.55, KEY_TEXT, HEAVY);
        var w = Math.max(h, arrows ? h * 1.25 : Math.round(t.width + h * 0.5));
        var g = cap.graphics;
        g.beginFill(KEY_EDGE, 1.0);
        g.drawRoundRect(0, 0, w, h, 5, 5);
        g.endFill();
        g.beginFill(KEY_FACE, 1.0);
        g.drawRoundRect(0, 0, w, h - 2, 5, 5);
        g.endFill();
        if (t != null) {
            t.x = Math.round((w - t.width) / 2);
            t.y = Math.round((h - 2 - t.height) / 2);
        } else {
            var a = h * 0.2;
            var cy = (h - 2) / 2;
            if (label == "UPDOWN") {
                arrow(g, w / 2 - a * 1.1, cy, a, true);
                arrow(g, w / 2 + a * 1.1, cy, a, false);
            } else {
                arrowSide(g, w / 2 - a * 1.1, cy, a, true);
                arrowSide(g, w / 2 + a * 1.1, cy, a, false);
            }
        }
        return w;
    }

    static function arrow(g:Graphics, cx:Float, cy:Float, a:Float, up:Bool):Void {
        var d = up ? -1.0 : 1.0;
        g.beginFill(KEY_TEXT, 1.0);
        g.moveTo(cx, cy + d * a * 1.3);
        g.lineTo(cx + a, cy + d * a * 0.1);
        g.lineTo(cx + a * 0.35, cy + d * a * 0.1);
        g.lineTo(cx + a * 0.35, cy - d * a * 1.3);
        g.lineTo(cx - a * 0.35, cy - d * a * 1.3);
        g.lineTo(cx - a * 0.35, cy + d * a * 0.1);
        g.lineTo(cx - a, cy + d * a * 0.1);
        g.lineTo(cx, cy + d * a * 1.3);
        g.endFill();
    }

    static function arrowSide(g:Graphics, cx:Float, cy:Float, a:Float, left:Bool):Void {
        var d = left ? -1.0 : 1.0;
        g.beginFill(KEY_TEXT, 1.0);
        g.moveTo(cx + d * a * 1.3, cy);
        g.lineTo(cx + d * a * 0.1, cy - a);
        g.lineTo(cx + d * a * 0.1, cy + a);
        g.lineTo(cx + d * a * 1.3, cy);
        g.endFill();
    }

    /**
     * Dark slanted strip of key hints, e.g. [["[ ]", "TABS"], ["ESC", "BACK"]].
     * The strip ends at x when `alignRight`, starts at x otherwise. Returns the strip.
     */
    public static function hints(parent:Sprite, items:Array<Array<String>>, x:Float, y:Float, alignRight:Bool = true,
            h:Float = 30.0):Sprite {
        var strip = new Sprite();
        parent.addChild(strip);
        var capH = h * 0.62;
        var size = h * 0.42;
        var cx = h * 0.5;
        for (i in 0...items.length) {
            var kw = keyCap(strip, items[i][0], cx, (h - capH) / 2, capH);
            cx += kw + h * 0.22;
            var t = text(strip, items[i][1], cx, 0, size, WHITE, HEAVY);
            t.y = Math.round((h - t.height) / 2);
            cx += t.width + (i < items.length - 1 ? h * 0.6 : h * 0.5);
        }
        var g = strip.graphics;
        slant(g, 0, 0, cx, h, WELL, 0.62, h * 0.18);
        strip.x = Math.round(alignRight ? x - cx : x);
        strip.y = Math.round(y);
        return strip;
    }

    /** Slanted status chip: `textColor` text on `color`, with a leading dot when `dot`. Returns its width. */
    public static function chip(parent:Sprite, label:String, x:Float, y:Float, color:Int, h:Float = 20.0, dot:Bool = false,
            textColor:Int = INK):Float {
        var s = new Sprite();
        s.x = x;
        s.y = y;
        parent.addChild(s);
        var size = h * 0.55;
        var left = dot ? h * 0.9 : h * 0.45;
        var t = text(s, label, left, 0, size, textColor, HEAVY);
        t.y = Math.round((h - t.height) / 2);
        var w = Math.round(left + t.width + h * 0.5);
        var g = s.graphics;
        slant(g, 0, 0, w, h, color, 1.0, h * 0.22);
        if (dot) {
            g.beginFill(textColor, 1.0);
            g.drawCircle(h * 0.5, h / 2, h * 0.14);
            g.endFill();
        }
        return w;
    }

    /**
     * Player / team name plate: red (left) or blue (right). Before the name, the avatar of the legend
     * played when `portrait` is given (the white diamond stands in while the game loads the art),
     * otherwise the white diamond.
     */
    public static function namePlate(parent:Sprite, name:String, x:Float, y:Float, w:Float, h:Float, color:Int, size:Float,
            centered:Bool = true, portrait:String = "", portraitFile:String = ""):Sprite {
        var s = new Sprite();
        s.x = x;
        s.y = y;
        parent.addChild(s);
        var cut = h * 0.23;
        plate(s.graphics, 0, 0, w, h, color, 1.0, cut, 3.5);
        var t = text(s, name, 0, 0, size, WHITE, HEAVY);
        var r = h * 0.17;
        var withAvatar = portrait != null && portrait != "";
        var markW = withAvatar ? avatarSize(h) : r * 2;
        fit(t, w - cut * 2 - markW - h * 0.9);
        var total = markW + h * 0.27 + t.width;
        var start = centered ? (w - total) / 2 : cut + h * 0.4;
        if (withAvatar) {
            var mark = new Sprite();
            diamond(mark.graphics, markW / 2, markW / 2, r, WHITE);
            var avatar = new LegendIcon(portrait, portraitFile, markW, mark);
            avatar.view.x = Math.round(start);
            avatar.view.y = Math.round((h - markW) / 2);
            s.addChild(avatar.view);
        } else {
            diamond(s.graphics, start + r, h / 2, r, WHITE);
        }
        t.x = Math.round(start + markW + h * 0.27);
        t.y = Math.round((h - t.height) / 2);
        return s;
    }

    /** Side of the legend avatar in a name plate `h` tall. */
    public static function avatarSize(h:Float):Float {
        return Math.round(h * 0.86);
    }

    /** Extra plate width the avatar takes compared with the diamond, for plates sized to their name. */
    public static function avatarExtra(h:Float):Float {
        return avatarSize(h) - h * 0.34;
    }

    // ------------------------------------------------------------------ backgrounds

    /**
     * Menu background drawn in code (the press-kit art cannot ship): arena blue to teal, darker
     * edges, and with `torn` the white and cyan shards of the vanilla menu screens.
     */
    static var artCache:Map<String, Null<BitmapData>> = new Map();

    /**
        Local arena art from `ui-assets/` (press-kit material, never committed), which
        `dopamine.py run` exposes through DOPAMINE_UI_DIR: `background-shapes.png` with the torn
        shards, `background.png` without. Null when absent, so callers draw `background()`.
        Each file is decoded once.
    **/
    public static function backgroundArt(shapes:Bool):Null<BitmapData> {
        var name = shapes ? "background-shapes.png" : "background.png";
        if (artCache.exists(name)) return artCache.get(name);
        var art:Null<BitmapData> = null;
        var dir = Sys.getEnv("DOPAMINE_UI_DIR");
        if (dir != null && dir != "") {
            var path = haxe.io.Path.join([dir, name]);
            if (sys.FileSystem.exists(path)) art = BitmapData.fromFile(path);
        }
        artCache.set(name, art);
        return art;
    }

    /** Scales and centres `bmp` so it fills a w x h area, cropping the overflow (CSS "cover"). **/
    public static function cover(bmp:Bitmap, w:Float, h:Float):Void {
        var data = bmp.bitmapData;
        if (data == null || data.width <= 0 || data.height <= 0) return;
        var s = Math.max(w / data.width, h / data.height);
        bmp.scaleX = s;
        bmp.scaleY = s;
        bmp.x = Math.round((w - data.width * s) * 0.5);
        bmp.y = Math.round((h - data.height * s) * 0.5);
    }

    public static function background(g:Graphics, w:Float, h:Float, torn:Bool = false):Void {
        var m = new Matrix();
        m.createGradientBox(w, h, Math.PI * 0.18, 0, 0);
        g.beginGradientFill(GradientType.LINEAR, [0x0A4FA8, ARENA, 0x0F8FC4, 0x1CC4C6], [1.0, 1.0, 1.0, 1.0], [0, 90, 190, 255], m);
        g.drawRect(0, 0, w, h);
        g.endFill();
        var v = new Matrix();
        v.createGradientBox(w, h, Math.PI / 2.0, 0, 0);
        g.beginGradientFill(GradientType.LINEAR, [NIGHT, NIGHT, NIGHT], [0.35, 0.0, 0.3], [0, 128, 255], v);
        g.drawRect(0, 0, w, h);
        g.endFill();
        if (!torn) return;
        shards(g, w, h, [
            0.54, 0.0, 0.62, 0.08, 0.66, 0.035, 0.73, 0.1, 0.78, 0.04, 0.86, 0.12, 0.9, 0.06, 1.0, 0.2, 1.0, 0.0
        ], CYAN, 0.85);
        shards(g, w, h, [
            0.58, 0.0, 0.64, 0.05, 0.7, 0.02, 0.76, 0.07, 0.83, 0.02, 0.9, 0.09, 0.96, 0.05, 1.0, 0.11, 1.0, 0.0
        ], WHITE, 0.9);
        shards(g, w, h, [
            0.0, 0.76, 0.05, 0.82, 0.03, 0.87, 0.12, 0.9, 0.2, 0.88, 0.26, 0.94, 0.38, 0.92, 0.46, 1.0, 0.0, 1.0
        ], CYAN, 0.85);
        shards(g, w, h, [
            0.0, 0.86, 0.06, 0.9, 0.04, 0.94, 0.14, 0.95, 0.22, 0.93, 0.3, 0.98, 0.36, 1.0, 0.0, 1.0
        ], WHITE, 0.9);
    }

    static function shards(g:Graphics, w:Float, h:Float, pts:Array<Float>, color:Int, alpha:Float):Void {
        g.beginFill(color, alpha);
        g.moveTo(pts[0] * w, pts[1] * h);
        var i = 2;
        while (i + 1 < pts.length) {
            g.lineTo(pts[i] * w, pts[i + 1] * h);
            i += 2;
        }
        g.lineTo(pts[0] * w, pts[1] * h);
        g.endFill();
    }
}
