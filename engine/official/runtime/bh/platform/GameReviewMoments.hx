package bh.platform;

import bh.platform.GameReviewData;

typedef GameReviewMoment = {
    type:String,
    tick:Int,
    players:Array<Int>,
    explanation:String,
    damage:Int
};

/**
 * Pure key-moment detector for Game Review timelines (no game-engine classes).
 */
class GameReviewMoments {
    public static inline var MOMENT_KO:String = "ko";
    public static inline var MOMENT_LOW_DMG_KO:String = "low_dmg_ko";
    public static inline var MOMENT_LONGEST_COMBO:String = "longest_combo";
    public static inline var MOMENT_DAMAGE_SWING:String = "damage_swing";
    public static inline var MOMENT_MISSED_KO:String = "missed_ko";

    /** Stock lost at or below this damage is flagged as an early / low-damage KO. */
    public static inline var LOW_DAMAGE_KO_MAX:Float = 80.0;
    /** Minimum hit count for a true combo to be highlighted as the longest combo. */
    public static inline var MIN_COMBO_HITS:Int = 2;
    /** Sliding window duration (ms) for detecting the biggest damage swing. */
    public static inline var SWING_WINDOW_MS:Int = 5000;
    /** Minimum net damage (dealt - taken) in SWING_WINDOW_MS to emit a damage-swing moment. */
    public static inline var SWING_MIN_DAMAGE:Float = 50.0;
    /** Damage threshold above which surviving MISSED_KO_WINDOW_MS counts as a missed KO. */
    public static inline var MISSED_KO_DAMAGE:Float = 150.0;
    /** Time (ms) a high-damage opponent must survive after crossing MISSED_KO_DAMAGE. */
    public static inline var MISSED_KO_WINDOW_MS:Int = 10000;

    public static function fromMatch(match:Null<GameReviewMatch>):Array<GameReviewMoment> {
        if (match == null) return [];
        if (match.events != null && match.events.length > 0) {
            return detect(match.events, match.players, match.durationMs);
        }
        // Fallback for v1 sidecars that lack the raw event array: extract KOs from damageCurve.
        var out:Array<GameReviewMoment> = [];
        for (p in match.players) {
            if (p.damageCurve == null) continue;
            for (pt in p.damageCurve) {
                if (!pt.isKO) continue;
                var self = pt.killerEnt == 0;
                var killer = pt.killerEnt > 0 ? playerByEnt(match.players, pt.killerEnt) : null;
                var isLow = pt.damage <= LOW_DAMAGE_KO_MAX;
                var expl = if (self) {
                    isLow ? (p.name + " lost a stock early (self-KO at " + pt.damage + " dmg)")
                          : (p.name + " self-KO'd at " + pt.damage + " dmg");
                } else if (killer != null) {
                    if (isLow) {
                        killer.name + " KO'd " + p.name + " early at " + pt.damage + " dmg";
                    } else if (pt.attack != "") {
                        killer.name + " KO'd " + p.name + " with " + pt.attack + " at " + pt.damage + " dmg";
                    } else {
                        killer.name + " KO'd " + p.name + " at " + pt.damage + " dmg";
                    }
                } else {
                    p.name + " lost a stock at " + pt.damage + " dmg";
                };
                var involved = killer != null && !self ? [killer.entId, p.entId] : [p.entId];
                out.push({
                    type: isLow ? MOMENT_LOW_DMG_KO : MOMENT_KO,
                    tick: pt.timeMs,
                    players: involved,
                    explanation: expl,
                    damage: pt.damage
                });
            }
        }
        out.sort(sortByTick);
        return out;
    }

    public static function detect(
        events:Array<GameReviewEvent>,
        ?players:Array<GameReviewPlayer>,
        durationMs:Int = 0
    ):Array<GameReviewMoment> {
        var moments:Array<GameReviewMoment> = [];
        if (events == null || events.length == 0) return moments;

        var sorted = events.copy();
        sorted.sort(function(a:GameReviewEvent, b:GameReviewEvent):Int return a.tick - b.tick);

        function nameOf(entId:Int):String {
            if (players != null) {
                var p = playerByEnt(players, entId);
                if (p != null && p.name != "") return p.name;
            }
            return "Player " + entId;
        }

        var stockDmg = new Map<Int, Float>();
        var lastHitAtk = new Map<Int, String>();
        var lastHitBy = new Map<Int, Int>();
        var missedCrossings:Array<{tick:Int, victim:Int, attacker:Int, dmg:Int}> = [];
        var missedFlagged = new Map<Int, Bool>();
        var killTicksByVictim = new Map<Int, Array<Int>>();

        // Combo tracking per attacker:victim pair
        var comboMap = new Map<String, {
            atk:Int, vic:Int, startTick:Int, hits:Int, dmg:Float, lastKey:Int, hasKey:Bool
        }>();
        var bestCombo:{atk:Int, vic:Int, tick:Int, hits:Int, dmg:Float} = null;

        inline function flushCombo(ch:{atk:Int, vic:Int, startTick:Int, hits:Int, dmg:Float, lastKey:Int, hasKey:Bool}):Void {
            if (ch.hits >= MIN_COMBO_HITS) {
                if (bestCombo == null || ch.hits > bestCombo.hits
                    || (ch.hits == bestCombo.hits && ch.dmg > bestCombo.dmg)) {
                    bestCombo = {atk: ch.atk, vic: ch.vic, tick: ch.startTick, hits: ch.hits, dmg: ch.dmg};
                }
            }
            ch.hits = 0;
            ch.dmg = 0.0;
            ch.hasKey = false;
        }

        var hits:Array<GameReviewEvent> = [];

        for (ev in sorted) {
            switch (ev.kind) {
                case GameReviewData.EV_HIT:
                    if (ev.entA == ev.entB) continue;
                    hits.push(ev);
                    var prev = stockDmg.exists(ev.entB) ? stockDmg.get(ev.entB) : 0.0;
                    var next = prev + ev.damage;
                    stockDmg.set(ev.entB, next);
                    lastHitBy.set(ev.entB, ev.entA);
                    if (ev.atkName != null && ev.atkName != "") {
                        lastHitAtk.set(ev.entB, ev.atkName);
                    }

                    if (!missedFlagged.get(ev.entB) && next >= MISSED_KO_DAMAGE) {
                        missedFlagged.set(ev.entB, true);
                        missedCrossings.push({
                            tick: ev.tick,
                            victim: ev.entB,
                            attacker: ev.entA,
                            dmg: Math.round(next)
                        });
                    }

                    // Victim hitting back breaks victim -> attacker combo chains.
                    var revKey = ev.entB + ":" + ev.entA;
                    var rev = comboMap.get(revKey);
                    if (rev != null) flushCombo(rev);

                    var k = ev.entA + ":" + ev.entB;
                    var ch = comboMap.get(k);
                    if (ch == null) {
                        ch = {atk: ev.entA, vic: ev.entB, startTick: ev.tick, hits: 0, dmg: 0.0, lastKey: 0, hasKey: false};
                        comboMap.set(k, ch);
                    }
                    var hitKey = ev.isThrow ? -1 - ev.seq : (ev.seq > 0 ? ev.seq : ev.tick);
                    var isNewHit = !ch.hasKey || ch.lastKey != hitKey;
                    if (isNewHit) {
                        if (ch.hits >= 1 && ev.wasStunned) {
                            ch.hits++;
                            ch.dmg += ev.damage;
                        } else {
                            flushCombo(ch);
                            ch.startTick = ev.tick;
                            ch.hits = 1;
                            ch.dmg = ev.damage;
                        }
                        ch.lastKey = hitKey;
                        ch.hasKey = true;
                    } else if (ch.hits >= 1) {
                        ch.dmg += ev.damage;
                    }

                case GameReviewData.EV_KILL:
                    var victim = ev.entA;
                    var killer = ev.entB;
                    var dmgAtKo = Math.round(stockDmg.exists(victim) ? stockDmg.get(victim) : 0.0);
                    var atkName = lastHitAtk.exists(victim) ? lastHitAtk.get(victim) : "";
                    var isLow = dmgAtKo <= LOW_DAMAGE_KO_MAX;
                    var self = killer == 0;

                    var expl = "";
                    if (self) {
                        expl = isLow
                            ? (nameOf(victim) + " lost a stock early (self-KO at " + dmgAtKo + " dmg)")
                            : (nameOf(victim) + " self-KO'd at " + dmgAtKo + " dmg");
                    } else if (isLow) {
                        expl = nameOf(killer) + " KO'd " + nameOf(victim) + " early at " + dmgAtKo + " dmg";
                    } else if (atkName != "") {
                        expl = nameOf(killer) + " KO'd " + nameOf(victim) + " with " + atkName + " at " + dmgAtKo + " dmg";
                    } else {
                        expl = nameOf(killer) + " KO'd " + nameOf(victim) + " at " + dmgAtKo + " dmg";
                    }
                    moments.push({
                        type: isLow ? MOMENT_LOW_DMG_KO : MOMENT_KO,
                        tick: ev.tick,
                        players: self ? [victim] : [killer, victim],
                        explanation: expl,
                        damage: dmgAtKo
                    });

                    var kt = killTicksByVictim.get(victim);
                    if (kt == null) {
                        kt = [];
                        killTicksByVictim.set(victim, kt);
                    }
                    kt.push(ev.tick);

                    stockDmg.set(victim, 0.0);
                    lastHitAtk.remove(victim);
                    missedFlagged.set(victim, false);

                case GameReviewData.EV_DODGE:
                    // Victim dodging breaks outgoing combos on them.
                    for (ch in comboMap) {
                        if (ch.vic == ev.entA) flushCombo(ch);
                    }

                default:
            }
        }

        for (ch in comboMap) flushCombo(ch);
        if (bestCombo != null) {
            var dmgInt = Math.round(bestCombo.dmg);
            moments.push({
                type: MOMENT_LONGEST_COMBO,
                tick: bestCombo.tick,
                players: [bestCombo.atk, bestCombo.vic],
                explanation: nameOf(bestCombo.atk) + " landed a " + bestCombo.hits
                    + "-hit true combo on " + nameOf(bestCombo.vic) + " (" + dmgInt + " dmg)",
                damage: dmgInt
            });
        }

        // Biggest net damage swing in SWING_WINDOW_MS.
        if (hits.length > 0) {
            var bestSwing:{player:Int, victim:Int, tick:Int, endTick:Int, net:Float} = null;
            var left = 0;
            var netByPlayer = new Map<Int, Float>();
            for (right in 0...hits.length) {
                var hr = hits[right];
                netByPlayer.set(hr.entA, (netByPlayer.exists(hr.entA) ? netByPlayer.get(hr.entA) : 0.0) + hr.damage);
                netByPlayer.set(hr.entB, (netByPlayer.exists(hr.entB) ? netByPlayer.get(hr.entB) : 0.0) - hr.damage);
                while (left < right && (hr.tick - hits[left].tick) > SWING_WINDOW_MS) {
                    var hl = hits[left];
                    netByPlayer.set(hl.entA, netByPlayer.get(hl.entA) - hl.damage);
                    netByPlayer.set(hl.entB, netByPlayer.get(hl.entB) + hl.damage);
                    left++;
                }
                for (pid => net in netByPlayer) {
                    if (net >= SWING_MIN_DAMAGE && (bestSwing == null || net > bestSwing.net)) {
                        // Find the first hit by pid and the primary victim of pid in [left..right].
                        var firstPidTick = -1;
                        var lastPidTick = hr.tick;
                        var dmgByVic = new Map<Int, Float>();
                        for (wi in left...(right + 1)) {
                            var hw = hits[wi];
                            if (hw.entA == pid) {
                                if (firstPidTick < 0) firstPidTick = hw.tick;
                                lastPidTick = hw.tick;
                                dmgByVic.set(hw.entB, (dmgByVic.exists(hw.entB) ? dmgByVic.get(hw.entB) : 0.0) + hw.damage);
                            }
                        }
                        var topVic = 0;
                        var topVicDmg = -1.0;
                        for (vid => vd in dmgByVic) {
                            if (vd > topVicDmg) {
                                topVicDmg = vd;
                                topVic = vid;
                            }
                        }
                        if (firstPidTick >= 0) {
                            bestSwing = {
                                player: pid,
                                victim: topVic,
                                tick: firstPidTick,
                                endTick: lastPidTick,
                                net: net
                            };
                        }
                    }
                }
            }
            if (bestSwing != null) {
                var netInt = Math.round(bestSwing.net);
                var spanSec = GameReviewData.formatDecimal(Math.max(0.1, (bestSwing.endTick - bestSwing.tick) / 1000.0), true);
                var swingExpl = bestSwing.victim > 0
                    ? (nameOf(bestSwing.player) + " dealt +" + netInt + " net dmg vs " + nameOf(bestSwing.victim) + " in " + spanSec + "s")
                    : (nameOf(bestSwing.player) + " swung +" + netInt + " dmg in " + spanSec + "s");
                moments.push({
                    type: MOMENT_DAMAGE_SWING,
                    tick: bestSwing.tick,
                    players: bestSwing.victim > 0 ? [bestSwing.player, bestSwing.victim] : [bestSwing.player],
                    explanation: swingExpl,
                    damage: netInt
                });
            }
        }

        // Missed KO: crossed MISSED_KO_DAMAGE and survived at least MISSED_KO_WINDOW_MS.
        var lastEventTick = sorted[sorted.length - 1].tick;
        var matchEnd = durationMs > lastEventTick ? durationMs : lastEventTick;
        for (mc in missedCrossings) {
            var nextKill = -1;
            var kt = killTicksByVictim.get(mc.victim);
            if (kt != null) {
                for (t in kt) {
                    if (t >= mc.tick) {
                        nextKill = t;
                        break;
                    }
                }
            }
            var survived = nextKill >= 0
                ? (nextKill - mc.tick) >= MISSED_KO_WINDOW_MS
                : (matchEnd - mc.tick) >= MISSED_KO_WINDOW_MS;
            if (survived) {
                var missExpl = mc.attacker > 0
                    ? (nameOf(mc.attacker) + " missed a KO on " + nameOf(mc.victim) + " (" + mc.dmg + " dmg, survived 10s+)")
                    : ("Missed KO: " + nameOf(mc.victim) + " reached " + mc.dmg + " dmg and survived 10s+");
                moments.push({
                    type: MOMENT_MISSED_KO,
                    tick: mc.tick,
                    players: mc.attacker > 0 ? [mc.attacker, mc.victim] : [mc.victim],
                    explanation: missExpl,
                    damage: mc.dmg
                });
            }
        }

        moments.sort(sortByTick);
        return moments;
    }

    static function playerByEnt(players:Array<GameReviewPlayer>, entId:Int):Null<GameReviewPlayer> {
        for (p in players) if (p.entId == entId) return p;
        return null;
    }

    static function sortByTick(a:GameReviewMoment, b:GameReviewMoment):Int {
        if (a.tick != b.tick) return a.tick - b.tick;
        return a.type < b.type ? -1 : (a.type > b.type ? 1 : 0);
    }
}
