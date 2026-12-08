package bh.platform;

import bh.platform.ProfileStats;
import flash.display.Bitmap;
import flash.display.GradientType;
import flash.display.Graphics;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import flash.geom.Matrix;
import flash.text.TextField;

/**
 * Brawlhalla-styled Profile Analyzer (Overview, Ranked, Legends, Weapons, 2v2 Teams, Combat), full
 * screen after the mockup's "Player stats" pages: the arena art fills the window and the page is laid
 * out on the mockup's own 1920x1080 canvas, scaled uniformly and centred.
 * Supports Mouse (click + wheel), Keyboard, and Controller navigation.
 */
class ProfilePanel {
    // Design canvas: every coordinate below is a mockup pixel.
    static inline var PANEL_W:Float = 1920.0;
    static inline var PANEL_H:Float = 1080.0;
    static inline var MARGIN:Float = 60.0;
    static inline var CONTENT_W:Float = 1800.0;
    static inline var TAB_Y:Float = 158.0;
    static inline var TAB_H:Float = 52.0;
    static inline var TAB_GAP:Float = 18.0;
    static inline var MAIN_Y:Float = 238.0;
    static inline var MAIN_H:Float = 752.0;
    static inline var FOOTER_H:Float = 45.0;
    static inline var FOOTER_BOTTOM:Float = 22.0;
    /** Paged tabs: sort bar on top, then the table panel. */
    static inline var BAR_H:Float = 44.0;
    static inline var TABLE_Y:Float = 302.0;
    static inline var TABLE_H:Float = 688.0;
    /** Panel title strip height, corner cut and body side padding. */
    static inline var HEAD_H:Float = 54.0;
    static inline var PANEL_CUT:Float = 22.0;
    static inline var BODY_X:Float = 26.0;
    /** Table rows: left edge, content inset and column gap. */
    static inline var ROW_X:Float = 22.0;
    static inline var CELL_X:Float = 44.0;
    static inline var COL_GAP:Float = 12.0;
    static inline var PAGE_SIZE:Int = 8;
    static inline var FADE_MS:Float = 160.0;

    // Mockup colours on top of the UiKit palette.
    static inline var GOOD:Int = 0x35E39A;
    static inline var BAD:Int = 0xFF7A9C;
    static inline var SNOW:Int = 0x5FC8FF;
    static inline var TEXT:Int = 0xEAF3FF;
    static inline var DARK_BTN:Int = 0x123E7C;
    static inline var PANEL_TOP:Int = 0x0E3878;
    static inline var PANEL_BOTTOM:Int = 0x082456;

    static inline var BTN_WHITE:Int = 0;
    static inline var BTN_ON:Int = 1;
    static inline var BTN_DARK:Int = 2;

    static inline var LEFT:Int = 0;
    static inline var CENTER:Int = 1;
    static inline var RIGHT:Int = 2;

    static var TABS:Array<String> = ["OVERVIEW", "RANKED", "LEGENDS", "WEAPONS", "2V2 TEAMS", "COMBAT"];
    static var LEGEND_SORTS:Array<String> = ["Games", "Win %", "Level", "Time", "Ranked Elo", "KOs", "Damage"];
    static var WEAPON_SORTS:Array<String> = ["Time", "Damage", "KOs", "DPS", "s/KO", "Games", "Win %"];
    static var TEAM_SORTS:Array<String> = ["Rating", "Peak", "Games", "Win %"];

    public var isOpen(default, null):Bool = false;
    public var activeTab(default, null):Int = 0;

    var stage:Null<Stage> = null;
    var root:Null<Sprite> = null;
    var scrim:Null<Sprite> = null;
    var backdrop:Null<Bitmap> = null;
    var modal:Null<Sprite> = null;
    var headerLayer:Null<Sprite> = null;
    var tabLayer:Null<Sprite> = null;
    var bodyLayer:Null<Sprite> = null;
    var footerLayer:Null<Sprite> = null;

    var profile:Null<ProfileData> = null;
    var onCloseCb:Null<Void->Void> = null;
    var onRefreshCb:Null<Void->Void> = null;

    var legendSortIdx:Int = 0;
    var legendSortDesc:Bool = true;
    var legendPage:Int = 0;

    var weaponSortIdx:Int = 0;
    var weaponSortDesc:Bool = true;
    var weaponPage:Int = 0;

    var teamSortIdx:Int = 0;
    var teamSortDesc:Bool = true;
    var teamPage:Int = 0;

    var fadeStart:Int = -1;
    var lastW:Int = 0;
    var lastH:Int = 0;
    var wheelHooked:Bool = false;

    public function new() {}

    public function open(
        data:ProfileData,
        stageRef:Stage,
        onClose:Void->Void,
        onRefresh:Void->Void
    ):Void {
        if (stageRef == null) return;
        var sameTarget = isOpen && profile != null && data != null && profile.userId == data.userId;
        stage = stageRef;
        profile = data;
        onCloseCb = onClose;
        onRefreshCb = onRefresh;
        if (!sameTarget) {
            activeTab = 0;
            legendSortIdx = 0;
            legendSortDesc = true;
            legendPage = 0;
            weaponSortIdx = 0;
            weaponSortDesc = true;
            weaponPage = 0;
            teamSortIdx = 0;
            teamSortDesc = true;
            teamPage = 0;
            fadeStart = port.runtime.As3.getTimer();
        }
        isOpen = true;
        ensureTree();
        attachWheel();
        layout();
        redrawAll();
    }

    public function update(data:ProfileData):Void {
        if (!isOpen) return;
        profile = data;
        redrawHeader();
        redrawBody();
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
        // The whole screen fades in, art included, over whatever was below.
        if (fadeStart < 0) fadeStart = port.runtime.As3.getTimer();
        var t = (port.runtime.As3.getTimer() - fadeStart) / FADE_MS;
        var a = t >= 1.0 ? 1.0 : (t <= 0.0 ? 0.0 : t);
        if (root.alpha != a) root.alpha = a;
    }

    public function isPagedTab():Bool {
        return activeTab == 2 || activeTab == 3 || activeTab == 4;
    }

    public function setTab(idx:Int):Void {
        if (!isOpen) return;
        var next = (idx + TABS.length) % TABS.length;
        if (next == activeTab) return;
        activeTab = next;
        redrawTabs();
        redrawBody();
    }

    public function nextTab():Void {
        setTab(activeTab + 1);
    }

    public function prevTab():Void {
        setTab(activeTab - 1);
    }

    public function nextPage():Void {
        if (!isOpen || profile == null) return;
        var total = totalPagesForCurrentTab();
        if (total <= 1) return;
        if (activeTab == 2) legendPage = (legendPage + 1) % total;
        else if (activeTab == 3) weaponPage = (weaponPage + 1) % total;
        else if (activeTab == 4) teamPage = (teamPage + 1) % total;
        else return;
        redrawBody();
    }

    public function prevPage():Void {
        if (!isOpen || profile == null) return;
        var total = totalPagesForCurrentTab();
        if (total <= 1) return;
        if (activeTab == 2) legendPage = (legendPage - 1 + total) % total;
        else if (activeTab == 3) weaponPage = (weaponPage - 1 + total) % total;
        else if (activeTab == 4) teamPage = (teamPage - 1 + total) % total;
        else return;
        redrawBody();
    }

    public function cycleSort():Void {
        if (!isOpen) return;
        if (activeTab == 2) {
            legendSortIdx = (legendSortIdx + 1) % LEGEND_SORTS.length;
            legendPage = 0;
            redrawBody();
        } else if (activeTab == 3) {
            weaponSortIdx = (weaponSortIdx + 1) % WEAPON_SORTS.length;
            weaponPage = 0;
            redrawBody();
        } else if (activeTab == 4) {
            teamSortIdx = (teamSortIdx + 1) % TEAM_SORTS.length;
            teamPage = 0;
            redrawBody();
        }
    }

    public function toggleSortDir():Void {
        if (!isOpen) return;
        if (activeTab == 2) {
            legendSortDesc = !legendSortDesc;
            legendPage = 0;
            redrawBody();
        } else if (activeTab == 3) {
            weaponSortDesc = !weaponSortDesc;
            weaponPage = 0;
            redrawBody();
        } else if (activeTab == 4) {
            teamSortDesc = !teamSortDesc;
            teamPage = 0;
            redrawBody();
        }
    }

    function totalPagesForCurrentTab():Int {
        if (profile == null) return 1;
        var count = switch (activeTab) {
            case 2: profile.legends.length;
            case 3: profile.weapons.length;
            case 4: profile.teams.length;
            default: 0;
        };
        return count > 0 ? Math.ceil(count / PAGE_SIZE) : 1;
    }

    function ensureTree():Void {
        if (root == null) {
            root = new Sprite();
            // Full-screen background; it swallows clicks so the screen below stays untouched.
            scrim = new Sprite();
            // Plain arena art (no shards) when ui-assets/ provides it, as in the mockup.
            var art = UiKit.backgroundArt(false);
            if (art != null) {
                backdrop = new Bitmap(art, null, true);
                scrim.addChild(backdrop);
            }
            root.addChild(scrim);

            modal = new Sprite();
            root.addChild(modal);

            headerLayer = new Sprite();
            tabLayer = new Sprite();
            bodyLayer = new Sprite();
            footerLayer = new Sprite();
            modal.addChild(headerLayer);
            modal.addChild(tabLayer);
            modal.addChild(bodyLayer);
            modal.addChild(footerLayer);
        }
        Layers.put(root, Layers.screens(), stage, false);
    }

    function attachWheel():Void {
        if (wheelHooked || stage == null) return;
        try {
            stage.addEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
            wheelHooked = true;
        } catch (_:Dynamic) {}
    }

    function detachWheel():Void {
        if (!wheelHooked || stage == null) return;
        try {
            stage.removeEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
        } catch (_:Dynamic) {}
        wheelHooked = false;
    }

    function onWheel(e:MouseEvent):Void {
        if (!isOpen || !isPagedTab()) return;
        if (e.delta < 0) nextPage();
        else if (e.delta > 0) prevPage();
    }

    function layout():Void {
        if (stage == null || scrim == null || modal == null) return;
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
            UiKit.background(scrim.graphics, sw, sh, false);
        }

        var scale = Math.min(sw / PANEL_W, sh / PANEL_H);
        if (scale <= 0) scale = 1.0;
        modal.scaleX = scale;
        modal.scaleY = scale;
        modal.x = Math.round((sw - PANEL_W * scale) * 0.5);
        modal.y = Math.round((sh - PANEL_H * scale) * 0.5);
    }

    function triggerClose():Void {
        if (onCloseCb != null) onCloseCb();
        else close();
    }

    function redrawAll():Void {
        redrawHeader();
        redrawTabs();
        redrawBody();
        redrawFooter();
    }

    // ==================== HEADER, TABS, FOOTER ====================

    function redrawHeader():Void {
        if (headerLayer == null || profile == null) return;
        clearChildren(headerLayer);
        var p = profile;

        // Back button with a double chevron.
        var back = new Sprite();
        back.x = MARGIN;
        back.y = 41;
        paintButton(back.graphics, 80, 72, BTN_WHITE, 6);
        var bg = back.graphics;
        bg.lineStyle(6, UiKit.INK, 1.0);
        bg.moveTo(45, 22.7);
        bg.lineTo(31.7, 36);
        bg.lineTo(45, 49.3);
        bg.moveTo(51.7, 29.3);
        bg.lineTo(45, 36);
        bg.lineTo(51.7, 42.7);
        bg.lineStyle();
        makeClickable(back, triggerClose);
        headerLayer.addChild(back);

        // 1v1 rank banner, then the name with its hard text shadow.
        var r1 = p.ranked1v1;
        placeBanner(headerLayer, starOf(r1.star, r1.elo), 166, 32, 52, 90);

        var displayName = (p.name != "" ? p.name : "Player #" + p.userId).toUpperCase();
        var nameTf = shadowLabel(headerLayer, displayName, 244, 62, 60, UiKit.WHITE, UiKit.HEAVY, LEFT, 5, 800);
        var chipX = nameTf.x + nameTf.width + 16;
        if (p.region != "") {
            chipX += tag(headerLayer, p.region.toUpperCase(), chipX, 47, 30, UiKit.CYAN, 16) + 10;
        }
        if (p.clan != null && p.clan.name != "") {
            tag(headerLayer, p.clan.name, chipX, 47, 30, UiKit.YELLOW, 16, Math.max(120.0, 1330 - chipX));
        }

        var sub = "BH ID #" + p.userId;
        if (r1.elo > 0) sub += "  ·  1v1: " + r1.elo + " ELO (Peak " + r1.peak + ")";
        label(headerLayer, sub, 244, 111, 18, TEXT, UiKit.STRONG, LEFT, 1000);

        // Right group: live status, then REFRESH and CLOSE with their keys.
        var right = MARGIN + CONTENT_W;
        right -= keyButton(headerLayer, "ESC", "CLOSE", right, 52, triggerClose) + 22;
        right -= keyButton(headerLayer, "R", "REFRESH", right, 52, function():Void {
            if (onRefreshCb != null) onRefreshCb();
        }) + 22;

        var err = p.anyError();
        var statusBg = err ? UiKit.TEAM_RED : (p.isLoading() ? UiKit.YELLOW : GOOD);
        var status = new Sprite();
        headerLayer.addChild(status);
        var statusW = UiKit.chip(status, p.loadingSummary().toUpperCase(), 0, 0, statusBg, 28, true, err ? UiKit.WHITE : UiKit.INK);
        status.x = Math.round(right - statusW);
        status.y = 65;
    }

    function redrawTabs():Void {
        if (tabLayer == null) return;
        clearChildren(tabLayer);
        var w = (CONTENT_W - TAB_GAP * (TABS.length - 1)) / TABS.length;
        for (i in 0...TABS.length) {
            var idx = i;
            textButton(tabLayer, (i + 1) + ". " + TABS[i], MARGIN + i * (w + TAB_GAP), TAB_Y, w, TAB_H, 22,
                i == activeTab ? BTN_ON : BTN_WHITE, function():Void setTab(idx));
        }
    }

    function redrawFooter():Void {
        if (footerLayer == null) return;
        clearChildren(footerLayer);
        var strip = UiKit.hints(footerLayer, [
            ["LB RB", "TABS"], ["D-PAD", "PAGE"], ["X", "SORT"], ["Y", "REFRESH"], ["B", "CLOSE"]
        ], 0, PANEL_H - FOOTER_BOTTOM - FOOTER_H, false, FOOTER_H);
        strip.x = Math.round((PANEL_W - strip.width) * 0.5);
    }

    function redrawBody():Void {
        if (bodyLayer == null || profile == null) return;
        clearChildren(bodyLayer);

        if (profile.userId <= 0) {
            drawMessage("NO BRAWLHALLA ID", "Unable to inspect this player (missing Brawlhalla ID).");
            return;
        }
        if (profile.anyError() && profile.games <= 0 && !profile.ranked1v1.hasData) {
            drawMessage("API UNREACHABLE", "Brawlhalla API is currently unreachable or rate-limited. Press [R] to retry.");
            return;
        }

        switch (activeTab) {
            case 0: buildOverviewTab();
            case 1: buildRankedTab();
            case 2: buildLegendsTab();
            case 3: buildWeaponsTab();
            case 4: buildTeamsTab();
            case 5: buildCombatTab();
            default: buildOverviewTab();
        }
    }

    function drawMessage(title:String, msg:String):Void {
        var box = makePanel(bodyLayer, MARGIN, MAIN_Y, CONTENT_W, MAIN_H);
        emptyState(box, CONTENT_W * 0.5, MAIN_H * 0.5, title, msg, false);
    }

    // ==================== TAB 0: OVERVIEW ====================

    function buildOverviewTab():Void {
        var p = profile;
        var gap = 24.0;
        var topH = 392.0;
        // Three panels sized 1 : 1.15 : 1.
        var unit = (CONTENT_W - gap * 2) / 3.15;

        var x = MARGIN;
        var c1 = makePanel(bodyLayer, x, MAIN_Y, unit, topH, "RANKED 1V1", UiKit.YELLOW);
        drawRankedCardBody(c1, unit, topH, p.ranked1v1, p.rankedDone, false);
        x += unit + gap;

        var c2W = unit * 1.15;
        var c2 = makePanel(bodyLayer, x, MAIN_Y, c2W, topH, "LIFETIME CAREER", UiKit.CYAN);
        drawCareer(c2, c2W, p);
        x += c2W + gap;

        var c3 = makePanel(bodyLayer, x, MAIN_Y, unit, topH, "SEASON REWARDS & CLAN", UiKit.YELLOW);
        drawSeasonAndClan(c3, unit, p);

        var botY = MAIN_Y + topH + gap;
        var botH = MAIN_H - topH - gap;
        var halfW = (CONTENT_W - gap) * 0.5;
        var legBox = makePanel(bodyLayer, MARGIN, botY, halfW, botH, "MOST PLAYED LEGENDS", UiKit.CYAN);
        drawTopLegendsList(legBox, halfW, p);
        var weapBox = makePanel(bodyLayer, MARGIN + halfW + gap, botY, halfW, botH, "MOST PLAYED WEAPONS", UiKit.CYAN);
        drawTopWeaponsList(weapBox, halfW, p);
    }

    function drawCareer(c:Sprite, w:Float, p:ProfileData):Void {
        var x = BODY_X;
        var iw = w - BODY_X * 2;
        if (!p.allDone && p.games <= 0) {
            label(c, "Loading career statistics...", x, 90, 17, UiKit.CAPTION, UiKit.MEDIUM);
            return;
        }
        label(c, "ACCOUNT LEVEL " + (p.level > 0 ? Std.string(p.level) : "-"), x, 84, 17, UiKit.WHITE, UiKit.HEAVY);
        var xpPct = clamp01(p.xpPercent);
        label(c, Math.round(xpPct * 100) + "% to next", x + iw, 84, 14, UiKit.CAPTION, UiKit.MEDIUM, RIGHT);
        UiKit.meter(c.graphics, x, 101, iw, 10, xpPct, UiKit.CYAN, UiKit.CELL_OFF);

        var wrPct = p.games > 0 ? p.wins / p.games : 0.0;
        var wrCol = rateColor(wrPct);
        statRow(c, x, 135, iw, 30, "Matches played", fmt(p.games), UiKit.WHITE);
        statRow(c, x, 165, iw, 30, "Wins / Losses",
            fmt(p.wins) + "W - " + fmt(p.losses()) + "L (" + ProfileStats.formatWinrate(p.wins, p.games) + ")", wrCol);
        UiKit.meter(c.graphics, x, 184, iw, 8, wrPct, wrCol, UiKit.CELL_OFF);

        var avgGame = p.games > 0 && p.matchTime > 0 ? p.matchTime / p.games : 0.0;
        var dmgRatio = p.damageTaken > 0 ? round2(p.damageDealt / p.damageTaken) : 0.0;
        var y = 211.0;
        statRow(c, x, y, iw, 30, "Total match time", ProfileStats.formatDuration(p.matchTime), UiKit.WHITE);
        statRow(c, x, y + 30, iw, 30, "Avg match length", ProfileStats.formatDuration(avgGame), UiKit.WHITE);
        statRow(c, x, y + 60, iw, 30, "KOs / Falls (K/D)",
            fmt(p.kos) + " / " + fmt(p.falls) + " (" + round2(p.kd()) + ")", UiKit.CYAN);
        statRow(c, x, y + 90, iw, 30, "Damage dealt", fmt(p.damageDealt), UiKit.WHITE);
        statRow(c, x, y + 120, iw, 30, "Damage taken", fmt(p.damageTaken), UiKit.WHITE);
        statRow(c, x, y + 150, iw, 30, "Damage ratio", dmgRatio > 0 ? Std.string(dmgRatio) + "x" : "-",
            dmgRatio >= 1.0 ? GOOD : BAD);
    }

    function drawSeasonAndClan(c:Sprite, w:Float, p:ProfileData):Void {
        var x = BODY_X;
        var iw = w - BODY_X * 2;
        var glory = ProfileStats.estimateGlory(p);
        label(c, "ESTIMATED GLORY", x, 80, 14, UiKit.CAPTION, UiKit.STRONG);
        if (glory.eligible) {
            shadowLabel(c, fmt(glory.total), x, 138, 60, UiKit.YELLOW, UiKit.HEAVY, LEFT, 4);
            label(c, "Rating: " + fmt(glory.fromRating) + "  +  Wins (" + glory.wins + "): " + fmt(glory.fromWins),
                x, 177, 15, TEXT, UiKit.MEDIUM, LEFT, iw);
        } else {
            label(c, "NOT ELIGIBLE", x, 134, 40, UiKit.CAPTION, UiKit.HEAVY);
            label(c, "Requires 10 ranked games this season", x, 177, 15, UiKit.CAPTION, UiKit.MEDIUM, LEFT, iw);
        }

        var resetElo = ProfileStats.softResetElo(p.ranked1v1.elo);
        statRow(c, x, 217, iw, 32, "Best season peak", glory.peak > 0 ? Std.string(glory.peak) : "-", UiKit.WHITE);
        statRow(c, x, 249, iw, 32, "1v1 soft reset", resetElo > 0 ? resetElo + " ELO" : "-", UiKit.CYAN);

        label(c, "GUILD / CLAN", x, 298, 18, UiKit.CYAN, UiKit.HEAVY);
        if (p.clan != null && p.clan.name != "") {
            var xpTf = label(c, fmt(p.clan.xp) + " XP", x + iw, 328, 18, UiKit.YELLOW, UiKit.HEAVY, RIGHT);
            label(c, p.clan.name, x, 328, 19, UiKit.WHITE, UiKit.HEAVY, LEFT, xpTf.x - x - 12);
            var detail = p.clan.memberRank != "" ? p.clan.memberRank : "";
            if (p.clan.memberXp > 0) {
                detail += (detail != "" ? "  ·  " : "") + fmt(p.clan.memberXp) + " XP contributed";
            } else if (p.clan.memberCount > 0) {
                detail += (detail != "" ? "  ·  " : "") + p.clan.memberCount + " members";
            }
            if (detail != "") label(c, detail, x, 357, 15, UiKit.CAPTION, UiKit.MEDIUM, LEFT, iw);
        } else {
            label(c, p.guildDone ? "No clan / guild" : "Checking clan...", x, 328, 17, UiKit.SOFT, UiKit.MEDIUM);
        }
    }

    function drawTopLegendsList(box:Sprite, w:Float, p:ProfileData):Void {
        var sorted = p.legends.copy();
        sorted.sort(function(a:LegendStat, b:LegendStat):Int {
            if (a.games != b.games) return b.games - a.games;
            return b.xp > a.xp ? 1 : -1;
        });
        var rowX = 20.0;
        var rowW = w - 40;
        var cellX = rowX + 20;
        var nameX = cellX + 40 + 18;
        var midX = nameX + 250 + 18;
        var rightEdge = rowX + rowW - 20;
        var midW = rightEdge - 110 - 18 - midX;
        var g = box.graphics;
        var shown = 0;
        for (leg in sorted) {
            if (shown >= 4) break;
            if (leg.games <= 0 && leg.level <= 1) continue;
            var ry = 68.0 + shown * 65.0;
            UiKit.slant(g, rowX, ry, rowW, 58, UiKit.WELL, 0.5, 12);

            placeLegendPortrait(box, leg, cellX, ry + 9, 40);
            label(box, leg.name.toUpperCase(), nameX, ry + 19, 18, UiKit.WHITE, UiKit.HEAVY, LEFT, 250);
            label(box, "Lvl " + levelText(leg), nameX, ry + 40, 13, UiKit.CAPTION, UiKit.MEDIUM);

            var wrPct = leg.games > 0 ? leg.wins / leg.games : 0.0;
            var wrCol = rateColor(wrPct);
            label(box, leg.games + "G  ·  " + leg.wins + "W (" + ProfileStats.formatWinrate(leg.wins, leg.games) + ")",
                midX, ry + 21, 15, wrCol, UiKit.STRONG, LEFT, midW);
            UiKit.meter(g, midX, ry + 37, midW, 7, wrPct, wrCol, UiKit.CELL_OFF);

            var eloStr = leg.rankedElo > 0 ? (leg.rankedElo + " ELO") : ProfileStats.formatDuration(leg.matchTime);
            label(box, eloStr, rightEdge, ry + 29, 18, leg.rankedElo > 0 ? UiKit.YELLOW : UiKit.CAPTION, UiKit.HEAVY, RIGHT, 130);
            shown++;
        }
        if (shown == 0) {
            label(box, p.allDone ? "No legend match data available." : "Loading legends...", w * 0.5, 190, 18,
                UiKit.SOFT, UiKit.STRONG, CENTER);
        }
    }

    function drawTopWeaponsList(box:Sprite, w:Float, p:ProfileData):Void {
        var list = [for (wp in p.weapons) if (!wp.isSpecial && wp.timeHeld > 0) wp];
        list.sort(function(a:WeaponStat, b:WeaponStat):Int {
            return b.timeHeld > a.timeHeld ? 1 : -1;
        });
        var maxTime = list.length > 0 ? list[0].timeHeld : 1.0;
        var rowX = 20.0;
        var rowW = w - 40;
        var cellX = rowX + 20;
        var nameX = cellX + 42 + 18;
        var midX = nameX + 210 + 18;
        var rightEdge = rowX + rowW - 20;
        var midW = rightEdge - 130 - 18 - midX;
        var g = box.graphics;
        var shown = 0;
        for (wp in list) {
            if (shown >= 4) break;
            var ry = 68.0 + shown * 65.0;
            UiKit.slant(g, rowX, ry, rowW, 58, UiKit.WELL, 0.5, 12);

            placeWeaponBadge(box, wp, cellX, ry + 8, 42);
            label(box, wp.displayName.toUpperCase(), nameX, ry + 19, 18, UiKit.WHITE, UiKit.HEAVY, LEFT, 210);
            label(box, ProfileStats.formatDuration(wp.timeHeld), nameX, ry + 40, 14, UiKit.CYAN, UiKit.STRONG);

            label(box, fmt(wp.kos) + " KOs  ·  " + round1(wp.dps()) + " DPS", midX, ry + 21, 15, TEXT, UiKit.STRONG, LEFT, midW);
            UiKit.meter(g, midX, ry + 37, midW, 7, maxTime > 0 ? wp.timeHeld / maxTime : 0.0, UiKit.CYAN, UiKit.CELL_OFF);

            label(box, fmt(wp.damage) + " DMG", rightEdge, ry + 29, 18, UiKit.WHITE, UiKit.HEAVY, RIGHT, 150);
            shown++;
        }
        if (shown == 0) {
            label(box, p.allDone ? "No weapon data available." : "Loading weapons...", w * 0.5, 190, 18,
                UiKit.SOFT, UiKit.STRONG, CENTER);
        }
    }

    // ==================== TAB 1: RANKED ====================

    function buildRankedTab():Void {
        var p = profile;
        var gap = 22.0;
        var topH = 340.0;
        var cardW = (CONTENT_W - gap * 3) / 4;

        // 1. Ranked 1v1
        var c1 = makePanel(bodyLayer, MARGIN, MAIN_Y, cardW, topH, "RANKED 1V1", UiKit.YELLOW);
        drawRankedCardBody(c1, cardW, topH, p.ranked1v1, p.rankedDone, true);

        // 2. Best 2v2 team
        var c2 = makePanel(bodyLayer, MARGIN + (cardW + gap), MAIN_Y, cardW, topH, "BEST 2V2 TEAM", UiKit.YELLOW);
        if (p.teams.length > 0) {
            var best = p.teams[0];
            var summary = new RankedSummary();
            summary.elo = best.rating;
            summary.peak = best.peak;
            summary.games = best.games;
            summary.wins = best.wins;
            summary.tier = best.tier;
            summary.star = best.star;
            summary.region = best.region;
            summary.hasData = true;
            var mate = best.partnerName != "" ? "WITH " + best.partnerName : best.teamName;
            drawRankedCardBody(c2, cardW, topH, summary, true, true, mate.toUpperCase());
        } else {
            label(c2, p.teamsDone ? "No 2v2 teams found" : "Loading 2v2 teams...", cardW * 0.5, (HEAD_H + topH) * 0.5, 18,
                UiKit.SOFT, UiKit.STRONG, CENTER);
        }

        // 3. Ranked 3v3
        var c3 = makePanel(bodyLayer, MARGIN + (cardW + gap) * 2, MAIN_Y, cardW, topH, "RANKED 3V3", UiKit.CYAN);
        drawRankedCardBody(c3, cardW, topH, p.ranked3v3, p.r3v3Done, true);

        // 4. Glory & reset
        var c4 = makePanel(bodyLayer, MARGIN + (cardW + gap) * 3, MAIN_Y, cardW, topH, "GLORY & RESET", UiKit.YELLOW);
        var gx = BODY_X;
        var giw = cardW - BODY_X * 2;
        var glory = ProfileStats.estimateGlory(p);
        if (glory.eligible) {
            shadowLabel(c4, fmt(glory.total), cardW * 0.5, 120, 60, UiKit.YELLOW, UiKit.HEAVY, CENTER, 4);
            label(c4, "PROJECTED GLORY", cardW * 0.5, 152, 14, UiKit.CAPTION, UiKit.STRONG, CENTER);
            statRow(c4, gx, 189, giw, 29, "Peak bonus", fmt(glory.fromRating), UiKit.WHITE);
            statRow(c4, gx, 218, giw, 29, "Wins bonus", fmt(glory.fromWins), UiKit.WHITE);
            statRow(c4, gx, 247, giw, 29, "Best peak", Std.string(glory.peak), UiKit.YELLOW);
            statRow(c4, gx, 276, giw, 29, "Season wins", Std.string(glory.wins), GOOD);
        } else {
            label(c4, "NOT ELIGIBLE", cardW * 0.5, 120, 36, UiKit.CAPTION, UiKit.HEAVY, CENTER);
            label(c4, "Need 10 ranked games for Glory", cardW * 0.5, 152, 14, UiKit.CAPTION, UiKit.STRONG, CENTER, giw);
        }
        var reset1v1 = ProfileStats.softResetElo(p.ranked1v1.elo);
        statRow(c4, gx, 305, giw, 29, "1v1 soft reset", reset1v1 > 0 ? Std.string(reset1v1) : "-", UiKit.YELLOW);

        // Bottom: top ranked legends table
        var botY = MAIN_Y + topH + 24;
        var botH = MAIN_H - topH - 24;
        var box = makePanel(bodyLayer, MARGIN, botY, CONTENT_W, botH, "TOP RANKED LEGENDS (1V1)", UiKit.YELLOW);

        var rankedLegs = [for (l in p.legends) if (l.rankedElo > 0 || l.rankedGames > 0) l];
        rankedLegs.sort(function(a:LegendStat, b:LegendStat):Int {
            if (a.rankedElo != b.rankedElo) return b.rankedElo - a.rankedElo;
            return b.rankedPeak - a.rankedPeak;
        });

        if (rankedLegs.length == 0) {
            label(box, p.rankedDone ? "No ranked legend records this season." : "Loading ranked legend records...",
                CONTENT_W * 0.5, (HEAD_H + botH) * 0.5, 18, UiKit.SOFT, UiKit.STRONG, CENTER);
            return;
        }

        var cols = gridColumns([40, -1, 190, 100, 100, 200, 300]);
        headerRow(box, cols, ["#", "LEGEND", "TIER", "ELO", "PEAK", "RECORD", "WIN RATE"], 84);

        var g = box.graphics;
        for (i in 0...Std.int(Math.min(5, rankedLegs.length))) {
            var leg = rankedLegs[i];
            var ry = 109.0 + i * 55.0;
            var cy = ry + 24;
            UiKit.slant(g, ROW_X, ry, CONTENT_W - ROW_X * 2, 48, UiKit.WELL, 0.5, 12);

            label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            placeLegendPortrait(box, leg, cols[1], cy - 19, 38);
            label(box, leg.name.toUpperCase(), cols[1] + 54, cy, 18, UiKit.WHITE, UiKit.HEAVY, LEFT, colWidth(cols, 1) - 54);

            var lstar = starOf(leg.rankedStar, leg.rankedElo);
            var tierTxt = leg.rankedTier != "" ? leg.rankedTier.toUpperCase() : RankedStats.tierLabel(lstar);
            label(box, tierTxt, cols[2], cy, 17, UiKit.CYAN, UiKit.HEAVY, LEFT, colWidth(cols, 2));
            label(box, Std.string(leg.rankedElo), cols[3], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            label(box, leg.rankedPeak > 0 ? Std.string(leg.rankedPeak) : "-", cols[4], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            label(box, leg.rankedWins + "W - " + leg.rankedLosses() + "L (" + leg.rankedGames + ")", cols[5], cy, 16, TEXT,
                UiKit.STRONG, LEFT, colWidth(cols, 5));

            var wrPct = leg.rankedGames > 0 ? leg.rankedWins / leg.rankedGames : 0.0;
            var wrCol = rateColor(wrPct);
            label(box, ProfileStats.formatWinrate(leg.rankedWins, leg.rankedGames), cols[6], cy, 17, wrCol, UiKit.HEAVY);
            UiKit.meter(g, cols[6] + 68, cy - 4, 200, 8, wrPct, wrCol, UiKit.CELL_OFF);
        }
    }

    // ==================== TAB 2: LEGENDS ====================

    function buildLegendsTab():Void {
        var p = profile;
        var list = p.legends.copy();
        sortLegends(list);

        var totalPages = list.length > 0 ? Math.ceil(list.length / PAGE_SIZE) : 1;
        if (legendPage >= totalPages) legendPage = 0;

        drawSortAndPageBar(
            LEGEND_SORTS, legendSortIdx, legendSortDesc,
            legendPage, totalPages, list.length + " Legends",
            function(idx:Int):Void {
                if (legendSortIdx == idx) legendSortDesc = !legendSortDesc;
                else { legendSortIdx = idx; legendSortDesc = true; }
                legendPage = 0;
                redrawBody();
            },
            function():Void { toggleSortDir(); },
            function():Void { prevPage(); },
            function():Void { nextPage(); }
        );

        var box = makePanel(bodyLayer, MARGIN, TABLE_Y, CONTENT_W, TABLE_H);
        if (list.length == 0) {
            label(box, p.allDone ? "No legend statistics recorded." : "Loading legend breakdown...", CONTENT_W * 0.5,
                TABLE_H * 0.5, 20, UiKit.SOFT, UiKit.STRONG, CENTER);
            return;
        }

        var cols = gridColumns([40, -1, 110, 80, 90, 140, 110, 150, 100, 90]);
        headerRow(box, cols, ["#", "LEGEND", "LVL", "GAMES", "W - L", "WIN %", "TIME", "KOS / FALLS", "DAMAGE", "1V1 ELO"], 30);

        var g = box.graphics;
        var start = legendPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var leg = list[i];
            var ry = tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ROW_X, ry, CONTENT_W - ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            placeLegendPortrait(box, leg, cols[1], cy - 22, 44);
            var nameW = colWidth(cols, 1) - 60;
            label(box, leg.name.toUpperCase(), cols[1] + 60, ry + 22, 19, UiKit.WHITE, UiKit.HEAVY, LEFT, nameW);
            var wpair = (leg.weapon1 != "" ? ProfileStats.weaponDisplayName(leg.weapon1) : "")
                + (leg.weapon2 != "" ? " / " + ProfileStats.weaponDisplayName(leg.weapon2) : "");
            if (wpair != "") label(box, wpair, cols[1] + 60, ry + 45, 14, UiKit.CAPTION, UiKit.STRONG, LEFT, nameW);

            if (leg.level > 0) {
                label(box, Std.string(leg.level), cols[2], ry + 26, 17, UiKit.YELLOW, UiKit.HEAVY);
                UiKit.meter(g, cols[2], ry + 42, 90, 6, clamp01(leg.xpPercent), UiKit.YELLOW, UiKit.CELL_OFF);
            } else {
                label(box, levelText(leg), cols[2], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            }

            label(box, fmt(leg.games), cols[3], cy, 19, UiKit.WHITE, UiKit.HEAVY);
            label(box, leg.wins + "-" + leg.losses(), cols[4], cy, 17, TEXT, UiKit.STRONG, LEFT, colWidth(cols, 4));

            var wr = leg.games > 0 ? leg.wins / leg.games : 0.0;
            label(box, ProfileStats.formatWinrate(leg.wins, leg.games), cols[5], ry + 26, 18, rateColor(wr), UiKit.HEAVY);
            UiKit.meter(g, cols[5], ry + 42, 120, 7, wr, rateColor(wr), UiKit.CELL_OFF);

            label(box, ProfileStats.formatDuration(leg.matchTime), cols[6], cy, 16, TEXT, UiKit.MEDIUM, LEFT, colWidth(cols, 6));
            label(box, leg.kos + " / " + leg.falls + " (" + round1(leg.kd()) + ")", cols[7], cy, 16, UiKit.CYAN, UiKit.STRONG,
                LEFT, colWidth(cols, 7));
            label(box, fmt(leg.damageDealt), cols[8], cy, 18, UiKit.WHITE, UiKit.HEAVY);
            label(box, leg.rankedElo > 0 ? Std.string(leg.rankedElo) : "-", cols[9], cy, 19,
                leg.rankedElo > 0 ? UiKit.YELLOW : UiKit.CAPTION, UiKit.HEAVY);
        }
    }

    function sortLegends(list:Array<LegendStat>):Void {
        var dir = legendSortDesc ? 1 : -1;
        list.sort(function(a:LegendStat, b:LegendStat):Int {
            var diff:Float = switch (legendSortIdx) {
                case 0: a.games - b.games;
                case 1:
                    var wa = a.games > 0 ? a.wins / a.games : -1.0;
                    var wb = b.games > 0 ? b.wins / b.games : -1.0;
                    wa - wb;
                case 2: (a.level + a.xpPercent) - (b.level + b.xpPercent);
                case 3: a.matchTime - b.matchTime;
                case 4: a.rankedElo - b.rankedElo;
                case 5: a.kos - b.kos;
                case 6: a.damageDealt - b.damageDealt;
                default: a.games - b.games;
            };
            if (diff == 0) diff = a.games - b.games;
            if (diff == 0) return a.legendId - b.legendId;
            return (diff > 0 ? -1 : 1) * dir;
        });
    }

    // ==================== TAB 3: WEAPONS ====================

    function buildWeaponsTab():Void {
        var p = profile;
        var list = p.weapons.copy();
        sortWeapons(list);

        var totalPages = list.length > 0 ? Math.ceil(list.length / PAGE_SIZE) : 1;
        if (weaponPage >= totalPages) weaponPage = 0;

        drawSortAndPageBar(
            WEAPON_SORTS, weaponSortIdx, weaponSortDesc,
            weaponPage, totalPages, list.length + " Weapons",
            function(idx:Int):Void {
                if (weaponSortIdx == idx) weaponSortDesc = !weaponSortDesc;
                else { weaponSortIdx = idx; weaponSortDesc = true; }
                weaponPage = 0;
                redrawBody();
            },
            function():Void { toggleSortDir(); },
            function():Void { prevPage(); },
            function():Void { nextPage(); }
        );

        var box = makePanel(bodyLayer, MARGIN, TABLE_Y, CONTENT_W, TABLE_H);
        if (list.length == 0) {
            label(box, p.allDone ? "No weapon statistics recorded." : "Loading weapon breakdown...", CONTENT_W * 0.5,
                TABLE_H * 0.5, 20, UiKit.SOFT, UiKit.STRONG, CENTER);
            return;
        }

        var maxTime = 1.0;
        for (wp in p.weapons) if (wp.timeHeld > maxTime) maxTime = wp.timeHeld;

        var cols = gridColumns([40, -1, 100, 190, 110, 80, 80, 110, 90, 100]);
        headerRow(box, cols, ["#", "WEAPON", "LEGENDS", "TIME HELD", "DAMAGE", "DPS", "KOS", "TIME / KO", "GAMES", "WIN %"], 30);

        var g = box.graphics;
        var start = weaponPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var wp = list[i];
            var ry = tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ROW_X, ry, CONTENT_W - ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            placeWeaponBadge(box, wp, cols[1], cy - 23, 46);
            label(box, wp.displayName.toUpperCase(), cols[1] + 62, cy, 19, wp.isSpecial ? UiKit.YELLOW : UiKit.WHITE,
                UiKit.HEAVY, LEFT, colWidth(cols, 1) - 62);

            label(box, wp.isSpecial ? "All" : Std.string(wp.legendCount), cols[2], cy, 17, UiKit.SOFT, UiKit.MEDIUM);

            if (wp.timeHeld > 0) {
                label(box, ProfileStats.formatDuration(wp.timeHeld), cols[3], ry + 26, 18, UiKit.CYAN, UiKit.HEAVY);
                UiKit.meter(g, cols[3], ry + 42, 150, 7, wp.timeHeld / maxTime, UiKit.CYAN, UiKit.CELL_OFF);
            } else {
                label(box, "-", cols[3], cy, 18, UiKit.CAPTION, UiKit.HEAVY);
            }

            label(box, fmt(wp.damage), cols[4], cy, 19, UiKit.WHITE, UiKit.HEAVY);
            label(box, wp.dps() > 0 ? Std.string(round1(wp.dps())) : "-", cols[5], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            label(box, fmt(wp.kos), cols[6], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            label(box, wp.secPerKo() > 0 ? (round1(wp.secPerKo()) + "s") : "-", cols[7], cy, 16, TEXT, UiKit.MEDIUM);
            label(box, fmt(wp.games), cols[8], cy, 17, UiKit.WHITE, UiKit.HEAVY);

            var wr = wp.games > 0 ? wp.wins / wp.games : 0.0;
            label(box, ProfileStats.formatWinrate(wp.wins, wp.games), cols[9], cy, 18, rateColor(wr), UiKit.HEAVY);
        }
    }

    function sortWeapons(list:Array<WeaponStat>):Void {
        var dir = weaponSortDesc ? 1 : -1;
        list.sort(function(a:WeaponStat, b:WeaponStat):Int {
            var diff:Float = switch (weaponSortIdx) {
                case 0: a.timeHeld - b.timeHeld;
                case 1: a.damage - b.damage;
                case 2: a.kos - b.kos;
                case 3: a.dps() - b.dps();
                case 4: a.secPerKo() - b.secPerKo();
                case 5: a.games - b.games;
                case 6:
                    var wa = a.games > 0 ? a.wins / a.games : -1.0;
                    var wb = b.games > 0 ? b.wins / b.games : -1.0;
                    wa - wb;
                default: a.timeHeld - b.timeHeld;
            };
            if (diff == 0) diff = a.damage - b.damage;
            return (diff > 0 ? -1 : 1) * dir;
        });
    }

    // ==================== TAB 4: 2V2 TEAMS ====================

    function buildTeamsTab():Void {
        var p = profile;
        var list = p.teams.copy();
        sortTeams(list);

        var totalPages = list.length > 0 ? Math.ceil(list.length / PAGE_SIZE) : 1;
        if (teamPage >= totalPages) teamPage = 0;

        drawSortAndPageBar(
            TEAM_SORTS, teamSortIdx, teamSortDesc,
            teamPage, totalPages, list.length + " Teams",
            function(idx:Int):Void {
                if (teamSortIdx == idx) teamSortDesc = !teamSortDesc;
                else { teamSortIdx = idx; teamSortDesc = true; }
                teamPage = 0;
                redrawBody();
            },
            function():Void { toggleSortDir(); },
            function():Void { prevPage(); },
            function():Void { nextPage(); }
        );

        var box = makePanel(bodyLayer, MARGIN, TABLE_Y, CONTENT_W, TABLE_H);
        if (list.length == 0) {
            if (p.teamsDone) {
                emptyState(box, CONTENT_W * 0.5, TABLE_H * 0.5, "NO RANKED 2V2 TEAMS", "No ranked 2v2 teams played this season.", true);
            } else {
                label(box, "Loading 2v2 teams...", CONTENT_W * 0.5, TABLE_H * 0.5, 20, UiKit.SOFT, UiKit.STRONG, CENTER);
            }
            return;
        }

        var cols = gridColumns([40, -1, 190, 110, 100, 170, 220, 100]);
        headerRow(box, cols, ["#", "TEAM / PARTNER", "TIER", "ELO", "PEAK", "RECORD", "WIN %", "REGION"], 30);

        var g = box.graphics;
        var start = teamPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var t = list[i];
            var ry = tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ROW_X, ry, CONTENT_W - ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            var tstar = starOf(t.star, t.rating);
            placeBanner(box, tstar, cols[1], ry + 6, 40, 54);
            var nameW = colWidth(cols, 1) - 56;
            label(box, (t.teamName != "" ? t.teamName : "Team #" + (i + 1)).toUpperCase(), cols[1] + 56, ry + 22, 19,
                UiKit.WHITE, UiKit.HEAVY, LEFT, nameW);
            if (t.partnerName != "" && t.partnerName != t.teamName) {
                label(box, "Partner: " + t.partnerName, cols[1] + 56, ry + 45, 14, UiKit.CYAN, UiKit.STRONG, LEFT, nameW);
            }

            var tierStr = t.tier != "" ? t.tier.toUpperCase() : RankedStats.tierLabel(tstar);
            label(box, tierStr, cols[2], cy, 17, UiKit.CYAN, UiKit.HEAVY, LEFT, colWidth(cols, 2));
            label(box, Std.string(t.rating), cols[3], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            label(box, t.peak > 0 ? Std.string(t.peak) : "-", cols[4], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            label(box, t.wins + "W - " + t.losses() + "L", cols[5], cy, 16, TEXT, UiKit.STRONG, LEFT, colWidth(cols, 5));

            var wr = t.games > 0 ? t.wins / t.games : 0.0;
            label(box, ProfileStats.formatWinrate(t.wins, t.games), cols[6], ry + 26, 18, rateColor(wr), UiKit.HEAVY);
            UiKit.meter(g, cols[6], ry + 42, 150, 7, wr, rateColor(wr), UiKit.CELL_OFF);

            label(box, t.region != "" ? t.region.toUpperCase() : "-", cols[7], cy, 16, UiKit.CAPTION, UiKit.HEAVY);
        }
    }

    function sortTeams(list:Array<TeamEntry>):Void {
        var dir = teamSortDesc ? 1 : -1;
        list.sort(function(a:TeamEntry, b:TeamEntry):Int {
            var diff:Float = switch (teamSortIdx) {
                case 0: a.rating - b.rating;
                case 1: a.peak - b.peak;
                case 2: a.games - b.games;
                case 3:
                    var wa = a.games > 0 ? a.wins / a.games : -1.0;
                    var wb = b.games > 0 ? b.wins / b.games : -1.0;
                    wa - wb;
                default: a.rating - b.rating;
            };
            if (diff == 0) diff = a.rating - b.rating;
            return (diff > 0 ? -1 : 1) * dir;
        });
    }

    // ==================== TAB 5: COMBAT ====================

    function buildCombatTab():Void {
        var p = profile;
        var gap = 24.0;
        var halfW = (CONTENT_W - gap) * 0.5;
        var topH = 440.0;
        var x = BODY_X;
        var iw = halfW - BODY_X * 2;

        // Top left: combat efficiency
        var c1 = makePanel(bodyLayer, MARGIN, MAIN_Y, halfW, topH, "COMBAT EFFICIENCY", UiKit.CYAN);
        var avgDmgGame = p.games > 0 ? p.damageDealt / p.games : 0.0;
        var avgDmgKo = p.kos > 0 ? p.damageDealt / p.kos : 0.0;
        var avgLen = p.games > 0 ? p.matchTime / p.games : 0.0;
        var y = 92.0;
        statRow(c1, x, y, iw, 37, "Total KOs", fmt(p.kos), UiKit.CYAN);
        statRow(c1, x, y + 37, iw, 37, "Total falls", fmt(p.falls), BAD);
        statRow(c1, x, y + 74, iw, 37, "Suicides / Team KOs", fmt(p.suicides) + " / " + fmt(p.teamKos), UiKit.YELLOW);
        statRow(c1, x, y + 111, iw, 37, "K/D ratio", Std.string(round2(p.kd())), UiKit.CYAN);
        statRow(c1, x, y + 148, iw, 37, "Avg damage / game", fmt(Math.round(avgDmgGame)), UiKit.WHITE);
        statRow(c1, x, y + 185, iw, 37, "Avg damage / KO", fmt(Math.round(avgDmgKo)), UiKit.WHITE);
        statRow(c1, x, y + 222, iw, 37, "Avg match duration", ProfileStats.formatDuration(avgLen), UiKit.WHITE);

        var totalExchange = p.damageDealt + p.damageTaken;
        var dealtFrac = totalExchange > 0 ? p.damageDealt / totalExchange : 0.5;
        label(c1, "Damage dealt " + fmt(p.damageDealt), x, 364, 15, GOOD, UiKit.STRONG);
        label(c1, "Taken " + fmt(p.damageTaken), x + iw, 364, 15, BAD, UiKit.STRONG, RIGHT);
        drawSplitBar(c1, x, 383, iw, 14, dealtFrac, GOOD, BAD);

        // Top right: damage & KO sources
        var c2 = makePanel(bodyLayer, MARGIN + halfW + gap, MAIN_Y, halfW, topH, "DAMAGE & KO SOURCES", UiKit.YELLOW);
        var wDmg = p.weaponDamage();
        var wKos = 0;
        for (l in p.legends) wKos += l.koW1 + l.koW2;
        var uDmg = p.dmgUnarmed;
        var tDmg = p.dmgThrown;
        var gDmg = p.dmgGadgets > 0 ? p.dmgGadgets : (p.dmgBomb + p.dmgMine + p.dmgSpikeball + p.dmgSnowball + p.dmgSidekick);
        var gKos = p.koGadgets > 0 ? p.koGadgets : (p.koBomb + p.koMine + p.koSpikeball + p.koSnowball + p.koSidekick);
        var sumSrc = wDmg + uDmg + tDmg + gDmg;
        if (sumSrc <= 0) sumSrc = 1.0;

        var rows = [
            {label: "WEAPONS", dmg: wDmg, kos: wKos, col: UiKit.CYAN},
            {label: "UNARMED", dmg: uDmg, kos: p.koUnarmed, col: UiKit.ORANGE},
            {label: "THROWN ITEMS", dmg: tDmg, kos: p.koThrown, col: GOOD},
            {label: "GADGETS", dmg: gDmg, kos: gKos, col: GOOD}
        ];
        var g2 = c2.graphics;
        for (i in 0...rows.length) {
            var r = rows[i];
            var top = 72.0 + i * 73.0;
            var pct = Math.round((r.dmg / sumSrc) * 1000.0) / 10.0;
            label(c2, r.label, x, top + 15, 22, UiKit.WHITE, UiKit.HEAVY);
            // "163,229 DMG (94%) · 858 KOs", right-aligned, built from the right.
            var kosTf = label(c2, fmt(r.kos) + " KOs", x + iw, top + 17, 16, UiKit.YELLOW, UiKit.STRONG, RIGHT);
            var dotTf = label(c2, " · ", kosTf.x, top + 17, 16, UiKit.CAPTION, UiKit.STRONG, RIGHT);
            label(c2, fmt(r.dmg) + " DMG (" + pct + "%)", dotTf.x, top + 17, 16, r.col, UiKit.STRONG, RIGHT);
            UiKit.meter(g2, x, top + 36, iw, 12, r.dmg / sumSrc, r.col, UiKit.CELL_OFF);
            g2.beginFill(UiKit.EDGE, 0.12);
            g2.drawRect(x, top + 62, iw, 1);
            g2.endFill();
        }

        // Bottom row: five gadget panels
        var botY = MAIN_Y + topH + gap;
        var botH = MAIN_H - topH - gap;
        var gW = (CONTENT_W - gap * 4.0) / 5.0;
        var gadgets = [
            {name: "BOUNCY BOMB", kos: p.koBomb, dmg: p.dmgBomb, col: BAD},
            {name: "PRESSURE MINE", kos: p.koMine, dmg: p.dmgMine, col: UiKit.YELLOW},
            {name: "SPIKE BALL", kos: p.koSpikeball, dmg: p.dmgSpikeball, col: UiKit.CYAN},
            {name: "SNOWBALL", kos: p.koSnowball, dmg: p.dmgSnowball, col: SNOW},
            {name: "SIDEKICK", kos: p.koSidekick, dmg: p.dmgSidekick, col: UiKit.YELLOW}
        ];
        for (i in 0...gadgets.length) {
            var gd = gadgets[i];
            var gc = makePanel(bodyLayer, MARGIN + i * (gW + gap), botY, gW, botH, gd.name, gd.col);
            shadowLabel(gc, fmt(gd.kos), gW * 0.5, 109, 52, UiKit.WHITE, UiKit.HEAVY, CENTER, 4);
            label(gc, "GADGET KOS", gW * 0.5, 145, 13, UiKit.CAPTION, UiKit.STRONG, CENTER);
            statRow(gc, x, 187, gW - BODY_X * 2, 33, "Damage", fmt(gd.dmg), gd.col);
            var dpk = gd.kos > 0 ? Math.round(gd.dmg / gd.kos) : 0;
            statRow(gc, x, 220, gW - BODY_X * 2, 33, "Dmg / KO", dpk > 0 ? fmt(dpk) : "-", UiKit.WHITE);
        }
    }

    // ==================== SHARED UI HELPERS ====================

    /**
     * Banner, tier, rating with its hard shadow, five rank segments and the record rows. `compact` is
     * the 340 px card of the Ranked tab (4 rows of 26), otherwise the 392 px Overview card (5 rows of 32).
     */
    function drawRankedCardBody(
        card:Sprite,
        w:Float,
        h:Float,
        r:RankedSummary,
        done:Bool,
        compact:Bool,
        ?subtitle:String
    ):Void {
        if (!r.hasData) {
            label(card, done ? "Unranked / No data" : "Loading ranked data...", w * 0.5, (HEAD_H + h) * 0.5, 18,
                UiKit.SOFT, UiKit.STRONG, CENTER);
            return;
        }
        var x = BODY_X;
        var iw = w - BODY_X * 2;
        var star = starOf(r.star, r.elo);
        var tierLabel = r.tier != "" ? r.tier.toUpperCase() : RankedStats.tierLabel(star);

        placeBanner(card, star, x, 72, 54, 90);
        var tx = x + 54 + 22;
        label(card, tierLabel, tx, 89, 20, UiKit.CYAN, UiKit.HEAVY, LEFT, w - tx - x);
        shadowLabel(card, r.elo > 0 ? Std.string(r.elo) : "-", tx, 137, 52, UiKit.WHITE, UiKit.HEAVY, LEFT, 4);

        var segY = compact ? 178.0 : 184.0;
        var segW = 5 * 60.0 + 4 * 6.0;
        var top = star >= port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
        UiKit.segments(card.graphics, x, segY, segW, 10, 5, top ? 5 : RankedStats.notch(star), UiKit.CYAN, UiKit.CELL_OFF, 6);

        // Under the segments (Ranked tab) or beside them (Overview): the partner, or the gap to the next tier.
        var note = "";
        var noteColor = UiKit.CAPTION;
        if (subtitle != null && subtitle != "") {
            note = subtitle;
            noteColor = UiKit.WHITE;
        } else if (!top && r.elo > 0) {
            var next = RankedStats.nextTierElo(r.elo);
            if (next > r.elo) note = (next - r.elo) + " TO " + RankedStats.tierLabel(RankedStats.starFromElo(next));
        }
        if (note != "") {
            if (compact) label(card, note, x, segY + 23, 14, noteColor, UiKit.STRONG, LEFT, iw);
            else label(card, note, x + segW + 16, segY + 5, 14, noteColor, UiKit.STRONG, LEFT, iw - segW - 16);
        }

        var wr = r.games > 0 ? r.wins / r.games : 0.0;
        var rowY = compact ? 228.0 : 226.0;
        var step = compact ? 26.0 : 32.0;
        statRow(card, x, rowY, iw, step, "Peak rating", r.peak > 0 ? Std.string(r.peak) : "-", UiKit.YELLOW);
        statRow(card, x, rowY + step, iw, step, "Record", r.wins + "W - " + r.losses() + "L", UiKit.WHITE);
        statRow(card, x, rowY + step * 2, iw, step, "Win rate", ProfileStats.formatWinrate(r.wins, r.games), rateColor(wr));
        statRow(card, x, rowY + step * 3, iw, step, "Matches", fmt(r.games), UiKit.WHITE);
        if (!compact) {
            var rankText = r.regionRank > 0
                ? ("#" + r.regionRank + (r.region != "" ? " " + r.region.toUpperCase() : ""))
                : (r.globalRank > 0 ? "#" + r.globalRank + " Global" : "-");
            statRow(card, x, rowY + step * 4, iw, step, "Leaderboard", rankText, UiKit.CYAN);
        }
    }

    /**
     * Sort bar of the paged tabs: "SORT" plate, one button per key (cyan when active), the direction
     * button, then on the right the count, the page arrows and "Page n / m".
     */
    function drawSortAndPageBar(
        labels:Array<String>,
        activeSort:Int,
        desc:Bool,
        page:Int,
        totalPages:Int,
        countText:String,
        onSortClick:Int->Void,
        onDirClick:Void->Void,
        onPrev:Void->Void,
        onNext:Void->Void
    ):Void {
        var cy = MAIN_Y + BAR_H * 0.5;
        var sortTf = UiKit.text(bodyLayer, "SORT", 0, 0, 15, UiKit.CAPTION, UiKit.STRONG);
        var plateW = Math.round(sortTf.width + 40);
        UiKit.slant(bodyLayer.graphics, MARGIN, cy - 15.5, plateW, 31, UiKit.WELL, 0.62, 8);
        sortTf.x = MARGIN + 20;
        sortTf.y = Math.round(cy - sortTf.height * 0.5);

        var sx:Float = MARGIN + plateW + 14;
        for (i in 0...labels.length) {
            var idx = i;
            var text = labels[i].toUpperCase();
            var bw = UiKit.buttonWidth(text, 16, 18);
            textButton(bodyLayer, text, sx, cy - 20, bw, 40, 16, i == activeSort ? BTN_ON : BTN_WHITE,
                function():Void onSortClick(idx));
            sx += bw + 14;
        }
        var dirText = desc ? "DESC" : "ASC";
        textButton(bodyLayer, dirText, sx, cy - 20, UiKit.buttonWidth(dirText, 16, 18), 40, 16, BTN_DARK, onDirClick);

        var nextX = MARGIN + CONTENT_W - 52;
        pageArrow(bodyLayer, nextX, MAIN_Y, false, onNext);
        var pageTf = UiKit.text(bodyLayer, "Page " + (page + 1) + " / " + totalPages, 0, 0, 20, UiKit.WHITE, UiKit.HEAVY);
        var pageW = Math.max(110.0, pageTf.width);
        var pageX = nextX - 18 - pageW;
        pageTf.x = Math.round(pageX + (pageW - pageTf.width) * 0.5);
        pageTf.y = Math.round(cy - pageTf.height * 0.5);
        var prevX = pageX - 18 - 52;
        pageArrow(bodyLayer, prevX, MAIN_Y, true, onPrev);
        label(bodyLayer, countText, prevX - 18, cy, 17, TEXT, UiKit.STRONG, RIGHT);
    }

    /** White 52x44 page button with a chevron. */
    function pageArrow(parent:Sprite, x:Float, y:Float, left:Bool, onClick:Void->Void):Void {
        var b = new Sprite();
        b.x = x;
        b.y = y;
        var g = b.graphics;
        paintButton(g, 52, BAR_H, BTN_WHITE, -1, 4);
        g.lineStyle(3, UiKit.INK, 1.0);
        if (left) {
            g.moveTo(28.5, 16.5);
            g.lineTo(23, 22);
            g.lineTo(28.5, 27.5);
        } else {
            g.moveTo(23.5, 16.5);
            g.lineTo(29, 22);
            g.lineTo(23.5, 27.5);
        }
        g.lineStyle();
        makeClickable(b, onClick);
        parent.addChild(b);
    }

    /** White header button with its key cap inside ("R REFRESH"), right edge at `right`. Returns its width. */
    function keyButton(parent:Sprite, key:String, text:String, right:Float, y:Float, onClick:Void->Void):Float {
        var h = 54.0;
        var b = new Sprite();
        parent.addChild(b);
        var capW = UiKit.keyCap(b, key, 24, (h - 28) * 0.5, 28);
        var t = label(b, text, 24 + capW + 12, h * 0.5, 20, UiKit.INK, UiKit.HEAVY);
        var w = Math.round(t.x + t.width + 24);
        paintButton(b.graphics, w, h, BTN_WHITE);
        b.x = Math.round(right - w);
        b.y = y;
        makeClickable(b, onClick);
        return w;
    }

    function textButton(parent:Sprite, text:String, x:Float, y:Float, w:Float, h:Float, size:Float, style:Int,
            onClick:Null<Void->Void>):Sprite {
        var b = new Sprite();
        b.x = x;
        b.y = y;
        paintButton(b.graphics, w, h, style);
        label(b, text, w * 0.5, h * 0.5, size, style == BTN_DARK ? UiKit.WHITE : UiKit.INK, UiKit.HEAVY, CENTER, w - h * 0.5);
        makeClickable(b, onClick);
        parent.addChild(b);
        return b;
    }

    /**
     * Slanted button face: white or dark blue with a hard drop shadow, or cyan with the pink offset
     * when active. A negative `cut` means the usual h * 0.23.
     */
    static function paintButton(g:Graphics, w:Float, h:Float, style:Int, cut:Float = -1, shadow:Float = 5.0):Void {
        var c = cut < 0 ? h * 0.23 : cut;
        if (style == BTN_ON) {
            UiKit.slant(g, Math.round(h * 0.135), Math.round(h * 0.115), w, h, UiKit.PINK, 1.0, c);
            UiKit.slant(g, 0, 0, w, h, UiKit.CYAN, 1.0, c);
        } else {
            UiKit.plate(g, 0, 0, w, h, style == BTN_DARK ? DARK_BTN : UiKit.WHITE, 1.0, c, shadow);
        }
    }

    static function makeClickable(s:Sprite, onClick:Null<Void->Void>):Void {
        if (onClick == null) return;
        s.buttonMode = true;
        s.useHandCursor = true;
        s.mouseChildren = false;
        s.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
            if (e != null && e.stopPropagation != null) e.stopPropagation();
            onClick();
        });
    }

    /**
     * Mockup panel: blue gradient, thin light edge, top-right and bottom-left corners cut, no shadow.
     * With a title it gets the darker title strip and its rule.
     */
    function makePanel(parent:Sprite, x:Float, y:Float, w:Float, h:Float, title:String = "", titleColor:Int = UiKit.CYAN):Sprite {
        var s = new Sprite();
        s.x = x;
        s.y = y;
        var g = s.graphics;
        var m = new Matrix();
        m.createGradientBox(Math.max(1.0, w), Math.max(1.0, h), Math.PI / 2.0, 0, 0);
        g.lineStyle(2, UiKit.EDGE, 0.22);
        g.beginGradientFill(GradientType.LINEAR, [PANEL_TOP, PANEL_BOTTOM], [0.94, 0.94], [0, 255], m);
        UiKit.cutRect(g, 0, 0, w, h, PANEL_CUT);
        g.endFill();
        g.lineStyle();
        if (title != "") {
            g.beginFill(UiKit.WELL, 0.35);
            g.moveTo(1, 1);
            g.lineTo(w - PANEL_CUT - 0.5, 1);
            g.lineTo(w - 1, PANEL_CUT + 0.5);
            g.lineTo(w - 1, HEAD_H);
            g.lineTo(1, HEAD_H);
            g.lineTo(1, 1);
            g.endFill();
            g.beginFill(UiKit.EDGE, 0.2);
            g.drawRect(1, HEAD_H - 2, w - 2, 2);
            g.endFill();
            label(s, title, BODY_X, HEAD_H * 0.5 + 1, 20, titleColor, UiKit.HEAVY, LEFT, w - BODY_X * 2);
        }
        parent.addChild(s);
        return s;
    }

    /** Label on the left, value on the right, a faint rule under the `h` tall row centred on `cy`. */
    function statRow(parent:Sprite, x:Float, cy:Float, w:Float, h:Float, name:String, value:String, valColor:Int):Void {
        label(parent, name, x, cy, 17, UiKit.SOFT, UiKit.MEDIUM, LEFT, w * 0.55);
        label(parent, value, x + w, cy, 19, valColor, UiKit.HEAVY, RIGHT, w * 0.6);
        var g = parent.graphics;
        g.beginFill(UiKit.EDGE, 0.12);
        g.drawRect(x, cy + h * 0.5 - 1, w, 1);
        g.endFill();
    }

    /** Big centred notice, with the two-person icon above it when `icon` (empty 2v2 list). */
    function emptyState(parent:Sprite, cx:Float, cy:Float, title:String, msg:String, icon:Bool):Void {
        var titleY = cy - 25;
        if (icon) {
            var top = cy - 105;
            drawTeamsIcon(parent.graphics, cx - 55, top);
            titleY = top + 136;
        }
        shadowLabel(parent, title, cx, titleY, 44, UiKit.WHITE, UiKit.HEAVY, CENTER, 4);
        label(parent, msg, cx, titleY + 60, 20, UiKit.SOFT, UiKit.MEDIUM, CENTER, CONTENT_W - 120);
    }

    /** The mockup's two-person line icon (viewBox 30x24), 110 px wide, top-left at (x, y). */
    static function drawTeamsIcon(g:Graphics, x:Float, y:Float):Void {
        var s = 110.0 / 30.0;
        var oy = y + 1;
        g.lineStyle(1.6 * s, UiKit.CYAN, 1.0);
        arc(g, x + 10 * s, oy + 7 * s, 4 * s, 0, Math.PI * 2);
        arc(g, x + 21 * s, oy + 8 * s, 3.4 * s, 0, Math.PI * 2);
        arc(g, x + 10 * s, oy + 22 * s, 8 * s, Math.PI, Math.PI * 2);
        g.moveTo(x + 17.5 * s, oy + 14.6 * s);
        arc(g, x + 21 * s, oy + 21 * s, 7 * s, -Math.PI / 2, 0, false);
        g.lineStyle();
    }

    /** Polyline arc from angle a0 to a1 (radians, y down); starts a new path unless `move` is false. */
    static function arc(g:Graphics, cx:Float, cy:Float, r:Float, a0:Float, a1:Float, move:Bool = true):Void {
        var steps = Std.int(Math.max(6.0, Math.ceil(Math.abs(a1 - a0) / (Math.PI / 16))));
        for (i in 0...steps + 1) {
            var a = a0 + (a1 - a0) * i / steps;
            var px = cx + Math.cos(a) * r;
            var py = cy + Math.sin(a) * r;
            if (i == 0 && move) g.moveTo(px, py) else g.lineTo(px, py);
        }
    }

    /** Dark slanted tag (region, clan) with `color` text. Returns its width. */
    function tag(parent:Sprite, text:String, x:Float, y:Float, h:Float, color:Int, size:Float, maxW:Float = 0):Float {
        var s = new Sprite();
        s.x = Math.round(x);
        s.y = y;
        parent.addChild(s);
        var t = UiKit.text(s, text, 16, 0, size, color, UiKit.HEAVY);
        if (maxW > 0) UiKit.fit(t, maxW - 32);
        t.y = Math.round((h - t.height) * 0.5);
        var w = Math.round(t.width + 32);
        UiKit.slant(s.graphics, 0, 0, w, h, UiKit.WELL, 0.7, h * 0.22);
        return w;
    }

    /** Fits the tier banner of `star` in a bw x bh box at (x, y), centred. */
    function placeBanner(parent:Sprite, star:Int, x:Float, y:Float, bw:Float, bh:Float):Void {
        var data = RankedStats.banner(star > 0 ? RankedStats.tierName(star) : "Unranked");
        if (data == null || data.width <= 0 || data.height <= 0) return;
        var bmp = new Bitmap(data);
        bmp.smoothing = true;
        var sc = Math.min(bw / data.width, bh / data.height);
        bmp.scaleX = sc;
        bmp.scaleY = sc;
        bmp.x = Math.round(x + (bw - data.width * sc) * 0.5);
        bmp.y = Math.round(y + (bh - data.height * sc) * 0.5);
        parent.addChild(bmp);
    }

    function placeLegendPortrait(parent:Sprite, leg:LegendStat, x:Float, y:Float, size:Float):Void {
        var holder = iconBox(parent, x, y, size, UiKit.CYAN);
        // The legend's initials stand in until the game has loaded its portrait art.
        var inner = size - 2;
        var initials = new Sprite();
        label(initials, leg.name != "" ? leg.name.substr(0, 2).toUpperCase() : "?", inner * 0.5, inner * 0.5, size * 0.38,
            UiKit.CYAN, UiKit.HEAVY, CENTER);
        var icon = new LegendIcon(leg.portrait, leg.portraitFile, inner, initials);
        icon.view.x = 1;
        icon.view.y = 1;
        holder.addChild(icon.view);
    }

    function placeWeaponBadge(parent:Sprite, wp:WeaponStat, x:Float, y:Float, size:Float):Void {
        var holder = iconBox(parent, x, y, size, wp.isSpecial ? UiKit.YELLOW : UiKit.CYAN);
        var icon = ProfileStats.weaponIcon(wp.weaponKey);
        if (icon != null) {
            var b = icon.getBounds(icon);
            if (b != null && b.width > 0 && b.height > 0) {
                var sc = Math.min((size - 6) / b.width, (size - 6) / b.height);
                icon.scaleX = sc;
                icon.scaleY = sc;
                icon.x = Math.round((size - b.width * sc) * 0.5 - b.x * sc);
                icon.y = Math.round((size - b.height * sc) * 0.5 - b.y * sc);
                holder.addChild(icon);
                return;
            }
        }
        var abbr = wp.displayName.length >= 2 ? wp.displayName.substr(0, 2).toUpperCase() : wp.displayName;
        label(holder, abbr, size * 0.5, size * 0.5, size * 0.36, wp.isSpecial ? UiKit.YELLOW : UiKit.CYAN, UiKit.HEAVY, CENTER);
    }

    /** Dark square behind a portrait or weapon icon, with a faint inset edge in `edge`. */
    static function iconBox(parent:Sprite, x:Float, y:Float, size:Float, edge:Int):Sprite {
        var holder = new Sprite();
        holder.x = Math.round(x);
        holder.y = Math.round(y);
        var g = holder.graphics;
        g.beginFill(UiKit.CELL_OFF, 1.0);
        g.drawRect(0, 0, size, size);
        g.endFill();
        g.lineStyle(2, edge, 0.4);
        g.drawRect(1, 1, size - 2, size - 2);
        g.lineStyle();
        parent.addChild(holder);
        return holder;
    }

    function drawSplitBar(parent:Sprite, x:Float, y:Float, w:Float, h:Float, leftFrac:Float, leftCol:Int, rightCol:Int):Void {
        var clamped = Math.max(0.05, Math.min(0.95, leftFrac));
        var g = parent.graphics;
        var cut = h * UiKit.SKEW;
        UiKit.slant(g, x, y, w, h, rightCol, 1.0, cut);
        UiKit.slant(g, x, y, w * clamped, h, leftCol, 1.0, cut);
    }

    // ==================== TABLE LAYOUT ====================

    /**
     * Start x of each column of a table row, like CSS grid-template-columns: fixed widths, and one
     * flexible column (width < 0) taking what is left. One extra entry marks the end of the last column.
     */
    static function gridColumns(widths:Array<Float>):Array<Float> {
        var total = CONTENT_W - CELL_X * 2;
        var fixed = 0.0;
        for (w in widths) if (w > 0) fixed += w;
        var flex = total - fixed - COL_GAP * (widths.length - 1);
        var xs:Array<Float> = [];
        var x = CELL_X;
        for (w in widths) {
            xs.push(x);
            x += (w > 0 ? w : flex) + COL_GAP;
        }
        xs.push(x);
        return xs;
    }

    static inline function colWidth(cols:Array<Float>, i:Int):Float {
        return cols[i + 1] - cols[i] - COL_GAP;
    }

    /** Top of row `i` in a paged table: 36 px header row, then 66 px rows 7 px apart. */
    static inline function tableRowY(i:Int):Float {
        return 55.0 + i * 73.0;
    }

    static function headerRow(parent:Sprite, cols:Array<Float>, names:Array<String>, cy:Float):Void {
        for (i in 0...names.length) label(parent, names[i], cols[i], cy, 14, UiKit.CAPTION, UiKit.STRONG);
    }

    // ==================== TEXT ====================

    /**
     * Text centred vertically on `cy`; `x` is its left edge, centre or right edge depending on `align`.
     * Shortened with "..." to `maxW` when given.
     */
    static function label(parent:Sprite, s:String, x:Float, cy:Float, size:Float, color:Int, font:String, align:Int = 0,
            maxW:Float = 0):TextField {
        var t = UiKit.text(parent, s, 0, 0, size, color, font);
        if (maxW > 0) UiKit.fit(t, maxW);
        t.x = Math.round(align == CENTER ? x - t.width * 0.5 : (align == RIGHT ? x - t.width : x));
        t.y = Math.round(cy - t.height * 0.5);
        return t;
    }

    /** `label` over a copy of itself `dy` lower in the shadow colour (the mockup's hard text shadow). */
    static function shadowLabel(parent:Sprite, s:String, x:Float, cy:Float, size:Float, color:Int, font:String, align:Int,
            dy:Float, maxW:Float = 0):TextField {
        var shadow = label(parent, s, x, cy + dy, size, UiKit.SHADOW, font, align, maxW);
        shadow.alpha = 0.45;
        return label(parent, s, x, cy, size, color, font, align, maxW);
    }

    // ==================== VALUES ====================

    static inline function rateColor(rate:Float):Int {
        return rate >= 0.5 ? GOOD : BAD;
    }

    /** The API leaves some legends' level out; "-" says unknown rather than a wrong 0. */
    static function levelText(leg:LegendStat):String {
        return leg.level > 0 ? Std.string(leg.level) : "-";
    }

    static function starOf(star:Int, elo:Int):Int {
        return star > 0 ? star : (elo > 0 ? RankedStats.starFromElo(elo) : 0);
    }

    static inline function fmt(v:Float):String {
        return ProfileStats.formatNumber(v);
    }

    static function clearChildren(s:Sprite):Void {
        while (s.numChildren > 0) s.removeChildAt(0);
        s.graphics.clear();
    }

    static function clamp01(v:Float):Float {
        return v < 0 ? 0.0 : (v > 1 ? 1.0 : v);
    }

    static function round1(v:Float):Float {
        return Math.round(v * 10.0) / 10.0;
    }

    static function round2(v:Float):Float {
        return Math.round(v * 100.0) / 100.0;
    }
}
