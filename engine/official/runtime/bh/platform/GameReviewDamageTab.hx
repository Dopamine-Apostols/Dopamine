package bh.platform;

import bh.platform.GameReviewData;
import bh.platform.GameReviewMoments;
import flash.display.Sprite;
import flash.events.MouseEvent;

/**
 * Tab 2 (DAMAGE): per-player damage step curves, interactive key-moment timeline markers,
 * and the selected moment inspector strip.
 */
class GameReviewDamageTab {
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

    public static function draw(
        box:Sprite,
        match:GameReviewMatch,
        moments:Array<GameReviewMoment>,
        selectedMoment:Int,
        playerColor:GameReviewPlayer->Int,
        playerByEnt:Int->Null<GameReviewPlayer>,
        onSelectMoment:Int->Void,
        onStepMoment:Int->Void
    ):Void {
        // Player plates.
        var px:Float = 28.0;
        for (p in match.players) {
            var name = p.name.toUpperCase();
            var w = Math.min(260.0, UiKit.buttonWidth(name, 15, 20) + 30 + UiKit.avatarExtra(35));
            if (px + w > GameReviewPanel.BOX_W - 270) break;
            UiKit.namePlate(box, name, px, 19, w, 35, playerColor(p), 15, true, p.portrait, p.portraitFile);
            px += w + 15;
        }

        // Timeline legend on the right.
        var key = UiKit.textAt(box, "MATCH TIMELINE · CLICK MARKER", 0, 36, 12, UiKit.CAPTION, UiKit.HEAVY);
        key.x = Math.round(GameReviewPanel.BOX_W - 28 - key.width);
        var g = box.graphics;
        g.lineStyle(2.5, UiKit.CYAN, 1.0);
        g.beginFill(UiKit.WHITE, 1.0);
        g.drawCircle(key.x - 13, 36, 4.5);
        g.endFill();
        g.lineStyle();

        // Plot bounds.
        var plotX:Float = 80.0;
        var plotY:Float = 80.0;
        var plotW:Float = GameReviewPanel.BOX_W - plotX - 36.0;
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
        var hasMom = moments != null && moments.length > 0;
        if (hasMom) {
            var selIdx = (selectedMoment < 0 || selectedMoment >= moments.length) ? 0 : selectedMoment;
            var sel = moments[selIdx];
            var selX = plotX + Math.min(1.0, Math.max(0.0, sel.tick / dur)) * plotW;
            g.lineStyle(2, momentColor(sel.type), 0.7);
            g.moveTo(selX, plotY);
            g.lineTo(selX, plotY + plotH);
            g.lineStyle();

            var railRow = 0;
            var lastRailX = -100.0;
            for (i in 0...moments.length) {
                var m = moments[i];
                var isSel = (i == selIdx);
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
                    onSelectMoment(idx);
                });
                box.addChild(marker);
            }
        }

        drawMomentInspector(box, 344, moments, selectedMoment, playerColor, playerByEnt, onSelectMoment, onStepMoment);
    }

    /** Selected moment explanation card + clickable moment strip. */
    static function drawMomentInspector(
        box:Sprite,
        top:Float,
        moments:Array<GameReviewMoment>,
        selectedMoment:Int,
        playerColor:GameReviewPlayer->Int,
        playerByEnt:Int->Null<GameReviewPlayer>,
        onSelectMoment:Int->Void,
        onStepMoment:Int->Void
    ):Void {
        if (moments == null || moments.length == 0) {
            UiKit.textAt(box, "NO KEY MOMENTS RECORDED IN THIS MATCH", GameReviewPanel.BOX_W / 2, top + 45, 13, UiKit.CAPTION, UiKit.HEAVY);
            return;
        }
        var selIdx = (selectedMoment < 0 || selectedMoment >= moments.length) ? 0 : selectedMoment;
        var m = moments[selIdx];
        var accent = momentColor(m.type);
        var cardX = 28.0;
        var cardW = GameReviewPanel.BOX_W - 56.0;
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
        UiKit.button(card, "<", navX, 14, 30, 26, UiKit.WHITE, 14, function():Void onStepMoment(-1));
        UiKit.textAt(card, (selIdx + 1) + " / " + moments.length, navX + 54, 27, 13, UiKit.SOFT, UiKit.HEAVY);
        UiKit.button(card, ">", navX + 80, 14, 30, 26, UiKit.WHITE, 14, function():Void onStepMoment(1));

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
            start = GameReviewPanel.clampInt(selIdx - Std.int(maxPills / 2), 0, moments.length - maxPills);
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
            var isSel = (idx == selIdx);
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
                onSelectMoment(targetIdx);
            });
            box.addChild(pill);
        }
    }
}
