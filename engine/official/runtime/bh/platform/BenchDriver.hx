package bh.platform;

import flash.desktop.NativeApplication;
import flash.utils.ByteArray;
import port.runtime.As3;
import port.runtime.DopaminePerf;
import port.runtime.NcLog;

/**
 * Automated opt-in benchmark driver activated by DOPAMINE_BENCH_REPLAY or DOPAMINE_BENCH_MARKERS.
 * Uses only stable/aliased symbols (zero FFDec var_/method_/Class_ identifiers).
 */
class BenchDriver {
    static inline var MENU_SETTLE_FRAMES:Int = 30;
    static inline var SAFETY_TIMEOUT_S:Float = 180.0;
    static inline var LOAD_TIMEOUT_S:Float = 30.0;

    static var active:Bool = false;
    static var replayPath:String = "";
    static var markersPath:String = "";
    static var warmupSec:Float = 2.0;
    static var durationSec:Float = 30.0;

    static var phase:Int = 0; // 0=boot->menu, 1=menu_settle/warmup, 2=loading_replay, 3=match_warmup, 4=recording, 5=done
    static var menuFrames:Int = 0;
    static var startupToMainMenuMs:Float = -1.0;
    static var replayRequestAt:Float = -1.0;
    static var matchLoadMs:Float = -1.0;
    static var phaseStartAt:Float = 0.0;
    static var benchStartAt:Float = 0.0;
    static var replayEndedEarly:Bool = false;
    static var startedAt:Float = 0.0;

    public static function init():Void {
        var rEnv = Sys.getEnv("DOPAMINE_BENCH_REPLAY");
        var mEnv = Sys.getEnv("DOPAMINE_BENCH_MARKERS");
        replayPath = rEnv != null ? StringTools.trim(rEnv) : "";
        markersPath = mEnv != null ? StringTools.trim(mEnv) : "";
        if (replayPath == "" && markersPath == "") return;

        warmupSec = parseFloatEnv("DOPAMINE_BENCH_WARMUP", 2.0);
        if (warmupSec < 0.0) warmupSec = 0.0;
        durationSec = parseFloatEnv("DOPAMINE_BENCH_DURATION", 30.0);
        if (durationSec <= 0.0) durationSec = 30.0;

        active = true;
        startedAt = DopaminePerf.nowSeconds();
        Hooks.frameStarting.add(tick);
        NcLog.say("bench: driver armed replay=" + (replayPath != "" ? replayPath : "(menu)")
            + " warmup=" + warmupSec + "s duration=" + durationSec + "s");
    }

    static function parseFloatEnv(key:String, fallback:Float):Float {
        var raw = Sys.getEnv(key);
        if (raw == null || raw == "") return fallback;
        var v = Std.parseFloat(raw);
        return Math.isNaN(v) ? fallback : v;
    }

    static function menuIsActive():Bool {
        var menu:Dynamic = ScreenManager.screenMainMenu;
        return menu != null && As3.toBool(menu.isActive);
    }

    static function replayErrorActive():Bool {
        var err:Dynamic = ScreenManager.screenError;
        return err != null && As3.toBool(err.isActive);
    }

    static function hideErrorPopup():Void {
        var err:Dynamic = ScreenManager.screenError;
        if (err == null) return;
        try {
            if (!As3.toBool(err.mbClosing)) {
                NcLog.say("bench: dismissing startup ScreenError popup");
                err.HideThisFrame();
            }
            if (As3.toBool(err.isActive)) {
                err.Clear();
            }
        } catch (_:Dynamic) {}
    }

    static function replayControlsActive():Bool {
        var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
        return ctrl != null && As3.toBool(ctrl.isActive);
    }

    static function scoreboardActive():Bool {
        var sb:Dynamic = ScreenManager.screenScoreboard;
        return sb != null && As3.toBool(sb.isActive);
    }

    static function tick():Void {
        if (!active || phase >= 5) return;
        var now = DopaminePerf.nowSeconds();
        if (now - startedAt > SAFETY_TIMEOUT_S) {
            fail("benchmark safety timeout (" + SAFETY_TIMEOUT_S + "s) in phase " + phase);
            return;
        }

        var core:Dynamic = ScreenManager.owner;
        if (phase == 0) {
            if (replayErrorActive()) {
                hideErrorPopup();
                return;
            }
            if (!menuIsActive()) return;
            startupToMainMenuMs = (now - DopaminePerf.startedAt) * 1000.0;
            NcLog.say("bench: main_menu_ms=" + Math.round(startupToMainMenuMs));
            menuFrames = 0;
            phaseStartAt = now;
            if (replayPath == "") {
                writeMarkers(0);
                phase = warmupSec <= 0.0 ? 4 : 3;
                if (phase == 4) {
                    DopaminePerf.resetBenchWindow();
                    benchStartAt = now;
                }
            } else {
                phase = 1;
            }
            return;
        }

        if (phase == 1) {
            if (replayErrorActive()) {
                hideErrorPopup();
                menuFrames = 0;
                return;
            }
            if (!menuIsActive()) {
                menuFrames = 0;
                return;
            }
            if (++menuFrames < MENU_SETTLE_FRAMES) return;
            loadReplay(core, now);
            return;
        }

        if (phase == 2) {
            var startTick = core != null ? As3.toUInt(core.mGameStartTime) : 0;
            if ((startTick != 0 && replayControlsActive()) || Platform.matchRunning) {
                matchLoadMs = (now - replayRequestAt) * 1000.0;
                NcLog.say("bench: match_started load_ms=" + Math.round(matchLoadMs));
                phaseStartAt = now;
                if (warmupSec <= 0.0) {
                    DopaminePerf.resetBenchWindow();
                    benchStartAt = now;
                    phase = 4;
                } else {
                    phase = 3;
                }
                return;
            }
            if (replayErrorActive() && !replayControlsActive()) {
                fail("game showed ScreenError while loading replay " + replayPath);
                return;
            }
            if (now - replayRequestAt > LOAD_TIMEOUT_S) {
                fail("timed out waiting for replay match to start (" + replayPath + ")");
            }
            return;
        }

        if (phase == 3) {
            if (replayPath != "" && (menuIsActive() || scoreboardActive())) {
                replayEndedEarly = true;
                DopaminePerf.resetBenchWindow();
                benchStartAt = now;
                finish(now);
                return;
            }
            if (now - phaseStartAt >= warmupSec) {
                DopaminePerf.resetBenchWindow();
                benchStartAt = now;
                phase = 4;
                NcLog.say("bench: recording started (" + durationSec + "s)");
            }
            return;
        }

        if (phase == 4) {
            if (replayPath != "" && (menuIsActive() || scoreboardActive())) {
                replayEndedEarly = true;
                finish(now);
                return;
            }
            if (now - benchStartAt >= durationSec) {
                finish(now);
            }
        }
    }

    static function loadReplay(core:Dynamic, now:Float):Void {
        if (core == null) {
            fail("ScreenManager.owner is null at replay load");
            return;
        }
        var bytes:haxe.io.Bytes = null;
        try {
            bytes = sys.io.File.getBytes(replayPath);
        } catch (e:Dynamic) {
            fail("cannot read replay '" + replayPath + "': " + Std.string(e));
            return;
        }
        var name = haxe.io.Path.withoutDirectory(replayPath);
        var data = new ByteArray();
        for (i in 0...bytes.length) data.writeByte(bytes.get(i));
        data.position = 0;
        try {
            if (name.indexOf("[sdr]") < 0) {
                data.uncompress();
                ReplayWrite.EncryptDecryptReplay(data);
                data.position = 0;
            }
            replayRequestAt = now;
            var stream = new BitStream(data);
            core.ReplaySelected(name, stream);
            stream.DestroyBitStream();
            NcLog.say("bench: replay_load_start path=" + name);
            phase = 2;
        } catch (e:Dynamic) {
            fail("ReplaySelected failed for '" + name + "': " + Std.string(e));
        }
    }

    static function writeMarkers(framesRecorded:Int):Void {
        if (markersPath == null || markersPath == "") return;
        var payload = {
            startup_to_main_menu_ms: startupToMainMenuMs >= 0.0 ? Math.round(startupToMainMenuMs * 100.0) / 100.0 : null,
            match_load_ms: matchLoadMs >= 0.0 ? Math.round(matchLoadMs * 100.0) / 100.0 : null,
            replay_name: replayPath != "" ? haxe.io.Path.withoutDirectory(replayPath) : null,
            bench_duration_s: durationSec,
            warmup_s: warmupSec,
            replay_ended_early: replayEndedEarly,
            frames_recorded: framesRecorded
        };
        try {
            var dir = haxe.io.Path.directory(markersPath);
            if (dir != "" && !sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
            sys.io.File.saveContent(markersPath, haxe.Json.stringify(payload, null, "  "));
        } catch (e:Dynamic) {
            NcLog.say("bench: failed writing markers: " + Std.string(e));
        }
    }

    static function finish(now:Float):Void {
        phase = 5;
        var count = DopaminePerf.benchFrameCount();
        writeMarkers(count);
        NcLog.say("bench: finished frames=" + count + " elapsed=" + Math.round((now - benchStartAt) * 100.0) / 100.0 + "s");
        NcLog.say(DopaminePerf.summaryLine());
        DopaminePerf.flushAllForExit();
        NativeApplication.nativeApplication.exit(0);
    }

    static function fail(reason:String):Void {
        phase = 5;
        NcLog.say("bench: ERROR " + reason);
        DopaminePerf.flushAllForExit();
        NativeApplication.nativeApplication.exit(4);
    }
}
