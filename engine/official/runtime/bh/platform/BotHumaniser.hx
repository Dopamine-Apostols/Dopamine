package bh.platform;

typedef BotHumanProfile = {
    minFrames:Int,
    maxFrames:Int,
    errorPct:Int
};

private typedef BufferedSample = {
    srcFrame:Int,
    deliverFrame:Int,
    raw:UInt,
    bits:UInt
};

/**
 * Deterministic humanisation layer for CPU/training bots (Epic #17 / #14).
 *
 * Buffers bot input bits by a seeded reaction-time delay without mutating Brain's
 * internal KeyboardInput state, injects execution errors on fresh input transitions,
 * and maps Human (Easy..Chosen) ranks to real vanilla Brain difficulties.
 */
class BotHumaniser {
    public static final NAMES:Array<String> = ["Off", "Auto (Difficulty)", "Pushover", "Medium", "Hard", "Godlike"];
    static inline var HISTORY_WINDOW:Int = 96;

    public static var seed:UInt = 0;
    public static var reactionMinFrames:Int = 6;
    public static var reactionMaxFrames:Int = 15;
    public static var errorRatePct:Int = 5;

    static var histories:Map<Int, Array<BufferedSample>> = new Map();
    static var entityRanks:Map<Int, UInt> = new Map();
    static var seededFromCore:Bool = false;

    public static var mode(get, set):UInt;
    public static var enabled(get, never):Bool;

    public static function init():Void {
        Hooks.matchStarted.add(function():Void {
            reset(OnlineTraining.active ? OnlineTraining.seed : 0);
        });
        Hooks.matchEnded.add(function(_:Dynamic):Void {
            entityRanks = new Map();
            reset(0);
        });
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

    /**
     * Records a bot entity's Human rank (101..104) before Brain.InitializeDifficulty()
     * runs and returns the underlying vanilla difficulty (4/5/6/8) so Brain and its
     * state classes execute with full capability flags and tier behaviour.
     */
    public static function bindBrain(brain:Dynamic, rawDiff:UInt):UInt {
        var eid = 0;
        if (brain != null) {
            try {
                var ent:Dynamic = brain.mOwnerEnt;
                if (ent != null) eid = Std.int(ent.mEntID);
            } catch (_:Dynamic) {}
        }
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

    /**
     * Filters sampled mBotInput bits inside PlayerInput without mutating Brain's
     * KeyboardInput state. Returns rawBits unchanged when humanisation is inactive.
     */
    public static function filterSample(playerInput:Dynamic, timeMs:Dynamic, rawBits:UInt):UInt {
        if (playerInput == null) return rawBits;
        var ent:Dynamic = playerInput.mPlayerEnt;
        if (ent == null) return rawBits;

        if (!seededFromCore) {
            if (OnlineTraining.active) {
                seed = OnlineTraining.seed;
                seededFromCore = true;
            } else {
                try {
                    var core:Dynamic = playerInput.owner;
                    if (core != null) {
                        seed = port.runtime.As3.toUInt(core.mRandomSeed);
                        seededFromCore = true;
                    }
                } catch (_:Dynamic) {}
            }
        }

        var eid:Int = Std.int(ent.mEntID);
        var rank:UInt = rankForEntity(eid);
        var curMode:UInt = mode;
        if (!isHumanRank(rank) && curMode == 0) return rawBits;

        var brain:Dynamic = ent.m18kwNUcbJumped_protected;
        var diff:UInt = brain != null ? port.runtime.As3.toUInt(brain.mDifficulty) : 0;
        var effectiveMode:UInt = (isHumanRank(rank) && curMode < 2) ? 0 : curMode;
        var prof = profileFor(effectiveMode, isHumanRank(rank) ? rank : diff);
        var frame:UInt = cast Std.int(port.runtime.As3.toUInt(timeMs) / 16);
        return processInputProfile(eid, frame, rawBits, prof.minFrames, prof.maxFrames, prof.errorPct);
    }

    static function get_mode():UInt {
        var v = port.runtime.As3.toUInt(ModSettings.value("botHumaniser"));
        return v < NAMES.length ? v : 0;
    }

    static function set_mode(v:UInt):UInt {
        var next:UInt = v % NAMES.length;
        ModSettings.setValue("botHumaniser", next);
        return next;
    }

    static function get_enabled():Bool {
        return mode != 0;
    }

    public static function profileFor(selectedMode:UInt, difficulty:UInt):BotHumanProfile {
        var effDiff:UInt = switch (selectedMode) {
            case 2: 2; // Pushover
            case 3: 5; // Medium
            case 4: 6; // Hard
            case 5: 8; // Godlike (Chosen)
            default: vanillaDifficulty(difficulty);
        };
        if (effDiff <= 2) {
            return {minFrames: 14, maxFrames: 24, errorPct: 18};
        } else if (effDiff <= 4) {
            return {minFrames: 10, maxFrames: 18, errorPct: 10};
        } else if (effDiff == 5) {
            return {minFrames: 7, maxFrames: 14, errorPct: 5};
        } else if (effDiff <= 7) {
            return {minFrames: 5, maxFrames: 10, errorPct: 2};
        } else {
            return {minFrames: 3, maxFrames: 7, errorPct: 1};
        }
    }

    public static function applyProfile(selectedMode:UInt, difficulty:UInt):Void {
        var prof = profileFor(selectedMode, difficulty);
        reactionMinFrames = prof.minFrames;
        reactionMaxFrames = prof.maxFrames;
        errorRatePct = prof.errorPct;
    }

    public static function reset(matchSeed:UInt = 0):Void {
        seed = matchSeed;
        histories = new Map();
        seededFromCore = OnlineTraining.active || matchSeed != 0;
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

    /**
     * Processes a bot's intended input bits for `frame` using the active static
     * reaction/error configuration and returns the delayed/perturbed bits.
     */
    public static function processInput(entityId:Int, frame:UInt, bits:UInt):UInt {
        var rank = rankForEntity(entityId);
        if (!enabled && !isHumanRank(rank)) return bits;
        return processInputProfile(entityId, frame, bits, reactionMinFrames, reactionMaxFrames, errorRatePct);
    }

    public static function processInputProfile(
        entityId:Int,
        frame:UInt,
        bits:UInt,
        minFrames:Int,
        maxFrames:Int,
        errorPct:Int
    ):UInt {
        var minF = minFrames < 0 ? 0 : minFrames;
        var maxF = maxFrames < minF ? minF : maxFrames;
        var span = maxF - minF + 1;
        var frameInt:Int = cast frame;

        var hist = histories.get(entityId);
        if (hist == null) {
            hist = [];
            histories.set(entityId, hist);
        }

        // Rewind on P2P rollback or duplicate same-frame evaluation.
        while (hist.length > 0 && hist[hist.length - 1].srcFrame >= frameInt) {
            hist.pop();
        }

        var prevRaw:UInt = hist.length > 0 ? hist[hist.length - 1].raw : 0;
        var newEdges:UInt = bits & (~prevRaw);

        var delay:Int = minF + detRand(frame, (cast entityId) ^ 0xB07, span);
        var effectiveBits:UInt = bits;
        if (newEdges != 0 && errorPct > 0) {
            if (detRand(frame, (cast entityId) ^ 0xE22, 100) < errorPct) {
                effectiveBits = bits & (~newEdges);
            }
        }

        hist.push({
            srcFrame: frameInt,
            deliverFrame: frameInt + delay,
            raw: bits,
            bits: effectiveBits
        });

        while (hist.length > HISTORY_WINDOW && hist[1].deliverFrame <= frameInt) {
            hist.shift();
        }

        var i = hist.length - 1;
        while (i >= 0) {
            if (hist[i].deliverFrame <= frameInt) {
                return hist[i].bits;
            }
            i--;
        }
        return 0;
    }
}
