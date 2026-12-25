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
    static var matchEndedPending:Bool = false;
    static var startTick:Int = -1;
    static var lastRecordedTick:Int = -1;
    static var recordedStartTime:Int = -1;
    static var matchMode:String = "STOCK";
    static var matchMap:String = "";
    static var matchIsTeams:Bool = false;
    static var finalized:Null<GameReviewMatch> = null;
    static var savedReplayPath:Null<String> = null;
    static var stageMinX:Float = 0.0;
    static var stageMaxX:Float = 0.0;
    static var stageMaxY:Float = 0.0;
    static var stageBoundsInit:Bool = false;
    static var entStates:Map<Int, RecorderEntState> = new Map();
    static var lastInputMaskByEnt:Map<Int, Int> = new Map();
    static var lastInputTickByEnt:Map<Int, Int> = new Map();
    static var apiEloByUserId:Map<Int, {elo:Int, peak:Int, tier:String}> = new Map();
    static var apiEloPending:Map<Int, Bool> = new Map();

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
        matchEndedPending = false;
        startTick = -1;
        lastRecordedTick = -1;
        recordedStartTime = -1;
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
        lastInputMaskByEnt = new Map();
        lastInputTickByEnt = new Map();
        apiEloByUserId = new Map();
        apiEloPending = new Map();
        activeReplayRef = null;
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
            if (!st.active || oid == entId) continue;
            if (matchIsTeams && myTeam != 0 && st.team == myTeam) continue;
            var dx = st.x - px;
            var dy = st.y - py;
            var d2 = dx * dx + dy * dy;
            if (d2 <= 300.0 * 300.0 || (st.swinging && d2 <= 580.0 * 580.0)) return true;
        }
        return false;
    }

    static function releaseLiveRefs():Void {
        fold.reset();
        entStates = new Map();
        lastInputMaskByEnt = new Map();
        lastInputTickByEnt = new Map();
        rosterEntityRefs = new Map();
        attackSeqByEnt = new Map();
        throwSeqByEnt = new Map();
        roster = [];
        rosterByEnt = new Map();
    }

    public static function onMatchEnded():Void {
        // Drop live Entity references immediately so dead match graphs are never pinned between matches,
        // and mark matchEndedPending so a subsequent match cannot merge into this one even if finalize() hasn't run yet.
        matchEndedPending = true;
        rosterEntityRefs = new Map();
        entStates = new Map();
        lastInputMaskByEnt = new Map();
        lastInputTickByEnt = new Map();
        if (finalized != null) {
            releaseLiveRefs();
        }
    }

    static function isNewMatchByStartTime(core:Dynamic, isFinalized:Bool):Bool {
        try {
            var gst = port.runtime.As3.toInt(core.mGameStartTime);
            if (gst > 0) {
                if (recordedStartTime > 0 && gst != recordedStartTime) return true;
            } else if (isFinalized && recordedStartTime > 0) {
                return true;
            }
        } catch (_:Dynamic) {}
        return false;
    }

    public static function onSimTick(core:Dynamic, tickTime:UInt):Void {
        if (!isRecordableCore(core)) return;
        var t = port.runtime.As3.toInt(tickTime);
        if (finalized != null) {
            // Do not mutate a finished match; only start fresh if new match start time or a backward clock indicates a new match.
            if (matchEndedPending || (lastRecordedTick >= 0 && t + 500 < lastRecordedTick) || isNewMatchByStartTime(core, true)) {
                onMatchStart();
            } else {
                return;
            }
        } else if (recording && (matchEndedPending || (lastRecordedTick >= 0 && t + 2000 < lastRecordedTick) || isNewMatchByStartTime(core, false))) {
            // Handle back-to-back match / spectate swaps that skipped explicit reset hooks.
            onMatchStart();
        }
        matchEndedPending = false;
        lastRecordedTick = t;
        var gst = try port.runtime.As3.toInt(core.mGameStartTime) catch (_:Dynamic) 0;
        if (gst > 0 && recordedStartTime <= 0) recordedStartTime = gst;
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
        var restarted = false;

        var i = 0;
        while (i < len) {
            var ent:Dynamic = port.runtime.As3.index(ents, i);
            i++;
            if (!GameReviewEntityReflect.hasGameStats(ent)) continue;
            var entId = GameReviewEntityReflect.resolveEntId(core, ent);
            if (entId <= 0) continue;

            var prevRef = rosterEntityRefs.get(entId);
            if (!restarted && prevRef != null && prevRef != ent) {
                // Entity identity swapped for same entId without explicit reset hook: start a fresh match record.
                onMatchStart();
                lastRecordedTick = t;
                if (gst > 0) recordedStartTime = gst;
                recording = true;
                startTick = t;
                var meta = GameReviewEntityReflect.captureMatchMeta(core);
                matchMode = meta.mode;
                matchMap = meta.map;
                matchIsTeams = meta.isTeams;
                activeMask = 0;
                airMask = 0;
                wallMask = 0;
                restarted = true;
                i = 0;
                continue;
            }

            if (!rosterByEnt.exists(entId)) {
                addRosterEntity(core, ent, entId);
            }
            if (prevRef != ent) rosterEntityRefs.set(entId, ent);
            var slot = fold.slotFor(entId);
            if (slot < 0) continue;
            var bit = 1 << slot;
            if (GameReviewEntityReflect.isActiveEntity(ent)) {
                activeMask |= bit;
                var air = port.runtime.As3.toBool(ent.mbAirborne());
                var wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0;
                if (air) airMask |= bit;
                if (wall) wallMask |= bit;

                var px = GameReviewEntityReflect.readEntityX(ent);
                var py = GameReviewEntityReflect.readEntityY(ent);
                if (!air && !wall && (px != 0.0 || py != 0.0)) {
                    if (!stageBoundsInit) {
                        stageBoundsInit = true;
                        stageMinX = px;
                        stageMaxX = px;
                        stageMaxY = py;
                    } else {
                        if (px < stageMinX) stageMinX = px;
                        if (px > stageMaxX) stageMaxX = px;
                        if (py > stageMaxY) stageMaxY = py;
                    }
                }
                var swinging = GameReviewEntityReflect.isSwinging(ent);
                var rEntry = rosterByEnt.get(entId);
                var st = entStates.get(entId);
                if (st == null) {
                    st = new RecorderEntState();
                    entStates.set(entId, st);
                }
                st.active = true;
                st.x = px;
                st.y = py;
                st.air = air;
                st.wall = wall;
                st.swinging = swinging;
                st.team = rEntry != null ? rEntry.team : 0;
            } else {
                var st = entStates.get(entId);
                if (st != null) st.active = false;
            }

            try {
                if (ent.mPlayerInput != null) {
                    var curMask = port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(tickTime)) & INPUT_PRESS_MASK;
                    var prevMask = 0;
                    if (lastInputTickByEnt.exists(entId) && lastInputTickByEnt.get(entId) == t - 16) {
                        prevMask = lastInputMaskByEnt.get(entId);
                    } else if (t >= 16) {
                        prevMask = port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(port.runtime.As3.toUInt(t - 16))) & INPUT_PRESS_MASK;
                    }
                    lastInputTickByEnt.set(entId, t);
                    lastInputMaskByEnt.set(entId, curMask);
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
    }

    public static function onRollback(core:Dynamic, rollbackTick:UInt):Void {
        if (!recording || !isRecordableCore(core)) return;
        lastInputTickByEnt = new Map();
        lastInputMaskByEnt = new Map();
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
        var px = GameReviewEntityReflect.readEntityX(ent);
        var py = GameReviewEntityReflect.readEntityY(ent);
        var off = isOffStagePos(px, py, air, wall);
        var thr = hasNearbyThreat(entId, px, py);
        fold.recordDodge(
            port.runtime.As3.toInt(tickTime),
            entId,
            port.runtime.As3.toInt(dirMask),
            air,
            Math.round(px),
            Math.round(py),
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
        var px = GameReviewEntityReflect.readEntityX(ent);
        var py = GameReviewEntityReflect.readEntityY(ent);
        var off = isOffStagePos(px, py, air, wall);
        var thr = hasNearbyThreat(entId, px, py);
        fold.recordPowerUse(
            port.runtime.As3.toInt(tickTime), entId, info.key, info.name, info.weaponKey, seq, false,
            Math.round(px), Math.round(py), off, thr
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
        var px = (st != null && st.active) ? st.x : 0.0;
        var py = (st != null && st.active) ? st.y : 0.0;
        var off = (st != null && st.active) ? isOffStagePos(px, py, st.air, st.wall) : false;
        var thr = (st != null && st.active) ? hasNearbyThreat(entId, px, py) : false;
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
        var vx = GameReviewEntityReflect.readEntityX(victim);
        var vy = GameReviewEntityReflect.readEntityY(victim);
        var vOff = isOffStagePos(vx, vy, vAir, vWall);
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
            Math.round(vx),
            Math.round(vy),
            vOff,
            diMask
        );
    }

    public static function onKill(victim:Dynamic, killer:Dynamic, tickTime:UInt):Void {
        if (!recording || victim == null || !isRecordableCore(victim.owner)) return;
        var vicId = GameReviewEntityReflect.resolveEntId(victim.owner, victim);
        if (!rosterByEnt.exists(vicId)) return;
        var killerId = killer != null ? GameReviewEntityReflect.resolveEntId(killer.owner, killer) : 0;
        var vx = GameReviewEntityReflect.readEntityX(victim);
        var vy = GameReviewEntityReflect.readEntityY(victim);
        fold.recordKill(port.runtime.As3.toInt(tickTime), vicId, killerId, Math.round(vx), Math.round(vy), true);
    }

    static function fetchPlayerApiElo(userId:Int, matchRef:GameReviewMatch, replayPathGetter:Void->Null<String>, batch:{remaining:Int, dirty:Bool}):Void {
        if (userId <= 0 || apiEloByUserId.exists(userId) || apiEloPending.exists(userId)) return;
        apiEloPending.set(userId, true);
        batch.remaining++;
        var line = new RankedLine();
        line.userId = userId;
        RankedStats.fetch(line, function():Void {
            apiEloPending.remove(userId);
            if (batch.remaining > 0) batch.remaining--;
            if (line.elo > 0 || line.peak > 0) {
                var tier = line.tierStar() > 0 ? RankedStats.tierLabel(line.tierStar()) : "";
                apiEloByUserId.set(userId, {elo: line.elo, peak: line.peak, tier: tier});
                if (applyApiElos(matchRef)) {
                    batch.dirty = true;
                }
            }
            // Save sidecar cleanly for this specific match even if a rematch already started or one player finishes late.
            if (batch.dirty && (batch.remaining == 0 || matchRef != finalized)) {
                var rp = replayPathGetter();
                if (rp != null && rp != "") {
                    batch.dirty = false;
                    GameReviewStore.saveAsync(rp, matchRef);
                }
            }
        });
    }

    static function applyApiElos(m:Null<GameReviewMatch>):Bool {
        if (m == null) return false;
        return GameReviewStore.withMatchLock(function():Bool {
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
        });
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

        finalized = fold.build(matchMode, matchMap, matchIsTeams, roster, startTick);
        applyApiElos(finalized);
        lastMatchReview = finalized;
        var capturedMatch = finalized;
        var capturedReplayRef = { path: savedReplayPath };
        activeReplayRef = capturedReplayRef;
        var eloBatch = { remaining: 0, dirty: false };
        for (e in roster) {
            if (e.userId > 0) fetchPlayerApiElo(e.userId, capturedMatch, function() return capturedReplayRef.path, eloBatch);
        }
        Platform.log("game review finalized (" + roster.length + " players, " + finalized.events.length + " events)");
        if (savedReplayPath != null && savedReplayPath != "") {
            GameReviewStore.withMatchLock(() -> finalized.replayFile = haxe.io.Path.withoutDirectory(savedReplayPath));
            var ok = GameReviewStore.saveAsync(savedReplayPath, finalized);
            Platform.log("game review sidecar save (" + (ok ? "queued" : "FAILED") + "): " + finalized.replayFile);
        }
        releaseLiveRefs();
        return finalized;
    }

    static var activeReplayRef:{path:Null<String>} = null;

    public static function onReplaySaved(replayPath:String):Void {
        if (replayPath == null || replayPath == "") return;
        savedReplayPath = replayPath;
        lastReplayPath = replayPath;
        if (finalized == null) finalize();
        if (activeReplayRef != null) activeReplayRef.path = replayPath;
        if (finalized != null) {
            GameReviewStore.withMatchLock(() -> finalized.replayFile = haxe.io.Path.withoutDirectory(replayPath));
            var ok = GameReviewStore.saveAsync(replayPath, finalized);
            Platform.log("game review sidecar save on replay (" + (ok ? "queued" : "FAILED") + "): " + finalized.replayFile);
        }
    }
    #end
}

private class RecorderEntState {
    public var active:Bool = false;
    public var x:Float = 0.0;
    public var y:Float = 0.0;
    public var air:Bool = false;
    public var wall:Bool = false;
    public var swinging:Bool = false;
    public var team:Int = 0;

    public function new() {}
}
