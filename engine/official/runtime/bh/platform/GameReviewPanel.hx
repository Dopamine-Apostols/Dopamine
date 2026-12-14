package bh.platform;

import bh.platform.CoachWidget;
import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewDamageTab;
import bh.platform.GameReviewData;
import bh.platform.GameReviewMoments;
import bh.platform.GameReviewReviewTab;
import bh.platform.GameReviewSummaryTab;
import flash.display.Bitmap;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;

/**
 * Full-screen Match Stats overlay (Review, Summary, Damage, Attacks), drawn with the UiKit theme (issue #22).
 * Laid out on a 1280x720 logical canvas (the 1920x1080 mockup at 2/3) uniformly scaled to the stage.
 * Uses only stable/aliased identifiers.
 */
class GameReviewPanel {
    public static inline var PANEL_W:Float = 1280.0;
    public static inline var PANEL_H:Float = 720.0;

    public static inline var BOX_X:Float = 53.0;
    public static inline var BOX_Y:Float = 151.0;
    public static inline var BOX_W:Float = 1173.0;
    public static inline var BOX_H:Float = 504.0;
    public static inline var BOX_CUT:Float = 15.0;
    public static inline var COLUMN_W:Float = 576.0;
    public static inline var COLUMN_GAP:Float = 21.0;

    static final TABS:Array<String> = ["REVIEW", "SUMMARY", "DAMAGE", "ATTACKS"];

    public var isOpen(default, null):Bool = false;
    public var activeTab(default, null):Int = 0;

    var stage:Null<Stage> = null;
    var root:Null<Sprite> = null;
    var scrim:Null<Sprite> = null;
    var backdrop:Null<Bitmap> = null;
    var modal:Null<Sprite> = null;
    var headerLayer:Null<Sprite> = null;
    var bodyLayer:Null<Sprite> = null;
    var footerLayer:Null<Sprite> = null;

    var match:Null<GameReviewMatch> = null;
    var moments:Array<GameReviewMoment> = [];
    var report:Null<MatchReviewReport> = null;
    var coach:Null<CoachWidget> = null;
    public var selectedMoment(default, null):Int = 0;
    public var selectedMove(default, null):Int = -1;
    var reviewScroll:Int = 0;
    public var onWatchReplay:Null<Int->Void> = null;
    var onCloseCb:Null<Void->Void> = null;
    var lastFrameStamp:Float = 0.0;

    var leftIdx:Int = 0;
    var rightIdx:Int = 1;
    var attackScrollLeft:Int = 0;
    var attackScrollRight:Int = 0;

    var lastW:Int = 0;
    var lastH:Int = 0;
    var wheelHooked:Bool = false;

    public function new() {}

    public function open(data:GameReviewMatch, stageRef:Stage, onClose:Void->Void):Void {
        if (data == null || data.players == null || data.players.length == 0 || stageRef == null) return;
        match = data;
        moments = GameReviewMoments.fromMatch(data);
        report = GameReviewAnalyzer.analyze(data, CoachWidget.selectedCoachName());
        selectedMoment = 0;
        selectedMove = (report != null && report.actions.length > 0) ? 0 : -1;
        reviewScroll = 0;
        lastFrameStamp = haxe.Timer.stamp();
        stage = stageRef;
        onCloseCb = onClose;
        activeTab = 0;
        attackScrollLeft = 0;
        attackScrollRight = 0;
        pickInitialPlayers();
        isOpen = true;
        ensureTree();
        attachWheel();
        layout();
        redrawAll();
    }

    public function close():Void {
        if (!isOpen) return;
        isOpen = false;
        detachWheel();
        if (coach != null) {
            coach.destroy();
            coach = null;
        }
        if (root != null && root.parent != null) {
            root.parent.removeChild(root);
        }
    }

    public function tick():Void {
        if (!isOpen || stage == null || root == null) return;
        Layers.put(root, Layers.screens(), stage, false);
        var now = haxe.Timer.stamp();
        var dt = lastFrameStamp > 0 ? (now - lastFrameStamp) : 0.016;
        lastFrameStamp = now;
        if (coach != null && activeTab == 0) {
            coach.tick(dt);
        }
        var sw = stage.stageWidth;
        var sh = stage.stageHeight;
        if (sw != lastW || sh != lastH) {
            layout();
        }
    }

    public function hasMultiPlayers():Bool {
        return match != null && match.players != null && match.players.length > 2;
    }

    public function hasMoments():Bool {
        return moments != null && moments.length > 0;
    }

    public function hasRatedMoves():Bool {
        return report != null && report.actions != null && report.actions.length > 0;
    }

    public function stepReviewMove(delta:Int):Void {
        if (!isOpen || activeTab != 0 || !hasRatedMoves()) return;
        var n = report.actions.length;
        var cur = selectedMove < 0 ? 0 : selectedMove;
        var next = (cur + delta % n + n) % n;
        selectReviewMove(next);
    }

    public function selectReviewMove(idx:Int):Void {
        if (!isOpen || activeTab != 0 || !hasRatedMoves()) return;
        var next = clampInt(idx, 0, report.actions.length - 1);
        selectedMove = next;
        if (selectedMove < reviewScroll) reviewScroll = selectedMove;
        if (selectedMove >= reviewScroll + GameReviewReviewTab.VISIBLE_ROWS) {
            reviewScroll = selectedMove - GameReviewReviewTab.VISIBLE_ROWS + 1;
        }
        redrawBody();
        if (coach != null) {
            coach.triggerReaction(report.actions[selectedMove].rating);
        }
    }

    public function scrollReviewMoves(delta:Int):Void {
        if (!isOpen || activeTab != 0 || !hasRatedMoves()) return;
        var maxS = report.actions.length - GameReviewReviewTab.VISIBLE_ROWS;
        if (maxS < 0) maxS = 0;
        var next = clampInt(reviewScroll + delta, 0, maxS);
        if (next != reviewScroll) {
            reviewScroll = next;
            redrawBody();
        }
    }

    public function stepMoment(delta:Int):Void {
        if (!isOpen || activeTab != 2 || !hasMoments()) return;
        var n = moments.length;
        selectedMoment = (selectedMoment + delta % n + n) % n;
        redrawBody();
    }

    public function selectMomentIndex(idx:Int):Void {
        if (!isOpen || activeTab != 2 || !hasMoments()) return;
        var next = clampInt(idx, 0, moments.length - 1);
        if (next == selectedMoment) return;
        selectedMoment = next;
        redrawBody();
    }

    public function setTab(idx:Int):Void {
        if (!isOpen) return;
        var next = (idx % TABS.length + TABS.length) % TABS.length;
        if (next == activeTab) return;
        activeTab = next;
        redrawAll();
    }

    public function nextTab():Void setTab(activeTab + 1);
    public function prevTab():Void setTab(activeTab - 1);

    public function cycleLeftPlayer(delta:Int):Void {
        if (!isOpen || !hasMultiPlayers()) return;
        var n = match.players.length;
        var next = (leftIdx + delta + n) % n;
        if (next == rightIdx && n > 1) next = (next + delta + n) % n;
        leftIdx = next;
        attackScrollLeft = 0;
        redrawBody();
    }

    public function cycleRightPlayer(delta:Int):Void {
        if (!isOpen || !hasMultiPlayers()) return;
        var n = match.players.length;
        var next = (rightIdx + delta + n) % n;
        if (next == leftIdx && n > 1) next = (next + delta + n) % n;
        rightIdx = next;
        attackScrollRight = 0;
        redrawBody();
    }

    public function scrollAttacks(delta:Int, side:Int = 0):Void {
        if (!isOpen || activeTab != 3 || match == null) return;
        var changed = false;
        if (side == 0 || side == -1) {
            var pL = playerAt(leftIdx);
            var maxL = pL != null ? GameReviewSummaryTab.maxScroll(pL.attacks.length) : 0;
            var nxtL = clampInt(attackScrollLeft + delta, 0, maxL);
            if (nxtL != attackScrollLeft) {
                attackScrollLeft = nxtL;
                changed = true;
            }
        }
        if (side == 0 || side == 1) {
            var pR = playerAt(rightIdx);
            var maxR = pR != null ? GameReviewSummaryTab.maxScroll(pR.attacks.length) : 0;
            var nxtR = clampInt(attackScrollRight + delta, 0, maxR);
            if (nxtR != attackScrollRight) {
                attackScrollRight = nxtR;
                changed = true;
            }
        }
        if (changed) redrawBody();
    }

    function pickInitialPlayers():Void {
        var ps = match.players;
        leftIdx = 0;
        rightIdx = ps.length > 1 ? 1 : 0;
        if (ps.length <= 2) return;

        var localIdx = -1;
        for (i in 0...ps.length) {
            if (ps[i].isLocal) {
                localIdx = i;
                break;
            }
        }
        if (localIdx >= 0) leftIdx = localIdx;

        var bestOpp = -1;
        var bestDmg = -1;
        for (i in 0...ps.length) {
            if (i == leftIdx) continue;
            if (match.isTeams && ps[i].team != 0 && ps[i].team == ps[leftIdx].team) continue;
            if (ps[i].damageDealt > bestDmg) {
                bestDmg = ps[i].damageDealt;
                bestOpp = i;
            }
        }
        if (bestOpp < 0) {
            for (i in 0...ps.length) {
                if (i != leftIdx) {
                    bestOpp = i;
                    break;
                }
            }
        }
        if (bestOpp >= 0) rightIdx = bestOpp;
    }

    function playerAt(idx:Int):Null<GameReviewPlayer> {
        if (match == null || match.players == null || match.players.length == 0) return null;
        if (idx < 0 || idx >= match.players.length) return match.players[0];
        return match.players[idx];
    }

    function playerByEnt(entId:Int):Null<GameReviewPlayer> {
        if (match == null || entId <= 0) return null;
        for (p in match.players) if (p.entId == entId) return p;
        return null;
    }

    /** Curve and KO colour: red and blue in 1v1, two shades per team in 2v2, four colours in FFA. */
    function playerColor(p:GameReviewPlayer):Int {
        var ps = match.players;
        var i = ps.indexOf(p);
        if (ps.length <= 2) return i == 0 ? UiKit.TEAM_RED : UiKit.TEAM_BLUE;
        if (match.isTeams && p.team != 0) {
            var before = 0;
            for (j in 0...i) if (ps[j].team == p.team) before++;
            var firstTeam = ps[0].team == p.team;
            if (firstTeam) return before == 0 ? UiKit.TEAM_RED : UiKit.ORANGE;
            return before == 0 ? UiKit.TEAM_BLUE : UiKit.CYAN;
        }
        var ffa = [UiKit.TEAM_RED, UiKit.TEAM_BLUE, UiKit.YELLOW, UiKit.CYAN];
        return i >= 0 ? ffa[i % ffa.length] : UiKit.WHITE;
    }

    public static function clampInt(v:Int, lo:Int, hi:Int):Int {
        if (v < lo) return lo;
        if (v > hi) return hi;
        return v;
    }

    function ensureTree():Void {
        if (root == null) {
            root = new Sprite();
            // Full-screen background; it swallows clicks so the screen below stays untouched.
            scrim = new Sprite();
            // Local arena art with the torn shards when ui-assets/ provides it.
            var art = UiKit.backgroundArt(true);
            if (art != null) {
                backdrop = new Bitmap(art, null, true);
                scrim.addChild(backdrop);
            }
            root.addChild(scrim);

            modal = new Sprite();
            root.addChild(modal);

            headerLayer = new Sprite();
            bodyLayer = new Sprite();
            footerLayer = new Sprite();
            modal.addChild(headerLayer);
            modal.addChild(bodyLayer);
            modal.addChild(footerLayer);
        }
        Layers.put(root, Layers.screens(), stage, false);
    }

    function layout():Void {
        if (stage == null || root == null) return;
        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : PANEL_W;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : PANEL_H;
        lastW = Std.int(sw);
        lastH = Std.int(sh);

        scrim.graphics.clear();
        if (backdrop != null) {
            // The filled rect keeps the scrim hit area under the art.
            scrim.graphics.beginFill(UiKit.ARENA, 1.0);
            scrim.graphics.drawRect(0, 0, sw, sh);
            scrim.graphics.endFill();
            UiKit.cover(backdrop, sw, sh);
        } else {
            UiKit.background(scrim.graphics, sw, sh, true);
        }

        var scale = Math.min(sw / PANEL_W, sh / PANEL_H);
        if (scale <= 0) scale = 1.0;
        modal.scaleX = scale;
        modal.scaleY = scale;
        modal.x = Math.round((sw - PANEL_W * scale) * 0.5);
        modal.y = Math.round((sh - PANEL_H * scale) * 0.5);
    }

    function attachWheel():Void {
        if (wheelHooked || stage == null) return;
        wheelHooked = true;
        stage.addEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
    }

    function detachWheel():Void {
        if (!wheelHooked || stage == null) return;
        wheelHooked = false;
        stage.removeEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
    }

    function onWheel(e:MouseEvent):Void {
        if (!isOpen) return;
        var step = e.delta > 0 ? -2 : 2;
        if (activeTab == 0) {
            scrollReviewMoves(step);
            return;
        }
        if (activeTab != 3) return;
        var side = 0;
        if (modal != null && modal.scaleX > 0) {
            var localX = (e.stageX - modal.x) / modal.scaleX;
            side = localX < PANEL_W * 0.5 ? -1 : 1;
        }
        scrollAttacks(step, side);
    }

    function triggerClose():Void {
        if (onCloseCb != null) onCloseCb();
        else close();
    }

    function redrawAll():Void {
        redrawHeader();
        redrawBody();
        redrawFooter();
    }

    // ------------------------------------------------------------------ HEADER

    function redrawHeader():Void {
        if (headerLayer == null || match == null) return;
        clearSprite(headerLayer);

        // Back button with a double chevron.
        var back = new Sprite();
        back.x = 40;
        back.y = 27;
        UiKit.plate(back.graphics, 0, 0, 53, 48, UiKit.WHITE, 1.0, 4, 3.5);
        var bg = back.graphics;
        bg.lineStyle(3, UiKit.INK, 1.0);
        bg.moveTo(30, 13);
        bg.lineTo(21, 24);
        bg.lineTo(30, 35);
        bg.moveTo(36, 18);
        bg.lineTo(31, 24);
        bg.lineTo(36, 30);
        bg.lineStyle();
        back.buttonMode = true;
        back.useHandCursor = true;
        back.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void triggerClose());
        headerLayer.addChild(back);

        // Title with the hard text shadow.
        var shadow = UiKit.text(headerLayer, "MATCH STATS", 113, 0, 50, UiKit.SHADOW, UiKit.HEAVY);
        shadow.alpha = 0.45;
        shadow.y = Math.round(51 - shadow.height / 2 + 4);
        var title = UiKit.text(headerLayer, "MATCH STATS", 113, 0, 50, UiKit.WHITE, UiKit.HEAVY);
        title.y = Math.round(51 - title.height / 2);

        // Tabs, then the tab key hint.
        var tx:Float = 115.0;
        for (i in 0...TABS.length) {
            var w = UiKit.buttonWidth(TABS[i], 16, 27);
            var idx = i;
            UiKit.button(headerLayer, TABS[i], tx, 93, w, 35, UiKit.WHITE, 16, function():Void setTab(idx), i == activeTab);
            tx += w + 15;
        }
        UiKit.hints(headerLayer, [["[ ]", "TABS"]], tx + 7, 96, false, 29);

        drawModeChip(headerLayer, PANEL_W - 40, 32);
    }

    /** "♥ STOCK | ⏱ 0:40" chip in the top-right corner. */
    function drawModeChip(parent:Sprite, right:Float, y:Float):Void {
        var h = 40.0;
        var chip = new Sprite();
        parent.addChild(chip);
        var modeTf = UiKit.text(chip, match.mode.toUpperCase(), 0, 0, 15, UiKit.WHITE, UiKit.HEAVY);
        var durTf = UiKit.text(chip, GameReviewData.formatDuration(match.durationMs), 0, 0, 15, UiKit.WHITE, UiKit.HEAVY);
        var pad = 23.0;
        var icon = 16.0;
        var x = pad;
        var g = chip.graphics;
        var w = pad + icon + 7 + modeTf.width + 15 + 1.5 + 15 + icon + 7 + durTf.width + pad;
        UiKit.plate(g, 0, 0, w, h, 0x061C46, 0.92, 8, 3.5);

        // Heart
        g.beginFill(UiKit.CYAN, 1.0);
        g.drawCircle(x + 4.3, h / 2 - 2.5, 4.3);
        g.drawCircle(x + 11.7, h / 2 - 2.5, 4.3);
        g.endFill();
        g.beginFill(UiKit.CYAN, 1.0);
        g.moveTo(x + 0.2, h / 2 - 1.2);
        g.lineTo(x + 15.8, h / 2 - 1.2);
        g.lineTo(x + 8, h / 2 + 7);
        g.lineTo(x + 0.2, h / 2 - 1.2);
        g.endFill();
        x += icon + 7;
        modeTf.x = Math.round(x);
        modeTf.y = Math.round((h - modeTf.height) / 2);
        x += modeTf.width + 15;
        g.beginFill(UiKit.EDGE, 0.3);
        g.drawRect(x, h / 2 - 10, 1.5, 20);
        g.endFill();
        x += 1.5 + 15;

        // Clock
        g.lineStyle(1.8, UiKit.CYAN, 1.0);
        g.drawCircle(x + 8, h / 2, 6.5);
        g.moveTo(x + 8, h / 2 - 3.5);
        g.lineTo(x + 8, h / 2);
        g.lineTo(x + 10.5, h / 2 + 1.6);
        g.lineStyle();
        x += icon + 7;
        durTf.x = Math.round(x);
        durTf.y = Math.round((h - durTf.height) / 2);

        chip.x = Math.round(right - w);
        chip.y = y;
    }

    // ------------------------------------------------------------------ FOOTER

    function redrawFooter():Void {
        if (footerLayer == null || match == null) return;
        clearSprite(footerLayer);

        UiKit.button(footerLayer, "DONE", BOX_X, 662, 140, 41, UiKit.WHITE, 19, triggerClose);

        var items:Array<Array<String>> = [["[ ]", "TABS"]];
        if (hasMultiPlayers()) items.push(["- =", "PLAYERS"]);
        if (activeTab == 0 && hasRatedMoves()) items.push(["UPDOWN", "MOVES"]);
        if (activeTab == 2 && hasMoments()) items.push(["< >", "MOMENTS"]);
        if (activeTab == 3) items.push(["UPDOWN", "SCROLL"]);
        items.push(["ESC", "BACK"]);
        UiKit.hints(footerLayer, items, BOX_X + BOX_W, 668, true, 29);
    }

    // ------------------------------------------------------------------ BODY

    function redrawBody():Void {
        if (bodyLayer == null || match == null) return;
        clearSprite(bodyLayer);

        if (activeTab == 3) {
            GameReviewSummaryTab.drawAttacks(
                bodyLayer, match, playerAt(leftIdx), playerAt(rightIdx),
                attackScrollLeft, attackScrollRight, hasMultiPlayers(),
                cycleLeftPlayer, cycleRightPlayer
            );
            return;
        }
        var box = new Sprite();
        box.x = BOX_X;
        box.y = BOX_Y;
        UiKit.panel(box.graphics, 0, 0, BOX_W, BOX_H, BOX_CUT, 4);
        bodyLayer.addChild(box);
        if (activeTab == 0) {
            if (report == null) report = GameReviewAnalyzer.analyze(match, CoachWidget.selectedCoachName());
            if (coach == null) coach = new CoachWidget(74);
            var pR = match.players.length > 1 ? playerAt(rightIdx) : null;
            GameReviewReviewTab.draw(
                box, match, report, coach, playerAt(leftIdx), pR,
                selectedMove, reviewScroll, playerColor, playerByEnt,
                selectReviewMove,
                function(delta:Int):Void {
                    CoachWidget.cycleCoach(delta);
                    report = GameReviewAnalyzer.analyze(match, CoachWidget.selectedCoachName());
                    redrawBody();
                },
                onWatchReplay
            );
        } else if (activeTab == 2) {
            if (hasMoments() && (selectedMoment < 0 || selectedMoment >= moments.length)) {
                selectedMoment = 0;
            }
            GameReviewDamageTab.draw(
                box, match, moments, selectedMoment,
                playerColor, playerByEnt, selectMomentIndex, stepMoment
            );
        } else {
            GameReviewSummaryTab.drawSummary(
                box, match, playerAt(leftIdx), playerAt(rightIdx),
                hasMultiPlayers(), cycleLeftPlayer, cycleRightPlayer
            );
        }
    }

    static function clearSprite(s:Sprite):Void {
        while (s.numChildren > 0) s.removeChildAt(0);
        s.graphics.clear();
    }
}
