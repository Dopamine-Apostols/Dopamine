package bh.platform;

import bh.platform.GameReviewData;
import bh.platform.GameReviewMoments;
import bh.platform.GameReviewAnalyzer;
import bh.platform.CoachWidget;
import flash.display.Bitmap;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import flash.geom.ColorTransform;

/**
 * Full-screen Match Stats overlay (Summary, Damage, Attacks), drawn with the UiKit theme (issue #22).
 * Laid out on a 1280x720 logical canvas (the 1920x1080 mockup at 2/3) uniformly scaled to the stage.
 * Uses only stable/aliased identifiers.
 */
class GameReviewPanel {
    static inline var PANEL_W:Float = 1280.0;
    static inline var PANEL_H:Float = 720.0;

    static inline var BOX_X:Float = 53.0;
    static inline var BOX_Y:Float = 151.0;
    static inline var BOX_W:Float = 1173.0;
    static inline var BOX_H:Float = 504.0;
    static inline var BOX_CUT:Float = 15.0;
    static inline var COLUMN_W:Float = 576.0;
    static inline var COLUMN_GAP:Float = 21.0;

    static inline var HEADER_ROW_H:Float = 51.0;
    static inline var ROW_H:Float = 22.5;
    static inline var LEFT_COL_X:Float = 581.0;
    static inline var RIGHT_COL_X:Float = 965.0;
    static inline var COL_W:Float = 384.0;

    static inline var ATK_LIST_Y:Float = 66.0;
    static inline var ATK_ROW_H:Float = 57.0;
    static inline var ATK_ROW_FILL:Float = 49.0;
    static inline var ATK_VISIBLE_ROWS:Int = 7;
    static inline var REVIEW_VISIBLE_ROWS:Int = 6;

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
        if (selectedMove >= reviewScroll + REVIEW_VISIBLE_ROWS) {
            reviewScroll = selectedMove - REVIEW_VISIBLE_ROWS + 1;
        }
        redrawBody();
        if (coach != null) {
            coach.triggerReaction(report.actions[selectedMove].rating);
        }
    }

    public function scrollReviewMoves(delta:Int):Void {
        if (!isOpen || activeTab != 0 || !hasRatedMoves()) return;
        var maxS = report.actions.length - REVIEW_VISIBLE_ROWS;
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
            var maxL = pL != null ? maxScroll(pL.attacks.length) : 0;
            var nxtL = clampInt(attackScrollLeft + delta, 0, maxL);
            if (nxtL != attackScrollLeft) {
                attackScrollLeft = nxtL;
                changed = true;
            }
        }
        if (side == 0 || side == 1) {
            var pR = playerAt(rightIdx);
            var maxR = pR != null ? maxScroll(pR.attacks.length) : 0;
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

    function maxScroll(total:Int):Int {
        var m = total - ATK_VISIBLE_ROWS;
        return m > 0 ? m : 0;
    }

    static function clampInt(v:Int, lo:Int, hi:Int):Int {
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
            drawAttacksTab();
            return;
        }
        var box = new Sprite();
        box.x = BOX_X;
        box.y = BOX_Y;
        UiKit.panel(box.graphics, 0, 0, BOX_W, BOX_H, BOX_CUT, 4);
        bodyLayer.addChild(box);
        if (activeTab == 0) drawReviewTab(box);
        else if (activeTab == 2) drawDamageTab(box);
        else drawSummaryTab(box);
    }

    // ------------------------------------------------------------------ REVIEW

    function drawReviewTab(box:Sprite):Void {
        if (report == null) report = GameReviewAnalyzer.analyze(match, CoachWidget.selectedCoachName());
        var pL = playerAt(leftIdx);
        var pR = match.players.length > 1 ? playerAt(rightIdx) : null;
        if (pL == null) return;
        var sL = report.byEnt.get(pL.entId);
        var sR = pR != null ? report.byEnt.get(pR.entId) : null;

        // Left column: Precision %, Est. Elo, and Chess.com classification table.
        var leftW = 524.0;
        var cardW = pR != null ? (leftW - 14.0) * 0.5 : leftW;
        drawReviewPlayerCard(box, pL, sL, 28, 20, cardW, true);
        if (pR != null) {
            drawReviewPlayerCard(box, pR, sR, 28 + cardW + 14.0, 20, cardW, false);
        }

        // Classification table (7 rating tiers)
        var tblY = 148.0;
        var rowH = 44.0;
        var rows:Array<{r:String, label:String}> = [
            {r: GameReviewAnalyzer.R_BRILLIANT, label: "BRILLIANT"},
            {r: GameReviewAnalyzer.R_BEST, label: "BEST"},
            {r: GameReviewAnalyzer.R_EXCELLENT, label: "EXCELLENT"},
            {r: GameReviewAnalyzer.R_GOOD, label: "GOOD"},
            {r: GameReviewAnalyzer.R_INACCURACY, label: "INACCURACY"},
            {r: GameReviewAnalyzer.R_MISTAKE, label: "MISTAKE"},
            {r: GameReviewAnalyzer.R_BLUNDER, label: "BLUNDER"}
        ];
        for (i in 0...rows.length) {
            var row = rows[i];
            var ry = tblY + i * rowH;
            var col = CoachWidget.ratingColor(row.r);
            UiKit.well(box.graphics, 28, ry, leftW, rowH - 6, 7, 0.72);
            UiKit.chip(box, GameReviewAnalyzer.badgeFor(row.r), 40, ry + (rowH - 6) * 0.5, col, 22, false, UiKit.INK);
            UiKit.textAt(box, row.label, 84, ry + (rowH - 6) * 0.5, 12.5, UiKit.WHITE, UiKit.HEAVY).x = 84;

            var cL = sL != null ? countForRating(sL, row.r) : 0;
            UiKit.textAt(box, "" + cL, 350, ry + (rowH - 6) * 0.5, 16, cL > 0 ? col : UiKit.DIM, UiKit.HEAVY);
            if (sR != null) {
                var cR = countForRating(sR, row.r);
                UiKit.textAt(box, "" + cR, 470, ry + (rowH - 6) * 0.5, 16, cR > 0 ? col : UiKit.DIM, UiKit.HEAVY);
            }
        }

        // Right column: Animated Coach + Rated Move List + Watch Replay CTA.
        var rx = 576.0;
        var rw = BOX_W - rx - 28.0;
        if (coach == null) coach = new CoachWidget(74);
        coach.refreshCoach();
        coach.view.x = rx;
        coach.view.y = 20;
        box.addChild(coach.view);

        var act:Null<RatedAction> = (selectedMove >= 0 && selectedMove < report.actions.length) ? report.actions[selectedMove] : null;
        if (act != null) {
            var actor = playerByEnt(act.entId);
            var tag = (actor != null ? actor.name.toUpperCase() + " · " : "") + act.title;
            coach.setSpeech(tag, act.coachLine, act.rating, rw - 88, act.isOpening);
        } else {
            var verdict = sL != null ? sL.verdict : "No rated exchanges recorded in this match.";
            coach.setSpeech("MATCH VERDICT", verdict, "", rw - 88, false);
        }

        // Coach selector strip
        var cy = 104.0;
        UiKit.textAt(box, "COACH: " + coach.currentCoach().name.toUpperCase(), rx, cy + 12, 11, UiKit.CAPTION, UiKit.HEAVY).x = rx;
        UiKit.button(box, "<", rx + 190, cy, 26, 22, UiKit.WHITE, 12, function():Void {
            CoachWidget.cycleCoach(-1);
            report = GameReviewAnalyzer.analyze(match, CoachWidget.selectedCoachName());
            redrawBody();
        });
        UiKit.button(box, ">", rx + 222, cy, 26, 22, UiKit.WHITE, 12, function():Void {
            CoachWidget.cycleCoach(1);
            report = GameReviewAnalyzer.analyze(match, CoachWidget.selectedCoachName());
            redrawBody();
        });

        // Replay review launch buttons
        if (onWatchReplay != null) {
            UiKit.button(box, "WATCH FULL REVIEW", rx + rw - 178, cy - 2, 178, 26, UiKit.CYAN, 11.5, function():Void {
                onWatchReplay(0);
            });
        }

        // Scrollable rated move list
        var listY = 140.0;
        var mRowH = 49.0;
        var actions = report.actions;
        if (actions.length == 0) {
            UiKit.textAt(box, "NO RATED MOVES RECORDED (PLAY OR SIMULATE WITH V3)", rx + rw / 2, listY + 120, 12.5, UiKit.CAPTION, UiKit.HEAVY);
            return;
        }
        var maxS = actions.length - REVIEW_VISIBLE_ROWS;
        if (maxS < 0) maxS = 0;
        var start = clampInt(reviewScroll, 0, maxS);
        var end = Std.int(Math.min(actions.length, start + REVIEW_VISIBLE_ROWS));
        for (idx in start...end) {
            var a = actions[idx];
            var iy = listY + (idx - start) * mRowH;
            var isSel = (idx == selectedMove);
            var col = CoachWidget.ratingColor(a.rating);

            var rowSpr = new Sprite();
            rowSpr.x = rx;
            rowSpr.y = iy;
            rowSpr.buttonMode = true;
            rowSpr.useHandCursor = true;
            UiKit.plate(rowSpr.graphics, 0, 0, rw, mRowH - 6, isSel ? UiKit.PANEL : UiKit.WELL, isSel ? 0.96 : 0.72, 7, 0);
            if (isSel) {
                rowSpr.graphics.lineStyle(2, col, 0.95);
                UiKit.cutRect(rowSpr.graphics, 0, 0, rw, mRowH - 6, 7);
                rowSpr.graphics.lineStyle();
            }

            var tStr = GameReviewData.formatDuration(a.tick);
            var tTf = UiKit.textAt(rowSpr, tStr, 0, (mRowH - 6) * 0.5, 13, UiKit.SOFT, UiKit.HEAVY);
            tTf.x = 12;

            UiKit.chip(rowSpr, GameReviewAnalyzer.badgeFor(a.rating), 62, (mRowH - 6) * 0.5, col, 20, false, UiKit.INK);

            var ap = playerByEnt(a.entId);
            var pCol = ap != null ? playerColor(ap) : UiKit.WHITE;
            rowSpr.graphics.beginFill(pCol, 1.0);
            rowSpr.graphics.drawCircle(104, (mRowH - 6) * 0.5, 4.5);
            rowSpr.graphics.endFill();

            var title = (a.isOpening ? "[OPENING] " : "") + a.title.toUpperCase();
            var rightW = a.damage > 0 ? 78.0 : 12.0;
            var titleTf = UiKit.textAt(rowSpr, title, 0, (mRowH - 6) * 0.5 - 7, 12.5, UiKit.WHITE, UiKit.HEAVY, rw - 118 - rightW);
            titleTf.x = 116;

            var sub = (ap != null ? ap.name : "Player") + (a.attackName != "" ? (" · " + a.attackName) : "");
            var subTf = UiKit.textAt(rowSpr, sub, 0, (mRowH - 6) * 0.5 + 9, 10, UiKit.CAPTION, UiKit.STRONG, rw - 118 - rightW);
            subTf.x = 116;

            if (a.damage > 0) {
                var dTf = UiKit.textAt(rowSpr, a.damage + " DMG", 0, (mRowH - 6) * 0.5, 12, col, UiKit.HEAVY);
                dTf.x = Math.round(rw - 12 - dTf.width);
            }

            final targetIdx = idx;
            rowSpr.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                if (e != null && e.stopPropagation != null) e.stopPropagation();
                selectReviewMove(targetIdx);
            });
            box.addChild(rowSpr);
        }

        // Bottom bar under move list: Watch from selected move
        if (onWatchReplay != null && act != null) {
            var jumpTick = act.tick > 1500 ? act.tick - 1500 : 0;
            UiKit.button(box, "JUMP TO MOVE IN REPLAY (" + GameReviewData.formatDuration(act.tick) + ")",
                rx, 444, rw, 34, UiKit.WHITE, 13, function():Void {
                    onWatchReplay(jumpTick);
                });
        }
    }

    function drawReviewPlayerCard(
        box:Sprite, p:GameReviewPlayer, s:Null<PlayerReviewSummary>,
        x:Float, y:Float, w:Float, isLeft:Bool
    ):Void {
        var h = 112.0;
        UiKit.well(box.graphics, x, y, w, h, 8, 0.8);
        var pCol = playerColor(p);
        UiKit.namePlate(box, p.name.toUpperCase(), x + 12, y + 10, w - 24, 30, pCol, 13.5, true, p.portrait, p.portraitFile);

        var acc = s != null ? GameReviewData.formatDecimal(s.accuracy, true) + "%" : "—";
        var elo = s != null ? ("~" + s.estElo + " ELO") : "— ELO";
        UiKit.textAt(box, acc, 0, y + 66, 26, UiKit.CYAN, UiKit.HEAVY).x = x + 14;
        UiKit.textAt(box, "PRECISION", 0, y + 92, 9.5, UiKit.CAPTION, UiKit.HEAVY).x = x + 14;
        UiKit.chip(box, elo, x + w - 102, y + 68, UiKit.PANEL, 24, false, UiKit.YELLOW);
    }

    static function countForRating(s:PlayerReviewSummary, r:String):Int {
        return switch (r) {
            case GameReviewAnalyzer.R_BRILLIANT: s.brilliant;
            case GameReviewAnalyzer.R_BEST: s.best;
            case GameReviewAnalyzer.R_EXCELLENT: s.excellent;
            case GameReviewAnalyzer.R_GOOD: s.good;
            case GameReviewAnalyzer.R_INACCURACY: s.inaccuracy;
            case GameReviewAnalyzer.R_MISTAKE: s.mistake;
            case GameReviewAnalyzer.R_BLUNDER: s.blunder;
            default: 0;
        };
    }

    // ------------------------------------------------------------------ SUMMARY

    function modeLabel():String {
        var n = match.players.length;
        var format = n == 2 ? "1V1" : (match.isTeams && n == 4 ? "2V2" : n + " PLAYERS");
        return match.mode.toUpperCase() + " · " + format;
    }

    function drawSummaryTab(box:Sprite):Void {
        var pL = playerAt(leftIdx);
        var pR = playerAt(rightIdx);
        if (pL == null) return;
        if (pR == null) pR = pL;
        var two = match.players.length > 1;

        UiKit.textAt(box, modeLabel(), 0, 7 + HEADER_ROW_H / 2, 10.5, UiKit.CAPTION, UiKit.STRONG).x = 32;
        drawPlayerPlate(box, pL, LEFT_COL_X, 15, true);
        if (two) drawPlayerPlate(box, pR, RIGHT_COL_X, 15, false);

        var rows:Array<{
            label:String,
            valL:String,
            valR:String,
            winL:Bool,
            winR:Bool
        }> = [
            {
                label: "LEGEND",
                valL: pL.legendName != "" ? pL.legendName.toUpperCase() : "—",
                valR: pR.legendName != "" ? pR.legendName.toUpperCase() : "—",
                winL: false,
                winR: false
            },
            {
                label: "DAMAGE DEALT",
                valL: "" + pL.damageDealt,
                valR: "" + pR.damageDealt,
                winL: pL.damageDealt > pR.damageDealt,
                winR: pR.damageDealt > pL.damageDealt
            },
            {
                label: "DAMAGE TAKEN",
                valL: "" + pL.damageTaken,
                valR: "" + pR.damageTaken,
                winL: pL.damageTaken < pR.damageTaken,
                winR: pR.damageTaken < pL.damageTaken
            },
            {
                label: "KOS",
                valL: "" + pL.kos,
                valR: "" + pR.kos,
                winL: pL.kos > pR.kos,
                winR: pR.kos > pL.kos
            },
            {
                label: "FALLS",
                valL: "" + pL.falls,
                valR: "" + pR.falls,
                winL: pL.falls < pR.falls,
                winR: pR.falls < pL.falls
            },
            {
                label: "SELF-KOS",
                valL: "" + pL.selfKos,
                valR: "" + pR.selfKos,
                winL: pL.selfKos < pR.selfKos,
                winR: pR.selfKos < pL.selfKos
            },
            {
                label: "DODGES (IN THE AIR)",
                valL: pL.dodges + " (" + pL.airDodges + ")",
                valR: pR.dodges + " (" + pR.airDodges + ")",
                winL: false,
                winR: false
            },
            {
                label: "DASHES",
                valL: "" + pL.dashes,
                valR: "" + pR.dashes,
                winL: false,
                winR: false
            },
            {
                label: "JUMPS",
                valL: "" + pL.jumps,
                valR: "" + pR.jumps,
                winL: false,
                winR: false
            },
            {
                label: "TIME IN THE AIR (ON WALLS)",
                valL: pL.airPct + "% (" + pL.wallPct + "%)",
                valR: pR.airPct + "% (" + pR.wallPct + "%)",
                winL: false,
                winR: false
            },
            {
                label: "CLASHES",
                valL: "" + pL.clashes,
                valR: "" + pR.clashes,
                winL: false,
                winR: false
            },
            {
                label: "COMBOS (STRINGS)",
                valL: pL.trueCombos + " (" + pL.strings + ")",
                valR: pR.trueCombos + " (" + pR.strings + ")",
                winL: pL.trueCombos > pR.trueCombos || (pL.trueCombos == pR.trueCombos && pL.strings > pR.strings),
                winR: pR.trueCombos > pL.trueCombos || (pR.trueCombos == pL.trueCombos && pR.strings > pL.strings)
            },
            {
                label: "BEST COMBO",
                valL: pL.bestComboHits >= 2 ? (pL.bestComboHits + " hits, " + pL.bestComboDamage) : "—",
                valR: pR.bestComboHits >= 2 ? (pR.bestComboHits + " hits, " + pR.bestComboDamage) : "—",
                winL: pL.bestComboHits > pR.bestComboHits || (pL.bestComboHits == pR.bestComboHits && pL.bestComboDamage > pR.bestComboDamage),
                winR: pR.bestComboHits > pL.bestComboHits || (pR.bestComboHits == pL.bestComboHits && pR.bestComboDamage > pL.bestComboDamage)
            },
            {
                label: "BEST STRING",
                valL: pL.bestStringHits >= 2 ? (pL.bestStringHits + " hits, " + pL.bestStringDamage) : "—",
                valR: pR.bestStringHits >= 2 ? (pR.bestStringHits + " hits, " + pR.bestStringDamage) : "—",
                winL: pL.bestStringHits > pR.bestStringHits || (pL.bestStringHits == pR.bestStringHits && pL.bestStringDamage > pR.bestStringDamage),
                winR: pR.bestStringHits > pL.bestStringHits || (pR.bestStringHits == pL.bestStringHits && pR.bestStringDamage > pL.bestStringDamage)
            },
            {
                label: "ACTIONS PER SECOND",
                valL: formatAps(pL),
                valR: formatAps(pR),
                winL: pL.apsAvg > pR.apsAvg,
                winR: pR.apsAvg > pL.apsAvg
            }
        ];

        var g = box.graphics;
        var y:Float = 7 + HEADER_ROW_H;
        for (i in 0...rows.length) {
            var r = rows[i];
            if (i % 2 == 0) {
                g.beginFill(UiKit.WHITE, 0.05);
                g.drawRect(16, y, BOX_W - 32, ROW_H);
                g.endFill();
            }
            var cy = y + ROW_H / 2;
            UiKit.textAt(box, r.label, 0, cy, 12.5, UiKit.SOFT, UiKit.HEAVY).x = 32;
            drawValue(box, r.valL, LEFT_COL_X, cy, r.winL);
            if (two) drawValue(box, r.valR, RIGHT_COL_X, cy, r.winR);
            y += ROW_H;
        }

        // Dodge directions 3x3 heatmaps.
        var gridY = y + 6;
        UiKit.textAt(box, "DODGE DIRECTIONS", 0, gridY + 37, 12.5, UiKit.SOFT, UiKit.HEAVY).x = 32;
        drawDodgeGrid(box, pL.dodgeGrid, UiKit.TEAM_RED, LEFT_COL_X, gridY);
        if (two) drawDodgeGrid(box, pR.dodgeGrid, UiKit.TEAM_BLUE, RIGHT_COL_X, gridY);
    }

    function drawValue(box:Sprite, value:String, cx:Float, cy:Float, win:Bool):Void {
        var t = UiKit.textAt(box, value, cx, cy, value.length > 22 ? 12.5 : 14, win ? UiKit.CYAN : UiKit.WHITE, UiKit.HEAVY, COL_W - 40);
        if (win) UiKit.upMark(box.graphics, t.x - 9, cy, 9, UiKit.CYAN);
    }

    static function formatAps(p:GameReviewPlayer):String {
        return "Peak " + p.apsPeak
            + " · Avg " + GameReviewData.formatDecimal(p.apsAvg, true)
            + " · Med " + GameReviewData.formatDecimal(p.apsMedian, false)
            + " · Low " + p.apsLowest;
    }

    /** Red (left) or blue (right) plate with the player's name, plus cycling arrows when there are more than two players. */
    function drawPlayerPlate(parent:Sprite, p:GameReviewPlayer, centerX:Float, y:Float, isLeft:Bool):Void {
        var multi = hasMultiPlayers();
        var w = multi ? 290.0 : 347.0;
        UiKit.namePlate(parent, p.name.toUpperCase(), centerX - w / 2, y, w, 35, isLeft ? UiKit.TEAM_RED : UiKit.TEAM_BLUE_PLATE, 17,
            true, p.portrait, p.portraitFile);
        if (!multi) return;
        UiKit.button(parent, "<", centerX - w / 2 - 34, y + 6, 26, 24, UiKit.WHITE, 13, function():Void {
            if (isLeft) cycleLeftPlayer(-1) else cycleRightPlayer(-1);
        });
        UiKit.button(parent, ">", centerX + w / 2 + 10, y + 6, 26, 24, UiKit.WHITE, 13, function():Void {
            if (isLeft) cycleLeftPlayer(1) else cycleRightPlayer(1);
        });
    }

    function drawDodgeGrid(parent:Sprite, grid:Array<Int>, color:Int, centerX:Float, y:Float):Void {
        var maxV = 1;
        for (v in grid) if (v > maxV) maxV = v;
        var cell:Float = 23.0;
        var gap:Float = 3.0;
        var x = centerX - (cell * 3 + gap * 2) / 2;
        var g = parent.graphics;
        for (r in 0...3) {
            for (c in 0...3) {
                var idx = r * 3 + c;
                var val = idx < grid.length ? grid[idx] : 0;
                var cx = x + c * (cell + gap);
                var cy = y + r * (cell + gap);
                var col = val > 0 ? blendColor(UiKit.CELL_OFF, color, 0.45 + 0.55 * (val / maxV)) : UiKit.CELL_OFF;
                g.beginFill(col, 1.0);
                g.drawRect(cx, cy, cell, cell);
                g.endFill();
                UiKit.textAt(parent, "" + val, cx + cell / 2, cy + cell / 2, 10, val > 0 ? UiKit.WHITE : UiKit.DIM, UiKit.HEAVY);
            }
        }
    }

    // ------------------------------------------------------------------ DAMAGE

    static function momentColor(type:String):Int {
        return switch (type) {
            case GameReviewMoments.MOMENT_KO: UiKit.TEAM_RED;
            case GameReviewMoments.MOMENT_LOW_DMG_KO: UiKit.ORANGE;
            case GameReviewMoments.MOMENT_LONGEST_COMBO: UiKit.CYAN;
            case GameReviewMoments.MOMENT_DAMAGE_SWING: UiKit.YELLOW;
            case GameReviewMoments.MOMENT_MISSED_KO: UiKit.PINK;
            default: UiKit.WHITE;
        };
    }

    static function momentLabel(type:String):String {
        return switch (type) {
            case GameReviewMoments.MOMENT_KO: "KO";
            case GameReviewMoments.MOMENT_LOW_DMG_KO: "EARLY KO";
            case GameReviewMoments.MOMENT_LONGEST_COMBO: "TRUE COMBO";
            case GameReviewMoments.MOMENT_DAMAGE_SWING: "DMG SWING";
            case GameReviewMoments.MOMENT_MISSED_KO: "MISSED KO";
            default: "MOMENT";
        };
    }

    function drawDamageTab(box:Sprite):Void {
        // Player plates.
        var px:Float = 28.0;
        for (p in match.players) {
            var name = p.name.toUpperCase();
            var w = Math.min(260.0, UiKit.buttonWidth(name, 15, 20) + 30 + UiKit.avatarExtra(35));
            if (px + w > BOX_W - 270) break;
            UiKit.namePlate(box, name, px, 19, w, 35, playerColor(p), 15, true, p.portrait, p.portraitFile);
            px += w + 15;
        }

        // Timeline legend on the right.
        var key = UiKit.textAt(box, "MATCH TIMELINE · CLICK MARKER", 0, 36, 12, UiKit.CAPTION, UiKit.HEAVY);
        key.x = Math.round(BOX_W - 28 - key.width);
        var g = box.graphics;
        g.lineStyle(2.5, UiKit.CYAN, 1.0);
        g.beginFill(UiKit.WHITE, 1.0);
        g.drawCircle(key.x - 13, 36, 4.5);
        g.endFill();
        g.lineStyle();

        // Plot bounds.
        var plotX:Float = 80.0;
        var plotY:Float = 80.0;
        var plotW:Float = BOX_W - plotX - 36.0;
        var plotH:Float = 228.0;

        var maxDmg:Int = 250;
        for (p in match.players) {
            for (pt in p.damageCurve) {
                if (pt.damage > maxDmg) maxDmg = pt.damage;
            }
        }
        var yMax = Std.int(Math.ceil(maxDmg / 50.0) * 50);
        if (yMax < 250) yMax = 250;
        var yStep = yMax > 450 ? 100 : 50;

        var yv = 0;
        while (yv <= yMax) {
            var py = plotY + plotH - (yv / yMax) * plotH;
            g.lineStyle(1, UiKit.EDGE, yv == 0 ? 0.3 : 0.12);
            g.moveTo(plotX, py);
            g.lineTo(plotX + plotW, py);
            var ytf = UiKit.textAt(box, "" + yv, 0, py, 10.5, UiKit.CAPTION, UiKit.HEAVY);
            ytf.x = Math.round(plotX - 10 - ytf.width);
            yv += yStep;
        }

        var dur = match.durationMs > 0 ? match.durationMs : 60000;
        var xStep = dur > 240000 ? 60000 : (dur > 60000 ? 30000 : 10000);
        var tv = 0;
        while (tv <= dur) {
            var px2 = plotX + (tv / dur) * plotW;
            g.lineStyle(1, UiKit.EDGE, tv == 0 ? 0.3 : 0.1);
            g.moveTo(px2, plotY);
            g.lineTo(px2, plotY + plotH);
            UiKit.textAt(box, GameReviewData.formatDuration(tv), px2, plotY + plotH + 15, 10.5, UiKit.CAPTION, UiKit.HEAVY);
            tv += xStep;
        }
        g.lineStyle();

        // Step curves.
        for (p in match.players) {
            if (p.damageCurve == null || p.damageCurve.length == 0) continue;
            var color = playerColor(p);
            g.lineStyle(3, color, 1.0);
            for (i in 0...p.damageCurve.length) {
                var pt = p.damageCurve[i];
                var px3 = plotX + Math.min(1.0, Math.max(0.0, pt.timeMs / dur)) * plotW;
                var py3 = plotY + plotH - Math.min(1.0, Math.max(0.0, pt.damage / yMax)) * plotH;
                if (i == 0) g.moveTo(px3, py3) else g.lineTo(px3, py3);
            }
            g.lineStyle();
        }

        // Interactive moment markers overlaid on the timeline.
        if (hasMoments()) {
            if (selectedMoment < 0 || selectedMoment >= moments.length) selectedMoment = 0;
            var sel = moments[selectedMoment];
            var selX = plotX + Math.min(1.0, Math.max(0.0, sel.tick / dur)) * plotW;
            g.lineStyle(2, momentColor(sel.type), 0.7);
            g.moveTo(selX, plotY);
            g.lineTo(selX, plotY + plotH);
            g.lineStyle();

            var railRow = 0;
            var lastRailX = -100.0;
            for (i in 0...moments.length) {
                var m = moments[i];
                var isSel = (i == selectedMoment);
                var isKo = m.type == GameReviewMoments.MOMENT_KO || m.type == GameReviewMoments.MOMENT_LOW_DMG_KO;
                var mx = plotX + Math.min(1.0, Math.max(0.0, m.tick / dur)) * plotW;
                var my:Float;
                if (isKo) {
                    my = plotY + plotH - Math.min(1.0, Math.max(0.0, m.damage / yMax)) * plotH;
                } else {
                    if (Math.abs(mx - lastRailX) < 18.0) railRow = (railRow + 1) % 2 else railRow = 0;
                    lastRailX = mx;
                    my = plotY + 14.0 + railRow * 16.0;
                }

                var col = momentColor(m.type);
                if (!isSel) {
                    g.lineStyle(1, col, 0.3);
                    g.moveTo(mx, my);
                    g.lineTo(mx, plotY + plotH);
                    g.lineStyle();
                }

                var marker = new Sprite();
                marker.x = mx;
                marker.y = my;
                marker.buttonMode = true;
                marker.useHandCursor = true;
                var mg = marker.graphics;
                // Generous transparent hit area for easy clicking.
                mg.beginFill(0x000000, 0.001);
                mg.drawCircle(0, 0, 13);
                mg.endFill();

                if (isSel) {
                    mg.lineStyle(2.5, UiKit.WHITE, 0.95);
                    mg.drawCircle(0, 0, 9.5);
                    mg.lineStyle();
                }
                if (isKo) {
                    mg.lineStyle(2.5, col, 1.0);
                    mg.beginFill(UiKit.WHITE, 1.0);
                    mg.drawCircle(0, 0, isSel ? 6.0 : 5.0);
                    mg.endFill();
                    mg.lineStyle();
                } else {
                    UiKit.diamond(mg, 0, 0, isSel ? 7.0 : 5.5, col);
                    mg.lineStyle(1.5, UiKit.WHITE, isSel ? 1.0 : 0.75);
                    mg.moveTo(0, -(isSel ? 7.0 : 5.5));
                    mg.lineTo(isSel ? 7.0 : 5.5, 0);
                    mg.lineTo(0, isSel ? 7.0 : 5.5);
                    mg.lineTo(-(isSel ? 7.0 : 5.5), 0);
                    mg.lineTo(0, -(isSel ? 7.0 : 5.5));
                    mg.lineStyle();
                }

                final idx = i;
                marker.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                    if (e != null && e.stopPropagation != null) e.stopPropagation();
                    selectMomentIndex(idx);
                });
                box.addChild(marker);
            }
        }

        drawMomentInspector(box, 344);
    }

    /** Selected moment explanation card + clickable moment strip. */
    function drawMomentInspector(box:Sprite, top:Float):Void {
        if (!hasMoments()) {
            UiKit.textAt(box, "NO KEY MOMENTS RECORDED IN THIS MATCH", BOX_W / 2, top + 45, 13, UiKit.CAPTION, UiKit.HEAVY);
            return;
        }
        var m = moments[selectedMoment];
        var accent = momentColor(m.type);
        var cardX = 28.0;
        var cardW = BOX_W - 56.0;
        var cardH = 84.0;

        var card = new Sprite();
        card.x = cardX;
        card.y = top;
        box.addChild(card);
        UiKit.well(card.graphics, 0, 0, cardW, cardH, 10, 0.8);
        card.graphics.beginFill(accent, 1.0);
        card.graphics.drawRect(0, 8, 5, cardH - 16);
        card.graphics.endFill();

        var timeTf = UiKit.textAt(card, GameReviewData.formatDuration(m.tick), 0, cardH / 2 - 12, 26, accent, UiKit.HEAVY);
        timeTf.x = 22;

        var chipW = UiKit.chip(card, momentLabel(m.type), 22, cardH / 2 + 16, accent, 20, false, UiKit.INK);
        var textX = Math.round(Math.max(22 + timeTf.width, 22 + chipW) + 24);

        // Prev / Next buttons + counter on the right.
        var navX = cardW - 140;
        UiKit.button(card, "<", navX, 14, 30, 26, UiKit.WHITE, 14, function():Void stepMoment(-1));
        UiKit.textAt(card, (selectedMoment + 1) + " / " + moments.length, navX + 54, 27, 13, UiKit.SOFT, UiKit.HEAVY);
        UiKit.button(card, ">", navX + 80, 14, 30, 26, UiKit.WHITE, 14, function():Void stepMoment(1));

        // Player tags involved in the moment (actor -> target).
        var px = textX * 1.0;
        var shownPlayers = 0;
        for (eid in m.players) {
            var p = playerByEnt(eid);
            if (p == null) continue;
            if (shownPlayers > 0) {
                var arrow = UiKit.textAt(card, "->", px + 2, 26, 12, UiKit.CAPTION, UiKit.HEAVY);
                px += arrow.width + 8;
            }
            px += UiKit.chip(card, p.name.toUpperCase(), px, 26, playerColor(p), 20, true, UiKit.WHITE) + 6;
            shownPlayers++;
            if (px > navX - 40) break;
        }

        var maxExplW = cardW - textX - 24;
        var explTf = UiKit.textAt(card, m.explanation, 0, 56, 17, UiKit.WHITE, UiKit.BOLD, maxExplW);
        explTf.x = textX;

        // Clickable moment pills below the card.
        var maxPills = 7;
        var start = 0;
        if (moments.length > maxPills) {
            start = clampInt(selectedMoment - Std.int(maxPills / 2), 0, moments.length - maxPills);
        }
        var end = Std.int(Math.min(moments.length, start + maxPills));
        var count = end - start;
        var gap = 10.0;
        var pillW = (cardW - gap * (count - 1)) / count;
        var pillY = top + cardH + 12;
        var pillH = 34.0;
        for (idx in start...end) {
            var mi = moments[idx];
            var col = momentColor(mi.type);
            var isSel = (idx == selectedMoment);
            var pill = new Sprite();
            pill.x = cardX + (idx - start) * (pillW + gap);
            pill.y = pillY;
            pill.buttonMode = true;
            pill.useHandCursor = true;
            UiKit.plate(pill.graphics, 0, 0, pillW, pillH, isSel ? col : UiKit.WELL, isSel ? 0.95 : 0.75, 6, 0);
            var label = GameReviewData.formatDuration(mi.tick) + " · " + momentLabel(mi.type);
            UiKit.textAt(pill, label, pillW / 2, pillH / 2, 11.5, isSel ? UiKit.INK : UiKit.SOFT, UiKit.HEAVY, pillW - 12);
            final targetIdx = idx;
            pill.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                if (e != null && e.stopPropagation != null) e.stopPropagation();
                selectMomentIndex(targetIdx);
            });
            box.addChild(pill);
        }
    }

    // ------------------------------------------------------------------ ATTACKS

    function drawAttacksTab():Void {
        drawAttackColumn(playerAt(leftIdx), BOX_X, attackScrollLeft, true);
        if (match.players.length > 1) {
            drawAttackColumn(playerAt(rightIdx), BOX_X + COLUMN_W + COLUMN_GAP, attackScrollRight, false);
        }
    }

    function drawAttackColumn(p:Null<GameReviewPlayer>, x:Float, scroll:Int, isLeft:Bool):Void {
        if (p == null) return;
        var w = COLUMN_W;
        var col = new Sprite();
        col.x = x;
        col.y = BOX_Y;
        UiKit.panel(col.graphics, 0, 0, w, BOX_H, BOX_CUT, 4);
        bodyLayer.addChild(col);

        // Header: name plate, cycling arrows, attack count.
        var name = p.name.toUpperCase();
        var plateW = Math.min(300.0, UiKit.buttonWidth(name, 17, 20) + 34 + UiKit.avatarExtra(35));
        UiKit.namePlate(col, name, 20, 19, plateW, 35, isLeft ? UiKit.TEAM_RED : UiKit.TEAM_BLUE_PLATE, 17, true,
            p.portrait, p.portraitFile);
        if (hasMultiPlayers()) {
            UiKit.button(col, "<", 20 + plateW + 10, 25, 26, 24, UiKit.WHITE, 13, function():Void {
                if (isLeft) cycleLeftPlayer(-1) else cycleRightPlayer(-1);
            });
            UiKit.button(col, ">", 20 + plateW + 42, 25, 26, 24, UiKit.WHITE, 13, function():Void {
                if (isLeft) cycleLeftPlayer(1) else cycleRightPlayer(1);
            });
        }
        var list = p.attacks;
        var count = list != null ? list.length : 0;
        var countTf = UiKit.textAt(col, count + (count == 1 ? " ATTACK USED" : " ATTACKS USED"), 0, 37, 11.5, UiKit.CAPTION, UiKit.HEAVY);
        countTf.x = Math.round(w - 24 - countTf.width);

        if (count == 0) {
            UiKit.textAt(col, "No attack data recorded.", w / 2, ATK_LIST_Y + 40, 13, UiKit.CAPTION, UiKit.STRONG);
            return;
        }

        var maxDmg = 1;
        for (a in list) if (a.damage > maxDmg) maxDmg = a.damage;
        var maxS = maxScroll(count);
        var s = clampInt(scroll, 0, maxS);
        var end = s + ATK_VISIBLE_ROWS;
        if (end > count) end = count;

        var g = col.graphics;
        var rowW = w - 40;
        var barW = 115.0;
        var barX = 20 + rowW - 200;
        var ry = ATK_LIST_Y;
        for (i in s...end) {
            var atk = list[i];
            UiKit.well(g, 20, ry, rowW, ATK_ROW_FILL, 8, 0.75);
            var cy = ry + ATK_ROW_FILL / 2;
            placeWeaponIcon(col, atk.weaponKey, 34, cy - 17, 34);

            var titleX = 82.0;
            var title = UiKit.textAt(col, atk.name.toUpperCase(), 0, cy - 8, 14.5, UiKit.WHITE, UiKit.HEAVY, barX - titleX - (atk.kos > 0 ? 58 : 12));
            title.x = titleX;
            if (atk.kos > 0) {
                UiKit.chip(col, atk.kos + " KO", title.x + title.width + 8, cy - 15, UiKit.PINK, 15, false, UiKit.WHITE);
            }
            var hitLabel = atk.hits == 1 ? " hit" : " hits";
            UiKit.textAt(col, atk.hits + hitLabel + " · used " + atk.uses + "x", 0, cy + 9, 10, UiKit.CAPTION, UiKit.STRONG,
                barX - titleX - 12).x = titleX;

            UiKit.meter(g, barX, cy - 3, barW, 6, atk.damage / maxDmg);
            var unit = UiKit.textAt(col, "DMG", 0, cy + 1, 8.5, UiKit.CAPTION, UiKit.HEAVY);
            unit.x = Math.round(20 + rowW - 16 - unit.width);
            var dmg = UiKit.textAt(col, "" + atk.damage, 0, cy, 17, atk.damage > 0 ? UiKit.CYAN : UiKit.WHITE, UiKit.HEAVY);
            dmg.x = Math.round(unit.x - 4 - dmg.width);

            ry += ATK_ROW_H;
        }

        // Scrollbar when the list overflows.
        if (count > ATK_VISIBLE_ROWS) {
            var trackH = ATK_VISIBLE_ROWS * ATK_ROW_H - (ATK_ROW_H - ATK_ROW_FILL);
            var trackX = w - 14;
            g.beginFill(UiKit.WELL, 0.8);
            g.drawRect(trackX, ATK_LIST_Y, 4, trackH);
            g.endFill();
            var thumbH = Math.max(24.0, trackH * (ATK_VISIBLE_ROWS / count));
            var thumbY = ATK_LIST_Y + (maxS > 0 ? (trackH - thumbH) * (s / maxS) : 0.0);
            g.beginFill(UiKit.CYAN, 0.9);
            g.drawRect(trackX, thumbY, 4, thumbH);
            g.endFill();
        }
    }

    // ------------------------------------------------------------------ HELPERS

    function placeWeaponIcon(parent:Sprite, weaponKey:String, x:Float, y:Float, size:Float):Void {
        if (weaponKey == null || weaponKey == "" || weaponKey == "Unarmed") return;
        #if !eval
        var icon = ProfileStats.weaponIcon(weaponKey);
        if (icon != null) {
            var b = icon.getBounds(icon);
            if (b != null && b.width > 0 && b.height > 0) {
                var sc = Math.min(size / b.width, size / b.height);
                icon.scaleX = sc;
                icon.scaleY = sc;
                icon.x = Math.round(x + (size - b.width * sc) * 0.5 - b.x * sc);
                icon.y = Math.round(y + (size - b.height * sc) * 0.5 - b.y * sc);
                try {
                    icon.transform.colorTransform = new ColorTransform(0.25, 0.94, 0.81, 1.0);
                } catch (_:Dynamic) {}
                parent.addChild(icon);
                return;
            }
        }
        #end
    }

    static function blendColor(c0:Int, c1:Int, t:Float):Int {
        var r0 = (c0 >> 16) & 0xFF;
        var g0 = (c0 >> 8) & 0xFF;
        var b0 = c0 & 0xFF;
        var r1 = (c1 >> 16) & 0xFF;
        var g1 = (c1 >> 8) & 0xFF;
        var b1 = c1 & 0xFF;
        var r = Std.int(r0 + (r1 - r0) * t);
        var g = Std.int(g0 + (g1 - g0) * t);
        var b = Std.int(b0 + (b1 - b0) * t);
        return (r << 16) | (g << 8) | b;
    }

    static function clearSprite(s:Sprite):Void {
        while (s.numChildren > 0) s.removeChildAt(0);
        s.graphics.clear();
    }
}
