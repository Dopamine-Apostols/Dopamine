package bh.platform;

import flash.display.DisplayObject;
import flash.display.Sprite;

/**
 * A legend's avatar fitted in a `size` x `size` box at the origin of `view`: the game's own portrait art
 * (RankedStats.portrait). The game loads that art lazily, so it may not be there yet when a panel is
 * drawn: `placeholder` then stands in, and the icon retries a few times a second until the art shows
 * up or a few seconds have passed.
 */
class LegendIcon {
    static inline var RETRY_MS:Int = 250;
    static inline var GIVE_UP_MS:Int = 8000;
    static inline var MAX_PENDING:Int = 64;

    static var pending:Array<LegendIcon> = [];
    static var hooked:Bool = false;
    static var lastPoll:Int = 0;
    static var reported:Map<String, Bool> = new Map();

    public var view(default, null):Sprite;
    /** True once the portrait art is shown. */
    public var resolved(default, null):Bool = false;

    var portraitName:String;
    var portraitFile:String;
    var size:Float;
    var placeholder:Null<DisplayObject>;
    var since:Int = 0;

    public function new(portraitName:String, portraitFile:String, size:Float, placeholder:Null<DisplayObject> = null) {
        view = new Sprite();
        this.portraitName = portraitName != null ? portraitName : "";
        this.portraitFile = portraitFile != null ? portraitFile : "";
        this.size = size;
        if (tryShow()) return;
        this.placeholder = placeholder;
        if (placeholder != null) view.addChild(placeholder);
        if (this.portraitName == "") return;
        since = port.runtime.As3.getTimer();
        if (pending.length >= MAX_PENDING) pending.shift();
        pending.push(this);
        if (!hooked) {
            hooked = true;
            Hooks.frameStarting.add(poll);
        }
    }

    function tryShow():Bool {
        if (portraitName == "") return false;
        var art = RankedStats.portrait(portraitName, portraitFile);
        if (art == null) return false;
        var b = art.getBounds(art);
        if (b == null || b.width <= 0 || b.height <= 0) return false;
        var sc = Math.min(size / b.width, size / b.height);
        art.scaleX = sc;
        art.scaleY = sc;
        art.x = Math.round((size - b.width * sc) * 0.5 - b.x * sc);
        art.y = Math.round((size - b.height * sc) * 0.5 - b.y * sc);
        if (placeholder != null && placeholder.parent == view) view.removeChild(placeholder);
        view.addChild(art);
        resolved = true;
        return true;
    }

    static function poll():Void {
        if (pending.length == 0) return;
        var now = port.runtime.As3.getTimer();
        if (now - lastPoll < RETRY_MS) return;
        lastPoll = now;
        var i = pending.length;
        while (i-- > 0) {
            var icon = pending[i];
            if (icon.tryShow()) {
                pending.splice(i, 1);
            } else if (now - icon.since > GIVE_UP_MS) {
                pending.splice(i, 1);
                report(icon);
            }
        }
    }

    /** One log line per portrait the game never provided, so a missing avatar can be traced in boot.txt. */
    static function report(icon:LegendIcon):Void {
        if (reported.exists(icon.portraitName)) return;
        reported.set(icon.portraitName, true);
        Platform.log("legend portrait unavailable: " + icon.portraitName + "M"
            + (icon.portraitFile != "" ? " (" + icon.portraitFile + ")" : ""));
    }
}
