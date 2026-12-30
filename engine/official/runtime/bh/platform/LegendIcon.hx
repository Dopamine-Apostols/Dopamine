package bh.platform;

import flash.display.DisplayObject;
import flash.display.Sprite;

/**
 * A legend's avatar fitted in a `size` x `size` box at the origin of `view`: the game's own roster
 * portrait (`art`). The SWF holding it may not be loaded yet when a panel is drawn: `placeholder` then
 * stands in, and the icon retries a few times a second until the art shows up or a few seconds have passed.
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
        if (this.portraitName == "") {
            if (!reported.exists("")) {
                reported.set("", true);
                Platform.log("legend portrait unavailable: the legend has no portrait name");
            }
            return;
        }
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
        var clip = art(portraitName, portraitFile);
        if (clip == null) return false;
        var b = clip.getBounds(clip);
        if (b == null || b.width <= 0 || b.height <= 0) return false;
        var sc = Math.min(size / b.width, size / b.height);
        clip.scaleX = sc;
        clip.scaleY = sc;
        clip.x = Math.round((size - b.width * sc) * 0.5 - b.x * sc);
        clip.y = Math.round((size - b.height * sc) * 0.5 - b.y * sc);
        if (placeholder != null && placeholder.parent == view) view.removeChild(placeholder);
        view.addChild(clip);
        resolved = true;
        return true;
    }

    /**
     * The legend's portrait art, or null while the game has not loaded it. `portraitName` is the hero type's
     * `mPortrait` (`a_Roster_Pose_Cassidy`); the icon the game shows is the `M` variant of that symbol, which
     * lives in UI_Icons.swf. It is taken from whichever loaded SWF exports it, because the SWF file name
     * read off the hero type is not reliable; the full pose and RankedStats' image-table lookup come after.
     */
    public static function art(portraitName:String, portraitFile:String):Null<DisplayObject> {
        if (portraitName == null || portraitName == "") return null;
        for (name in symbolNames(portraitName)) {
            var clip = SwfArt.create(name);
            if (clip != null) return clip;
        }
        return RankedStats.portrait(portraitName, portraitFile);
    }

    static function symbolNames(portraitName:String):Array<String> {
        var names = [portraitName + "M"];
        // A bare legend name ("Cassidy") rather than the symbol: the roster poses follow that pattern.
        if (!StringTools.startsWith(portraitName, "a_")) names.push("a_Roster_Pose_" + portraitName + "M");
        names.push(portraitName);
        return names;
    }

    static function poll():Void {
        if (pending.length == 0) {
            if (hooked) {
                Hooks.frameStarting.remove(poll);
                hooked = false;
            }
            return;
        }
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
        if (pending.length == 0 && hooked) {
            Hooks.frameStarting.remove(poll);
            hooked = false;
        }
    }

    /** One log line per portrait the game never provided, so a missing avatar can be traced in boot.txt. */
    static function report(icon:LegendIcon):Void {
        if (reported.exists(icon.portraitName)) return;
        reported.set(icon.portraitName, true);
        var name = icon.portraitName + "M";
        Platform.log("legend portrait unavailable: " + name + ", " + SwfArt.describe(name)
            + (icon.portraitFile != "" ? "; hero SWF field " + icon.portraitFile : "; no hero SWF field"));
    }
}
