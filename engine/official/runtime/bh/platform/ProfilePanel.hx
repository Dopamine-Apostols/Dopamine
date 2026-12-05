package bh.platform;

import bh.platform.ProfileStats;
import flash.display.Bitmap;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import flash.text.TextField;

/**
 * Brawlhalla-styled Profile Analyzer modal (Overview, Ranked, Legends, Weapons, 2v2 Teams, Combat).
 * Supports Mouse (click + wheel), Keyboard, and Controller navigation.
 */
class ProfilePanel {
    static inline var PANEL_W:Float = 1040.0;
    static inline var PANEL_H:Float = 620.0;
    static inline var HEADER_H:Float = 78.0;
    static inline var TAB_Y:Float = 80.0;
    static inline var TAB_H:Float = 34.0;
    static inline var BODY_Y:Float = 122.0;
    static inline var BODY_H:Float = 464.0;
    static inline var FOOTER_Y:Float = 590.0;
    static inline var FOOTER_H:Float = 30.0;
    static inline var PAD:Float = 22.0;
    static inline var INNER_W:Float = 996.0;
    static inline var PAGE_SIZE:Int = 8;
    static inline var FADE_MS:Float = 160.0;

    // Brawlhalla dark navy / steel / gold / teal palette
    static inline var BG:Int = 0x0B1626;
    static inline var HEADER_BG:Int = 0x07101E;
    static inline var CARD_BG:Int = 0x112238;
    static inline var CARD_ALT:Int = 0x0E1B2E;
    static inline var ROW_ODD:Int = 0x12243B;
    static inline var ROW_EVEN:Int = 0x0E1D31;
    static inline var EDGE:Int = 0x2D5B88;
    static inline var CARD_EDGE:Int = 0x244266;
    static inline var RULE:Int = 0x1E3958;
    static inline var GOLD:Int = 0xF2B830;
    static inline var GOLD_DIM:Int = 0x9C751D;
    static inline var BTN_BG:Int = 0x162C46;
    static inline var BTN_HOVER:Int = 0x204064;
    static inline var BTN_ACTIVE:Int = 0x1B4B5A;
    static inline var WIN_COL:Int = 0x5BD66E;
    static inline var LOSS_COL:Int = 0xFF5D6E;
    static inline var AMBER:Int = 0xF59E42;
    static inline var BAR_OFF:Int = 0x1A2E46;
    static inline var CAPTION:Int = 0x8FA4BD;

    static var TABS:Array<String> = ["OVERVIEW", "RANKED", "LEGENDS", "WEAPONS", "2V2 TEAMS", "COMBAT"];
    static var LEGEND_SORTS:Array<String> = ["Games", "Win %", "Level", "Time", "Ranked Elo", "KOs", "Damage"];
    static var WEAPON_SORTS:Array<String> = ["Time", "Damage", "KOs", "DPS", "s/KO", "Games", "Win %"];
    static var TEAM_SORTS:Array<String> = ["Rating", "Peak", "Games", "Win %"];

    public var isOpen(default, null):Bool = false;
    public var activeTab(default, null):Int = 0;

    var stage:Null<Stage> = null;
    var root:Null<Sprite> = null;
    var scrim:Null<Sprite> = null;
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
        if (modal != null) {
            if (fadeStart < 0) fadeStart = port.runtime.As3.getTimer();
            var t = (port.runtime.As3.getTimer() - fadeStart) / FADE_MS;
            var a = t >= 1.0 ? 1.0 : (t <= 0.0 ? 0.0 : t);
            if (modal.alpha != a) modal.alpha = a;
        }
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
            scrim = new Sprite();
            scrim.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
                if (onCloseCb != null) onCloseCb();
            });
            root.addChild(scrim);

            modal = new Sprite();
            drawModalChrome(modal);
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
        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : 1280.0;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : 720.0;
        lastW = Std.int(sw);
        lastH = Std.int(sh);

        var sg = scrim.graphics;
        sg.clear();
        sg.beginFill(0x040A14, 0.80);
        sg.drawRect(0, 0, sw, sh);
        sg.endFill();

        var scale = Math.min(1.12, Math.min((sw - 28.0) / PANEL_W, (sh - 28.0) / PANEL_H));
        if (scale < 0.45) scale = 0.45;
        modal.scaleX = scale;
        modal.scaleY = scale;
        modal.x = Math.round((sw - PANEL_W * scale) * 0.5);
        modal.y = Math.round((sh - PANEL_H * scale) * 0.5);
    }

    function drawModalChrome(target:Sprite):Void {
        var g = target.graphics;
        g.clear();
        // Outer steel-blue frame + midnight navy body
        g.lineStyle(2, EDGE, 1.0);
        g.beginFill(BG, 0.98);
        g.drawRoundRect(0, 0, PANEL_W, PANEL_H, 14, 14);
        g.endFill();

        // Subtle inner border
        g.lineStyle(1, 0x18304E, 0.9);
        g.drawRoundRect(3, 3, PANEL_W - 6, PANEL_H - 6, 11, 11);
        g.lineStyle();

        // Dark header slab
        g.beginFill(HEADER_BG, 1.0);
        g.drawRoundRectComplex(2, 2, PANEL_W - 4, HEADER_H - 2, 12, 12, 0, 0);
        g.endFill();

        // Top gold + teal Brawlhalla accent bars
        g.beginFill(GOLD, 0.95);
        g.drawRect(20, 2, PANEL_W - 40, 2.5);
        g.endFill();
        g.beginFill(UiKit.TEAL, 0.75);
        g.drawRect(2, HEADER_H, PANEL_W - 4, 1.5);
        g.endFill();

        // Tab strip background
        g.beginFill(0x091322, 0.95);
        g.drawRect(2, TAB_Y - 1, PANEL_W - 4, TAB_H + 4);
        g.endFill();
        g.beginFill(RULE, 1.0);
        g.drawRect(2, TAB_Y + TAB_H + 3, PANEL_W - 4, 1);
        g.endFill();

        // Footer bar
        g.beginFill(HEADER_BG, 0.96);
        g.drawRoundRectComplex(2, FOOTER_Y, PANEL_W - 4, FOOTER_H - 2, 0, 0, 12, 12);
        g.endFill();
        g.beginFill(RULE, 1.0);
        g.drawRect(2, FOOTER_Y, PANEL_W - 4, 1);
        g.endFill();
    }

    function redrawAll():Void {
        redrawHeader();
        redrawTabs();
        redrawBody();
        redrawFooter();
    }

    function redrawHeader():Void {
        if (headerLayer == null || profile == null) return;
        clearChildren(headerLayer);

        // Rank banner on left
        var r1 = profile.ranked1v1;
        var star = r1.star > 0 ? r1.star : (r1.elo > 0 ? RankedStats.starFromElo(r1.elo) : 0);
        var tierKey = star > 0 ? RankedStats.tierName(star) : "Unranked";
        var bannerBmp = RankedStats.banner(tierKey);
        var textX:Float = PAD;
        if (bannerBmp != null && bannerBmp.width > 0 && bannerBmp.height > 0) {
            var bmp = new Bitmap(bannerBmp);
            bmp.smoothing = true;
            var sc = Math.min(46.0 / bannerBmp.width, 58.0 / bannerBmp.height);
            bmp.scaleX = sc;
            bmp.scaleY = sc;
            bmp.x = PAD;
            bmp.y = Math.round((HEADER_H - bannerBmp.height * sc) * 0.5) + 2;
            headerLayer.addChild(bmp);
            textX = PAD + 56;
        }

        // Player name + ID
        var displayName = profile.name != "" ? profile.name : ("Player #" + profile.userId);
        var nameTf = UiKit.text(headerLayer, displayName, textX, 14, 22, UiKit.WHITE, UiKit.BOLD);
        UiKit.fit(nameTf, 350);

        var idStr = "BH ID #" + profile.userId;
        var nextBadgeX = textX + nameTf.width + 12;
        if (profile.region != "") {
            nextBadgeX += drawPill(headerLayer, profile.region.toUpperCase(), nextBadgeX, 18, 0x1A3D5C, UiKit.TEAL) + 8;
        }
        if (profile.clan != null && profile.clan.name != "") {
            drawPill(headerLayer, "<" + profile.clan.name + ">", nextBadgeX, 18, 0x2B2412, GOLD);
        }

        // Sub-line: ID, Level + XP bar, Ranked 1v1 quick chip
        var subText = idStr;
        if (profile.level > 0) {
            subText += "   ·   LVL " + profile.level + " (" + Math.round(profile.xpPercent * 100) + "% XP)";
        }
        if (r1.elo > 0) {
            subText += "   ·   1v1: " + r1.elo + " ELO (Peak " + r1.peak + ")";
        }
        UiKit.text(headerLayer, subText, textX, 46, 11.5, CAPTION, UiKit.MEDIUM);

        // Live API status pill
        var statusLabel = profile.loadingSummary();
        var statusBg = profile.anyError() ? 0x4A1B24 : (profile.isLoading() ? 0x1A3350 : 0x153B34);
        var statusFg = profile.anyError() ? LOSS_COL : (profile.isLoading() ? GOLD : WIN_COL);
        drawPill(headerLayer, statusLabel, PANEL_W - 314, 26, statusBg, statusFg);

        // Refresh & Close buttons
        makeButton(headerLayer, "Refresh [R]", PANEL_W - 216, 22, 98, 32, BTN_BG, UiKit.TEAL, function():Void {
            if (onRefreshCb != null) onRefreshCb();
        });
        makeButton(headerLayer, "Close [ESC]", PANEL_W - 108, 22, 90, 32, 0x3D1B26, 0xFF8A95, function():Void {
            if (onCloseCb != null) onCloseCb();
        });
    }

    function redrawTabs():Void {
        if (tabLayer == null) return;
        clearChildren(tabLayer);

        var tabW:Float = (INNER_W - (TABS.length - 1) * 8.0) / TABS.length;
        for (i in 0...TABS.length) {
            var idx = i;
            var active = (idx == activeTab);
            var tx = PAD + idx * (tabW + 8.0);
            var tab = new Sprite();
            tab.x = tx;
            tab.y = TAB_Y + 2;
            tab.buttonMode = true;
            tab.useHandCursor = true;

            function paint(hover:Bool):Void {
                var g = tab.graphics;
                g.clear();
                var bg = active ? BTN_ACTIVE : (hover ? BTN_HOVER : 0x0F1E33);
                var border = active ? UiKit.TEAL : (hover ? EDGE : CARD_EDGE);
                g.lineStyle(1, border, active ? 0.95 : 0.7);
                g.beginFill(bg, 1.0);
                g.drawRoundRect(0, 0, tabW, TAB_H - 2, 6, 6);
                g.endFill();
                if (active) {
                    g.lineStyle();
                    g.beginFill(GOLD, 1.0);
                    g.drawRect(8, TAB_H - 5, tabW - 16, 2.5);
                    g.endFill();
                }
            }
            paint(false);

            var label = (idx + 1) + ". " + TABS[idx];
            var tf = UiKit.text(tab, label, tabW * 0.5, 6, 12, active ? UiKit.WHITE : CAPTION, UiKit.BOLD, 0, true);
            tf.x = Math.round((tabW - tf.width) * 0.5);

            tab.addEventListener(MouseEvent.ROLL_OVER, function(_:Dynamic):Void {
                if (!active) paint(true);
            });
            tab.addEventListener(MouseEvent.ROLL_OUT, function(_:Dynamic):Void {
                if (!active) paint(false);
            });
            tab.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
                setTab(idx);
            });
            tabLayer.addChild(tab);
        }
    }

    function redrawFooter():Void {
        if (footerLayer == null) return;
        clearChildren(footerLayer);
        var hint = "LB/RB · 1-6: Tabs   |   D-Pad · Wheel: Page   |   X · S: Sort   |   Y · R: Refresh   |   B · ESC: Close";
        var tf = UiKit.text(footerLayer, hint, PANEL_W * 0.5, FOOTER_Y + 7, 10.5, CAPTION, UiKit.MEDIUM, 0, true);
        tf.x = Math.round((PANEL_W - tf.width) * 0.5);
    }

    function redrawBody():Void {
        if (bodyLayer == null || profile == null) return;
        clearChildren(bodyLayer);

        if (profile.userId <= 0) {
            drawEmptyMessage("Unable to inspect this player (missing Brawlhalla ID).");
            return;
        }
        if (profile.anyError() && profile.games <= 0 && !profile.ranked1v1.hasData) {
            drawEmptyMessage("Brawlhalla API is currently unreachable or rate-limited. Press [R] to retry.");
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

    function drawEmptyMessage(msg:String):Void {
        var box = makeCard(PAD, BODY_Y + 40, INNER_W, 140);
        bodyLayer.addChild(box);
        var tf = UiKit.text(box, msg, INNER_W * 0.5, 58, 14, CAPTION, UiKit.BOLD, INNER_W - 60, true);
        tf.x = Math.round((INNER_W - tf.width) * 0.5);
    }

    // ==================== TAB 0: OVERVIEW ====================

    function buildOverviewTab():Void {
        var p = profile;
        var topH:Float = 256.0;
        var c1W:Float = 324.0;
        var c2W:Float = 336.0;
        var c3W:Float = 312.0;
        var gap:Float = 12.0;

        // Card 1: Ranked 1v1
        var c1 = makeCard(PAD, BODY_Y, c1W, topH, true);
        bodyLayer.addChild(c1);
        drawCardHeader(c1, c1W, "RANKED 1V1", GOLD);
        drawRankedCardBody(c1, c1W, p.ranked1v1, p.rankedDone, false);

        // Card 2: Career Lifetime
        var c2 = makeCard(PAD + c1W + gap, BODY_Y, c2W, topH, true);
        bodyLayer.addChild(c2);
        drawCardHeader(c2, c2W, "LIFETIME CAREER", UiKit.TEAL);

        if (!p.allDone && p.games <= 0) {
            UiKit.text(c2, "Loading career statistics...", 16, 48, 12, CAPTION, UiKit.MEDIUM);
        } else {
            UiKit.text(c2, "ACCOUNT LEVEL " + (p.level > 0 ? Std.string(p.level) : "-"), 16, 42, 11.5, UiKit.WHITE, UiKit.BOLD);
            var xpPct = Math.max(0.0, Math.min(1.0, p.xpPercent));
            UiKit.text(c2, Math.round(xpPct * 100) + "% TO NEXT", c2W - 96, 42, 10, CAPTION, UiKit.BOLD);
            drawProgressBar(c2, 16, 60, c2W - 32, 7, xpPct, GOLD);

            var wrPct = p.games > 0 ? p.wins / p.games : 0.0;
            statRow(c2, 16, 78, c2W - 32, "Matches Played", ProfileStats.formatNumber(p.games), UiKit.WHITE);
            statRow(c2, 16, 98, c2W - 32, "Wins / Losses",
                ProfileStats.formatNumber(p.wins) + "W - " + ProfileStats.formatNumber(p.losses()) + "L (" + ProfileStats.formatWinrate(p.wins, p.games) + ")",
                wrPct >= 0.5 ? WIN_COL : LOSS_COL);
            drawProgressBar(c2, 16, 116, c2W - 32, 6, wrPct, wrPct >= 0.5 ? WIN_COL : LOSS_COL);

            var avgGame = p.games > 0 && p.matchTime > 0 ? p.matchTime / p.games : 0.0;
            statRow(c2, 16, 130, c2W - 32, "Total Match Time", ProfileStats.formatDuration(p.matchTime), UiKit.LIGHT);
            statRow(c2, 16, 150, c2W - 32, "Avg Match Length", ProfileStats.formatDuration(avgGame), CAPTION);
            statRow(c2, 16, 170, c2W - 32, "KOs / Falls (K/D)",
                ProfileStats.formatNumber(p.kos) + " / " + ProfileStats.formatNumber(p.falls) + " (" + round2(p.kd()) + ")",
                UiKit.TEAL);
            statRow(c2, 16, 190, c2W - 32, "Damage Dealt", ProfileStats.formatNumber(p.damageDealt), UiKit.WHITE);
            statRow(c2, 16, 210, c2W - 32, "Damage Taken", ProfileStats.formatNumber(p.damageTaken), CAPTION);
            var dmgRatio = p.damageTaken > 0 ? round2(p.damageDealt / p.damageTaken) : 0.0;
            statRow(c2, 16, 230, c2W - 32, "Damage Ratio", dmgRatio > 0 ? Std.string(dmgRatio) + "x" : "-", dmgRatio >= 1.0 ? WIN_COL : AMBER);
        }

        // Card 3: Season Rewards & Clan
        var c3 = makeCard(PAD + c1W + gap + c2W + gap, BODY_Y, c3W, topH, true);
        bodyLayer.addChild(c3);
        drawCardHeader(c3, c3W, "SEASON REWARDS & CLAN", GOLD);

        var glory = ProfileStats.estimateGlory(p);
        if (glory.eligible) {
            UiKit.text(c3, "ESTIMATED GLORY", 16, 42, 10, CAPTION, UiKit.BOLD);
            UiKit.text(c3, ProfileStats.formatNumber(glory.total), 16, 56, 24, GOLD, UiKit.BOLD);
            UiKit.text(c3, "Rating: " + ProfileStats.formatNumber(glory.fromRating)
                + "   +   Wins (" + glory.wins + "): " + ProfileStats.formatNumber(glory.fromWins),
                16, 86, 10.5, UiKit.LIGHT, UiKit.MEDIUM);
        } else {
            UiKit.text(c3, "ESTIMATED GLORY", 16, 42, 10, CAPTION, UiKit.BOLD);
            UiKit.text(c3, "NOT ELIGIBLE", 16, 58, 16, CAPTION, UiKit.BOLD);
            UiKit.text(c3, "Requires 10 ranked games this season", 16, 80, 10.5, CAPTION, UiKit.MEDIUM);
        }

        var resetElo = ProfileStats.softResetElo(p.ranked1v1.elo);
        statRow(c3, 16, 108, c3W - 32, "Best Season Peak", glory.peak > 0 ? Std.string(glory.peak) : "-", UiKit.WHITE);
        statRow(c3, 16, 128, c3W - 32, "1v1 Soft Reset", resetElo > 0 ? Std.string(resetElo) + " ELO" : "-", UiKit.TEAL);

        // Divider for Clan section
        var cg = c3.graphics;
        cg.beginFill(RULE, 1.0);
        cg.drawRect(14, 152, c3W - 28, 1);
        cg.endFill();

        UiKit.text(c3, "GUILD / CLAN", 16, 160, 10, UiKit.TEAL, UiKit.BOLD);
        if (p.clan != null && p.clan.name != "") {
            var cname = UiKit.text(c3, p.clan.name, 16, 176, 14, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(cname, c3W - 32);
            statRow(c3, 16, 198, c3W - 32, "Clan XP", ProfileStats.formatNumber(p.clan.xp), GOLD);
            if (p.clan.memberRank != "") {
                statRow(c3, 16, 216, c3W - 32, "Member Role", p.clan.memberRank, UiKit.LIGHT);
            }
            if (p.clan.memberXp > 0) {
                statRow(c3, 16, 234, c3W - 32, "Contribution", ProfileStats.formatNumber(p.clan.memberXp) + " XP", CAPTION);
            } else if (p.clan.memberCount > 0) {
                statRow(c3, 16, 234, c3W - 32, "Members", Std.string(p.clan.memberCount), CAPTION);
            }
        } else {
            UiKit.text(c3, p.guildDone ? "No Clan / Guild" : "Checking clan...", 16, 184, 12, CAPTION, UiKit.MEDIUM);
        }

        // Bottom Row: Top 4 Legends + Top 4 Weapons
        var botY = BODY_Y + topH + 12.0;
        var botH = BODY_H - topH - 12.0;
        var halfW = (INNER_W - gap) * 0.5;

        var legBox = makeCard(PAD, botY, halfW, botH, true);
        bodyLayer.addChild(legBox);
        drawCardHeader(legBox, halfW, "MOST PLAYED LEGENDS", UiKit.TEAL);
        drawTopLegendsList(legBox, halfW, p);

        var weapBox = makeCard(PAD + halfW + gap, botY, halfW, botH, true);
        bodyLayer.addChild(weapBox);
        drawCardHeader(weapBox, halfW, "MOST PLAYED WEAPONS", UiKit.TEAL);
        drawTopWeaponsList(weapBox, halfW, p);
    }

    function drawTopLegendsList(box:Sprite, w:Float, p:ProfileData):Void {
        var sorted = p.legends.copy();
        sorted.sort(function(a:LegendStat, b:LegendStat):Int {
            if (a.games != b.games) return b.games - a.games;
            return b.xp > a.xp ? 1 : -1;
        });
        var shown = 0;
        for (leg in sorted) {
            if (shown >= 4) break;
            if (leg.games <= 0 && leg.level <= 1) continue;
            var ry = 40.0 + shown * 38.0;
            var bg = shown % 2 == 0 ? ROW_ODD : ROW_EVEN;
            var g = box.graphics;
            g.beginFill(bg, 0.9);
            g.drawRoundRect(10, ry, w - 20, 34, 6, 6);
            g.endFill();

            placeLegendPortrait(box, leg, 16, ry + 3, 28);
            var nm = UiKit.text(box, leg.name, 50, ry + 3, 12, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(nm, 130);
            UiKit.text(box, "Lvl " + leg.level, 50, ry + 18, 9.5, CAPTION, UiKit.MEDIUM);

            var wr = ProfileStats.formatWinrate(leg.wins, leg.games);
            var wrPct = leg.games > 0 ? leg.wins / leg.games : 0.0;
            UiKit.text(box, leg.games + "G  " + leg.wins + "W (" + wr + ")", 192, ry + 5, 10.5, wrPct >= 0.5 ? WIN_COL : UiKit.LIGHT, UiKit.BOLD);
            drawProgressBar(box, 192, ry + 22, 136, 5, wrPct, wrPct >= 0.5 ? WIN_COL : LOSS_COL);

            var eloStr = leg.rankedElo > 0 ? (leg.rankedElo + " ELO") : ProfileStats.formatDuration(leg.matchTime);
            var eloCol = leg.rankedElo > 0 ? GOLD : CAPTION;
            var etf = UiKit.text(box, eloStr, w - 92, ry + 10, 11, eloCol, UiKit.BOLD);
            etf.x = w - etf.width - 18;
            shown++;
        }
        if (shown == 0) {
            UiKit.text(box, p.allDone ? "No legend match data available." : "Loading legends...", 16, 48, 12, CAPTION, UiKit.MEDIUM);
        }
    }

    function drawTopWeaponsList(box:Sprite, w:Float, p:ProfileData):Void {
        var list = [for (wp in p.weapons) if (!wp.isSpecial && wp.timeHeld > 0) wp];
        list.sort(function(a:WeaponStat, b:WeaponStat):Int {
            return b.timeHeld > a.timeHeld ? 1 : -1;
        });
        var maxTime = list.length > 0 ? list[0].timeHeld : 1.0;
        var shown = 0;
        for (wp in list) {
            if (shown >= 4) break;
            var ry = 40.0 + shown * 38.0;
            var bg = shown % 2 == 0 ? ROW_ODD : ROW_EVEN;
            var g = box.graphics;
            g.beginFill(bg, 0.9);
            g.drawRoundRect(10, ry, w - 20, 34, 6, 6);
            g.endFill();

            placeWeaponBadge(box, wp, 16, ry + 4, 26);
            var nm = UiKit.text(box, wp.displayName, 48, ry + 3, 12, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(nm, 130);
            UiKit.text(box, ProfileStats.formatDuration(wp.timeHeld), 48, ry + 18, 9.5, UiKit.TEAL, UiKit.BOLD);

            drawProgressBar(box, 184, ry + 22, 130, 5, maxTime > 0 ? wp.timeHeld / maxTime : 0.0, UiKit.TEAL);
            UiKit.text(box, ProfileStats.formatNumber(wp.kos) + " KOs  ·  " + round1(wp.dps()) + " DPS", 184, ry + 5, 10.5, UiKit.LIGHT, UiKit.BOLD);

            var dmgTf = UiKit.text(box, ProfileStats.formatNumber(wp.damage) + " DMG", w - 100, ry + 10, 10.5, CAPTION, UiKit.BOLD);
            dmgTf.x = w - dmgTf.width - 18;
            shown++;
        }
        if (shown == 0) {
            UiKit.text(box, p.allDone ? "No weapon data available." : "Loading weapons...", 16, 48, 12, CAPTION, UiKit.MEDIUM);
        }
    }

    // ==================== TAB 1: RANKED ====================

    function buildRankedTab():Void {
        var p = profile;
        var gap:Float = 12.0;
        var cardW:Float = (INNER_W - gap * 3.0) / 4.0;
        var topH:Float = 224.0;

        // 1. Ranked 1v1
        var c1 = makeCard(PAD, BODY_Y, cardW, topH, true);
        bodyLayer.addChild(c1);
        drawCardHeader(c1, cardW, "RANKED 1V1", GOLD);
        drawRankedCardBody(c1, cardW, p.ranked1v1, p.rankedDone, true);

        // 2. Best 2v2 Team
        var c2 = makeCard(PAD + (cardW + gap), BODY_Y, cardW, topH, true);
        bodyLayer.addChild(c2);
        drawCardHeader(c2, cardW, "BEST 2V2 TEAM", UiKit.TEAL);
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
            drawRankedCardBody(c2, cardW, summary, true, true, best.teamName);
        } else {
            UiKit.text(c2, p.teamsDone ? "No 2v2 Teams Found" : "Loading 2v2 teams...", 14, 52, 12, CAPTION, UiKit.MEDIUM, cardW - 28);
        }

        // 3. Ranked 3v3 / Seasonal
        var c3 = makeCard(PAD + (cardW + gap) * 2, BODY_Y, cardW, topH, true);
        bodyLayer.addChild(c3);
        drawCardHeader(c3, cardW, "RANKED 3V3", UiKit.TEAL);
        drawRankedCardBody(c3, cardW, p.ranked3v3, p.r3v3Done, true);

        // 4. Glory & Reset
        var c4 = makeCard(PAD + (cardW + gap) * 3, BODY_Y, cardW, topH, true);
        bodyLayer.addChild(c4);
        drawCardHeader(c4, cardW, "GLORY & RESET", GOLD);
        var glory = ProfileStats.estimateGlory(p);
        if (glory.eligible) {
            var gtf = UiKit.text(c4, ProfileStats.formatNumber(glory.total), cardW * 0.5, 42, 26, GOLD, UiKit.BOLD, 0, true);
            gtf.x = Math.round((cardW - gtf.width) * 0.5);
            var glb = UiKit.text(c4, "PROJECTED GLORY", cardW * 0.5, 72, 9.5, CAPTION, UiKit.BOLD, 0, true);
            glb.x = Math.round((cardW - glb.width) * 0.5);
            statRow(c4, 14, 96, cardW - 28, "Peak Bonus", ProfileStats.formatNumber(glory.fromRating), UiKit.WHITE);
            statRow(c4, 14, 116, cardW - 28, "Wins Bonus", ProfileStats.formatNumber(glory.fromWins), UiKit.WHITE);
            statRow(c4, 14, 136, cardW - 28, "Best Peak", Std.string(glory.peak), GOLD);
            statRow(c4, 14, 156, cardW - 28, "Season Wins", Std.string(glory.wins), WIN_COL);
        } else {
            UiKit.text(c4, "Need 10 ranked games for Glory", 14, 52, 11.5, CAPTION, UiKit.MEDIUM, cardW - 28);
        }
        var reset1v1 = ProfileStats.softResetElo(p.ranked1v1.elo);
        statRow(c4, 14, 184, cardW - 28, "1v1 Soft Reset", reset1v1 > 0 ? Std.string(reset1v1) : "-", UiKit.TEAL);

        // Bottom: Top Ranked Legends table
        var botY = BODY_Y + topH + 12.0;
        var botH = BODY_H - topH - 12.0;
        var box = makeCard(PAD, botY, INNER_W, botH, true);
        bodyLayer.addChild(box);
        drawCardHeader(box, INNER_W, "TOP RANKED LEGENDS (1V1)", GOLD);

        var rankedLegs = [for (l in p.legends) if (l.rankedElo > 0 || l.rankedGames > 0) l];
        rankedLegs.sort(function(a:LegendStat, b:LegendStat):Int {
            if (a.rankedElo != b.rankedElo) return b.rankedElo - a.rankedElo;
            return b.rankedPeak - a.rankedPeak;
        });

        if (rankedLegs.length == 0) {
            UiKit.text(box, p.rankedDone ? "No ranked legend records this season." : "Loading ranked legend records...", 16, 48, 12, CAPTION, UiKit.MEDIUM);
            return;
        }

        // Column headers
        UiKit.text(box, "#", 18, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "LEGEND", 52, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TIER", 300, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "ELO", 470, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "PEAK", 560, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "RECORD", 650, 38, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "WIN RATE", 800, 38, 9.5, CAPTION, UiKit.BOLD);

        var maxRows = 5;
        for (i in 0...Std.int(Math.min(maxRows, rankedLegs.length))) {
            var leg = rankedLegs[i];
            var ry = 56.0 + i * 33.0;
            var g = box.graphics;
            g.beginFill(i % 2 == 0 ? ROW_ODD : ROW_EVEN, 0.9);
            g.drawRoundRect(10, ry, INNER_W - 20, 29, 5, 5);
            g.endFill();

            UiKit.text(box, Std.string(i + 1), 18, ry + 7, 11, CAPTION, UiKit.BOLD);
            placeLegendPortrait(box, leg, 48, ry + 3, 23);
            var lnm = UiKit.text(box, leg.name, 78, ry + 6, 11.5, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(lnm, 200);

            var lstar = leg.rankedStar > 0 ? leg.rankedStar : (leg.rankedElo > 0 ? RankedStats.starFromElo(leg.rankedElo) : 0);
            var tierTxt = leg.rankedTier != "" ? leg.rankedTier.toUpperCase() : RankedStats.tierLabel(lstar);
            UiKit.text(box, tierTxt, 300, ry + 7, 10.5, UiKit.TEAL, UiKit.BOLD);
            UiKit.text(box, Std.string(leg.rankedElo), 470, ry + 6, 12, GOLD, UiKit.BOLD);
            UiKit.text(box, leg.rankedPeak > 0 ? Std.string(leg.rankedPeak) : "-", 560, ry + 7, 11, UiKit.LIGHT, UiKit.MEDIUM);
            UiKit.text(box, leg.rankedWins + "W - " + leg.rankedLosses() + "L (" + leg.rankedGames + ")", 650, ry + 7, 11, UiKit.LIGHT, UiKit.MEDIUM);

            var wrPct = leg.rankedGames > 0 ? leg.rankedWins / leg.rankedGames : 0.0;
            UiKit.text(box, ProfileStats.formatWinrate(leg.rankedWins, leg.rankedGames), 800, ry + 7, 11, wrPct >= 0.5 ? WIN_COL : LOSS_COL, UiKit.BOLD);
            drawProgressBar(box, 868, ry + 11, 100, 6, wrPct, wrPct >= 0.5 ? WIN_COL : LOSS_COL);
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

        var tableY = BODY_Y + 38.0;
        var tableH = BODY_H - 38.0;
        var box = makeCard(PAD, tableY, INNER_W, tableH, false);
        bodyLayer.addChild(box);

        if (list.length == 0) {
            UiKit.text(box, p.allDone ? "No legend statistics recorded." : "Loading legend breakdown...", 20, 48, 13, CAPTION, UiKit.MEDIUM);
            return;
        }

        // Table headers
        UiKit.text(box, "#", 16, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "LEGEND", 48, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "LVL", 270, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "GAMES", 345, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "W - L", 415, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "WIN %", 515, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TIME", 625, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "KOs / FALLS", 705, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "DAMAGE", 825, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "1V1 ELO", 920, 10, 9.5, CAPTION, UiKit.BOLD);

        var start = legendPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var leg = list[i];
            var rowIdx = i - start;
            var ry = 30.0 + rowIdx * 48.0;
            var g = box.graphics;
            g.beginFill(rowIdx % 2 == 0 ? ROW_ODD : ROW_EVEN, 0.92);
            g.drawRoundRect(8, ry, INNER_W - 16, 44, 6, 6);
            g.endFill();

            UiKit.text(box, Std.string(i + 1), 16, ry + 13, 11, CAPTION, UiKit.BOLD);
            placeLegendPortrait(box, leg, 44, ry + 5, 34);
            var nm = UiKit.text(box, leg.name, 86, ry + 5, 12.5, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(nm, 175);
            var wpair = (leg.weapon1 != "" ? ProfileStats.weaponDisplayName(leg.weapon1) : "")
                + (leg.weapon2 != "" ? " / " + ProfileStats.weaponDisplayName(leg.weapon2) : "");
            var wtf = UiKit.text(box, wpair, 86, ry + 23, 9.5, CAPTION, UiKit.MEDIUM);
            UiKit.fit(wtf, 175);

            UiKit.text(box, Std.string(leg.level), 270, ry + 7, 12, GOLD, UiKit.BOLD);
            drawProgressBar(box, 270, ry + 28, 52, 4, Math.max(0.0, Math.min(1.0, leg.xpPercent)), GOLD);

            UiKit.text(box, ProfileStats.formatNumber(leg.games), 345, ry + 13, 11.5, UiKit.WHITE, UiKit.BOLD);
            UiKit.text(box, leg.wins + "-" + leg.losses(), 415, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);

            var wr = leg.games > 0 ? leg.wins / leg.games : 0.0;
            UiKit.text(box, ProfileStats.formatWinrate(leg.wins, leg.games), 515, ry + 7, 11, wr >= 0.5 ? WIN_COL : LOSS_COL, UiKit.BOLD);
            drawProgressBar(box, 515, ry + 27, 84, 5, wr, wr >= 0.5 ? WIN_COL : LOSS_COL);

            UiKit.text(box, ProfileStats.formatDuration(leg.matchTime), 625, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);
            UiKit.text(box, leg.kos + " / " + leg.falls + " (" + round1(leg.kd()) + ")", 705, ry + 13, 10.5, UiKit.TEAL, UiKit.MEDIUM);
            UiKit.text(box, ProfileStats.formatNumber(leg.damageDealt), 825, ry + 13, 11, UiKit.WHITE, UiKit.MEDIUM);
            UiKit.text(box, leg.rankedElo > 0 ? Std.string(leg.rankedElo) : "-", 920, ry + 13, 11.5, leg.rankedElo > 0 ? GOLD : CAPTION, UiKit.BOLD);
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

        var tableY = BODY_Y + 38.0;
        var tableH = BODY_H - 38.0;
        var box = makeCard(PAD, tableY, INNER_W, tableH, false);
        bodyLayer.addChild(box);

        if (list.length == 0) {
            UiKit.text(box, p.allDone ? "No weapon statistics recorded." : "Loading weapon breakdown...", 20, 48, 13, CAPTION, UiKit.MEDIUM);
            return;
        }

        var maxTime = 1.0;
        for (wp in p.weapons) if (wp.timeHeld > maxTime) maxTime = wp.timeHeld;

        UiKit.text(box, "#", 16, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "WEAPON", 48, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "LEGENDS", 245, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TIME HELD", 325, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "DAMAGE", 465, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "DPS", 575, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "KOs", 660, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TIME / KO", 740, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "GAMES", 845, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "WIN %", 925, 10, 9.5, CAPTION, UiKit.BOLD);

        var start = weaponPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var wp = list[i];
            var rowIdx = i - start;
            var ry = 30.0 + rowIdx * 48.0;
            var g = box.graphics;
            g.beginFill(rowIdx % 2 == 0 ? ROW_ODD : ROW_EVEN, 0.92);
            g.drawRoundRect(8, ry, INNER_W - 16, 44, 6, 6);
            g.endFill();

            UiKit.text(box, Std.string(i + 1), 16, ry + 13, 11, CAPTION, UiKit.BOLD);
            placeWeaponBadge(box, wp, 44, ry + 6, 32);
            var nm = UiKit.text(box, wp.displayName, 84, ry + 12, 12.5, wp.isSpecial ? GOLD : UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(nm, 155);

            UiKit.text(box, wp.isSpecial ? "All" : Std.string(wp.legendCount), 245, ry + 13, 11, CAPTION, UiKit.MEDIUM);

            if (wp.timeHeld > 0) {
                UiKit.text(box, ProfileStats.formatDuration(wp.timeHeld), 325, ry + 7, 11, UiKit.TEAL, UiKit.BOLD);
                drawProgressBar(box, 325, ry + 27, 118, 5, wp.timeHeld / maxTime, UiKit.TEAL);
            } else {
                UiKit.text(box, "-", 325, ry + 13, 11, CAPTION, UiKit.MEDIUM);
            }

            UiKit.text(box, ProfileStats.formatNumber(wp.damage), 465, ry + 13, 11.5, UiKit.WHITE, UiKit.BOLD);
            UiKit.text(box, wp.dps() > 0 ? Std.string(round1(wp.dps())) : "-", 575, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);
            UiKit.text(box, ProfileStats.formatNumber(wp.kos), 660, ry + 13, 11.5, GOLD, UiKit.BOLD);
            UiKit.text(box, wp.secPerKo() > 0 ? (round1(wp.secPerKo()) + "s") : "-", 740, ry + 13, 11, CAPTION, UiKit.MEDIUM);
            UiKit.text(box, ProfileStats.formatNumber(wp.games), 845, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);

            var wr = wp.games > 0 ? wp.wins / wp.games : 0.0;
            UiKit.text(box, ProfileStats.formatWinrate(wp.wins, wp.games), 925, ry + 13, 11, wr >= 0.5 ? WIN_COL : LOSS_COL, UiKit.BOLD);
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

        var tableY = BODY_Y + 38.0;
        var tableH = BODY_H - 38.0;
        var box = makeCard(PAD, tableY, INNER_W, tableH, false);
        bodyLayer.addChild(box);

        if (list.length == 0) {
            UiKit.text(box, p.teamsDone ? "No Ranked 2v2 teams played this season." : "Loading 2v2 teams...", 20, 48, 13, CAPTION, UiKit.MEDIUM);
            return;
        }

        UiKit.text(box, "#", 16, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TEAM / PARTNER", 56, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "TIER", 415, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "ELO", 560, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "PEAK", 635, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "RECORD", 715, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "WIN %", 825, 10, 9.5, CAPTION, UiKit.BOLD);
        UiKit.text(box, "REGION", 930, 10, 9.5, CAPTION, UiKit.BOLD);

        var start = teamPage * PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + PAGE_SIZE));
        for (i in start...end) {
            var t = list[i];
            var rowIdx = i - start;
            var ry = 30.0 + rowIdx * 48.0;
            var g = box.graphics;
            g.beginFill(rowIdx % 2 == 0 ? ROW_ODD : ROW_EVEN, 0.92);
            g.drawRoundRect(8, ry, INNER_W - 16, 44, 6, 6);
            g.endFill();

            UiKit.text(box, Std.string(i + 1), 16, ry + 13, 11, CAPTION, UiKit.BOLD);

            var tstar = t.star > 0 ? t.star : (t.rating > 0 ? RankedStats.starFromElo(t.rating) : 0);
            var banner = RankedStats.banner(tstar > 0 ? RankedStats.tierName(tstar) : "Unranked");
            if (banner != null && banner.width > 0) {
                var bmp = new Bitmap(banner);
                bmp.smoothing = true;
                var sc = Math.min(26.0 / banner.width, 32.0 / banner.height);
                bmp.scaleX = sc;
                bmp.scaleY = sc;
                bmp.x = 46;
                bmp.y = ry + 6;
                box.addChild(bmp);
            }

            var tnm = UiKit.text(box, t.teamName != "" ? t.teamName : "Team #" + (i + 1), 82, ry + 5, 12, UiKit.WHITE, UiKit.BOLD);
            UiKit.fit(tnm, 315);
            if (t.partnerName != "" && t.partnerName != t.teamName) {
                var pnm = UiKit.text(box, "Partner: " + t.partnerName, 82, ry + 23, 9.5, UiKit.TEAL, UiKit.MEDIUM);
                UiKit.fit(pnm, 315);
            }

            var tierStr = t.tier != "" ? t.tier.toUpperCase() : RankedStats.tierLabel(tstar);
            UiKit.text(box, tierStr, 415, ry + 13, 11, UiKit.TEAL, UiKit.BOLD);
            UiKit.text(box, Std.string(t.rating), 560, ry + 12, 12.5, GOLD, UiKit.BOLD);
            UiKit.text(box, t.peak > 0 ? Std.string(t.peak) : "-", 635, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);
            UiKit.text(box, t.wins + "W - " + t.losses() + "L", 715, ry + 13, 11, UiKit.LIGHT, UiKit.MEDIUM);

            var wr = t.games > 0 ? t.wins / t.games : 0.0;
            UiKit.text(box, ProfileStats.formatWinrate(t.wins, t.games), 825, ry + 7, 11, wr >= 0.5 ? WIN_COL : LOSS_COL, UiKit.BOLD);
            drawProgressBar(box, 825, ry + 27, 86, 5, wr, wr >= 0.5 ? WIN_COL : LOSS_COL);

            UiKit.text(box, t.region != "" ? t.region.toUpperCase() : "-", 930, ry + 13, 10.5, CAPTION, UiKit.BOLD);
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
        var gap:Float = 12.0;
        var halfW = (INNER_W - gap) * 0.5;
        var topH:Float = 252.0;

        // Top Left: Combat Efficiency
        var c1 = makeCard(PAD, BODY_Y, halfW, topH, true);
        bodyLayer.addChild(c1);
        drawCardHeader(c1, halfW, "COMBAT EFFICIENCY", UiKit.TEAL);

        var avgDmgGame = p.games > 0 ? p.damageDealt / p.games : 0.0;
        var avgDmgKo = p.kos > 0 ? p.damageDealt / p.kos : 0.0;
        var avgLen = p.games > 0 ? p.matchTime / p.games : 0.0;

        statRow(c1, 16, 44, halfW - 32, "Total KOs", ProfileStats.formatNumber(p.kos), WIN_COL);
        statRow(c1, 16, 66, halfW - 32, "Total Falls", ProfileStats.formatNumber(p.falls), LOSS_COL);
        statRow(c1, 16, 88, halfW - 32, "Suicides / Team KOs", ProfileStats.formatNumber(p.suicides) + " / " + ProfileStats.formatNumber(p.teamKos), AMBER);
        statRow(c1, 16, 110, halfW - 32, "K/D Ratio", Std.string(round2(p.kd())), UiKit.TEAL);
        statRow(c1, 16, 132, halfW - 32, "Avg Damage / Game", ProfileStats.formatNumber(avgDmgGame), UiKit.WHITE);
        statRow(c1, 16, 154, halfW - 32, "Avg Damage / KO", ProfileStats.formatNumber(avgDmgKo), GOLD);
        statRow(c1, 16, 176, halfW - 32, "Avg Match Duration", ProfileStats.formatDuration(avgLen), CAPTION);

        var totalExchange = p.damageDealt + p.damageTaken;
        var dealtFrac = totalExchange > 0 ? p.damageDealt / totalExchange : 0.5;
        UiKit.text(c1, "DAMAGE DEALT (" + ProfileStats.formatNumber(p.damageDealt) + ")  VS  TAKEN (" + ProfileStats.formatNumber(p.damageTaken) + ")",
            16, 204, 9.5, CAPTION, UiKit.BOLD);
        drawSplitBar(c1, 16, 222, halfW - 32, 10, dealtFrac, WIN_COL, LOSS_COL);

        // Top Right: Damage & KO Sources
        var c2 = makeCard(PAD + halfW + gap, BODY_Y, halfW, topH, true);
        bodyLayer.addChild(c2);
        drawCardHeader(c2, halfW, "DAMAGE & KO SOURCES", GOLD);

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
            {label: "Weapons", dmg: wDmg, kos: wKos, col: UiKit.TEAL},
            {label: "Unarmed", dmg: uDmg, kos: p.koUnarmed, col: GOLD},
            {label: "Thrown Items", dmg: tDmg, kos: p.koThrown, col: AMBER},
            {label: "Gadgets", dmg: gDmg, kos: gKos, col: WIN_COL}
        ];
        for (i in 0...rows.length) {
            var r = rows[i];
            var ry = 46.0 + i * 48.0;
            var pct = Math.round((r.dmg / sumSrc) * 1000.0) / 10.0;
            UiKit.text(c2, r.label, 16, ry, 12, UiKit.WHITE, UiKit.BOLD);
            var info = ProfileStats.formatNumber(r.dmg) + " DMG (" + pct + "%)   ·   " + ProfileStats.formatNumber(r.kos) + " KOs";
            var itf = UiKit.text(c2, info, halfW - 220, ry + 1, 10.5, r.col, UiKit.BOLD);
            itf.x = halfW - itf.width - 16;
            drawProgressBar(c2, 16, ry + 20, halfW - 32, 8, Math.min(1.0, r.dmg / sumSrc), r.col);
        }

        // Bottom Row: 5 Gadget Mastery Cards
        var botY = BODY_Y + topH + 12.0;
        var botH = BODY_H - topH - 12.0;
        var gCardW = (INNER_W - gap * 4.0) / 5.0;
        var gadgets = [
            {name: "BOUNCY BOMB", kos: p.koBomb, dmg: p.dmgBomb, col: LOSS_COL},
            {name: "PRESSURE MINE", kos: p.koMine, dmg: p.dmgMine, col: AMBER},
            {name: "SPIKE BALL", kos: p.koSpikeball, dmg: p.dmgSpikeball, col: UiKit.TEAL},
            {name: "SNOWBALL", kos: p.koSnowball, dmg: p.dmgSnowball, col: 0x7EC8FF},
            {name: "SIDEKICK", kos: p.koSidekick, dmg: p.dmgSidekick, col: GOLD}
        ];

        for (i in 0...gadgets.length) {
            var gd = gadgets[i];
            var gx = PAD + i * (gCardW + gap);
            var gc = makeCard(gx, botY, gCardW, botH, true);
            bodyLayer.addChild(gc);
            drawCardHeader(gc, gCardW, gd.name, gd.col);

            var ktf = UiKit.text(gc, ProfileStats.formatNumber(gd.kos), gCardW * 0.5, 48, 24, UiKit.WHITE, UiKit.BOLD, 0, true);
            ktf.x = Math.round((gCardW - ktf.width) * 0.5);
            var klb = UiKit.text(gc, "GADGET KOs", gCardW * 0.5, 78, 9, CAPTION, UiKit.BOLD, 0, true);
            klb.x = Math.round((gCardW - klb.width) * 0.5);

            statRow(gc, 12, 114, gCardW - 24, "Damage", ProfileStats.formatNumber(gd.dmg), gd.col);
            var dpk = gd.kos > 0 ? Math.round(gd.dmg / gd.kos) : 0;
            statRow(gc, 12, 138, gCardW - 24, "Dmg / KO", dpk > 0 ? ProfileStats.formatNumber(dpk) : "-", UiKit.LIGHT);
        }
    }

    // ==================== SHARED UI HELPERS ====================

    function drawRankedCardBody(
        card:Sprite,
        w:Float,
        r:RankedSummary,
        done:Bool,
        compact:Bool,
        ?subtitle:String
    ):Void {
        if (!r.hasData) {
            var msg = done ? "Unranked / No Data" : "Loading ranked data...";
            UiKit.text(card, msg, 16, 48, 12, CAPTION, UiKit.MEDIUM, w - 32);
            return;
        }
        var star = r.star > 0 ? r.star : (r.elo > 0 ? RankedStats.starFromElo(r.elo) : 0);
        var tierName = star > 0 ? RankedStats.tierName(star) : "Unranked";
        var tierLabel = r.tier != "" ? r.tier.toUpperCase() : RankedStats.tierLabel(star);

        var bannerData = RankedStats.banner(tierName);
        var bx:Float = 14.0;
        if (bannerData != null && bannerData.width > 0) {
            var bmp = new Bitmap(bannerData);
            bmp.smoothing = true;
            var bw = compact ? 42.0 : 54.0;
            var bh = compact ? 52.0 : 66.0;
            var sc = Math.min(bw / bannerData.width, bh / bannerData.height);
            bmp.scaleX = sc;
            bmp.scaleY = sc;
            bmp.x = 14;
            bmp.y = 42;
            card.addChild(bmp);
            bx = 14 + bw + 10;
        }

        if (subtitle != null && subtitle != "") {
            var sub = UiKit.text(card, subtitle, bx, 38, 10, UiKit.LIGHT, UiKit.BOLD);
            UiKit.fit(sub, w - bx - 12);
        }
        var tierTf = UiKit.text(card, tierLabel, bx, subtitle != null ? 52 : 42, 11, UiKit.TEAL, UiKit.BOLD);
        UiKit.fit(tierTf, w - bx - 12);
        UiKit.text(card, r.elo > 0 ? Std.string(r.elo) : "-", bx, subtitle != null ? 66 : 56, compact ? 22 : 26, UiKit.WHITE, UiKit.BOLD);

        var barY = compact ? 104.0 : 114.0;
        var top = star >= port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
        var filled = top ? 5 : RankedStats.notch(star);
        drawSegmentedBar(card, 14, barY, w - 28, 6, 5, filled, UiKit.TEAL);

        if (!top && r.elo > 0) {
            var next = RankedStats.nextTierElo(r.elo);
            if (next > r.elo) {
                UiKit.text(card, (next - r.elo) + " TO " + RankedStats.tierLabel(RankedStats.starFromElo(next)),
                    14, barY + 10, 9.5, CAPTION, UiKit.BOLD);
            }
        }

        var sy = compact ? 132.0 : 146.0;
        var step = compact ? 19.0 : 21.0;
        statRow(card, 14, sy, w - 28, "Peak Rating", r.peak > 0 ? Std.string(r.peak) : "-", GOLD);
        statRow(card, 14, sy + step, w - 28, "Record", r.wins + "W - " + r.losses() + "L", UiKit.LIGHT);
        var wr = r.games > 0 ? r.wins / r.games : 0.0;
        statRow(card, 14, sy + step * 2, w - 28, "Win Rate", ProfileStats.formatWinrate(r.wins, r.games), wr >= 0.5 ? WIN_COL : LOSS_COL);
        statRow(card, 14, sy + step * 3, w - 28, "Matches", ProfileStats.formatNumber(r.games), UiKit.WHITE);
        if (!compact) {
            var rankText = r.regionRank > 0 ? ("#" + r.regionRank + (r.region != "" ? " " + r.region : "")) : (r.globalRank > 0 ? "#" + r.globalRank + " Global" : "-");
            statRow(card, 14, sy + step * 4, w - 28, "Leaderboard", rankText, UiKit.TEAL);
        }
    }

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
        UiKit.text(bodyLayer, "SORT:", PAD, BODY_Y + 8, 10, CAPTION, UiKit.BOLD);
        var sx:Float = PAD + 44.0;
        for (i in 0...labels.length) {
            var idx = i;
            var isAct = (idx == activeSort);
            var bw:Float = Math.max(58.0, labels[idx].length * 7.5 + 18.0);
            makeButton(
                bodyLayer,
                labels[idx] + (isAct ? (desc ? " v" : " ^") : ""),
                sx, BODY_Y + 2, bw, 26,
                isAct ? BTN_ACTIVE : BTN_BG,
                isAct ? GOLD : CARD_EDGE,
                function():Void { onSortClick(idx); }
            );
            sx += bw + 6.0;
        }

        makeButton(bodyLayer, desc ? "DESC" : "ASC", sx + 4, BODY_Y + 2, 54, 26, BTN_BG, UiKit.TEAL, onDirClick);

        // Right side: count + Prev / Page / Next
        var ctf = UiKit.text(bodyLayer, countText, PANEL_W - 290, BODY_Y + 7, 10.5, CAPTION, UiKit.BOLD);
        ctf.x = PANEL_W - PAD - 208 - ctf.width - 12;

        makeButton(bodyLayer, "<", PANEL_W - PAD - 208, BODY_Y + 2, 34, 26, BTN_BG, CARD_EDGE, onPrev);
        var ptf = UiKit.text(bodyLayer, "Page " + (page + 1) + " / " + totalPages, PANEL_W - PAD - 168, BODY_Y + 7, 11, UiKit.WHITE, UiKit.BOLD, 0, true);
        ptf.x = Math.round(PANEL_W - PAD - 104 - ptf.width * 0.5);
        makeButton(bodyLayer, ">", PANEL_W - PAD - 34, BODY_Y + 2, 34, 26, BTN_BG, CARD_EDGE, onNext);
    }

    function placeLegendPortrait(parent:Sprite, leg:LegendStat, x:Float, y:Float, size:Float):Void {
        var holder = new Sprite();
        holder.x = x;
        holder.y = y;
        var g = holder.graphics;
        g.beginFill(0x091322, 1.0);
        g.lineStyle(1, CARD_EDGE, 0.9);
        g.drawRoundRect(0, 0, size, size, 4, 4);
        g.endFill();
        parent.addChild(holder);

        var icon = RankedStats.portrait(leg.portrait, leg.portraitFile);
        if (icon != null) {
            var b = icon.getBounds(icon);
            if (b != null && b.width > 0 && b.height > 0) {
                var sc = Math.min((size - 2) / b.width, (size - 2) / b.height);
                icon.scaleX = sc;
                icon.scaleY = sc;
                icon.x = Math.round((size - b.width * sc) * 0.5 - b.x * sc);
                icon.y = Math.round((size - b.height * sc) * 0.5 - b.y * sc);
                holder.addChild(icon);
                return;
            }
        }
        var abbr = leg.name != "" ? leg.name.substr(0, 2).toUpperCase() : "?";
        var tf = UiKit.text(holder, abbr, size * 0.5, (size - 14) * 0.5, 10, UiKit.TEAL, UiKit.BOLD, 0, true);
        tf.x = Math.round((size - tf.width) * 0.5);
    }

    function placeWeaponBadge(parent:Sprite, wp:WeaponStat, x:Float, y:Float, size:Float):Void {
        var holder = new Sprite();
        holder.x = x;
        holder.y = y;
        var g = holder.graphics;
        g.beginFill(0x091322, 1.0);
        g.lineStyle(1, wp.isSpecial ? GOLD_DIM : CARD_EDGE, 0.9);
        g.drawRoundRect(0, 0, size, size, 5, 5);
        g.endFill();
        parent.addChild(holder);

        var icon = ProfileStats.weaponIcon(wp.weaponKey);
        if (icon != null) {
            var b = icon.getBounds(icon);
            if (b != null && b.width > 0 && b.height > 0) {
                var sc = Math.min((size - 4) / b.width, (size - 4) / b.height);
                icon.scaleX = sc;
                icon.scaleY = sc;
                icon.x = Math.round((size - b.width * sc) * 0.5 - b.x * sc);
                icon.y = Math.round((size - b.height * sc) * 0.5 - b.y * sc);
                holder.addChild(icon);
                return;
            }
        }
        var abbr = wp.displayName.length >= 2 ? wp.displayName.substr(0, 2).toUpperCase() : wp.displayName;
        var tf = UiKit.text(holder, abbr, size * 0.5, (size - 14) * 0.5, 10, wp.isSpecial ? GOLD : UiKit.TEAL, UiKit.BOLD, 0, true);
        tf.x = Math.round((size - tf.width) * 0.5);
    }

    function makeCard(x:Float, y:Float, w:Float, h:Float, alt:Bool = false):Sprite {
        var s = new Sprite();
        s.x = x;
        s.y = y;
        var g = s.graphics;
        g.lineStyle(1, CARD_EDGE, 0.95);
        g.beginFill(alt ? CARD_BG : CARD_ALT, 0.96);
        g.drawRoundRect(0, 0, w, h, 8, 8);
        g.endFill();
        return s;
    }

    function drawCardHeader(card:Sprite, w:Float, title:String, accent:Int):Void {
        var g = card.graphics;
        g.beginFill(0x0A1525, 0.95);
        g.drawRoundRectComplex(1, 1, w - 2, 30, 7, 7, 0, 0);
        g.endFill();
        g.beginFill(accent, 0.9);
        g.drawRect(1, 30, w - 2, 1.5);
        g.endFill();
        UiKit.text(card, title, 14, 7, 11.5, accent, UiKit.BOLD);
    }

    function statRow(parent:Sprite, x:Float, y:Float, w:Float, label:String, value:String, valColor:Int):Void {
        UiKit.text(parent, label, x, y, 11, CAPTION, UiKit.MEDIUM);
        var vtf = UiKit.text(parent, value, x + w, y, 11, valColor, UiKit.BOLD);
        UiKit.fit(vtf, w * 0.58);
        vtf.x = x + w - vtf.width;
    }

    function drawProgressBar(parent:Sprite, x:Float, y:Float, w:Float, h:Float, pct:Float, color:Int):Void {
        var clamped = Math.max(0.0, Math.min(1.0, pct));
        var g = parent.graphics;
        g.beginFill(BAR_OFF, 1.0);
        g.drawRoundRect(x, y, w, h, h, h);
        g.endFill();
        if (clamped > 0.01) {
            g.beginFill(color, 1.0);
            g.drawRoundRect(x, y, Math.max(h, w * clamped), h, h, h);
            g.endFill();
        }
    }

    function drawSplitBar(parent:Sprite, x:Float, y:Float, w:Float, h:Float, leftFrac:Float, leftCol:Int, rightCol:Int):Void {
        var clamped = Math.max(0.05, Math.min(0.95, leftFrac));
        var g = parent.graphics;
        g.beginFill(rightCol, 1.0);
        g.drawRoundRect(x, y, w, h, h, h);
        g.endFill();
        g.beginFill(leftCol, 1.0);
        g.drawRoundRect(x, y, w * clamped, h, h, h);
        g.endFill();
    }

    function drawSegmentedBar(parent:Sprite, x:Float, y:Float, w:Float, h:Float, segments:Int, filled:Int, color:Int):Void {
        var gap = 4.0;
        var segW = (w - gap * (segments - 1)) / segments;
        var g = parent.graphics;
        for (i in 0...segments) {
            g.beginFill(i < filled ? color : BAR_OFF, 1.0);
            g.drawRect(x + i * (segW + gap), y, segW, h);
            g.endFill();
        }
    }

    function drawPill(parent:Sprite, text:String, x:Float, y:Float, bg:Int, fg:Int):Float {
        var s = new Sprite();
        s.x = x;
        s.y = y;
        parent.addChild(s);
        var label = UiKit.text(s, text, 10, 3, 10, fg, UiKit.BOLD);
        var pw = Math.round(label.width + 20);
        var ph = 22.0;
        var g = s.graphics;
        g.lineStyle(1, fg, 0.45);
        g.beginFill(bg, 0.96);
        g.drawRoundRect(0, 0, pw, ph, 11, 11);
        g.endFill();
        return pw;
    }

    function makeButton(
        parent:Sprite,
        label:String,
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        bg:Int,
        border:Int,
        onClick:Void->Void
    ):Sprite {
        var btn = new Sprite();
        btn.x = x;
        btn.y = y;
        btn.buttonMode = true;
        btn.useHandCursor = true;

        function paint(hover:Bool):Void {
            var g = btn.graphics;
            g.clear();
            g.lineStyle(1, border, hover ? 1.0 : 0.75);
            g.beginFill(hover ? BTN_HOVER : bg, 0.98);
            g.drawRoundRect(0, 0, w, h, 6, 6);
            g.endFill();
        }
        paint(false);

        var tf = UiKit.text(btn, label, w * 0.5, (h - 17) * 0.5, 11, UiKit.WHITE, UiKit.BOLD, 0, true);
        UiKit.fit(tf, w - 10);
        tf.x = Math.round((w - tf.width) * 0.5);

        btn.addEventListener(MouseEvent.ROLL_OVER, function(_:Dynamic):Void { paint(true); });
        btn.addEventListener(MouseEvent.ROLL_OUT, function(_:Dynamic):Void { paint(false); });
        btn.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
            if (onClick != null) onClick();
        });
        parent.addChild(btn);
        return btn;
    }

    static function clearChildren(s:Sprite):Void {
        while (s.numChildren > 0) s.removeChildAt(0);
        s.graphics.clear();
    }

    static function round1(v:Float):Float {
        return Math.round(v * 10.0) / 10.0;
    }

    static function round2(v:Float):Float {
        return Math.round(v * 100.0) / 100.0;
    }
}
