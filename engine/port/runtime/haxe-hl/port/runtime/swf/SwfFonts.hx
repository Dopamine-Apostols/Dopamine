package port.runtime.swf;

import port.runtime.swf.SwfFont.FontPart;

class LazyFontRef {
    public var library:SwfLibrary;
    public var fontId:Int;
    public var tag:SwfLibrary.TagRef;
    public var zoneTag:SwfLibrary.TagRef;

    public function new(library:SwfLibrary, fontId:Int, tag:SwfLibrary.TagRef) {
        this.library = library;
        this.fontId = fontId;
        this.tag = tag;
        this.zoneTag = null;
    }
}

class FontMeta {
    public var name:String;
    public var bold:Bool;
    public var italic:Bool;

    public function new(name:String, bold:Bool, italic:Bool) {
        this.name = name;
        this.bold = bold;
        this.italic = italic;
    }
}

class SwfFonts {
    static var parts = new Map<String, Array<FontPart>>();
    static var codes = new Map<String, Map<Int, Bool>>();
    static var exact = new haxe.ds.ObjectMap<Dynamic, Array<Float>>();
    static var shapes = new haxe.ds.ObjectMap<Dynamic, Array<SwfFont.Glyph>>();
    static var byName = new Map<String, openfl.text.Font>();
    static var lazyRefs = new Map<String, Array<LazyFontRef>>();
    static var metaByName = new Map<String, FontMeta>();

    public static var layout(default, null) = new Map<String, FontData>();

    public static var built(default, null):Int = 0;
    public static var buildMs(default, null):Float = 0;

    public static var zones(default, null) = new Map<String, Map<Int, Array<Float>>>();

    public static function addLazy(name:String, bold:Bool, italic:Bool, library:SwfLibrary, fontId:Int, tag:SwfLibrary.TagRef):LazyFontRef {
        if (!metaByName.exists(name)) metaByName.set(name, new FontMeta(name, bold, italic));
        var ref = new LazyFontRef(library, fontId, tag);
        // If this family was already materialized on demand, merge immediately; otherwise defer until first use.
        if (layout.exists(name)) {
            materializeRef(name, ref);
            return ref;
        }
        var list = lazyRefs.get(name);
        if (list == null) lazyRefs.set(name, list = []);
        list.push(ref);
        return ref;
    }

    public static function attachZonesLazy(name:String, ref:LazyFontRef, zoneTag:SwfLibrary.TagRef):Void {
        if (ref == null) return;
        ref.zoneTag = zoneTag;
        if (layout.exists(name) && !lazyRefs.exists(name)) {
            var part = try SwfFont.parse(ref.library.reader(ref.tag)) catch (_:Dynamic) null;
            if (part != null) addZones(name, part.codes, ref.library.reader(zoneTag));
        }
    }

    public static function unregisterLibrary(library:SwfLibrary):Void {
        if (library == null) return;
        var empty:Array<String> = null;
        for (name => list in lazyRefs) {
            var i = list.length;
            while (--i >= 0) if (list[i].library == library) list.splice(i, 1);
            if (list.length == 0) {
                if (empty == null) empty = [];
                empty.push(name);
            }
        }
        if (empty != null) for (name in empty) lazyRefs.remove(name);
    }

    public static function getLayout(name:String):Null<FontData> {
        if (name == null) return null;
        var pending = lazyRefs.get(name);
        if (pending != null) {
            lazyRefs.remove(name);
            materializeFamily(name, pending);
        }
        return layout.get(name);
    }

    /** Pre-warm embedded font families once after boot so menu transitions never stall parsing DefineFont3. */
    public static function prewarmUiFonts():Void {
        var lowRam = Sys.getEnv("BH_PORT_LOW_RAM") == "1";
        var names = [for (k in lazyRefs.keys()) k];
        for (name in names) {
            var pending = lazyRefs.get(name);
            if (pending == null) continue;
            if (lowRam) {
                var totalBytes = 0;
                for (ref in pending) totalBytes += ref.tag != null ? ref.tag.length : 0;
                if (totalBytes > 262144) continue;
            }
            lazyRefs.remove(name);
            materializeFamily(name, pending);
        }
    }

    public static function hasLayout(name:String):Bool {
        return name != null && (layout.exists(name) || lazyRefs.exists(name));
    }

    public static function enumerateMeta():Array<FontMeta> {
        var names = new Map<String, FontMeta>();
        for (k => m in metaByName) names.set(k, m);
        for (k => d in layout) if (!names.exists(k)) names.set(k, new FontMeta(d.name, d.bold, d.italic));
        var keys = [for (k in names.keys()) k];
        keys.sort(Reflect.compare);
        return [for (k in keys) names.get(k)];
    }

    static function materializeFamily(name:String, pending:Array<LazyFontRef>):Void {
        var added = false;
        for (ref in pending) {
            if (materializeRef(name, ref, true)) added = true;
        }
        if (added) register(name);
    }

    static function materializeRef(name:String, ref:LazyFontRef, deferRegister:Bool = false):Bool {
        var r = try ref.library.reader(ref.tag) catch (_:Dynamic) null;
        if (r == null) return false;
        var added = false;
        var partCodes = addInternal(name, r, deferRegister, function(a) added = a);
        if (partCodes != null && ref.zoneTag != null) {
            var zr = try ref.library.reader(ref.zoneTag) catch (_:Dynamic) null;
            if (zr != null) addZones(name, partCodes, zr);
        }
        return added;
    }

    public static function addZones(name:String, codes:Array<Int>, r:SwfReader):Void {
        var map = zones.get(name);
        if (map == null) zones.set(name, map = new Map());
        inline function f16(h:Int):Float return (h & 1023) * Math.pow(2, ((h >> 10) & 31) - 26);
        r.u16();
        r.u8();
        var i = 0;
        while (r.pos < r.end && i < codes.length) {
            var count = r.u8();
            var values = [];
            for (_ in 0...count) {
                values.push(f16(r.u16()));
                values.push(f16(r.u16()));
            }
            var mask = r.u8() & 3;
            if (mask != 0 && values.length >= 4 && !map.exists(codes[i])) map.set(codes[i], [values[0], values[2]]);
            i++;
        }
    }

    public static function add(name:String, r:SwfReader):Array<Int> {
        return addInternal(name, r, false, null);
    }

    static function addInternal(name:String, r:SwfReader, deferRegister:Bool, onAdded:Null<Bool->Void>):Array<Int> {
        var part = try SwfFont.parse(r) catch (_:Dynamic) null;
        if (part == null) return null;
        if (!metaByName.exists(name)) metaByName.set(name, new FontMeta(name, part.bold, part.italic));
        var known = codes.get(name);
        if (known == null) {
            known = new Map();
            codes.set(name, known);
            parts.set(name, []);
        }
        var adds = false;
        for (code in part.codes) {
            if (!known.exists(code)) {
                known.set(code, true);
                adds = true;
            }
        }
        if (adds) {
            parts.get(name).push(part);
            if (!deferRegister) register(name);
        }
        if (onAdded != null) onAdded(adds);
        return part.codes;
    }

    public static function addPart(name:String, part:SwfFont.FontPart):Void {
        if (!metaByName.exists(name)) metaByName.set(name, new FontMeta(name, part.bold, part.italic));
        var known = new Map<Int, Bool>();
        for (code in part.codes) known.set(code, true);
        codes.set(name, known);
        parts.set(name, [part]);
        register(name);
    }

    static function register(name:String):Void {
        var current = byName.get(name);
        var started = Sys.time();
        var wantTtf = #if openfl true #else false #end;
        var m = SwfFont.merged(name, parts.get(name), wantTtf);
        var first = parts.get(name)[0];
        var data = new FontData(name, first.ascent, first.descent, first.leading, first.bold, first.italic);
        data.ascentEm = first.ascentEm;
        data.descentEm = first.descentEm;
        for (i in 0...m.codes.length) data.index.set(m.codes[i], i);
        data.glyphs = m.glyphs.length > m.codes.length ? m.glyphs.slice(1) : m.glyphs;
        data.advances = m.advances.slice(1);
        layout.set(name, data);
        if (!wantTtf || m.bytes == null) return;
        var font = openfl.text.Font.fromBytes(openfl.utils.ByteArray.fromBytes(m.bytes));
        if (font == null) return;
        font.fontName = name;
        if (current != null) {
            exact.remove(current);
            shapes.remove(current);
        }
        exact.set(font, m.advances);
        shapes.set(font, m.glyphs);
        byName.set(name, font);
        built++;
        buildMs += (Sys.time() - started) * 1000;
    }

    public static function find(name:String):openfl.text.Font {
        return name == null ? null : byName.get(name);
    }

    public static function note(font:Dynamic, advances:Array<Float>, ?glyphs:Array<SwfFont.Glyph>):Void {
        if (font != null && advances != null) exact.set(font, advances);
        if (font != null && glyphs != null) shapes.set(font, glyphs);
    }

    public static inline function outlines(font:Dynamic):Array<SwfFont.Glyph> {
        return font == null ? null : shapes.get(font);
    }

    public static inline function advances(font:Dynamic):Array<Float> {
        return font == null ? null : exact.get(font);
    }

    public static inline function twipAdvance(pixels:Float):Float {
        return Math.ffloor(pixels * 20 + 1e-7) / 20;
    }
}

class FontData {
    public var name:String;
    public var index = new Map<Int, Int>();
    public var glyphs:Array<SwfFont.Glyph> = [];
    public var advances:Array<Float> = [];
    public var ascent:Int;
    public var descent:Int;
    public var leading:Int;
    public var bold:Bool;
    public var italic:Bool;
    public var ascentEm:Float = -1;
    public var descentEm:Float = -1;

    public function new(name, ascent, descent, leading, bold, italic) {
        this.name = name;
        this.ascent = ascent;
        this.descent = descent;
        this.leading = leading;
        this.bold = bold;
        this.italic = italic;
    }
}
