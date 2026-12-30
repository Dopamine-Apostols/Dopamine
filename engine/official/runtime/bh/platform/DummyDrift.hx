package bh.platform;

import bh.platform.net.RemoteInput;
import flash.display.Sprite;
import flash.display.Stage;
import flash.text.TextField;

class DummyDrift {
    public static inline var KEY:UInt = 115; // F4
    static inline var TRAINING_MODE:UInt = 32768;
    static inline var DRIFT_MS:UInt = 600;
    public static final NAMES:Array<String> = ["Off", "Away", "Toward", "Up", "Down", "Up+Away", "Down+Away", "Random"];
    static inline var UP:UInt = 1;
    static inline var DOWN:UInt = 2;
    static inline var LEFT:UInt = 4;
    static inline var RIGHT:UInt = 8;

    static var stage:Null<Stage> = null;
    static var holding = false;
    static var stunEnd:Int = -1;
    static var bits:UInt = 0;
    static var lastY:Float = Math.NaN;
    static var lastT:UInt = 0;
    static var still:Int = 0;
    static var note:Null<Sprite> = null;
    static var noteUntil:Int = 0;

    // True-combo tracking: DI only kicks in when the same move lands twice while the
    // dummy is still stunned (it cannot dodge then); otherwise the bot keeps its own
    // reactions (e.g. the training dodge) with no input override.
    static var wasStunned = false;
    static var lastHitStamp:Float = Math.NaN;
    static var lastAttackStamp:Float = Math.NaN;
    static var lastMove:Dynamic = null;
    static var lastCast:Dynamic = null;
    static var lastFinish:Float = Math.NaN;

    public static var lastRelease:String = "";
    public static var held:UInt = 0;
    public static var lastBits:UInt = 0;
    public static var lastTrigger:String = "";

    public static var mode(get, set):UInt;
    static var syncedMode:Int = -1;
    static var cachedMode:Int = -1;

    public static function init():Void {
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.keyDown.add(onKey);
        Hooks.inputSampling.add(onSampling);
        Hooks.frameStarting.add(fadeNote);
        Hooks.settingsAttached.add(function(_:Dynamic):Void cachedMode = -1);
        Hooks.matchStarted.add(function():Void {
            holding = false;
            held = 0;
            resetCombo();
        });
    }

    static function get_mode():UInt {
        if (OnlineTraining.active && syncedMode >= 0) return cast syncedMode;
        if (!OnlineTraining.active) syncedMode = -1;
        if (cachedMode < 0) {
            var v = port.runtime.As3.toUInt(ModSettings.value("dummyDrift"));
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
            ModSettings.setValue("dummyDrift", next);
        }
        resetCombo();
        Platform.log("dummy drift " + NAMES[next]);
        show("Dummy DI and drift: " + NAMES[next] + "  (Ctrl+F4)");
        return next;
    }

    static function game():Dynamic {
        try return ScreenManager.owner catch (_:Dynamic) return null;
    }

    static function onKey(event:Dynamic):Bool {
        if (event == null || !event.ctrlKey || event.shiftKey || event.altKey || port.runtime.As3.toUInt(event.keyCode) != KEY) {
            return false;
        }
        var core:Dynamic = game();
        if (!Platform.matchRunning || core == null || (port.runtime.As3.toUInt(core.mGameState) & TRAINING_MODE) == 0) {
            return false;
        }
        mode = mode + 1;
        return true;
    }

    static function bitsFor(m:UInt, attackerX:Float, x:Float, time:UInt):UInt {
        if (m == 7) {
            m = OnlineTraining.active
                ? cast (1 + OnlineTraining.detRand(time, 0xD1, 6))
                : 1 + Std.int(Math.random() * 6);
        }
        var away:UInt = attackerX <= x ? RIGHT : LEFT;
        var toward:UInt = away == RIGHT ? LEFT : RIGHT;
        return switch (m) {
            case 1: away;
            case 2: toward;
            case 3: UP;
            case 4: DOWN;
            case 5: UP | away;
            case 6: DOWN | away;
            default: 0;
        };
    }

    static function resetCombo():Void {
        wasStunned = false;
        lastHitStamp = Math.NaN;
        lastAttackStamp = Math.NaN;
        lastMove = null;
        lastCast = null;
        lastFinish = Math.NaN;
    }

    static function num(v:Dynamic):Float {
        return v == null ? Math.NaN : port.runtime.As3.toFloat(v);
    }

    static function changed(a:Float, b:Float):Bool {
        return !Math.isNaN(a) && (Math.isNaN(b) || a != b);
    }

    // Identity of the attacker's current move, rooted at its origin power so chained
    // follow-up power stages of the same attack map to the same key.
    static function moveOf(power:Dynamic):Dynamic {
        if (power == null) return null;
        var type:Dynamic = power.mPowerType;
        if (type == null) return null;
        var origin:Dynamic = type.mOriginPower;
        return origin != null ? origin : type;
    }

    // Called every sample for the dummy. Returns true on the hit that makes a true
    // combo of the same move twice in a row (the dummy was already stunned when hit).
    static function sameMoveTrueCombo(attacker:Dynamic, dummy:Dynamic, stunned:Bool):Bool {
        var trigger = false;
        var hitStamp = num(dummy.mStunTimeStamp);
        var attackStamp = attacker != null ? num(attacker.mTimeStampLastAttackHit) : Math.NaN;
        if (stunned && (changed(hitStamp, lastHitStamp) || changed(attackStamp, lastAttackStamp))) {
            var power:Dynamic = attacker != null ? attacker.mActivePower : null;
            var move:Dynamic = moveOf(power);
            var finish = attacker != null ? num(attacker.mLastTimeFinishedPower) : Math.NaN;
            // A new cast of the move: different power instance, or a power finished in between.
            var newCast = power != lastCast || changed(finish, lastFinish);
            trigger = wasStunned && move != null && move == lastMove && newCast;
            if (trigger) {
                lastTrigger = "same move true combo @" + Std.int(hitStamp);
            }
            lastMove = move;
            lastCast = power;
            lastFinish = finish;
        }
        if (!Math.isNaN(hitStamp)) lastHitStamp = hitStamp;
        if (!Math.isNaN(attackStamp)) lastAttackStamp = attackStamp;
        wasStunned = stunned;
        return trigger;
    }

    static function onSampling(state:Dynamic, time:UInt):Bool {
        if (OnlineTraining.active && OnlineTraining.localSlot != 0) return false;
        var m = mode;
        if (m == 0 && !holding) return false;
        var core:Dynamic = state.owner;
        if (core == null || (port.runtime.As3.toUInt(core.mGameState) & TRAINING_MODE) == 0) {
            return false;
        }
        var dummy:Dynamic = OnlineTraining.findDummy(core);
        if (dummy == null || dummy.mPlayerInput != state) return false;

        var attacker:Dynamic = OnlineTraining.findNearestAttacker(core, dummy);
        var stunned = port.runtime.As3.toBool(dummy.mbStunned());
        var combo = m != 0 && sameMoveTrueCombo(attacker, dummy, stunned);

        if (m != 0 && stunned && (holding || combo)) {
            if (!holding) {
                holding = true;
                bits = lastBits = bitsFor(m, port.runtime.As3.toFloat(attacker.get_mPhysPosX()), port.runtime.As3.toFloat(dummy.get_mPhysPosX()), time);
                held++;
            }
            stunEnd = -1;
        } else if (!holding) {
            return false;
        } else {
            if (stunEnd < 0) {
                stunEnd = cast time;
                lastY = Math.NaN;
                still = 0;
            }
            var y = port.runtime.As3.toFloat(dummy.get_mPhysPosY());
            if (time != lastT) {
                still = y == lastY ? still + 1 : 0;
                lastY = y;
                lastT = time;
            }
            var back = DummyRecovery.wantsBack(dummy);
            var endU:UInt = cast stunEnd;
            if (m == 0 || still >= 2 || back || time >= endU + DRIFT_MS || time < endU) {
                lastRelease = (still >= 2 ? "landed" : (back ? "recovering" : "time")) + " +" + (Std.int(time) - stunEnd) + " ms";
                holding = false;
                bits = 0;
            }
        }
        if (RemoteInput.bitsAt(state, time) != bits) {
            RemoteInput.feed(state, time, bits);
        }
        state.var_14156 = bits;
        Hooks.inputSampled.fire3(state, time, bits);
        return true;
    }

    public static function show(text:String, ms:Int = 1800):Void {
        if (stage == null) return;
        if (note != null && note.parent != null) {
            note.parent.removeChild(note);
        }
        note = new Sprite();
        note.mouseEnabled = note.mouseChildren = false;
        var w:Float = stage.stageWidth;
        var t:TextField = UiKit.text(note, text, w / 2, stage.stageHeight * 0.22, Math.max(18, Math.round(w / 70)), UiKit.WHITE, UiKit.BOLD, 0, true);
        note.graphics.beginFill(0, 0.55);
        note.graphics.drawRect(t.x - 14, t.y - 6, t.width + 28, t.height + 12);
        note.graphics.endFill();
        stage.addChild(note);
        noteUntil = port.runtime.As3.getTimer() + ms;
    }

    static function fadeNote():Void {
        if (note != null && port.runtime.As3.getTimer() > noteUntil) {
            if (note.parent != null) {
                note.parent.removeChild(note);
            }
            note = null;
        }
    }
}
