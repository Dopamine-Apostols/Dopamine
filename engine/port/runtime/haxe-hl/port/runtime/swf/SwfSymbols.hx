package port.runtime.swf;

import openfl.display.MovieClip;
import openfl.system.ApplicationDomain;

class SymbolClass extends hl.BaseType.Class {
    public var library(default, null):SwfLibrary;
    public var charId(default, null):Int;

    public function new(library:SwfLibrary, charId:Int, className:String) {
        var base:hl.BaseType.Class = cast MovieClip;
        __type__ = base.__type__;
        __constructor__ = base.__constructor__;
        __meta__ = null;
        __implementedBy__ = null;
        __name__ = className;
        this.library = library;
        this.charId = charId;
    }

    public static var palettesSet(default, null):Int = 0;

    public function create():MovieClip {
        var clip = MovieClip.fromTimeline(new SwfTimeline(library, library.sprite(charId)));
        var palette = library.palette(__name__);
        if (palette != null) {
            port.runtime.As3.dyn(clip).a = palette.copy();
            palettesSet++;
        }
        return clip;
    }

    var font:openfl.text.Font;

    public function createFont():openfl.text.Font {
        if (font == null && library.kindOf(charId) == SwfLibrary.SymbolKind.Font) {
            var data = library.fontTrueType(charId);
            if (data != null && data.bytes != null) {
                font = openfl.text.Font.fromBytes(openfl.utils.ByteArray.fromBytes(data.bytes));
                if (font != null) {
                    font.fontName = data.name;
                    SwfFonts.note(font, data.advances, data.glyphs);
                }
            }
        }
        return font;
    }
}

private class DomainEntry {
    public var domain:ApplicationDomain;
    public var libraries:Array<SwfLibrary> = [];
    public var overrides:FastStringMap<SymbolClass> = null;
    public var cache:FastStringMap<SymbolClass> = new FastStringMap();

    public function new(domain:ApplicationDomain) {
        this.domain = domain;
    }
}

class SwfSymbols {
    static var domains:Array<DomainEntry> = [];

    public static var registered(default, null):Int = 0;

    public static function domainCount():Int {
        return domains.length;
    }

    public static function register(domain:ApplicationDomain, library:SwfLibrary):Int {
        var entry = entryOf(domain, true);
        if (entry.libraries.indexOf(library) < 0) entry.libraries.push(library);
        var count = 0;
        for (name => _ in library.symbols) {
            if (library.hasSymbol(name)) count++;
        }
        registered += count;
        return count;
    }

    public static function unregister(library:SwfLibrary):Void {
        for (entry in domains) {
            entry.libraries.remove(library);
            var dropCache:Array<String> = null;
            for (name => sym in entry.cache) {
                if (sym.library == library) {
                    if (dropCache == null) dropCache = [];
                    dropCache.push(name);
                }
            }
            if (dropCache != null) for (name in dropCache) entry.cache.remove(name);
            if (entry.overrides != null) {
                var dropOv:Array<String> = null;
                for (name => sym in entry.overrides) {
                    if (sym.library == library) {
                        if (dropOv == null) dropOv = [];
                        dropOv.push(name);
                    }
                }
                if (dropOv != null) for (name in dropOv) entry.overrides.remove(name);
            }
        }
    }

    public static function registerOverlay(domain:ApplicationDomain, baseLibrary:SwfLibrary, modLibrary:SwfLibrary,
            ?allowedSymbols:Map<String, Bool>):Array<String> {
        var entry = entryOf(domain, true);
        if (entry.overrides == null) entry.overrides = new FastStringMap();
        var applied:Array<String> = [];
        for (name => id in modLibrary.symbols) {
            if (allowedSymbols != null && !allowedSymbols.exists(name)) continue;
            if (!modLibrary.hasSymbol(name)) continue;
            var existed = entry.overrides.exists(name) || entry.cache.exists(name);
            var sym = new SymbolClass(modLibrary, id, name);
            entry.overrides.set(name, sym);
            entry.cache.set(name, sym);
            if (!existed) registered++;
            if (baseLibrary != null && modLibrary.kindOf(id) == SwfLibrary.SymbolKind.Sprite) {
                var baseId = baseLibrary.symbols.get(name);
                if (baseId != null && baseLibrary.kindOf(baseId) == SwfLibrary.SymbolKind.Sprite) {
                    baseLibrary.setSpriteOverride(baseId, modLibrary, id);
                }
            }
            applied.push(name);
        }
        return applied;
    }

    static function entryOf(domain:ApplicationDomain, create:Bool):DomainEntry {
        for (entry in domains) {
            if (entry.domain == domain) return entry;
        }
        if (!create) return null;
        var entry = new DomainEntry(domain);
        domains.push(entry);
        return entry;
    }

    static function findInEntry(entry:DomainEntry, name:String):SymbolClass {
        if (entry.overrides != null) {
            var ov = entry.overrides.get(name);
            if (ov != null) return ov;
        }
        var hit = entry.cache.get(name);
        if (hit != null) return hit;
        for (lib in entry.libraries) {
            var id = lib.symbols.get(name);
            if (id != null && lib.hasSymbol(name)) {
                var sym = new SymbolClass(lib, id, name);
                entry.cache.set(name, sym);
                return sym;
            }
        }
        return null;
    }

    public static function find(domain:ApplicationDomain, name:String):SymbolClass {
        if (domain == null) return null;
        var inherited = find(domain.parentDomain == domain ? null : domain.parentDomain, name);
        if (inherited != null) return inherited;
        var entry = entryOf(domain, false);
        return entry == null ? null : findInEntry(entry, name);
    }

    public static function findAny(name:String):SymbolClass {
        for (entry in domains) {
            var sym = findInEntry(entry, name);
            if (sym != null) return sym;
        }
        return null;
    }

    public static function hasAny(name:String):Bool {
        return findAny(name) != null;
    }

    public static var fonts(default, null):Int = 0;
    public static var fontMs(default, null):Float = 0;

    public static function fontOf(font:Dynamic):Dynamic {
        if (Std.isOfType(font, SymbolClass)) {
            var start = Sys.time();
            var instance = (font : SymbolClass).createFont();
            fontMs += (Sys.time() - start) * 1000;
            if (instance != null) fonts++;
            return instance;
        }
        return font;
    }

    public static function resolve(domain:ApplicationDomain, name:String):Class<Dynamic> {
        var symbol = find(domain, name);
        if (symbol != null) return cast symbol;
        return Type.resolveClass(name);
    }
}
