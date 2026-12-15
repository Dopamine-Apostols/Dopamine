package bh.platform;

/**
 * Deterministic humanisation foundation for CPU/training bots (Epic #17 / #14).
 *
 * Buffers bot input bits by a seeded reaction-time delay and optionally injects
 * execution errors. When disabled (mode == 0), returns inputs unchanged.
 */
class BotHumaniser {
    public static final NAMES:Array<String> = ["Off", "On"];

    public static var seed:UInt = 0;
    public static var reactionMinFrames:Int = 6;
    public static var reactionMaxFrames:Int = 15;
    public static var errorRatePct:Int = 5;

    static var queues:Map<Int, Array<{frame:UInt, bits:UInt}>> = new Map();
    static var lastOutput:Map<Int, UInt> = new Map();

    public static var mode(get, set):UInt;

    public static var enabled(get, never):Bool;

    public static function init():Void {
        Hooks.matchStarted.add(function():Void {
            reset(OnlineTraining.active ? OnlineTraining.seed : 0);
        });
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

    public static function reset(matchSeed:UInt = 0):Void {
        seed = matchSeed;
        queues = new Map();
        lastOutput = new Map();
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
     * Processes a bot's intended input bits for `frame` and returns the
     * delayed/perturbed bits to apply this frame.
     */
    public static function processInput(entityId:Int, frame:UInt, bits:UInt):UInt {
        if (!enabled) return bits;

        var minF = reactionMinFrames < 0 ? 0 : reactionMinFrames;
        var maxF = reactionMaxFrames < minF ? minF : reactionMaxFrames;
        var span = maxF - minF + 1;
        var delay:UInt = cast (minF + detRand(frame, (cast entityId) ^ 0xB07, span));

        var effectiveBits = bits;
        if (bits != 0 && errorRatePct > 0) {
            if (detRand(frame, (cast entityId) ^ 0xE22, 100) < errorRatePct) {
                effectiveBits = 0;
            }
        }

        var q = queues.get(entityId);
        if (q == null) {
            q = [];
            queues.set(entityId, q);
        }
        q.push({frame: frame + delay, bits: effectiveBits});

        var out:UInt = lastOutput.exists(entityId) ? lastOutput.get(entityId) : 0;
        while (q.length > 0 && q[0].frame <= frame) {
            out = q.shift().bits;
        }
        lastOutput.set(entityId, out);
        return out;
    }
}
