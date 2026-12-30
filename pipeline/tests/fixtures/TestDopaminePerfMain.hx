package;

import port.runtime.DopaminePerf;

class TestDopaminePerfMain {
    static function assert(cond:Bool, msg:String):Void {
        if (!cond) {
            Sys.println("FAIL: " + msg);
            Sys.exit(1);
        }
    }

    static function assertClose(actual:Float, expected:Float, tol:Float, msg:String):Void {
        if (Math.abs(actual - expected) > tol) {
            Sys.println("FAIL: " + msg + " (actual=" + actual + ", expected=" + expected + ", tol=" + tol + ")");
            Sys.exit(1);
        }
    }

    public static function main():Void {
        // 1. Histogram bucket monotonicity and bounds across all 4 bands
        var edges = [0.01, 4.17, 8.33, 16.67, 19.99, 20.0, 25.0, 49.99, 50.0, 120.0, 499.9, 500.0, 1500.0, 4999.9];
        var prevB = -1;
        for (ms in edges) {
            var b = DopaminePerf.histBucketForMs(ms);
            assert(b >= 0 && b < 315, "bucket in range for " + ms);
            assert(b >= prevB, "bucket monotonic at " + ms);
            prevB = b;
        }

        // 2. Session-wide histogram preserves early hitches after >600 clean trailing frames
        DopaminePerf.resetSessionStats();
        for (_ in 0...10) DopaminePerf.recordSessionFrameMs(40.0);  // 1% slowest (hitches > 25ms)
        for (_ in 0...10) DopaminePerf.recordSessionFrameMs(16.6);  // next 1%
        for (_ in 0...980) DopaminePerf.recordSessionFrameMs(8.33); // 98% steady 120 FPS
        // Ignored invalid samples
        DopaminePerf.recordSessionFrameMs(Math.NaN);
        DopaminePerf.recordSessionFrameMs(-5.0);
        DopaminePerf.recordSessionFrameMs(6000.0);

        DopaminePerf.recordSessionSystemSample(20.0, -1.0, 310.0);
        DopaminePerf.recordSessionSystemSample(40.0, 50.0, 420.5);
        DopaminePerf.recordSessionSystemSample(-1.0, 30.0, 380.0);

        var s = DopaminePerf.computeSessionStats();
        assert(s.frames == 1000, "exact 1000 valid session frames, got " + s.frames);
        assert(s.hitches == 10, "exact 10 session hitches, got " + s.hitches);
        assertClose(s.p50Ms, 8.35, 0.1, "p50 near 8.33ms");
        assertClose(s.p95Ms, 8.35, 0.1, "p95 near 8.33ms");
        assertClose(s.p99Ms, 16.65, 0.1, "p99 near 16.6ms");
        assertClose(s.maxMs, 40.0, 0.01, "exact maxMs 40.0");
        assertClose(s.onePercentLowFps, 24.8, 0.5, "1% low FPS reflects 40ms hitches (~25 FPS)");
        assertClose(s.rssMbPeak, 420.5, 0.1, "peak RSS 420.5 MiB");
        assertClose(s.cpuPercentAvg, 30.0, 0.1, "mean CPU 30.0%");
        assertClose(s.gpuPercentAvg, 40.0, 0.1, "mean GPU 40.0%");

        // 3. Boot warmup & loading-screen gating exclude launch stalls from session stats
        var outDir = Sys.getEnv("DOPAMINE_TEST_STORAGE");
        assert(outDir != null && outDir != "", "DOPAMINE_TEST_STORAGE set");
        DopaminePerf.init(outDir);
        var t0 = DopaminePerf.startedAt;
        assert(!DopaminePerf.isSessionRecording(t0 + 1.0), "boot frame at +1s excluded");
        assert(!DopaminePerf.isSessionRecording(t0 + 14.9), "boot frame before 15s fallback excluded");
        assert(DopaminePerf.isSessionRecording(t0 + 15.0), "15s fallback enables recording when menu hook absent");

        // Explicit main-menu signal enables recording 2s after menu appears
        DopaminePerf.markMainMenuReady(t0 + 4.0);
        assert(!DopaminePerf.isSessionRecording(t0 + 5.9), "within 2s post-menu settle window excluded");
        assert(DopaminePerf.isSessionRecording(t0 + 6.0), "recording active 2s after main menu");
        DopaminePerf.sessionPaused = true;
        assert(!DopaminePerf.isSessionRecording(t0 + 10.0), "paused during match loading screen");
        DopaminePerf.sessionPaused = false;
        assert(DopaminePerf.isSessionRecording(t0 + 10.0), "resumes once loading screen ends");

        // 4. flushTelemetry writes legacy fields + session sub-object
        DopaminePerf.flushTelemetry(t0 + 45.0);
        var outPath = haxe.io.Path.join([outDir, "dopamine-telemetry.json"]);
        assert(sys.FileSystem.exists(outPath), "telemetry JSON created");
        var parsed:Dynamic = haxe.Json.parse(sys.io.File.getContent(outPath));
        assert(parsed.session != null, "session object emitted");
        assert(parsed.session.frames == 1000, "flushed session.frames == 1000");
        assertClose(parsed.session.rssMbPeak, 420.5, 0.1, "flushed session.rssMbPeak");
        assert(parsed.renderer == "opengl", "legacy renderer field intact");

        Sys.println("PASS: DopaminePerf session histogram tests");
    }
}
