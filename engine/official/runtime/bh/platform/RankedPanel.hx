package bh.platform;

import flash.display.Bitmap;
import flash.display.Shape;
import flash.display.Sprite;
import flash.text.TextField;

/** Ranked stats panel: vertical card beside 1v1 legend cards, or compact horizontal bar above 2v2 team cards. */
class RankedPanel {
    public static inline var WIDTH:Float = 236;
    public static inline var HEIGHT:Float = 402;
    public static inline var TEAM_WIDTH:Float = 442;
    public static inline var TEAM_HEIGHT:Float = 68;

    static inline var HEADER_H:Float = 34;
    static inline var RADIUS:Float = 8;
    static inline var TEXT_W:Float = 216;
    static inline var BANNER_Y:Float = 42;
    static inline var BANNER_W:Float = 84;
    static inline var BANNER_H:Float = 104;
    static inline var BAR_Y:Float = 236;
    static inline var BAR_H:Float = 7;
    static inline var BAR_SIDE:Float = 20;
    static inline var BAR_GAP:Float = 3;
    static inline var SEGMENTS:Int = 5;
    static inline var CELL_W:Float = 74;
    static inline var LEGEND_Y:Float = 350;
    static inline var LEGEND_ICON:Float = 28;

    static inline var BG:Int = 0x0C1A2D;
    static inline var HEADER_BG:Int = 0x07111F;
    static inline var EDGE:Int = 0x26466B;
    static inline var HEADER_RULE:Int = 0x2F5E8A;
    static inline var RULE:Int = 0x22384F;
    static inline var CAPTION:Int = 0xA7B6C8;
    static inline var WIN:Int = 0x5BD66E;
    static inline var LOSS:Int = 0xFF5D6E;
    static inline var BAR_OFF:Int = 0x1C2F45;

    public var box(default, null):Sprite;

    var line:RankedLine;
    var team:Bool;
    var bannerHolder:Sprite;
    var bannerTier:String = "";
    var legendIconHolder:Sprite;
    var legendPortraitKey:String = "";
    var hasLegendIcon:Bool = false;
    var bar:Shape;
    var nameText:TextField;
    var tierText:TextField;
    var winText:TextField;
    var lossText:TextField;
    var eloText:TextField;
    var progressText:TextField;
    var legendNameText:TextField;
    var legendStatText:TextField;
    var statusText:TextField;
    var values:Array<TextField> = [];

    public function new(line:RankedLine) {
        this.line = line;
        this.team = line.isTeam;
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
            nameText = UiKit.text(box, "", 60, 6, 11, UiKit.WHITE, UiKit.BOLD);
            tierText = UiKit.text(box, "", 60, 22, 9.5, UiKit.TEAL, UiKit.BOLD);
            winText = UiKit.text(box, "", 60, 36, 9.5, WIN, UiKit.BOLD);
            lossText = UiKit.text(box, "", 60, 36, 9.5, LOSS, UiKit.BOLD);
            eloText = UiKit.text(box, "", 236, 7, 24, UiKit.WHITE, UiKit.BOLD, 0, true);
            statusText = UiKit.text(box, "", 236, 38, 8, CAPTION, UiKit.BOLD, 0, true);
            progressText = UiKit.text(box, "", 236, 50, 8, CAPTION, UiKit.BOLD, 0, true);
            for (i in 0...heads.length) {
                var cx = teamColumn(i % 3);
                var rowY:Float = i < 3 ? 7 : 37;
                var head = UiKit.text(box, "", 0, rowY, 7.5, CAPTION, UiKit.BOLD);
                put(head, heads[i], cx, 48);
                values.push(UiKit.text(box, "", 0, rowY + 10, 11.5, UiKit.WHITE, UiKit.BOLD));
            }
        } else {
            legendIconHolder = new Sprite();
            legendIconHolder.x = 16;
            legendIconHolder.y = LEGEND_Y;
            box.addChild(legendIconHolder);

            nameText = centered(8, 14, UiKit.WHITE);
            tierText = centered(150, 13.5, UiKit.WHITE);
            winText = UiKit.text(box, "", 0, 168, 11, WIN, UiKit.BOLD);
            lossText = UiKit.text(box, "", 0, 168, 11, LOSS, UiKit.BOLD);
            eloText = centered(182, 30, UiKit.WHITE);
            var caption = centered(221, 9, CAPTION);
            put(caption, "ELO RATING", WIDTH / 2, TEXT_W);
            progressText = centered(247, 9, CAPTION);

            for (i in 0...heads.length) {
                var cx = column(i % 3);
                var rowY:Float = i < 3 ? 274 : 308;
                var head = UiKit.text(box, "", 0, rowY, 8.5, CAPTION, UiKit.BOLD);
                put(head, heads[i], cx, CELL_W);
                values.push(UiKit.text(box, "", 0, rowY + 11, 13, UiKit.WHITE, UiKit.BOLD));
            }
            legendNameText = UiKit.text(box, "", 16, LEGEND_Y - 1, 11, UiKit.WHITE, UiKit.BOLD);
            legendStatText = UiKit.text(box, "", 16, LEGEND_Y + 14, 9, CAPTION, UiKit.BOLD);
            statusText = centered(384, 8.5, UiKit.GREY);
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
        showStake();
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

        if (team) {
            putLeft(nameText, line.name.toUpperCase(), 60, 132);
            putLeft(tierText, tierStr, 60, 132);
            put(eloText, line.elo > 0 ? Std.string(line.elo) : "- -", 236, 80);
            put(statusText, line.status == "loading" ? "LOADING..." : (line.status == "failed" ? "UNAVAILABLE" : "TEAM ELO"), 236, 80);
            put(progressText, progress(placement, top), 236, 80);
            for (i in 0...cells.length) put(values[i], cells[i], teamColumn(i % 3), 48);
        } else {
            put(nameText, line.name.toUpperCase(), WIDTH / 2, TEXT_W);
            put(tierText, tierStr, WIDTH / 2, TEXT_W);
            put(eloText, line.elo > 0 ? Std.string(line.elo) : "- -", WIDTH / 2, TEXT_W);
            put(progressText, progress(placement, top), WIDTH / 2, TEXT_W);
            for (i in 0...cells.length) put(values[i], cells[i], column(i % 3), CELL_W);
            showLegend();
            put(statusText, line.status == "loading" ? "LOADING STATS..." : (line.status == "failed" ? "STATS UNAVAILABLE" : ""),
                WIDTH / 2, TEXT_W);
        }
    }

    function showLegend():Void {
        var visible = line.legendName != "";
        legendNameText.visible = visible;
        legendStatText.visible = visible;
        legendIconHolder.visible = visible;
        if (!visible) return;
        showLegendIcon();
        var left:Float = hasLegendIcon ? 50 : 16;
        var maxW:Float = WIDTH - left - 16;
        putLeft(legendNameText, line.legendName.toUpperCase(), left, maxW);
        putLeft(legendStatText, legendSummary(), left, maxW);
    }

    function legendSummary():String {
        if (line.legendGames == 0) return "NOT PLAYED RANKED";
        if (line.legendGames > 0) {
            var losses = line.legendLosses();
            var record = line.legendWins >= 0 && losses >= 0
                ? line.legendWins + "W-" + losses + "L (" + Math.round(line.legendWins * 100.0 / line.legendGames) + "%)"
                : line.legendGames + " GAMES";
            return line.legendElo > 0 ? line.legendElo + " ELO  " + record : record;
        }
        return line.status == "loading" ? "LOADING..." : "-";
    }

    function showLegendIcon():Void {
        if (line.legendPortrait == legendPortraitKey) return;
        legendPortraitKey = line.legendPortrait;
        legendIconHolder.removeChildren();
        hasLegendIcon = false;
        var icon = RankedStats.portrait(line.legendPortrait, line.legendPortraitFile);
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

    function showStake():Void {
        var known = line.canPredict();
        winText.visible = known;
        lossText.visible = known;
        if (!known) return;
        winText.text = "WIN +" + line.winDelta();
        lossText.text = "LOSS " + line.lossDelta();
        if (team) {
            winText.x = 60;
            lossText.x = Math.round(60 + winText.width + 10);
        } else {
            var gap = 12.0;
            var x = Math.round((WIDTH - (winText.width + gap + lossText.width)) / 2);
            winText.x = x;
            lossText.x = Math.round(x + winText.width + gap);
        }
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
        image.x = team ? Math.round(8 + (bw - data.width * scale) / 2) : Math.round((WIDTH - data.width * scale) / 2);
        image.y = team ? Math.round(6 + (bh - data.height * scale) / 2) : Math.round(BANNER_Y + (BANNER_H - data.height * scale) / 2);
        bannerHolder.addChild(image);
    }

    function drawBar(filled:Int):Void {
        var g = bar.graphics;
        g.clear();
        var startX = team ? 60.0 : BAR_SIDE;
        var totalW = team ? 124.0 : (WIDTH - BAR_SIDE * 2);
        var barY = team ? 53.0 : BAR_Y;
        var barH = team ? 5.0 : BAR_H;
        var width = (totalW - BAR_GAP * (SEGMENTS - 1)) / SEGMENTS;
        for (i in 0...SEGMENTS) {
            g.beginFill(i < filled ? UiKit.TEAL : BAR_OFF, 1.0);
            g.drawRect(startX + i * (width + BAR_GAP), barY, width, barH);
            g.endFill();
        }
    }

    function drawFrame():Void {
        var g = box.graphics;
        if (team) {
            g.lineStyle(1, EDGE, 1.0);
            g.beginFill(BG, 0.95);
            g.drawRoundRect(0, 0, TEAM_WIDTH, TEAM_HEIGHT, 12, 12);
            g.endFill();
            g.lineStyle();
            g.beginFill(RULE, 1.0);
            g.drawRect(280, 10, 1, TEAM_HEIGHT - 20);
            g.endFill();
            return;
        }
        g.lineStyle(1, EDGE, 1.0);
        g.beginFill(BG, 0.95);
        g.drawRoundRect(0, 0, WIDTH, HEIGHT, RADIUS * 2, RADIUS * 2);
        g.endFill();
        g.lineStyle();
        g.beginFill(HEADER_BG, 1.0);
        g.drawRoundRectComplex(0.5, 0.5, WIDTH - 1, HEADER_H, RADIUS, RADIUS, 0, 0);
        g.endFill();
        g.beginFill(HEADER_RULE, 1.0);
        g.drawRect(0.5, HEADER_H, WIDTH - 1, 1);
        g.endFill();
        g.beginFill(RULE, 1.0);
        g.drawRect(16, 266, WIDTH - 32, 1);
        g.drawRect(16, 342, WIDTH - 32, 1);
        g.endFill();
    }

    function centered(y:Float, size:Float, color:Int):TextField {
        return UiKit.text(box, "", WIDTH / 2, y, size, color, UiKit.BOLD, 0, true);
    }

    static function column(i:Int):Float {
        return WIDTH * (i * 2 + 1) / 6;
    }

    static function teamColumn(i:Int):Float {
        return 286 + i * 50 + 25;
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
}
