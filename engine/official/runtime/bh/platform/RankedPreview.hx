package bh.platform;

import flash.display.DisplayObject;
import flash.display.DisplayObjectContainer;
import flash.geom.Point;

/**
 * Ranked 1v1 & 2v2 loading screens: stat panels beside the 1v1 legend cards or compact team bars
 * above the 2v2 team cards (the vanilla cards stay untouched). The panels live in the screen's own
 * clip, so they follow its scale and leave with it.
 */
class RankedPreview {
    public static inline var SETTING = "rankedPreview";

    /** The vanilla screen mirrors its two cards around this x (ScreenMatchPreviewRanked1v1's layout). */
    static inline var CENTER_X:Float = 577;
    /** Width of a legend card's frame, used if the card positions ever stop being mirrored. */
    static inline var CARD_W:Float = 232.8;
    static inline var GAP:Float = 39;
    static inline var EDGE_MARGIN:Float = 12;
    static inline var HEADER_BOTTOM:Float = 72;
    static inline var MIN_SCALE:Float = 0.55;
    static inline var FADE_MS:Float = 220;

    static var screen:Dynamic = null;
    static var preview:Dynamic = null;
    static var isTeamScreen = false;
    static var panels:Array<RankedPanel> = [];
    static var lines:Array<RankedLine> = [];
    static var fadeStart:Int = -1;
    static var generation:Int = 0;
    static var ticking = false;

    public static var enabled(get, set):Bool;

    public static function init():Void {
        Hooks.rankedPreviewShown.add(onShown);
        Hooks.rankedPreviewCleared.add(onCleared);
    }

    static function get_enabled():Bool {
        return ModSettings.flag(SETTING, true);
    }

    static function set_enabled(on:Bool):Bool {
        ModSettings.setFlag(SETTING, on);
        Platform.log("ranked preview " + (on ? "on" : "off"));
        if (!on) clear();
        return on;
    }

    static function onShown(s:Dynamic):Void {
        if (s == null || !enabled) return;
        var card:Dynamic = s.mMatchPreviewCard;
        if (card == null) return;
        if (s == screen && card == preview && panels.length == 2) {
            layout();
            return;
        }
        clear();
        var holder:DisplayObjectContainer = s.panelClip;
        if (holder == null) return;
        var mode2v2 = Std.isOfType(s, ScreenMatchPreviewRanked2v2);
        var core:Dynamic = s.owner;
        var left:RankedLine;
        var right:RankedLine;
        if (mode2v2) {
            var quad = teams(s, card);
            if (quad == null) return;
            left = RankedStats.fromTeamPreview(core, quad[0], quad[1]);
            right = RankedStats.fromTeamPreview(core, quad[2], quad[3]);
        } else {
            var pair = players(s, card);
            if (pair == null) return;
            left = RankedStats.fromPreview(core, pair[0]);
            right = RankedStats.fromPreview(core, pair[1]);
        }
        left.opponentElo = right.elo;
        right.opponentElo = left.elo;

        screen = s;
        preview = card;
        isTeamScreen = mode2v2;
        lines = [left, right];
        panels = [new RankedPanel(left), new RankedPanel(right)];
        for (panel in panels) {
            panel.box.alpha = 0;
            holder.addChild(panel.box);
        }
        fadeStart = -1;
        layout();
        if (!ticking) {
            Hooks.frameStarting.add(onFrame);
            ticking = true;
        }

        Platform.log("ranked preview: " + describe(left) + " vs " + describe(right));
        var ticket = ++generation;
        ask(left, right, ticket);
        ask(right, left, ticket);
        for (panel in panels) panel.refresh();
    }

    /** Asks the API for what the game did not send about `line`, then redraws both panels (stale answers are dropped). */
    static function ask(line:RankedLine, other:RankedLine, ticket:Int):Void {
        if (line.complete() || (line.userId <= 0 && (!line.isTeam || line.teammateId <= 0))) return;
        RankedStats.fetch(line, function():Void {
            if (ticket != generation) return;
            line.opponentElo = other.elo;
            other.opponentElo = line.elo;
            for (panel in panels) panel.refresh();
        });
    }

    static function describe(line:RankedLine):String {
        var who = line.isTeam ? ("team " + line.userId + "+" + line.teammateId) : ("player " + line.userId);
        return who + " elo " + line.elo + (line.complete() ? " (game data)" : " (asking the API)");
    }

    /** Same left/right choice as the vanilla 1v1 screen: the local player first, on the left card. */
    static function players(s:Dynamic, card:Dynamic):Null<Array<Dynamic>> {
        var list:Dynamic = card.playerList;
        if (list == null || port.runtime.As3.toInt(list.length) < 2) return null;
        var first:Dynamic = port.runtime.As3.index(list, 0);
        var second:Dynamic = port.runtime.As3.index(list, 1);
        if (first == null || second == null) return null;
        if (port.runtime.As3.toUInt(first.userID) != port.runtime.As3.toUInt(s.owner.var_14924)) {
            var swap = first;
            first = second;
            second = swap;
        }
        return [first, second];
    }

    /** Same team grouping as ScreenMatchPreviewRanked2v2: local player + teammate on left, opponents on right. */
    static function teams(s:Dynamic, card:Dynamic):Null<Array<Dynamic>> {
        var list:Dynamic = card.playerList;
        var len = list != null ? port.runtime.As3.toInt(list.length) : 0;
        if (len < 4) return null;
        var localId = port.runtime.As3.toUInt(s.owner.var_14924);
        var p1:Dynamic = null;
        for (i in 0...len) {
            var p:Dynamic = port.runtime.As3.index(list, i);
            if (p != null && port.runtime.As3.toUInt(p.userID) == localId) {
                p1 = p;
                break;
            }
        }
        if (p1 == null) p1 = port.runtime.As3.index(list, 0);
        if (p1 == null) return null;
        var p2:Dynamic = null;
        var p3:Dynamic = null;
        var p4:Dynamic = null;
        var t1 = port.runtime.As3.toUInt(p1.team);
        for (i in 0...len) {
            var p:Dynamic = port.runtime.As3.index(list, i);
            if (p == null || p == p1) continue;
            if (port.runtime.As3.toUInt(p.team) == t1 && p2 == null) p2 = p;
            else if (p3 == null) p3 = p;
            else if (p4 == null) p4 = p;
        }
        if (p2 == null || p3 == null || p4 == null) return null;
        return [p1, p2, p3, p4];
    }

    static function onCleared(s:Dynamic):Void {
        if (screen != null && (s == null || s == screen)) clear();
    }

    static function clear():Void {
        generation++;
        for (panel in panels) {
            if (panel.box.parent != null) panel.box.parent.removeChild(panel.box);
        }
        panels = [];
        lines = [];
        screen = null;
        preview = null;
        isTeamScreen = false;
        fadeStart = -1;
        if (ticking) {
            Hooks.frameStarting.remove(onFrame);
            ticking = false;
        }
    }

    static function onFrame():Void {
        if (screen == null || panels.length < 2) return;
        if (!port.runtime.As3.toBool(screen.isActive) || screen.mMatchPreviewCard != preview) {
            clear();
            return;
        }
        layout();
        var shown = cardShown(screen.mPlayerPreview1) && cardShown(screen.mPlayerPreview2)
            && (!isTeamScreen || (cardShown(screen.mPlayerPreview3) && cardShown(screen.mPlayerPreview4)));
        if (!shown) {
            fadeStart = -1;
            for (panel in panels) panel.box.alpha = 0;
            return;
        }
        var now = port.runtime.As3.getTimer();
        if (fadeStart < 0) fadeStart = now;
        var t = (now - fadeStart) / FADE_MS;
        var alpha = t >= 1 ? 1.0 : (t <= 0 ? 0.0 : t);
        for (panel in panels) {
            if (panel.box.alpha != alpha) panel.box.alpha = alpha;
        }
    }

    static function cardShown(card:Dynamic):Bool {
        return card != null && port.runtime.As3.toBool(card.mbActive);
    }

    /** Beside each 1v1 card, or centered above each 2v2 team's pair of cards. */
    static function layout():Void {
        if (screen == null || panels.length < 2) return;
        var holder:DisplayObjectContainer = screen.panelClip;
        var first:DisplayObject = screen.mPlayerPreview1 != null ? screen.mPlayerPreview1.mComponentMovieClip : null;
        var second:DisplayObject = screen.mPlayerPreview2 != null ? screen.mPlayerPreview2.mComponentMovieClip : null;
        if (holder == null || holder.stage == null || first == null || second == null) return;
        if (isTeamScreen) {
            var third:DisplayObject = screen.mPlayerPreview3 != null ? screen.mPlayerPreview3.mComponentMovieClip : null;
            var fourth:DisplayObject = screen.mPlayerPreview4 != null ? screen.mPlayerPreview4.mComponentMovieClip : null;
            if (third == null || fourth == null) return;
            var cardW = CARD_W * (first.scaleX > 0 ? first.scaleX : 0.9);
            var leftSpan = (second.x + cardW) - first.x;
            var rightSpan = (fourth.x + cardW) - third.x;
            var teamW = Math.min(leftSpan, rightSpan);
            var availH = first.y - HEADER_BOTTOM - 6;
            var scale = Math.min(1.0, Math.min(teamW / RankedPanel.TEAM_WIDTH, availH / RankedPanel.TEAM_HEIGHT));
            var fits = scale >= MIN_SCALE;
            var y = first.y - RankedPanel.TEAM_HEIGHT * scale - 8;
            var leftX = first.x + (leftSpan - RankedPanel.TEAM_WIDTH * scale) / 2;
            var rightX = third.x + (rightSpan - RankedPanel.TEAM_WIDTH * scale) / 2;
            place(panels[0], fits, scale, leftX, y);
            place(panels[1], fits, scale, rightX, y);
            return;
        }
        var cardW = CENTER_X * 2 - first.x - second.x;
        if (cardW < 180 || cardW > 300) cardW = CARD_W;
        var stage = holder.stage;
        var topLeft = holder.globalToLocal(new Point(0, 0));
        var bottomRight = holder.globalToLocal(new Point(stage.stageWidth, stage.stageHeight));
        var room = Math.min(first.x - topLeft.x, bottomRight.x - (second.x + cardW)) - EDGE_MARGIN;
        var scale = Math.min(1.0, room / (RankedPanel.WIDTH + GAP));
        var fits = scale >= MIN_SCALE;
        var leftX = first.x - (GAP + RankedPanel.WIDTH) * scale;
        var rightX = second.x + cardW + GAP * scale;
        place(panels[0], fits, scale, leftX, first.y);
        place(panels[1], fits, scale, rightX, first.y);
    }

    static function place(panel:RankedPanel, fits:Bool, scale:Float, x:Float, y:Float):Void {
        var box = panel.box;
        if (box.visible != fits) box.visible = fits;
        if (!fits) return;
        if (box.scaleX != scale) {
            box.scaleX = scale;
            box.scaleY = scale;
        }
        if (box.x != x) box.x = x;
        if (box.y != y) box.y = y;
    }
}
