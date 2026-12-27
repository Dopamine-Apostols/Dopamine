package port.runtime;

import lime.graphics.cairo.Cairo;
import lime.graphics.cairo.CairoGlyph;

class TextPaths {
    public static var mode:String = switch (Sys.getEnv("BH_PORT_TEXT_PATHS")) {
        case null | "": "normal";
        case value: value;
    };
    public static var drawn(default, null):Int = 0;

    public static function show(cairo:Cairo, font:Dynamic, size:Float, glyphs:Array<CairoGlyph>, advanced:Bool):Bool {
        if (mode == "none" || (advanced && mode != "all")) return false;
        var outlines = port.runtime.swf.SwfFonts.outlines(font);
        if (outlines == null) return false;
        var scale = size / port.runtime.swf.SwfFont.UNITS_PER_EM;
        var antialias = cairo.antialias;
        var rule = cairo.fillRule;
        RasterRelease.shiftFill(cairo, 1);
        cairo.newPath();
        for (glyph in glyphs) {
            var index = glyph.index;
            if (index < 0 || index >= outlines.length) continue;
            var ox = glyph.x, oy = glyph.y;
            var gObj = outlines[index];
            if (gObj == null) continue;
            var nc = gObj.contourCount();
            var pOff = gObj.pointsOffset();
            for (ci in 0...nc) {
                var n = gObj.contourLength(ci);
                if (n < 2) {
                    pOff += n * 4;
                    continue;
                }
                var cx = ox + gObj.pointXAt(pOff) * scale, cy = oy - gObj.pointYAt(pOff) * scale;
                cairo.moveTo(cx, cy);
                var i = 1;
                while (i <= n) {
                    var iOff = pOff + (i % n) * 4;
                    if (gObj.pointOnAt(iOff)) {
                        cx = ox + gObj.pointXAt(iOff) * scale;
                        cy = oy - gObj.pointYAt(iOff) * scale;
                        cairo.lineTo(cx, cy);
                        i++;
                    } else {
                        var qOff = pOff + ((i + 1) % n) * 4;
                        var px = ox + gObj.pointXAt(iOff) * scale, py = oy - gObj.pointYAt(iOff) * scale;
                        var qx = ox + gObj.pointXAt(qOff) * scale, qy = oy - gObj.pointYAt(qOff) * scale;
                        cairo.curveTo(cx + (px - cx) * 2 / 3, cy + (py - cy) * 2 / 3, qx + (px - qx) * 2 / 3,
                            qy + (py - qy) * 2 / 3, qx, qy);
                        cx = qx;
                        cy = qy;
                        i += 2;
                    }
                }
                cairo.closePath();
                pOff += n * 4;
            }
        }
        cairo.antialias = RasterRelease.fillAntialias;
        cairo.fillRule = WINDING;
        cairo.fill();
        RasterRelease.shiftFill(cairo, -1);
        cairo.antialias = antialias;
        cairo.fillRule = rule;
        drawn++;
        return true;
    }
}
