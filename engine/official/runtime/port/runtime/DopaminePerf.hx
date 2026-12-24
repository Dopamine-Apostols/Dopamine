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
    // Piecewise-linear frame-time histogram (0.1 ms up to 20 ms, 0.5 ms up to 50 ms,
    // 10 ms up to 500 ms, 500 ms up to 5000 ms) for zero-alloc session-wide percentiles.
    static inline var HIST_B0_END = 200; // [0, 20) ms @ 0.1 ms
    static inline var HIST_B1_END = 260; // [20, 50) ms @ 0.5 ms
    static inline var HIST_B2_END = 305; // [50, 500) ms @ 10 ms
    static inline var HIST_B3_END = 314; // [500, 5000) ms @ 500 ms
    static inline var HIST_SIZE = 315;
    static inline var SESSION_POST_MENU_SETTLE_SEC = 2.0;
    static inline var SESSION_FALLBACK_WARMUP_SEC = 15.0;

    static var samples:haxe.ds.Vector<Float> = new haxe.ds.Vector<Float>(RING_SIZE);
    static var scratch:Array<Float> = [for (_ in 0...RING_SIZE) 0.0];
    static var sampleIndex:Int = 0;
    static var sampleCount:Int = 0;

    static var sessionHist:haxe.ds.Vector<Int> = {
        var v = new haxe.ds.Vector<Int>(HIST_SIZE);
        for (i in 0...HIST_SIZE) v[i] = 0;
        v;
    };
    static var sessionFrames:Int = 0;
    static var sessionDtSumMs:Float = 0.0;
    static var sessionMaxMs:Float = 0.0;
    static var sessionHitches:Int = 0;
    static var sessionPeakRssMb:Float = 0.0;
    static var sessionCpuSum:Float = 0.0;
    static var sessionCpuSamples:Int = 0;
    static var sessionGpuSum:Float = 0.0;
    static var sessionGpuSamples:Int = 0;
    static var sessionReadyAt:Float = -1.0;
    public static var sessionPaused:Bool = false;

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
    public static var overlayVisible:Bool = false;

    static inline var MATCH_GC_CEILING_BYTES:Float = 192.0 * 1048576.0;
    static inline var LIVE_FLUSH_INTERVAL_SEC:Float = 3.0;
    static inline var OVERLAY_RECOMPUTE_SEC:Float = 0.25;

    static var gcDeferEnabled:Bool = true;
    static var autoGcDeferEnabled:Bool = true;
    static var autoGcDisabled:Bool = false;
    static var matchStartGcBytes:Float = 0.0;
    static var deferredGcPending:Bool = false;
    static var liveTelemetry:Bool = false;
    static var telemetryDirReady:Bool = false;

    static var lastFrameNs:Float = -1.0;
    static var lastFlushAt:Float = 0.0;
    static var lastRecomputeAt:Float = -10.0;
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
        lastRecomputeAt = startedAt - 1.0;
        lastSysSampleAt = startedAt - 1.0;
        sessionReadyAt = -1.0;
        sessionPaused = false;
        gcDeferEnabled = Sys.getEnv("DOPAMINE_GC_DEFER") != "0";
        autoGcDeferEnabled = Sys.getEnv("DOPAMINE_AUTO_GC_DEFER") != "0";
        var rt = Sys.getEnv("DOPAMINE_REALTIME_QOS") != "0" ? 1 : 0;
        var ok = boostThread(rt);
        #if hl
        Native.start_metrics();
        #end
        if (storageDir != null && storageDir != "") {
            telemetryPath = haxe.io.Path.join([storageDir, "dopamine-telemetry.json"]);
            telemetryDirReady = false;
        }
        var csvEnv = Sys.getEnv("DOPAMINE_BENCH_CSV");
        if (csvEnv != null && csvEnv != "") {
            benchCsvPath = csvEnv;
            benchRecording = true;
            benchCsvFlushed = false;
            benchWindowStart = startedAt;
        }
        liveTelemetry = benchRecording
            || Sys.getEnv("DOPAMINE_STUDIO") == "1"
            || Sys.getEnv("DOPAMINE_LIVE_TELEMETRY") == "1";
        port.engine.BootLog.log("dopamine: native perf init arch=" + archName() + " qos=" + ok + " rt=" + rt);
    }

    public static function cpuCount():Int {
        #if hl
        var n = Native.cpu_count();
        return n > 0 ? n : 4;
        #else
        return 4;
        #end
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

    /** Toggle active match state for mid-match GC deferral and optional auto-GC pause. */
    public static function setInMatch(active:Bool):Void {
        if (inMatch == active) return;
        inMatch = active;
        #if hl
        if (active) {
            if (gcDeferEnabled && autoGcDeferEnabled && !autoGcDisabled) {
                matchStartGcBytes = hl.Gc.stats().currentMemory;
                hl.Gc.enable(false);
                autoGcDisabled = true;
            }
        } else {
            if (autoGcDisabled) {
                hl.Gc.enable(true);
                autoGcDisabled = false;
                if (hl.Gc.stats().currentMemory - matchStartGcBytes > 32.0 * 1048576.0) {
                    deferredGcPending = true;
                }
            }
        }
        #end
    }

    /** Returns true once after a match ends if deferred GC work should be coalesced now. */
    public static function consumeDeferredGc():Bool {
        if (!deferredGcPending) return false;
        deferredGcPending = false;
        return true;
    }

    /** Returns true if a System.gc() call should be deferred because a match is active. */
    public static function shouldDeferGc():Bool {
        if (!inMatch || !gcDeferEnabled) return false;
        suppressedGcCalls++;
        deferredGcPending = true;
        return true;
    }

    /** Refresh low-frequency native CPU/GPU/RAM counters from background C atomics (at most every 1.0s). */
    public static function sampleSystemMetrics(now:Float):Void {
        if (now - lastSysSampleAt < 1.0) return;
        lastSysSampleAt = now;
        #if hl
        cpuPercent = Native.cpu_percent();
        gpuPercent = Native.gpu_percent();
        var mem = Native.memory_mb();
        if (mem > 0.0) rssMb = mem;
        var st = hl.Gc.stats();
        gcMb = st.currentMemory / 1048576.0;
        #end
        if (isSessionRecording(now)) {
            recordSessionSystemSample(cpuPercent, gpuPercent, rssMb);
        }
    }

    public static function resetSessionStats():Void {
        for (i in 0...HIST_SIZE) sessionHist[i] = 0;
        sessionFrames = 0;
        sessionDtSumMs = 0.0;
        sessionMaxMs = 0.0;
        sessionHitches = 0;
        sessionPeakRssMb = 0.0;
        sessionCpuSum = 0.0;
        sessionCpuSamples = 0;
        sessionGpuSum = 0.0;
        sessionGpuSamples = 0;
        sessionReadyAt = -1.0;
        sessionPaused = false;
    }

    /** Signal that the Main Menu is active; session recording begins after a short settle delay. */
    public static function markMainMenuReady(?now:Float):Void {
        if (sessionReadyAt < 0.0) {
            var t = now != null ? now : nowSeconds();
            sessionReadyAt = t + SESSION_POST_MENU_SETTLE_SEC;
        }
    }

    /** True once boot/menu warmup has finished and the client is not on a loading screen. */
    public static function isSessionRecording(now:Float):Bool {
        if (sessionPaused) return false;
        if (sessionReadyAt >= 0.0) return now >= sessionReadyAt;
        return startedAt > 0.0 && (now - startedAt) >= SESSION_FALLBACK_WARMUP_SEC;
    }

    public static function histBucketForMs(dtMs:Float):Int {
        if (dtMs <= 0.0) return 0;
        if (dtMs < 20.0) return Std.int(dtMs * 10.0);
        if (dtMs < 50.0) return HIST_B0_END + Std.int((dtMs - 20.0) * 2.0);
        if (dtMs < 500.0) return HIST_B1_END + Std.int((dtMs - 50.0) * 0.1);
        if (dtMs < 5000.0) return HIST_B2_END + Std.int((dtMs - 500.0) * 0.002);
        return HIST_B3_END;
    }

    public static function histBucketMidMs(bucket:Int):Float {
        if (bucket < HIST_B0_END) return (bucket + 0.5) * 0.1;
        if (bucket < HIST_B1_END) return 20.0 + (bucket - HIST_B0_END + 0.5) * 0.5;
        if (bucket < HIST_B2_END) return 50.0 + (bucket - HIST_B1_END + 0.5) * 10.0;
        if (bucket < HIST_B3_END) return 500.0 + (bucket - HIST_B2_END + 0.5) * 500.0;
        return 5000.0;
    }

    public static function recordSessionFrameMs(dtMs:Float):Void {
        if (!Math.isFinite(dtMs) || dtMs <= 0.0 || dtMs >= 5000.0) return;
        var b = histBucketForMs(dtMs);
        sessionHist[b] = sessionHist[b] + 1;
        sessionFrames++;
        sessionDtSumMs += dtMs;
        if (dtMs > sessionMaxMs) sessionMaxMs = dtMs;
        if (dtMs > 25.0) sessionHitches++;
    }

    public static function recordSessionSystemSample(cpu:Float, gpu:Float, rss:Float):Void {
        if (rss > sessionPeakRssMb) sessionPeakRssMb = rss;
        if (cpu >= 0.0 && Math.isFinite(cpu)) {
            sessionCpuSum += cpu;
            sessionCpuSamples++;
        }
        if (gpu >= 0.0 && Math.isFinite(gpu)) {
            sessionGpuSum += gpu;
            sessionGpuSamples++;
        }
    }

    static function histPercentileMs(q:Float):Float {
        if (sessionFrames <= 0) return 0.0;
        var target = Std.int(Math.ceil(sessionFrames * q));
        if (target < 1) target = 1;
        if (target > sessionFrames) target = sessionFrames;
        var acc = 0;
        for (i in 0...HIST_SIZE) {
            acc += sessionHist[i];
            if (acc >= target) return histBucketMidMs(i);
        }
        return sessionMaxMs;
    }

    public static function computeSessionStats():{
        frames:Int,
        fpsAvg:Float,
        onePercentLowFps:Float,
        avgMs:Float,
        p50Ms:Float,
        p95Ms:Float,
        p99Ms:Float,
        maxMs:Float,
        hitches:Int,
        rssMbPeak:Float,
        cpuPercentAvg:Float,
        gpuPercentAvg:Float
    } {
        var sAvgMs = sessionFrames > 0 ? sessionDtSumMs / sessionFrames : 0.0;
        var sFps = sAvgMs > 0.0 ? 1000.0 / sAvgMs : 0.0;
        var sP50 = histPercentileMs(0.50);
        var sP95 = histPercentileMs(0.95);
        var sP99 = histPercentileMs(0.99);
        var sOnePctLow = 0.0;
        if (sessionFrames > 0) {
            var lowCount = Std.int(Math.ceil(sessionFrames * 0.01));
            if (lowCount < 1) lowCount = 1;
            var rem = lowCount;
            var lowSum = 0.0;
            var i = HIST_SIZE - 1;
            while (i >= 0 && rem > 0) {
                var c = sessionHist[i];
                if (c > 0) {
                    var take = c < rem ? c : rem;
                    lowSum += take * histBucketMidMs(i);
                    rem -= take;
                }
                i--;
            }
            var lowAvg = lowSum / lowCount;
            sOnePctLow = lowAvg > 0.0 ? 1000.0 / lowAvg : 0.0;
        }
        var sCpuAvg = sessionCpuSamples > 0 ? sessionCpuSum / sessionCpuSamples : -1.0;
        var sGpuAvg = sessionGpuSamples > 0 ? sessionGpuSum / sessionGpuSamples : -1.0;
        return {
            frames: sessionFrames,
            fpsAvg: Math.round(sFps * 10.0) / 10.0,
            onePercentLowFps: Math.round(sOnePctLow * 10.0) / 10.0,
            avgMs: Math.round(sAvgMs * 100.0) / 100.0,
            p50Ms: Math.round(sP50 * 100.0) / 100.0,
            p95Ms: Math.round(sP95 * 100.0) / 100.0,
            p99Ms: Math.round(sP99 * 100.0) / 100.0,
            maxMs: Math.round(sessionMaxMs * 100.0) / 100.0,
            hitches: sessionHitches,
            rssMbPeak: Math.round(sessionPeakRssMb * 10.0) / 10.0,
            cpuPercentAvg: sCpuAvg >= 0.0 ? Math.round(sCpuAvg * 10.0) / 10.0 : -1.0,
            gpuPercentAvg: sGpuAvg >= 0.0 ? Math.round(sGpuAvg * 10.0) / 10.0 : -1.0
        };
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
                if (isSessionRecording(now)) {
                    recordSessionFrameMs(dtMs);
                }
                if (benchCsvPath != null && benchRecording) {
                    benchFrames.push((now - benchWindowStart) * 1000.0);
                    benchFrames.push(dtMs);
                    benchFrames.push(simMs >= 0.0 && simMs < 5000.0 ? simMs : 0.0);
                    benchFrames.push(drawMs >= 0.0 && drawMs < 5000.0 ? drawMs : 0.0);
                }
            }
        }
        lastFrameNs = now;

        if (totalFrames % 30 == 0 && sampleCount > 0) {
            #if hl
            if (autoGcDisabled) {
                var curMem = hl.Gc.stats().currentMemory;
                if (curMem - matchStartGcBytes > MATCH_GC_CEILING_BYTES) {
                    hl.Gc.enable(true);
                    hl.Gc.major();
                    matchStartGcBytes = hl.Gc.stats().currentMemory;
                    hl.Gc.enable(false);
                }
            }
            #end
            if (overlayVisible && now - lastRecomputeAt >= OVERLAY_RECOMPUTE_SEC) {
                lastRecomputeAt = now;
                recomputeStats();
            }
            if (now - lastSysSampleAt >= 1.0) {
                sampleSystemMetrics(now);
            }
            if (telemetryPath != null && (liveTelemetry || overlayVisible || benchRecording) && now - lastFlushAt >= LIVE_FLUSH_INTERVAL_SEC) {
                lastFlushAt = now;
                flushTelemetry(now, true);
            }
        }
    }

    static function sortScratch(lo:Int, hi:Int):Void {
        if (hi - lo <= 16) {
            for (i in (lo + 1)...(hi + 1)) {
                var v = scratch[i];
                var j = i - 1;
                while (j >= lo && scratch[j] > v) {
                    scratch[j + 1] = scratch[j];
                    j--;
                }
                scratch[j + 1] = v;
            }
            return;
        }
        var mid = (lo + hi) >> 1;
        var pivot = scratch[mid];
        var i = lo;
        var j = hi;
        while (i <= j) {
            while (scratch[i] < pivot) i++;
            while (scratch[j] > pivot) j--;
            if (i <= j) {
                var t = scratch[i];
                scratch[i] = scratch[j];
                scratch[j] = t;
                i++;
                j--;
            }
        }
        if (lo < j) sortScratch(lo, j);
        if (i < hi) sortScratch(i, hi);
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
        sortScratch(0, n - 1);
        avgMs = sum / n;
        fps = avgMs > 0.0 ? 1000.0 / avgMs : 0.0;
        p50Ms = scratch[Std.int(n * 0.50)];
        p95Ms = scratch[Std.int(Math.min(n - 1, n * 0.95))];
        p99Ms = scratch[Std.int(Math.min(n - 1, n * 0.99))];
        maxMs = mx;
        var lowCount = Std.int(Math.ceil(n * 0.01));
        if (lowCount < 1) lowCount = 1;
        if (lowCount > n) lowCount = n;
        var lowSum = 0.0;
        for (i in (n - lowCount)...n) lowSum += scratch[i];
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
        #if hl
        if (autoGcDisabled) {
            hl.Gc.enable(true);
            autoGcDisabled = false;
        }
        #end
        if (onPlatformExit != null) onPlatformExit();
        recomputeStats();
        flushTelemetry(nowSeconds(), false);
        flushBenchCsv();
        if (onExitFlush != null) onExitFlush();
    }

    public static function flushTelemetry(now:Float, asyncWrite:Bool = false):Void {
        if (telemetryPath == null) return;
        if (sampleCount > 0 && now - lastRecomputeAt >= OVERLAY_RECOMPUTE_SEC) {
            lastRecomputeAt = now;
            recomputeStats();
        }
        sampleSystemMetrics(now);
        var memMb = Math.round(gcMb * 10.0) / 10.0;
        var procRssMb = Math.round(rssMb * 10.0) / 10.0;
        var gcAllocMb = 0.0;
        #if hl
        var st = hl.Gc.stats();
        memMb = Math.round(st.currentMemory / 104857.6) / 10.0;
        gcAllocMb = Math.round(st.totalAllocated / 104857.6) / 10.0;
        #end
        var histN = sampleCount < 120 ? sampleCount : 120;
        var hist = new Array<Float>();
        for (i in 0...histN) {
            hist.push(Math.round(samples[(sampleIndex - histN + i + RING_SIZE) % RING_SIZE] * 100.0) / 100.0);
        }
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
            session: computeSessionStats(),
            frameHistoryMs: hist
        };
        try {
            if (!telemetryDirReady) {
                var dir = haxe.io.Path.directory(telemetryPath);
                if (dir != "" && !sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
                telemetryDirReady = true;
            }
            var json = haxe.Json.stringify(payload);
            #if hl
            if (asyncWrite) {
                var pathBytes = @:privateAccess telemetryPath.toUtf8();
                var jsonBytes = haxe.io.Bytes.ofString(json);
                Native.write_bytes_async(pathBytes, jsonBytes.getData(), jsonBytes.length);
                return;
            }
            #end
            sys.io.File.saveContent(telemetryPath, json);
        } catch (_:Dynamic) {}
    }

    public static function summaryLine():String {
        if (sampleCount > 0) recomputeStats();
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
    static function start_metrics():Void;
    static function write_bytes_async(path:hl.Bytes, data:hl.Bytes, len:Int):Void;
    static function cpu_count():Int;
    static function cpu_percent():Float;
    static function gpu_percent():Float;
    static function memory_mb():Float;
}
#end
