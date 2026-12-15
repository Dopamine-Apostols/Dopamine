package bh.platform;

import bh.platform.GameReviewData;

/**
 * Per-entity human-likeness metrics computed from GameReviewMatch events.
 * All event `tick` values in GameReviewMatch are relative milliseconds.
 */
class BotHumanMetrics {
    public static inline var REACTION_WINDOW_MS:Int = 1000;
    public static inline var PUNISH_WINDOW_MS:Int = 500;

    public static function compute(match:Null<GameReviewMatch>):Array<Dynamic> {
        var out:Array<Dynamic> = [];
        if (match == null || match.players == null) return out;
        var events:Array<GameReviewEvent> = match.events != null ? match.events : [];
        var durSec:Float = match.durationMs > 0 ? match.durationMs / 1000.0 : 1.0;
        var bucketCount = Std.int(Math.ceil(durSec));
        if (bucketCount < 1) bucketCount = 1;

        for (p in match.players) {
            var eid = p.entId;
            var reactionsMs:Array<Int> = [];
            var symbols:Array<String> = [];
            var secBuckets = new Map<Int, Int>();
            var whiffs = 0;
            var punishes = 0;
            var dodgeCounts = {neutral: 0, left: 0, right: 0, up: 0, down: 0};

            for (i in 0...events.length) {
                var ev = events[i];
                var isAct = ev.kind == GameReviewData.EV_POWER_USE || ev.kind == GameReviewData.EV_DODGE;
                if (ev.entA == eid && isAct) {
                    var sec = ev.tick >= 0 ? Std.int(ev.tick / 1000) : 0;
                    secBuckets.set(sec, (secBuckets.exists(sec) ? secBuckets.get(sec) : 0) + 1);
                    if (ev.kind == GameReviewData.EV_POWER_USE) {
                        var wk = ev.weaponKey != null ? ev.weaponKey : "";
                        var ak = ev.atkKey != null ? ev.atkKey : "";
                        symbols.push("A:" + wk + ":" + ak);
                    } else {
                        symbols.push("D:" + ev.dirMask);
                    }
                }
                if (ev.entA == eid && ev.kind == GameReviewData.EV_DODGE) {
                    var dm = ev.dirMask;
                    if (dm == 0) {
                        dodgeCounts.neutral++;
                    } else {
                        if ((dm & 4) != 0) dodgeCounts.left++;
                        if ((dm & 8) != 0) dodgeCounts.right++;
                        if ((dm & 1) != 0) dodgeCounts.up++;
                        if ((dm & 2) != 0) dodgeCounts.down++;
                    }
                }
                if (ev.entA != eid && (ev.kind == GameReviewData.EV_POWER_USE || ev.kind == GameReviewData.EV_HIT)) {
                    var j = i + 1;
                    while (j < events.length && events[j].tick - ev.tick <= REACTION_WINDOW_MS) {
                        var resp = events[j];
                        if (resp.entA == eid && (resp.kind == GameReviewData.EV_POWER_USE || resp.kind == GameReviewData.EV_DODGE)) {
                            var dt = resp.tick - ev.tick;
                            if (dt > 0) reactionsMs.push(dt);
                            break;
                        }
                        j++;
                    }
                    if (ev.kind == GameReviewData.EV_POWER_USE && ev.hitLanded == false) {
                        whiffs++;
                        var k = i + 1;
                        while (k < events.length && events[k].tick - ev.tick <= PUNISH_WINDOW_MS) {
                            var pEv = events[k];
                            if (pEv.kind == GameReviewData.EV_HIT && pEv.entA == eid && pEv.entB == ev.entA) {
                                punishes++;
                                break;
                            }
                            k++;
                        }
                    }
                }
            }

            reactionsMs.sort(function(a, b) return a - b);
            var rMin = reactionsMs.length > 0 ? reactionsMs[0] : 0;
            var rMax = reactionsMs.length > 0 ? reactionsMs[reactionsMs.length - 1] : 0;
            var rP50 = reactionsMs.length > 0 ? reactionsMs[Std.int(reactionsMs.length / 2)] : 0;
            var rSum = 0;
            for (r in reactionsMs) rSum += r;
            var rMean = reactionsMs.length > 0 ? rSum / reactionsMs.length : 0.0;

            var totalActions = symbols.length;
            var aps = totalActions / durSec;
            var varSum = 0.0;
            for (b in 0...bucketCount) {
                var c = secBuckets.exists(b) ? secBuckets.get(b) : 0;
                var d = c - aps;
                varSum += d * d;
            }
            var apsVar = varSum / bucketCount;

            var freq = new Map<String, Int>();
            for (s in symbols) freq.set(s, (freq.exists(s) ? freq.get(s) : 0) + 1);
            var entropy = 0.0;
            if (totalActions > 0) {
                for (c in freq) {
                    var pr = c / totalActions;
                    entropy -= pr * (Math.log(pr) / Math.log(2.0));
                }
            }

            var repeatedBigrams = 0;
            var bigramCount = totalActions >= 4 ? totalActions - 3 : 0;
            for (i in 3...totalActions) {
                if (symbols[i] == symbols[i - 2] && symbols[i - 1] == symbols[i - 3]) {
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
                    samples: reactionsMs.length,
                    minMs: rMin,
                    maxMs: rMax,
                    meanMs: rMean,
                    p50Ms: rP50
                },
                dodgeDistribution: dodgeCounts
            });
        }
        return out;
    }
}
