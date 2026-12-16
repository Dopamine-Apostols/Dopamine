package bh.platform;

import bh.platform.GameReviewData.GameReviewEvent;
import bh.platform.GameReviewData.GameReviewMatch;

/**
 * Per-entity human-likeness metrics computed from GameReviewMatch events (#13).
 *
 * Uses GameReviewData.EV_* constants and relative millisecond timestamps (`ev.tick`).
 */
class BotHumanMetrics {
    static inline var REACTION_MIN_MS:Int = 16;
    static inline var REACTION_MAX_MS:Int = 1000;
    static inline var SUBHUMAN_THRESH_MS:Int = 130;
    static inline var PUNISH_MIN_MS:Int = 50;
    static inline var PUNISH_MAX_MS:Int = 650;

    static function hashAction(s:String):Int {
        if (s == null || s == "") return 0;
        var h = 216613626;
        for (i in 0...s.length) {
            h = ((h ^ s.charCodeAt(i)) * 16777619) & 0x0FFFFFFF;
        }
        return h;
    }

    static function addDirCounts(counts:{neutral:Int, left:Int, right:Int, up:Int, down:Int}, dm:Int):Void {
        var mask = dm & 0x0F;
        if (mask == 0) {
            counts.neutral++;
            return;
        }
        if ((mask & 4) != 0) counts.left++;
        if ((mask & 8) != 0) counts.right++;
        if ((mask & 1) != 0) counts.up++;
        if ((mask & 2) != 0) counts.down++;
    }

    static function isHeavyOrSig(ev:GameReviewEvent):Bool {
        var k = ev.atkKey != null ? ev.atkKey.toLowerCase() : "";
        var n = ev.atkName != null ? ev.atkName.toLowerCase() : "";
        return k.indexOf("heavy") >= 0 || n.indexOf("heavy") >= 0 || k.indexOf("sig") >= 0 || n.indexOf("sig") >= 0;
    }

    static function shannonEntropyInt(counts:Array<Int>):Float {
        var total = 0;
        for (c in counts) total += c;
        if (total <= 0) return 0.0;
        var e = 0.0;
        for (c in counts) {
            if (c <= 0) continue;
            var pr = c / total;
            e -= pr * (Math.log(pr) / Math.log(2.0));
        }
        return e;
    }

    static function round1(v:Float):Float return Math.round(v * 10.0) / 10.0;
    static function round3(v:Float):Float return Math.round(v * 1000.0) / 1000.0;

    public static function compute(match:Null<GameReviewMatch>):Array<Dynamic> {
        var out:Array<Dynamic> = [];
        if (match == null || match.players == null) return out;
        var events:Array<GameReviewEvent> = match.events != null ? match.events : [];
        var durSec:Float = match.durationMs > 0 ? match.durationMs / 1000.0 : 1.0;

        var hasInputEvents = false;
        for (ev in events) {
            if (ev.kind == GameReviewData.EV_INPUT) {
                hasInputEvents = true;
                break;
            }
        }

        for (p in match.players) {
            var eid = p.entId;
            var reactions:Array<Int> = [];
            var secBuckets = new Map<Int, Int>();
            var symbols:Array<Int> = [];
            var whiffs = 0;
            var punishes = 0;
            var diCounts = {neutral: 0, left: 0, right: 0, up: 0, down: 0};
            var dodgeDirCounts = {neutral: 0, left: 0, right: 0, up: 0, down: 0};
            var gridCounts:Array<Int> = [0, 0, 0, 0, 0, 0, 0, 0, 0];
            var powerUses = 0;
            var offstageAttacks = 0;
            var sigUses = 0;

            for (i in 0...events.length) {
                var ev = events[i];
                var sec = ev.tick >= 0 ? Std.int(Math.floor(ev.tick / 1000.0)) : 0;

                if (ev.entA == eid) {
                    if (hasInputEvents && ev.kind == GameReviewData.EV_INPUT) {
                        secBuckets.set(sec, (secBuckets.exists(sec) ? secBuckets.get(sec) : 0) + ev.dirMask);
                    } else if (!hasInputEvents && (ev.kind == GameReviewData.EV_POWER_USE || ev.kind == GameReviewData.EV_DODGE || ev.kind == GameReviewData.EV_DASH || ev.kind == GameReviewData.EV_JUMP)) {
                        secBuckets.set(sec, (secBuckets.exists(sec) ? secBuckets.get(sec) : 0) + 1);
                    }

                    if (ev.kind == GameReviewData.EV_POWER_USE) {
                        powerUses++;
                        if (ev.offStage == true) offstageAttacks++;
                        if (isHeavyOrSig(ev)) sigUses++;
                        var key = ev.atkKey != null && ev.atkKey != "" ? ev.atkKey : ev.atkName;
                        var sym = (0x10 << 24) | (hashAction(key) & 0x00FFFFFF);
                        if (ev.isThrow) sym ^= 0x01000000;
                        symbols.push(sym);
                    } else if (ev.kind == GameReviewData.EV_DODGE) {
                        addDirCounts(dodgeDirCounts, ev.dirMask);
                        gridCounts[GameReviewData.dodgeDirectionIndex(ev.dirMask)]++;
                        symbols.push((0x20 << 24) | (ev.dirMask & 0x0F) | (ev.airborne ? 0x10 : 0));
                    } else if (ev.kind == GameReviewData.EV_DASH) {
                        symbols.push(0x30 << 24);
                    } else if (ev.kind == GameReviewData.EV_JUMP) {
                        symbols.push(0x40 << 24);
                    }
                }

                if (ev.entB == eid && ev.kind == GameReviewData.EV_HIT) {
                    addDirCounts(diCounts, ev.dirMask);
                }

                if (ev.entA != eid && ev.kind == GameReviewData.EV_POWER_USE) {
                    var j = i + 1;
                    while (j < events.length && events[j].tick - ev.tick <= REACTION_MAX_MS) {
                        var resp = events[j];
                        if (resp.entA == eid && (resp.kind == GameReviewData.EV_DODGE || resp.kind == GameReviewData.EV_POWER_USE || resp.kind == GameReviewData.EV_DASH || resp.kind == GameReviewData.EV_JUMP)) {
                            var dt = resp.tick - ev.tick;
                            if (dt >= REACTION_MIN_MS) {
                                reactions.push(dt);
                                break;
                            }
                        }
                        j++;
                    }
                    if (ev.hitLanded != true) {
                        whiffs++;
                        var k = i + 1;
                        while (k < events.length && events[k].tick - ev.tick <= PUNISH_MAX_MS) {
                            var pEv = events[k];
                            var pdt = pEv.tick - ev.tick;
                            if (pdt >= PUNISH_MIN_MS && pEv.kind == GameReviewData.EV_HIT && pEv.entA == eid && pEv.entB == ev.entA) {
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
            var rP90 = reactions.length > 0 ? reactions[Std.int(Math.min(reactions.length - 1, Math.floor(reactions.length * 0.9)))] : 0;
            var rSum = 0;
            var subHuman = 0;
            for (r in reactions) {
                rSum += r;
                if (r < SUBHUMAN_THRESH_MS) subHuman++;
            }
            var rMean = reactions.length > 0 ? round1(rSum / reactions.length) : 0.0;
            var subHumanRate = reactions.length > 0 ? round3(subHuman / reactions.length) : 0.0;

            var bucketCount = Std.int(Math.ceil(durSec));
            if (bucketCount < 1) bucketCount = 1;
            var bucketSum = 0;
            for (b in 0...bucketCount) {
                if (secBuckets.exists(b)) bucketSum += secBuckets.get(b);
            }
            var eventAps = bucketSum / bucketCount;
            var varSum = 0.0;
            for (b in 0...bucketCount) {
                var c = secBuckets.exists(b) ? secBuckets.get(b) : 0;
                var d = c - eventAps;
                varSum += d * d;
            }
            var apsVar = round3(varSum / bucketCount);

            var totalActions = symbols.length;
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
            var bigramCount = totalActions >= 4 ? totalActions - 3 : 0;
            for (i in 3...totalActions) {
                if (symbols[i] == symbols[i - 2] && symbols[i - 1] == symbols[i - 3]) {
                    repeatedBigrams++;
                }
            }

            var gridForEntropy = p.dodgeGrid != null && p.dodgeGrid.length == 9 ? p.dodgeGrid : gridCounts;
            var gSum = 0;
            for (g in gridForEntropy) gSum += g;
            if (gSum == 0) gridForEntropy = gridCounts;

            out.push({
                entId: eid,
                name: p.name,
                inputApsAvg: p.apsAvg,
                inputApsMedian: p.apsMedian,
                aps: round1(eventAps),
                apsVariance: apsVar,
                inputEntropy: round3(entropy),
                repeatedPatternRate: bigramCount > 0 ? round3(repeatedBigrams / bigramCount) : 0.0,
                punishConversionRate: whiffs > 0 ? round3(punishes / whiffs) : 0.0,
                offstageAttackRate: powerUses > 0 ? round3(offstageAttacks / powerUses) : 0.0,
                sigRate: powerUses > 0 ? round3(sigUses / powerUses) : 0.0,
                dodgeEntropy: round3(shannonEntropyInt(gridForEntropy)),
                dodgeDistribution: dodgeDirCounts,
                diDistribution: diCounts,
                reactionTime: {
                    samples: reactions.length,
                    minMs: rMin,
                    maxMs: rMax,
                    meanMs: rMean,
                    p50Ms: rP50,
                    p90Ms: rP90,
                    subHumanRate: subHumanRate
                }
            });
        }
        return out;
    }
}
