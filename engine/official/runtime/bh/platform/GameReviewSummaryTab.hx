package bh.platform;

import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.geom.ColorTransform;

/**
 * Tab 1 (SUMMARY) and Tab 3 (ATTACKS) renderers for GameReviewPanel.
 */
class GameReviewSummaryTab {
    static inline var HEADER_ROW_H:Float = 51.0;
    static inline var ROW_H:Float = 22.5;
    static inline var LEFT_COL_X:Float = 581.0;
    static inline var RIGHT_COL_X:Float = 965.0;
    static inline var COL_W:Float = 384.0;

    static inline var ATK_LIST_Y:Float = 66.0;
    static inline var ATK_ROW_H:Float = 57.0;
    static inline var ATK_ROW_FILL:Float = 49.0;
    public static inline var ATK_VISIBLE_ROWS:Int = 7;

    static function modeLabel(match:GameReviewMatch):String {
        var n = match.players.length;
        var format = n == 2 ? "1V1" : (match.isTeams && n == 4 ? "2V2" : n + " PLAYERS");
        return match.mode.toUpperCase() + " · " + format;
    }

    public static function drawSummary(
        box:Sprite,
        match:GameReviewMatch,
        pL:Null<GameReviewPlayer>,
        pR:Null<GameReviewPlayer>,
        multi:Bool,
        onCycleLeft:Int->Void,
        onCycleRight:Int->Void
    ):Void {
        if (pL == null) return;
        if (pR == null) pR = pL;
        var two = match.players.length > 1;

        UiKit.textAt(box, modeLabel(match), 0, 7 + HEADER_ROW_H / 2, 10.5, UiKit.CAPTION, UiKit.STRONG).x = 32;
        drawPlayerPlate(box, pL, LEFT_COL_X, 15, true, multi, onCycleLeft, onCycleRight);
        if (two) drawPlayerPlate(box, pR, RIGHT_COL_X, 15, false, multi, onCycleLeft, onCycleRight);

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
                g.drawRect(16, y, GameReviewPanel.BOX_W - 32, ROW_H);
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

    static function drawValue(box:Sprite, value:String, cx:Float, cy:Float, win:Bool):Void {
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
    static function drawPlayerPlate(
        parent:Sprite,
        p:GameReviewPlayer,
        centerX:Float,
        y:Float,
        isLeft:Bool,
        multi:Bool,
        onCycleLeft:Int->Void,
        onCycleRight:Int->Void
    ):Void {
        var w = multi ? 290.0 : 347.0;
        UiKit.namePlate(parent, p.name.toUpperCase(), centerX - w / 2, y, w, 35, isLeft ? UiKit.TEAM_RED : UiKit.TEAM_BLUE_PLATE, 17,
            true, p.portrait, p.portraitFile);
        if (!multi) return;
        UiKit.button(parent, "<", centerX - w / 2 - 34, y + 6, 26, 24, UiKit.WHITE, 13, function():Void {
            if (isLeft) onCycleLeft(-1) else onCycleRight(-1);
        });
        UiKit.button(parent, ">", centerX + w / 2 + 10, y + 6, 26, 24, UiKit.WHITE, 13, function():Void {
            if (isLeft) onCycleLeft(1) else onCycleRight(1);
        });
    }

    static function drawDodgeGrid(parent:Sprite, grid:Array<Int>, color:Int, centerX:Float, y:Float):Void {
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

    // ------------------------------------------------------------------ ATTACKS

    public static function drawAttacks(
        bodyLayer:Sprite,
        match:GameReviewMatch,
        pL:Null<GameReviewPlayer>,
        pR:Null<GameReviewPlayer>,
        scrollLeft:Int,
        scrollRight:Int,
        multi:Bool,
        onCycleLeft:Int->Void,
        onCycleRight:Int->Void
    ):Void {
        drawAttackColumn(bodyLayer, pL, GameReviewPanel.BOX_X, scrollLeft, true, multi, onCycleLeft, onCycleRight);
        if (match.players.length > 1) {
            drawAttackColumn(bodyLayer, pR, GameReviewPanel.BOX_X + GameReviewPanel.COLUMN_W + GameReviewPanel.COLUMN_GAP,
                scrollRight, false, multi, onCycleLeft, onCycleRight);
        }
    }

    static function drawAttackColumn(
        bodyLayer:Sprite,
        p:Null<GameReviewPlayer>,
        x:Float,
        scroll:Int,
        isLeft:Bool,
        multi:Bool,
        onCycleLeft:Int->Void,
        onCycleRight:Int->Void
    ):Void {
        if (p == null) return;
        var w = GameReviewPanel.COLUMN_W;
        var col = new Sprite();
        col.x = x;
        col.y = GameReviewPanel.BOX_Y;
        UiKit.panel(col.graphics, 0, 0, w, GameReviewPanel.BOX_H, GameReviewPanel.BOX_CUT, 4);
        bodyLayer.addChild(col);

        // Header: name plate, cycling arrows, attack count.
        var name = p.name.toUpperCase();
        var plateW = Math.min(300.0, UiKit.buttonWidth(name, 17, 20) + 34 + UiKit.avatarExtra(35));
        UiKit.namePlate(col, name, 20, 19, plateW, 35, isLeft ? UiKit.TEAM_RED : UiKit.TEAM_BLUE_PLATE, 17, true,
            p.portrait, p.portraitFile);
        if (multi) {
            UiKit.button(col, "<", 20 + plateW + 10, 25, 26, 24, UiKit.WHITE, 13, function():Void {
                if (isLeft) onCycleLeft(-1) else onCycleRight(-1);
            });
            UiKit.button(col, ">", 20 + plateW + 42, 25, 26, 24, UiKit.WHITE, 13, function():Void {
                if (isLeft) onCycleLeft(1) else onCycleRight(1);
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
        var s = GameReviewPanel.clampInt(scroll, 0, maxS);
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

    public static function maxScroll(total:Int):Int {
        var m = total - ATK_VISIBLE_ROWS;
        return m > 0 ? m : 0;
    }

    static function placeWeaponIcon(parent:Sprite, weaponKey:String, x:Float, y:Float, size:Float):Void {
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
}
