package bh.platform;

import bh.platform.net.RemoteInput;

class DummyRecovery {
    public static inline var KEY:UInt = 115; // F4
    static inline var TRAINING_MODE:UInt = 32768;
    static inline var RECOVERY_STATE = "HardRecovery";
    static inline var CHOSEN:UInt = 8;
    static inline var JUMPS:UInt = 8;
    public static inline var LATE_DROP:Float = 150.0;
    public static final NAMES:Array<String> = ["Game", "Full", "Late", "None", "Random"];
    static inline var FULL:UInt = 1;
    static inline var LATE:UInt = 2;
    static inline var NONE:UInt = 3;
    static inline var RANDOM:UInt = 4;

    static var brain:Dynamic = null;
    static var level:UInt = 0;
    static var kinds:UInt = 0;
    static var episode:UInt = 0;
    static var waiting = false;
    static var startedAt:UInt = 0;
    static var knockedOut = false;

    public static var episodes:UInt = 0;
    public static var lastEnd:String = "";

    public static var mode(get, set):UInt;

    public static function init():Void {
        Hooks.keyDown.add(onKey);
        Hooks.simulationFrame.add(onFrame);
        Hooks.inputSampling.add(onSampling);
        Hooks.matchStarted.add(function():Void {
            brain = null;
            waiting = false;
            episodes = 0;
        });
    }

    static function get_mode():UInt {
        var v = port.runtime.As3.toUInt(ModSettings.value("dummyRecovery"));
        return v < NAMES.length ? v : 0;
    }

    static function set_mode(v:UInt):UInt {
        var next:UInt = v % NAMES.length;
        ModSettings.setValue("dummyRecovery", next);
        Platform.log("dummy recovery " + NAMES[next]);
        DummyDrift.show("Dummy recovery: " + NAMES[next] + "  (Shift+F4)");
        return next;
    }

    static function game():Dynamic {
        try return ScreenManager.owner catch (_:Dynamic) return null;
    }

    static function onKey(event:Dynamic):Bool {
        if (event == null || !event.shiftKey || event.ctrlKey || event.altKey || port.runtime.As3.toUInt(event.keyCode) != KEY) {
            return false;
        }
        var core:Dynamic = game();
        if (!Platform.matchRunning || core == null || (port.runtime.As3.toUInt(core.mGameState) & TRAINING_MODE) == 0) {
            return false;
        }
        mode = mode + 1;
        return true;
    }

    static function dummyBrain(core:Dynamic):Dynamic {
        if (core == null || (port.runtime.As3.toUInt(core.mGameState) & TRAINING_MODE) == 0) return null;
        var players:Dynamic = core.mEntities;
        if (players == null || port.runtime.As3.toInt(players.length) < 2) return null;
        var dummy:Dynamic = port.runtime.As3.index(players, 1);
        if (dummy == null) return null;
        var b:Dynamic = dummy.mBrain;
        return b != null && port.runtime.As3.toBool(b.mbUseTrainerState) ? b : null;
    }

    static function recovering(b:Dynamic):Bool {
        return b != null && b.mCurrState != null && b.mCurrState.stateName == RECOVERY_STATE;
    }

    public static function wantsBack(dummy:Dynamic):Bool {
        return dummy != null && recovering(dummy.mBrain);
    }

    static function onFrame(core:Dynamic):Void {
        if (brain == null && mode == 0) return;
        var b:Dynamic = dummyBrain(core);
        if (brain != null && (b != brain || !recovering(b))) {
            end(core);
        }
        if (brain == null && b != null && mode != 0 && recovering(b)) {
            var dummy:Dynamic = port.runtime.As3.index(core.mEntities, 1);
            if (dummy != null && port.runtime.As3.toBool(dummy.mbAirborne())) {
                start(core, b);
            }
        }
        if (brain != null) {
            var dummy:Dynamic = port.runtime.As3.index(core.mEntities, 1);
            if (dummy != null && port.runtime.As3.toUInt(dummy.mEntState) == 3) {
                knockedOut = true;
            }
            if (waiting && episode == LATE && dummy != null && brain.mCurrState != null) {
                var target:Dynamic = brain.mCurrState.var_13012;
                if (target != null && port.runtime.As3.toFloat(dummy.get_mPhysPosY()) > port.runtime.As3.toFloat(target.startY) + LATE_DROP) {
                    waiting = false;
                    setUp();
                }
            }
        }
    }

    static function start(core:Dynamic, b:Dynamic):Void {
        brain = b;
        level = port.runtime.As3.toUInt(b.mDifficulty);
        kinds = port.runtime.As3.toUInt(b.var_13275);
        episode = mode == RANDOM ? FULL + Std.int(Math.random() * 3) : mode;
        waiting = episode != FULL;
        startedAt = port.runtime.As3.toUInt(core.mServerTimeLastTick);
        knockedOut = false;
        episodes++;
        if (episode == FULL) setUp();
    }

    static function setUp():Void {
        brain.mDifficulty = CHOSEN;
        brain.var_13275 = kinds | JUMPS;
    }

    static function end(core:Dynamic):Void {
        if (port.runtime.As3.toUInt(brain.mDifficulty) == CHOSEN) {
            brain.mDifficulty = level;
            brain.var_13275 = kinds;
        }
        var dummy:Dynamic = core != null && core.mEntities != null && port.runtime.As3.toInt(core.mEntities.length) > 1
            ? port.runtime.As3.index(core.mEntities, 1) : null;
        var nowTick:UInt = core != null ? port.runtime.As3.toUInt(core.mServerTimeLastTick) : startedAt;
        lastEnd = NAMES[episode]
            + (knockedOut ? " KO, " : " ")
            + (dummy == null ? "gone" : ((port.runtime.As3.toBool(dummy.mbAirborne()) ? "in the air" : "landed") + " state " + dummy.mEntState))
            + " +" + (nowTick - startedAt) + " ms";
        brain = null;
        waiting = false;
    }

    static function onSampling(state:Dynamic, time:UInt):Bool {
        if (brain == null || !waiting) return false;
        var core:Dynamic = state.owner;
        if (core == null || core.mEntities == null || port.runtime.As3.toInt(core.mEntities.length) < 2) return false;
        var dummy:Dynamic = port.runtime.As3.index(core.mEntities, 1);
        if (dummy == null || dummy.mPlayerInput != state) return false;
        if (RemoteInput.bitsAt(state, time) != 0) {
            RemoteInput.feed(state, time, 0);
        }
        return true;
    }
}
