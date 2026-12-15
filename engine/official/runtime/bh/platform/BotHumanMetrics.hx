package bh.platform;

import bh.platform.GameReviewData.GameReviewEvent;
import bh.platform.GameReviewData.GameReviewMatch;

/**
 * Per-entity human-likeness metrics computed from GameReviewMatch events.
 */
class BotHumanMetrics {
    public static inline var KIND_ATTACK:Int = 0;
    public static inline var KIND_HIT:Int = 1;
    public static inline var KIND_DODGE:Int = 2;

    public static function compute(match:Null<GameReviewMatch>):Array<Dynamic> {
        var out:Array<Dynamic> = [];
        if (match == null || match.players == null) return out;
        var events:Array<GameReviewEvent> = match.events != null ? match.events : [];
        var durSec:Float = match.durationMs > 0 ? match.durationMs / 1000.0 : 1.0;

        for (p in match.players) {
            var eid = p.entId;
            var reactions:Array<Int> = [];
            var symbols:Array<Int> = [];
            var secBuckets = new Map<Int, Int>();
            var whiffs = 0;
            var punishes = 0;
            var diCounts = {neutral: 0, left: 0, right: 0, up: 0, down: 0};

            for (i in 0...events.length) {
                var ev = events[i];
                if (ev.entA == eid && (ev.kind == KIND_ATTACK || ev.kind == KIND_DODGE)) {
                    var sec = Std.int(ev.tick / 60);
                    secBuckets.set(sec, (secBuckets.exists(sec) ? secBuckets.get(sec) : 0) + 1);
                    symbols.push((ev.kind << 4) | (ev.dirMask & 0xF));
                }
                if ((ev.entA == eid && ev.kind == KIND_DODGE) || (ev.entB == eid && ev.kind == KIND_HIT)) {
                    var dm = ev.dirMask;
                    if (dm == 0) diCounts.neutral++;
                    else {
                        if ((dm & 4) != 0) diCounts.left++;
                        if ((dm & 8) != 0) diCounts.right++;
                        if ((dm & 1) != 0) diCounts.up++;
                        if ((dm & 2) != 0) diCounts.down++;
                    }
                }
                if (ev.entA != eid && (ev.kind == KIND_ATTACK || ev.kind == KIND_HIT)) {
                    var j = i + 1;
                    while (j < events.length && events[j].tick - ev.tick <= 60) {
                        var resp = events[j];
                        if (resp.entA == eid && (resp.kind == KIND_ATTACK || resp.kind == KIND_DODGE)) {
                            var dt = resp.tick - ev.tick;
                            if (dt > 0) reactions.push(dt);
                            break;
                        }
                        j++;
                    }
                    if (ev.kind == KIND_ATTACK && ev.hitLanded == false) {
                        whiffs++;
                        var k = i + 1;
                        while (k < events.length && events[k].tick - ev.tick <= 30) {
                            var pEv = events[k];
                            if (pEv.kind == KIND_HIT && pEv.entA == eid) {
                                punishes++;
                                break;
                            }
                            k++;
                        }
                    }
                }
            }

            reactions.sort(function(a, b) return a - b);
            var rMin = reactions.length > 0 ? reactions[0] : 0;
            var rMax = reactions.length > 0 ? reactions[reactions.length - 1] : 0;
            var rP50 = reactions.length > 0 ? reactions[Std.int(reactions.length / 2)] : 0;
            var rSum = 0;
            for (r in reactions) rSum += r;
            var rMean = reactions.length > 0 ? rSum / reactions.length : 0.0;

            var totalActions = symbols.length;
            var aps = totalActions / durSec;
            var bucketCount = Std.int(Math.ceil(durSec));
            if (bucketCount < 1) bucketCount = 1;
            var varSum = 0.0;
            for (b in 0...bucketCount) {
                var c = secBuckets.exists(b) ? secBuckets.get(b) : 0;
                var d = c - aps;
                varSum += d * d;
            }
            var apsVar = varSum / bucketCount;

            var freq = new Map<Int, Int>();
            for (s in symbols) freq.set(s, (freq.exists(s) ? freq.get(s) : 0) + 1);
            var entropy = 0.0;
            if (totalActions > 0) {
                for (c in freq) {
                    var pr = c / totalActions;
                    entropy -= pr * (Math.log(pr) / Math.log(2.0));
                }
            }

            var repeatedBigrams = 0;
            var bigramCount = totalActions >= 3 ? totalActions - 2 : 0;
            for (i in 2...totalActions) {
                if (symbols[i] == symbols[i - 2] && symbols[i - 1] == symbols[i - 3 >= 0 ? i - 3 : i - 1]) {
                    repeatedBigrams++;
                }
            }

            out.push({
                entId: eid,
                name: p.name,
                aps: aps,
                apsVariance: apsVar,
                inputEntropy: entropy,
                repeatedPatternRate: bigramCount > 0 ? repeatedBigrams / bigramCount : 0.0,
                punishConversionRate: whiffs > 0 ? punishes / whiffs : 0.0,
                reactionTime: {
                    samples: reactions.length,
                    minTicks: rMin,
                    maxTicks: rMax,
                    meanTicks: rMean,
                    p50Ticks: rP50
                },
                diDistribution: diCounts
            });
        }
        return out;
    }
}
