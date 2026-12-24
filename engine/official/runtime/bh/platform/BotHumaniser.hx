package bh.platform;

typedef BotHumanProfile = {
    minFrames:Int,
    maxFrames:Int,
    errorPct:Int,
    dodgeSuppressPct:Int,
    attackThrottlePct:Int,
    sigBiasPct:Int
};

private typedef QueuedInput = {
    frame:UInt,
    bits:UInt
};

private typedef BotSnapshot = {
    frame:UInt,
    queue:Array<QueuedInput>,
    lastOutput:UInt,
    lastRawBits:UInt,
    reactionDelay:UInt,
    lastReactionAt:UInt,
    errorUntilFrame:UInt,
    errorMode:Int,
    errorDirBit:UInt
};

private typedef BotState = {
    queue:Array<QueuedInput>,
    lastOutput:UInt,
    lastRawBits:UInt,
    reactionDelay:UInt,
    lastReactionAt:UInt,
    errorUntilFrame:UInt,
    errorMode:Int,
    errorDirBit:UInt,
    snapshots:Array<BotSnapshot>
};

/**
 * Deterministic, rollback-safe humaniser & playstyle engine for CPU/training bots (Epic #17 / #12 / #14 / #15).
 *
 * - Difficulty modes: Off (0), Auto (Difficulty) (1), Pushover (2), Medium (3), Hard (4), Godlike (5),
 *   plus per-bot Training Menu Human (Easy..Chosen) ranks (101..104 -> vanilla 4/5/6/8).
 * - Playstyles: Balanced (0), Aggressive (1), Defensive (2), Edge-Guarder (3), Sig-Heavy (4).
 * - Reads Brain via structural reflection (`OnlineTraining.entityBrain`) and filters sampled `mBotInput`
 *   in `PlayerInput` without mutating Brain's internal `KeyboardInput.mIsDownState`.
 * - Preserves monotonic delivery order (no Head-of-Line blocking) and snapshots per-tick state for P2P rollback.
 */
class BotHumaniser {
    public static final NAMES:Array<String> = ["Off", "Auto (Difficulty)", "Pushover", "Medium", "Hard", "Godlike"];
    public static final PLAYSTYLES:Array<String> = ["Balanced", "Aggressive", "Defensive", "Edge-Guarder", "Sig-Heavy"];

    static inline var DIR_MASK:UInt = 0x0F;
    static inline var BIT_UP:UInt = 1;
    static inline var BIT_DOWN:UInt = 2;
    static inline var BIT_LEFT:UInt = 4;
    static inline var BIT_RIGHT:UInt = 8;
    static inline var BIT_JUMP:UInt = 16;
    static inline var BIT_HEAVY:UInt = 64;
    static inline var BIT_LIGHT:UInt = 128;
    static inline var BIT_DODGE:UInt = 256;
    static inline var ACTION_MASK:UInt = 16 | 64 | 128 | 256 | 512;

    static inline var STYLE_BALANCED:Int = 0;
    static inline var STYLE_AGGRESSIVE:Int = 1;
    static inline var STYLE_DEFENSIVE:Int = 2;
    static inline var STYLE_EDGEGUARD:Int = 3;
    static inline var STYLE_SIGHEAVY:Int = 4;

    static inline var ERR_NONE:Int = 0;
    static inline var ERR_DROP_ACTION:Int = 1;
    static inline var ERR_MISDIRECT:Int = 2;
    static inline var ERR_LATE_RELEASE:Int = 3;

    static inline var MAX_SNAPSHOTS:Int = 64;

    public static var seed:UInt = 0;
    public static var reactionMinFrames:Int = 7;
    public static var reactionMaxFrames:Int = 14;
    public static var errorRatePct:Int = 5;
    public static var dodgeSuppressPct:Int = 20;
    public static var attackThrottlePct:Int = 6;
    public static var sigBiasPct:Int = 0;

    static var states:Map<Int, BotState> = new Map();
    static var entityRanks:Map<Int, UInt> = new Map();
    static var lastBrainStyleKey:Map<Int, Int> = new Map();
    static var baseBrainParams:Map<Int, Dynamic> = new Map();
    static var initReentry:Bool = false;
    static var seededFromCore:Bool = false;
    static var syncedMode:Int = -1;
    static var syncedStyle:Int = -1;

    public static var mode(get, set):UInt;
    public static var playstyle(get, set):UInt;
    public static var enabled(get, never):Bool;

    public static function init():Void {
        Hooks.matchStarted.add(function():Void {
            var s:UInt = 0;
            if (OnlineTraining.active) {
                s = OnlineTraining.seed;
            } else {
                var c = OnlineTraining.core();
                if (c != null) {
                    try s = port.runtime.As3.toUInt(c.mRandomSeed) catch (_:Dynamic) {}
                }
            }
            reset(s);
        });
        Hooks.matchEnded.add(function(_:Dynamic):Void {
            entityRanks = new Map();
            reset(0);
        });
        Hooks.rollback.add(onRollback);
        Hooks.settingsAttached.add(function(_:Dynamic):Void {
            cachedMode = -1;
            cachedPlaystyle = -1;
        });
        #if !eval
        Hooks.dropdownBuilt.add(onPartyDropdown);
        #end
    }

    static var cachedMode:Int = -1;
    static var cachedPlaystyle:Int = -1;

    static function get_mode():UInt {
        if (OnlineTraining.active && syncedMode >= 0) return cast syncedMode;
        if (!OnlineTraining.active) syncedMode = -1;
        if (cachedMode < 0) {
            var v = port.runtime.As3.toUInt(ModSettings.value("botHumaniser"));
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
            ModSettings.setValue("botHumaniser", next);
        }
        return next;
    }

    static function get_playstyle():UInt {
        if (OnlineTraining.active && syncedStyle >= 0) return cast syncedStyle;
        if (!OnlineTraining.active) syncedStyle = -1;
        if (cachedPlaystyle < 0) {
            var v = port.runtime.As3.toUInt(ModSettings.value("botPlaystyle"));
            cachedPlaystyle = v < PLAYSTYLES.length ? cast v : 0;
        }
        return cast cachedPlaystyle;
    }

    static function set_playstyle(v:UInt):UInt {
        var next:UInt = v % PLAYSTYLES.length;
        if (OnlineTraining.suppressSave || (OnlineTraining.active && OnlineTraining.localSlot != 0)) {
            syncedStyle = cast next;
        } else {
            syncedStyle = -1;
            cachedPlaystyle = cast next;
            ModSettings.setValue("botPlaystyle", next);
        }
        return next;
    }

    static function get_enabled():Bool {
        return mode != 0;
    }

    public static inline function isHumanRank(rank:UInt):Bool {
        return rank >= 101 && rank <= 104;
    }

    public static function vanillaDifficulty(rank:UInt):UInt {
        return switch (rank) {
            case 101: 4; // Human (Easy)
            case 102: 5; // Human (Medium)
            case 103: 6; // Human (Hard)
            case 104: 8; // Human (Chosen)
            default: rank;
        };
    }

    public static inline function isTrainerDrill(difficulty:UInt):Bool {
        return difficulty == 1 || (difficulty >= 10 && difficulty <= 15) || difficulty == 99;
    }

    public static function isActiveFor(difficulty:UInt):Bool {
        return !isTrainerDrill(difficulty) && (mode != 0 || isHumanRank(difficulty));
    }

    public static function isActiveForEntity(entityId:Int, difficulty:UInt):Bool {
        if (isTrainerDrill(difficulty)) return false;
        return mode != 0 || isHumanRank(difficulty) || isHumanRank(rankForEntity(entityId));
    }

    /**
     * Records a bot entity's Human rank (101..104) before Brain.InitializeDifficulty()
     * runs and returns the underlying vanilla difficulty (4/5/6/8) so Brain and its
     * state classes execute with full capability flags and tier behaviour.
     */
    public static function bindBrain(brain:Dynamic, rawDiff:UInt):UInt {
        var eid = brain != null ? entityIdOf(brain.mOwnerEnt) : 0;
        if (eid > 0) {
            if (isHumanRank(rawDiff)) {
                entityRanks.set(eid, rawDiff);
            } else if (rawDiff != 1) {
                entityRanks.remove(eid);
            }
        }
        return vanillaDifficulty(rawDiff);
    }

    public static function rankForEntity(entityId:Int):UInt {
        return entityRanks.exists(entityId) ? entityRanks.get(entityId) : 0;
    }

    static function effectiveDifficulty(selectedMode:UInt, difficulty:UInt):UInt {
        return switch (selectedMode) {
            case 2: 2; // Pushover
            case 3: 5; // Medium
            case 4: 6; // Hard
            case 5: 8; // Godlike (Chosen)
            default: vanillaDifficulty(difficulty);
        };
    }

    public static function profileFor(selectedMode:UInt, difficulty:UInt, style:Int = -1):BotHumanProfile {
        var effDiff = effectiveDifficulty(selectedMode, difficulty);
        var st:Int = style >= 0 ? (style % PLAYSTYLES.length) : cast playstyle;
        var minF:Int;
        var maxF:Int;
        var err:Int;
        var dodgeSup:Int;
        var atkThrot:Int;
        if (effDiff <= 2) {
            minF = 14; maxF = 24; err = 18; dodgeSup = 45; atkThrot = 20;
        } else if (effDiff <= 4) {
            minF = 10; maxF = 18; err = 10; dodgeSup = 32; atkThrot = 12;
        } else if (effDiff == 5) {
            minF = 7; maxF = 14; err = 5; dodgeSup = 20; atkThrot = 6;
        } else if (effDiff <= 7) {
            minF = 5; maxF = 10; err = 2; dodgeSup = 10; atkThrot = 2;
        } else {
            minF = 3; maxF = 7; err = 1; dodgeSup = 5; atkThrot = 0;
        }

        var sigBias = 0;
        switch (st) {
            case STYLE_AGGRESSIVE:
                if (minF > 2) minF--;
                if (maxF > minF + 1) maxF--;
                atkThrot = Std.int(atkThrot / 2);
                dodgeSup += 6;
            case STYLE_DEFENSIVE:
                atkThrot += 18;
                dodgeSup = dodgeSup > 8 ? dodgeSup - 8 : 0;
            case STYLE_EDGEGUARD:
                atkThrot = 0;
            case STYLE_SIGHEAVY:
                sigBias = 35;
            default:
        }

        return {
            minFrames: minF,
            maxFrames: maxF,
            errorPct: err,
            dodgeSuppressPct: dodgeSup,
            attackThrottlePct: atkThrot,
            sigBiasPct: sigBias
        };
    }

    public static function applyProfile(selectedMode:UInt, difficulty:UInt, style:Int = -1):BotHumanProfile {
        var prof = profileFor(selectedMode, difficulty, style);
        reactionMinFrames = prof.minFrames;
        reactionMaxFrames = prof.maxFrames;
        errorRatePct = prof.errorPct;
        dodgeSuppressPct = prof.dodgeSuppressPct;
        attackThrottlePct = prof.attackThrottlePct;
        sigBiasPct = prof.sigBiasPct;
        return prof;
    }

    public static function reset(matchSeed:UInt = 0):Void {
        seed = matchSeed;
        states = new Map();
        lastBrainStyleKey = new Map();
        baseBrainParams = new Map();
        seededFromCore = OnlineTraining.active || matchSeed != 0;
    }

    static function ensureState(entityId:Int):BotState {
        var st = states.get(entityId);
        if (st == null) {
            st = {
                queue: [],
                lastOutput: 0,
                lastRawBits: 0,
                reactionDelay: 0,
                lastReactionAt: 0,
                errorUntilFrame: 0,
                errorMode: ERR_NONE,
                errorDirBit: 0,
                snapshots: []
            };
            states.set(entityId, st);
        }
        return st;
    }

    static function cloneQueue(q:Array<QueuedInput>):Array<QueuedInput> {
        var out:Array<QueuedInput> = [];
        for (item in q) out.push({frame: item.frame, bits: item.bits});
        return out;
    }

    static function saveSnapshot(st:BotState, frame:UInt):Void {
        var snaps = st.snapshots;
        while (snaps.length > 0 && snaps[snaps.length - 1].frame >= frame) {
            snaps.pop();
        }
        snaps.push({
            frame: frame,
            queue: cloneQueue(st.queue),
            lastOutput: st.lastOutput,
            lastRawBits: st.lastRawBits,
            reactionDelay: st.reactionDelay,
            lastReactionAt: st.lastReactionAt,
            errorUntilFrame: st.errorUntilFrame,
            errorMode: st.errorMode,
            errorDirBit: st.errorDirBit
        });
        if (snaps.length > MAX_SNAPSHOTS) snaps.shift();
    }

    static function restoreStateBefore(st:BotState, frame:UInt):Void {
        var snaps = st.snapshots;
        var hit:Null<BotSnapshot> = null;
        var i = snaps.length - 1;
        while (i >= 0) {
            if (snaps[i].frame < frame) {
                hit = snaps[i];
                break;
            }
            i--;
        }
        if (hit != null) {
            st.queue = cloneQueue(hit.queue);
            st.lastOutput = hit.lastOutput;
            st.lastRawBits = hit.lastRawBits;
            st.reactionDelay = hit.reactionDelay;
            st.lastReactionAt = hit.lastReactionAt;
            st.errorUntilFrame = hit.errorUntilFrame;
            st.errorMode = hit.errorMode;
            st.errorDirBit = hit.errorDirBit;
            while (snaps.length > 0 && snaps[snaps.length - 1].frame >= frame) snaps.pop();
        } else {
            st.queue = [];
            st.lastOutput = 0;
            st.lastRawBits = 0;
            st.reactionDelay = 0;
            st.lastReactionAt = 0;
            st.errorUntilFrame = 0;
            st.errorMode = ERR_NONE;
            st.errorDirBit = 0;
            st.snapshots = [];
        }
    }

    /** Restores per-entity state to just before `frame` so re-simulating `frame..` is deterministic. */
    public static function onRollbackFrame(frame:UInt):Void {
        for (_ => st in states) {
            restoreStateBefore(st, frame);
        }
    }

    static function onRollback(_core:Dynamic, rollbackTimeMs:Dynamic):Void {
        var frame:UInt = port.runtime.As3.toUInt(rollbackTimeMs) >> 4;
        onRollbackFrame(frame);
    }

    // Deterministic hash-based PRNG in [0, bound) matching OnlineTraining.detRand.
    public static function detRand(time:UInt, salt:UInt, bound:Int):Int {
        if (bound <= 1) return 0;
        var x:Int = (cast time) ^ (cast seed) ^ (cast salt);
        x = (x ^ (x >>> 16)) * 0x45d9f3b;
        x = (x ^ (x >>> 16)) * 0x45d9f3b;
        x = x ^ (x >>> 16);
        var u:Int = x & 0x7fffffff;
        return u % bound;
    }

    static function sampleDelay(entityId:Int, frame:UInt, minFrames:Int, maxFrames:Int):UInt {
        var minF = minFrames < 0 ? 0 : minFrames;
        var maxF = maxFrames < minF ? minF : maxFrames;
        var span = maxF - minF + 1;
        return cast (minF + detRand(frame, (cast entityId) ^ 0xB07, span));
    }

    /**
     * Processes a bot's raw input bits for `frame` using the active static
     * reaction/error/sig-bias configuration and returns the delayed/perturbed bits.
     */
    public static function processInput(
        entityId:Int,
        frame:UInt,
        bits:UInt,
        difficulty:UInt = 0,
        airborne:Bool = false,
        offStage:Bool = false
    ):UInt {
        if (!isActiveForEntity(entityId, difficulty)) return bits;
        return processInputProfile(
            entityId,
            frame,
            bits,
            reactionMinFrames,
            reactionMaxFrames,
            errorRatePct,
            sigBiasPct,
            airborne,
            offStage
        );
    }

    public static function processInputProfile(
        entityId:Int,
        frame:UInt,
        bits:UInt,
        minFrames:Int,
        maxFrames:Int,
        errorPct:Int,
        sigPct:Int = 0,
        airborne:Bool = false,
        offStage:Bool = false
    ):UInt {
        var st = ensureState(entityId);
        // Auto-rewind if re-evaluating an earlier or equal frame (rollback or duplicate frame tick).
        if (st.snapshots.length > 0 && st.snapshots[st.snapshots.length - 1].frame >= frame) {
            restoreStateBefore(st, frame);
        }

        var prevRaw = st.lastRawBits;
        var newIntent = (bits != prevRaw) && ((bits & ACTION_MASK) != (prevRaw & ACTION_MASK) || (bits & DIR_MASK) != (prevRaw & DIR_MASK));
        if (st.reactionDelay == 0 || newIntent || frame >= st.lastReactionAt + 12) {
            st.reactionDelay = sampleDelay(entityId, frame, minFrames, maxFrames);
            st.lastReactionAt = frame;
        }
        st.lastRawBits = bits;

        var effectiveBits = bits;
        var newlyPressedAction = (bits & ~prevRaw) & ACTION_MASK;

        // Playstyle: Sig-Heavy occasionally substitutes grounded Light -> Heavy/Sig
        if (sigPct > 0 && !airborne && !offStage && (newlyPressedAction & BIT_LIGHT) != 0) {
            if (detRand(frame, (cast entityId) ^ 0x516, 100) < sigPct) {
                effectiveBits = (effectiveBits & ~BIT_LIGHT) | BIT_HEAVY;
            }
        }

        // Execution error model: triggered on fresh action edges or directional slips (never off-stage self-SDs)
        if (frame < st.errorUntilFrame) {
            switch (st.errorMode) {
                case ERR_DROP_ACTION:
                    effectiveBits = effectiveBits & ~ACTION_MASK;
                case ERR_MISDIRECT:
                    if (!offStage) {
                        effectiveBits = (effectiveBits & ~DIR_MASK) | st.errorDirBit;
                    }
                case ERR_LATE_RELEASE:
                    effectiveBits = effectiveBits | (st.lastOutput & (BIT_LEFT | BIT_RIGHT | BIT_HEAVY));
                default:
            }
        } else if (newlyPressedAction != 0 && errorPct > 0 && !offStage) {
            if (detRand(frame, (cast entityId) ^ 0xE22, 100) < errorPct) {
                var kindRoll = detRand(frame, (cast entityId) ^ 0xE33, 10);
                if (kindRoll < 5) {
                    st.errorMode = ERR_DROP_ACTION;
                    st.errorUntilFrame = frame + 2 + detRand(frame, (cast entityId) ^ 0xE44, 2);
                    effectiveBits = effectiveBits & ~ACTION_MASK;
                } else if (kindRoll < 8 && (effectiveBits & DIR_MASK) != 0) {
                    st.errorMode = ERR_MISDIRECT;
                    st.errorUntilFrame = frame + 3;
                    var dirChoice = detRand(frame, (cast entityId) ^ 0xE55, 4);
                    st.errorDirBit = switch (dirChoice) {
                        case 0: BIT_LEFT;
                        case 1: BIT_RIGHT;
                        case 2: BIT_UP;
                        default: BIT_DOWN;
                    };
                    effectiveBits = (effectiveBits & ~DIR_MASK) | st.errorDirBit;
                } else {
                    st.errorMode = ERR_LATE_RELEASE;
                    st.errorUntilFrame = frame + 3;
                }
            }
        }

        // Monotonic delivery timestamp prevents Head-of-Line blocking across variable reaction delays
        var deliverFrame:UInt = frame + st.reactionDelay;
        var q = st.queue;
        if (q.length > 0 && q[q.length - 1].frame > deliverFrame) {
            deliverFrame = q[q.length - 1].frame;
        }
        q.push({frame: deliverFrame, bits: effectiveBits});

        var out:UInt = st.lastOutput;
        while (q.length > 0 && q[0].frame <= frame) {
            out = q.shift().bits;
        }
        st.lastOutput = out;
        saveSnapshot(st, frame);
        return out;
    }

    static function entityIdOf(ent:Dynamic):Int {
        if (ent == null) return 0;
        try {
            var id = Std.int(ent.mEntID);
            if (id > 0) return id;
        } catch (_:Dynamic) {}
        #if !eval
        return GameReviewEntityReflect.resolveEntId(null, ent);
        #else
        return 0;
        #end
    }

    static function ensureMatchSeed(core:Dynamic):Void {
        if (seededFromCore) return;
        if (OnlineTraining.active) {
            seed = OnlineTraining.seed;
            seededFromCore = true;
            return;
        }
        if (core == null) return;
        try {
            var s = port.runtime.As3.toUInt(core.mRandomSeed);
            if (s != 0) {
                seed = s;
                seededFromCore = true;
            }
        } catch (_:Dynamic) {}
    }

    static function isReplayPlayback(core:Dynamic):Bool {
        if (core == null) return false;
        try return (port.runtime.As3.toUInt(core.mGameState) & (1024 | 2048 | 8192)) != 0 catch (_:Dynamic) return false;
    }

    /**
     * Filters sampled mBotInput bits inside PlayerInput without mutating Brain's
     * internal KeyboardInput state. Returns rawBits unchanged when humanisation is inactive.
     */
    public static function filterSample(playerInput:Dynamic, timeMs:Dynamic, rawBits:UInt):UInt {
        if (playerInput == null) return rawBits;
        if (OnlineTraining.active && OnlineTraining.localSlot != 0) return rawBits;
        var core:Dynamic = playerInput.owner;
        if (isReplayPlayback(core)) return rawBits;
        var ent:Dynamic = playerInput.mPlayerEnt;
        if (ent == null) return rawBits;

        ensureMatchSeed(core);

        var eid:Int = entityIdOf(ent);
        var brain:Dynamic = OnlineTraining.entityBrain(ent);
        var diff:UInt = brain != null ? port.runtime.As3.toUInt(brain.mDifficulty) : 0;
        if (!isActiveForEntity(eid, diff)) return rawBits;

        var rank:UInt = rankForEntity(eid);
        var curMode:UInt = mode;
        var effectiveMode:UInt = (isHumanRank(rank) && curMode < 2) ? 0 : curMode;
        var effectiveDiff:UInt = isHumanRank(rank) ? rank : diff;
        var prof = applyProfile(effectiveMode, effectiveDiff);

        var frame:UInt = port.runtime.As3.toUInt(timeMs) >> 4;
        var air:Bool = false;
        var offStage:Bool = false;
        try {
            air = port.runtime.As3.toBool(ent.mbAirborne());
            if (brain != null && brain.mCurrState != null && brain.mCurrState.stateName == "HardRecovery") {
                offStage = true;
            }
        } catch (_:Dynamic) {}

        return processInputProfile(
            eid,
            frame,
            rawBits,
            prof.minFrames,
            prof.maxFrames,
            prof.errorPct,
            prof.sigBiasPct,
            air,
            offStage
        );
    }

    /** Called at top of Brain.InitializeDifficulty(). Applies mode/playstyle modifiers when active. */
    public static function onInitDifficulty(brain:Dynamic):Bool {
        if (brain == null || initReentry) return false;
        var eid = entityIdOf(brain.mOwnerEnt);
        var origDiff:UInt = port.runtime.As3.toUInt(brain.mDifficulty);
        baseBrainParams.remove(eid);
        lastBrainStyleKey.remove(eid);
        if (eid > 0 && !isHumanRank(origDiff) && origDiff != 1) {
            entityRanks.remove(eid);
        }
        if (!isActiveForEntity(eid, origDiff)) return false;

        initReentry = true;
        try {
            brain.InitializeDifficulty();
            captureBaseBrainParams(brain);
            applyBrainProfile(brain);
        } catch (e:Dynamic) {
            Platform.log("BotHumaniser.onInitDifficulty error: " + Std.string(e));
        }
        initReentry = false;
        return true;
    }

    static function captureBaseBrainParams(brain:Dynamic):Void {
        var eid = entityIdOf(brain.mOwnerEnt);
        try {
            baseBrainParams.set(eid, {
                dodgeChance: port.runtime.As3.toFloat(brain.mDodgeChance),
                dodgeInterval: port.runtime.As3.toUInt(brain.mDodgeInterval),
                fleeUntil: port.runtime.As3.toUInt(brain.mFleeUntilTime),
                failMinRange: port.runtime.As3.toUInt(brain.mFailedMinRangeCount),
                smashMin: port.runtime.As3.toUInt(brain.mReleaseSmashMinTime),
                smashRange: port.runtime.As3.toUInt(brain.mReleaseSmashRange),
                catchThrown: port.runtime.As3.toFloat(brain.mCatchThrownChance)
            });
        } catch (_:Dynamic) {}
    }

    public static function applyBrainProfile(brain:Dynamic):Void {
        if (brain == null) return;
        var eid = entityIdOf(brain.mOwnerEnt);
        var base = baseBrainParams.get(eid);
        if (base == null) {
            captureBaseBrainParams(brain);
            base = baseBrainParams.get(eid);
        }
        if (base == null) return;
        var curMode:UInt = mode;
        var st:Int = cast playstyle;
        var diff:UInt = port.runtime.As3.toUInt(brain.mDifficulty);
        var active = isActiveForEntity(eid, diff);
        var key = ((active ? 1 : 0) << 12) | ((cast curMode) << 4) | st;
        lastBrainStyleKey.set(eid, key);

        try {
            var dc:Float = base.dodgeChance;
            var di:UInt = base.dodgeInterval;
            var flee:UInt = base.fleeUntil;
            var fail:UInt = base.failMinRange;
            var sMin:UInt = base.smashMin;
            var sRng:UInt = base.smashRange;
            var catchC:Float = base.catchThrown;

            if (active) {
                if (curMode >= 2) {
                    switch (curMode) {
                        case 2: // Pushover
                            dc = 0.0; di = 0; flee = 320; fail = 128; sMin = 500; sRng = 1000; catchC = 0.0;
                        case 3: // Medium
                            dc = 0.15; di = 25; flee = 144; fail = 48; sMin = 200; sRng = 300; catchC = 0.05;
                        case 4: // Hard
                            dc = 0.9; di = 16; flee = 80; fail = 0; sMin = 0; sRng = 0; catchC = 1.0;
                        case 5: // Godlike
                            dc = 1.0; di = 16; flee = 0; fail = 0; sMin = 0; sRng = 0; catchC = 1.0;
                        default:
                    }
                }
                switch (st) {
                    case STYLE_AGGRESSIVE:
                        flee = Std.int(flee * 0.45);
                        fail = Std.int(fail * 0.4);
                        dc = dc * 0.85;
                    case STYLE_DEFENSIVE:
                        flee = Std.int(flee * 1.6) + 48;
                        fail = Std.int(fail * 1.5) + 16;
                        dc = Math.min(1.0, dc * 1.2 + 0.1);
                        di = di > 32 ? di - 16 : di;
                    case STYLE_EDGEGUARD:
                        flee = 0;
                        fail = Std.int(fail * 0.5);
                        catchC = Math.max(catchC, 0.75);
                    case STYLE_SIGHEAVY:
                        sMin = sMin + 60;
                        sRng = sRng + 220;
                    default:
                }
            }
            brain.mDodgeChance = dc;
            brain.mDodgeInterval = di;
            brain.mFleeUntilTime = flee;
            brain.mFailedMinRangeCount = fail;
            brain.mReleaseSmashMinTime = sMin;
            brain.mReleaseSmashRange = sRng;
            brain.mCatchThrownChance = catchC;
        } catch (_:Dynamic) {}
    }

    /** Called at top of Brain.Think(timeMs): refreshes Brain playstyle params if toggled mid-match. */
    public static function onBrainThink(brain:Dynamic, _timeMs:Dynamic):Void {
        if (brain == null) return;
        var diff:UInt = port.runtime.As3.toUInt(brain.mDifficulty);
        if (isTrainerDrill(diff)) return;
        var eid = entityIdOf(brain.mOwnerEnt);
        var active = isActiveForEntity(eid, diff);
        var key = ((active ? 1 : 0) << 12) | ((cast mode) << 4) | (cast playstyle);
        if (lastBrainStyleKey.get(eid) != key) {
            applyBrainProfile(brain);
        }
    }

    /** Suppresses frame-1 clairvoyant PredictWillHit dodges probabilistically based on rank & playstyle. */
    public static function shouldSuppressDodgeCheck(brain:Dynamic, timeMs:Dynamic):Bool {
        if (brain == null) return false;
        var eid = entityIdOf(brain.mOwnerEnt);
        var diff:UInt = port.runtime.As3.toUInt(brain.mDifficulty);
        if (!isActiveForEntity(eid, diff)) return false;
        var rank:UInt = rankForEntity(eid);
        var curMode:UInt = mode;
        var effMode:UInt = (isHumanRank(rank) && curMode < 2) ? 0 : curMode;
        var prof = applyProfile(effMode, isHumanRank(rank) ? rank : diff);
        if (prof.dodgeSuppressPct <= 0) return false;
        var frame:UInt = port.runtime.As3.toUInt(timeMs) >> 4;
        return detRand(frame, (cast eid) ^ 0xD0D, 100) < prof.dodgeSuppressPct;
    }

    /** Shapes attack pacing per difficulty and playstyle (Aggressive/Edge-Guarder pressure vs Defensive patience). */
    public static function shouldThrottleFirePower(brain:Dynamic, timeMs:Dynamic):Bool {
        if (brain == null) return false;
        var eid = entityIdOf(brain.mOwnerEnt);
        var diff:UInt = port.runtime.As3.toUInt(brain.mDifficulty);
        if (!isActiveForEntity(eid, diff)) return false;
        var rank:UInt = rankForEntity(eid);
        var curMode:UInt = mode;
        var effMode:UInt = (isHumanRank(rank) && curMode < 2) ? 0 : curMode;
        var prof = applyProfile(effMode, isHumanRank(rank) ? rank : diff);
        var pct = prof.attackThrottlePct;
        if (playstyle == STYLE_EDGEGUARD) {
            try {
                var tgt:Dynamic = brain.mTarget;
                if (tgt != null && port.runtime.As3.toBool(tgt.mbAirborne())) pct = 0;
            } catch (_:Dynamic) {}
        }
        if (pct <= 0) return false;
        var frame:UInt = port.runtime.As3.toUInt(timeMs) >> 4;
        return detRand(frame, (cast eid) ^ 0xA77, 100) < pct;
    }

    #if !eval
    static function onPartyDropdown(screen:Dynamic):Void {
        if (screen == null || !Std.isOfType(screen, ScreenParty)) return;
        try {
            var party:ScreenParty = cast screen;
            var core:Dynamic = party.owner;
            if (core == null || core.mCustomGameData == null) return;
            var player:CustomGamePlayer = core.mCustomGameData.GetPlayerAtPlayerIndex(party.mCursorLocation);
            if (player == null || !port.runtime.As3.toBool(player.IsABot())) return;

            var dd:UIDropdownMenu = party.mDropdownMenu;
            if (dd == null) return;
            var humanPrefix = "Bot Human: ";
            var stylePrefix = "Bot Style: ";
            if (dd.mOptionNames != null) {
                var len = port.runtime.As3.toInt(dd.mOptionNames.length);
                for (i in 0...len) {
                    var nm = Std.string(port.runtime.As3.index(dd.mOptionNames, i));
                    if (StringTools.startsWith(nm, humanPrefix) || StringTools.startsWith(nm, stylePrefix)) return;
                }
            }
            var humanIdx = dd.mOptionNames != null ? port.runtime.As3.toInt(dd.mOptionNames.length) : 0;
            dd.LoadOption(humanPrefix + NAMES[mode], "", function(fwd:Bool):Void {
                var delta = fwd ? 1 : (NAMES.length - 1);
                mode = (mode + delta) % NAMES.length;
                try {
                    if (dd.mOptionNames != null && humanIdx < port.runtime.As3.toInt(dd.mOptionNames.length)) {
                        port.runtime.As3.setIndex(dd.mOptionNames, humanIdx, humanPrefix + NAMES[mode]);
                        dd.UpdateOptions();
                        dd.UpdateFrame();
                    }
                } catch (_:Dynamic) {}
            }, true, true, false);
            var styleIdx = dd.mOptionNames != null ? port.runtime.As3.toInt(dd.mOptionNames.length) : 0;
            dd.LoadOption(stylePrefix + PLAYSTYLES[playstyle], "", function(fwd:Bool):Void {
                var delta = fwd ? 1 : (PLAYSTYLES.length - 1);
                playstyle = (playstyle + delta) % PLAYSTYLES.length;
                try {
                    if (dd.mOptionNames != null && styleIdx < port.runtime.As3.toInt(dd.mOptionNames.length)) {
                        port.runtime.As3.setIndex(dd.mOptionNames, styleIdx, stylePrefix + PLAYSTYLES[playstyle]);
                        dd.UpdateOptions();
                        dd.UpdateFrame();
                    }
                } catch (_:Dynamic) {}
            }, true, true, false);
            if (port.runtime.As3.toBool(dd.mbActive) && port.runtime.As3.toBool(dd.mbRedraw)) {
                dd.UpdateOptions();
                dd.UpdateFrame();
                dd.mbRedraw = false;
            }
        } catch (e:Dynamic) {
            Platform.log("bot humaniser party dropdown: " + Std.string(e));
        }
    }
    #end
}
