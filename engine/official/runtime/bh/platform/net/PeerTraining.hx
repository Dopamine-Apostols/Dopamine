package bh.platform.net;

import bh.platform.OnlineTraining;
import bh.platform.Platform;

// Record layout per player: [kind(2=human,3=bot), heroId, costumeId, colorId, weaponSkinValues, runeIndex, name, team]
class PeerTraining {
    static var pendingSeedVal:Null<UInt> = null;
    static var offlineUserId:Int = 0;
    static var lastRecords:Array<Dynamic> = [];

    public static function takeSeed():Dynamic {
        if (pendingSeedVal == null) return null;
        var s = pendingSeedVal;
        pendingSeedVal = null;
        return s;
    }

    public static function offlineId(id:Int):Void {
        offlineUserId = id;
    }

    public static function myId():Int {
        var c = OnlineTraining.core();
        if (c != null) {
            var uid = port.runtime.As3.toInt(c.mUncappedVelocityY);
            if (uid > 0) return uid;
        }
        return offlineUserId > 0 ? offlineUserId : 1;
    }

    public static function inMatch():Bool {
        var c = OnlineTraining.core();
        if (c == null) return false;
        var gs:UInt = port.runtime.As3.toUInt(c.gameState);
        var ms:UInt = port.runtime.As3.toUInt(c.mGameState);
        if (ms == 8) return false;
        var hasEnts = c.mEntities != null && port.runtime.As3.toInt(c.mEntities.length) > 0;
        return (gs == Platform.MATCH_RUNNING || gs == 3) && hasEnts;
    }

    public static function notReady():Null<String> {
        var c = OnlineTraining.core();
        if (c == null) return "game is still starting";
        var s:UInt = port.runtime.As3.toUInt(c.mGameState);
        if ((s & (4 | 2 | 4194304)) != 0) return "you are in an online match";
        if ((s & (1024 | 2048 | 8192)) != 0) return "close the replay first";
        if ((s & (262144 | 524288)) != 0) return "stop spectating first";
        if ((s & 16) != 0) return "leave the matchmaking queue first";
        if ((s & 1) != 0) return "game is still loading";
        if (c.mCustomGameData == null || c.mGameSettings == null) return "lobby data not ready";
        if (GameModeType.GAMEMODE_TRAINING == null) return "game data still loading";
        return null;
    }

    static function defaultLevel():Dynamic {
        for (name in ["SmallBrawlhaven", "BrawlhavenSmall"]) {
            var lv:Dynamic = try LevelType.GetLevelByName(name) catch (_:Dynamic) null;
            if (lv != null) return lv;
        }
        try {
            var list:Dynamic = LevelType.gLevelList;
            if (list != null) {
                var len = port.runtime.As3.toInt(list.length);
                for (i in 0...len) {
                    var lv:Dynamic = port.runtime.As3.index(list, i);
                    if (lv == null) continue;
                    var disp:String = port.runtime.As3.coerceString(lv.mDisplayName);
                    if (disp != null && disp.toLowerCase() == "small brawlhaven") return lv;
                }
                for (i in 0...len) {
                    var lv:Dynamic = port.runtime.As3.index(list, i);
                    if (lv == null) continue;
                    var raw:String = port.runtime.As3.coerceString(lv.mLevelName);
                    if (raw != null && raw.toLowerCase().indexOf("small") >= 0 && raw.toLowerCase().indexOf("brawlhaven") >= 0) return lv;
                }
            }
        } catch (_:Dynamic) {}
        return LevelType.GetLevelByName("Brawlhaven");
    }

    public static function levelId():Int {
        var c = OnlineTraining.core();
        if (inMatch() && c != null && c.var_14991 != null && c.var_14991.mLevelType != null) {
            var id = port.runtime.As3.toInt(c.var_14991.mLevelType.mLevelID);
            if (id > 0) return id;
        }
        var def:Dynamic = defaultLevel();
        return def != null ? port.runtime.As3.toInt(def.mLevelID) : 1;
    }

    public static function currentMap():String {
        var c = OnlineTraining.core();
        if (c != null && c.var_14991 != null && c.var_14991.mLevelType != null) {
            var name:String = port.runtime.As3.coerceString(c.var_14991.mLevelType.mDisplayName);
            if (name != null && name != "") return name;
            return port.runtime.As3.coerceString(c.var_14991.mLevelType.mLevelName);
        }
        return "Brawlhaven";
    }

    public static function maps():Array<{id:Int, name:String}> {
        var out:Array<{id:Int, name:String}> = [];
        try {
            var list:Dynamic = LevelType.gLevelList;
            if (list == null) return out;
            var len = port.runtime.As3.toInt(list.length);
            var seen:Map<String, Bool> = new Map();
            for (i in 0...len) {
                var lv:Dynamic = port.runtime.As3.index(list, i);
                if (lv == null) continue;
                var id = port.runtime.As3.toInt(lv.mLevelID);
                var rawName:String = port.runtime.As3.coerceString(lv.mLevelName);
                var disp:String = port.runtime.As3.coerceString(lv.mDisplayName);
                if (id <= 0 || rawName == null || rawName == "" || rawName == "Random") continue;
                if (StringTools.startsWith(rawName, "Test") || StringTools.startsWith(rawName, "Dev")) continue;
                if (disp == null || disp == "") continue;
                if (seen.exists(disp)) continue;
                seen.set(disp, true);
                out.push({id: id, name: disp});
            }
            out.sort((a, b) -> a.name < b.name ? -1 : (a.name > b.name ? 1 : 0));
        } catch (_:Dynamic) {}
        return out;
    }

    static function defaultHeroId():Int {
        try {
            var h:Dynamic = port.runtime.As3.index(HeroType.var_10900, 0);
            if (h != null) return port.runtime.As3.toInt(HeroType.method_5755(h, null));
        } catch (_:Dynamic) {}
        return 3; // Bodvar
    }

    static function isValidHeroId(id:Int):Bool {
        if (id == 0) return false;
        try return port.runtime.As3.index(HeroType.gHeroTypesByID, id & 0xFFFF) != null catch (_:Dynamic) return false;
    }

    static function resolveHeroId(id:Int, allowRandom:Bool):Int {
        if (isValidHeroId(id)) return id;
        if (allowRandom) {
            try {
                var h:Dynamic = GameUtil.GetRandomHeroTypeForBot(null, null);
                if (h != null) {
                    var packed = port.runtime.As3.toInt(HeroType.method_5755(h, null));
                    if (isValidHeroId(packed)) return packed;
                }
            } catch (_:Dynamic) {}
        }
        return defaultHeroId();
    }

    public static function localRecords(coreObj:Dynamic, ?fallbackName:String):Array<Dynamic> {
        var c:Dynamic = coreObj != null ? coreObj : OnlineTraining.core();
        var out:Array<Dynamic> = [];
        if (c != null && c.mCustomGameData != null && c.mCustomGameData.mPlayers != null) {
            var players:Dynamic = c.mCustomGameData.mPlayers;
            var len = port.runtime.As3.toInt(players.length);
            for (i in 0...len) {
                var p:Dynamic = port.runtime.As3.index(players, i);
                if (p == null) continue;
                var kind = port.runtime.As3.toInt(p.var_12804);
                if (kind != 2 && kind != 3) continue;
                var hd:Dynamic = p.mHeroData;
                var rawHeroId = hd != null ? port.runtime.As3.toInt(hd.var_12111) : 0;
                var validRaw = isValidHeroId(rawHeroId);
                var heroId = resolveHeroId(rawHeroId, kind == 3);
                var costumeId = (validRaw && hd != null) ? port.runtime.As3.toInt(hd.mCostumeID) : 0;
                var colorId = port.runtime.As3.toInt(p.mColorID);
                var weaponSkins = hd != null ? port.runtime.As3.toInt(hd.mWeaponSkinValues) : 0;
                var rune = hd != null ? port.runtime.As3.toInt(hd.mRuneIndex) : 0;
                var name:String = (p.var_6450 != null && p.var_6450.mCharName != null && p.var_6450.mCharName != "")
                    ? port.runtime.As3.coerceString(p.var_6450.mCharName)
                    : (fallbackName != null ? fallbackName : (kind == 3 ? "Dummy" : "Player"));
                var team = kind == 3 ? 2 : 1;
                out.push([kind, heroId, costumeId, colorId, weaponSkins, rune, name, team]);
            }
        }
        // Guarantee at least 1 human and 1 bot record even if invoked before entering offline Training
        var hasHuman = false;
        var hasBot = false;
        for (r in out) {
            if (Std.int(r[0]) == 2) hasHuman = true;
            if (Std.int(r[0]) == 3) hasBot = true;
        }
        if (!hasHuman) {
            out.unshift([2, defaultHeroId(), 0, 0, 0, 0, fallbackName != null ? fallbackName : "Player", 1]);
        }
        if (!hasBot) {
            out.push([3, defaultHeroId(), 0, 0, 0, 0, "Dummy", 2]);
        }
        return out;
    }

    public static function currentRecords():Array<Dynamic> {
        if (lastRecords.length >= 3) return lastRecords;
        return localRecords(null);
    }

    public static function apply(coreObj:Dynamic, records:Array<Dynamic>, localSlot:Int = 0, teamDamage:Bool = true):Void {
        var c:Dynamic = coreObj != null ? coreObj : OnlineTraining.core();
        if (c == null || c.mCustomGameData == null || records == null) return;
        lastRecords = records;
        var cgd:Dynamic = c.mCustomGameData;
        var players:Dynamic = cgd.mPlayers;
        while (port.runtime.As3.toInt(players.length) > 0) {
            var old:Dynamic = players.pop();
            if (old != null) try old.DestroyCustomGamePlayer() catch (_:Dynamic) {}
        }

        // Ensure training game settings use Teams (2v2 combo default: humans on Team 1, dummy on Team 2)
        if (c.mGameSettings != null) {
            var timed:Dynamic = GameModeType.GAMEMODE_TRAINING;
            if (timed == null) timed = GameModeType.GetGameModeByName("TrainingMode");
            if (timed != null) {
                try c.mGameSettings.LoadGameModeType(timed) catch (_:Dynamic) {}
            }
            c.mGameSettings.mMaxPlayers = port.runtime.As3.toUInt(records.length);
            OnlineTraining.applyTeamFlags(c, teamDamage);
        }

        var humanIdx = 0;
        for (i in 0...records.length) {
            var r:Array<Dynamic> = records[i];
            var kind = Std.int(r[0]);
            var heroId = resolveHeroId(Std.int(r[1]), false);
            var costumeId = Std.int(r[2]);
            var colorId = Std.int(r[3]);
            var weaponSkins = Std.int(r[4]);
            var rune = Std.int(r[5]);
            var ht:Dynamic = try port.runtime.As3.index(HeroType.gHeroTypesByID, heroId & 0xFFFF) catch (_:Dynamic) null;
            if (ht == null) ht = HeroType.DEFAULT_HERO;
            var costume:Dynamic = costumeId > 0 ? (try port.runtime.As3.index(CostumeType.gCostumeById, costumeId) catch (_:Dynamic) null) : null;
            if (costume == null && ht != null && ht.mCostumeName != null) {
                costume = try CostumeType.GetCostumeByName(port.runtime.As3.coerceString(ht.mCostumeName)) catch (_:Dynamic) null;
            }
            if (costume == null && HeroType.DEFAULT_HERO != null && HeroType.DEFAULT_HERO.mCostumeName != null) {
                costume = try CostumeType.GetCostumeByName(port.runtime.As3.coerceString(HeroType.DEFAULT_HERO.mCostumeName)) catch (_:Dynamic) null;
            }
            if (costume != null) costumeId = port.runtime.As3.toInt(costume.mCostumeID);
            if (colorId <= 0 && costume != null) {
                var cs:Dynamic = try cgd.GetAppropriateColorScheme(port.runtime.As3.toUInt(i), costume, null, 0) catch (_:Dynamic) null;
                if (cs != null) colorId = port.runtime.As3.toInt(cs.mColorSchemeID);
            }
            var name:String = r.length > 6 && r[6] != null ? Std.string(r[6]) : (kind == 3 ? "Dummy" : "Player" + (i + 1));
            var team:Int = r.length > 7 ? Std.int(r[7]) : (kind == 3 ? 2 : 1);

            var p = new CustomGamePlayer(c, name);
            p.var_12804 = port.runtime.As3.toUInt(kind);
            p.mTeam = port.runtime.As3.toUInt(team);
            p.mColorID = port.runtime.As3.toUInt(colorId);
            if (kind == 2) {
                p.mInputIndex = port.runtime.As3.toUInt(humanIdx == localSlot ? 0 : 999);
                humanIdx++;
            } else {
                p.mBotDifficulty = 10;
            }
            if (p.mHeroData != null) {
                p.mHeroData.var_12111 = port.runtime.As3.toUInt(heroId);
                p.mHeroData.mCostumeID = port.runtime.As3.toUInt(costumeId);
                p.mHeroData.mWeaponSkinValues = port.runtime.As3.toUInt(weaponSkins);
                p.mHeroData.mRuneIndex = port.runtime.As3.toUInt(rune);
            }
            players.push(p);
        }
    }

    public static function launch(coreObj:Dynamic, room:Int, seed:Int, level:Int, localSlot:Int = 0, teamDamage:Bool = true):Bool {
        var c:Dynamic = coreObj != null ? coreObj : OnlineTraining.core();
        if (c == null || c.mCustomGameData == null) return false;
        var lv:Dynamic = null;
        try lv = port.runtime.As3.index(LevelType.gLevelById, level) catch (_:Dynamic) {}
        if (lv == null) lv = defaultLevel();
        if (lv == null) return false;

        c.mCustomGameData.mTargetLevelType = lv;
        pendingSeedVal = port.runtime.As3.toUInt(seed);
        OnlineTraining.active = true;
        OnlineTraining.localSlot = localSlot;
        OnlineTraining.seed = port.runtime.As3.toUInt(seed);
        OnlineTraining.roomId = room;
        OnlineTraining.applyTeamFlags(c, teamDamage);

        c.BeginStateTraining();

        // Post-spawn wiring: bind devices strictly by slot so Host/Guest always control their own
        // entity regardless of whether they joined from Main Menu, Character Select, or Training.
        OnlineTraining.applyTeamFlags(c, teamDamage);
        bindEntities(c, localSlot);
        resetTrainingDefaults(c);

        P2PSession.start(room, localSlot);
        var heroIds = [for (r in lastRecords) Std.string(Std.int(r[1]) & 0xFFFF)].join("/");
        Platform.log("peer training: launched room=" + room + " seed=" + seed + " level=" + level + " slot=" + localSlot + " teamDamage=" + teamDamage + " heroes=" + heroIds);
        return true;
    }

    static function bindEntities(c:Dynamic, slot:Int):Void {
        var localEnt = OnlineTraining.findLocalHuman(c);
        var remoteEnt = OnlineTraining.findRemoteHuman(c);
        var dummyEnt = OnlineTraining.findDummy(c);

        // Detach controllers owned by remote/dummy while keeping any controller already bound to localEnt
        var hasLocalCtrl = false;
        try {
            var ctrls:Dynamic = DeviceManager.mControllerInputs;
            if (ctrls != null) {
                var n = port.runtime.As3.toInt(ctrls.length);
                for (i in 0...n) {
                    var ctrl:Dynamic = port.runtime.As3.index(ctrls, i);
                    if (ctrl == null) continue;
                    if (localEnt != null && ctrl.mPlayerEnt == localEnt) {
                        hasLocalCtrl = true;
                    } else {
                        ctrl.ClearPlayer();
                    }
                }
            }
        } catch (_:Dynamic) {}

        if (remoteEnt != null) {
            OnlineTraining.setFlags(remoteEnt, OnlineTraining.flags(remoteEnt) & ~Entity.LOCAL);
            OnlineTraining.clearController(remoteEnt);
            if (remoteEnt.mPlayerInput != null) {
                remoteEnt.mPlayerInput.mKeyboardInput = null;
                try remoteEnt.mPlayerInput.mRawKeyboardInput = null catch (_:Dynamic) {}
                OnlineTraining.clearController(remoteEnt.mPlayerInput);
            }
        }

        if (localEnt != null) {
            OnlineTraining.setFlags(localEnt, OnlineTraining.flags(localEnt) | Entity.LOCAL);
            c.mClientEnt = localEnt;
            if (localEnt.mPlayerInput != null) {
                if (c.mKeyboardInput != null) {
                    localEnt.mPlayerInput.mKeyboardInput = c.mKeyboardInput;
                    c.mKeyboardInput.mPlayerInput = localEnt.mPlayerInput;
                }
                if (!hasLocalCtrl) {
                    // Attach the first connected controller if BeginStateCouch did not bind one
                    try {
                        var ctrls:Dynamic = DeviceManager.mControllerInputs;
                        if (ctrls != null && port.runtime.As3.toInt(ctrls.length) > 0) {
                            var ctrl:Dynamic = port.runtime.As3.index(ctrls, 0);
                            if (ctrl != null) ctrl.AssignPlayer(localEnt);
                        }
                    } catch (_:Dynamic) {}
                }
            }
        }

        // Host (slot 0) is authoritative for the dummy bot's inputs; Guest receives bot inputs
        // over P2PSession so the dummy can never desync across OSes or rollbacks.
        if (dummyEnt != null) {
            var dflags:UInt = OnlineTraining.flags(dummyEnt);
            OnlineTraining.setFlags(dummyEnt, slot == 0 ? (dflags | Entity.LOCAL) : (dflags & ~Entity.LOCAL));
        }
        Platform.log("peer training: bound slot=" + slot
            + " local=" + (localEnt != null ? Std.string(OnlineTraining.flags(localEnt)) : "null")
            + " remote=" + (remoteEnt != null ? Std.string(OnlineTraining.flags(remoteEnt)) : "null")
            + " dummy=" + (dummyEnt != null ? Std.string(OnlineTraining.flags(dummyEnt)) : "null"));
    }

    static function resetTrainingDefaults(c:Dynamic):Void {
        try {
            var m:Dynamic = ScreenManager.screenTrainingMenu;
            if (m == null) return;
            m.var_2848 = false; // item spawns OFF
            m.var_2845 = false; // damage reset OFF
            m.var_8162 = false; // position reset OFF
            m.var_11971 = false; // reset mode Grounded
            m.var_3068 = 0; // bot damage 0
            m.mPlayerWeaponSetting = port.runtime.As3.toUInt(0);
            m.mEquipItemPlayerIdx = port.runtime.As3.toUInt(0);
            m.var_10869 = port.runtime.As3.toUInt(0);
            m.mEquipItemBotIdx = port.runtime.As3.toUInt(0);
            m.var_1685 = port.runtime.As3.toUInt(0); // bot AI standing
            m.var_13060 = port.runtime.As3.toUInt(0); // bot constraint
            m.var_1079 = port.runtime.As3.toUInt(0); // bot dodge OFF
            m.var_12820 = port.runtime.As3.toUInt(0); // bot jump OFF
            m.var_10648 = port.runtime.As3.toUInt(0); // bot attack OFF
            m.method_2656();
            m.method_7868();
            m.method_2229();
            m.method_5041();
            m.method_1050();
            m.method_3680();
            if (c != null && c.mItemManager != null) c.mItemManager.method_2267();
            if (c != null && c.mTrainingManager != null) {
                c.mTrainingManager.var_15339 = port.runtime.As3.toUInt(0);
                c.mTrainingManager.mbTrainingBotShouldJump = false;
                c.mTrainingManager.mbTrainingBotShouldDodge = false;
                c.mTrainingManager.mbTrainingBotShouldAttack = false;
            }
        } catch (e:Dynamic) {
            Platform.log("peer training defaults: " + Std.string(e));
        }
    }

    public static function leaveMatch():Void {
        var c = OnlineTraining.core();
        if (c == null) return;
        try {
            if (port.runtime.As3.toBool(c.mbGameSteppingPaused)) {
                c.method_6352(false);
            }
            var ms:UInt = port.runtime.As3.toUInt(c.mGameState);
            if ((ms & (32 | 2048)) != 0) {
                c.EndStatePause();
            }
            if (OnlineTraining.isTraining(c)) {
                c.method_204();
            } else if (inMatch()) {
                c.EndMatch(true);
                c.mGameState = port.runtime.As3.toUInt(8);
            }
        } catch (e:Dynamic) {
            Platform.log("peer training leave: " + Std.string(e));
        }
    }

    public static function stopIfIdle():Void {
        if (OnlineTraining.active && !inMatch()) {
            OnlineTraining.active = false;
            P2PSession.stop();
        }
    }

    public static function describe():String {
        var c = OnlineTraining.core();
        if (c == null) return "no core";
        var n = c.mEntities != null ? port.runtime.As3.toInt(c.mEntities.length) : 0;
        return "state=" + c.gameState + " flags=" + c.mGameState + " ents=" + n + " map=" + currentMap()
            + " teamDmg=" + (OnlineTraining.teamDamage ? "on" : "off");
    }
}
