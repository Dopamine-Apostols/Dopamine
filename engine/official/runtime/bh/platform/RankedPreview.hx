package bh.platform;

import flash.display.DisplayObject;
import flash.display.DisplayObjectContainer;
import flash.geom.Point;

/**
 * Ranked 1v1 & 2v2 and unranked/private 1v1 loading screens: stat panels beside the 1v1 legend
 * cards or compact team bars above the 2v2 team cards (the vanilla cards stay untouched). The
 * panels live in the screen's own clip, so they follow its scale and leave with it.
 */
class RankedPreview {
    public static inline var SETTING = "rankedPreview";

    static inline var MODE_1V1:Int = 0;
    static inline var MODE_2V2:Int = 1;
    static inline var MODE_CASUAL_1V1:Int = 2;

    /** Width of a legend card's frame at scale 1.0 (a_UICharacterPreview). */
    static inline var CARD_W:Float = 232.8;
    static inline var GAP:Float = 39;
    static inline var EDGE_MARGIN:Float = 12;
    static inline var HEADER_BOTTOM:Float = 72;
    static inline var MIN_SCALE:Float = 0.55;
    static inline var FADE_MS:Float = 220;

    static var screen:Dynamic = null;
    static var preview:Dynamic = null;
    static var screenMode:Int = MODE_1V1;
    static var orderChecked = false;
    static var panels:Array<RankedPanel> = [];
    static var lines:Array<RankedLine> = [];
    static var fadeStart:Int = -1;
    static var generation:Int = 0;
    static var ticking = false;
    static var layoutDirty = true;
    static var lastSw:Int = -1;
    static var lastSh:Int = -1;
    static var lastHx:Float = Math.NaN;
    static var lastHy:Float = Math.NaN;
    static var lastHsx:Float = Math.NaN;
    static var lastHsy:Float = Math.NaN;
    static var lastFx:Float = Math.NaN;
    static var lastFy:Float = Math.NaN;
    static var lastFs:Float = Math.NaN;
    static var lastSx:Float = Math.NaN;
    static var lastSy:Float = Math.NaN;
    static var lastHas3:Bool = false;
    static var lastHas4:Bool = false;
    static var lastTx:Float = Math.NaN;
    static var lastQx:Float = Math.NaN;
    static final PT_ORIGIN:Point = new Point(0, 0);
    static final PT_STAGE:Point = new Point();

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
        var mode:Int;
        var core:Dynamic = s.owner;
        var left:RankedLine;
        var right:RankedLine;
        // Read card.playerList synchronously here: GameCore calls DestroyMatchPreviewCard() before the next frame.
        if (Std.isOfType(s, ScreenMatchPreviewRanked2v2)) {
            var quad = teams(core, card);
            if (quad == null) return;
            mode = MODE_2V2;
            left = RankedStats.fromTeamPreview(core, quad[0], quad[1]);
            right = RankedStats.fromTeamPreview(core, quad[2], quad[3]);
        } else if (Std.isOfType(s, ScreenMatchPreviewRanked1v1)) {
            var pair = players(core, card);
            if (pair == null) return;
            mode = MODE_1V1;
            left = RankedStats.fromPreview(core, pair[0], true);
            right = RankedStats.fromPreview(core, pair[1], true);
        } else if (Std.isOfType(s, ScreenMatchPreview)) {
            var pair = casual1v1Players(s, card);
            if (pair == null) return;
            mode = MODE_CASUAL_1V1;
            left = RankedStats.fromPreview(core, pair[0], false);
            right = RankedStats.fromPreview(core, pair[1], false);
        } else {
            return;
        }
        left.opponentElo = right.elo;
        right.opponentElo = left.elo;

        screen = s;
        preview = card;
        screenMode = mode;
        orderChecked = (mode == MODE_CASUAL_1V1);
        lines = [left, right];
        panels = [new RankedPanel(left, 0), new RankedPanel(right, 1)];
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
        // Queue ranked stats before lifetime profiles so Elo/rank always populate first under API pacing.
        askRanked(left, right, ticket);
        askRanked(right, left, ticket);
        askProfile(left, ticket);
        askProfile(right, ticket);
        for (panel in panels) panel.refresh();
    }

    /** True if `player` has a local RatingInfo entry in `core` (patch-proof local-player check). */
    static function isLocalPlayer(core:Dynamic, player:Dynamic):Bool {
        if (core == null || player == null) return false;
        var uid = port.runtime.As3.toInt(player.userID);
        if (uid <= 0) return false;
        try {
            if (PlaylistType.PLAYLIST_RANKED1V1 != null && core.method_8490(PlaylistType.PLAYLIST_RANKED1V1, uid) != null) {
                return true;
            }
            if (PlaylistType.PLAYLIST_RANKED2V2 != null && core.method_8490(PlaylistType.PLAYLIST_RANKED2V2, uid) != null) {
                return true;
            }
        } catch (_:Dynamic) {}
        return false;
    }

    /** Same left/right choice as the vanilla 1v1 screen: local player first, on the left card. */
    static function players(core:Dynamic, card:Dynamic):Null<Array<Dynamic>> {
        var list:Dynamic = card.playerList;
        if (list == null || port.runtime.As3.toInt(list.length) < 2) return null;
        var first:Dynamic = port.runtime.As3.index(list, 0);
        var second:Dynamic = port.runtime.As3.index(list, 1);
        if (first == null || second == null) return null;
        if (!isLocalPlayer(core, first) && isLocalPlayer(core, second)) {
            return [second, first];
        }
        return [first, second];
    }

    /** Unranked / private online 1v1 on ScreenMatchPreview: 2 human online players, kept in mPreviews[0..1] order. */
    static function casual1v1Players(s:Dynamic, card:Dynamic):Null<Array<Dynamic>> {
        if (port.runtime.As3.toInt(s.mCachedNumPlayers) != 2) return null;
        var list:Dynamic = card.playerList;
        if (list == null || port.runtime.As3.toInt(list.length) != 2) return null;
        var first:Dynamic = port.runtime.As3.index(list, 0);
        var second:Dynamic = port.runtime.As3.index(list, 1);
        if (first == null || second == null) return null;
        if (port.runtime.As3.toBool(first.bIsABot) || port.runtime.As3.toBool(second.bIsABot)) return null;
        var id1 = port.runtime.As3.toInt(first.userID);
        var id2 = port.runtime.As3.toInt(second.userID);
        if (id1 <= 0 || id2 <= 0 || id1 == id2) return null;
        return [first, second];
    }

    /** Same team grouping as ScreenMatchPreviewRanked2v2: local player + teammate on left, opponents on right. */
    static function teams(core:Dynamic, card:Dynamic):Null<Array<Dynamic>> {
        var list:Dynamic = card.playerList;
        var len = list != null ? port.runtime.As3.toInt(list.length) : 0;
        if (len < 4) return null;
        var p1:Dynamic = null;
        for (i in 0...len) {
            var p:Dynamic = port.runtime.As3.index(list, i);
            if (isLocalPlayer(core, p)) {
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

    /** Asks the API for what the game did not send about `line`, then redraws both panels (stale answers are dropped). */
    static function askRanked(line:RankedLine, other:RankedLine, ticket:Int):Void {
        if (!line.complete() && (line.userId > 0 || (line.isTeam && line.teammateId > 0))) {
            RankedStats.fetch(line, function():Void {
                if (ticket != generation) return;
                line.opponentElo = other.elo;
                other.opponentElo = line.elo;
                for (panel in panels) panel.refresh();
            });
        }
    }

    static function askProfile(line:RankedLine, ticket:Int):Void {
        if (!line.isTeam && !line.profileComplete() && line.userId > 0 && line.legendId > 0) {
            RankedStats.fetchProfile(line, function():Void {
                if (ticket != generation) return;
                for (panel in panels) panel.refresh();
            });
        }
    }

    static function describe(line:RankedLine):String {
        var who = line.isTeam ? ("team " + line.userId + "+" + line.teammateId) : ("player " + line.userId);
        return who + " elo " + line.elo + (line.complete() ? " (game data)" : " (asking the API)");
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
        screenMode = MODE_1V1;
        orderChecked = false;
        fadeStart = -1;
        layoutDirty = true;
        lastSw = -1;
        lastSh = -1;
        if (ticking) {
            Hooks.frameStarting.remove(onFrame);
            ticking = false;
        }
    }

    static function previewAt(s:Dynamic, idx:Int):Dynamic {
        if (s == null) return null;
        if (screenMode == MODE_CASUAL_1V1) {
            return s.mPreviews != null ? port.runtime.As3.index(s.mPreviews, idx) : null;
        }
        return switch (idx) {
            case 0: s.mPlayerPreview1;
            case 1: s.mPlayerPreview2;
            case 2: s.mPlayerPreview3;
            case 3: s.mPlayerPreview4;
            default: null;
        };
    }

    static function previewClip(s:Dynamic, idx:Int):Null<DisplayObject> {
        var p = previewAt(s, idx);
        return p != null ? p.mComponentMovieClip : null;
    }

    /** Once mPlayerPreview1 has its player data, verify left/right order matches the vanilla cards (handles 0-game local accounts). */
    static function alignSides():Void {
        if (orderChecked || screen == null || panels.length < 2 || lines.length < 2) return;
        var p0 = previewAt(screen, 0);
        var data:Dynamic = p0 != null ? p0.mPreviewPlayerData : null;
        if (data == null) return;
        var leftId = port.runtime.As3.toInt(data.userID);
        if (leftId <= 0) return;
        orderChecked = true;
        var matchesRight = (lines[1].userId == leftId || (lines[1].isTeam && lines[1].teammateId == leftId));
        var matchesLeft = (lines[0].userId == leftId || (lines[0].isTeam && lines[0].teammateId == leftId));
        if (matchesRight && !matchesLeft) {
            var tmpL = lines[0];
            lines[0] = lines[1];
            lines[1] = tmpL;
            var tmpP = panels[0];
            panels[0] = panels[1];
            panels[1] = tmpP;
            layoutDirty = true;
        }
    }

    static function onFrame():Void {
        if (screen == null || panels.length < 2) return;
        if (!port.runtime.As3.toBool(screen.isActive) || screen.mMatchPreviewCard != preview) {
            clear();
            return;
        }
        alignSides();
        layoutIfChanged();
        var shown = cardShown(previewAt(screen, 0)) && cardShown(previewAt(screen, 1))
            && (screenMode != MODE_2V2 || (cardShown(previewAt(screen, 2)) && cardShown(previewAt(screen, 3))));
        if (!shown) {
            fadeStart = -1;
            for (panel in panels) if (panel.box.alpha != 0) panel.box.alpha = 0;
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

    static function layoutIfChanged():Void {
        if (screen == null || panels.length < 2) return;
        var holder:DisplayObjectContainer = screen.panelClip;
        var first = previewClip(screen, 0);
        var second = previewClip(screen, 1);
        if (holder == null || holder.stage == null || first == null || second == null) return;
        var sw = holder.stage.stageWidth;
        var sh = holder.stage.stageHeight;
        var third = screenMode == MODE_2V2 ? previewClip(screen, 2) : null;
        var fourth = screenMode == MODE_2V2 ? previewClip(screen, 3) : null;
        var has3 = third != null;
        var has4 = fourth != null;
        var tx = has3 ? third.x : 0.0;
        var qx = has4 ? fourth.x : 0.0;
        if (!layoutDirty && sw == lastSw && sh == lastSh
            && holder.x == lastHx && holder.y == lastHy && holder.scaleX == lastHsx && holder.scaleY == lastHsy
            && first.x == lastFx && first.y == lastFy && first.scaleX == lastFs
            && second.x == lastSx && second.y == lastSy
            && has3 == lastHas3 && has4 == lastHas4 && tx == lastTx && qx == lastQx) {
            return;
        }
        lastSw = sw;
        lastSh = sh;
        lastHx = holder.x;
        lastHy = holder.y;
        lastHsx = holder.scaleX;
        lastHsy = holder.scaleY;
        lastFx = first.x;
        lastFy = first.y;
        lastFs = first.scaleX;
        lastSx = second.x;
        lastSy = second.y;
        lastHas3 = has3;
        lastHas4 = has4;
        lastTx = tx;
        lastQx = qx;
        layoutDirty = false;
        layout();
    }

    /** Beside each 1v1 card, or centered above each 2v2 team's pair of cards. */
    static function layout():Void {
        if (screen == null || panels.length < 2) return;
        var holder:DisplayObjectContainer = screen.panelClip;
        var first = previewClip(screen, 0);
        var second = previewClip(screen, 1);
        if (holder == null || holder.stage == null || first == null || second == null) return;
        if (screenMode == MODE_2V2) {
            var third = previewClip(screen, 2);
            var fourth = previewClip(screen, 3);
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
        var cardW = CARD_W * (first.scaleX > 0 ? first.scaleX : 1.0);
        var stage = holder.stage;
        PT_STAGE.setTo(stage.stageWidth, stage.stageHeight);
        var topLeft = holder.globalToLocal(PT_ORIGIN);
        var bottomRight = holder.globalToLocal(PT_STAGE);
        var room = Math.min(first.x - topLeft.x, bottomRight.x - (second.x + cardW)) - EDGE_MARGIN;
        var availH = bottomRight.y - first.y - EDGE_MARGIN;
        var scale = Math.min(1.0, Math.min(room / (RankedPanel.WIDTH + GAP), availH / RankedPanel.HEIGHT));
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
