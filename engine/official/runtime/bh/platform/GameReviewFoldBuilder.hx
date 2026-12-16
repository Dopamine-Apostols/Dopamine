package bh.platform;

import bh.platform.GameReviewData;

private class FoldAttackAcc {
    public var atk:GameReviewAttack;
    public var dmgF:Float = 0.0;

    public function new(key:String, name:String, weaponKey:String) {
        this.atk = new GameReviewAttack(key, name, weaponKey);
    }
}

private class FoldChainState {
    public var attackerId:Int;
    public var victimId:Int;
    public var trueHits:Int = 0;
    public var trueDmgF:Float = 0.0;
    public var strHits:Int = 0;
    public var strDmgF:Float = 0.0;
    public var lastStrTick:Int = 0;
    public var lastHitKey:Int = 0;
    public var hasLastHitKey:Bool = false;

    public function new(attackerId:Int, victimId:Int) {
        this.attackerId = attackerId;
        this.victimId = victimId;
    }
}

private class FoldPlayerAcc {
    public var player:GameReviewPlayer;
    public var dmgDealtF:Float = 0.0;
    public var dmgTakenF:Float = 0.0;
    public var stockDmgF:Float = 0.0;
    public var attackMap:Map<String, FoldAttackAcc> = new Map();
    public var lastHitAttackerId:Int = 0;
    public var lastHitAttackKey:String = "";
    public var lastHitTick:Int = -1;
    public var bestComboDmgF:Float = 0.0;
    public var bestStringDmgF:Float = 0.0;
    public var apsBuckets:Array<Int> = [];

    public function new(p:GameReviewPlayer) {
        this.player = p;
    }

    public function getOrCreateAttack(key:String, name:String, weaponKey:String):FoldAttackAcc {
        var acc = attackMap.get(key);
        if (acc == null) {
            acc = new FoldAttackAcc(key, name, weaponKey);
            attackMap.set(key, acc);
        } else {
            if (acc.atk.name == "" && name != "") acc.atk.name = name;
            if (acc.atk.weaponKey == "" && weaponKey != "") acc.atk.weaponKey = weaponKey;
        }
        return acc;
    }
}

/**
 * Deterministic timeline aggregator that folds a GameReviewFold event/tick log
 * into a complete GameReviewMatch (air/wall %, combos/strings, APS, damage curves, KO attribution).
 */
class GameReviewFoldBuilder {
    public static function build(
        fold:GameReviewFold,
        mode:String,
        mapName:String,
        isTeams:Bool,
        roster:Array<GameReviewRosterEntry>,
        startTick:Int = -1
    ):GameReviewMatch {
        var match = new GameReviewMatch();
        match.mode = mode != null && mode != "" ? mode.toUpperCase() : "STOCK";
        match.mapName = mapName != null ? mapName : "";
        match.isTeams = isTeams;
        match.savedAt = Date.now().getTime();

        var accByEnt = new Map<Int, FoldPlayerAcc>();
        for (entry in roster) {
            var p = new GameReviewPlayer();
            p.entId = entry.entId;
            p.userId = entry.userId;
            p.name = entry.name != null && entry.name != "" ? entry.name : ("Player " + entry.entId);
            p.team = entry.team;
            p.isLocal = entry.isLocal;
            p.legendId = entry.legendId;
            p.legendName = entry.legendName != null ? entry.legendName : "";
            p.portrait = entry.portrait != null ? entry.portrait : "";
            p.portraitFile = entry.portraitFile != null ? entry.portraitFile : "";
            p.damageCurve.push(new GameReviewDamagePoint(0, 0, false));
            match.players.push(p);
            accByEnt.set(p.entId, new FoldPlayerAcc(p));
        }

        GameReviewData.assignColors(match.players, isTeams);

        var t0 = startTick;
        if (t0 < 0) {
            if (fold.tickTimes.length > 0) t0 = fold.tickTimes[0];
            else if (fold.events.length > 0) t0 = fold.events[0].tick;
            else t0 = 0;
        }
        var tEnd = t0;
        for (t in fold.tickTimes) if (t > tEnd) tEnd = t;
        for (ev in fold.events) if (ev.tick > tEnd) tEnd = ev.tick;
        match.durationMs = tEnd > t0 ? (tEnd - t0) : 0;

        var numSecs = Std.int(Math.floor(match.durationMs / 1000.0));
        if (numSecs <= 0 && match.durationMs > 0) numSecs = 1;
        for (acc in accByEnt) {
            acc.apsBuckets = [for (_ in 0...numSecs) 0];
        }

        // Air & Wall time percentages from tick masks
        var activeTicks = new Map<Int, Int>();
        var airTicks = new Map<Int, Int>();
        var wallTicks = new Map<Int, Int>();
        for (ti in 0...fold.tickTimes.length) {
            var act = fold.activeMasks[ti];
            var air = fold.airMasks[ti];
            var wal = fold.wallMasks[ti];
            for (entId => slot in fold.entIdToSlot) {
                var bit = 1 << slot;
                if ((act & bit) != 0) {
                    activeTicks.set(entId, (activeTicks.exists(entId) ? activeTicks.get(entId) : 0) + 1);
                    if ((air & bit) != 0) {
                        airTicks.set(entId, (airTicks.exists(entId) ? airTicks.get(entId) : 0) + 1);
                    }
                    if ((wal & bit) != 0) {
                        wallTicks.set(entId, (wallTicks.exists(entId) ? wallTicks.get(entId) : 0) + 1);
                    }
                }
            }
        }
        for (entId => acc in accByEnt) {
            var tot = activeTicks.exists(entId) ? activeTicks.get(entId) : 0;
            if (tot > 0) {
                var aCnt = airTicks.exists(entId) ? airTicks.get(entId) : 0;
                var wCnt = wallTicks.exists(entId) ? wallTicks.get(entId) : 0;
                acc.player.airPct = Math.round(aCnt * 100.0 / tot);
                acc.player.wallPct = Math.round(wCnt * 100.0 / tot);
            }
        }

        // Active (attacker -> victim) combo & string chains
        var chains = new Map<String, FoldChainState>();

        inline function flushTrue(ch:FoldChainState):Void {
            if (ch.trueHits >= 2) {
                var atk = accByEnt.get(ch.attackerId);
                if (atk != null) {
                    atk.player.trueCombos++;
                    var rounded = Math.round(ch.trueDmgF);
                    if (ch.trueHits > atk.player.bestComboHits
                        || (ch.trueHits == atk.player.bestComboHits && ch.trueDmgF > atk.bestComboDmgF)) {
                        atk.player.bestComboHits = ch.trueHits;
                        atk.bestComboDmgF = ch.trueDmgF;
                        atk.player.bestComboDamage = rounded;
                    }
                }
            }
            ch.trueHits = 0;
            ch.trueDmgF = 0.0;
        }

        inline function flushString(ch:FoldChainState):Void {
            if (ch.strHits >= 2) {
                var atk = accByEnt.get(ch.attackerId);
                if (atk != null) {
                    atk.player.strings++;
                    var rounded = Math.round(ch.strDmgF);
                    if (ch.strHits > atk.player.bestStringHits
                        || (ch.strHits == atk.player.bestStringHits && ch.strDmgF > atk.bestStringDmgF)) {
                        atk.player.bestStringHits = ch.strHits;
                        atk.bestStringDmgF = ch.strDmgF;
                        atk.player.bestStringDamage = rounded;
                    }
                }
            }
            ch.strHits = 0;
            ch.strDmgF = 0.0;
            ch.lastStrTick = 0;
        }

        inline function flushChain(ch:FoldChainState):Void {
            flushTrue(ch);
            flushString(ch);
            ch.hasLastHitKey = false;
        }

        inline function getChain(attackerId:Int, victimId:Int):FoldChainState {
            var k = attackerId + ":" + victimId;
            var ch = chains.get(k);
            if (ch == null) {
                ch = new FoldChainState(attackerId, victimId);
                chains.set(k, ch);
            }
            return ch;
        }

        var powerBySeq = new Map<String, GameReviewEvent>();
        for (ev in fold.events) {
            var relMs = ev.tick > t0 ? (ev.tick - t0) : 0;
            if (ev.kind != GameReviewData.EV_INPUT) {
                var copy:GameReviewEvent = {
                    kind: ev.kind,
                    tick: relMs,
                    entA: ev.entA,
                    entB: ev.entB,
                    dirMask: ev.dirMask,
                    airborne: ev.airborne,
                    wasStunned: ev.wasStunned,
                    damage: ev.damage,
                    seq: ev.seq,
                    isThrow: ev.isThrow,
                    atkKey: ev.atkKey,
                    atkName: ev.atkName,
                    weaponKey: ev.weaponKey,
                    x: ev.x,
                    y: ev.y,
                    offStage: ev.offStage,
                    threat: ev.threat,
                    hitLanded: ev.hitLanded
                };
                match.events.push(copy);
                if (copy.kind == GameReviewData.EV_POWER_USE && copy.seq > 0) {
                    powerBySeq.set(copy.entA + ":" + (copy.isThrow ? "T" : "A") + ":" + copy.seq, copy);
                } else if (copy.kind == GameReviewData.EV_HIT && copy.seq > 0 && copy.entA != copy.entB) {
                    var src = powerBySeq.get(copy.entA + ":" + (copy.isThrow ? "T" : "A") + ":" + copy.seq);
                    if (src != null) src.hitLanded = true;
                }
            }
            switch (ev.kind) {
                case GameReviewData.EV_DODGE:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) {
                        acc.player.dodges++;
                        if (ev.airborne) acc.player.airDodges++;
                        var cell = GameReviewData.dodgeDirectionIndex(ev.dirMask);
                        acc.player.dodgeGrid[cell]++;
                    }

                case GameReviewData.EV_DASH:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) acc.player.dashes++;

                case GameReviewData.EV_JUMP:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) acc.player.jumps++;

                case GameReviewData.EV_CLASH:
                    var a = accByEnt.get(ev.entA);
                    var b = accByEnt.get(ev.entB);
                    if (a != null) a.player.clashes++;
                    if (b != null && ev.entB != ev.entA) b.player.clashes++;

                case GameReviewData.EV_POWER_USE:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null && ev.atkKey != "") {
                        var atkAcc = acc.getOrCreateAttack(ev.atkKey, ev.atkName, ev.weaponKey);
                        atkAcc.atk.uses++;
                    }

                case GameReviewData.EV_HIT:
                    var atk = accByEnt.get(ev.entA);
                    var vic = accByEnt.get(ev.entB);
                    var dmg = ev.damage;
                    var isFriendly = isTeams && atk != null && vic != null && atk.player.team != 0 && atk.player.team == vic.player.team;

                    if (vic != null) {
                        vic.dmgTakenF += dmg;
                        var prevRounded = Math.round(vic.stockDmgF);
                        vic.stockDmgF += dmg;
                        var nextRounded = Math.round(vic.stockDmgF);
                        var curve = vic.player.damageCurve;
                        if (curve.length > 0 && relMs > curve[curve.length - 1].timeMs) {
                            curve.push(new GameReviewDamagePoint(relMs, prevRounded, false));
                        }
                        if (curve.length > 0 && curve[curve.length - 1].timeMs == relMs && !curve[curve.length - 1].isKO && curve[curve.length - 1].damage == nextRounded) {
                            // avoid duplicate identical point
                        } else {
                            curve.push(new GameReviewDamagePoint(relMs, nextRounded, false));
                        }
                    }

                    if (atk != null && !isFriendly && ev.entA != ev.entB) {
                        atk.dmgDealtF += dmg;
                        var atkAcc = atk.getOrCreateAttack(ev.atkKey, ev.atkName, ev.weaponKey);
                        atkAcc.dmgF += dmg;

                        // Multi-hit deduplication key
                        var hitKey = ev.isThrow ? -1 - ev.seq : (ev.seq > 0 ? ev.seq : ev.tick);
                        var ch = getChain(ev.entA, ev.entB);
                        var isNewHit = !ch.hasLastHitKey || ch.lastHitKey != hitKey;

                        if (isNewHit) {
                            atkAcc.atk.hits++;
                            ch.lastHitKey = hitKey;
                            ch.hasLastHitKey = true;

                            if (vic != null) {
                                vic.lastHitAttackerId = ev.entA;
                                vic.lastHitAttackKey = ev.atkKey;
                                vic.lastHitTick = ev.tick;
                            }

                            // Victim hitting back breaks victim -> attacker chains
                            var rev = chains.get(ev.entB + ":" + ev.entA);
                            if (rev != null) flushChain(rev);

                            // True combo tracking
                            if (ev.wasStunned && ch.trueHits >= 1) {
                                ch.trueHits++;
                                ch.trueDmgF += dmg;
                            } else {
                                flushTrue(ch);
                                ch.trueHits = 1;
                                ch.trueDmgF = dmg;
                            }

                            // String tracking
                            if (ch.strHits >= 1 && (ev.wasStunned || (ev.tick - ch.lastStrTick) <= GameReviewData.STRING_WINDOW_MS)) {
                                ch.strHits++;
                                ch.strDmgF += dmg;
                                ch.lastStrTick = ev.tick;
                            } else {
                                flushString(ch);
                                ch.strHits = 1;
                                ch.strDmgF = dmg;
                                ch.lastStrTick = ev.tick;
                            }
                        } else {
                            if (ch.trueHits >= 1) ch.trueDmgF += dmg;
                            if (ch.strHits >= 1) {
                                ch.strDmgF += dmg;
                                ch.lastStrTick = ev.tick;
                            }
                        }
                    }

                case GameReviewData.EV_KILL:
                    var vic = accByEnt.get(ev.entA);
                    var killerId = ev.entB;
                    if (vic != null) {
                        vic.player.falls++;
                        var koBy = 0;
                        var koAttack = "";
                        if (killerId <= 0 || killerId == ev.entA) {
                            vic.player.selfKos++;
                        } else {
                            var killer = accByEnt.get(killerId);
                            var teamKill = isTeams && killer != null && killer.player.team != 0 && killer.player.team == vic.player.team;
                            if (killer != null) koBy = killerId;
                            if (killer != null && vic.lastHitAttackerId == killerId && vic.lastHitAttackKey != "") {
                                var kAtk = killer.attackMap.get(vic.lastHitAttackKey);
                                if (kAtk != null) {
                                    koAttack = kAtk.atk.name;
                                    if (!teamKill) kAtk.atk.kos++;
                                }
                            }
                            if (killer != null && !teamKill) killer.player.kos++;
                        }
                        var peakRounded = Math.round(vic.stockDmgF);
                        var curve = vic.player.damageCurve;
                        if (curve.length > 0) {
                            var koPoint = new GameReviewDamagePoint(relMs, peakRounded, true);
                            koPoint.killerEnt = koBy;
                            koPoint.attack = koAttack;
                            curve.push(koPoint);
                        }
                        curve.push(new GameReviewDamagePoint(relMs, 0, false));
                        vic.stockDmgF = 0.0;
                        vic.lastHitAttackerId = 0;
                        vic.lastHitAttackKey = "";
                    }
                    for (ch in chains) {
                        if (ch.attackerId == ev.entA || ch.victimId == ev.entA) {
                            flushChain(ch);
                        }
                    }

                case GameReviewData.EV_INPUT:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null && numSecs > 0) {
                        var secIdx = Std.int(Math.floor(relMs / 1000.0));
                        if (secIdx >= 0 && secIdx < numSecs) {
                            acc.apsBuckets[secIdx] += ev.dirMask;
                        }
                    }

                default:
            }
        }

        for (ch in chains) {
            flushChain(ch);
        }

        for (acc in accByEnt) {
            var p = acc.player;
            p.damageDealt = Math.round(acc.dmgDealtF);
            p.damageTaken = Math.round(acc.dmgTakenF);

            if (numSecs > 0 && acc.apsBuckets.length == numSecs) {
                var sum = 0;
                var peak = acc.apsBuckets[0];
                var lowest = acc.apsBuckets[0];
                for (c in acc.apsBuckets) {
                    sum += c;
                    if (c > peak) peak = c;
                    if (c < lowest) lowest = c;
                }
                p.apsPeak = peak;
                p.apsLowest = lowest;
                p.apsAvg = Math.round((sum / numSecs) * 10.0) / 10.0;
                var sorted = acc.apsBuckets.copy();
                sorted.sort(function(a:Int, b:Int):Int return a - b);
                var mid = Std.int(numSecs / 2);
                if ((numSecs & 1) == 1) {
                    p.apsMedian = sorted[mid];
                } else {
                    p.apsMedian = Math.round(((sorted[mid - 1] + sorted[mid]) * 0.5) * 10.0) / 10.0;
                }
            }

            var endRounded = Math.round(acc.stockDmgF);
            var curve = p.damageCurve;
            if (curve.length == 0 || curve[curve.length - 1].timeMs < match.durationMs) {
                curve.push(new GameReviewDamagePoint(match.durationMs, endRounded, false));
            }

            var list:Array<GameReviewAttack> = [];
            for (aAcc in acc.attackMap) {
                aAcc.atk.damage = Math.round(aAcc.dmgF);
                if (aAcc.atk.uses > 0 || aAcc.atk.hits > 0 || aAcc.atk.damage > 0) {
                    list.push(aAcc.atk);
                }
            }
            list.sort(function(a:GameReviewAttack, b:GameReviewAttack):Int {
                if (b.damage != a.damage) return b.damage - a.damage;
                if (b.hits != a.hits) return b.hits - a.hits;
                return b.uses - a.uses;
            });
            p.attacks = list;
        }

        return match;
    }
}
