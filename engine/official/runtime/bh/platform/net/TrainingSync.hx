package bh.platform.net;

import bh.platform.BotHumaniser;
import bh.platform.DummyDrift;
import bh.platform.DummyRecovery;
import bh.platform.Hooks;
import bh.platform.OnlineTraining;
import bh.platform.Platform;

private typedef SwapRecord = {
    execFrame:Int,
    senderSlot:Int,
    seq:Int,
    target:Int,
    heroChanged:Bool,
    hasTransform:Bool,
    prevHero:Dynamic,
    prevRune:UInt,
    prevCostume:Dynamic,
    prevWeaponSkin1:Dynamic,
    prevWeaponSkin2:Dynamic,
    prevAirFriction:Dynamic,
    prevHdId:UInt,
    prevHdCostume:UInt,
    prevHdRune:UInt,
    prevHdWepSkins:UInt,
    newHero:Dynamic,
    newRune:UInt,
    newCostume:Dynamic,
    newWeaponSkin1:Dynamic,
    newWeaponSkin2:Dynamic,
    newAirFriction:Dynamic,
    newHdId:UInt,
    newHdCostume:UInt,
    newHdRune:UInt,
    newHdWepSkins:UInt
};

private typedef SettingSnapshot = {
    execFrame:Int,
    senderSlot:Int,
    seq:Int,
    itemsOn:Bool,
    botDmg:Int,
    dmgReset:Bool,
    posReset:Bool,
    resetMode:Bool,
    botDiff:UInt,
    botConst:UInt,
    botDodge:UInt,
    botJump:UInt,
    botAtk:UInt,
    driftMode:Int,
    recoveryMode:Int,
    humaniserMode:Int,
    playstyleMode:Int,
    teamDamage:Bool
};

private typedef TrainingMgrSnapshot = {
    resetTime:UInt,
    shouldJump:Bool,
    shouldDodge:Bool,
    shouldAttack:Bool
};

class TrainingSync {
    public static inline var CMD_PAUSE:Int = 1;
    public static inline var CMD_STEP_FWD:Int = 2;
    public static inline var CMD_STEP_BACK:Int = 3;
    public static inline var CMD_SETTING:Int = 4;
    public static inline var CMD_TEAM_DAMAGE:Int = 5;
    public static inline var CMD_DRIFT:Int = 6;
    public static inline var CMD_RECOVERY:Int = 7;
    public static inline var CMD_PLAYER_EQUIP:Int = 8;
    public static inline var CMD_SWAP_HERO:Int = 9;
    public static inline var CMD_HUMANISER:Int = 10;
    public static inline var CMD_PLAYSTYLE:Int = 11;

    static inline var SETTING_ABS_FLAG:Int = 0x10000;

    public static var paused:Bool = false;
    public static var onTeamDamageSaved:Null<Bool->Void> = null;
    public static var usable(get, never):Bool;
    static var hooksAdded:Bool = false;
    static var applyingRemote:Bool = false;
    static var previewingUi:Bool = false;
    static var swapHistory:Array<SwapRecord> = [];
    static var settingHistory:Array<SettingSnapshot> = [];
    static var tmSnapshots:haxe.ds.IntMap<TrainingMgrSnapshot> = new haxe.ds.IntMap();
    static var tmPrunedUpTo:Int = 0;
    static var pendingMenuVal:haxe.ds.IntMap<Int> = new haxe.ds.IntMap();
    static var pendingMenuCount:Int = 0;
    static var pendingDrift:Null<Int> = null;
    static var pendingRecovery:Null<Int> = null;
    static var pendingHumaniser:Null<Int> = null;
    static var pendingPlaystyle:Null<Int> = null;
    static var pendingTeamDamage:Null<Bool> = null;

    static function get_usable():Bool {
        return OnlineTraining.active && P2PSession.isActive() && P2PSession.ready;
    }

    public static function init():Void {
        P2PSession.onCommand = applyControlCommand;
        P2PSession.onSimCommand = applySimCommand;
        P2PSession.onBeforeRollback = beforeRollback;
        P2PSession.onDesync = function(frame:Int, _lh:Int, _rh:Int):Void {
            DummyDrift.show("Online Training desync detected at frame " + frame, 3500);
        };
        if (!hooksAdded) {
            hooksAdded = true;
            Hooks.trainingRowValue.add(onMenuRowValue);
            Hooks.trainingRowState.add(onMenuRowState);
        }
    }

    public static function reset():Void {
        paused = false;
        applyingRemote = false;
        previewingUi = false;
        swapHistory = [];
        settingHistory = [];
        tmSnapshots = new haxe.ds.IntMap();
        tmPrunedUpTo = 0;
        pendingMenuVal = new haxe.ds.IntMap();
        pendingMenuCount = 0;
        pendingDrift = null;
        pendingRecovery = null;
        pendingHumaniser = null;
        pendingPlaystyle = null;
        pendingTeamDamage = null;
    }

    static function setPendingMenuVal(idx:Int, val:Int):Void {
        if (!pendingMenuVal.exists(idx)) pendingMenuCount++;
        pendingMenuVal.set(idx, val);
    }

    static function clearPendingMenuVal(idx:Int):Void {
        if (pendingMenuVal.exists(idx)) {
            pendingMenuVal.remove(idx);
            pendingMenuCount--;
            if (pendingMenuCount < 0) pendingMenuCount = 0;
        }
    }

    static function readMenuField(m:Dynamic, idx:Int):Int {
        return switch (idx) {
            case 12: port.runtime.As3.toBool(m.var_2848) ? 1 : 0;
            case 18: port.runtime.As3.toInt(m.var_1685);
            case 19: port.runtime.As3.toInt(m.var_13060);
            case 20: port.runtime.As3.toInt(m.var_1079);
            case 21: port.runtime.As3.toInt(m.var_12820);
            case 22: port.runtime.As3.toInt(m.var_10648);
            case 24: port.runtime.As3.toBool(m.var_2845) ? 1 : 0;
            case 25: port.runtime.As3.toBool(m.var_8162) ? 1 : 0;
            case 26: port.runtime.As3.toBool(m.var_11971) ? 1 : 0;
            default: 0;
        };
    }

    static function writeMenuField(m:Dynamic, idx:Int, val:Int):Void {
        switch (idx) {
            case 12: m.var_2848 = val != 0;
            case 18: m.var_1685 = port.runtime.As3.toUInt(val);
            case 19: m.var_13060 = port.runtime.As3.toUInt(val);
            case 20: m.var_1079 = port.runtime.As3.toUInt(val);
            case 21: m.var_12820 = port.runtime.As3.toUInt(val);
            case 22: m.var_10648 = port.runtime.As3.toUInt(val);
            case 24: m.var_2845 = val != 0;
            case 25: m.var_8162 = val != 0;
            case 26: m.var_11971 = val != 0;
            default:
        }
    }

    static function menuArrayLen(idx:Int):Int {
        return try {
            switch (idx) {
                case 18: port.runtime.As3.toInt(ScreenTrainingMenu.BOT_ATTACK_LABELS.length);
                case 19: port.runtime.As3.toInt(ScreenTrainingMenu.var_3973.length);
                case 20: port.runtime.As3.toInt(ScreenTrainingMenu.BOT_CPU_LABELS.length);
                case 21: port.runtime.As3.toInt(ScreenTrainingMenu.BOT_JUMP_LABELS.length);
                case 22: port.runtime.As3.toInt(ScreenTrainingMenu.BOT_DODGE_LABELS.length);
                default: 2;
            }
        } catch (_:Dynamic) {
            switch (idx) {
                case 18: 16;
                case 19: 16;
                case 20: 11;
                case 21: 5;
                case 22: 8;
                default: 2;
            }
        };
    }

    static function stepMenuValue(idx:Int, cur:Int, dir:Int):Int {
        if (idx == 12 || idx == 24 || idx == 25 || idx == 26) {
            return cur == 0 ? 1 : 0;
        }
        var len = menuArrayLen(idx);
        if (len <= 0) return 0;
        var next = (cur + dir) % len;
        return next < 0 ? next + len : next;
    }

    // Displays pending queued values in ScreenTrainingMenu immediately while paused so the user
    // sees toggles/choices update right away without mutating live simulation state before P + 1.
    public static function onMenuRowValue(screen:Dynamic, rowObj:Dynamic):Bool {
        if (previewingUi || pendingMenuCount == 0 || !usable || screen == null) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5222 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        if (!pendingMenuVal.exists(idx)) return false;
        previewingUi = true;
        var saved = readMenuField(screen, idx);
        writeMenuField(screen, idx, pendingMenuVal.get(idx));
        try screen.UpdateValuesFromExternalSource(rowObj) catch (_:Dynamic) {}
        writeMenuField(screen, idx, saved);
        previewingUi = false;
        return true;
    }

    // Updates enabled/disabled state of dependent rows (Bot_Constraint=19 depends on Bot_Difficulty=18;
    // Bot_ResetMode=26 depends on Bot_HealthResetToggle=24 and Bot_PositionResetToggle=25) while paused.
    public static function onMenuRowState(screen:Dynamic, rowObj:Dynamic):Bool {
        if (previewingUi || pendingMenuCount == 0 || !usable || screen == null) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5222 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        if (idx != 19 && idx != 26) return false;
        if (idx == 19 && !pendingMenuVal.exists(18)) return false;
        if (idx == 26 && !pendingMenuVal.exists(24) && !pendingMenuVal.exists(25)) return false;
        previewingUi = true;
        if (idx == 19) {
            var s18 = readMenuField(screen, 18);
            writeMenuField(screen, 18, pendingMenuVal.get(18));
            try screen.method_7548(rowObj) catch (_:Dynamic) {}
            writeMenuField(screen, 18, s18);
        } else {
            var s24 = readMenuField(screen, 24);
            var s25 = readMenuField(screen, 25);
            if (pendingMenuVal.exists(24)) writeMenuField(screen, 24, pendingMenuVal.get(24));
            if (pendingMenuVal.exists(25)) writeMenuField(screen, 25, pendingMenuVal.get(25));
            try screen.method_7548(rowObj) catch (_:Dynamic) {}
            writeMenuField(screen, 24, s24);
            writeMenuField(screen, 25, s25);
        }
        previewingUi = false;
        return true;
    }

    public static function displayDrift():Int {
        return (usable && pendingDrift != null) ? pendingDrift : cast DummyDrift.mode;
    }

    public static function displayRecovery():Int {
        return (usable && pendingRecovery != null) ? pendingRecovery : cast DummyRecovery.mode;
    }

    public static function displayHumaniser():Int {
        return (usable && pendingHumaniser != null) ? pendingHumaniser : cast BotHumaniser.mode;
    }

    public static function displayPlaystyle():Int {
        return (usable && pendingPlaystyle != null) ? pendingPlaystyle : cast BotHumaniser.playstyle;
    }

    public static function displayTeamDamage():Bool {
        return (usable && pendingTeamDamage != null) ? pendingTeamDamage : OnlineTraining.teamDamage;
    }

    // Called from GameCore's per-frame simulation loop right before snapshots and entity ticks
    // for simTime (stepFrame * 16). Delegates to P2PSession so every gameplay-mutating command
    // executes deterministically inside the simulation loop on both forward and rollback steps.
    public static function onSimStep(core:Dynamic, simTime:UInt):Void {
        if (!OnlineTraining.active) return;
        P2PSession.onSimStep(core, simTime);
        var stepFrame = Std.int(simTime) >> 4;
        var isRollback = port.runtime.As3.toBool(core.mbDoRollback);
        var snapFrame = isRollback ? ((Std.int(port.runtime.As3.toUInt(core.mServerTimeRollback)) >> 4) + 1) : -1;
        // SavedGameState does not serialize TrainingManager (bot reset deadline + reaction flags),
        // because vanilla Training Mode is offline-only. Snapshot it in lockstep with GameCore's
        // (stepFrame % 5) == 1 save states so rollbacks never skew bot reset timing or reactions.
        if (core.mTrainingManager != null && (stepFrame % 5) == 1 && !(isRollback && stepFrame == snapFrame)) {
            var tm:Dynamic = core.mTrainingManager;
            tmSnapshots.set(stepFrame, {
                resetTime: port.runtime.As3.toUInt(tm.var_15339),
                shouldJump: port.runtime.As3.toBool(tm.mbTrainingBotShouldJump),
                shouldDodge: port.runtime.As3.toBool(tm.mbTrainingBotShouldDodge),
                shouldAttack: port.runtime.As3.toBool(tm.mbTrainingBotShouldAttack)
            });
        }
        if (!isRollback) {
            var curF = P2PSession.currentFrame(core);
            if (curF > 120) {
                var cutoff = curF - 120;
                if (swapHistory.length > 0 && swapHistory[0].execFrame < cutoff) {
                    swapHistory = swapHistory.filter(s -> s.execFrame >= cutoff);
                }
                if (settingHistory.length > 0 && settingHistory[0].execFrame < cutoff) {
                    settingHistory = settingHistory.filter(s -> s.execFrame >= cutoff);
                }
            }
            if (curF > 4000) {
                var tmCutoff = curF - 4000;
                if (tmCutoff > tmPrunedUpTo) {
                    var f = tmPrunedUpTo + 1;
                    while (f <= tmCutoff) {
                        if ((f % 5) == 1 && (f % 300) != 1) tmSnapshots.remove(f);
                        f++;
                    }
                    tmPrunedUpTo = tmCutoff;
                }
            }
        }
    }

    static function resolveTargetEntity(c:Dynamic, target:Int):Dynamic {
        if (target == 2) return OnlineTraining.findDummy(c);
        var humans = OnlineTraining.findHumans(c);
        return (target >= 0 && target < humans.length) ? humans[target] : null;
    }

    static function restoreEntityHeroState(ent:Dynamic, hero:Dynamic, rune:UInt, costume:Dynamic,
            wep1:Dynamic, wep2:Dynamic, airFric:Dynamic, hdId:UInt, hdCostume:UInt, hdRune:UInt, hdWepSkins:UInt):Void {
        if (ent == null || hero == null) return;
        try ent.LoadHeroType(hero, rune) catch (_:Dynamic) {}
        ent.mCosmetic_RotationOffsetY = costume;
        ent.mWeaponSkin1 = wep1;
        ent.mWeaponSkin2 = wep2;
        ent.mAirFriction = airFric;
        try {
            var hdList:Dynamic = OnlineTraining.heroDataList(ent);
            var hd:Dynamic = hdList != null ? port.runtime.As3.index(hdList, 0) : null;
            if (hd != null) {
                hd.var_12111 = hdId;
                hd.mCostumeID = hdCostume;
                hd.mRuneIndex = hdRune;
                hd.mWeaponSkinValues = hdWepSkins;
            }
        } catch (_:Dynamic) {}
    }

    // Invoked right before GameCore restores a rollback snapshot at snapFrame.
    // SavedEntityState.ReadState loads stats from live Entity HeroType / mRuneIndex and
    // TrainingManager reads live ScreenTrainingMenu fields, so we revert any post-snapFrame
    // hero swaps and training settings before ReadState runs; onSimStep then re-applies them
    // at their exact execFrame during re-simulation.
    static function beforeRollback(c:Dynamic, snapFrame:Int):Void {
        if (c == null) return;
        if (c.mTrainingManager != null && tmSnapshots.exists(snapFrame)) {
            var tmSnap = tmSnapshots.get(snapFrame);
            var tm:Dynamic = c.mTrainingManager;
            tm.var_15339 = tmSnap.resetTime;
            tm.mbTrainingBotShouldJump = tmSnap.shouldJump;
            tm.mbTrainingBotShouldDodge = tmSnap.shouldDodge;
            tm.mbTrainingBotShouldAttack = tmSnap.shouldAttack;
        }
        if (swapHistory.length > 0) {
            var restoredTargets = new haxe.ds.IntMap<Bool>();
            for (rec in swapHistory) {
                if (rec.execFrame > snapFrame && !restoredTargets.exists(rec.target)) {
                    restoredTargets.set(rec.target, true);
                    var ent = resolveTargetEntity(c, rec.target);
                    restoreEntityHeroState(
                        ent, rec.prevHero, rec.prevRune, rec.prevCostume,
                        rec.prevWeaponSkin1, rec.prevWeaponSkin2, rec.prevAirFriction,
                        rec.prevHdId, rec.prevHdCostume, rec.prevHdRune, rec.prevHdWepSkins
                    );
                }
            }
        }
        if (settingHistory.length > 0) {
            var firstSnap:SettingSnapshot = null;
            for (s in settingHistory) {
                if (s.execFrame > snapFrame) {
                    firstSnap = s;
                    break;
                }
            }
            if (firstSnap != null) {
                var prevApplying = applyingRemote;
                var prevSuppress = OnlineTraining.suppressSave;
                applyingRemote = true;
                OnlineTraining.suppressSave = true;
                try {
                    var m:Dynamic = ScreenManager.screenTrainingMenu;
                    if (m != null) {
                        m.var_2848 = firstSnap.itemsOn;
                        m.var_3068 = firstSnap.botDmg;
                        m.var_2845 = firstSnap.dmgReset;
                        m.var_8162 = firstSnap.posReset;
                        m.var_11971 = firstSnap.resetMode;
                        m.var_1685 = firstSnap.botDiff;
                        m.var_13060 = firstSnap.botConst;
                        m.var_1079 = firstSnap.botDodge;
                        m.var_12820 = firstSnap.botJump;
                        m.var_10648 = firstSnap.botAtk;
                        try m.method_7868() catch (_:Dynamic) {}
                        try m.method_2229() catch (_:Dynamic) {}
                        try m.method_5041() catch (_:Dynamic) {}
                        try m.method_1050() catch (_:Dynamic) {}
                        try m.method_3680() catch (_:Dynamic) {}
                    }
                    DummyDrift.mode = cast firstSnap.driftMode;
                    DummyRecovery.mode = cast firstSnap.recoveryMode;
                    BotHumaniser.mode = cast firstSnap.humaniserMode;
                    BotHumaniser.playstyle = cast firstSnap.playstyleMode;
                    OnlineTraining.applyTeamFlags(c, firstSnap.teamDamage);
                } catch (_:Dynamic) {}
                applyingRemote = prevApplying;
                OnlineTraining.suppressSave = prevSuppress;
            }
        }
    }

    static function captureSettingSnapshot(execFrame:Int, senderSlot:Int, seq:Int):Void {
        for (s in settingHistory) {
            if (s.execFrame == execFrame && s.senderSlot == senderSlot && s.seq == seq) return;
        }
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var snap:SettingSnapshot = {
            execFrame: execFrame,
            senderSlot: senderSlot,
            seq: seq,
            itemsOn: port.runtime.As3.toBool(m.var_2848),
            botDmg: port.runtime.As3.toInt(m.var_3068),
            dmgReset: port.runtime.As3.toBool(m.var_2845),
            posReset: port.runtime.As3.toBool(m.var_8162),
            resetMode: port.runtime.As3.toBool(m.var_11971),
            botDiff: port.runtime.As3.toUInt(m.var_1685),
            botConst: port.runtime.As3.toUInt(m.var_13060),
            botDodge: port.runtime.As3.toUInt(m.var_1079),
            botJump: port.runtime.As3.toUInt(m.var_12820),
            botAtk: port.runtime.As3.toUInt(m.var_10648),
            driftMode: cast DummyDrift.mode,
            recoveryMode: cast DummyRecovery.mode,
            humaniserMode: cast BotHumaniser.mode,
            playstyleMode: cast BotHumaniser.playstyle,
            teamDamage: OnlineTraining.teamDamage
        };
        var idx = settingHistory.length;
        while (idx > 0) {
            var prev = settingHistory[idx - 1];
            if (prev.execFrame < execFrame) break;
            if (prev.execFrame == execFrame) {
                if (prev.senderSlot < senderSlot) break;
                if (prev.senderSlot == senderSlot && prev.seq <= seq) break;
            }
            idx--;
        }
        settingHistory.insert(idx, snap);
    }

    public static function pauseKey(core:Dynamic, keyName:String, held:Int):Bool {
        if (!usable) return false;
        var c = core != null ? core : OnlineTraining.core();
        switch (keyName) {
            case "F7":
                var next = !paused;
                P2PSession.scheduleCommand(c, CMD_PAUSE, next ? 1 : 0, 0, next ? -1 : 0);
                return true;
            case "F6":
                if (!paused) {
                    P2PSession.scheduleCommand(c, CMD_PAUSE, 1, 0, -1);
                } else {
                    P2PSession.scheduleCommand(c, CMD_STEP_FWD, held > 0 ? held : 1, 0, 0);
                }
                return true;
            case "F5":
                if (!paused) {
                    P2PSession.scheduleCommand(c, CMD_PAUSE, 1, 0, -1);
                } else {
                    P2PSession.scheduleCommand(c, CMD_STEP_BACK, held > 0 ? held : 1, 0, 0);
                }
                return true;
            default:
                return false;
        }
    }

    // Intercept deterministic training setting changes in ScreenTrainingMenu.method_2973.
    // Returns true if we took ownership (scheduled on both peers or blocked) and caller should skip local mutation.
    public static function onMenuChange(screen:Dynamic, rowObj:Dynamic, dir:Int):Bool {
        if (applyingRemote || !usable) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5222 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        if (idx == 0) {
            DummyDrift.show("Use F8 panel to change map in 2v2 Online Training", 2500);
            return true;
        }
        if (idx == 13) {
            DummyDrift.show("Control Mode stays Player in 2v2 Online Training", 2500);
            return true;
        }
        // Rows 4, 5, 16, 17, 23 only update their local menu selector in method_2973 and immediately
        // call method_602, where onMenuAction intercepts BOTH left/right AND confirm presses with
        // absolute values so peers can never drift.
        if (idx == 16 || idx == 17 || idx == 23) {
            return false;
        }
        // Sync shared gameplay settings: item spawn (12), bot AI/reactions/reset (18..22, 24..26)
        if (idx == 12 || (idx >= 18 && idx <= 22) || (idx >= 24 && idx <= 26)) {
            if (idx >= 18 && idx <= 22 && dir == 0) return true;
            var cur = pendingMenuVal.exists(idx) ? pendingMenuVal.get(idx) : readMenuField(screen, idx);
            var nextVal = stepMenuValue(idx, cur, dir);
            setPendingMenuVal(idx, nextVal);
            if (idx == 18) {
                try {
                    var diff = port.runtime.As3.toUInt(port.runtime.As3.index(ScreenTrainingMenu.BOT_ATTACK_LABELS, nextVal));
                    if (diff < 2 || (diff > 8 && (diff < 101 || diff > 104))) setPendingMenuVal(19, 0);
                } catch (_:Dynamic) {}
            }
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_SETTING, idx, dir, -1);
            if (idx == 18 || idx == 24 || idx == 25) {
                try screen.ForceUpdate() catch (_:Dynamic) {}
            }
            return true;
        }
        return false;
    }

    // Intercept immediate equip/damage actions in ScreenTrainingMenu.method_602
    // (Player_SpawnWeapon=4, Player_SpawnGadget=5, Bot_SpawnWeapon=16, Bot_SpawnGadget=17, Bot_SetDamage=23)
    // so both peers apply the exact absolute value at the same simulation frame inside onSimStep.
    public static function onMenuAction(screen:Dynamic, rowObj:Dynamic):Bool {
        if (applyingRemote || !usable) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5222 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        if (idx == 4 || idx == 5) {
            var isGadget = idx == 5 ? 1 : 0;
            var val = isGadget == 1
                ? port.runtime.As3.toInt(screen.mEquipItemPlayerIdx)
                : port.runtime.As3.toInt(screen.mPlayerWeaponSetting);
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_PLAYER_EQUIP, (OnlineTraining.localSlot << 8) | isGadget, val, -1);
            return true;
        }
        if (idx == 16 || idx == 17) {
            var isGadget = idx == 17 ? 1 : 0;
            var val = isGadget == 1
                ? port.runtime.As3.toInt(screen.mEquipItemBotIdx)
                : port.runtime.As3.toInt(screen.var_10869);
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_PLAYER_EQUIP, (2 << 8) | isGadget, val, -1);
            return true;
        }
        if (idx == 23) {
            var dmg = port.runtime.As3.toInt(screen.var_3068);
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_SETTING, idx | SETTING_ABS_FLAG, dmg, -1);
            return true;
        }
        return false;
    }

    static function sanitizeColorId(colId:Int):Int {
        try {
            if (colId >= 0 && colId < port.runtime.As3.toInt(ColorSchemeType.gColorSchemeById.length)
                && port.runtime.As3.index(ColorSchemeType.gColorSchemeById, colId) != null) {
                return colId;
            }
            return port.runtime.As3.toInt(ColorSchemeType.NO_COLOR_SCHEME.mColorSchemeID);
        } catch (_:Dynamic) {
            return 0;
        }
    }

    // Intercept pending hero/costume/color swaps when closing ScreenTrainingMenu (method_8867)
    // and broadcast them so both peers swap the exact entity, legend, costume, color, and stance together.
    public static function onMenuClose(m:Dynamic):Bool {
        if (applyingRemote || !usable || m == null) return false;
        var c = OnlineTraining.core();
        // Prevent mode/control switches from firing locally on close
        m.var_14330 = m.var_2440;
        m.var_2984 = m.var_1603;

        var pHero = port.runtime.As3.toInt(m.var_1121);
        var pCost = port.runtime.As3.toInt(m.var_3030);
        var pCol = port.runtime.As3.toInt(m.var_15268);
        var pHeroChanged = pHero != port.runtime.As3.toInt(m.var_4198);
        var pChanged = pHeroChanged
            || pCost != port.runtime.As3.toInt(m.var_6914)
            || pCol != port.runtime.As3.toInt(m.var_9191);
        if (pChanged) {
            if (pHero < 0) pHero = 0;
            if (pCost < 0) pCost = 0;
            var safeCol = sanitizeColorId(pCol);
            var rune = 0;
            try {
                if (pHeroChanged) {
                    var ht:Dynamic = port.runtime.As3.index(HeroType.var_10900, pHero);
                    var prof:Dynamic = c.mProfileManager.GetProfileNameByInputIndex(0);
                    var info:Dynamic = port.runtime.As3.imapGet(HeroType.var_2206, HeroType.method_5755(ht, null));
                    rune = port.runtime.As3.toInt(c.mProfileManager.GetRuneIndexForHeroAndScoringType(info, c.mGameSettings.mScoringType, prof));
                } else {
                    var localEnt = OnlineTraining.findLocalHuman(c);
                    if (localEnt != null) rune = port.runtime.As3.toInt(localEnt.mRuneIndex);
                }
            } catch (_:Dynamic) {}
            var a1 = ((rune & 0x0F) << 24) | ((OnlineTraining.localSlot & 0xFF) << 16) | (pHero & 0xFFFF);
            var a2 = ((pCost & 0xFFFF) << 16) | (safeCol & 0xFFFF);
            P2PSession.scheduleCommand(c, CMD_SWAP_HERO, a1, a2, -1);
            m.var_4198 = pHero;
            m.var_6914 = pCost;
            m.var_9191 = pCol;
        }

        var bHero = port.runtime.As3.toInt(m.var_15031);
        var bCost = port.runtime.As3.toInt(m.var_3737);
        var bChanged = bHero != port.runtime.As3.toInt(m.var_7895)
            || bCost != port.runtime.As3.toInt(m.var_15474);
        if (bChanged) {
            if (bHero < 0) bHero = 0;
            if (bCost < 0) bCost = 0;
            var a1 = (2 << 16) | (bHero & 0xFFFF);
            var a2 = (bCost & 0xFFFF) << 16;
            P2PSession.scheduleCommand(c, CMD_SWAP_HERO, a1, a2, -1);
            m.var_7895 = bHero;
            m.var_15474 = bCost;
        }
        return false;
    }

    public static function setTeamDamage(on:Bool):Void {
        if (usable) {
            pendingTeamDamage = on;
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_TEAM_DAMAGE, on ? 1 : 0, 0, -1);
        } else {
            OnlineTraining.applyTeamFlags(OnlineTraining.core(), on);
        }
        if ((!OnlineTraining.active || OnlineTraining.localSlot == 0) && onTeamDamageSaved != null) {
            onTeamDamageSaved(on);
        }
    }

    public static function setDrift(mode:Int):Void {
        if (usable && !applyingRemote) {
            pendingDrift = mode;
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_DRIFT, mode, 0, -1);
        }
    }

    public static function setRecovery(mode:Int):Void {
        if (usable && !applyingRemote) {
            pendingRecovery = mode;
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_RECOVERY, mode, 0, -1);
        }
    }

    public static function setHumaniser(mode:Int):Void {
        if (usable && !applyingRemote) {
            pendingHumaniser = mode;
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_HUMANISER, mode, 0, -1);
        }
    }

    public static function setPlaystyle(style:Int):Void {
        if (usable && !applyingRemote) {
            pendingPlaystyle = style;
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_PLAYSTYLE, style, 0, -1);
        }
    }

    static function refreshMenu():Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null || !port.runtime.As3.toBool(m.isActive)) return;
        try m.ForceUpdate() catch (_:Dynamic) {}
        try m.Refresh() catch (_:Dynamic) {}
    }

    static function findEnumByIndex(m:Dynamic, idx:Int):Dynamic {
        if (m == null) return null;
        var enums:Array<Dynamic> = m.var_15372;
        if (enums != null) {
            for (e in enums) {
                if (e != null && port.runtime.As3.toInt(e.index) == idx) return e;
            }
        }
        return null;
    }

    static function findRowByIndex(m:Dynamic, idx:Int):{row:Dynamic, real:Bool} {
        if (m == null) return {row: null, real: false};
        // Tabbed ScreenSettingsHub stores all rows in var_3110 (EnumValueMap) keyed by var_15372 enums;
        // var_2352 is null for tabbed menus like ScreenTrainingMenu.
        var e = findEnumByIndex(m, idx);
        if (e != null && m.var_3110 != null) {
            var row:Dynamic = port.runtime.As3.imapGet(m.var_3110, e);
            if (row != null) return {row: row, real: true};
        }
        var rows:Dynamic = m.var_2352;
        if (rows != null) {
            var len = port.runtime.As3.toInt(rows.length);
            for (i in 0...len) {
                var row:Dynamic = port.runtime.As3.index(rows, i);
                var re:Dynamic = row != null ? row.var_5222 : null;
                if (re != null && port.runtime.As3.toInt(re.index) == idx) return {row: row, real: true};
            }
        }
        // Remote peer has not opened ScreenTrainingMenu yet: pass a stub carrying var_5222 so
        // method_2973 / method_602 still apply the gameplay state cleanly.
        if (e != null) {
            var stub = new Class_709();
            stub.var_5222 = e;
            return {row: stub, real: false};
        }
        return {row: null, real: false};
    }

    static function applyControlCommand(cmdId:Int, arg1:Int, _arg2:Int):Void {
        var c = OnlineTraining.core();
        if (c == null) return;
        applyingRemote = true;
        try {
            switch (cmdId) {
                case CMD_PAUSE:
                    var want = arg1 != 0;
                    paused = want;
                    c.method_6352(want);
                    c.mbGameIsStepping = false;
                case CMD_STEP_FWD:
                    if (!paused) {
                        paused = true;
                        c.method_6352(true);
                    }
                    c.var_11291 = 1;
                case CMD_STEP_BACK:
                    if (!paused) {
                        paused = true;
                        c.method_6352(true);
                    }
                    c.var_11291 = -1;
            }
        } catch (e:Dynamic) {
            Platform.log("training sync ctrl " + cmdId + ": " + Std.string(e));
        }
        applyingRemote = false;
    }

    // Executes deterministic gameplay commands inside GameCore's per-frame simulation loop
    // at stepFrame == execFrame (with core.mServerTimeThisTick == execFrame * 16).
    static function applySimCommand(execFrame:Int, senderSlot:Int, seq:Int, cmdId:Int, arg1:Int, arg2:Int, isReplay:Bool):Void {
        var c = OnlineTraining.core();
        if (c == null) return;
        var prevApplying = applyingRemote;
        var prevSuppress = OnlineTraining.suppressSave;
        applyingRemote = true;
        OnlineTraining.suppressSave = isReplay || OnlineTraining.localSlot != 0 || senderSlot != OnlineTraining.localSlot;
        try {
            switch (cmdId) {
                case CMD_SETTING:
                    if (!isReplay) captureSettingSnapshot(execFrame, senderSlot, seq);
                    applyMenuSetting(c, arg1, arg2, isReplay);
                case CMD_TEAM_DAMAGE:
                    if (!isReplay) {
                        captureSettingSnapshot(execFrame, senderSlot, seq);
                        pendingTeamDamage = null;
                    }
                    var on = arg1 != 0;
                    OnlineTraining.applyTeamFlags(c, on);
                    if (!isReplay) {
                        DummyDrift.show("2v2 Team Damage: " + (on ? "ON" : "OFF"), 2200);
                        refreshMenu();
                    }
                case CMD_DRIFT:
                    if (!isReplay) {
                        captureSettingSnapshot(execFrame, senderSlot, seq);
                        pendingDrift = null;
                    }
                    DummyDrift.mode = cast arg1;
                    if (!isReplay) refreshMenu();
                case CMD_RECOVERY:
                    if (!isReplay) {
                        captureSettingSnapshot(execFrame, senderSlot, seq);
                        pendingRecovery = null;
                    }
                    DummyRecovery.mode = cast arg1;
                    if (!isReplay) refreshMenu();
                case CMD_HUMANISER:
                    if (!isReplay) {
                        captureSettingSnapshot(execFrame, senderSlot, seq);
                        pendingHumaniser = null;
                    }
                    BotHumaniser.mode = cast arg1;
                    if (!isReplay) refreshMenu();
                case CMD_PLAYSTYLE:
                    if (!isReplay) {
                        captureSettingSnapshot(execFrame, senderSlot, seq);
                        pendingPlaystyle = null;
                    }
                    BotHumaniser.playstyle = cast arg1;
                    if (!isReplay) refreshMenu();
                case CMD_PLAYER_EQUIP:
                    applyPlayerEquip(c, arg1, arg2, isReplay);
                case CMD_SWAP_HERO:
                    applySwapHero(c, execFrame, senderSlot, seq, arg1, arg2, isReplay);
            }
        } catch (e:Dynamic) {
            Platform.log("training sync sim " + cmdId + ": " + Std.string(e));
        }
        applyingRemote = prevApplying;
        OnlineTraining.suppressSave = prevSuppress;
    }

    static function applyMenuSetting(c:Dynamic, arg1:Int, arg2:Int, isReplay:Bool):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var isAbs = (arg1 & SETTING_ABS_FLAG) != 0;
        var idx = arg1 & 0xFFFF;
        var hit = findRowByIndex(m, idx);
        if (hit.row == null) return;

        if (isAbs && idx == 23) {
            m.var_3068 = arg2;
            try m.method_602(hit.row) catch (_:Dynamic) {}
        } else {
            try m.method_2973(hit.row, arg2) catch (_:Dynamic) {}
        }

        if (!isReplay) {
            clearPendingMenuVal(idx);
            if (idx == 18) clearPendingMenuVal(19);
        }

        if (!isReplay && hit.real && port.runtime.As3.toBool(m.isActive)) {
            try m.UpdateValuesFromExternalSource(hit.row) catch (_:Dynamic) {}
            try m.method_7548(hit.row) catch (_:Dynamic) {}
            refreshMenu();
        }
    }

    static function applyPlayerEquip(c:Dynamic, arg1:Int, val:Int, isReplay:Bool):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var slot = (arg1 >> 8) & 0xFF;
        var isGadget = (arg1 & 1) != 0;

        if (slot == 2) {
            var hit = findRowByIndex(m, isGadget ? 17 : 16);
            if (hit.row == null) return;
            if (isGadget) m.mEquipItemBotIdx = port.runtime.As3.toUInt(val);
            else m.var_10869 = port.runtime.As3.toUInt(val);
            try m.method_602(hit.row) catch (_:Dynamic) {}
            if (!isReplay && hit.real && port.runtime.As3.toBool(m.isActive)) {
                try m.UpdateValuesFromExternalSource(hit.row) catch (_:Dynamic) {}
                refreshMenu();
            }
            return;
        }

        var humans = OnlineTraining.findHumans(c);
        if (slot < 0 || slot >= humans.length) return;
        var targetEnt = humans[slot];
        var hit = findRowByIndex(m, isGadget ? 5 : 4);
        if (targetEnt == null || hit.row == null) return;

        var savedClient = c.mClientEnt;
        var savedVal = isGadget
            ? port.runtime.As3.toUInt(m.mEquipItemPlayerIdx)
            : port.runtime.As3.toUInt(m.mPlayerWeaponSetting);
        c.mClientEnt = targetEnt;
        if (isGadget) m.mEquipItemPlayerIdx = port.runtime.As3.toUInt(val);
        else m.mPlayerWeaponSetting = port.runtime.As3.toUInt(val);
        try m.method_602(hit.row) catch (_:Dynamic) {}
        c.mClientEnt = savedClient;
        if (slot != OnlineTraining.localSlot) {
            if (isGadget) m.mEquipItemPlayerIdx = savedVal;
            else m.mPlayerWeaponSetting = savedVal;
        }
    }

    static function clearEquipped(ent:Dynamic):Void {
        var cs:Dynamic = OnlineTraining.combatState(ent);
        if (cs == null) return;
        if (cs.mEquippedItem != null) {
            try cs.mEquippedItem.DestroyItemData() catch (_:Dynamic) {}
            cs.mEquippedItem = null;
        }
    }

    static function findSwapRecord(execFrame:Int, senderSlot:Int, seq:Int):Null<SwapRecord> {
        for (rec in swapHistory) {
            if (rec.execFrame == execFrame && rec.senderSlot == senderSlot && rec.seq == seq) {
                return rec;
            }
        }
        return null;
    }

    static function insertSwapRecord(rec:SwapRecord):Void {
        var idx = swapHistory.length;
        while (idx > 0) {
            var prev = swapHistory[idx - 1];
            if (prev.execFrame < rec.execFrame) break;
            if (prev.execFrame == rec.execFrame) {
                if (prev.senderSlot < rec.senderSlot) break;
                if (prev.senderSlot == rec.senderSlot && prev.seq <= rec.seq) break;
            }
            idx--;
        }
        swapHistory.insert(idx, rec);
    }

    static function applySwapHero(c:Dynamic, execFrame:Int, senderSlot:Int, seq:Int, arg1:Int, arg2:Int, isReplay:Bool):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var rune = (arg1 >>> 24) & 0x0F;
        var target = (arg1 >> 16) & 0xFF;
        var heroIdx = arg1 & 0xFFFF;
        var costIdx = (arg2 >>> 16) & 0xFFFF;
        var colId = sanitizeColorId(arg2 & 0xFFFF);

        var targetEnt = resolveTargetEntity(c, target);
        if (targetEnt == null) return;

        // Fast deterministic rollback replay path: avoids reloading sound banks or dumping
        // render caches while reproducing the exact entity/combat state at execFrame.
        if (isReplay) {
            var rec = findSwapRecord(execFrame, senderSlot, seq);
            if (rec != null) {
                if (rec.heroChanged) clearEquipped(targetEnt);
                restoreEntityHeroState(
                    targetEnt, rec.newHero, rec.newRune, rec.newCostume,
                    rec.newWeaponSkin1, rec.newWeaponSkin2, rec.newAirFriction,
                    rec.newHdId, rec.newHdCostume, rec.newHdRune, rec.newHdWepSkins
                );
                var recCs:Dynamic = OnlineTraining.combatState(targetEnt);
                if (rec.hasTransform && recCs != null) {
                    recCs.var_10873 = port.runtime.As3.toUInt(1);
                }
                try targetEnt.ResetGfxType() catch (_:Dynamic) {}
                return;
            }
        }

        var heroCount = port.runtime.As3.toInt(HeroType.var_10900.length);
        if (heroIdx < 0 || heroIdx >= heroCount) heroIdx = 0;
        var htCheck:Dynamic = port.runtime.As3.index(HeroType.var_10900, heroIdx);
        if (htCheck == null) return;
        var costCount = htCheck.mCostumes != null ? port.runtime.As3.toInt(htCheck.mCostumes.length) : 0;
        if (costCount <= 0 || costIdx < 0 || costIdx >= costCount) costIdx = 0;

        // Capture pre-swap state BEFORE mutating targetEnt so a rollback to snapFrame < execFrame
        // can restore the exact pre-swap HeroType/rune prior to SavedEntityState.ReadState.
        var prevRune:UInt = port.runtime.As3.toUInt(targetEnt.mRuneIndex);
        var prevCostume:Dynamic = targetEnt.mCosmetic_RotationOffsetY;
        var prevWeaponSkin1:Dynamic = targetEnt.mWeaponSkin1;
        var prevWeaponSkin2:Dynamic = targetEnt.mWeaponSkin2;
        var prevAirFriction:Dynamic = targetEnt.mAirFriction;
        var prevHdId:UInt = 0;
        var prevHdCostume:UInt = 0;
        var prevHdRune:UInt = 0;
        var prevHdWepSkins:UInt = 0;
        try {
            var oldHdList:Dynamic = OnlineTraining.heroDataList(targetEnt);
            var oldHd:Dynamic = oldHdList != null ? port.runtime.As3.index(oldHdList, 0) : null;
            if (oldHd != null) {
                prevHdId = port.runtime.As3.toUInt(oldHd.var_12111);
                prevHdCostume = port.runtime.As3.toUInt(oldHd.mCostumeID);
                prevHdRune = port.runtime.As3.toUInt(oldHd.mRuneIndex);
                prevHdWepSkins = port.runtime.As3.toUInt(oldHd.mWeaponSkinValues);
            }
        } catch (_:Dynamic) {}
        var prevHero:Dynamic = null;
        try {
            var prevHeroId = Std.int(prevHdId) & 0xFFFF;
            if (prevHeroId > 0) prevHero = port.runtime.As3.index(HeroType.gHeroTypesByID, prevHeroId);
        } catch (_:Dynamic) {}

        var newHeroId = port.runtime.As3.toInt(HeroType.method_5755(htCheck, null)) & 0xFFFF;
        var heroChanged = (Std.int(prevHdId) & 0xFFFF) != newHeroId;
        var hasTransform = htCheck.var_7475 != null;

        // ScreenTrainingMenu.method_8867 calls LevelType.GetLevelByName(mPrevLevelName) right before
        // reloading sound banks; if mPrevLevelName is null (never set outside Timed mode or on a peer
        // that never opened the menu), GetLevelByName throws Null access and leaves all banks unloaded.
        if (m.mPrevLevelName == null || port.runtime.As3.coerceString(m.mPrevLevelName) == "") {
            var lvName:String = null;
            try lvName = port.runtime.As3.coerceString(c.var_14991.mLevelType.mLevelName) catch (_:Dynamic) {}
            m.mPrevLevelName = (lvName != null && lvName != "") ? lvName : "SmallBrawlhaven";
        }

        var savedClient = c.mClientEnt;
        var sPH = m.var_1121; var sPC = m.var_3030; var sPCol = m.var_15268;
        var sPOH = m.var_4198; var sPOC = m.var_6914; var sPOCol = m.var_9191;
        var sBH = m.var_15031; var sBC = m.var_3737;
        var sBOH = m.var_7895; var sBOC = m.var_15474;

        // Guard mode/control diffs if the remote peer has never opened ScreenTrainingMenu yet
        m.var_2440 = m.var_14330;
        m.var_1603 = m.var_2984;

        if (target == 2) {
            m.var_4198 = m.var_1121; m.var_6914 = m.var_3030; m.var_9191 = m.var_15268;
            m.var_15031 = heroIdx; m.var_3737 = costIdx;
            m.var_7895 = -1; m.var_15474 = -1;
        } else {
            c.mClientEnt = targetEnt;
            m.var_7895 = m.var_15031; m.var_15474 = m.var_3737;
            m.var_1121 = heroIdx; m.var_3030 = costIdx; m.var_15268 = colId;
            m.var_4198 = -1; m.var_6914 = -1; m.var_9191 = -1;
        }

        var swapFailed = false;
        try m.method_8867() catch (e:Dynamic) {
            swapFailed = true;
            Platform.log("training sync swap hero: " + Std.string(e) + haxe.CallStack.toString(haxe.CallStack.exceptionStack()));
        }

        // Always guarantee sound banks are reloaded even if method_8867 threw partway through
        if (swapFailed) {
            try {
                var ents:Dynamic = c.mEntities;
                var n = port.runtime.As3.toInt(ents.length);
                for (i in 0...n) {
                    var ent:Dynamic = port.runtime.As3.index(ents, i);
                    if (ent != null) ent.method_4764(false);
                }
            } catch (_:Dynamic) {}
        }

        // Enforce identical stance (rune), weapon clear, and transform/seq state on both peers
        // regardless of local profile saved stances or partial method_8867 failures.
        if (heroChanged) {
            clearEquipped(targetEnt);
        }
        try {
            targetEnt.LoadHeroType(htCheck, port.runtime.As3.toUInt(rune));
            var applyCs:Dynamic = OnlineTraining.combatState(targetEnt);
            if (hasTransform && applyCs != null) {
                applyCs.var_10873 = port.runtime.As3.toUInt(1);
            }
            if (swapFailed) {
                targetEnt.ResetGfxType();
            } else if (targetEnt.mGfx != null && targetEnt.mGfx.mSeq != null) {
                targetEnt.mGfx.mSeq.mEnvironmentalRunScale = targetEnt.mAnimSpeed;
            }
            var hdList:Dynamic = OnlineTraining.heroDataList(targetEnt);
            var hd:Dynamic = hdList != null ? port.runtime.As3.index(hdList, 0) : null;
            if (hd != null) {
                hd.var_12111 = HeroType.method_2114(htCheck.var_12455, 0);
                hd.mRuneIndex = port.runtime.As3.toUInt(rune);
            }
        } catch (_:Dynamic) {}

        var newHdId:UInt = 0;
        var newHdCostume:UInt = 0;
        var newHdRune:UInt = port.runtime.As3.toUInt(rune);
        var newHdWepSkins:UInt = 0;
        try {
            var curHdList:Dynamic = OnlineTraining.heroDataList(targetEnt);
            var curHd:Dynamic = curHdList != null ? port.runtime.As3.index(curHdList, 0) : null;
            if (curHd != null) {
                newHdId = port.runtime.As3.toUInt(curHd.var_12111);
                newHdCostume = port.runtime.As3.toUInt(curHd.mCostumeID);
                newHdRune = port.runtime.As3.toUInt(curHd.mRuneIndex);
                newHdWepSkins = port.runtime.As3.toUInt(curHd.mWeaponSkinValues);
            }
        } catch (_:Dynamic) {}

        if (findSwapRecord(execFrame, senderSlot, seq) == null) {
            insertSwapRecord({
                execFrame: execFrame,
                senderSlot: senderSlot,
                seq: seq,
                target: target,
                heroChanged: heroChanged,
                hasTransform: hasTransform,
                prevHero: prevHero,
                prevRune: prevRune,
                prevCostume: prevCostume,
                prevWeaponSkin1: prevWeaponSkin1,
                prevWeaponSkin2: prevWeaponSkin2,
                prevAirFriction: prevAirFriction,
                prevHdId: prevHdId,
                prevHdCostume: prevHdCostume,
                prevHdRune: prevHdRune,
                prevHdWepSkins: prevHdWepSkins,
                newHero: htCheck,
                newRune: port.runtime.As3.toUInt(rune),
                newCostume: targetEnt.mCosmetic_RotationOffsetY,
                newWeaponSkin1: targetEnt.mWeaponSkin1,
                newWeaponSkin2: targetEnt.mWeaponSkin2,
                newAirFriction: targetEnt.mAirFriction,
                newHdId: newHdId,
                newHdCostume: newHdCostume,
                newHdRune: newHdRune,
                newHdWepSkins: newHdWepSkins
            });
        }

        c.mClientEnt = savedClient;
        if (target == 2) {
            m.var_1121 = sPH; m.var_3030 = sPC; m.var_15268 = sPCol;
            m.var_4198 = sPOH; m.var_6914 = sPOC; m.var_9191 = sPOCol;
            m.var_15031 = heroIdx; m.var_3737 = costIdx;
            m.var_7895 = heroIdx; m.var_15474 = costIdx;
        } else if (target == OnlineTraining.localSlot) {
            m.var_1121 = heroIdx; m.var_3030 = costIdx; m.var_15268 = colId;
            m.var_4198 = heroIdx; m.var_6914 = costIdx; m.var_9191 = colId;
            m.var_15031 = sBH; m.var_3737 = sBC; m.var_7895 = sBOH; m.var_15474 = sBOC;
        } else {
            m.var_1121 = sPH; m.var_3030 = sPC; m.var_15268 = sPCol;
            m.var_4198 = sPOH; m.var_6914 = sPOC; m.var_9191 = sPOCol;
            m.var_15031 = sBH; m.var_3737 = sBC; m.var_7895 = sBOH; m.var_15474 = sBOC;
        }
        refreshMenu();
    }
}
