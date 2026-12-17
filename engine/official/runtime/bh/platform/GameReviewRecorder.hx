package bh.platform;

import bh.platform.GameReviewData;
import bh.platform.GameReviewEntityReflect;
import bh.platform.GameReviewPowerLabels;

typedef PowerLabel = {
    key:String,
    name:String,
    weaponKey:String
};

/**
 * Live match recorder for Game Review.
 * Relies exclusively on stable/aliased fields and structural reflection (no obfuscated FFDec IDs).
 */
class GameReviewRecorder {
    static inline var INPUT_PRESS_MASK:Int = 0x3FDF;

    public static var lastMatchReview:Null<GameReviewMatch> = null;
    public static var lastReplayPath:Null<String> = null;
    public static var allowReplayRecording:Bool = false;

    static var fold:GameReviewFold = new GameReviewFold();
    static var roster:Array<GameReviewRosterEntry> = [];
    static var rosterByEnt:Map<Int, GameReviewRosterEntry> = new Map();
    static var rosterEntityRefs:Map<Int, Dynamic> = new Map();
    static var attackSeqByEnt:Map<Int, Int> = new Map();
    static var throwSeqByEnt:Map<Int, Int> = new Map();

    static var recording:Bool = false;
    static var startTick:Int = -1;
    static var lastRecordedTick:Int = -1;
    static var matchMode:String = "STOCK";
    static var matchMap:String = "";
    static var matchIsTeams:Bool = false;
    static var finalized:Null<GameReviewMatch> = null;
    static var savedReplayPath:Null<String> = null;
    static var stageMinX:Float = 0.0;
    static var stageMaxX:Float = 0.0;
    static var stageMaxY:Float = 0.0;
    static var stageBoundsInit:Bool = false;
    static var entStates:Map<Int, {x:Float, y:Float, air:Bool, wall:Bool, swinging:Bool, team:Int}> = new Map();
    static var apiEloByUserId:Map<Int, {elo:Int, peak:Int, tier:String}> = new Map();
    static var apiEloPending:Map<Int, Bool> = new Map();
    static var apiFetchEpoch:Int = 0;

    /** Pure power-name resolver (testable in Haxe `--interp` without game classes). */
    public static function resolveLabel(
        powerName:String,
        parentItem:String,
        slotIdx:Int,
        isThrow:Bool,
        isAir:Bool
    ):PowerLabel {
        return GameReviewPowerLabels.resolveLabel(powerName, parentItem, slotIdx, isThrow, isAir);
    }

    public static function weaponDisplay(weaponKey:String):String {
        return GameReviewPowerLabels.weaponDisplay(weaponKey);
    }

    #if !eval
    public static function isRecordableCore(core:Dynamic):Bool {
        if (core == null) return false;
        if (OnlineTraining.active) return false;
        var state = port.runtime.As3.toUInt(core.mGameState);
        if (allowReplayRecording) return (state & 32768) == 0;
        // 32768 = Training, 1024|2048|8192 = Replay playback
        if ((state & (32768 | 1024 | 2048 | 8192)) != 0) return false;
        return true;
    }

    public static function onMatchStart():Void {
        fold.reset();
        roster = [];
        rosterByEnt = new Map();
        rosterEntityRefs = new Map();
        attackSeqByEnt = new Map();
        throwSeqByEnt = new Map();
        recording = false;
        startTick = -1;
        lastRecordedTick = -1;
        matchMode = "STOCK";
        matchMap = "";
        matchIsTeams = false;
        finalized = null;
        lastMatchReview = null;
        savedReplayPath = null;
        lastReplayPath = null;
        stageBoundsInit = false;
        stageMinX = 0.0;
        stageMaxX = 0.0;
        stageMaxY = 0.0;
        entStates = new Map();
        apiEloByUserId = new Map();
        apiEloPending = new Map();
        apiFetchEpoch++;
    }

    static function isOffStagePos(px:Float, py:Float, air:Bool, wall:Bool):Bool {
        if (wall) return true;
        if (!air || !stageBoundsInit) return false;
        return px < stageMinX - 80.0 || px > stageMaxX + 80.0 || py > stageMaxY + 60.0;
    }

    static function hasNearbyThreat(entId:Int, px:Float, py:Float):Bool {
        var me = rosterByEnt.get(entId);
        var myTeam = me != null ? me.team : 0;
        for (oid => st in entStates) {
            if (oid == entId) continue;
            if (matchIsTeams && myTeam != 0 && st.team == myTeam) continue;
            var dx = st.x - px;
            var dy = st.y - py;
            var d2 = dx * dx + dy * dy;
            if (d2 <= 300.0 * 300.0 || (st.swinging && d2 <= 580.0 * 580.0)) return true;
        }
        return false;
    }

    static function isNewMatchState(core:Dynamic, isFinalized:Bool):Bool {
        try {
            var ents:Dynamic = core.mEntities;
            if (ents == null) return false;
            var len = port.runtime.As3.toInt(ents.length);
            var playerCount = 0;
            var matchedRefs = 0;
            for (i in 0...len) {
                var ent:Dynamic = port.runtime.As3.index(ents, i);
                if (!GameReviewEntityReflect.hasGameStats(ent)) continue;
                var eid = GameReviewEntityReflect.resolveEntId(core, ent);
                if (eid <= 0) continue;
                playerCount++;
                if (rosterEntityRefs.exists(eid)) {
                    if (rosterEntityRefs.get(eid) != ent) return true;
                    matchedRefs++;
                }
            }
            if (isFinalized && playerCount > 0 && matchedRefs == 0) return true;
        } catch (_:Dynamic) {}
        return false;
    }

    public static function onSimTick(core:Dynamic, tickTime:UInt):Void {
        if (!isRecordableCore(core)) return;
        var t = port.runtime.As3.toInt(tickTime);
        if (finalized != null) {
            // Do not mutate a finished match; only start fresh if new entities or a backward clock indicate a new match.
            if ((lastRecordedTick >= 0 && t + 500 < lastRecordedTick) || isNewMatchState(core, true)) {
                onMatchStart();
            } else {
                return;
            }
        } else if (recording && ((lastRecordedTick >= 0 && t + 2000 < lastRecordedTick) || isNewMatchState(core, false))) {
            // Handle back-to-back match / spectate swaps that skipped explicit reset hooks.
            onMatchStart();
        }
        lastRecordedTick = t;
        if (!recording) {
            recording = true;
            startTick = t;
            var meta = GameReviewEntityReflect.captureMatchMeta(core);
            matchMode = meta.mode;
            matchMap = meta.map;
            matchIsTeams = meta.isTeams;
        }

        var ents:Dynamic = core.mEntities;
        if (ents == null) return;
        var len = port.runtime.As3.toInt(ents.length);
        var activeMask = 0;
        var airMask = 0;
        var wallMask = 0;

        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(ents, i);
            if (!GameReviewEntityReflect.hasGameStats(ent)) continue;
            var entId = GameReviewEntityReflect.resolveEntId(core, ent);
            if (entId <= 0) continue;

            if (!rosterByEnt.exists(entId)) {
                addRosterEntity(core, ent, entId);
            }
            rosterEntityRefs.set(entId, ent);
            var slot = fold.slotFor(entId);
            if (slot < 0) continue;
            var bit = 1 << slot;
            if (GameReviewEntityReflect.isActiveEntity(ent)) {
                activeMask |= bit;
                var air = port.runtime.As3.toBool(ent.mbAirborne());
                var wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0;
                if (air) airMask |= bit;
                if (wall) wallMask |= bit;

                var pos = GameReviewEntityReflect.readEntityPos(ent);
                if (!air && !wall && (pos.x != 0.0 || pos.y != 0.0)) {
                    if (!stageBoundsInit) {
                        stageBoundsInit = true;
                        stageMinX = pos.x;
                        stageMaxX = pos.x;
                        stageMaxY = pos.y;
                    } else {
                        if (pos.x < stageMinX) stageMinX = pos.x;
                        if (pos.x > stageMaxX) stageMaxX = pos.x;
                        if (pos.y > stageMaxY) stageMaxY = pos.y;
                    }
                }
                var swinging = GameReviewEntityReflect.isSwinging(ent);
                var rEntry = rosterByEnt.get(entId);
                entStates.set(entId, {
                    x: pos.x,
                    y: pos.y,
                    air: air,
                    wall: wall,
                    swinging: swinging,
                    team: rEntry != null ? rEntry.team : 0
                });
            } else {
                entStates.remove(entId);
            }

            try {
                if (ent.mPlayerInput != null) {
                    var prevMask = t >= 16
                        ? (port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(port.runtime.As3.toUInt(t - 16))) & INPUT_PRESS_MASK)
                        : 0;
                    var curMask = port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(tickTime)) & INPUT_PRESS_MASK;
                    var cnt = GameReviewData.popcount(curMask & (~prevMask));
                    if (cnt > 0) fold.recordInputPresses(t, entId, cnt);
                }
            } catch (_:Dynamic) {}
        }
        fold.recordTick(t, activeMask, airMask, wallMask);
    }

    static function addRosterEntity(core:Dynamic, ent:Dynamic, entId:Int):Void {
        GameReviewPowerLabels.ensurePowerIndex();
        var userId = port.runtime.As3.toInt(ent.mUncappedVelocityY);
        var team = port.runtime.As3.toInt(ent.mTeam);
        var isLocal = (ent == core.mClientEnt) || (entId > 0 && core.mClientEnt != null && ent == core.mClientEnt);
        var name = GameReviewEntityReflect.extractCharName(ent);
        if (name == "") {
            try {
                if (ent.mBotDisplayName != null && Std.string(ent.mBotDisplayName) != "") {
                    name = Std.string(ent.mBotDisplayName);
                }
            } catch (_:Dynamic) {}
        }
        if (name == "") name = "Player " + entId;

        var hero:Dynamic = GameReviewEntityReflect.resolveHeroForEntity(ent, GameReviewPowerLabels.costumeToHero);
        var legendId = 0;
        var legendName = "";
        var portrait = "";
        var portraitFile = "";
        if (hero != null) {
            try legendName = hero.mDisplayName != null ? Std.string(hero.mDisplayName) : "" catch (_:Dynamic) {}
            try portrait = hero.mPortrait != null ? Std.string(hero.mPortrait) : "" catch (_:Dynamic) {}
            portraitFile = GameReviewEntityReflect.findSwfField(hero);
            legendId = GameReviewEntityReflect.findHeroId(hero);
        }

        var entry:GameReviewRosterEntry = {
            entId: entId,
            userId: userId,
            name: name,
            team: team,
            isLocal: isLocal,
            legendId: legendId,
            legendName: legendName,
            portrait: portrait,
            portraitFile: portraitFile
        };
        roster.push(entry);
        rosterByEnt.set(entId, entry);
        fold.slotFor(entId);
        if (userId > 0) fetchPlayerApiElo(userId);
    }

    public static function onRollback(core:Dynamic, rollbackTick:UInt):Void {
        if (!recording || !isRecordableCore(core)) return;
        fold.rollback(port.runtime.As3.toInt(rollbackTick));
    }

    public static function onDodge(ent:Dynamic, tickTime:UInt, dirMask:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = GameReviewEntityReflect.resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        var air = false;
        try air = port.runtime.As3.toBool(ent.mbAirborne()) catch (_:Dynamic) {}
        var wall = false;
        try wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0 catch (_:Dynamic) {}
        var pos = GameReviewEntityReflect.readEntityPos(ent);
        var off = isOffStagePos(pos.x, pos.y, air, wall);
        var thr = hasNearbyThreat(entId, pos.x, pos.y);
        fold.recordDodge(
            port.runtime.As3.toInt(tickTime),
            entId,
            port.runtime.As3.toInt(dirMask),
            air,
            Math.round(pos.x),
            Math.round(pos.y),
            off,
            thr
        );
    }

    public static function onDash(ent:Dynamic, tickTime:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = GameReviewEntityReflect.resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        fold.recordDash(port.runtime.As3.toInt(tickTime), entId);
    }

    public static function onJump(ent:Dynamic, tickTime:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = GameReviewEntityReflect.resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        fold.recordJump(port.runtime.As3.toInt(tickTime), entId);
    }

    public static function onClash(core:Dynamic, tickTime:UInt, entA:Dynamic, entB:Dynamic):Void {
        if (!recording || !isRecordableCore(core) || entA == null || entB == null) return;
        var idA = GameReviewEntityReflect.resolveEntId(core, entA);
        var idB = GameReviewEntityReflect.resolveEntId(core, entB);
        if (!rosterByEnt.exists(idA) || !rosterByEnt.exists(idB) || idA == idB) return;
        fold.recordClash(port.runtime.As3.toInt(tickTime), idA, idB);
    }

    public static function onPowerUsed(ent:Dynamic, tickTime:UInt, powerType:Dynamic, slotIdx:UInt = 0):Void {
        if (!recording || ent == null || powerType == null || !isRecordableCore(ent.owner)) return;
        if (GameReviewPowerLabels.isTauntPower(powerType) || GameReviewPowerLabels.isThrowPower(powerType, null)) return;
        var entId = GameReviewEntityReflect.resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;

        var seq = (attackSeqByEnt.exists(entId) ? attackSeqByEnt.get(entId) : 0) + 1;
        attackSeqByEnt.set(entId, seq);

        var info = GameReviewPowerLabels.resolvePowerType(powerType, port.runtime.As3.toInt(slotIdx));
        var air = false;
        try air = port.runtime.As3.toBool(ent.mbAirborne()) catch (_:Dynamic) {}
        var wall = false;
        try wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0 catch (_:Dynamic) {}
        var pos = GameReviewEntityReflect.readEntityPos(ent);
        var off = isOffStagePos(pos.x, pos.y, air, wall);
        var thr = hasNearbyThreat(entId, pos.x, pos.y);
        fold.recordPowerUse(
            port.runtime.As3.toInt(tickTime), entId, info.key, info.name, info.weaponKey, seq, false,
            Math.round(pos.x), Math.round(pos.y), off, thr
        );
    }

    public static function onThrowUsed(core:Dynamic, tickTime:UInt, entIdRaw:UInt, itemType:Dynamic):Void {
        if (!recording || !isRecordableCore(core)) return;
        var entId = port.runtime.As3.toInt(entIdRaw);
        if (!rosterByEnt.exists(entId)) return;

        var seq = (throwSeqByEnt.exists(entId) ? throwSeqByEnt.get(entId) : 0) + 1;
        throwSeqByEnt.set(entId, seq);

        var parentItem = "";
        if (itemType != null) {
            try {
                if (itemType.mBaseWeapon != null && Std.string(itemType.mBaseWeapon) != "") {
                    parentItem = Std.string(itemType.mBaseWeapon);
                } else if (itemType.mItemName != null) {
                    parentItem = Std.string(itemType.mItemName);
                }
            } catch (_:Dynamic) {}
        }
        var info = resolveLabel("", parentItem, 0, true, false);
        var st = entStates.get(entId);
        var px = st != null ? st.x : 0.0;
        var py = st != null ? st.y : 0.0;
        var off = st != null ? isOffStagePos(px, py, st.air, st.wall) : false;
        var thr = st != null ? hasNearbyThreat(entId, px, py) : false;
        fold.recordPowerUse(
            port.runtime.As3.toInt(tickTime), entId, info.key, info.name, info.weaponKey, seq, true,
            Math.round(px), Math.round(py), off, thr
        );
    }

    public static function onDamage(
        tickTime:UInt,
        attacker:Dynamic,
        victim:Dynamic,
        damage:Float,
        powerType:Dynamic,
        originPower:Dynamic = null
    ):Void {
        if (!recording || attacker == null || victim == null || damage <= 0) return;
        if (!isRecordableCore(attacker.owner)) return;

        var atkId = GameReviewEntityReflect.resolveEntId(attacker.owner, attacker);
        var vicId = GameReviewEntityReflect.resolveEntId(victim.owner, victim);
        if (!rosterByEnt.exists(atkId) || !rosterByEnt.exists(vicId)) return;

        var wasStunned = false;
        try wasStunned = port.runtime.As3.toBool(victim.mbStunned()) catch (_:Dynamic) {}

        var effPower = powerType;
        if (originPower != null && effPower != null) {
            var pName = GameReviewPowerLabels.readPowerName(effPower);
            if (pName.indexOf("Clash") == 0) {
                effPower = originPower;
            }
        }
        var info = GameReviewPowerLabels.resolvePowerType(effPower, 0);
        var isThrow = GameReviewPowerLabels.isThrowPower(effPower, null);
        var seq = isThrow
            ? (throwSeqByEnt.exists(atkId) ? throwSeqByEnt.get(atkId) : 0)
            : (attackSeqByEnt.exists(atkId) ? attackSeqByEnt.get(atkId) : 0);

        var vAir = false;
        try vAir = port.runtime.As3.toBool(victim.mbAirborne()) catch (_:Dynamic) {}
        var vWall = false;
        try vWall = port.runtime.As3.toUInt(victim.mWallSliding) != 0 catch (_:Dynamic) {}
        var vPos = GameReviewEntityReflect.readEntityPos(victim);
        var vOff = isOffStagePos(vPos.x, vPos.y, vAir, vWall);
        var diMask = 0;
        try {
            if (victim.mPlayerInput != null) {
                diMask = port.runtime.As3.toInt(victim.mPlayerInput.FindInputStateForTime(tickTime)) & 0x0F;
            }
        } catch (_:Dynamic) {}

        fold.recordHit(
            port.runtime.As3.toInt(tickTime),
            atkId,
            vicId,
            damage,
            wasStunned,
            info.key,
            info.name,
            info.weaponKey,
            seq,
            isThrow,
            Math.round(vPos.x),
            Math.round(vPos.y),
            vOff,
            diMask
        );
    }

    public static function onKill(victim:Dynamic, killer:Dynamic, tickTime:UInt):Void {
        if (!recording || victim == null || !isRecordableCore(victim.owner)) return;
        var vicId = GameReviewEntityReflect.resolveEntId(victim.owner, victim);
        if (!rosterByEnt.exists(vicId)) return;
        var killerId = killer != null ? GameReviewEntityReflect.resolveEntId(killer.owner, killer) : 0;
        var vPos = GameReviewEntityReflect.readEntityPos(victim);
        fold.recordKill(port.runtime.As3.toInt(tickTime), vicId, killerId, Math.round(vPos.x), Math.round(vPos.y), true);
    }

    static function fetchPlayerApiElo(userId:Int):Void {
        if (userId <= 0 || apiEloByUserId.exists(userId) || apiEloPending.exists(userId)) return;
        apiEloPending.set(userId, true);
        var epoch = apiFetchEpoch;
        var line = new RankedLine();
        line.userId = userId;
        RankedStats.fetch(line, function():Void {
            if (epoch != apiFetchEpoch) return;
            apiEloPending.remove(userId);
            if (line.elo <= 0 && line.peak <= 0) return;
            var tier = line.tierStar() > 0 ? RankedStats.tierLabel(line.tierStar()) : "";
            apiEloByUserId.set(userId, {elo: line.elo, peak: line.peak, tier: tier});
            if (finalized != null && applyApiElos(finalized) && savedReplayPath != null && savedReplayPath != "") {
                GameReviewStore.save(savedReplayPath, finalized);
            }
        });
    }

    static function applyApiElos(m:Null<GameReviewMatch>):Bool {
        if (m == null) return false;
        var changed = false;
        for (p in m.players) {
            var info = apiEloByUserId.get(p.userId);
            if (info == null) continue;
            if (p.apiElo != info.elo || p.apiPeakElo != info.peak || p.apiTier != info.tier) {
                p.apiElo = info.elo;
                p.apiPeakElo = info.peak;
                p.apiTier = info.tier;
                changed = true;
            }
        }
        return changed;
    }

    public static function finalize(core:Dynamic = null, scorecards:Dynamic = null):Null<GameReviewMatch> {
        if (finalized != null) return finalized;
        if (!recording || roster.length < 2) {
            Platform.log("game review finalize skipped (recording=" + recording + ", roster=" + roster.length + ")");
            return null;
        }

        if (scorecards != null) {
            try {
                var len = port.runtime.As3.toInt(scorecards.length);
                for (i in 0...len) {
                    var sc:Dynamic = port.runtime.As3.index(scorecards, i);
                    if (sc == null) continue;
                    var entry = GameReviewEntityReflect.findRosterForScorecard(sc, i, len, roster, rosterByEnt);
                    if (entry == null) continue;
                    var uid = port.runtime.As3.toInt(sc.mUncappedVelocityY);
                    if (uid > 0 && entry.userId <= 0) entry.userId = uid;
                    var nm = GameReviewEntityReflect.extractCharName(sc);
                    if (nm != "") entry.name = nm;
                    if (core != null && port.runtime.As3.toInt(core.mUncappedVelocityY) > 0
                        && entry.userId == port.runtime.As3.toInt(core.mUncappedVelocityY)) {
                        entry.isLocal = true;
                    }
                }
            } catch (_:Dynamic) {}
        }

        for (e in roster) {
            if (e.userId > 0) fetchPlayerApiElo(e.userId);
        }

        finalized = fold.build(matchMode, matchMap, matchIsTeams, roster, startTick);
        applyApiElos(finalized);
        lastMatchReview = finalized;
        Platform.log("game review finalized (" + roster.length + " players, " + finalized.events.length + " events)");
        if (savedReplayPath != null && savedReplayPath != "") {
            finalized.replayFile = haxe.io.Path.withoutDirectory(savedReplayPath);
            var ok = GameReviewStore.save(savedReplayPath, finalized);
            Platform.log("game review sidecar save (" + (ok ? "ok" : "FAILED") + "): " + finalized.replayFile);
        }
        return finalized;
    }

    public static function onReplaySaved(replayPath:String):Void {
        if (replayPath == null || replayPath == "") return;
        savedReplayPath = replayPath;
        lastReplayPath = replayPath;
        if (finalized == null) finalize();
        if (finalized != null) {
            finalized.replayFile = haxe.io.Path.withoutDirectory(replayPath);
            var ok = GameReviewStore.save(replayPath, finalized);
            Platform.log("game review sidecar save on replay (" + (ok ? "ok" : "FAILED") + "): " + finalized.replayFile);
        }
    }
    #end
}
