package bh.platform;

import flash.display.Bitmap;
import flash.display.Shape;
import flash.display.Sprite;
import flash.text.TextField;

/** One player's ranked stats card, drawn beside a legend card on the Ranked 1v1 loading screen. */
class RankedPanel {
    public static inline var WIDTH:Float = 236;
    public static inline var HEIGHT:Float = 358;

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
    var bannerHolder:Sprite;
    var bannerTier:String = "";
    var bar:Shape;
    var nameText:TextField;
    var tierText:TextField;
    var winText:TextField;
    var lossText:TextField;
    var eloText:TextField;
    var progressText:TextField;
    var statusText:TextField;
    var values:Array<TextField> = [];

    public function new(line:RankedLine) {
        this.line = line;
        box = new Sprite();
        box.mouseEnabled = false;
        box.mouseChildren = false;
        drawFrame();

        bannerHolder = new Sprite();
        box.addChild(bannerHolder);
        bar = new Shape();
        box.addChild(bar);

        nameText = centered(8, 14, UiKit.WHITE);
        tierText = centered(150, 13.5, UiKit.WHITE);
        winText = UiKit.text(box, "", 0, 168, 11, WIN, UiKit.BOLD);
        lossText = UiKit.text(box, "", 0, 168, 11, LOSS, UiKit.BOLD);
        eloText = centered(182, 30, UiKit.WHITE);
        var caption = centered(221, 9, CAPTION);
        put(caption, "ELO RATING", WIDTH / 2, TEXT_W);
        progressText = centered(247, 9, CAPTION);

        var heads = ["PEAK", "WINS", "LOSSES", "WIN %", "GAMES", "RANK"];
        for (i in 0...heads.length) {
            var cx = column(i % 3);
            var rowY:Float = i < 3 ? 274 : 308;
            var head = UiKit.text(box, "", 0, rowY, 8.5, CAPTION, UiKit.BOLD);
            put(head, heads[i], cx, CELL_W);
            values.push(UiKit.text(box, "", 0, rowY + 11, 13, UiKit.WHITE, UiKit.BOLD));
        }
        statusText = centered(340, 8.5, UiKit.GREY);
        refresh();
    }

    public function refresh():Void {
        var placement = line.inPlacement();
        var star = line.tierStar();
        put(nameText, line.name.toUpperCase(), WIDTH / 2, TEXT_W);
        showBanner(placement ? "Unranked" : RankedStats.tierName(star));
        put(tierText, placement ? "PLACEMENTS " + line.games + "/" + RankedStats.placementGames() : RankedStats.tierLabel(star),
            WIDTH / 2, TEXT_W);
        showStake();
        put(eloText, line.elo > 0 ? Std.string(line.elo) : "- -", WIDTH / 2, TEXT_W);
        var top = star >= port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
        drawBar(placement ? 0 : (top ? SEGMENTS : RankedStats.notch(star)));
        put(progressText, progress(placement, top), WIDTH / 2, TEXT_W);

        var losses = line.losses();
        var cells = [
            line.peak > 0 ? Std.string(line.peak) : missing(),
            line.wins >= 0 ? Std.string(line.wins) : missing(),
            losses >= 0 ? Std.string(losses) : missing(),
            line.games > 0 && line.wins >= 0 ? Std.string(Math.round(line.wins * 1000.0 / line.games) / 10) + "%" : missing(),
            line.games >= 0 ? Std.string(line.games) : missing(),
            line.rank > 0 ? "#" + line.rank : missing()
        ];
        for (i in 0...cells.length) put(values[i], cells[i], column(i % 3), CELL_W);

        put(statusText, line.status == "loading" ? "LOADING STATS..." : (line.status == "failed" ? "STATS UNAVAILABLE" : ""),
            WIDTH / 2, TEXT_W);
    }

    function missing():String {
        return line.status == "loading" ? "..." : "-";
    }

    function progress(placement:Bool, top:Bool):String {
        if (placement) {
            var left = RankedStats.placementGames() - line.games;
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
        var gap = 12.0;
        var x = Math.round((WIDTH - (winText.width + gap + lossText.width)) / 2);
        winText.x = x;
        lossText.x = Math.round(x + winText.width + gap);
    }

    function showBanner(tier:String):Void {
        if (tier == bannerTier) return;
        var data = RankedStats.banner(tier);
        if (data == null || data.width <= 0 || data.height <= 0) return;
        bannerTier = tier;
        bannerHolder.removeChildren();
        var image = new Bitmap(data);
        image.smoothing = true;
        var scale = Math.min(BANNER_W / data.width, BANNER_H / data.height);
        image.scaleX = scale;
        image.scaleY = scale;
        image.x = Math.round((WIDTH - data.width * scale) / 2);
        image.y = Math.round(BANNER_Y + (BANNER_H - data.height * scale) / 2);
        bannerHolder.addChild(image);
    }

    function drawBar(filled:Int):Void {
        var g = bar.graphics;
        g.clear();
        var width = (WIDTH - BAR_SIDE * 2 - BAR_GAP * (SEGMENTS - 1)) / SEGMENTS;
        for (i in 0...SEGMENTS) {
            g.beginFill(i < filled ? UiKit.TEAL : BAR_OFF, 1.0);
            g.drawRect(BAR_SIDE + i * (width + BAR_GAP), BAR_Y, width, BAR_H);
            g.endFill();
        }
    }

    function drawFrame():Void {
        var g = box.graphics;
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
        g.endFill();
    }

    function centered(y:Float, size:Float, color:Int):TextField {
        return UiKit.text(box, "", WIDTH / 2, y, size, color, UiKit.BOLD, 0, true);
    }

    static function column(i:Int):Float {
        return WIDTH * (i * 2 + 1) / 6;
    }

    static function put(field:TextField, text:String, centerX:Float, maxWidth:Float):Void {
        if (field.text != text) {
            field.text = text;
            UiKit.fit(field, maxWidth);
        }
        field.x = Math.round(centerX - field.width / 2);
    }
}
