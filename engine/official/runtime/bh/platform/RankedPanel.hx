package bh.platform;

import flash.display.Bitmap;
import flash.display.Shape;
import flash.display.Sprite;
import flash.text.TextField;

/**
 * Ranked stats beside the loading-screen legend cards: a vertical card next to each 1v1 legend card,
 * or a team plaque above each 2v2 pair. Styled with the shared UiKit theme (issue #22).
 */
class RankedPanel {
    public static inline var WIDTH:Float = 236;
    public static inline var HEIGHT:Float = 496;
    public static inline var TEAM_WIDTH:Float = 442;
    public static inline var TEAM_HEIGHT:Float = 68;

    static inline var CUT:Float = 15;
    static inline var TEAM_CUT:Float = 10;
    static inline var PLATE_X:Float = 13;
    static inline var PLATE_Y:Float = 10;
    static inline var PLATE_H:Float = 30;
    static inline var BANNER_Y:Float = 50;
    static inline var BANNER_W:Float = 84;
    static inline var BANNER_H:Float = 100;
    static inline var BAR_Y:Float = 231;
    static inline var BAR_W:Float = 174;
    static inline var BAR_H:Float = 7;
    static inline var SEGMENTS:Int = 5;
    static inline var WELL_X:Float = 10;
    static inline var WELL_Y:Float = 274;
    static inline var WELL_W:Float = 216;
    static inline var WELL_H:Float = 86;
    static inline var FOOTER_Y:Float = 368;
    static inline var LEGEND_Y:Float = 379;
    static inline var LEGEND_ICON:Float = 28;
    static inline var WEAPONS_Y:Float = 424;
    static inline var WEAPONS_H:Float = 56;
    static inline var WEAPON_ICON:Float = 16;
    static inline var TEAM_INFO_X:Float = 66;
    static inline var TEAM_RULE_X:Float = 280;

    public var box(default, null):Sprite;

    var line:RankedLine;
    var team:Bool;
    var side:Int;
    var bannerHolder:Sprite;
    var bannerTier:String = "";
    var legendIconHolder:Sprite;
    var legendPortraitKey:String = "";
    var hasLegendIcon:Bool = false;
    var bar:Shape;
    var tierChip:Shape;
    var nameText:TextField;
    var tierText:TextField;
    var winText:TextField;
    var lossText:TextField;
    var eloShadow:TextField;
    var eloText:TextField;
    var progressText:TextField;
    var legendNameText:TextField;
    var legendStatText:TextField;
    var legendAllText:TextField;
    var weaponsBg:Shape;
    var weaponIconHolders:Array<Sprite> = [];
    var weaponIconKeys:Array<String> = ["", ""];
    var hasWeaponIcon:Array<Bool> = [false, false];
    var weaponNameTexts:Array<TextField> = [];
    var weaponWrTexts:Array<TextField> = [];
    var weaponDetailTexts:Array<TextField> = [];
    var statusText:TextField;
    var values:Array<TextField> = [];

    /** `side` 0 is the left player or team (red), 1 the right one (blue). */
    public function new(line:RankedLine, side:Int = 0) {
        this.line = line;
        this.team = line.isTeam;
        this.side = side;
        box = new Sprite();
        box.mouseEnabled = false;
        box.mouseChildren = false;
        drawFrame();

        bannerHolder = new Sprite();
        box.addChild(bannerHolder);
        bar = new Shape();
        box.addChild(bar);

        var heads = ["PEAK", "WINS", "LOSSES", "WIN %", "GAMES", "RANK"];
        if (team) {
            tierChip = new Shape();
            box.addChild(tierChip);
            nameText = field(12, UiKit.WHITE, UiKit.HEAVY, 17);
            tierText = field(8.5, UiKit.CYAN, UiKit.HEAVY, 35.5);
            eloText = field(13, UiKit.WHITE, UiKit.HEAVY, 35.5);
            statusText = field(7.5, UiKit.CAPTION, UiKit.STRONG, 36);
            winText = field(8.5, UiKit.CYAN, UiKit.HEAVY, 54);
            lossText = field(8.5, UiKit.TEAM_RED, UiKit.HEAVY, 54);
            progressText = field(7.5, UiKit.CAPTION, UiKit.STRONG, 54);
            for (i in 0...heads.length) {
                var cx = teamColumn(i % 3);
                var top = i < 3;
                var head = field(7, UiKit.CAPTION, UiKit.STRONG, top ? 10 : 37);
                put(head, heads[i], cx, 48);
                UiKit.well(box.graphics, cx - 22, top ? 17 : 44, 44, 15, 3.5, 0.75);
                values.push(field(10.5, UiKit.WHITE, UiKit.HEAVY, top ? 24.5 : 51.5));
            }
        } else {
            legendIconHolder = new Sprite();
            legendIconHolder.x = 16;
            legendIconHolder.y = LEGEND_Y;
            box.addChild(legendIconHolder);

            nameText = field(14.5, UiKit.INK, UiKit.HEAVY, PLATE_Y + PLATE_H / 2);
            tierText = field(17, UiKit.WHITE, UiKit.HEAVY, 165);
            eloShadow = field(34, UiKit.SHADOW, UiKit.HEAVY, 200);
            eloShadow.alpha = 0.5;
            eloText = field(34, UiKit.WHITE, UiKit.HEAVY, 197);
            var caption = field(8.5, UiKit.CAPTION, UiKit.STRONG, 222);
            put(caption, "ELO RATING", WIDTH / 2, WIDTH - 32);
            progressText = field(8, UiKit.CAPTION, UiKit.STRONG, 248);
            winText = field(9.5, UiKit.CYAN, UiKit.HEAVY, 262);
            lossText = field(9.5, UiKit.TEAM_RED, UiKit.HEAVY, 262);

            for (i in 0...heads.length) {
                var cx = column(i % 3);
                var top = i < 3;
                var head = field(8.5, UiKit.CAPTION, UiKit.STRONG, top ? 288 : 328);
                put(head, heads[i], cx, WELL_W / 3 - 6);
                values.push(field(17, UiKit.WHITE, UiKit.HEAVY, top ? 305 : 345));
            }
            legendNameText = field(13, UiKit.WHITE, UiKit.HEAVY, LEGEND_Y + 7);
            legendStatText = field(9.5, UiKit.SOFT, UiKit.STRONG, LEGEND_Y + 21);
            legendAllText = field(8.5, UiKit.CAPTION, UiKit.STRONG, LEGEND_Y + 34);

            weaponsBg = new Shape();
            var wg = weaponsBg.graphics;
            UiKit.well(wg, WELL_X, WEAPONS_Y, WELL_W, WEAPONS_H, 6.5);
            wg.beginFill(UiKit.EDGE, 0.14);
            wg.drawRect(WELL_X + 8, WEAPONS_Y + 28, WELL_W - 16, 1);
            wg.endFill();
            box.addChild(weaponsBg);

            for (i in 0...2) {
                var rowY = WEAPONS_Y + i * 28;
                var holder = new Sprite();
                holder.x = 18;
                holder.y = rowY + 6;
                box.addChild(holder);
                weaponIconHolders.push(holder);
                weaponNameTexts.push(field(9, UiKit.WHITE, UiKit.HEAVY, rowY + 9));
                weaponWrTexts.push(field(9, UiKit.CYAN, UiKit.HEAVY, rowY + 9));
                weaponDetailTexts.push(field(8, UiKit.CAPTION, UiKit.STRONG, rowY + 21));
            }
            statusText = field(7.5, UiKit.DIM, UiKit.STRONG, 488);
        }
        refresh();
    }

    public function refresh():Void {
        var placement = line.inPlacement();
        var star = line.tierStar();
        var tierStr = placement
            ? "PLACEMENTS " + line.games + "/" + RankedStats.placementGames(team)
            : RankedStats.tierLabel(star);
        showBanner(placement ? "Unranked" : RankedStats.tierName(star));
        var top = star >= port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
        drawBar(placement ? 0 : (top ? SEGMENTS : RankedStats.notch(star)));

        var losses = line.losses();
        var cells = [
            line.peak > 0 ? Std.string(line.peak) : missing(),
            line.wins >= 0 ? Std.string(line.wins) : missing(),
            losses >= 0 ? Std.string(losses) : missing(),
            line.games > 0 && line.wins >= 0 ? Std.string(Math.round(line.wins * 1000.0 / line.games) / 10) + "%" : missing(),
            line.games >= 0 ? Std.string(line.games) : missing(),
            line.rank > 0 ? "#" + line.rank : missing()
        ];
        var elo = line.elo > 0 ? Std.string(line.elo) : "- -";

        if (team) {
            putLeft(nameText, line.name.toUpperCase(), TEAM_INFO_X, TEAM_RULE_X - TEAM_INFO_X - 10);
            putLeft(tierText, tierStr, TEAM_INFO_X + 8, 120);
            var chipW = tierText.width + 16;
            var cg = tierChip.graphics;
            cg.clear();
            UiKit.well(cg, TEAM_INFO_X, 28, chipW, 15, 3.5, 0.85);
            putLeft(eloText, elo, Math.round(TEAM_INFO_X + chipW + 8), 60);
            var caption = line.status == "loading" ? "LOADING..." : (line.status == "failed" ? "UNAVAILABLE" : "2V2 ELO");
            putLeft(statusText, caption, Math.round(eloText.x + eloText.width + 6), 70);
            var stakeEnd = showStake(TEAM_INFO_X);
            putLeft(progressText, progress(placement, top), stakeEnd, TEAM_RULE_X - stakeEnd - 8);
            for (i in 0...cells.length) put(values[i], cells[i], teamColumn(i % 3), 42);
        } else {
            put(nameText, line.name.toUpperCase(), WIDTH / 2, WIDTH - 2 * PLATE_X - 22);
            put(tierText, tierStr, WIDTH / 2, WIDTH - 24);
            put(eloShadow, elo, WIDTH / 2, WIDTH - 24);
            put(eloText, elo, WIDTH / 2, WIDTH - 24);
            put(progressText, progress(placement, top), WIDTH / 2, WIDTH - 24);
            showStake(0);
            for (i in 0...cells.length) put(values[i], cells[i], column(i % 3), WELL_W / 3 - 6);
            showLegend();
            put(statusText, line.status == "loading" ? "LOADING STATS..." : (line.status == "failed" ? "STATS UNAVAILABLE" : ""),
                WIDTH / 2, WIDTH - 24);
        }
    }

    function showLegend():Void {
        var visible = line.legendName != "";
        legendNameText.visible = visible;
        legendStatText.visible = visible;
        legendAllText.visible = visible;
        legendIconHolder.visible = visible;
        if (!visible) {
            showWeapons(false);
            return;
        }
        showLegendIcon();
        var left:Float = hasLegendIcon ? 52 : 18;
        var maxW:Float = WIDTH - left - 16;
        putLeft(legendNameText, line.legendName.toUpperCase(), left, maxW);
        putLeft(legendStatText, legendSummary(), left, maxW);
        putLeft(legendAllText, legendOverallSummary(), left, maxW);
        showWeapons(line.weapon1Key != "" || line.weapon2Key != "");
    }

    function legendSummary():String {
        if (line.legendGames == 0) return "Not played in ranked";
        if (line.legendGames > 0) {
            var losses = line.legendLosses();
            var record = line.legendWins >= 0 && losses >= 0
                ? line.legendWins + "W-" + losses + "L (" + Math.round(line.legendWins * 100.0 / line.legendGames) + "%)"
                : line.legendGames + " games";
            return line.legendElo > 0 ? line.legendElo + " ELO · " + record : record;
        }
        return line.status == "loading" ? "Loading..." : "-";
    }

    function legendOverallSummary():String {
        if (line.legendAllGames > 0) {
            return "OVERALL  " + ProfileStatsMath.formatWinrate(line.legendAllWins, line.legendAllGames)
                + " WR · " + ProfileStatsMath.formatNumber(line.legendAllGames) + "G";
        }
        if (line.legendAllGames == 0) return "OVERALL  0 GAMES";
        return line.profileStatus == "loading" ? "OVERALL  Loading..." : "OVERALL  -";
    }

    function showWeapons(visible:Bool):Void {
        weaponsBg.visible = visible;
        if (!visible) {
            for (i in 0...2) {
                weaponIconHolders[i].visible = false;
                weaponNameTexts[i].visible = false;
                weaponWrTexts[i].visible = false;
                weaponDetailTexts[i].visible = false;
            }
            return;
        }
        showWeaponRow(0, line.weapon1Key, line.weapon1Games, line.weapon1Wins, line.weapon1Dps, line.weapon1Kos, line.weapon1Time);
        showWeaponRow(1, line.weapon2Key, line.weapon2Games, line.weapon2Wins, line.weapon2Dps, line.weapon2Kos, line.weapon2Time);
    }

    function showWeaponRow(idx:Int, key:String, games:Int, wins:Int, dps:Float, kos:Int, time:Float):Void {
        var active = key != "";
        weaponIconHolders[idx].visible = active;
        weaponNameTexts[idx].visible = active;
        weaponWrTexts[idx].visible = active;
        weaponDetailTexts[idx].visible = active;
        if (!active) return;

        showWeaponIcon(idx, key);
        var left:Float = hasWeaponIcon[idx] ? 38 : 18;
        var wrText = games > 0
            ? ProfileStatsMath.formatWinrate(wins, games) + " WR"
            : (games == 0 ? "0G" : (line.profileStatus == "loading" ? "..." : "-"));
        var detail = games > 0
            ? (Math.round(dps * 10) / 10) + " DPS · " + ProfileStatsMath.formatNumber(kos) + " KO · " + ProfileStatsMath.formatDuration(time)
            : (games == 0 ? "Not played yet" : (line.profileStatus == "loading" ? "Loading weapon stats..." : "-"));

        putRight(weaponWrTexts[idx], wrText, WIDTH - 16, 66);
        putLeft(weaponNameTexts[idx], ProfileStatsMath.weaponDisplayName(key).toUpperCase(), left, WIDTH - left - 74);
        putLeft(weaponDetailTexts[idx], detail, left, WIDTH - left - 16);
    }

    function showWeaponIcon(idx:Int, key:String):Void {
        if (key == weaponIconKeys[idx]) return;
        weaponIconKeys[idx] = key;
        weaponIconHolders[idx].removeChildren();
        hasWeaponIcon[idx] = false;
        var icon = ProfileStats.weaponIcon(key);
        if (icon == null) return;
        var b = icon.getBounds(icon);
        if (b == null || b.width <= 0 || b.height <= 0) return;
        var scale = Math.min(WEAPON_ICON / b.width, WEAPON_ICON / b.height);
        icon.scaleX = scale;
        icon.scaleY = scale;
        icon.x = Math.round((WEAPON_ICON - b.width * scale) / 2 - b.x * scale);
        icon.y = Math.round((WEAPON_ICON - b.height * scale) / 2 - b.y * scale);
        weaponIconHolders[idx].addChild(icon);
        hasWeaponIcon[idx] = true;
    }

    function showLegendIcon():Void {
        if (line.legendPortrait == legendPortraitKey) return;
        legendPortraitKey = line.legendPortrait;
        legendIconHolder.removeChildren();
        hasLegendIcon = false;
        var icon = LegendIcon.art(line.legendPortrait, line.legendPortraitFile);
        if (icon == null) return;
        var b = icon.getBounds(icon);
        if (b == null || b.width <= 0 || b.height <= 0) return;
        var scale = Math.min(LEGEND_ICON / b.width, LEGEND_ICON / b.height);
        icon.scaleX = scale;
        icon.scaleY = scale;
        icon.x = Math.round((LEGEND_ICON - b.width * scale) / 2 - b.x * scale);
        icon.y = Math.round((LEGEND_ICON - b.height * scale) / 2 - b.y * scale);
        legendIconHolder.addChild(icon);
        hasLegendIcon = true;
    }

    function missing():String {
        return line.status == "loading" ? "..." : "-";
    }

    function progress(placement:Bool, top:Bool):String {
        if (placement) {
            var left = RankedStats.placementGames(team) - line.games;
            return left + (left == 1 ? " PLACEMENT MATCH LEFT" : " PLACEMENT MATCHES LEFT");
        }
        if (top || line.elo <= 0) return "";
        var next = RankedStats.nextTierElo(line.elo);
        if (next < 0) return "";
        return (next - line.elo) + " TO " + RankedStats.tierLabel(RankedStats.starFromElo(next));
    }

    /** Shows the ELO at stake; returns the x where the next item on the team row can start. */
    function showStake(x:Float):Float {
        var known = line.canPredict();
        winText.visible = known;
        lossText.visible = known;
        if (!known) return x;
        winText.text = "WIN +" + line.winDelta();
        lossText.text = "LOSS " + line.lossDelta();
        var gap = team ? 8.0 : 12.0;
        if (team) {
            winText.x = x;
            lossText.x = Math.round(x + winText.width + gap);
            return Math.round(lossText.x + lossText.width + 10);
        }
        var start = Math.round((WIDTH - (winText.width + gap + lossText.width)) / 2);
        winText.x = start;
        lossText.x = Math.round(start + winText.width + gap);
        return x;
    }

    function showBanner(tier:String):Void {
        if (tier == bannerTier) return;
        var data = RankedStats.banner(tier);
        if (data == null || data.width <= 0 || data.height <= 0) return;
        bannerTier = tier;
        bannerHolder.removeChildren();
        var image = new Bitmap(data);
        image.smoothing = true;
        var bw = team ? 46.0 : BANNER_W;
        var bh = team ? 56.0 : BANNER_H;
        var scale = Math.min(bw / data.width, bh / data.height);
        image.scaleX = scale;
        image.scaleY = scale;
        image.x = team ? Math.round(12 + (bw - data.width * scale) / 2) : Math.round((WIDTH - data.width * scale) / 2);
        image.y = team ? Math.round(6 + (bh - data.height * scale) / 2) : Math.round(BANNER_Y + (BANNER_H - data.height * scale) / 2);
        bannerHolder.addChild(image);
    }

    function drawBar(filled:Int):Void {
        var g = bar.graphics;
        g.clear();
        if (team) return;
        UiKit.segments(g, (WIDTH - BAR_W) / 2, BAR_Y, BAR_W, BAR_H, SEGMENTS, filled);
    }

    function drawFrame():Void {
        var g = box.graphics;
        var accent = side == 0 ? UiKit.TEAM_RED : UiKit.TEAM_BLUE;
        if (team) {
            UiKit.panel(g, 0, 0, TEAM_WIDTH, TEAM_HEIGHT, TEAM_CUT, 3.5);
            g.beginFill(accent, 1.0);
            g.moveTo(0, 0);
            g.lineTo(6, 0);
            g.lineTo(6, TEAM_HEIGHT - TEAM_CUT + 6);
            g.lineTo(0, TEAM_HEIGHT - TEAM_CUT);
            g.lineTo(0, 0);
            g.endFill();
            g.beginFill(UiKit.EDGE, 0.22);
            g.drawRect(TEAM_RULE_X, 9, 1.5, TEAM_HEIGHT - 18);
            g.endFill();
            return;
        }
        UiKit.panel(g, 0, 0, WIDTH, HEIGHT, CUT, 4);
        UiKit.plate(g, PLATE_X, PLATE_Y, WIDTH - 2 * PLATE_X, PLATE_H, UiKit.WHITE, 1.0, 8.5, 3);
        UiKit.well(g, WELL_X, WELL_Y, WELL_W, WELL_H, 8.5);
        g.beginFill(UiKit.EDGE, 0.2);
        g.drawRect(1, FOOTER_Y, WIDTH - 2, 1.5);
        g.endFill();
    }

    /** Empty text line whose box is vertically centred on `cy`. */
    function field(size:Float, color:Int, font:String, cy:Float):TextField {
        var t = UiKit.text(box, "Ag", 0, 0, size, color, font);
        t.y = Math.round(cy - t.height / 2);
        t.text = "";
        return t;
    }

    static function column(i:Int):Float {
        return WELL_X + WELL_W * (i * 2 + 1) / 6;
    }

    static function teamColumn(i:Int):Float {
        return TEAM_RULE_X + 6 + i * 50 + 25;
    }

    static function put(field:TextField, text:String, centerX:Float, maxWidth:Float):Void {
        if (field.text != text) {
            field.text = text;
            UiKit.fit(field, maxWidth);
        }
        field.x = Math.round(centerX - field.width / 2);
    }

    static function putLeft(field:TextField, text:String, x:Float, maxWidth:Float):Void {
        if (field.text != text) {
            field.text = text;
            UiKit.fit(field, maxWidth);
        }
        field.x = x;
    }

    static function putRight(field:TextField, text:String, rightX:Float, maxWidth:Float):Void {
        if (field.text != text) {
            field.text = text;
            UiKit.fit(field, maxWidth);
        }
        field.x = Math.round(rightX - field.width);
    }
}
