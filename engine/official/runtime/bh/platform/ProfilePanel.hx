package bh.platform;

import bh.platform.ProfilePanelOverview;
import bh.platform.ProfilePanelTables;
import bh.platform.ProfilePanelUi;
import bh.platform.ProfileStats;
import flash.display.Bitmap;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;

/**
 * Brawlhalla-styled Profile Analyzer (Overview, Ranked, Legends, Weapons, 2v2 Teams, Combat), full
 * screen after the mockup's "Player stats" pages: the arena art fills the window and the page is laid
 * out on the mockup's own 1920x1080 canvas, scaled uniformly and centred.
 * Supports Mouse (click + wheel), Keyboard, and Controller navigation.
 */
class ProfilePanel {
    static inline var FADE_MS:Float = 160.0;
    static var TABS:Array<String> = ["OVERVIEW", "RANKED", "LEGENDS", "WEAPONS", "2V2 TEAMS", "COMBAT"];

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
            legendSortIdx = (legendSortIdx + 1) % ProfilePanelTables.LEGEND_SORTS.length;
            legendPage = 0;
            redrawBody();
        } else if (activeTab == 3) {
            weaponSortIdx = (weaponSortIdx + 1) % ProfilePanelTables.WEAPON_SORTS.length;
            weaponPage = 0;
            redrawBody();
        } else if (activeTab == 4) {
            teamSortIdx = (teamSortIdx + 1) % ProfilePanelTables.TEAM_SORTS.length;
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
        return count > 0 ? Math.ceil(count / ProfilePanelUi.PAGE_SIZE) : 1;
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
        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : ProfilePanelUi.PANEL_W;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : ProfilePanelUi.PANEL_H;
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

        var scale = Math.min(sw / ProfilePanelUi.PANEL_W, sh / ProfilePanelUi.PANEL_H);
        if (scale <= 0) scale = 1.0;
        modal.scaleX = scale;
        modal.scaleY = scale;
        modal.x = Math.round((sw - ProfilePanelUi.PANEL_W * scale) * 0.5);
        modal.y = Math.round((sh - ProfilePanelUi.PANEL_H * scale) * 0.5);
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
        ProfilePanelUi.clearChildren(headerLayer);
        var p = profile;

        // Back button with a double chevron.
        var back = new Sprite();
        back.x = ProfilePanelUi.MARGIN;
        back.y = 41;
        ProfilePanelUi.paintButton(back.graphics, 80, 72, ProfilePanelUi.BTN_WHITE, 6);
        var bg = back.graphics;
        bg.lineStyle(6, UiKit.INK, 1.0);
        bg.moveTo(45, 22.7);
        bg.lineTo(31.7, 36);
        bg.lineTo(45, 49.3);
        bg.moveTo(51.7, 29.3);
        bg.lineTo(45, 36);
        bg.lineTo(51.7, 42.7);
        bg.lineStyle();
        ProfilePanelUi.makeClickable(back, triggerClose);
        headerLayer.addChild(back);

        // 1v1 rank banner, then the name with its hard text shadow.
        var r1 = p.ranked1v1;
        ProfilePanelUi.placeBanner(headerLayer, ProfilePanelUi.starOf(r1.star, r1.elo), 166, 32, 52, 90);

        var displayName = (p.name != "" ? p.name : "Player #" + p.userId).toUpperCase();
        var nameTf = ProfilePanelUi.shadowLabel(headerLayer, displayName, 244, 62, 60, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, 5, 800);
        var chipX = nameTf.x + nameTf.width + 16;
        if (p.region != "") {
            chipX += ProfilePanelUi.tag(headerLayer, p.region.toUpperCase(), chipX, 47, 30, UiKit.CYAN, 16) + 10;
        }
        if (p.clan != null && p.clan.name != "") {
            ProfilePanelUi.tag(headerLayer, p.clan.name, chipX, 47, 30, UiKit.YELLOW, 16, Math.max(120.0, 1330 - chipX));
        }

        var sub = "BH ID #" + p.userId;
        if (r1.elo > 0) sub += "  ·  1v1: " + r1.elo + " ELO (Peak " + r1.peak + ")";
        ProfilePanelUi.label(headerLayer, sub, 244, 111, 18, ProfilePanelUi.TEXT, UiKit.STRONG, ProfilePanelUi.LEFT, 1000);

        // Right group: live status, then REFRESH and CLOSE with their keys.
        var right = ProfilePanelUi.MARGIN + ProfilePanelUi.CONTENT_W;
        right -= ProfilePanelUi.keyButton(headerLayer, "ESC", "CLOSE", right, 52, triggerClose) + 22;
        right -= ProfilePanelUi.keyButton(headerLayer, "R", "REFRESH", right, 52, function():Void {
            if (onRefreshCb != null) onRefreshCb();
        }) + 22;

        var err = p.anyError();
        var statusBg = err ? UiKit.TEAM_RED : (p.isLoading() ? UiKit.YELLOW : ProfilePanelUi.GOOD);
        var status = new Sprite();
        headerLayer.addChild(status);
        var statusW = UiKit.chip(status, p.loadingSummary().toUpperCase(), 0, 0, statusBg, 28, true, err ? UiKit.WHITE : UiKit.INK);
        status.x = Math.round(right - statusW);
        status.y = 65;
    }

    function redrawTabs():Void {
        if (tabLayer == null) return;
        ProfilePanelUi.clearChildren(tabLayer);
        var w = (ProfilePanelUi.CONTENT_W - ProfilePanelUi.TAB_GAP * (TABS.length - 1)) / TABS.length;
        for (i in 0...TABS.length) {
            var idx = i;
            ProfilePanelUi.textButton(tabLayer, (i + 1) + ". " + TABS[i], ProfilePanelUi.MARGIN + i * (w + ProfilePanelUi.TAB_GAP),
                ProfilePanelUi.TAB_Y, w, ProfilePanelUi.TAB_H, 22,
                i == activeTab ? ProfilePanelUi.BTN_ON : ProfilePanelUi.BTN_WHITE, function():Void setTab(idx));
        }
    }

    function redrawFooter():Void {
        if (footerLayer == null) return;
        ProfilePanelUi.clearChildren(footerLayer);
        var strip = UiKit.hints(footerLayer, [
            ["LB RB", "TABS"], ["D-PAD", "PAGE"], ["X", "SORT"], ["Y", "REFRESH"], ["B", "CLOSE"]
        ], 0, ProfilePanelUi.PANEL_H - ProfilePanelUi.FOOTER_BOTTOM - ProfilePanelUi.FOOTER_H, false, ProfilePanelUi.FOOTER_H);
        strip.x = Math.round((ProfilePanelUi.PANEL_W - strip.width) * 0.5);
    }

    function redrawBody():Void {
        if (bodyLayer == null || profile == null) return;
        ProfilePanelUi.clearChildren(bodyLayer);

        if (profile.userId <= 0) {
            drawMessage("NO BRAWLHALLA ID", "Unable to inspect this player (missing Brawlhalla ID).");
            return;
        }
        if (profile.anyError() && profile.games <= 0 && !profile.ranked1v1.hasData) {
            drawMessage("API UNREACHABLE", "Brawlhalla API is currently unreachable or rate-limited. Press [R] to retry.");
            return;
        }

        switch (activeTab) {
            case 0: ProfilePanelOverview.buildOverviewTab(bodyLayer, profile);
            case 1: ProfilePanelOverview.buildRankedTab(bodyLayer, profile);
            case 2:
                legendPage = ProfilePanelTables.buildLegendsTab(
                    bodyLayer, profile, legendSortIdx, legendSortDesc, legendPage,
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
            case 3:
                weaponPage = ProfilePanelTables.buildWeaponsTab(
                    bodyLayer, profile, weaponSortIdx, weaponSortDesc, weaponPage,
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
            case 4:
                teamPage = ProfilePanelTables.buildTeamsTab(
                    bodyLayer, profile, teamSortIdx, teamSortDesc, teamPage,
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
            case 5: ProfilePanelOverview.buildCombatTab(bodyLayer, profile);
            default: ProfilePanelOverview.buildOverviewTab(bodyLayer, profile);
        }
    }

    function drawMessage(title:String, msg:String):Void {
        var box = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.MAIN_Y, ProfilePanelUi.CONTENT_W, ProfilePanelUi.MAIN_H);
        ProfilePanelUi.emptyState(box, ProfilePanelUi.CONTENT_W * 0.5, ProfilePanelUi.MAIN_H * 0.5, title, msg, false);
    }
}
