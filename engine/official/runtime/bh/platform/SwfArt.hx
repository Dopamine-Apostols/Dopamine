package bh.platform;

import flash.display.DisplayObject;

/**
 * Art from the game's loaded SWFs, by linkage name, whichever SWF exports it. This is what
 * `ApplicationDomain.getDefinition` would build in the domain that loaded that SWF (mod overlays and
 * palettes included), without having to know the file the game keeps it in.
 */
@:access(port.runtime.swf.SwfSymbols)
class SwfArt {
    /** A new instance of symbol `name` stopped on its first frame; null while no loaded SWF exports it, or when it is empty. */
    public static function create(name:String):Null<DisplayObject> {
        if (name == null || name == "") return null;
        try {
            for (entry in port.runtime.swf.SwfSymbols.domains) {
                var symbol = entry.classes.get(name);
                if (symbol == null) continue;
                if (symbol.library.kindOf(symbol.charId) != port.runtime.swf.SwfLibrary.SymbolKind.Sprite) continue;
                var clip = symbol.create();
                clip.stop();
                if (clip.width > 0 && clip.height > 0) return clip;
            }
        } catch (_:Dynamic) {}
        return null;
    }

    /** For the log: whether a loaded SWF exports `name`, and how many SWFs are loaded. */
    public static function describe(name:String):String {
        var found = false;
        var domains = 0;
        try {
            for (entry in port.runtime.swf.SwfSymbols.domains) {
                domains++;
                if (entry.classes.get(name) != null) found = true;
            }
        } catch (_:Dynamic) {}
        return (found ? "exported" : "not exported") + " by the " + port.runtime.swf.SwfLibrary.all.length
            + " loaded SWFs (" + domains + " domains)";
    }
}
