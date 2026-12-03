package bh.platform.net;

import bh.platform.DummyDrift;
import bh.platform.DummyRecovery;
import bh.platform.OnlineTraining;
import bh.platform.Platform;

private typedef ReplayAction = {
    frame:Int,
    key:String,
    fn:Void->Void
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

    public static var paused:Bool = false;
    public static var usable(get, never):Bool;
    static var applyingRemote:Bool = false;
    static var replayActions:Array<ReplayAction> = [];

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
        replayActions = [];
    }

    static function recordReplay(c:Dynamic, key:String, fn:Void->Void):Void {
        var curF = P2PSession.currentFrame(c);
        var applyF = paused ? curF + 1 : curF;
        if (key != "") {
            for (a in replayActions) {
                if (a.frame == applyF && a.key == key) {
                    a.fn = fn;
                    return;
                }
            }
        }
        replayActions.push({frame: applyF, key: key, fn: fn});
    }

    // Called from GameCore's per-frame simulation loop right before snapshot/tick for simTime.
    // Replays entity-mutating commands (Set Damage, Give Weapon/Gadget, Hero Swap unequip)
    // whenever a rollback restores a pre-command snapshot so state is never wiped on rollback.
    public static function onSimStep(core:Dynamic, simTime:UInt):Void {
        if (replayActions.length == 0 || !OnlineTraining.active) return;
        var stepFrame = Std.int(simTime) >> 4;
        if (port.runtime.As3.toBool(core.mbDoRollback)) {
            var snapFrame = (Std.int(port.runtime.As3.toUInt(core.mServerTimeRollback)) >> 4) + 1;
            var savedTick = core.mServerTimeThisTick;
            var prevApplying = applyingRemote;
            applyingRemote = true;
            core.mServerTimeThisTick = simTime;
            for (a in replayActions) {
                if (a.frame == stepFrame && a.frame > snapFrame) {
                    try a.fn() catch (_:Dynamic) {}
                }
            }
            core.mServerTimeThisTick = savedTick;
            applyingRemote = prevApplying;
        }
        var curF = P2PSession.currentFrame(core);
        if (curF > 40 && replayActions[0].frame < curF - 40) {
            var cutoff = curF - 40;
            replayActions = replayActions.filter(a -> a.frame >= cutoff);
        }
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
    // Returns true if we took ownership (scheduled on both peers or blocked) and caller should skip local mutation.
    public static function onMenuChange(screen:Dynamic, rowObj:Dynamic, dir:Int):Bool {
        if (applyingRemote || !usable) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5193 : null;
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
        // Sync shared gameplay settings: item spawn (12), bot weapon/gadget (16,17), bot AI/reactions/damage/reset (18..26)
        if (idx == 12 || (idx >= 16 && idx <= 26)) {
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_SETTING, idx, dir, paused ? 0 : 2);
            return true;
        }
        return false;
    }

    // Intercept immediate player equip actions in ScreenTrainingMenu.method_599 (Player_SpawnWeapon=4, Player_SpawnGadget=5)
    // so both peers equip the exact weapon/gadget on the right human slot at the same frame.
    public static function onMenuAction(screen:Dynamic, rowObj:Dynamic):Bool {
        if (applyingRemote || !usable) return false;
        var e:Dynamic = rowObj != null ? rowObj.var_5193 : null;
        if (e == null) return false;
        var idx = port.runtime.As3.toInt(e.index);
        if (idx == 4 || idx == 5) {
            var isGadget = idx == 5 ? 1 : 0;
            var val = isGadget == 1
                ? port.runtime.As3.toInt(screen.mEquipItemPlayerIdx)
                : port.runtime.As3.toInt(screen.mPlayerWeaponSetting);
            P2PSession.scheduleCommand(OnlineTraining.core(), CMD_PLAYER_EQUIP, (OnlineTraining.localSlot << 8) | isGadget, val, paused ? 0 : 2);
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

    // Intercept pending hero/costume/color swaps when closing ScreenTrainingMenu (method_8833)
    // and broadcast them so both peers swap the exact entity, legend, costume, color, and stance together.
    public static function onMenuClose(m:Dynamic):Bool {
        if (applyingRemote || !usable || m == null) return false;
        var c = OnlineTraining.core();
        // Prevent mode/control switches from firing locally on close
        m.var_14251 = m.var_2428;
        m.var_2972 = m.var_1595;

        var pHero = port.runtime.As3.toInt(m.var_1117);
        var pCost = port.runtime.As3.toInt(m.var_3018);
        var pCol = port.runtime.As3.toInt(m.var_15184);
        var pChanged = pHero != port.runtime.As3.toInt(m.var_4174)
            || pCost != port.runtime.As3.toInt(m.var_6884)
            || pCol != port.runtime.As3.toInt(m.var_9145);
        if (pChanged) {
            if (pHero < 0) pHero = 0;
            if (pCost < 0) pCost = 0;
            var safeCol = sanitizeColorId(pCol);
            var rune = 0;
            try {
                var ht:Dynamic = port.runtime.As3.index(HeroType.var_10844, pHero);
                var prof:Dynamic = c.mProfileManager.GetProfileNameByInputIndex(0);
                var info:Dynamic = port.runtime.As3.imapGet(HeroType.var_2197, HeroType.method_5732(ht, null));
                rune = port.runtime.As3.toInt(c.mProfileManager.GetRuneIndexForHeroAndScoringType(info, c.mGameSettings.mScoringType, prof));
            } catch (_:Dynamic) {}
            var a1 = ((rune & 0x0F) << 24) | ((OnlineTraining.localSlot & 0xFF) << 16) | (pHero & 0xFFFF);
            var a2 = ((pCost & 0xFFFF) << 16) | (safeCol & 0xFFFF);
            P2PSession.scheduleCommand(c, CMD_SWAP_HERO, a1, a2, paused ? 0 : 2);
            m.var_4174 = pHero;
            m.var_6884 = pCost;
            m.var_9145 = pCol;
        }

        var bHero = port.runtime.As3.toInt(m.var_14948);
        var bCost = port.runtime.As3.toInt(m.var_3717);
        var bChanged = bHero != port.runtime.As3.toInt(m.var_7862)
            || bCost != port.runtime.As3.toInt(m.var_15390);
        if (bChanged) {
            if (bHero < 0) bHero = 0;
            if (bCost < 0) bCost = 0;
            var a1 = (2 << 16) | (bHero & 0xFFFF);
            var a2 = (bCost & 0xFFFF) << 16;
            P2PSession.scheduleCommand(c, CMD_SWAP_HERO, a1, a2, paused ? 0 : 2);
            m.var_7862 = bHero;
            m.var_15390 = bCost;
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

    static function refreshMenu():Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null || !port.runtime.As3.toBool(m.isActive)) return;
        try m.ForceUpdate() catch (_:Dynamic) {}
        try m.Refresh() catch (_:Dynamic) {}
    }

    static function findEnumByIndex(m:Dynamic, idx:Int):Dynamic {
        if (m == null) return null;
        var enums:Array<Dynamic> = m.var_15288;
        if (enums != null) {
            for (e in enums) {
                if (e != null && port.runtime.As3.toInt(e.index) == idx) return e;
            }
        }
        return null;
    }

    static function findRowByIndex(m:Dynamic, idx:Int):{row:Dynamic, real:Bool} {
        if (m == null) return {row: null, real: false};
        // Tabbed ScreenSettingsHub stores all rows in var_3096 (EnumValueMap) keyed by var_15288 enums;
        // var_2341 is null for tabbed menus like ScreenTrainingMenu.
        var e = findEnumByIndex(m, idx);
        if (e != null && m.var_3096 != null) {
            var row:Dynamic = port.runtime.As3.imapGet(m.var_3096, e);
            if (row != null) return {row: row, real: true};
        }
        var rows:Dynamic = m.var_2341;
        if (rows != null) {
            var len = port.runtime.As3.toInt(rows.length);
            for (i in 0...len) {
                var row:Dynamic = port.runtime.As3.index(rows, i);
                var re:Dynamic = row != null ? row.var_5193 : null;
                if (re != null && port.runtime.As3.toInt(re.index) == idx) return {row: row, real: true};
            }
        }
        // Remote peer has not opened ScreenTrainingMenu yet: pass a stub carrying var_5193 so
        // method_2960 / method_599 still apply the gameplay state cleanly.
        if (e != null) {
            var stub = new Class_704();
            stub.var_5193 = e;
            return {row: stub, real: false};
        }
        return {row: null, real: false};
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
                    applyMenuSetting(c, arg1, arg2);
                case CMD_TEAM_DAMAGE:
                    var on = arg1 != 0;
                    OnlineTraining.applyTeamFlags(c, on);
                    DummyDrift.show("2v2 Team Damage: " + (on ? "ON" : "OFF"), 2200);
                    refreshMenu();
                case CMD_DRIFT:
                    DummyDrift.mode = cast arg1;
                    refreshMenu();
                case CMD_RECOVERY:
                    DummyRecovery.mode = cast arg1;
                    refreshMenu();
                case CMD_PLAYER_EQUIP:
                    applyPlayerEquip(c, arg1, arg2, true);
                case CMD_SWAP_HERO:
                    applySwapHero(c, arg1, arg2);
            }
        } catch (e:Dynamic) {
            Platform.log("training sync cmd " + cmdId + ": " + Std.string(e));
        }
        applyingRemote = false;
    }

    static function applyMenuSetting(c:Dynamic, idx:Int, dir:Int):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var hit = findRowByIndex(m, idx);
        if (hit.row == null) return;
        try m.method_2960(hit.row, dir) catch (_:Dynamic) {}
        // Record rollback-safe replay for entity-mutating bot actions (weapon/gadget/damage)
        if (idx == 23) {
            var dmg = port.runtime.As3.toInt(m.var_3054);
            recordReplay(c, "botDmg", function():Void {
                var sm:Dynamic = ScreenManager.screenTrainingMenu;
                if (sm == null) return;
                var prev = sm.var_3054;
                sm.var_3054 = dmg;
                var h = findRowByIndex(sm, 23);
                if (h.row != null) try sm.method_599(h.row) catch (_:Dynamic) {}
                sm.var_3054 = prev;
            });
        } else if (idx == 16) {
            var w = port.runtime.As3.toUInt(m.var_10813);
            recordReplay(c, "botEquip", function():Void {
                var sm:Dynamic = ScreenManager.screenTrainingMenu;
                if (sm == null) return;
                var prev = sm.var_10813;
                sm.var_10813 = w;
                var h = findRowByIndex(sm, 16);
                if (h.row != null) try sm.method_599(h.row) catch (_:Dynamic) {}
                sm.var_10813 = prev;
            });
        } else if (idx == 17) {
            var g = port.runtime.As3.toUInt(m.mEquipItemBotIdx);
            recordReplay(c, "botEquip", function():Void {
                var sm:Dynamic = ScreenManager.screenTrainingMenu;
                if (sm == null) return;
                var prev = sm.mEquipItemBotIdx;
                sm.mEquipItemBotIdx = g;
                var h = findRowByIndex(sm, 17);
                if (h.row != null) try sm.method_599(h.row) catch (_:Dynamic) {}
                sm.mEquipItemBotIdx = prev;
            });
        }
        if (hit.real && port.runtime.As3.toBool(m.isActive)) {
            try m.UpdateValuesFromExternalSource(hit.row) catch (_:Dynamic) {}
            try m.method_7520(hit.row) catch (_:Dynamic) {}
            refreshMenu();
        }
    }

    static function applyPlayerEquip(c:Dynamic, arg1:Int, val:Int, shouldRecord:Bool):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var slot = (arg1 >> 8) & 0xFF;
        var isGadget = (arg1 & 1) != 0;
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
        try m.method_599(hit.row) catch (_:Dynamic) {}
        c.mClientEnt = savedClient;
        if (slot != OnlineTraining.localSlot) {
            if (isGadget) m.mEquipItemPlayerIdx = savedVal;
            else m.mPlayerWeaponSetting = savedVal;
        }
        if (shouldRecord) {
            recordReplay(c, "pEquip_" + slot, function():Void applyPlayerEquip(c, arg1, val, false));
        }
    }

    static function clearEquipped(ent:Dynamic):Void {
        if (ent == null || ent.mCombatBroadcast == null) return;
        if (ent.mCombatBroadcast.mEquippedItem != null) {
            try ent.mCombatBroadcast.mEquippedItem.DestroyItemData() catch (_:Dynamic) {}
            ent.mCombatBroadcast.mEquippedItem = null;
        }
    }

    static function applySwapHero(c:Dynamic, arg1:Int, arg2:Int):Void {
        var m:Dynamic = ScreenManager.screenTrainingMenu;
        if (m == null) return;
        var rune = (arg1 >>> 24) & 0x0F;
        var target = (arg1 >> 16) & 0xFF;
        var heroIdx = arg1 & 0xFFFF;
        var costIdx = (arg2 >>> 16) & 0xFFFF;
        var colId = sanitizeColorId(arg2 & 0xFFFF);

        var heroCount = port.runtime.As3.toInt(HeroType.var_10844.length);
        if (heroIdx < 0 || heroIdx >= heroCount) heroIdx = 0;
        var htCheck:Dynamic = port.runtime.As3.index(HeroType.var_10844, heroIdx);
        if (htCheck == null) return;
        var costCount = htCheck.mCostumes != null ? port.runtime.As3.toInt(htCheck.mCostumes.length) : 0;
        if (costCount <= 0 || costIdx < 0 || costIdx >= costCount) costIdx = 0;

        // ScreenTrainingMenu.method_8833 calls LevelType.GetLevelByName(mPrevLevelName) right before
        // reloading sound banks; if mPrevLevelName is null (never set outside Timed mode or on a peer
        // that never opened the menu), GetLevelByName throws Null access and leaves all banks unloaded.
        if (m.mPrevLevelName == null || port.runtime.As3.coerceString(m.mPrevLevelName) == "") {
            var lvName:String = null;
            try lvName = port.runtime.As3.coerceString(c.var_14909.mLevelType.mLevelName) catch (_:Dynamic) {}
            m.mPrevLevelName = (lvName != null && lvName != "") ? lvName : "SmallBrawlhaven";
        }

        var savedClient = c.mClientEnt;
        var sPH = m.var_1117; var sPC = m.var_3018; var sPCol = m.var_15184;
        var sPOH = m.var_4174; var sPOC = m.var_6884; var sPOCol = m.var_9145;
        var sBH = m.var_14948; var sBC = m.var_3717;
        var sBOH = m.var_7862; var sBOC = m.var_15390;

        // Guard mode/control diffs if the remote peer has never opened ScreenTrainingMenu yet
        m.var_2428 = m.var_14251;
        m.var_1595 = m.var_2972;

        var targetEnt:Dynamic = null;
        if (target == 2) {
            targetEnt = OnlineTraining.findDummy(c);
            m.var_4174 = m.var_1117; m.var_6884 = m.var_3018; m.var_9145 = m.var_15184;
            m.var_14948 = heroIdx; m.var_3717 = costIdx;
            m.var_7862 = -1; m.var_15390 = -1;
        } else {
            var humans = OnlineTraining.findHumans(c);
            if (target < 0 || target >= humans.length) return;
            targetEnt = humans[target];
            c.mClientEnt = targetEnt;
            m.var_7862 = m.var_14948; m.var_15390 = m.var_3717;
            m.var_1117 = heroIdx; m.var_3018 = costIdx; m.var_15184 = colId;
            m.var_4174 = -1; m.var_6884 = -1; m.var_9145 = -1;
        }

        // Track whether the legend itself changed (costume/color-only swaps keep current weapon)
        var oldHeroId = 0;
        try {
            var oldHd:Dynamic = port.runtime.As3.index(targetEnt.mHeroDataList, 0);
            if (oldHd != null) oldHeroId = port.runtime.As3.toInt(oldHd.var_12052) & 0xFFFF;
        } catch (_:Dynamic) {}
        var newHeroId = port.runtime.As3.toInt(HeroType.method_5732(htCheck, null)) & 0xFFFF;
        var heroChanged = oldHeroId != newHeroId;

        var swapFailed = false;
        try m.method_8833() catch (e:Dynamic) {
            swapFailed = true;
            Platform.log("training sync swap hero: " + Std.string(e) + haxe.CallStack.toString(haxe.CallStack.exceptionStack()));
        }

        // Always guarantee sound banks are reloaded even if method_8833 threw partway through
        if (swapFailed) {
            try {
                var ents:Dynamic = c.mEntities;
                var n = port.runtime.As3.toInt(ents.length);
                for (i in 0...n) {
                    var ent:Dynamic = port.runtime.As3.index(ents, i);
                    if (ent != null) ent.method_4745(false);
                }
            } catch (_:Dynamic) {}
        }

        // Enforce identical stance (rune) on both peers regardless of local profile saved stances,
        // and guarantee weapon clear persists across any rollback right after unpausing.
        if (targetEnt != null) {
            if (heroChanged) {
                clearEquipped(targetEnt);
                recordReplay(c, "swapClear_" + target, function():Void clearEquipped(targetEnt));
            }
            try {
                targetEnt.LoadHeroType(htCheck, port.runtime.As3.toUInt(rune));
                var hd:Dynamic = port.runtime.As3.index(targetEnt.mHeroDataList, 0);
                if (hd != null) hd.mRuneIndex = port.runtime.As3.toUInt(rune);
            } catch (_:Dynamic) {}
        }

        c.mClientEnt = savedClient;
        if (target == 2) {
            m.var_1117 = sPH; m.var_3018 = sPC; m.var_15184 = sPCol;
            m.var_4174 = sPOH; m.var_6884 = sPOC; m.var_9145 = sPOCol;
            m.var_14948 = heroIdx; m.var_3717 = costIdx;
            m.var_7862 = heroIdx; m.var_15390 = costIdx;
        } else if (target == OnlineTraining.localSlot) {
            m.var_1117 = heroIdx; m.var_3018 = costIdx; m.var_15184 = colId;
            m.var_4174 = heroIdx; m.var_6884 = costIdx; m.var_9145 = colId;
            m.var_14948 = sBH; m.var_3717 = sBC; m.var_7862 = sBOH; m.var_15390 = sBOC;
        } else {
            m.var_1117 = sPH; m.var_3018 = sPC; m.var_15184 = sPCol;
            m.var_4174 = sPOH; m.var_6884 = sPOC; m.var_9145 = sPOCol;
            m.var_14948 = sBH; m.var_3717 = sBC; m.var_7862 = sBOH; m.var_15390 = sBOC;
        }
        refreshMenu();
    }
}
