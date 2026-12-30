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
    static var syncedMode:Int = -1;
    static var cachedMode:Int = -1;

    public static function init():Void {
        Hooks.keyDown.add(onKey);
        Hooks.simulationFrame.add(onFrame);
        Hooks.inputSampling.add(onSampling);
        Hooks.settingsAttached.add(function(_:Dynamic):Void cachedMode = -1);
        Hooks.matchStarted.add(function():Void {
            brain = null;
            waiting = false;
            episodes = 0;
        });
    }

    static function get_mode():UInt {
        if (OnlineTraining.active && syncedMode >= 0) return cast syncedMode;
        if (!OnlineTraining.active) syncedMode = -1;
        if (cachedMode < 0) {
            var v = port.runtime.As3.toUInt(ModSettings.value("dummyRecovery"));
            cachedMode = v < NAMES.length ? cast v : 0;
        }
        return cast cachedMode;
    }

    static function set_mode(v:UInt):UInt {
        var next:UInt = v % NAMES.length;
        if (OnlineTraining.suppressSave || (OnlineTraining.active && OnlineTraining.localSlot != 0)) {
            syncedMode = cast next;
        } else {
            syncedMode = -1;
            cachedMode = cast next;
            ModSettings.setValue("dummyRecovery", next);
        }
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
        var dummy:Dynamic = OnlineTraining.findDummy(core);
        if (dummy == null) return null;
        var b:Dynamic = OnlineTraining.entityBrain(dummy);
        return b != null && port.runtime.As3.toBool(b.mbUseTrainerState) ? b : null;
    }

    static function recovering(b:Dynamic):Bool {
        return b != null && b.mCurrState != null && b.mCurrState.stateName == RECOVERY_STATE;
    }

    public static function wantsBack(dummy:Dynamic):Bool {
        return dummy != null && recovering(OnlineTraining.entityBrain(dummy));
    }

    static function onFrame(core:Dynamic):Void {
        if (OnlineTraining.active && OnlineTraining.localSlot != 0) return;
        if (brain == null && mode == 0) return;
        var b:Dynamic = dummyBrain(core);
        if (brain != null && (b != brain || !recovering(b))) {
            end(core);
        }
        if (brain == null && b != null && mode != 0 && recovering(b)) {
            var dummy:Dynamic = OnlineTraining.findDummy(core);
            if (dummy != null && port.runtime.As3.toBool(dummy.mbAirborne())) {
                start(core, b);
            }
        }
        if (brain != null) {
            var dummy:Dynamic = OnlineTraining.findDummy(core);
            if (dummy != null && port.runtime.As3.toUInt(dummy.mEntState) == 3) {
                knockedOut = true;
            }
            if (waiting && episode == LATE && dummy != null && brain.mCurrState != null) {
                var target:Dynamic = brain.mCurrState.var_13080;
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
        kinds = port.runtime.As3.toUInt(b.var_13345);
        startedAt = port.runtime.As3.toUInt(core.mServerTimeLastTick);
        episode = mode == RANDOM
            ? (OnlineTraining.active ? cast (FULL + OnlineTraining.detRand(startedAt, 0xAE, 3)) : FULL + Std.int(Math.random() * 3))
            : mode;
        waiting = episode != FULL;
        knockedOut = false;
        episodes++;
        if (episode == FULL) setUp();
    }

    static function setUp():Void {
        brain.mDifficulty = CHOSEN;
        brain.var_13345 = kinds | JUMPS;
    }

    static function end(core:Dynamic):Void {
        if (port.runtime.As3.toUInt(brain.mDifficulty) == CHOSEN) {
            brain.mDifficulty = level;
            brain.var_13345 = kinds;
        }
        var dummy:Dynamic = OnlineTraining.findDummy(core);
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
        var dummy:Dynamic = OnlineTraining.findDummy(core);
        if (dummy == null || dummy.mPlayerInput != state) return false;
        if (RemoteInput.bitsAt(state, time) != 0) {
            RemoteInput.feed(state, time, 0);
        }
        state.var_14156 = port.runtime.As3.toUInt(0);
        Hooks.inputSampled.fire3(state, time, port.runtime.As3.toUInt(0));
        return true;
    }
}
