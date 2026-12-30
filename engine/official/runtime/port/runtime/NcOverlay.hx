package port.runtime;

/**
 * DopamineBH In-Game Performance Overlay HUD.
 *
 * Configured via DopamineBH Studio / CLI env vars:
 *   DOPAMINE_OVERLAY     = "off" | "compact" | "full"  (F10 cycles live in-game)
 *   DOPAMINE_OVERLAY_POS = "top-left" | "top-right" | "bottom-left" | "bottom-right"
 *
 * Zero allocations and zero GPU passes when mode is "off".
 */
class NcOverlay {
    static inline var MODE_OFF = 0;
    static inline var MODE_COMPACT = 1;
    static inline var MODE_FULL = 2;

    static inline var GRAPH_SAMPLES = 60;

    static var initialized = false;
    static var mode = MODE_OFF;
    static var pos = "top-left";
    static var drawnThisTick = false;

    static var scene:Null<h2d.Scene> = null;
    static var root:Null<h2d.Object> = null;
    static var panel:Null<h2d.Graphics> = null;
    static var graph:Null<h2d.Graphics> = null;
    static var titleText:Null<h2d.Text> = null;
    static var bodyText:Null<h2d.Text> = null;
    static var lastRefreshAt = -10.0;
    static var lastW = 0;
    static var lastH = 0;
    static var graphBuf:Array<Float> = [for (_ in 0...GRAPH_SAMPLES) 0.0];
    static var panelW = 280.0;
    static var panelH = 44.0;

    static function initConfig():Void {
        if (initialized) return;
        initialized = true;
        var raw = Sys.getEnv("DOPAMINE_OVERLAY");
        if (raw != null) {
            var v = StringTools.trim(raw).toLowerCase();
            if (v == "1" || v == "compact" || v == "on" || v == "true") mode = MODE_COMPACT;
            else if (v == "2" || v == "full" || v == "detailed") mode = MODE_FULL;
        }
        DopaminePerf.overlayVisible = (mode != MODE_OFF);
        var rawPos = Sys.getEnv("DOPAMINE_OVERLAY_POS");
        if (rawPos != null && rawPos != "") {
            var p = StringTools.trim(rawPos).toLowerCase();
            if (p == "top-left" || p == "top-right" || p == "bottom-left" || p == "bottom-right") {
                pos = p;
            }
        }
    }

    static function ensureScene():Bool {
        if (scene != null) return true;
        try {
            scene = new h2d.Scene();
            root = new h2d.Object(scene);
            panel = new h2d.Graphics(root);
            var font = hxd.res.DefaultFont.get();
            titleText = new h2d.Text(font, root);
            titleText.x = 12;
            titleText.y = 6;
            titleText.dropShadow = { dx: 1, dy: 1, color: 0x000000, alpha: 0.75 };

            bodyText = new h2d.Text(font, root);
            bodyText.x = 12;
            bodyText.y = 22;
            bodyText.textColor = 0xE2E8F0;
            bodyText.dropShadow = { dx: 1, dy: 1, color: 0x000000, alpha: 0.75 };

            graph = new h2d.Graphics(root);
            return true;
        } catch (_:Dynamic) {
            scene = null;
            return false;
        }
    }

    static function fmt1(v:Float):String {
        var r = Math.round(v * 10.0) / 10.0;
        var i = Std.int(r);
        var frac = Std.int(Math.abs(Math.round((r - i) * 10.0)));
        return i + "." + frac;
    }

    static function fpsColor(fps:Float):Int {
        if (fps >= 58.0) return 0x4ADE80; // green
        if (fps >= 40.0) return 0xFACC15; // amber
        return 0xF87171; // red
    }

    static function refreshLayout(e:h3d.Engine, now:Float):Void {
        DopaminePerf.sampleSystemMetrics(now);
        var fps = DopaminePerf.fps;
        var ft = DopaminePerf.lastFrameMs > 0.0 ? DopaminePerf.lastFrameMs : DopaminePerf.avgMs;
        var cpuStr = DopaminePerf.cpuPercent >= 0.0 ? (Std.int(Math.round(DopaminePerf.cpuPercent)) + "%") : "--";
        var gpuStr = DopaminePerf.gpuPercent >= 0.0 ? (Std.int(Math.round(DopaminePerf.gpuPercent)) + "%") : "--";
        var ramMb = DopaminePerf.rssMb > 0.0 ? Std.int(Math.round(DopaminePerf.rssMb)) : Std.int(Math.round(DopaminePerf.gcMb));
        var gcMb = Std.int(Math.round(DopaminePerf.gcMb));
        var accent = fpsColor(fps);

        titleText.textColor = accent;
        if (mode == MODE_COMPACT) {
            titleText.text = fmt1(fps) + " FPS   " + fmt1(ft) + " ms  (p99 " + fmt1(DopaminePerf.p99Ms) + ")";
            bodyText.text = "CPU " + cpuStr + "   GPU " + gpuStr + "   RAM " + ramMb + " MB";
            bodyText.y = titleText.y + titleText.textHeight + 3;
            panelW = Math.max(248.0, Math.max(titleText.textWidth, bodyText.textWidth) + 24.0);
            panelH = bodyText.y + bodyText.textHeight + 8.0;
            graph.visible = false;
        } else {
            titleText.text = fmt1(fps) + " FPS   " + fmt1(ft) + " ms   [" + port.engine.Display.renderer + "]";
            bodyText.text =
                "avg " + fmt1(DopaminePerf.avgMs)
                + "  p95 " + fmt1(DopaminePerf.p95Ms)
                + "  p99 " + fmt1(DopaminePerf.p99Ms)
                + "  max " + fmt1(DopaminePerf.maxMs) + " ms\n"
                + "Sim " + fmt1(DopaminePerf.gameMs)
                + " ms   Render " + fmt1(DopaminePerf.renderMs)
                + " ms   Hitches " + DopaminePerf.hitches + "\n"
                + "CPU " + cpuStr + "   GPU " + gpuStr
                + "   RAM " + ramMb + " MB (GC " + gcMb + " MB)";
            bodyText.y = titleText.y + titleText.textHeight + 4;
            panelW = Math.max(308.0, Math.max(titleText.textWidth, bodyText.textWidth) + 24.0);
            var graphY = bodyText.y + bodyText.textHeight + 6.0;
            panelH = graphY + 42.0;
            graph.visible = true;
            drawGraph(12, graphY, panelW - 24.0, 34.0);
        }

        panel.clear();
        panel.beginFill(0x0B0F17, 0.80);
        panel.drawRect(0, 0, panelW, panelH);
        panel.endFill();
        // Left status accent stripe
        panel.beginFill(accent, 0.95);
        panel.drawRect(0, 0, 3, panelH);
        panel.endFill();
        // Subtle 1px border
        panel.lineStyle(1, 0x38BDF8, 0.45);
        panel.drawRect(0.5, 0.5, panelW - 1, panelH - 1);

        positionRoot(e);
    }

    static function drawGraph(gx:Float, gy:Float, gw:Float, gh:Float):Void {
        graph.clear();
        graph.x = gx;
        graph.y = gy;
        graph.beginFill(0x05080F, 0.85);
        graph.drawRect(0, 0, gw, gh);
        graph.endFill();

        var count = DopaminePerf.copyRecentFrames(graphBuf, GRAPH_SAMPLES);
        if (count < 2) return;

        var ceilMs = 20.0;
        for (i in 0...count) if (graphBuf[i] > ceilMs) ceilMs = graphBuf[i];
        if (ceilMs > 60.0) ceilMs = 60.0;

        // 16.67ms (60 FPS) & 8.33ms (120 FPS) subtle reference guidelines
        var y60 = gh - (16.67 / ceilMs) * (gh - 4) - 2;
        if (y60 > 2 && y60 < gh - 2) {
            graph.lineStyle(1, 0x334155, 0.7);
            graph.moveTo(0, y60);
            graph.lineTo(gw, y60);
        }
        var y120 = gh - (8.33 / ceilMs) * (gh - 4) - 2;
        if (y120 > 2 && y120 < gh - 2) {
            graph.lineStyle(1, 0x1E3A5F, 0.7);
            graph.moveTo(0, y120);
            graph.lineTo(gw, y120);
        }

        var step = gw / (GRAPH_SAMPLES - 1);
        var xOff = (GRAPH_SAMPLES - count) * step;
        graph.lineStyle(1.5, 0x38BDF8, 0.95);
        for (i in 0...count) {
            var v = graphBuf[i];
            if (v > ceilMs) v = ceilMs;
            var px = xOff + i * step;
            var py = gh - (v / ceilMs) * (gh - 4) - 2;
            if (i == 0) graph.moveTo(px, py) else graph.lineTo(px, py);
        }
    }

    static function positionRoot(e:h3d.Engine):Void {
        if (root == null) return;
        var sc = e.height >= 1600 ? 1.75 : (e.height >= 1000 ? 1.25 : 1.0);
        root.setScale(sc);
        var margin = 12.0;
        var wPx = panelW * sc;
        var hPx = panelH * sc;
        root.x = (pos == "top-right" || pos == "bottom-right") ? (e.width - wPx - margin) : margin;
        root.y = (pos == "bottom-left" || pos == "bottom-right") ? (e.height - hPx - margin) : margin;
    }

    /** Draw the overlay onto the currently active render target (screen or screenshot FBO). */
    public static function draw(e:h3d.Engine, forShot:Bool = false):Void {
        initConfig();
        if (mode == MODE_OFF || e == null) return;
        if (!ensureScene()) return;
        try {
            var now = DopaminePerf.nowSeconds();
            if (e.width != lastW || e.height != lastH) {
                lastW = e.width;
                lastH = e.height;
                scene.checkResize();
                positionRoot(e);
            }
            if (now - lastRefreshAt >= 0.25) {
                lastRefreshAt = now;
                refreshLayout(e, now);
            }
            e.setRenderZone();
            scene.render(e);
            if (forShot) drawnThisTick = true;
        } catch (_:Dynamic) {}
    }

    public static function frame(e:h3d.Engine):Void {
        NcWindow.tick();
        NcPresence.tick();
        initConfig();
        if (hxd.Key.isPressed(hxd.Key.F10)) {
            mode = (mode + 1) % 3;
            DopaminePerf.overlayVisible = (mode != MODE_OFF);
            if (mode != MODE_OFF) DopaminePerf.recomputeNow();
            lastRefreshAt = -10.0;
        }
        if (drawnThisTick) {
            drawnThisTick = false;
            return;
        }
        draw(e, false);
    }
}
