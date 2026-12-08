package port.runtime;

/**
 * DopamineBH Runtime Performance, Telemetry & GC Controller.
 *
 * Bridges directly to native C primitives (`native/common/dopamine_perf.c`) for:
 *  - Apple Silicon P-core QoS pinning (QOS_CLASS_USER_INTERACTIVE + time-constraint hints)
 *  - Sub-100us monotonic deadline sleep (`mach_wait_until` / `WaitableTimerEx` / `clock_nanosleep`)
 *  - Native system/process metrics (CPU %, GPU %, process RAM RSS/phys_footprint)
 *  - Zero-allocation ringbuffer tracking p50 / p95 / p99 / max frame times & GC mark pauses
 *  - Mid-match GC suppression & transition coalescing
 *  - Live JSON telemetry export for DopamineBH Studio & in-game NcOverlay HUD
 */
class DopaminePerf {
    static inline var RING_SIZE = 600;

    static var samples:haxe.ds.Vector<Float> = new haxe.ds.Vector<Float>(RING_SIZE);
    static var scratch:Array<Float> = [for (_ in 0...RING_SIZE) 0.0];
    static var sampleIndex:Int = 0;
    static var sampleCount:Int = 0;

    public static var fps(default, null):Float = 0.0;
    public static var lastFrameMs(default, null):Float = 0.0;
    public static var avgMs(default, null):Float = 0.0;
    public static var p50Ms(default, null):Float = 0.0;
    public static var p95Ms(default, null):Float = 0.0;
    public static var p99Ms(default, null):Float = 0.0;
    public static var maxMs(default, null):Float = 0.0;
    public static var onePercentLowFps(default, null):Float = 0.0;
    public static var gameMs(default, null):Float = 0.0;
    public static var renderMs(default, null):Float = 0.0;
    public static var cpuPercent(default, null):Float = -1.0;
    public static var gpuPercent(default, null):Float = -1.0;
    public static var rssMb(default, null):Float = 0.0;
    public static var gcMb(default, null):Float = 0.0;
    public static var hitches(default, null):Int = 0;
    public static var totalFrames(default, null):Int = 0;
    public static var suppressedGcCalls(default, null):Int = 0;
    public static var inMatch:Bool = false;

    static var lastFrameNs:Float = -1.0;
    static var lastFlushAt:Float = 0.0;
    static var lastSysSampleAt:Float = -10.0;
    static var telemetryPath:Null<String> = null;
    public static var startedAt(default, null):Float = 0.0;
    public static var onPlatformExit:Null<Void->Void> = null;
    public static var onExitFlush:Null<Void->Void> = null;

    static var benchCsvPath:Null<String> = null;
    static var benchRecording:Bool = false;
    static var benchCsvFlushed:Bool = false;
    static var benchWindowStart:Float = 0.0;
    static var benchFrames:Array<Float> = [];

    public static function init(storageDir:String):Void {
        startedAt = nowSeconds();
        lastFlushAt = startedAt;
        lastSysSampleAt = startedAt - 1.0;
        var rt = Sys.getEnv("DOPAMINE_REALTIME_QOS") != "0" ? 1 : 0;
        var ok = boostThread(rt);
        // Prime CPU delta baseline on startup
        #if hl
        Native.cpu_percent();
        #end
        if (storageDir != null && storageDir != "") {
            telemetryPath = haxe.io.Path.join([storageDir, "dopamine-telemetry.json"]);
        }
        var csvEnv = Sys.getEnv("DOPAMINE_BENCH_CSV");
        if (csvEnv != null && csvEnv != "") {
            benchCsvPath = csvEnv;
            benchRecording = true;
            benchCsvFlushed = false;
            benchWindowStart = startedAt;
        }
        port.engine.BootLog.log("dopamine: native perf init arch=" + archName() + " qos=" + ok + " rt=" + rt);
    }

    public static function archName():String {
        return switch (archTag()) {
            case 1: "macOS-ARM64 (Apple Silicon Native)";
            case 2: "macOS-x86_64";
            case 3: "Windows-x64";
            case 4: "Linux-ARM64";
            default: "Linux-x64";
        };
    }

    public static inline function nowSeconds():Float {
        #if hl
        return Native.now_seconds();
        #else
        return haxe.Timer.stamp();
        #end
    }

    public static inline function sleepUntil(targetSeconds:Float):Void {
        #if hl
        Native.sleep_until(targetSeconds);
        #else
        var d = targetSeconds - haxe.Timer.stamp();
        if (d > 0) Sys.sleep(d);
        #end
    }

    public static inline function sleepSeconds(seconds:Float):Void {
        #if hl
        Native.sleep_seconds(seconds);
        #else
        if (seconds > 0) Sys.sleep(seconds);
        #end
    }

    public static inline function boostThread(realtimeHint:Int):Int {
        #if hl
        return Native.boost_thread(realtimeHint);
        #else
        return 0;
        #end
    }

    public static inline function archTag():Int {
        #if hl
        return Native.arch_tag();
        #else
        return 0;
        #end
    }

    /** Returns true if a System.gc() call should be deferred because a match is active. */
    public static function shouldDeferGc():Bool {
        if (!inMatch) return false;
        if (Sys.getEnv("DOPAMINE_GC_DEFER") == "0") return false;
        suppressedGcCalls++;
        return true;
    }

    /** Refresh low-frequency native CPU/GPU/RAM counters (at most every 0.5s). */
    public static function sampleSystemMetrics(now:Float):Void {
        if (now - lastSysSampleAt < 0.5) return;
        lastSysSampleAt = now;
        #if hl
        cpuPercent = Native.cpu_percent();
        gpuPercent = Native.gpu_percent();
        var mem = Native.memory_mb();
        if (mem > 0.0) rssMb = mem;
        var st = hl.Gc.stats();
        gcMb = st.currentMemory / 1048576.0;
        #end
    }

    /** Copy up to maxCount most recent frame times (ms) oldest->newest into preallocated out array. */
    public static function copyRecentFrames(out:Array<Float>, maxCount:Int):Int {
        var n = sampleCount < maxCount ? sampleCount : maxCount;
        if (n <= 0) return 0;
        var start = (sampleIndex - n + RING_SIZE) % RING_SIZE;
        for (i in 0...n) {
            out[i] = samples[(start + i) % RING_SIZE];
        }
        return n;
    }

    public static function recordFrame(simMs:Float = 0.0, drawMs:Float = 0.0):Void {
        var now = nowSeconds();
        totalFrames++;
        if (simMs >= 0.0 && simMs < 5000.0) gameMs = gameMs == 0.0 ? simMs : (gameMs * 0.85 + simMs * 0.15);
        if (drawMs >= 0.0 && drawMs < 5000.0) renderMs = renderMs == 0.0 ? drawMs : (renderMs * 0.85 + drawMs * 0.15);

        if (lastFrameNs >= 0.0) {
            var dtMs = (now - lastFrameNs) * 1000.0;
            if (dtMs > 0.0 && dtMs < 5000.0) {
                lastFrameMs = dtMs;
                samples[sampleIndex] = dtMs;
                sampleIndex = (sampleIndex + 1) % RING_SIZE;
                if (sampleCount < RING_SIZE) sampleCount++;
                if (dtMs > 25.0) hitches++;
                if (benchCsvPath != null && benchRecording) {
                    benchFrames.push((now - benchWindowStart) * 1000.0);
                    benchFrames.push(dtMs);
                    benchFrames.push(simMs >= 0.0 && simMs < 5000.0 ? simMs : 0.0);
                    benchFrames.push(drawMs >= 0.0 && drawMs < 5000.0 ? drawMs : 0.0);
                }
            }
        }
        lastFrameNs = now;

        if (totalFrames % 15 == 0 && sampleCount > 0) {
            recomputeStats();
            if (now - lastSysSampleAt >= 0.5) {
                sampleSystemMetrics(now);
            }
            if (telemetryPath != null && now - lastFlushAt >= 1.0) {
                lastFlushAt = now;
                flushTelemetry(now);
            }
        }
    }

    static function recomputeStats():Void {
        var n = sampleCount;
        if (n <= 0) return;
        var sum = 0.0;
        var mx = 0.0;
        for (i in 0...n) {
            var v = samples[i];
            scratch[i] = v;
            sum += v;
            if (v > mx) mx = v;
        }
        var slice = n == RING_SIZE ? scratch : scratch.slice(0, n);
        slice.sort((a, b) -> a < b ? -1 : (a > b ? 1 : 0));
        avgMs = sum / n;
        fps = avgMs > 0.0 ? 1000.0 / avgMs : 0.0;
        p50Ms = slice[Std.int(n * 0.50)];
        p95Ms = slice[Std.int(Math.min(n - 1, n * 0.95))];
        p99Ms = slice[Std.int(Math.min(n - 1, n * 0.99))];
        maxMs = mx;
        var lowCount = Std.int(Math.ceil(n * 0.01));
        if (lowCount < 1) lowCount = 1;
        if (lowCount > n) lowCount = n;
        var lowSum = 0.0;
        for (i in (n - lowCount)...n) lowSum += slice[i];
        var lowAvg = lowSum / lowCount;
        onePercentLowFps = lowAvg > 0.0 ? 1000.0 / lowAvg : 0.0;
    }

    public static function resetBenchWindow():Void {
        sampleIndex = 0;
        sampleCount = 0;
        hitches = 0;
        benchFrames = [];
        benchWindowStart = nowSeconds();
        if (benchCsvPath != null && benchCsvPath != "") {
            benchRecording = true;
            benchCsvFlushed = false;
        }
    }

    public static function benchFrameCount():Int {
        return Std.int(benchFrames.length / 4);
    }

    public static function flushBenchCsv():Void {
        if (benchCsvPath == null || benchCsvPath == "" || benchCsvFlushed) return;
        benchCsvFlushed = true;
        benchRecording = false;
        var buf = new StringBuf();
        buf.add("elapsed_ms,frametime_ms,game_ms,render_ms\n");
        var i = 0;
        var len = benchFrames.length;
        while (i + 3 < len) {
            buf.add(Math.round(benchFrames[i] * 100.0) / 100.0);
            buf.add(",");
            buf.add(Math.round(benchFrames[i + 1] * 1000.0) / 1000.0);
            buf.add(",");
            buf.add(Math.round(benchFrames[i + 2] * 1000.0) / 1000.0);
            buf.add(",");
            buf.add(Math.round(benchFrames[i + 3] * 1000.0) / 1000.0);
            buf.add("\n");
            i += 4;
        }
        try {
            var dir = haxe.io.Path.directory(benchCsvPath);
            if (dir != "" && !sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
            sys.io.File.saveContent(benchCsvPath, buf.toString());
        } catch (_:Dynamic) {}
    }

    public static function flushAllForExit():Void {
        if (onPlatformExit != null) onPlatformExit();
        recomputeStats();
        flushTelemetry(nowSeconds());
        flushBenchCsv();
        if (onExitFlush != null) onExitFlush();
    }

    public static function flushTelemetry(now:Float):Void {
        if (telemetryPath == null) return;
        sampleSystemMetrics(now);
        var memMb = Math.round(gcMb * 10.0) / 10.0;
        var procRssMb = Math.round(rssMb * 10.0) / 10.0;
        var gcAllocMb = 0.0;
        #if hl
        var st = hl.Gc.stats();
        memMb = Math.round(st.currentMemory / 104857.6) / 10.0;
        gcAllocMb = Math.round(st.totalAllocated / 104857.6) / 10.0;
        #end
        var payload = {
            arch: archName(),
            renderer: port.engine.Display.renderer,
            uptimeSec: Math.round((now - startedAt) * 10.0) / 10.0,
            totalFrames: totalFrames,
            fps: Math.round(fps * 10.0) / 10.0,
            onePercentLowFps: Math.round(onePercentLowFps * 10.0) / 10.0,
            avgMs: Math.round(avgMs * 100.0) / 100.0,
            p50Ms: Math.round(p50Ms * 100.0) / 100.0,
            p95Ms: Math.round(p95Ms * 100.0) / 100.0,
            p99Ms: Math.round(p99Ms * 100.0) / 100.0,
            maxMs: Math.round(maxMs * 100.0) / 100.0,
            cpuPercent: cpuPercent >= 0.0 ? Math.round(cpuPercent * 10.0) / 10.0 : -1.0,
            gpuPercent: gpuPercent >= 0.0 ? Math.round(gpuPercent * 10.0) / 10.0 : -1.0,
            rssMb: procRssMb,
            hitches: hitches,
            memoryMb: memMb,
            totalAllocatedMb: gcAllocMb,
            suppressedGcCalls: suppressedGcCalls,
            frameHistoryMs: [for (i in 0...Std.int(Math.min(120, sampleCount)))
                Math.round(samples[(sampleIndex - Std.int(Math.min(120, sampleCount)) + i + RING_SIZE) % RING_SIZE] * 100.0) / 100.0]
        };
        try {
            var dir = haxe.io.Path.directory(telemetryPath);
            if (dir != "" && !sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
            sys.io.File.saveContent(telemetryPath, haxe.Json.stringify(payload, null, "  "));
        } catch (_:Dynamic) {}
    }

    public static function summaryLine():String {
        return "dopamine perf: " + Math.round(fps * 10) / 10 + " FPS | avg " + Math.round(avgMs * 100) / 100
            + " ms | p95 " + Math.round(p95Ms * 100) / 100 + " ms | p99 " + Math.round(p99Ms * 100) / 100
            + " ms | max " + Math.round(maxMs * 100) / 100 + " ms | hitches(>25ms)=" + hitches;
    }
}

#if hl
@:hlNative("dopamine")
private extern class Native {
    static function now_seconds():Float;
    static function sleep_until(targetSeconds:Float):Void;
    static function sleep_seconds(seconds:Float):Void;
    static function boost_thread(realtimeHint:Int):Int;
    static function arch_tag():Int;
    static function cpu_percent():Float;
    static function gpu_percent():Float;
    static function memory_mb():Float;
}
#end
