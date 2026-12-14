package bh.platform;

import bh.platform.ProfilePanelUi;
import bh.platform.ProfileStats;
import flash.display.Sprite;

/**
 * Tab renderers for Overview, Ranked, and Combat pages of ProfilePanel.
 */
class ProfilePanelOverview {
    // ==================== TAB 0: OVERVIEW ====================

    public static function buildOverviewTab(bodyLayer:Sprite, p:ProfileData):Void {
        var gap = 24.0;
        var topH = 392.0;
        // Three panels sized 1 : 1.15 : 1.
        var unit = (ProfilePanelUi.CONTENT_W - gap * 2) / 3.15;

        var x = ProfilePanelUi.MARGIN;
        var c1 = ProfilePanelUi.makePanel(bodyLayer, x, ProfilePanelUi.MAIN_Y, unit, topH, "RANKED 1V1", UiKit.YELLOW);
        ProfilePanelUi.drawRankedCardBody(c1, unit, topH, p.ranked1v1, p.rankedDone, false);
        x += unit + gap;

        var c2W = unit * 1.15;
        var c2 = ProfilePanelUi.makePanel(bodyLayer, x, ProfilePanelUi.MAIN_Y, c2W, topH, "LIFETIME CAREER", UiKit.CYAN);
        drawCareer(c2, c2W, p);
        x += c2W + gap;

        var c3 = ProfilePanelUi.makePanel(bodyLayer, x, ProfilePanelUi.MAIN_Y, unit, topH, "SEASON REWARDS & CLAN", UiKit.YELLOW);
        drawSeasonAndClan(c3, unit, p);

        var botY = ProfilePanelUi.MAIN_Y + topH + gap;
        var botH = ProfilePanelUi.MAIN_H - topH - gap;
        var halfW = (ProfilePanelUi.CONTENT_W - gap) * 0.5;
        var legBox = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, botY, halfW, botH, "MOST PLAYED LEGENDS", UiKit.CYAN);
        drawTopLegendsList(legBox, halfW, p);
        var weapBox = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + halfW + gap, botY, halfW, botH, "MOST PLAYED WEAPONS", UiKit.CYAN);
        drawTopWeaponsList(weapBox, halfW, p);
    }

    static function drawCareer(c:Sprite, w:Float, p:ProfileData):Void {
        var x = ProfilePanelUi.BODY_X;
        var iw = w - ProfilePanelUi.BODY_X * 2;
        if (!p.allDone && p.games <= 0) {
            ProfilePanelUi.label(c, "Loading career statistics...", x, 90, 17, UiKit.CAPTION, UiKit.MEDIUM);
            return;
        }
        ProfilePanelUi.label(c, "ACCOUNT LEVEL " + (p.level > 0 ? Std.string(p.level) : "-"), x, 84, 17, UiKit.WHITE, UiKit.HEAVY);
        var xpPct = ProfilePanelUi.clamp01(p.xpPercent);
        ProfilePanelUi.label(c, Math.round(xpPct * 100) + "% to next", x + iw, 84, 14, UiKit.CAPTION, UiKit.MEDIUM, ProfilePanelUi.RIGHT);
        UiKit.meter(c.graphics, x, 101, iw, 10, xpPct, UiKit.CYAN, UiKit.CELL_OFF);

        var wrPct = p.games > 0 ? p.wins / p.games : 0.0;
        var wrCol = ProfilePanelUi.rateColor(wrPct);
        ProfilePanelUi.statRow(c, x, 135, iw, 30, "Matches played", ProfilePanelUi.fmt(p.games), UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, 165, iw, 30, "Wins / Losses",
            ProfilePanelUi.fmt(p.wins) + "W - " + ProfilePanelUi.fmt(p.losses()) + "L (" + ProfileStats.formatWinrate(p.wins, p.games) + ")", wrCol);
        UiKit.meter(c.graphics, x, 184, iw, 8, wrPct, wrCol, UiKit.CELL_OFF);

        var avgGame = p.games > 0 && p.matchTime > 0 ? p.matchTime / p.games : 0.0;
        var dmgRatio = p.damageTaken > 0 ? ProfilePanelUi.round2(p.damageDealt / p.damageTaken) : 0.0;
        var y = 211.0;
        ProfilePanelUi.statRow(c, x, y, iw, 30, "Total match time", ProfileStats.formatDuration(p.matchTime), UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, y + 30, iw, 30, "Avg match length", ProfileStats.formatDuration(avgGame), UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, y + 60, iw, 30, "KOs / Falls (K/D)",
            ProfilePanelUi.fmt(p.kos) + " / " + ProfilePanelUi.fmt(p.falls) + " (" + ProfilePanelUi.round2(p.kd()) + ")", UiKit.CYAN);
        ProfilePanelUi.statRow(c, x, y + 90, iw, 30, "Damage dealt", ProfilePanelUi.fmt(p.damageDealt), UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, y + 120, iw, 30, "Damage taken", ProfilePanelUi.fmt(p.damageTaken), UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, y + 150, iw, 30, "Damage ratio", dmgRatio > 0 ? Std.string(dmgRatio) + "x" : "-",
            dmgRatio >= 1.0 ? ProfilePanelUi.GOOD : ProfilePanelUi.BAD);
    }

    static function drawSeasonAndClan(c:Sprite, w:Float, p:ProfileData):Void {
        var x = ProfilePanelUi.BODY_X;
        var iw = w - ProfilePanelUi.BODY_X * 2;
        var glory = ProfileStats.estimateGlory(p);
        ProfilePanelUi.label(c, "ESTIMATED GLORY", x, 80, 14, UiKit.CAPTION, UiKit.STRONG);
        if (glory.eligible) {
            ProfilePanelUi.shadowLabel(c, ProfilePanelUi.fmt(glory.total), x, 138, 60, UiKit.YELLOW, UiKit.HEAVY, ProfilePanelUi.LEFT, 4);
            ProfilePanelUi.label(c, "Rating: " + ProfilePanelUi.fmt(glory.fromRating) + "  +  Wins (" + glory.wins + "): " + ProfilePanelUi.fmt(glory.fromWins),
                x, 177, 15, ProfilePanelUi.TEXT, UiKit.MEDIUM, ProfilePanelUi.LEFT, iw);
        } else {
            ProfilePanelUi.label(c, "NOT ELIGIBLE", x, 134, 40, UiKit.CAPTION, UiKit.HEAVY);
            ProfilePanelUi.label(c, "Requires 10 ranked games this season", x, 177, 15, UiKit.CAPTION, UiKit.MEDIUM, ProfilePanelUi.LEFT, iw);
        }

        var resetElo = ProfileStats.softResetElo(p.ranked1v1.elo);
        ProfilePanelUi.statRow(c, x, 217, iw, 32, "Best season peak", glory.peak > 0 ? Std.string(glory.peak) : "-", UiKit.WHITE);
        ProfilePanelUi.statRow(c, x, 249, iw, 32, "1v1 soft reset", resetElo > 0 ? resetElo + " ELO" : "-", UiKit.CYAN);

        ProfilePanelUi.label(c, "GUILD / CLAN", x, 298, 18, UiKit.CYAN, UiKit.HEAVY);
        if (p.clan != null && p.clan.name != "") {
            var xpTf = ProfilePanelUi.label(c, ProfilePanelUi.fmt(p.clan.xp) + " XP", x + iw, 328, 18, UiKit.YELLOW, UiKit.HEAVY, ProfilePanelUi.RIGHT);
            ProfilePanelUi.label(c, p.clan.name, x, 328, 19, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, xpTf.x - x - 12);
            var detail = p.clan.memberRank != "" ? p.clan.memberRank : "";
            if (p.clan.memberXp > 0) {
                detail += (detail != "" ? "  ·  " : "") + ProfilePanelUi.fmt(p.clan.memberXp) + " XP contributed";
            } else if (p.clan.memberCount > 0) {
                detail += (detail != "" ? "  ·  " : "") + p.clan.memberCount + " members";
            }
            if (detail != "") ProfilePanelUi.label(c, detail, x, 357, 15, UiKit.CAPTION, UiKit.MEDIUM, ProfilePanelUi.LEFT, iw);
        } else {
            ProfilePanelUi.label(c, p.guildDone ? "No clan / guild" : "Checking clan...", x, 328, 17, UiKit.SOFT, UiKit.MEDIUM);
        }
    }

    static function drawTopLegendsList(box:Sprite, w:Float, p:ProfileData):Void {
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

            ProfilePanelUi.placeLegendPortrait(box, leg, cellX, ry + 9, 40);
            ProfilePanelUi.label(box, leg.name.toUpperCase(), nameX, ry + 19, 18, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, 250);
            ProfilePanelUi.label(box, "Lvl " + ProfilePanelUi.levelText(leg), nameX, ry + 40, 13, UiKit.CAPTION, UiKit.MEDIUM);

            var wrPct = leg.games > 0 ? leg.wins / leg.games : 0.0;
            var wrCol = ProfilePanelUi.rateColor(wrPct);
            ProfilePanelUi.label(box, leg.games + "G  ·  " + leg.wins + "W (" + ProfileStats.formatWinrate(leg.wins, leg.games) + ")",
                midX, ry + 21, 15, wrCol, UiKit.STRONG, ProfilePanelUi.LEFT, midW);
            UiKit.meter(g, midX, ry + 37, midW, 7, wrPct, wrCol, UiKit.CELL_OFF);

            var eloStr = leg.rankedElo > 0 ? (leg.rankedElo + " ELO") : ProfileStats.formatDuration(leg.matchTime);
            ProfilePanelUi.label(box, eloStr, rightEdge, ry + 29, 18, leg.rankedElo > 0 ? UiKit.YELLOW : UiKit.CAPTION, UiKit.HEAVY, ProfilePanelUi.RIGHT, 130);
            shown++;
        }
        if (shown == 0) {
            ProfilePanelUi.label(box, p.allDone ? "No legend match data available." : "Loading legends...", w * 0.5, 190, 18,
                UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
        }
    }

    static function drawTopWeaponsList(box:Sprite, w:Float, p:ProfileData):Void {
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

            ProfilePanelUi.placeWeaponBadge(box, wp, cellX, ry + 8, 42);
            ProfilePanelUi.label(box, wp.displayName.toUpperCase(), nameX, ry + 19, 18, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.LEFT, 210);
            ProfilePanelUi.label(box, ProfileStats.formatDuration(wp.timeHeld), nameX, ry + 40, 14, UiKit.CYAN, UiKit.STRONG);

            ProfilePanelUi.label(box, ProfilePanelUi.fmt(wp.kos) + " KOs  ·  " + ProfilePanelUi.round1(wp.dps()) + " DPS",
                midX, ry + 21, 15, ProfilePanelUi.TEXT, UiKit.STRONG, ProfilePanelUi.LEFT, midW);
            UiKit.meter(g, midX, ry + 37, midW, 7, maxTime > 0 ? wp.timeHeld / maxTime : 0.0, UiKit.CYAN, UiKit.CELL_OFF);

            ProfilePanelUi.label(box, ProfilePanelUi.fmt(wp.damage) + " DMG", rightEdge, ry + 29, 18, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.RIGHT, 150);
            shown++;
        }
        if (shown == 0) {
            ProfilePanelUi.label(box, p.allDone ? "No weapon data available." : "Loading weapons...", w * 0.5, 190, 18,
                UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
        }
    }

    // ==================== TAB 1: RANKED ====================

    public static function buildRankedTab(bodyLayer:Sprite, p:ProfileData):Void {
        var gap = 22.0;
        var topH = 340.0;
        var cardW = (ProfilePanelUi.CONTENT_W - gap * 3) / 4;

        // 1. Ranked 1v1
        var c1 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.MAIN_Y, cardW, topH, "RANKED 1V1", UiKit.YELLOW);
        ProfilePanelUi.drawRankedCardBody(c1, cardW, topH, p.ranked1v1, p.rankedDone, true);

        // 2. Best 2v2 team
        var c2 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + (cardW + gap), ProfilePanelUi.MAIN_Y, cardW, topH, "BEST 2V2 TEAM", UiKit.YELLOW);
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
            ProfilePanelUi.drawRankedCardBody(c2, cardW, topH, summary, true, true, mate.toUpperCase());
        } else {
            ProfilePanelUi.label(c2, p.teamsDone ? "No 2v2 teams found" : "Loading 2v2 teams...", cardW * 0.5, (ProfilePanelUi.HEAD_H + topH) * 0.5, 18,
                UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
        }

        // 3. Ranked 3v3
        var c3 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + (cardW + gap) * 2, ProfilePanelUi.MAIN_Y, cardW, topH, "RANKED 3V3", UiKit.CYAN);
        ProfilePanelUi.drawRankedCardBody(c3, cardW, topH, p.ranked3v3, p.r3v3Done, true);

        // 4. Glory & reset
        var c4 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + (cardW + gap) * 3, ProfilePanelUi.MAIN_Y, cardW, topH, "GLORY & RESET", UiKit.YELLOW);
        var gx = ProfilePanelUi.BODY_X;
        var giw = cardW - ProfilePanelUi.BODY_X * 2;
        var glory = ProfileStats.estimateGlory(p);
        if (glory.eligible) {
            ProfilePanelUi.shadowLabel(c4, ProfilePanelUi.fmt(glory.total), cardW * 0.5, 120, 60, UiKit.YELLOW, UiKit.HEAVY, ProfilePanelUi.CENTER, 4);
            ProfilePanelUi.label(c4, "PROJECTED GLORY", cardW * 0.5, 152, 14, UiKit.CAPTION, UiKit.STRONG, ProfilePanelUi.CENTER);
            ProfilePanelUi.statRow(c4, gx, 189, giw, 29, "Peak bonus", ProfilePanelUi.fmt(glory.fromRating), UiKit.WHITE);
            ProfilePanelUi.statRow(c4, gx, 218, giw, 29, "Wins bonus", ProfilePanelUi.fmt(glory.fromWins), UiKit.WHITE);
            ProfilePanelUi.statRow(c4, gx, 247, giw, 29, "Best peak", Std.string(glory.peak), UiKit.YELLOW);
            ProfilePanelUi.statRow(c4, gx, 276, giw, 29, "Season wins", Std.string(glory.wins), ProfilePanelUi.GOOD);
        } else {
            ProfilePanelUi.label(c4, "NOT ELIGIBLE", cardW * 0.5, 120, 36, UiKit.CAPTION, UiKit.HEAVY, ProfilePanelUi.CENTER);
            ProfilePanelUi.label(c4, "Need 10 ranked games for Glory", cardW * 0.5, 152, 14, UiKit.CAPTION, UiKit.STRONG, ProfilePanelUi.CENTER, giw);
        }
        var reset1v1 = ProfileStats.softResetElo(p.ranked1v1.elo);
        ProfilePanelUi.statRow(c4, gx, 305, giw, 29, "1v1 soft reset", reset1v1 > 0 ? Std.string(reset1v1) : "-", UiKit.YELLOW);

        // Bottom: top ranked legends table
        var botY = ProfilePanelUi.MAIN_Y + topH + 24;
        var botH = ProfilePanelUi.MAIN_H - topH - 24;
        var box = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, botY, ProfilePanelUi.CONTENT_W, botH, "TOP RANKED LEGENDS (1V1)", UiKit.YELLOW);

        var rankedLegs = [for (l in p.legends) if (l.rankedElo > 0 || l.rankedGames > 0) l];
        rankedLegs.sort(function(a:LegendStat, b:LegendStat):Int {
            if (a.rankedElo != b.rankedElo) return b.rankedElo - a.rankedElo;
            return b.rankedPeak - a.rankedPeak;
        });

        if (rankedLegs.length == 0) {
            ProfilePanelUi.label(box, p.rankedDone ? "No ranked legend records this season." : "Loading ranked legend records...",
                ProfilePanelUi.CONTENT_W * 0.5, (ProfilePanelUi.HEAD_H + botH) * 0.5, 18, UiKit.SOFT, UiKit.STRONG, ProfilePanelUi.CENTER);
            return;
        }

        var cols = ProfilePanelUi.gridColumns([40, -1, 190, 100, 100, 200, 300]);
        ProfilePanelUi.headerRow(box, cols, ["#", "LEGEND", "TIER", "ELO", "PEAK", "RECORD", "WIN RATE"], 84);

        var g = box.graphics;
        for (i in 0...Std.int(Math.min(5, rankedLegs.length))) {
            var leg = rankedLegs[i];
            var ry = 109.0 + i * 55.0;
            var cy = ry + 24;
            UiKit.slant(g, ProfilePanelUi.ROW_X, ry, ProfilePanelUi.CONTENT_W - ProfilePanelUi.ROW_X * 2, 48, UiKit.WELL, 0.5, 12);

            ProfilePanelUi.label(box, Std.string(i + 1), cols[0], cy, 17, UiKit.CAPTION, UiKit.HEAVY);
            ProfilePanelUi.placeLegendPortrait(box, leg, cols[1], cy - 19, 38);
            ProfilePanelUi.label(box, leg.name.toUpperCase(), cols[1] + 54, cy, 18, UiKit.WHITE, UiKit.HEAVY,
                ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 1) - 54);

            var lstar = ProfilePanelUi.starOf(leg.rankedStar, leg.rankedElo);
            var tierTxt = leg.rankedTier != "" ? leg.rankedTier.toUpperCase() : RankedStats.tierLabel(lstar);
            ProfilePanelUi.label(box, tierTxt, cols[2], cy, 17, UiKit.CYAN, UiKit.HEAVY, ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 2));
            ProfilePanelUi.label(box, Std.string(leg.rankedElo), cols[3], cy, 19, UiKit.YELLOW, UiKit.HEAVY);
            ProfilePanelUi.label(box, leg.rankedPeak > 0 ? Std.string(leg.rankedPeak) : "-", cols[4], cy, 17, UiKit.SOFT, UiKit.HEAVY);
            ProfilePanelUi.label(box, leg.rankedWins + "W - " + leg.rankedLosses() + "L (" + leg.rankedGames + ")", cols[5], cy, 16, ProfilePanelUi.TEXT,
                UiKit.STRONG, ProfilePanelUi.LEFT, ProfilePanelUi.colWidth(cols, 5));

            var wrPct = leg.rankedGames > 0 ? leg.rankedWins / leg.rankedGames : 0.0;
            var wrCol = ProfilePanelUi.rateColor(wrPct);
            ProfilePanelUi.label(box, ProfileStats.formatWinrate(leg.rankedWins, leg.rankedGames), cols[6], cy, 17, wrCol, UiKit.HEAVY);
            UiKit.meter(g, cols[6] + 68, cy - 4, 200, 8, wrPct, wrCol, UiKit.CELL_OFF);
        }
    }

    // ==================== TAB 5: COMBAT ====================

    public static function buildCombatTab(bodyLayer:Sprite, p:ProfileData):Void {
        var gap = 24.0;
        var halfW = (ProfilePanelUi.CONTENT_W - gap) * 0.5;
        var topH = 440.0;
        var x = ProfilePanelUi.BODY_X;
        var iw = halfW - ProfilePanelUi.BODY_X * 2;

        // Top left: combat efficiency
        var c1 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN, ProfilePanelUi.MAIN_Y, halfW, topH, "COMBAT EFFICIENCY", UiKit.CYAN);
        var avgDmgGame = p.games > 0 ? p.damageDealt / p.games : 0.0;
        var avgDmgKo = p.kos > 0 ? p.damageDealt / p.kos : 0.0;
        var avgLen = p.games > 0 ? p.matchTime / p.games : 0.0;
        var y = 92.0;
        ProfilePanelUi.statRow(c1, x, y, iw, 37, "Total KOs", ProfilePanelUi.fmt(p.kos), UiKit.CYAN);
        ProfilePanelUi.statRow(c1, x, y + 37, iw, 37, "Total falls", ProfilePanelUi.fmt(p.falls), ProfilePanelUi.BAD);
        ProfilePanelUi.statRow(c1, x, y + 74, iw, 37, "Suicides / Team KOs", ProfilePanelUi.fmt(p.suicides) + " / " + ProfilePanelUi.fmt(p.teamKos), UiKit.YELLOW);
        ProfilePanelUi.statRow(c1, x, y + 111, iw, 37, "K/D ratio", Std.string(ProfilePanelUi.round2(p.kd())), UiKit.CYAN);
        ProfilePanelUi.statRow(c1, x, y + 148, iw, 37, "Avg damage / game", ProfilePanelUi.fmt(Math.round(avgDmgGame)), UiKit.WHITE);
        ProfilePanelUi.statRow(c1, x, y + 185, iw, 37, "Avg damage / KO", ProfilePanelUi.fmt(Math.round(avgDmgKo)), UiKit.WHITE);
        ProfilePanelUi.statRow(c1, x, y + 222, iw, 37, "Avg match duration", ProfileStats.formatDuration(avgLen), UiKit.WHITE);

        var totalExchange = p.damageDealt + p.damageTaken;
        var dealtFrac = totalExchange > 0 ? p.damageDealt / totalExchange : 0.5;
        ProfilePanelUi.label(c1, "Damage dealt " + ProfilePanelUi.fmt(p.damageDealt), x, 364, 15, ProfilePanelUi.GOOD, UiKit.STRONG);
        ProfilePanelUi.label(c1, "Taken " + ProfilePanelUi.fmt(p.damageTaken), x + iw, 364, 15, ProfilePanelUi.BAD, UiKit.STRONG, ProfilePanelUi.RIGHT);
        ProfilePanelUi.drawSplitBar(c1, x, 383, iw, 14, dealtFrac, ProfilePanelUi.GOOD, ProfilePanelUi.BAD);

        // Top right: damage & KO sources
        var c2 = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + halfW + gap, ProfilePanelUi.MAIN_Y, halfW, topH, "DAMAGE & KO SOURCES", UiKit.YELLOW);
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
            {label: "THROWN ITEMS", dmg: tDmg, kos: p.koThrown, col: ProfilePanelUi.GOOD},
            {label: "GADGETS", dmg: gDmg, kos: gKos, col: ProfilePanelUi.GOOD}
        ];
        var g2 = c2.graphics;
        for (i in 0...rows.length) {
            var r = rows[i];
            var top = 72.0 + i * 73.0;
            var pct = Math.round((r.dmg / sumSrc) * 1000.0) / 10.0;
            ProfilePanelUi.label(c2, r.label, x, top + 15, 22, UiKit.WHITE, UiKit.HEAVY);
            // "163,229 DMG (94%) · 858 KOs", right-aligned, built from the right.
            var kosTf = ProfilePanelUi.label(c2, ProfilePanelUi.fmt(r.kos) + " KOs", x + iw, top + 17, 16, UiKit.YELLOW, UiKit.STRONG, ProfilePanelUi.RIGHT);
            var dotTf = ProfilePanelUi.label(c2, " · ", kosTf.x, top + 17, 16, UiKit.CAPTION, UiKit.STRONG, ProfilePanelUi.RIGHT);
            ProfilePanelUi.label(c2, ProfilePanelUi.fmt(r.dmg) + " DMG (" + pct + "%)", dotTf.x, top + 17, 16, r.col, UiKit.STRONG, ProfilePanelUi.RIGHT);
            UiKit.meter(g2, x, top + 36, iw, 12, r.dmg / sumSrc, r.col, UiKit.CELL_OFF);
            g2.beginFill(UiKit.EDGE, 0.12);
            g2.drawRect(x, top + 62, iw, 1);
            g2.endFill();
        }

        // Bottom row: five gadget panels
        var botY = ProfilePanelUi.MAIN_Y + topH + gap;
        var botH = ProfilePanelUi.MAIN_H - topH - gap;
        var gW = (ProfilePanelUi.CONTENT_W - gap * 4.0) / 5.0;
        var gadgets = [
            {name: "BOUNCY BOMB", kos: p.koBomb, dmg: p.dmgBomb, col: ProfilePanelUi.BAD},
            {name: "PRESSURE MINE", kos: p.koMine, dmg: p.dmgMine, col: UiKit.YELLOW},
            {name: "SPIKE BALL", kos: p.koSpikeball, dmg: p.dmgSpikeball, col: UiKit.CYAN},
            {name: "SNOWBALL", kos: p.koSnowball, dmg: p.dmgSnowball, col: ProfilePanelUi.SNOW},
            {name: "SIDEKICK", kos: p.koSidekick, dmg: p.dmgSidekick, col: UiKit.YELLOW}
        ];
        for (i in 0...gadgets.length) {
            var gd = gadgets[i];
            var gc = ProfilePanelUi.makePanel(bodyLayer, ProfilePanelUi.MARGIN + i * (gW + gap), botY, gW, botH, gd.name, gd.col);
            ProfilePanelUi.shadowLabel(gc, ProfilePanelUi.fmt(gd.kos), gW * 0.5, 109, 52, UiKit.WHITE, UiKit.HEAVY, ProfilePanelUi.CENTER, 4);
            ProfilePanelUi.label(gc, "GADGET KOS", gW * 0.5, 145, 13, UiKit.CAPTION, UiKit.STRONG, ProfilePanelUi.CENTER);
            ProfilePanelUi.statRow(gc, x, 187, gW - ProfilePanelUi.BODY_X * 2, 33, "Damage", ProfilePanelUi.fmt(gd.dmg), gd.col);
            var dpk = gd.kos > 0 ? Math.round(gd.dmg / gd.kos) : 0;
            ProfilePanelUi.statRow(gc, x, 220, gW - ProfilePanelUi.BODY_X * 2, 33, "Dmg / KO", dpk > 0 ? ProfilePanelUi.fmt(dpk) : "-", UiKit.WHITE);
        }
    }
}
