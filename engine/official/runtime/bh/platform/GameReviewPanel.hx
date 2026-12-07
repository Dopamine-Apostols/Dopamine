package bh.platform;

import bh.platform.GameReviewData;
import flash.display.DisplayObject;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import flash.geom.ColorTransform;
import flash.text.TextField;

/**
 * Full-modal Match Stats overlay (Summary, Damage Graph, Attacks Breakdown).
 * Designed on a 1280x720 logical canvas uniformly scaled to the stage.
 * Uses only stable/aliased identifiers.
 */
class GameReviewPanel {
    static inline var PANEL_W:Float = 1280.0;
    static inline var PANEL_H:Float = 720.0;

    static inline var BG:Int = 0x081523;
    static inline var PANEL_BG:Int = 0x0B1B2B;
    static inline var ROW_ODD:Int = 0x0F2235;
    static inline var ROW_EVEN:Int = 0x0A1827;
    static inline var CYAN:Int = 0x38F2D8;
    static inline var MUTED:Int = 0x8FA4BD;
    static inline var GRID_LINE:Int = 0x1A334B;
    static inline var CELL_OFF:Int = 0x162536;
    static inline var BTN_DARK:Int = 0x12263A;
    static inline var EDGE:Int = 0x244667;

    static inline var CONTENT_X:Float = 24.0;
    static inline var CONTENT_W:Float = 1232.0;
    static inline var BOX_Y:Float = 104.0;
    static inline var BOX_H:Float = 534.0;

    static inline var ATK_ROW_H:Float = 42.0;
    static inline var ATK_VISIBLE_ROWS:Int = 11;

    static final TABS:Array<String> = ["SUMMARY", "DAMAGE", "ATTACKS"];

    public var isOpen(default, null):Bool = false;
    public var activeTab(default, null):Int = 0;

    var stage:Null<Stage> = null;
    var root:Null<Sprite> = null;
    var scrim:Null<Sprite> = null;
    var modal:Null<Sprite> = null;
    var headerLayer:Null<Sprite> = null;
    var bodyLayer:Null<Sprite> = null;
    var footerLayer:Null<Sprite> = null;

    var match:Null<GameReviewMatch> = null;
    var onCloseCb:Null<Void->Void> = null;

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
        if (root != null && root.parent != null) {
            root.parent.removeChild(root);
        }
    }

    public function tick():Void {
        if (!isOpen || stage == null || root == null) return;
        Layers.put(root, Layers.screens(), stage, false);
        var sw = stage.stageWidth;
        var sh = stage.stageHeight;
        if (sw != lastW || sh != lastH) {
            layout();
        }
    }

    public function hasMultiPlayers():Bool {
        return match != null && match.players != null && match.players.length > 2;
    }

    public function setTab(idx:Int):Void {
        if (!isOpen) return;
        var next = (idx % TABS.length + TABS.length) % TABS.length;
        if (next == activeTab) return;
        activeTab = next;
        redrawHeader();
        redrawBody();
        redrawFooter();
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
        if (!isOpen || activeTab != 2 || match == null) return;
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
            scrim = new Sprite();
            scrim.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
                triggerClose();
            });
            root.addChild(scrim);

            modal = new Sprite();
            modal.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                if (e != null && e.stopPropagation != null) e.stopPropagation();
            });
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
        scrim.graphics.beginFill(0x030911, 0.86);
        scrim.graphics.drawRect(0, 0, sw, sh);
        scrim.graphics.endFill();

        var scale = Math.min(sw / PANEL_W, sh / PANEL_H);
        if (scale <= 0) scale = 1.0;
        modal.scaleX = scale;
        modal.scaleY = scale;
        modal.x = Math.round((sw - PANEL_W * scale) * 0.5);
        modal.y = Math.round((sh - PANEL_H * scale) * 0.5);

        modal.graphics.clear();
        modal.graphics.beginFill(BG, 0.99);
        modal.graphics.drawRect(0, 0, PANEL_W, PANEL_H);
        modal.graphics.endFill();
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
        if (!isOpen || activeTab != 2) return;
        var step = e.delta > 0 ? -2 : 2;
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

    function redrawHeader():Void {
        if (headerLayer == null) return;
        clearSprite(headerLayer);

        // Title
        UiKit.text(headerLayer, "MATCH STATS", CONTENT_X, 14, 30, UiKit.WHITE, UiKit.BOLD);

        // BACK button top-right
        drawActionButton(headerLayer, "BACK", 1072, 16, 184, 36, UiKit.WHITE, UiKit.NAVY_TEXT, triggerClose);

        // Tabs row
        var tabW:Float = 152.0;
        var tabH:Float = 32.0;
        var tabY:Float = 58.0;
        var tabGap:Float = 24.0;
        for (i in 0...TABS.length) {
            var tx = CONTENT_X + i * (tabW + tabGap);
            var active = (i == activeTab);
            var btn = new Sprite();
            btn.x = tx;
            btn.y = tabY;
            btn.buttonMode = true;
            btn.useHandCursor = true;
            drawSlantBox(btn, tabW, tabH, active ? CYAN : UiKit.WHITE, 6.0);
            var tf = UiKit.text(btn, TABS[i], tabW * 0.5, 6, 14, UiKit.NAVY_TEXT, UiKit.BOLD, 0, true);
            tf.x = Math.round((tabW - tf.width) * 0.5);
            var tabIdx = i;
            btn.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
                setTab(tabIdx);
            });
            headerLayer.addChild(btn);
        }

        // Cyan divider line below tabs
        var g = headerLayer.graphics;
        g.clear();
        g.beginFill(CYAN, 0.92);
        g.drawRect(0, 95, PANEL_W, 2);
        g.endFill();
    }

    function redrawFooter():Void {
        if (footerLayer == null || match == null) return;
        clearSprite(footerLayer);

        // DONE button bottom-left
        drawActionButton(footerLayer, "DONE", CONTENT_X, 668, 178, 36, UiKit.WHITE, UiKit.NAVY_TEXT, triggerClose);

        // Mode & Match Duration
        var modeTf = UiKit.text(footerLayer, match.mode, 232, 676, 13, MUTED, UiKit.BOLD);
        var durStr = GameReviewData.formatDuration(match.durationMs);
        UiKit.text(footerLayer, durStr, 232 + modeTf.width + 10, 676, 13, CYAN, UiKit.BOLD);

        // Right-aligned key legend
        var legend = hasMultiPlayers()
            ? "[ ] TABS    - = PLAYERS    UP/DN SCROLL    ESC BACK"
            : "[ ] TABS    UP/DN SCROLL    ESC BACK";
        var ltf = UiKit.text(footerLayer, legend, 0, 677, 12, MUTED, UiKit.MEDIUM);
        ltf.x = PANEL_W - CONTENT_X - ltf.width;
    }

    function redrawBody():Void {
        if (bodyLayer == null || match == null) return;
        clearSprite(bodyLayer);

        // Main box background
        var box = new Sprite();
        box.x = CONTENT_X;
        box.y = BOX_Y;
        box.graphics.beginFill(PANEL_BG, 0.96);
        box.graphics.lineStyle(1, EDGE, 0.7);
        box.graphics.drawRect(0, 0, CONTENT_W, BOX_H);
        box.graphics.endFill();
        bodyLayer.addChild(box);

        switch (activeTab) {
            case 0: drawSummaryTab(box);
            case 1: drawDamageTab(box);
            case 2: drawAttacksTab(box);
            default: drawSummaryTab(box);
        }
    }

    // ------------------------------------------------------------------ SUMMARY
    function drawSummaryTab(box:Sprite):Void {
        var pL = playerAt(leftIdx);
        var pR = playerAt(rightIdx);
        if (pL == null) return;
        if (pR == null) pR = pL;

        var leftColX:Float = 468.0;
        var rightColX:Float = 956.0;

        // Player column headers
        drawPlayerHeader(box, pL, leftColX, 10, true, hasMultiPlayers());
        if (match.players.length > 1) {
            drawPlayerHeader(box, pR, rightColX, 10, false, hasMultiPlayers());
        }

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

        var y:Float = 46.0;
        var rowH:Float = 25.0;
        for (i in 0...rows.length) {
            var r = rows[i];
            var bg = (i % 2 == 0) ? ROW_ODD : ROW_EVEN;
            box.graphics.beginFill(bg, 0.95);
            box.graphics.drawRect(8, y, CONTENT_W - 16, rowH);
            box.graphics.endFill();

            var valSizeL = r.valL.length > 20 ? 12.5 : 13.5;
            var valSizeR = r.valR.length > 20 ? 12.5 : 13.5;
            UiKit.text(box, r.label, 24, y + 3, 13, MUTED, UiKit.BOLD);
            UiKit.text(box, r.valL, leftColX, y + 3, valSizeL, r.winL ? CYAN : UiKit.WHITE, UiKit.BOLD, 0, true);
            if (match.players.length > 1) {
                UiKit.text(box, r.valR, rightColX, y + 3, valSizeR, r.winR ? CYAN : UiKit.WHITE, UiKit.BOLD, 0, true);
            }
            y += rowH;
        }

        // Dodge Directions 3x3 Heatmaps
        var gridY = y + 6;
        UiKit.text(box, "DODGE DIRECTIONS", 24, gridY + 34, 13, MUTED, UiKit.BOLD);
        drawDodgeGrid(box, pL.dodgeGrid, pL.color, leftColX - 52, gridY);
        if (match.players.length > 1) {
            drawDodgeGrid(box, pR.dodgeGrid, pR.color, rightColX - 52, gridY);
        }
    }

    static function formatAps(p:GameReviewPlayer):String {
        return "Peak " + p.apsPeak
            + " | Avg " + GameReviewData.formatDecimal(p.apsAvg, true)
            + " | Med " + GameReviewData.formatDecimal(p.apsMedian, false)
            + " | Low " + p.apsLowest;
    }

    function drawPlayerHeader(
        parent:Sprite,
        p:GameReviewPlayer,
        centerX:Float,
        y:Float,
        isLeft:Bool,
        showArrows:Bool
    ):Void {
        var iconSize:Float = 26.0;
        var nameStr = p.name.toUpperCase();
        var tmp = UiKit.text(parent, nameStr, 0, y + 3, 15, p.color, UiKit.BOLD);
        UiKit.fit(tmp, 220);
        var totalW = iconSize + 8 + tmp.width;
        var startX = centerX - totalW * 0.5;

        placePortrait(parent, p, startX, y, iconSize);
        tmp.x = startX + iconSize + 8;

        if (showArrows) {
            drawMiniArrow(parent, "<", centerX - 154, y + 3, function() {
                if (isLeft) cycleLeftPlayer(-1) else cycleRightPlayer(-1);
            });
            drawMiniArrow(parent, ">", centerX + 132, y + 3, function() {
                if (isLeft) cycleLeftPlayer(1) else cycleRightPlayer(1);
            });
        }
    }

    function drawMiniArrow(parent:Sprite, label:String, x:Float, y:Float, onClick:Void->Void):Void {
        var b = new Sprite();
        b.x = x;
        b.y = y;
        b.buttonMode = true;
        b.useHandCursor = true;
        b.graphics.beginFill(BTN_DARK, 0.9);
        b.graphics.lineStyle(1, EDGE, 0.8);
        b.graphics.drawRoundRect(0, 0, 22, 22, 4, 4);
        b.graphics.endFill();
        var tf = UiKit.text(b, label, 11, 2, 13, UiKit.WHITE, UiKit.BOLD, 0, true);
        tf.x = Math.round((22 - tf.width) * 0.5);
        b.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void onClick());
        parent.addChild(b);
    }

    function drawDodgeGrid(parent:Sprite, grid:Array<Int>, baseColor:Int, x:Float, y:Float):Void {
        var maxV = 1;
        for (v in grid) if (v > maxV) maxV = v;
        var cellW:Float = 33.0;
        var cellH:Float = 26.0;
        var gap:Float = 3.0;

        for (r in 0...3) {
            for (c in 0...3) {
                var idx = r * 3 + c;
                var val = idx < grid.length ? grid[idx] : 0;
                var cx = x + c * (cellW + gap);
                var cy = y + r * (cellH + gap);
                var t = val > 0 ? (0.18 + 0.82 * (val / maxV)) : 0.0;
                var col = val > 0 ? blendColor(CELL_OFF, baseColor, t) : CELL_OFF;

                parent.graphics.beginFill(col, 0.98);
                parent.graphics.drawRect(cx, cy, cellW, cellH);
                parent.graphics.endFill();

                var tf = UiKit.text(parent, "" + val, cx + cellW * 0.5, cy + 4, 12, val > 0 ? UiKit.WHITE : MUTED, UiKit.BOLD, 0, true);
                tf.x = Math.round(cx + (cellW - tf.width) * 0.5);
            }
        }
    }

    // ------------------------------------------------------------------ DAMAGE
    function drawDamageTab(box:Sprite):Void {
        // Legend strip at top
        var lx:Float = 24.0;
        var ly:Float = 14.0;
        for (p in match.players) {
            box.graphics.beginFill(p.color, 1.0);
            box.graphics.drawRect(lx, ly + 5, 14, 14);
            box.graphics.endFill();
            lx += 20;

            placePortrait(box, p, lx, ly, 24);
            lx += 30;

            var nt = UiKit.text(box, p.name.toUpperCase(), lx, ly + 3, 14, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(nt, 145);
            lx += nt.width + 20;
            if (lx > CONTENT_W - 140) break;
        }

        var rLabel = UiKit.text(box, "DAMAGE", 0, 14, 13, MUTED, UiKit.BOLD);
        rLabel.x = CONTENT_W - 24 - rLabel.width;

        // Plot bounds
        var plotX:Float = 68.0;
        var plotY:Float = 56.0;
        var plotW:Float = CONTENT_W - 102.0;
        var plotH:Float = BOX_H - 96.0;

        // Compute Y ceiling (nearest 50 >= 250)
        var maxDmg:Int = 250;
        for (p in match.players) {
            for (pt in p.damageCurve) {
                if (pt.damage > maxDmg) maxDmg = pt.damage;
            }
        }
        var yMax = Std.int(Math.ceil(maxDmg / 50.0) * 50);
        if (yMax < 250) yMax = 250;
        var yStep = yMax > 450 ? 100 : 50;

        var g = box.graphics;
        // Horizontal grid & Y labels
        var yv = 0;
        while (yv <= yMax) {
            var py = plotY + plotH - (yv / yMax) * plotH;
            g.lineStyle(1, GRID_LINE, yv == 0 ? 0.95 : 0.65);
            g.moveTo(plotX, py);
            g.lineTo(plotX + plotW, py);
            var ytf = UiKit.text(box, "" + yv, 0, py - 8, 11, MUTED, UiKit.MEDIUM);
            ytf.x = plotX - 10 - ytf.width;
            yv += yStep;
        }

        // Vertical grid & X labels
        var dur = match.durationMs > 0 ? match.durationMs : 60000;
        var xStep = dur > 240000 ? 60000 : 30000;
        var tv = 0;
        while (tv <= dur) {
            var px = plotX + (tv / dur) * plotW;
            g.lineStyle(1, GRID_LINE, tv == 0 ? 0.95 : 0.6);
            g.moveTo(px, plotY);
            g.lineTo(px, plotY + plotH);
            var xtf = UiKit.text(box, GameReviewData.formatDuration(tv), px, plotY + plotH + 8, 11, MUTED, UiKit.MEDIUM, 0, true);
            xtf.x = Math.round(px - xtf.width * 0.5);
            tv += xStep;
        }

        // Plot each player's step curve + KO dots
        for (p in match.players) {
            if (p.damageCurve == null || p.damageCurve.length == 0) continue;
            g.lineStyle(2.2, p.color, 0.95);
            for (i in 0...p.damageCurve.length) {
                var pt = p.damageCurve[i];
                var px = plotX + Math.min(1.0, Math.max(0.0, pt.timeMs / dur)) * plotW;
                var py = plotY + plotH - Math.min(1.0, Math.max(0.0, pt.damage / yMax)) * plotH;
                if (i == 0) g.moveTo(px, py);
                else g.lineTo(px, py);
            }
            for (pt in p.damageCurve) {
                if (!pt.isKO) continue;
                var px = plotX + Math.min(1.0, Math.max(0.0, pt.timeMs / dur)) * plotW;
                var py = plotY + plotH - Math.min(1.0, Math.max(0.0, pt.damage / yMax)) * plotH;
                g.lineStyle(2.0, UiKit.WHITE, 1.0);
                g.beginFill(p.color, 1.0);
                g.drawCircle(px, py, 4.5);
                g.endFill();
            }
        }
        g.lineStyle();
    }

    // ------------------------------------------------------------------ ATTACKS
    function drawAttacksTab(box:Sprite):Void {
        var colW = (CONTENT_W - 24) * 0.5;
        drawAttackColumn(box, playerAt(leftIdx), 8, 8, colW, BOX_H - 16, attackScrollLeft, true);
        if (match.players.length > 1) {
            drawAttackColumn(box, playerAt(rightIdx), 16 + colW, 8, colW, BOX_H - 16, attackScrollRight, false);
        }
    }

    function drawAttackColumn(
        parent:Sprite,
        p:Null<GameReviewPlayer>,
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        scroll:Int,
        isLeft:Bool
    ):Void {
        if (p == null) return;
        var col = new Sprite();
        col.x = x;
        col.y = y;
        col.graphics.beginFill(ROW_EVEN, 0.85);
        col.graphics.lineStyle(1, GRID_LINE, 0.7);
        col.graphics.drawRect(0, 0, w, h);
        col.graphics.endFill();
        parent.addChild(col);

        // Header bar
        placePortrait(col, p, 14, 10, 26);
        var nm = UiKit.text(col, p.name.toUpperCase(), 48, 13, 15, p.color, UiKit.BOLD);
        UiKit.fit(nm, w - 130);

        if (hasMultiPlayers()) {
            drawMiniArrow(col, "<", w - 62, 12, function() {
                if (isLeft) cycleLeftPlayer(-1) else cycleRightPlayer(-1);
            });
            drawMiniArrow(col, ">", w - 34, 12, function() {
                if (isLeft) cycleLeftPlayer(1) else cycleRightPlayer(1);
            });
        }

        // Scrollable rows
        var listY:Float = 46.0;
        var list = p.attacks;
        if (list == null || list.length == 0) {
            UiKit.text(col, "No attack data recorded.", 18, listY + 14, 13, MUTED, UiKit.MEDIUM);
            return;
        }

        var maxS = maxScroll(list.length);
        var s = clampInt(scroll, 0, maxS);
        var end = s + ATK_VISIBLE_ROWS;
        if (end > list.length) end = list.length;

        // Left teal accent bar along visible list
        col.graphics.beginFill(CYAN, 0.85);
        col.graphics.drawRect(8, listY + 2, 3, Math.min(ATK_VISIBLE_ROWS, list.length) * ATK_ROW_H - 4);
        col.graphics.endFill();

        var ry = listY;
        for (i in s...end) {
            var atk = list[i];
            if (i % 2 == 0) {
                col.graphics.beginFill(ROW_ODD, 0.45);
                col.graphics.drawRect(14, ry, w - 32, ATK_ROW_H - 2);
                col.graphics.endFill();
            }

            placeWeaponIcon(col, atk.weaponKey, 18, ry + 5, 28);
            var title = UiKit.text(col, atk.name, 54, ry + 3, 14, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(title, w - 76);

            var hitLabel = atk.hits == 1 ? "hit" : "hits";
            var sub = atk.damage + " damage, " + atk.hits + " " + hitLabel;
            if (atk.kos > 0) sub += ", " + atk.kos + (atk.kos == 1 ? " KO" : " KOs");
            sub += " (used " + atk.uses + "x)";
            var subTf = UiKit.text(col, sub, 54, ry + 21, 11.5, MUTED, UiKit.MEDIUM);
            UiKit.fit(subTf, w - 76);

            ry += ATK_ROW_H;
        }

        // Scrollbar thumb when list overflows
        if (list.length > ATK_VISIBLE_ROWS) {
            var trackH = h - listY - 12;
            var trackX = w - 12;
            col.graphics.beginFill(GRID_LINE, 0.5);
            col.graphics.drawRect(trackX, listY, 4, trackH);
            col.graphics.endFill();

            var thumbH = Math.max(24.0, trackH * (ATK_VISIBLE_ROWS / list.length));
            var thumbY = listY + (maxS > 0 ? (trackH - thumbH) * (s / maxS) : 0.0);
            col.graphics.beginFill(MUTED, 0.85);
            col.graphics.drawRoundRect(trackX, thumbY, 4, thumbH, 2, 2);
            col.graphics.endFill();
        }
    }

    // ------------------------------------------------------------------ HELPERS
    function placePortrait(parent:Sprite, p:GameReviewPlayer, x:Float, y:Float, size:Float):Void {
        if (p == null) return;
        #if !eval
        var icon:Null<DisplayObject> = RankedStats.portrait(p.portrait, p.portraitFile);
        if (icon != null) {
            var b = icon.getBounds(icon);
            if (b != null && b.width > 0 && b.height > 0) {
                var sc = Math.min(size / b.width, size / b.height);
                icon.scaleX = sc;
                icon.scaleY = sc;
                icon.x = Math.round(x + (size - b.width * sc) * 0.5 - b.x * sc);
                icon.y = Math.round(y + (size - b.height * sc) * 0.5 - b.y * sc);
                parent.addChild(icon);
                return;
            }
        }
        #end
        parent.graphics.beginFill(p.color, 0.9);
        parent.graphics.drawRoundRect(x, y, size, size, 4, 4);
        parent.graphics.endFill();
    }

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
                    icon.transform.colorTransform = new ColorTransform(0.32, 0.95, 0.88, 1.0);
                } catch (_:Dynamic) {}
                parent.addChild(icon);
                return;
            }
        }
        #end
    }

    static function drawActionButton(
        parent:Sprite,
        label:String,
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        fill:Int,
        textColor:Int,
        onClick:Void->Void
    ):Sprite {
        var btn = new Sprite();
        btn.x = x;
        btn.y = y;
        btn.buttonMode = true;
        btn.useHandCursor = true;
        drawSlantBox(btn, w, h, fill, 7.0);
        var tf = UiKit.text(btn, label, w * 0.5, (h - 20) * 0.5, 15, textColor, UiKit.BOLD, 0, true);
        tf.x = Math.round((w - tf.width) * 0.5);
        btn.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void onClick());
        parent.addChild(btn);
        return btn;
    }

    static function drawSlantBox(s:Sprite, w:Float, h:Float, fill:Int, slant:Float):Void {
        var g = s.graphics;
        g.clear();
        g.beginFill(fill, 0.98);
        g.moveTo(0, 0);
        g.lineTo(w, 0);
        g.lineTo(w - slant, h);
        g.lineTo(0, h);
        g.lineTo(0, 0);
        g.endFill();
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
