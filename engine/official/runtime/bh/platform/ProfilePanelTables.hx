package bh.platform;

import bh.platform.ProfilePanelUi;
import bh.platform.ProfileStats;
import flash.display.Sprite;

/**
 * Paged and sortable table tabs (Legends, Weapons, 2v2 Teams) for ProfilePanel.
 */
class ProfilePanelTables {
    public static var LEGEND_SORTS:Array<String> = ["Games", "Win %", "Level", "Time", "Ranked Elo", "KOs", "Damage"];
    public static var WEAPON_SORTS:Array<String> = ["Time", "Damage", "KOs", "DPS", "s/KO", "Games", "Win %"];
    public static var TEAM_SORTS:Array<String> = ["Rating", "Peak", "Games", "Win %"];

    // ==================== TAB 2: LEGENDS ====================

    public static function buildLegendsTab(
        bodyLayer:Sprite,
        p:ProfileData,
        sortIdx:Int,
        sortDesc:Bool,
        page:Int,
        onSortClick:Int->Void,
        onDirClick:Void->Void,
        onPrev:Void->Void,
        onNext:Void->Void
    ):Int {
        var list = p.legends.copy();
        sortLegends(list, sortIdx, sortDesc);

        var totalPages = list.length > 0 ? Math.ceil(list.length / ProfilePanelUi.PAGE_SIZE) : 1;
        if (page >= totalPages) page = 0;

        ProfilePanelUi.drawSortAndPageBar(
            bodyLayer,
            LEGEND_SORTS, sortIdx, sortDesc,
            page, totalPages, list.length + " Legends",
            onSortClick, onDirClick, onPrev, onNext
        );

        var box = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.TABLE_Y, ProfilePanelUi.CONTENT_W, ProfilePanelUi.TABLE_H);
        if (list.length == 0) {
            ProfilePanelUi.label(box, p.allDone ? "No legend statistics recorded." : "Loading legend breakdown...", ProfilePanelUi.CONTENT_W * 0.5,
                ProfilePanelUi.TABLE_H * 0.5, 20, UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
            return page;
        }

        var cols = ProfilePanelUi.gridColumns([40, -1, 110, 80, 90, 140, 110, 150, 100, 90]);
        ProfilePanelUi.headerRow(box, cols, ["#", "LEGEND", "LVL", "GAMES", "W - L", "WIN %", "TIME", "KOS / FALLS", "DAMAGE", "1V1 ELO"], 30);

        var g = box.graphics;
        var start = page * ProfilePanelUi.PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + ProfilePanelUi.PAGE_SIZE));
        for (i in start...end) {
            var leg = list[i];
            var ry = ProfilePanelUi.tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ProfilePanelUi.ROW_X, ry, ProfilePanelUi.CONTENT_W - ProfilePanelUi.ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            ProfilePanelUi.label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            ProfilePanelUi.placeLegendPortrait(box, leg, cols[1], cy - 22, 44);
            var nameW = ProfilePanelUi.colWidth(cols, 1) - 60;
            ProfilePanelUi.label(box, leg.name.toUpperCase(), cols[1] + 60, ry + 22, 19, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, nameW);
            var wpair = (leg.weapon1 != "" ? ProfileStats.weaponDisplayName(leg.weapon1) : "")
                + (leg.weapon2 != "" ? " / " + ProfileStats.weaponDisplayName(leg.weapon2) : "");
            if (wpair != "") ProfilePanelUi.label(box, wpair, cols[1] + 60, ry + 45, 14, UiKit.CAPTION, UiKit.STRONG, ProfilePanelUi.LEFT, nameW);

            if (leg.level > 0) {
                ProfilePanelUi.label(box, Std.string(leg.level), cols[2], ry + 26, 17, UiKit.YELLOW, UiKit.HEAVY);
                UiKit.meter(g, cols[2], ry + 42, 90, 6, ProfilePanelUi.clamp01(leg.xpPercent), UiKit.YELLOW, UiKit.CELL_OFF);
            } else {
                ProfilePanelUi.label(box, ProfilePanelUi.levelText(leg), cols[2], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            }

            ProfilePanelUi.label(box, ProfilePanelUi.fmt(leg.games), cols[3], cy, 19, UiKit.WHITE, UiKit.HEAVY);
            ProfilePanelUi.label(box, leg.wins + "-" + leg.losses(), cols[4], cy, 17, ProfilePanelUi.TEXT, UiKit.STRONG,
                ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 4));

            var wr = leg.games > 0 ? leg.wins / leg.games : 0.0;
            ProfilePanelUi.label(box, ProfileStats.formatWinrate(leg.wins, leg.games), cols[5], ry + 26, 18, ProfilePanelUi.rateColor(wr), UiKit.HEAVY);
            UiKit.meter(g, cols[5], ry + 42, 120, 7, wr, ProfilePanelUi.rateColor(wr), UiKit.CELL_OFF);

            ProfilePanelUi.label(box, ProfileStats.formatDuration(leg.matchTime), cols[6], cy, 16, ProfilePanelUi.TEXT, UiKit.MEDIUM,
                ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 6));
            ProfilePanelUi.label(box, leg.kos + " / " + leg.falls + " (" + ProfilePanelUi.round1(leg.kd()) + ")", cols[7], cy, 16, UiKit.CYAN, UiKit.STRONG,
                ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 7));
            ProfilePanelUi.label(box, ProfilePanelUi.fmt(leg.damageDealt), cols[8], cy, 18, UiKit.WHITE, UiKit.HEAVY);
            ProfilePanelUi.label(box, leg.rankedElo > 0 ? Std.string(leg.rankedElo) : "-", cols[9], cy, 19,
                leg.rankedElo > 0 ? UiKit.YELLOW : UiKit.CAPTION, UiKit.HEAVY);
        }
        return page;
    }

    static function sortLegends(list:Array<LegendStat>, sortIdx:Int, sortDesc:Bool):Void {
        var dir = sortDesc ? 1 : -1;
        list.sort(function(a:LegendStat, b:LegendStat):Int {
            var diff:Float = switch (sortIdx) {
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

    public static function buildWeaponsTab(
        bodyLayer:Sprite,
        p:ProfileData,
        sortIdx:Int,
        sortDesc:Bool,
        page:Int,
        onSortClick:Int->Void,
        onDirClick:Void->Void,
        onPrev:Void->Void,
        onNext:Void->Void
    ):Int {
        var list = p.weapons.copy();
        sortWeapons(list, sortIdx, sortDesc);

        var totalPages = list.length > 0 ? Math.ceil(list.length / ProfilePanelUi.PAGE_SIZE) : 1;
        if (page >= totalPages) page = 0;

        ProfilePanelUi.drawSortAndPageBar(
            bodyLayer,
            WEAPON_SORTS, sortIdx, sortDesc,
            page, totalPages, list.length + " Weapons",
            onSortClick, onDirClick, onPrev, onNext
        );

        var box = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.TABLE_Y, ProfilePanelUi.CONTENT_W, ProfilePanelUi.TABLE_H);
        if (list.length == 0) {
            ProfilePanelUi.label(box, p.allDone ? "No weapon statistics recorded." : "Loading weapon breakdown...", ProfilePanelUi.CONTENT_W * 0.5,
                ProfilePanelUi.TABLE_H * 0.5, 20, UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
            return page;
        }

        var maxTime = 1.0;
        for (wp in p.weapons) if (wp.timeHeld > maxTime) maxTime = wp.timeHeld;

        var cols = ProfilePanelUi.gridColumns([40, -1, 100, 190, 110, 80, 80, 110, 90, 100]);
        ProfilePanelUi.headerRow(box, cols, ["#", "WEAPON", "LEGENDS", "TIME HELD", "DAMAGE", "DPS", "KOS", "TIME / KO", "GAMES", "WIN %"], 30);

        var g = box.graphics;
        var start = page * ProfilePanelUi.PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + ProfilePanelUi.PAGE_SIZE));
        for (i in start...end) {
            var wp = list[i];
            var ry = ProfilePanelUi.tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ProfilePanelUi.ROW_X, ry, ProfilePanelUi.CONTENT_W - ProfilePanelUi.ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            ProfilePanelUi.label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            ProfilePanelUi.placeWeaponBadge(box, wp, cols[1], cy - 23, 46);
            ProfilePanelUi.label(box, wp.displayName.toUpperCase(), cols[1] + 62, cy, 19, wp.isSpecial ? UiKit.YELLOW : UiKit.WHITE,
                UiKit.HEAVY, ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 1) - 62);

            ProfilePanelUi.label(box, wp.isSpecial ? "All" : Std.string(wp.legendCount), cols[2], cy, 17, UiKit.SOFT, UiKit.MEDIUM);

            if (wp.timeHeld > 0) {
                ProfilePanelUi.label(box, ProfileStats.formatDuration(wp.timeHeld), cols[3], ry + 26, 18, UiKit.CYAN, UiKit.HEAVY);
                UiKit.meter(g, cols[3], ry + 42, 150, 7, wp.timeHeld / maxTime, UiKit.CYAN, UiKit.CELL_OFF);
            } else {
                ProfilePanelUi.label(box, "-", cols[3], cy, 18, UiKit.CAPTION, UiKit.HEAVY);
            }

            ProfilePanelUi.label(box, ProfilePanelUi.fmt(wp.damage), cols[4], cy, 19, UiKit.WHITE, UiKit.HEAVY);
            ProfilePanelUi.label(box, wp.dps() > 0 ? Std.string(ProfilePanelUi.round1(wp.dps())) : "-", cols[5], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            ProfilePanelUi.label(box, ProfilePanelUi.fmt(wp.kos), cols[6], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            ProfilePanelUi.label(box, wp.secPerKo() > 0 ? (ProfilePanelUi.round1(wp.secPerKo()) + "s") : "-", cols[7], cy, 16, ProfilePanelUi.TEXT, UiKit.MEDIUM);
            ProfilePanelUi.label(box, ProfilePanelUi.fmt(wp.games), cols[8], cy, 17, UiKit.WHITE, UiKit.HEAVY);

            var wr = wp.games > 0 ? wp.wins / wp.games : 0.0;
            ProfilePanelUi.label(box, ProfileStats.formatWinrate(wp.wins, wp.games), cols[9], cy, 18, ProfilePanelUi.rateColor(wr), UiKit.HEAVY);
        }
        return page;
    }

    static function sortWeapons(list:Array<WeaponStat>, sortIdx:Int, sortDesc:Bool):Void {
        var dir = sortDesc ? 1 : -1;
        list.sort(function(a:WeaponStat, b:WeaponStat):Int {
            var diff:Float = switch (sortIdx) {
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

    public static function buildTeamsTab(
        bodyLayer:Sprite,
        p:ProfileData,
        sortIdx:Int,
        sortDesc:Bool,
        page:Int,
        onSortClick:Int->Void,
        onDirClick:Void->Void,
        onPrev:Void->Void,
        onNext:Void->Void
    ):Int {
        var list = p.teams.copy();
        sortTeams(list, sortIdx, sortDesc);

        var totalPages = list.length > 0 ? Math.ceil(list.length / ProfilePanelUi.PAGE_SIZE) : 1;
        if (page >= totalPages) page = 0;

        ProfilePanelUi.drawSortAndPageBar(
            bodyLayer,
            TEAM_SORTS, sortIdx, sortDesc,
            page, totalPages, list.length + " Teams",
            onSortClick, onDirClick, onPrev, onNext
        );

        var box = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.TABLE_Y, ProfilePanelUi.CONTENT_W, ProfilePanelUi.TABLE_H);
        if (list.length == 0) {
            if (p.teamsDone) {
                ProfilePanelUi.emptyState(box, ProfilePanelUi.CONTENT_W * 0.5, ProfilePanelUi.TABLE_H * 0.5,
                    "NO RANKED 2V2 TEAMS", "No ranked 2v2 teams played this season.", true);
            } else {
                ProfilePanelUi.label(box, "Loading 2v2 teams...", ProfilePanelUi.CONTENT_W * 0.5, ProfilePanelUi.TABLE_H * 0.5,
                    20, UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
            }
            return page;
        }

        var cols = ProfilePanelUi.gridColumns([40, -1, 190, 110, 100, 170, 220, 100]);
        ProfilePanelUi.headerRow(box, cols, ["#", "TEAM / PARTNER", "TIER", "ELO", "PEAK", "RECORD", "WIN %", "REGION"], 30);

        var g = box.graphics;
        var start = page * ProfilePanelUi.PAGE_SIZE;
        var end = Std.int(Math.min(list.length, start + ProfilePanelUi.PAGE_SIZE));
        for (i in start...end) {
            var t = list[i];
            var ry = ProfilePanelUi.tableRowY(i - start);
            var cy = ry + 33;
            UiKit.slant(g, ProfilePanelUi.ROW_X, ry, ProfilePanelUi.CONTENT_W - ProfilePanelUi.ROW_X * 2, 66, UiKit.WELL, 0.5, 12);

            ProfilePanelUi.label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            var tstar = ProfilePanelUi.starOf(t.star, t.rating);
            ProfilePanelUi.placeBanner(box, tstar, cols[1], ry + 6, 40, 54);
            var nameW = ProfilePanelUi.colWidth(cols, 1) - 56;
            ProfilePanelUi.label(box, (t.teamName != "" ? t.teamName : "Team #" + (i + 1)).toUpperCase(), cols[1] + 56, ry + 22, 19,
                UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, nameW);
            if (t.partnerName != "" && t.partnerName != t.teamName) {
                ProfilePanelUi.label(box, "Partner: " + t.partnerName, cols[1] + 56, ry + 45, 14, UiKit.CYAN, UiKit.STRONG, ProfilePanelUi.LEFT, nameW);
            }

            var tierStr = t.tier != "" ? t.tier.toUpperCase() : RankedStats.tierLabel(tstar);
            ProfilePanelUi.label(box, tierStr, cols[2], cy, 17, UiKit.CYAN, UiKit.HEAVY, ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 2));
            ProfilePanelUi.label(box, Std.string(t.rating), cols[3], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            ProfilePanelUi.label(box, t.peak > 0 ? Std.string(t.peak) : "-", cols[4], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            ProfilePanelUi.label(box, t.wins + "W - " + t.losses() + "L", cols[5], cy, 16, ProfilePanelUi.TEXT, UiKit.STRONG,
                ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 5));

            var wr = t.games > 0 ? t.wins / t.games : 0.0;
            ProfilePanelUi.label(box, ProfileStats.formatWinrate(t.wins, t.games), cols[6], ry + 26, 18, ProfilePanelUi.rateColor(wr), UiKit.HEAVY);
            UiKit.meter(g, cols[6], ry + 42, 150, 7, wr, ProfilePanelUi.rateColor(wr), UiKit.CELL_OFF);

            ProfilePanelUi.label(box, t.region != "" ? t.region.toUpperCase() : "-", cols[7], cy, 16, UiKit.CAPTION, UiKit.HEAVY);
        }
        return page;
    }

    static function sortTeams(list:Array<TeamEntry>, sortIdx:Int, sortDesc:Bool):Void {
        var dir = sortDesc ? 1 : -1;
        list.sort(function(a:TeamEntry, b:TeamEntry):Int {
            var diff:Float = switch (sortIdx) {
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
}
