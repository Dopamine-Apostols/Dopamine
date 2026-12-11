package bh.platform;

import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.geom.ColorTransform;

typedef CoachProfile = {
    name:String,
    portrait:String,
    portraitFile:String
};

/**
 * Animated Coach portrait & speech card (defaults to Lin Fei, selectable across legends).
 * Uses LegendIcon + procedural frame-rate-independent reaction animations.
 */
class CoachWidget {
    public static inline var DEFAULT_COACH:String = "Lin Fei";

    static var currentName:Null<String> = null;
    static var cachedCoaches:Null<Array<CoachProfile>> = null;

    public var view(default, null):Sprite;
    var portraitWrap:Sprite;
    var fxLayer:Sprite;
    var badgeLayer:Sprite;
    var bubbleLayer:Sprite;

    var profile:CoachProfile;
    var idleT:Float = 0.0;
    var animT:Float = 0.0;
    var animActive:Bool = false;
    var animRating:String = "";
    var baseX:Float = 0.0;
    var baseY:Float = 0.0;
    var boxSize:Float = 76.0;

    public static function selectedCoachName():String {
        if (currentName != null && currentName != "") return currentName;
        #if (sys && !eval)
        try {
            var p = haxe.io.Path.join([GameReviewStore.baseDir(), "coach.txt"]);
            if (sys.FileSystem.exists(p)) {
                var s = StringTools.trim(sys.io.File.getContent(p));
                if (s != "") {
                    currentName = s;
                    return s;
                }
            }
        } catch (_:Dynamic) {}
        #end
        currentName = DEFAULT_COACH;
        return currentName;
    }

    public static function setSelectedCoach(name:String):Void {
        if (name == null || StringTools.trim(name) == "") return;
        currentName = StringTools.trim(name);
        #if (sys && !eval)
        try {
            var dir = GameReviewStore.baseDir();
            if (!sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
            sys.io.File.saveContent(haxe.io.Path.join([dir, "coach.txt"]), currentName);
        } catch (_:Dynamic) {}
        #end
    }

    public static function cycleCoach(delta:Int):CoachProfile {
        var list = allCoaches();
        if (list.length == 0) return resolveProfile(DEFAULT_COACH);
        var cur = selectedCoachName().toLowerCase();
        var idx = 0;
        for (i in 0...list.length) {
            if (list[i].name.toLowerCase() == cur) {
                idx = i;
                break;
            }
        }
        var next = (idx + delta % list.length + list.length) % list.length;
        setSelectedCoach(list[next].name);
        return list[next];
    }

    public static function allCoaches():Array<CoachProfile> {
        if (cachedCoaches != null && cachedCoaches.length > 0) return cachedCoaches;
        var out:Array<CoachProfile> = [];
        var seen = new Map<String, Bool>();
        #if !eval
        try {
            var heroes:Dynamic = HeroType.gHeroTypesList;
            if (heroes != null) {
                var len = port.runtime.As3.toInt(heroes.length);
                for (i in 0...len) {
                    var h:Dynamic = port.runtime.As3.index(heroes, i);
                    if (h == null) continue;
                    var dn = h.mDisplayName != null ? StringTools.trim(Std.string(h.mDisplayName)) : "";
                    var pt = h.mPortrait != null ? StringTools.trim(Std.string(h.mPortrait)) : "";
                    if (dn == "" || pt == "" || seen.exists(dn.toLowerCase())) continue;
                    seen.set(dn.toLowerCase(), true);
                    out.push({name: dn, portrait: pt, portraitFile: ""});
                }
            }
        } catch (_:Dynamic) {}
        #end
        if (out.length == 0) {
            out.push({name: DEFAULT_COACH, portrait: "a_Roster_Pose_LinFei", portraitFile: ""});
        } else {
            out.sort(function(a:CoachProfile, b:CoachProfile):Int {
                var aDef = a.name.toLowerCase() == DEFAULT_COACH.toLowerCase();
                var bDef = b.name.toLowerCase() == DEFAULT_COACH.toLowerCase();
                if (aDef != bDef) return aDef ? -1 : 1;
                return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0);
            });
        }
        cachedCoaches = out;
        return out;
    }

    public static function resolveProfile(?name:String):CoachProfile {
        var target = (name != null && name != "") ? name : selectedCoachName();
        var low = target.toLowerCase();
        for (c in allCoaches()) {
            if (c.name.toLowerCase() == low) return c;
        }
        return allCoaches()[0];
    }

    public static function ratingColor(rating:String):Int {
        return switch (rating) {
            case GameReviewAnalyzer.R_BRILLIANT: UiKit.CYAN;
            case GameReviewAnalyzer.R_BEST: 0x5CE67E;
            case GameReviewAnalyzer.R_EXCELLENT: UiKit.TEAL;
            case GameReviewAnalyzer.R_GOOD: UiKit.SOFT;
            case GameReviewAnalyzer.R_INACCURACY: UiKit.YELLOW;
            case GameReviewAnalyzer.R_MISTAKE: UiKit.ORANGE;
            case GameReviewAnalyzer.R_BLUNDER: UiKit.TEAM_RED;
            default: UiKit.CAPTION;
        };
    }

    public function new(size:Float = 76.0) {
        boxSize = size;
        view = new Sprite();
        fxLayer = new Sprite();
        portraitWrap = new Sprite();
        badgeLayer = new Sprite();
        bubbleLayer = new Sprite();
        view.addChild(fxLayer);
        view.addChild(portraitWrap);
        view.addChild(badgeLayer);
        view.addChild(bubbleLayer);
        profile = resolveProfile();
        rebuildPortrait();
    }

    public function refreshCoach():CoachProfile {
        profile = resolveProfile();
        rebuildPortrait();
        return profile;
    }

    public function currentCoach():CoachProfile {
        return profile;
    }

    function rebuildPortrait():Void {
        while (portraitWrap.numChildren > 0) portraitWrap.removeChildAt(0);
        portraitWrap.graphics.clear();

        UiKit.plate(portraitWrap.graphics, 0, 0, boxSize, boxSize, UiKit.WELL, 0.92, 10, 3);
        portraitWrap.graphics.lineStyle(2, UiKit.CYAN, 0.7);
        UiKit.cutRect(portraitWrap.graphics, 0, 0, boxSize, boxSize, 10);
        portraitWrap.graphics.lineStyle();

        var pad = 6.0;
        var icon = new LegendIcon(profile.portrait, profile.portraitFile, boxSize - pad * 2);
        icon.view.x = pad;
        icon.view.y = pad;
        portraitWrap.addChild(icon.view);
        baseX = 0.0;
        baseY = 0.0;
    }

    public function triggerReaction(rating:String):Void {
        animRating = rating != null ? rating : "";
        animT = 0.0;
        animActive = animRating != "";
        drawBadge();
    }

    public function setSpeech(
        title:String,
        line:String,
        rating:String = "",
        maxW:Float = 380.0,
        isOpening:Bool = false
    ):Void {
        while (bubbleLayer.numChildren > 0) bubbleLayer.removeChildAt(0);
        bubbleLayer.graphics.clear();

        var bx = boxSize + 14.0;
        var bh = Math.max(boxSize, 74.0);
        var accent = rating != "" ? ratingColor(rating) : UiKit.CYAN;

        UiKit.well(bubbleLayer.graphics, bx, 0, maxW, bh, 9, 0.86);
        bubbleLayer.graphics.beginFill(accent, 1.0);
        bubbleLayer.graphics.drawRect(bx, 8, 4, bh - 16);
        bubbleLayer.graphics.endFill();

        var hdrX = bx + 14.0;
        var coachTag = profile.name.toUpperCase();
        var tagW = UiKit.chip(bubbleLayer, coachTag, hdrX, 18, UiKit.PANEL, 18, false, UiKit.CYAN);
        var cx = hdrX + tagW + 6.0;
        if (isOpening) {
            cx += UiKit.chip(bubbleLayer, "OPENING", cx, 18, UiKit.YELLOW, 18, false, UiKit.INK) + 6.0;
        }
        if (rating != "") {
            var lbl = GameReviewAnalyzer.badgeFor(rating) + " " + GameReviewAnalyzer.labelFor(rating);
            cx += UiKit.chip(bubbleLayer, lbl, cx, 18, accent, 18, false, UiKit.INK) + 6.0;
        }
        if (title != null && title != "") {
            var rem = maxW - (cx - bx) - 10;
            if (rem > 40) {
                var tTf = UiKit.textAt(bubbleLayer, title.toUpperCase(), 0, 18, 11.5, UiKit.WHITE, UiKit.HEAVY, rem);
                tTf.x = cx;
            }
        }

        var msg = line != null ? line : "";
        var msgSize = maxW >= 440.0 ? 14.5 : 12.5;
        var msgY = maxW >= 440.0 ? 33.0 : 34.0;
        var tf = UiKit.text(bubbleLayer, msg, hdrX, msgY, msgSize, UiKit.SOFT, UiKit.STRONG, maxW - 24);
        tf.wordWrap = true;
        tf.width = maxW - 24;
        tf.height = bh - 36;
    }

    function drawBadge():Void {
        while (badgeLayer.numChildren > 0) badgeLayer.removeChildAt(0);
        badgeLayer.graphics.clear();
        if (animRating == "") return;
        var col = ratingColor(animRating);
        var sym = GameReviewAnalyzer.badgeFor(animRating);
        var cx = boxSize - 6.0;
        var cy = 8.0;
        badgeLayer.graphics.beginFill(col, 1.0);
        badgeLayer.graphics.drawCircle(cx, cy, 12);
        badgeLayer.graphics.endFill();
        badgeLayer.graphics.lineStyle(2, UiKit.WHITE, 0.95);
        badgeLayer.graphics.drawCircle(cx, cy, 12);
        badgeLayer.graphics.lineStyle();
        UiKit.textAt(badgeLayer, sym, cx, cy, 12, UiKit.INK, UiKit.HEAVY);
    }

    public function tick(dt:Float):Void {
        if (dt <= 0 || dt > 0.2) dt = 0.016;
        idleT += dt;
        var px = baseX;
        var py = baseY + Math.sin(idleT * 2.4) * 1.5;
        var rot = 0.0;
        var sc = 1.0;

        fxLayer.graphics.clear();
        try portraitWrap.transform.colorTransform = new ColorTransform() catch (_:Dynamic) {}

        if (animActive) {
            animT += dt;
            var dur = 0.95;
            if (animT >= dur) {
                animActive = false;
            } else {
                var decay = 1.0 - (animT / dur);
                switch (animRating) {
                    case GameReviewAnalyzer.R_BRILLIANT, GameReviewAnalyzer.R_BEST:
                        py -= Math.abs(Math.sin(animT * 11.0)) * 9.0 * decay;
                        sc = 1.0 + 0.08 * Math.sin(animT * 9.0) * decay;
                        var col = ratingColor(animRating);
                        fxLayer.graphics.lineStyle(2, col, 0.65 * decay);
                        fxLayer.graphics.drawCircle(boxSize * 0.5, boxSize * 0.5, boxSize * 0.54 + animT * 18.0);
                        fxLayer.graphics.lineStyle();
                        UiKit.diamond(fxLayer.graphics, -6, 12 - animT * 14, 4.5 * decay, col);
                        UiKit.diamond(fxLayer.graphics, boxSize + 6, 16 - animT * 12, 4.0 * decay, UiKit.WHITE);
                    case GameReviewAnalyzer.R_EXCELLENT, GameReviewAnalyzer.R_GOOD:
                        py += Math.sin(animT * 8.0) * 4.0 * decay;
                        rot = Math.sin(animT * 7.0) * 3.0 * decay;
                    case GameReviewAnalyzer.R_INACCURACY, GameReviewAnalyzer.R_MISTAKE:
                        rot = Math.sin(animT * 15.0) * 5.0 * decay;
                    case GameReviewAnalyzer.R_BLUNDER:
                        px += Math.sin(animT * 42.0) * 6.5 * decay;
                        var flash = 0.35 * decay;
                        try portraitWrap.transform.colorTransform = new ColorTransform(1.0, 1.0 - flash, 1.0 - flash, 1.0, Std.int(90 * flash), 0, 0, 0) catch (_:Dynamic) {}
                    default:
                }
            }
        }

        portraitWrap.x = px - (sc - 1.0) * boxSize * 0.5;
        portraitWrap.y = py - (sc - 1.0) * boxSize * 0.5;
        portraitWrap.scaleX = sc;
        portraitWrap.scaleY = sc;
        portraitWrap.rotation = rot;
    }
}
