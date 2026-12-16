package bh.platform;

import bh.platform.CoachWidget;
import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.events.MouseEvent;

/**
 * Tab 0 (REVIEW): precision cards, Chess.com rating tier table, animated coach speech,
 * and scrollable rated move list.
 */
class GameReviewReviewTab {
    public static inline var VISIBLE_ROWS:Int = 6;

    public static function draw(
        box:Sprite,
        match:GameReviewMatch,
        report:MatchReviewReport,
        coach:CoachWidget,
        pL:Null<GameReviewPlayer>,
        pR:Null<GameReviewPlayer>,
        selectedMove:Int,
        reviewScroll:Int,
        playerColor:GameReviewPlayer->Int,
        playerByEnt:Int->Null<GameReviewPlayer>,
        onSelectMove:Int->Void,
        onCycleCoach:Int->Void,
        onWatchReplay:Null<Int->Void>
    ):Void {
        if (pL == null) return;
        var sL = report.byEnt.get(pL.entId);
        var sR = pR != null ? report.byEnt.get(pR.entId) : null;

        // Left column: Precision %, Est. Elo, and Chess.com classification table.
        var leftW = 524.0;
        var cardW = pR != null ? (leftW - 14.0) * 0.5 : leftW;
        drawReviewPlayerCard(box, pL, sL, 28, 20, cardW, playerColor);
        if (pR != null) {
            drawReviewPlayerCard(box, pR, sR, 28 + cardW + 14.0, 20, cardW, playerColor);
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
        var rw = GameReviewPanel.BOX_W - rx - 28.0;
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
        UiKit.button(box, "<", rx + 190, cy, 26, 22, UiKit.WHITE, 12, function():Void onCycleCoach(-1));
        UiKit.button(box, ">", rx + 222, cy, 26, 22, UiKit.WHITE, 12, function():Void onCycleCoach(1));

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
        var maxS = actions.length - VISIBLE_ROWS;
        if (maxS < 0) maxS = 0;
        var start = GameReviewPanel.clampInt(reviewScroll, 0, maxS);
        var end = Std.int(Math.min(actions.length, start + VISIBLE_ROWS));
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
                onSelectMove(targetIdx);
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

    static function drawReviewPlayerCard(
        box:Sprite,
        p:GameReviewPlayer,
        s:Null<PlayerReviewSummary>,
        x:Float,
        y:Float,
        w:Float,
        playerColor:GameReviewPlayer->Int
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
        if (p.apiElo > 0) {
            UiKit.textAt(box, "API " + p.apiElo, 0, y + 95, 9.0, UiKit.CAPTION, UiKit.HEAVY).x = x + w - 102;
        }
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
}
