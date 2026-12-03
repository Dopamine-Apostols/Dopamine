package bh.platform.net;

import bh.platform.DummyDrift;
import bh.platform.DummyRecovery;
import bh.platform.OnlineTraining;
import bh.platform.Platform;

class TrainingSync {
    public static inline var CMD_PAUSE:Int = 1;
    public static inline var CMD_STEP_FWD:Int = 2;
    public static inline var CMD_STEP_BACK:Int = 3;
    public static inline var CMD_SETTING:Int = 4;
    public static inline var CMD_TEAM_DAMAGE:Int = 5;
    public static inline var CMD_DRIFT:Int = 6;
    public static inline var CMD_RECOVERY:Int = 7;

    public static var paused:Bool = false;
    public static var usable(get, never):Bool;
    static var applyingRemote:Bool = false;

    static function get_usable():Bool {
        return OnlineTraining.active && P2PSession.isActive() && P2PSession.ready;
    }

    public static function init():Void {
        P2PSession.onCommand = applyCommand;
        P2PSession.onDesync = function(frame:Int, _lh:Int, _rh:Int):Void {
            DummyDrift.show("Online Training desync detected at frame " + frame, 3500);
        };
    }

    public static function reset():Void {
        paused = false;
        applyingRemote = false;
    }

    public static function pauseKey(core:Dynamic, keyName:String, held:Int):Bool {
        if (!usable) return false;
        var c = core != null ? core : OnlineTraining.core();
        switch (keyName) {
            case "F7":
                var next = !paused;
                // Apply with tiny lead (0 if already paused so unpause triggers cleanly)
                P2PSession.scheduleCommand(c, CMD_PAUSE, next ? 1 : 0, 0, paused ? 0 : 2);
                return true;
            case "F6":
                if (!paused) {
                    P2PSession.scheduleCommand(c, CMD_PAUSE, 1, 0, 2);
                } else {
                    P2PSession.scheduleCommand(c, CMD_STEP_FWD, held > 0 ? held : 1, 0, 0);
                }
                return true;
            case "F5":
                if (!paused) {
                    P2PSession.scheduleCommand(c, CMD_PAUSE, 1, 0, 2);
                } else {
                    P2PSession.scheduleCommand(c, CMD_STEP_BACK, held > 0 ? held : 1, 0, 0);
                }
                return true;
            default:
                return false;
        }
    }

    // Intercept deterministic training setting changes in ScreenTrainingMenu.method_2960.
    // Returns true if we took ownership (scheduled on both peers) and caller should skip immediate local mutation.
    public static function onMenuChange(screen:Dynamic, rowObj:Dynamic, dir:Int):Bool {
        if (applyingRemote || !usable) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5193 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        // Sync gameplay-affecting settings: item spawn (11), bot weapon/item (16,17), bot AI/reactions/damage/reset (18..26)
        if (idx == 11 || (idx >= 16 && idx <= 26)) {
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_SETTING, idx, dir, paused ? 0 : 2);
            return true;
        }
        return false;
    }

    public static function setTeamDamage(on:Bool):Void {
        if (usable) {
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_TEAM_DAMAGE, on ? 1 : 0, 0, paused ? 0 : 2);
        } else {
            OnlineTraining.applyTeamFlags(OnlineTraining.core(), on);
        }
    }

    public static function setDrift(mode:Int):Void {
        if (usable && !applyingRemote) {
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_DRIFT, mode, 0, paused ? 0 : 2);
        }
    }

    public static function setRecovery(mode:Int):Void {
        if (usable && !applyingRemote) {
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_RECOVERY, mode, 0, paused ? 0 : 2);
        }
    }

    static function applyCommand(cmdId:Int, arg1:Int, arg2:Int):Void {
        var c = OnlineTraining.core();
        if (c == null) return;
        applyingRemote = true;
        try {
            switch (cmdId) {
                case CMD_PAUSE:
                    var want = arg1 != 0;
                    paused = want;
                    c.method_6327(want);
                    c.mbGameIsStepping = false;
                case CMD_STEP_FWD:
                    if (!paused) {
                        paused = true;
                        c.method_6327(true);
                    }
                    c.var_11234 = 1;
                case CMD_STEP_BACK:
                    if (!paused) {
                        paused = true;
                        c.method_6327(true);
                    }
                    c.var_11234 = -1;
                case CMD_SETTING:
                    applyMenuSetting(arg1, arg2);
                case CMD_TEAM_DAMAGE:
                    var on = arg1 != 0;
                    OnlineTraining.applyTeamFlags(c, on);
                    DummyDrift.show("2v2 Team Damage: " + (on ? "ON" : "OFF"), 2200);
                case CMD_DRIFT:
                    DummyDrift.mode = cast arg1;
                case CMD_RECOVERY:
                    DummyRecovery.mode = cast arg1;
            }
        } catch (e:Dynamic) {
            Platform.log("training sync cmd " + cmdId + ": " + Std.string(e));
        }
        applyingRemote = false;
    }

    static function applyMenuSetting(idx:Int, dir:Int):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var rows:Dynamic = m.var_2341;
        if (rows == null) return;
        var len = port.runtime.As3.toInt(rows.length);
        for (i in 0...len) {
            var row:Dynamic = port.runtime.As3.index(rows, i);
            var e:Dynamic = row != null ? row.var_5193 : null;
            if (e != null && port.runtime.As3.toInt(e.index) == idx) {
                try m.method_2960(row, dir) catch (_:Dynamic) {}
                try m.ForceUpdate() catch (_:Dynamic) {}
                try m.Refresh() catch (_:Dynamic) {}
                return;
            }
        }
    }
}
