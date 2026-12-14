package bh.platform;

import bh.platform.ProfileStats;
import flash.display.Bitmap;
import flash.display.GradientType;
import flash.display.Graphics;
import flash.display.Sprite;
import flash.events.MouseEvent;
import flash.geom.Matrix;
import flash.text.TextField;

/**
 * Shared layout constants, palette, drawing primitives, and value formatters
 * for the Profile Analyzer UI.
 */
class ProfilePanelUi {
    // Design canvas: every coordinate below is a mockup pixel.
    public static inline var PANEL_W:Float = 1920.0;
    public static inline var PANEL_H:Float = 1080.0;
    public static inline var MARGIN:Float = 60.0;
    public static inline var CONTENT_W:Float = 1800.0;
    public static inline var TAB_Y:Float = 158.0;
    public static inline var TAB_H:Float = 52.0;
    public static inline var TAB_GAP:Float = 18.0;
    public static inline var MAIN_Y:Float = 238.0;
    public static inline var MAIN_H:Float = 752.0;
    public static inline var FOOTER_H:Float = 45.0;
    public static inline var FOOTER_BOTTOM:Float = 22.0;
    /** Paged tabs: sort bar on top, then the table panel. */
    public static inline var BAR_H:Float = 44.0;
    public static inline var TABLE_Y:Float = 302.0;
    public static inline var TABLE_H:Float = 688.0;
    /** Panel title strip height, corner cut and body side padding. */
    public static inline var HEAD_H:Float = 54.0;
    public static inline var PANEL_CUT:Float = 22.0;
    public static inline var BODY_X:Float = 26.0;
    /** Table rows: left edge, content inset and column gap. */
    public static inline var ROW_X:Float = 22.0;
    public static inline var CELL_X:Float = 44.0;
    public static inline var COL_GAP:Float = 12.0;
    public static inline var PAGE_SIZE:Int = 8;

    // Mockup colours on top of the UiKit palette.
    public static inline var GOOD:Int = 0x35E39A;
    public static inline var BAD:Int = 0xFF7A9C;
    public static inline var SNOW:Int = 0x5FC8FF;
    public static inline var TEXT:Int = 0xEAF3FF;
    public static inline var DARK_BTN:Int = 0x123E7C;
    public static inline var PANEL_TOP:Int = 0x0E3878;
    public static inline var PANEL_BOTTOM:Int = 0x082456;

    public static inline var BTN_WHITE:Int = 0;
    public static inline var BTN_ON:Int = 1;
    public static inline var BTN_DARK:Int = 2;

    public static inline var LEFT:Int = 0;
    public static inline var CENTER:Int = 1;
    public static inline var RIGHT:Int = 2;

    /**
     * Banner, tier, rating with its hard shadow, five rank segments and the record rows. `compact` is
     * the 340 px card of the Ranked tab (4 rows of 26), otherwise the 392 px Overview card (5 rows of 32).
     */
    public static function drawRankedCardBody(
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
    public static function drawSortAndPageBar(
        bodyLayer:Sprite,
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
    public static function pageArrow(parent:Sprite, x:Float, y:Float, left:Bool, onClick:Void->Void):Void {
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
    public static function keyButton(parent:Sprite, key:String, text:String, right:Float, y:Float, onClick:Void->Void):Float {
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

    public static function textButton(parent:Sprite, text:String, x:Float, y:Float, w:Float, h:Float, size:Float, style:Int,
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
    public static function paintButton(g:Graphics, w:Float, h:Float, style:Int, cut:Float = -1, shadow:Float = 5.0):Void {
        var c = cut < 0 ? h * 0.23 : cut;
        if (style == BTN_ON) {
            UiKit.slant(g, Math.round(h * 0.135), Math.round(h * 0.115), w, h, UiKit.PINK, 1.0, c);
            UiKit.slant(g, 0, 0, w, h, UiKit.CYAN, 1.0, c);
        } else {
            UiKit.plate(g, 0, 0, w, h, style == BTN_DARK ? DARK_BTN : UiKit.WHITE, 1.0, c, shadow);
        }
    }

    public static function makeClickable(s:Sprite, onClick:Null<Void->Void>):Void {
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
    public static function makePanel(parent:Sprite, x:Float, y:Float, w:Float, h:Float, title:String = "", titleColor:Int = UiKit.CYAN):Sprite {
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
    public static function statRow(parent:Sprite, x:Float, cy:Float, w:Float, h:Float, name:String, value:String, valColor:Int):Void {
        label(parent, name, x, cy, 17, UiKit.SOFT, UiKit.MEDIUM, LEFT, w * 0.55);
        label(parent, value, x + w, cy, 19, valColor, UiKit.HEAVY, RIGHT, w * 0.6);
        var g = parent.graphics;
        g.beginFill(UiKit.EDGE, 0.12);
        g.drawRect(x, cy + h * 0.5 - 1, w, 1);
        g.endFill();
    }

    /** Big centred notice, with the two-person icon above it when `icon` (empty 2v2 list). */
    public static function emptyState(parent:Sprite, cx:Float, cy:Float, title:String, msg:String, icon:Bool):Void {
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
    public static function tag(parent:Sprite, text:String, x:Float, y:Float, h:Float, color:Int, size:Float, maxW:Float = 0):Float {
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
    public static function placeBanner(parent:Sprite, star:Int, x:Float, y:Float, bw:Float, bh:Float):Void {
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

    public static function placeLegendPortrait(parent:Sprite, leg:LegendStat, x:Float, y:Float, size:Float):Void {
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

    public static function placeWeaponBadge(parent:Sprite, wp:WeaponStat, x:Float, y:Float, size:Float):Void {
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

    public static function drawSplitBar(parent:Sprite, x:Float, y:Float, w:Float, h:Float, leftFrac:Float, leftCol:Int, rightCol:Int):Void {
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
    public static function gridColumns(widths:Array<Float>):Array<Float> {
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

    public static inline function colWidth(cols:Array<Float>, i:Int):Float {
        return cols[i + 1] - cols[i] - COL_GAP;
    }

    /** Top of row `i` in a paged table: 36 px header row, then 66 px rows 7 px apart. */
    public static inline function tableRowY(i:Int):Float {
        return 55.0 + i * 73.0;
    }

    public static function headerRow(parent:Sprite, cols:Array<Float>, names:Array<String>, cy:Float):Void {
        for (i in 0...names.length) label(parent, names[i], cols[i], cy, 14, UiKit.CAPTION, UiKit.STRONG);
    }

    // ==================== TEXT ====================

    /**
     * Text centred vertically on `cy`; `x` is its left edge, centre or right edge depending on `align`.
     * Shortened with "..." to `maxW` when given.
     */
    public static function label(parent:Sprite, s:String, x:Float, cy:Float, size:Float, color:Int, font:String, align:Int = 0,
            maxW:Float = 0):TextField {
        var t = UiKit.text(parent, s, 0, 0, size, color, font);
        if (maxW > 0) UiKit.fit(t, maxW);
        t.x = Math.round(align == CENTER ? x - t.width * 0.5 : (align == RIGHT ? x - t.width : x));
        t.y = Math.round(cy - t.height * 0.5);
        return t;
    }

    /** `label` over a copy of itself `dy` lower in the shadow colour (the mockup's hard text shadow). */
    public static function shadowLabel(parent:Sprite, s:String, x:Float, cy:Float, size:Float, color:Int, font:String, align:Int,
            dy:Float, maxW:Float = 0):TextField {
        var shadow = label(parent, s, x, cy + dy, size, UiKit.SHADOW, font, align, maxW);
        shadow.alpha = 0.45;
        return label(parent, s, x, cy, size, color, font, align, maxW);
    }

    // ==================== VALUES ====================

    public static inline function rateColor(rate:Float):Int {
        return rate >= 0.5 ? GOOD : BAD;
    }

    /** The API leaves some legends' level out; "-" says unknown rather than a wrong 0. */
    public static function levelText(leg:LegendStat):String {
        return leg.level > 0 ? Std.string(leg.level) : "-";
    }

    public static function starOf(star:Int, elo:Int):Int {
        return star > 0 ? star : (elo > 0 ? RankedStats.starFromElo(elo) : 0);
    }

    public static inline function fmt(v:Float):String {
        return ProfileStats.formatNumber(v);
    }

    public static function clearChildren(s:Sprite):Void {
        while (s.numChildren > 0) s.removeChildAt(0);
        s.graphics.clear();
    }

    public static function clamp01(v:Float):Float {
        return v < 0 ? 0.0 : (v > 1 ? 1.0 : v);
    }

    public static function round1(v:Float):Float {
        return Math.round(v * 10.0) / 10.0;
    }

    public static function round2(v:Float):Float {
        return Math.round(v * 100.0) / 100.0;
    }
}
