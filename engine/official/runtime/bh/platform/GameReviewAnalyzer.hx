package bh.platform;

import bh.platform.GameReviewData;

typedef RatedAction = {
    tick:Int,
    endTick:Int,
    entId:Int,
    targetId:Int,
    rating:String,
    rule:String,
    isOpening:Bool,
    damage:Int,
    attackName:String,
    title:String,
    coachLine:String
};

typedef PlayerReviewSummary = {
    entId:Int,
    name:String,
    accuracy:Float,
    estElo:Int,
    brilliant:Int,
    best:Int,
    excellent:Int,
    good:Int,
    inaccuracy:Int,
    mistake:Int,
    blunder:Int,
    openingRating:String,
    verdict:String
};

typedef MatchReviewReport = {
    actions:Array<RatedAction>,
    summaries:Array<PlayerReviewSummary>,
    byEnt:Map<Int, PlayerReviewSummary>
};

/**
 * Pure Chess.com-style action evaluator, accuracy scorer, Elo estimator,
 * and coaching commentary generator (zero Flash or game-engine classes).
 */
class GameReviewAnalyzer {
    public static inline var R_BRILLIANT:String = "brilliant";
    public static inline var R_BEST:String = "best";
    public static inline var R_EXCELLENT:String = "excellent";
    public static inline var R_GOOD:String = "good";
    public static inline var R_INACCURACY:String = "inaccuracy";
    public static inline var R_MISTAKE:String = "mistake";
    public static inline var R_BLUNDER:String = "blunder";

    // Window & threshold constants (documented for calibration against mixed-Elo replays).
    public static inline var OPENING_MAX_MS:Int = 15000;
    public static inline var DODGE_READ_MIN_MS:Int = 120;
    public static inline var DODGE_READ_MAX_MS:Int = 580;
    public static inline var PUNISH_MIN_MS:Int = 100;
    public static inline var PUNISH_MAX_MS:Int = 950;
    public static inline var NEUTRAL_RESET_MS:Int = 1800;
    public static inline var NEUTRAL_WIN_MIN_DMG:Float = 22.0;
    public static inline var OPTIMAL_BEST_DMG:Float = 32.0;
    public static inline var OPTIMAL_EXCELLENT_DMG:Float = 20.0;
    public static inline var KILL_PCT_THRESHOLD:Float = 125.0;
    public static inline var GIMP_MAX_DMG:Float = 100.0;
    public static inline var ZTD_MIN_DMG:Float = 95.0;
    public static inline var TEAM_COMBO_LINK_MS:Int = 950;
    public static inline var TEAM_COMBO_WINDOW_MS:Int = 1350;
    public static inline var BLACKHOLE_MIN_SWITCHES:Int = 2;
    public static inline var BLACKHOLE_MIN_HITS:Int = 4;
    public static inline var BLACKHOLE_MIN_DMG:Float = 60.0;
    public static inline var USELESS_THROW_PUNISH_MS:Int = 1600;
    public static inline var GC_WINDOW_MS:Int = 220;
    public static inline var DODGE_COOLDOWN_MS:Int = 3000;
    public static inline var DODGE_CLOSE_DIST:Float = 620.0;
    public static inline var PRESSURE_WINDOW_MS:Int = 1500;
    public static inline var WHIFF_BURST_MIN:Int = 3;
    public static inline var WHIFF_GAP_MAX_MS:Int = 1600;
    public static inline var RESPAWN_GRACE_MS:Int = 3200;
    public static inline var END_GRACE_MS:Int = 1500;
    public static inline var DEDUP_WINDOW_MS:Int = 450;

    // Accuracy weights per rating tier.
    public static inline var W_BRILLIANT:Float = 1.00;
    public static inline var W_BEST:Float = 1.00;
    public static inline var W_EXCELLENT:Float = 0.90;
    public static inline var W_GOOD:Float = 0.75;
    public static inline var W_INACCURACY:Float = 0.45;
    public static inline var W_MISTAKE:Float = 0.20;
    public static inline var W_BLUNDER:Float = 0.00;

    /** Parameterized (accuracy%, baseElo) anchors calibrated across mixed-Elo 1v1 & 2v2 API-Elo datasets (1320–2470). */
    public static final ELO_ANCHORS:Array<{acc:Float, elo:Int}> = [
        {acc: 18.0, elo: 860},
        {acc: 32.0, elo: 1180},
        {acc: 46.0, elo: 1450},
        {acc: 60.0, elo: 1750},
        {acc: 71.0, elo: 1990},
        {acc: 78.0, elo: 2170},
        {acc: 86.0, elo: 2320},
        {acc: 95.0, elo: 2460}
    ];

    public static function badgeFor(rating:String):String {
        return switch (rating) {
            case R_BRILLIANT: "!!";
            case R_BEST: "*";
            case R_EXCELLENT: "!";
            case R_GOOD: "+";
            case R_INACCURACY: "?!";
            case R_MISTAKE: "?";
            case R_BLUNDER: "??";
            default: "-";
        };
    }

    public static function labelFor(rating:String):String {
        return switch (rating) {
            case R_BRILLIANT: "BRILLIANT";
            case R_BEST: "BEST";
            case R_EXCELLENT: "EXCELLENT";
            case R_GOOD: "GOOD";
            case R_INACCURACY: "INACCURACY";
            case R_MISTAKE: "MISTAKE";
            case R_BLUNDER: "BLUNDER";
            default: "MOVE";
        };
    }

    static function priorityOf(rating:String):Int {
        return switch (rating) {
            case R_BRILLIANT: 7;
            case R_BLUNDER: 6;
            case R_BEST: 5;
            case R_EXCELLENT: 4;
            case R_MISTAKE: 3;
            case R_GOOD: 2;
            case R_INACCURACY: 1;
            default: 0;
        };
    }

    static function weightOf(rating:String):Float {
        return switch (rating) {
            case R_BRILLIANT: W_BRILLIANT;
            case R_BEST: W_BEST;
            case R_EXCELLENT: W_EXCELLENT;
            case R_GOOD: W_GOOD;
            case R_INACCURACY: W_INACCURACY;
            case R_MISTAKE: W_MISTAKE;
            case R_BLUNDER: W_BLUNDER;
            default: 0.5;
        };
    }

    public static function analyze(match:Null<GameReviewMatch>, coachName:String = "Lin Fei"):MatchReviewReport {
        var empty:MatchReviewReport = {actions: [], summaries: [], byEnt: new Map()};
        if (match == null || match.players == null || match.players.length == 0) return empty;

        var players = match.players;
        var playerByEnt = new Map<Int, GameReviewPlayer>();
        for (p in players) playerByEnt.set(p.entId, p);

        function nameOf(eid:Int):String {
            var p = playerByEnt.get(eid);
            return p != null && p.name != "" ? p.name : ("Player " + eid);
        }

        function sameTeam(a:Int, b:Int):Bool {
            if (!match.isTeams || a <= 0 || b <= 0) return false;
            var pa = playerByEnt.get(a);
            var pb = playerByEnt.get(b);
            return pa != null && pb != null && pa.team != 0 && pa.team == pb.team;
        }

        var rawEvents = match.events != null ? match.events.copy() : [];
        rawEvents.sort(function(a:GameReviewEvent, b:GameReviewEvent):Int return a.tick - b.tick);

        var actions:Array<RatedAction> = [];

        if (rawEvents.length == 0) {
            // Fallback for v1 sidecars without raw events: evaluate KOs from damageCurve.
            for (p in players) {
                for (pt in p.damageCurve) {
                    if (!pt.isKO) continue;
                    var self = pt.killerEnt == 0 || pt.killerEnt == p.entId;
                    if (self) {
                        actions.push(makeAction(pt.timeMs, pt.timeMs, p.entId, 0, R_BLUNDER, "self_destruct",
                            pt.timeMs <= OPENING_MAX_MS, pt.damage, "", "Self-Destruct",
                            commentLine(R_BLUNDER, "self_destruct", p.name, "", pt.damage, "", coachName)));
                    } else if (pt.killerEnt > 0) {
                        var kName = nameOf(pt.killerEnt);
                        var isGimp = pt.damage <= GIMP_MAX_DMG;
                        var r = isGimp ? R_BRILLIANT : R_BEST;
                        var rule = isGimp ? "offstage_gimp" : "ko";
                        actions.push(makeAction(pt.timeMs, pt.timeMs, pt.killerEnt, p.entId, r, rule,
                            pt.timeMs <= OPENING_MAX_MS, pt.damage, pt.attack,
                            isGimp ? "Early Gimp KO" : "KO Converted",
                            commentLine(r, rule, kName, p.name, pt.damage, pt.attack, coachName)));
                    }
                }
            }
        } else {
            analyzeEvents(rawEvents, players, playerByEnt, match.isTeams, match.durationMs, nameOf, sameTeam, coachName, actions);
        }

        // Deduplicate closely spaced ratings for the same actor (keep highest priority).
        actions.sort(function(a:RatedAction, b:RatedAction):Int {
            if (a.tick != b.tick) return a.tick - b.tick;
            return priorityOf(b.rating) - priorityOf(a.rating);
        });
        var deduped:Array<RatedAction> = [];
        for (act in actions) {
            var merged = false;
            var i = deduped.length - 1;
            while (i >= 0 && (act.tick - deduped[i].tick) <= DEDUP_WINDOW_MS) {
                var prev = deduped[i];
                if (prev.entId == act.entId) {
                    if (priorityOf(act.rating) > priorityOf(prev.rating)) {
                        if (prev.isOpening) act.isOpening = true;
                        deduped[i] = act;
                    } else if (act.isOpening) {
                        prev.isOpening = true;
                    }
                    merged = true;
                    break;
                }
                i--;
            }
            if (!merged) deduped.push(act);
        }

        // Ensure at least the very first rated exchange of the match is flagged as Opening.
        if (deduped.length > 0) {
            var anyOp = false;
            for (a in deduped) if (a.isOpening) { anyOp = true; break; }
            if (!anyOp) deduped[0].isOpening = true;
        }

        // Aggregate per-player accuracy & Elo.
        var summaries:Array<PlayerReviewSummary> = [];
        var byEnt = new Map<Int, PlayerReviewSummary>();
        for (p in players) {
            var s = buildSummary(p, deduped, rawEvents, coachName);
            summaries.push(s);
            byEnt.set(p.entId, s);
        }

        return {actions: deduped, summaries: summaries, byEnt: byEnt};
    }

    static function analyzeEvents(
        events:Array<GameReviewEvent>,
        players:Array<GameReviewPlayer>,
        playerByEnt:Map<Int, GameReviewPlayer>,
        isTeams:Bool,
        durationMs:Int,
        nameOf:Int->String,
        sameTeam:Int->Int->Bool,
        coachName:String,
        out:Array<RatedAction>
    ):Void {
        var hits:Array<GameReviewEvent> = [];
        for (ev in events) if (ev.kind == GameReviewData.EV_HIT && ev.entA != ev.entB && !sameTeam(ev.entA, ev.entB)) hits.push(ev);

        // Per-stock tracking for 0-to-death / gimps / last hit attack.
        var stockDmg = new Map<Int, Float>();
        var stockTookReturnDmg = new Map<String, Bool>(); // "atk:vic" -> did vic hit atk on this stock?
        var stockHitsDealt = new Map<String, Int>();
        var stockDmgDealt = new Map<String, Float>();
        var lastHitAtk = new Map<Int, String>();
        var lastHitFrom = new Map<Int, Int>();
        var firstHitTick = hits.length > 0 ? hits[0].tick : 0;
        var lastHitDealtTick = new Map<Int, Int>();
        var lastHitTakenTick = new Map<Int, Int>();
        var consecutiveWhiffs = new Map<Int, Int>();
        var lastWhiffTick = new Map<Int, Int>();
        var gcSeqs = new Map<String, Bool>(); // "entA:seq" -> true if attack came from a Gravity Cancel
        var respawnUntil = -1;
        var respawnUntilByEnt = new Map<Int, Int>();

        // Estimate grounded stage floor Y so deep blastzone recovery dodges aren't misclassified.
        var stageFloorY = 0;
        for (ev in events) {
            if (!ev.airborne && ev.offStage != true && ev.y != null && ev.y > stageFloorY) {
                stageFloorY = ev.y;
            }
        }

        // Active 2v2 team combo tracking per victim.
        var teamChain = new Map<Int, {team:Int, lastAtk:Int, lastTick:Int, startTick:Int, hits:Int, switches:Int, dmg:Float, actors:Array<Int>}>();

        // Neutral reset & sequence tracking (per unordered player pair so 2v2 lanes stay independent).
        var lastPairHitTick = new Map<String, Int>();
        var neutralClaimedPair = new Map<String, Bool>();
        var lastDodgeByEnt = new Map<Int, GameReviewEvent>();
        var punishClaimedAt = new Map<Int, Int>(); // hitIdx -> already credited as dodge-read or whiff-punish

        // Index hits by time for lookahead queries.
        inline function burstDamageFrom(hitIdx:Int, atkId:Int, vicId:Int):{dmg:Float, endTick:Int, hits:Int, killed:Bool} {
            var startT = hits[hitIdx].tick;
            var prevT = startT;
            var dmg = 0.0;
            var cnt = 0;
            var j = hitIdx;
            while (j < hits.length) {
                var h = hits[j];
                if (h.tick - prevT > 1300) break;
                if (h.entA == atkId && h.entB == vicId) {
                    dmg += h.damage;
                    cnt++;
                    prevT = h.tick;
                } else if (h.entA == vicId && h.entB == atkId) {
                    break;
                }
                j++;
            }
            return {dmg: dmg, endTick: prevT, hits: cnt, killed: false};
        }

        // Checks whether a punish hit/burst led directly to a KO before opponent interference.
        inline function didKillSoon(evIdx:Int, endTick:Int, atkId:Int, vicId:Int):Bool {
            var killed = false;
            var m = evIdx + 1;
            while (m < events.length && events[m].tick <= endTick + 2200) {
                var nm = events[m];
                if (nm.kind == GameReviewData.EV_KILL && nm.entA == vicId) {
                    killed = (nm.entB == atkId || nm.entB <= 0);
                    break;
                }
                if (nm.kind == GameReviewData.EV_HIT && nm.tick > endTick && !sameTeam(nm.entA, nm.entB)) {
                    if (nm.entA == vicId || (nm.entB == vicId && nm.entA != atkId)) break;
                }
                m++;
            }
            return killed;
        }

        // First pass over hits for dodge-reads, neutral wins, and 2v2 team combos, plus stock tracking.
        var hitCursor = 0;
        for (i in 0...events.length) {
            var ev = events[i];
            var isOpen = ev.tick <= OPENING_MAX_MS;
            var actorGraceUntil = isTeams ? (respawnUntilByEnt.exists(ev.entA) ? respawnUntilByEnt.get(ev.entA) : -1) : respawnUntil;
            var inGrace = (ev.tick < actorGraceUntil)
                || (firstHitTick > 0 && ev.tick < firstHitTick)
                || (durationMs > 0 && ev.tick >= durationMs - END_GRACE_MS);

            switch (ev.kind) {
                case GameReviewData.EV_DODGE:
                    lastDodgeByEnt.set(ev.entA, ev);
                    teamChain.remove(ev.entA);

                    // Gravity Cancel check: airborne dodge immediately followed by an attack (<= GC_WINDOW_MS).
                    var isGc = false;
                    if (ev.airborne) {
                        var g = i + 1;
                        while (g < events.length && events[g].tick - ev.tick <= GC_WINDOW_MS) {
                            var ng = events[g];
                            if (ng.kind == GameReviewData.EV_POWER_USE && ng.entA == ev.entA && !ng.isThrow) {
                                isGc = true;
                                gcSeqs.set(ng.entA + ":" + ng.seq, true);
                                break;
                            }
                            g++;
                        }
                    }
                    if (isGc) continue;

                    // Look ahead for punish hit on ev.entA or missed punish by nearby opponent.
                    var punishedHitIdx = -1;
                    var caughtLateIdx = -1;
                    var dodgerHitBack = false;
                    var oppSwung = false;
                    var oppWhiffed = false;
                    var oppWhiffActor = 0;
                    var oppWhiffHeavy = false;
                    var j = i + 1;
                    while (j < events.length && events[j].tick - ev.tick <= PUNISH_MAX_MS) {
                        var nxt = events[j];
                        if (nxt.kind == GameReviewData.EV_HIT && nxt.entB == ev.entA && nxt.entA != ev.entA && !sameTeam(nxt.entA, ev.entA)) {
                            if (nxt.tick - ev.tick >= DODGE_READ_MIN_MS && nxt.tick - ev.tick <= DODGE_READ_MAX_MS) {
                                punishedHitIdx = j;
                            } else {
                                caughtLateIdx = j;
                            }
                            break;
                        }
                        if (nxt.kind == GameReviewData.EV_HIT && nxt.entA == ev.entA && !sameTeam(nxt.entA, nxt.entB)) {
                            dodgerHitBack = true;
                            break; // Dodger hit opponent first, not punished.
                        }
                        if (nxt.kind == GameReviewData.EV_POWER_USE && nxt.entA != ev.entA && !sameTeam(nxt.entA, ev.entA) && !nxt.isThrow) {
                            var d = evDistance(ev, nxt);
                            if (!isTeams || d < 0 || d <= DODGE_CLOSE_DIST) {
                                oppSwung = true;
                                if (nxt.hitLanded != true && nxt.threat == true) {
                                    oppWhiffed = true;
                                    if (oppWhiffActor == 0) {
                                        oppWhiffActor = nxt.entA;
                                        oppWhiffHeavy = isHeavyAttackName(nxt.atkName);
                                    }
                                }
                            }
                        }
                        j++;
                    }

                    var lastTaken = lastHitTakenTick.exists(ev.entA) ? lastHitTakenTick.get(ev.entA) : -10000;
                    var underPressure = ev.threat == true || (ev.tick - lastTaken) <= PRESSURE_WINDOW_MS;
                    var deepRecovery = ev.offStage == true && ev.y != null && stageFloorY > 0 && ev.y > stageFloorY + 350;

                    if (punishedHitIdx >= 0 && !inGrace && !deepRecovery) {
                        // Dodge was caught under pressure; escalate off-stage, heavy, or KO reads.
                        var ph = events[punishedHitIdx];
                        var phIdx = findHitIndex(hits, ph);
                        var pb = phIdx >= 0 ? burstDamageFrom(phIdx, ph.entA, ph.entB) : {dmg: ph.damage, endTick: ph.tick, hits: 1, killed: false};
                        var pKilled = didKillSoon(punishedHitIdx, pb.endTick, ph.entA, ev.entA);
                        var pRate = if (ev.offStage == true && pKilled) {
                            R_BLUNDER;
                        } else if (ev.offStage == true || pKilled || pb.dmg >= OPTIMAL_BEST_DMG || isHeavyAttackName(ph.atkName)) {
                            R_MISTAKE;
                        } else {
                            R_INACCURACY;
                        };
                        var pTitle = ev.offStage == true
                            ? "Predictable Off-Stage Dodge"
                            : (pKilled ? "Fatal Predictable Dodge" : "Predictable Dodge");
                        out.push(makeAction(ev.tick, ph.tick, ev.entA, ph.entA,
                            pRate, "predictable_dodge", isOpen, Math.round(pb.dmg), ph.atkName, pTitle,
                            commentLine(pRate, "predictable_dodge", nameOf(ev.entA), nameOf(ph.entA), Math.round(pb.dmg), ph.atkName, coachName)));
                    } else if (punishedHitIdx < 0 && !inGrace && !deepRecovery) {
                        var lastDealt = lastHitDealtTick.exists(ev.entA) ? lastHitDealtTick.get(ev.entA) : -10000;
                        var isChaseDodge = (ev.tick - lastDealt) <= PRESSURE_WINDOW_MS && ev.dirMask != 0;
                        if (!underPressure && !isChaseDodge) {
                            var offPunished = caughtLateIdx >= 0;
                            if (ev.offStage == true && !offPunished) {
                                var k2 = i + 1;
                                while (k2 < events.length && events[k2].tick - ev.tick <= 1800) {
                                    if ((events[k2].kind == GameReviewData.EV_HIT && events[k2].entB == ev.entA)
                                        || (events[k2].kind == GameReviewData.EV_KILL && events[k2].entA == ev.entA)) {
                                        offPunished = true;
                                        break;
                                    }
                                    k2++;
                                }
                            }
                            if (!(ev.offStage == true && !offPunished && ev.dirMask != 0)) {
                                var r = (ev.offStage == true && offPunished) ? R_MISTAKE : R_INACCURACY;
                                out.push(makeAction(ev.tick, ev.tick, ev.entA, 0, r, "wasted_dodge",
                                    isOpen, 0, "", "Wasted Dodge",
                                    commentLine(r, "wasted_dodge", nameOf(ev.entA), "", 0, "", coachName)));
                            }
                        } else if (ev.threat == true && caughtLateIdx < 0 && !dodgerHitBack) {
                            if (oppWhiffed && oppWhiffActor > 0) {
                                var rU = oppWhiffHeavy ? R_MISTAKE : R_INACCURACY;
                                out.push(makeAction(ev.tick, ev.tick + 400, oppWhiffActor, ev.entA, rU, "unpunished_dodge",
                                    isOpen, 0, "", "Missed Dodge Punish",
                                    commentLine(rU, "unpunished_dodge", nameOf(oppWhiffActor), nameOf(ev.entA), 0, "", coachName)));
                            } else if (!oppSwung && ev.offStage != true && (ev.dirMask == 0 || (ev.tick - lastTaken) <= 750)) {
                                var opp = 0;
                                var lf = lastHitFrom.exists(ev.entA) ? lastHitFrom.get(ev.entA) : 0;
                                if (lf > 0 && lf != ev.entA && !sameTeam(lf, ev.entA)
                                    && (!isTeams || (ev.tick - lastTaken) <= PRESSURE_WINDOW_MS)) {
                                    opp = lf;
                                }
                                if (opp <= 0 && players.length == 2) opp = firstOpponentOf(players, ev.entA, sameTeam);
                                if (opp > 0) {
                                    out.push(makeAction(ev.tick, ev.tick + 400, opp, ev.entA, R_INACCURACY, "unpunished_dodge",
                                        isOpen, 0, "", "Missed Dodge Punish",
                                        commentLine(R_INACCURACY, "unpunished_dodge", nameOf(opp), nameOf(ev.entA), 0, "", coachName)));
                                }
                            }
                        }
                    }

                case GameReviewData.EV_POWER_USE:
                    if (!ev.isThrow && !inGrace) {
                        if (ev.hitLanded == true) {
                            consecutiveWhiffs.set(ev.entA, 0);
                            lastWhiffTick.remove(ev.entA);
                        } else {
                            var prevWt = lastWhiffTick.exists(ev.entA) ? lastWhiffTick.get(ev.entA) : -10000;
                            var baseCw = (ev.tick - prevWt) <= WHIFF_GAP_MAX_MS
                                ? (consecutiveWhiffs.exists(ev.entA) ? consecutiveWhiffs.get(ev.entA) : 0)
                                : 0;
                            var cw = baseCw + 1;
                            lastWhiffTick.set(ev.entA, ev.tick);
                            if (cw >= WHIFF_BURST_MIN) {
                                consecutiveWhiffs.set(ev.entA, 0);
                                lastWhiffTick.remove(ev.entA);
                                out.push(makeAction(ev.tick, ev.tick, ev.entA, 0, R_INACCURACY, "whiff_burst",
                                    isOpen, cw, ev.atkName, "Fighting the Air",
                                    commentLine(R_INACCURACY, "whiff_burst", nameOf(ev.entA), "", cw, ev.atkName, coachName)));
                            } else {
                                consecutiveWhiffs.set(ev.entA, cw);
                            }
                        }
                    }
                    if (ev.isThrow) {
                        // Only penalize throws that miss AND leave the thrower immediately punished while unarmed (or cause an off-stage KO).
                        if (ev.hitLanded != true && !inGrace) {
                            var punishedSoon = false;
                            var k = i + 1;
                            while (k < events.length && events[k].tick - ev.tick <= USELESS_THROW_PUNISH_MS) {
                                var nk = events[k];
                                if (nk.kind == GameReviewData.EV_HIT && nk.entB == ev.entA && nk.entA != ev.entA) {
                                    punishedSoon = true;
                                    break;
                                }
                                if (nk.kind == GameReviewData.EV_KILL && nk.entA == ev.entA && ev.offStage == true) {
                                    punishedSoon = true;
                                    break;
                                }
                                k++;
                            }
                            if (punishedSoon) {
                                out.push(makeAction(ev.tick, ev.tick, ev.entA, 0, R_BLUNDER, "useless_throw",
                                    isOpen, 0, ev.atkName, "Punished Weapon Throw",
                                    commentLine(R_BLUNDER, "useless_throw", nameOf(ev.entA), "", 0, ev.atkName, coachName)));
                            }
                        }
                    } else if (ev.hitLanded != true && ev.threat == true && !inGrace) {
                        // Whiffed attack in threat range: check if an opponent punished it or left it unpunished.
                        var punisherHitIdx = -1;
                        var k = i + 1;
                        while (k < events.length && events[k].tick - ev.tick <= PUNISH_MAX_MS) {
                            var nxt = events[k];
                            if (nxt.kind == GameReviewData.EV_HIT && nxt.entB == ev.entA && nxt.entA != ev.entA && !sameTeam(nxt.entA, ev.entA)
                                && nxt.tick - ev.tick >= PUNISH_MIN_MS) {
                                punisherHitIdx = k;
                                break;
                            }
                            if (nxt.kind == GameReviewData.EV_HIT && nxt.entA == ev.entA) {
                                break;
                            }
                            k++;
                        }
                        if (punisherHitIdx >= 0) {
                            var ph = events[punisherHitIdx];
                            // Find index in hits array for burst measurement
                            var hIdx = findHitIndex(hits, ph);
                            if (hIdx >= 0) {
                                var burst = burstDamageFrom(hIdx, ph.entA, ph.entB);
                                var vicDmg = stockDmg.exists(ph.entB) ? stockDmg.get(ph.entB) : 0.0;
                                var punishKilled = didKillSoon(punisherHitIdx, burst.endTick, ph.entA, ph.entB);
                                if (!ph.isThrow || punishKilled) {
                                    var atKillPct = vicDmg >= KILL_PCT_THRESHOLD;
                                    var pr = if (punishKilled || (burst.dmg >= OPTIMAL_BEST_DMG && !atKillPct)) {
                                        R_BEST;
                                    } else if (atKillPct) {
                                        (burst.dmg >= OPTIMAL_EXCELLENT_DMG && isHeavyAttackName(ph.atkName)) ? R_EXCELLENT : R_GOOD;
                                    } else {
                                        burst.dmg >= OPTIMAL_EXCELLENT_DMG ? R_EXCELLENT : R_GOOD;
                                    };
                                    var prule = pr == R_GOOD ? "suboptimal_punish" : "optimal_punish";
                                    var ptitle = if (punishKilled) {
                                        "Optimal Whiff Punish";
                                    } else if (atKillPct && pr == R_GOOD) {
                                        "Missed Kill Punish";
                                    } else {
                                        pr == R_BEST ? "Optimal Whiff Punish" : (pr == R_EXCELLENT ? "Strong Whiff Punish" : "Sub-Optimal Punish");
                                    };
                                    var coachMsg = (atKillPct && pr == R_GOOD)
                                        ? (nameOf(ph.entA) + " punished the whiff (" + Math.round(burst.dmg) + " dmg), but at "
                                            + Math.round(vicDmg) + "% a sig or recovery could have closed the stock.")
                                        : commentLine(pr, prule, nameOf(ph.entA), nameOf(ph.entB), Math.round(burst.dmg), ph.atkName, coachName);
                                    out.push(makeAction(ph.tick, burst.endTick, ph.entA, ph.entB, pr, prule,
                                        ph.tick <= OPENING_MAX_MS, Math.round(burst.dmg), ph.atkName, ptitle, coachMsg));
                                    punishClaimedAt.set(hIdx, 1);
                                }
                            }
                        } else if (ev.offStage != true && isHeavyAttackName(ev.atkName) && players.length == 2) {
                            var opp = firstOpponentOf(players, ev.entA, sameTeam);
                            if (opp > 0) {
                                out.push(makeAction(ev.tick, ev.tick + 400, opp, ev.entA, R_INACCURACY, "unpunished_whiff",
                                    isOpen, 0, ev.atkName, "Unpunished Whiff",
                                    commentLine(R_INACCURACY, "unpunished_whiff", nameOf(opp), nameOf(ev.entA), 0, ev.atkName, coachName)));
                            }
                        }
                    }

                case GameReviewData.EV_HIT:
                    if (ev.entA == ev.entB || sameTeam(ev.entA, ev.entB)) continue;
                    lastHitDealtTick.set(ev.entA, ev.tick);
                    lastHitTakenTick.set(ev.entB, ev.tick);
                    consecutiveWhiffs.set(ev.entA, 0);
                    lastWhiffTick.remove(ev.entA);
                    teamChain.remove(ev.entA);
                    var curHitIdx = hitCursor < hits.length ? hitCursor++ : findHitIndex(hits, ev);

                    var prevVicDmg = stockDmg.exists(ev.entB) ? stockDmg.get(ev.entB) : 0.0;
                    stockDmg.set(ev.entB, prevVicDmg + ev.damage);
                    lastHitFrom.set(ev.entB, ev.entA);
                    if (ev.atkName != null && ev.atkName != "") lastHitAtk.set(ev.entB, ev.atkName);

                    var pairKey = ev.entA + ":" + ev.entB;
                    var revPairKey = ev.entB + ":" + ev.entA;
                    stockHitsDealt.set(pairKey, (stockHitsDealt.exists(pairKey) ? stockHitsDealt.get(pairKey) : 0) + 1);
                    stockDmgDealt.set(pairKey, (stockDmgDealt.exists(pairKey) ? stockDmgDealt.get(pairKey) : 0.0) + ev.damage);
                    stockTookReturnDmg.set(revPairKey, true);

                    // Dodge read or Gravity Cancel punish check!
                    var lastDodge = lastDodgeByEnt.get(ev.entB);
                    var isGcHit = !ev.isThrow && gcSeqs.exists(ev.entA + ":" + ev.seq);
                    if (lastDodge != null && (ev.tick - lastDodge.tick) >= DODGE_READ_MIN_MS && (ev.tick - lastDodge.tick) <= DODGE_READ_MAX_MS) {
                        var burst = curHitIdx >= 0 ? burstDamageFrom(curHitIdx, ev.entA, ev.entB) : {dmg: ev.damage, endTick: ev.tick, hits: 1, killed: false};
                        out.push(makeAction(ev.tick, burst.endTick, ev.entA, ev.entB, R_BRILLIANT, "dodge_read",
                            isOpen, Math.round(burst.dmg), ev.atkName, isGcHit ? "GC Dodge Read" : "Dodge Read",
                            commentLine(R_BRILLIANT, "dodge_read", nameOf(ev.entA), nameOf(ev.entB), Math.round(burst.dmg), ev.atkName, coachName)));
                        lastDodgeByEnt.remove(ev.entB);
                        if (curHitIdx >= 0) punishClaimedAt.set(curHitIdx, 1);
                    } else if (isGcHit) {
                        var victimDodgeless = lastDodge != null && (ev.tick - lastDodge.tick) <= DODGE_COOLDOWN_MS;
                        var burst = curHitIdx >= 0 ? burstDamageFrom(curHitIdx, ev.entA, ev.entB) : {dmg: ev.damage, endTick: ev.tick, hits: 1, killed: false};
                        var gr = victimDodgeless ? R_BEST : R_EXCELLENT;
                        var grule = victimDodgeless ? "gc_punish" : "gc_hit";
                        out.push(makeAction(ev.tick, burst.endTick, ev.entA, ev.entB, gr, grule,
                            isOpen, Math.round(burst.dmg), ev.atkName, victimDodgeless ? "GC Punish (No Dodge)" : "Gravity Cancel Hit",
                            commentLine(gr, grule, nameOf(ev.entA), nameOf(ev.entB), Math.round(burst.dmg), ev.atkName, coachName)));
                        if (curHitIdx >= 0) punishClaimedAt.set(curHitIdx, 1);
                        gcSeqs.remove(ev.entA + ":" + ev.seq);
                    }

                    // 2v2 Team combo / blackhole check
                    if (isTeams) {
                        var pa = playerByEnt.get(ev.entA);
                        var teamId = pa != null ? pa.team : 0;
                        if (teamId != 0) {
                            var tc = teamChain.get(ev.entB);
                            var tcGap = tc != null ? (ev.tick - tc.lastTick) : 99999;
                            var linkOk = tc != null && tc.team == teamId
                                && (tcGap <= TEAM_COMBO_LINK_MS || (ev.wasStunned && tcGap <= TEAM_COMBO_WINDOW_MS));
                            if (linkOk) {
                                tc.hits++;
                                if (tc.lastAtk != ev.entA) {
                                    tc.switches++;
                                    tc.lastAtk = ev.entA;
                                    if (tc.actors.indexOf(ev.entA) < 0) tc.actors.push(ev.entA);
                                }
                                tc.dmg += ev.damage;
                                tc.lastTick = ev.tick;
                                if (tc.actors.length >= 2 && tc.switches >= 1 && (tc.dmg >= 24.0 || tc.hits >= 3)) {
                                    var isBlackhole = tc.switches >= BLACKHOLE_MIN_SWITCHES
                                        && (tc.hits >= BLACKHOLE_MIN_HITS || tc.dmg >= BLACKHOLE_MIN_DMG);
                                    var tr = isBlackhole ? R_BRILLIANT : R_BEST;
                                    var trule = isBlackhole ? "blackhole" : "team_combo";
                                    var ttitle = isBlackhole ? "2v2 Blackhole Combo" : "2v2 Team Combo";
                                    var duoName = nameOf(tc.actors[0]) + " & " + nameOf(tc.actors[1]);
                                    var tLine = commentLine(tr, trule, duoName, nameOf(ev.entB), Math.round(tc.dmg), "", coachName);
                                    for (aid in [tc.actors[0], tc.actors[1]]) {
                                        out.push(makeAction(tc.startTick, tc.lastTick, aid, ev.entB, tr, trule,
                                            tc.startTick <= OPENING_MAX_MS, Math.round(tc.dmg), ev.atkName, ttitle, tLine));
                                    }
                                }
                            } else {
                                teamChain.set(ev.entB, {
                                    team: teamId, lastAtk: ev.entA, lastTick: ev.tick, startTick: ev.tick,
                                    hits: 1, switches: 0, dmg: ev.damage, actors: [ev.entA]
                                });
                            }
                        }
                    }

                    // Neutral win check after a neutral reset gap (per unordered pair so 2v2 fights stay independent).
                    var nKey = ev.entA < ev.entB ? (ev.entA + ":" + ev.entB) : (ev.entB + ":" + ev.entA);
                    var prevPairT = lastPairHitTick.exists(nKey) ? lastPairHitTick.get(nKey) : -10000;
                    if ((ev.tick - prevPairT) >= NEUTRAL_RESET_MS) {
                        neutralClaimedPair.set(nKey, false);
                    }
                    if (!neutralClaimedPair.get(nKey) && curHitIdx >= 0 && !punishClaimedAt.exists(curHitIdx)) {
                        var nb = burstDamageFrom(curHitIdx, ev.entA, ev.entB);
                        if (nb.dmg >= NEUTRAL_WIN_MIN_DMG || nb.hits >= 2) {
                            neutralClaimedPair.set(nKey, true);
                            out.push(makeAction(ev.tick, nb.endTick, ev.entA, ev.entB, R_EXCELLENT, "neutral_win",
                                isOpen, Math.round(nb.dmg), ev.atkName, "Neutral Win",
                                commentLine(R_EXCELLENT, "neutral_win", nameOf(ev.entA), nameOf(ev.entB), Math.round(nb.dmg), ev.atkName, coachName)));
                        }
                    }
                    lastPairHitTick.set(nKey, ev.tick);

                case GameReviewData.EV_KILL:
                    var victim = ev.entA;
                    respawnUntilByEnt.set(victim, ev.tick + RESPAWN_GRACE_MS);
                    if (!isTeams && ev.tick + RESPAWN_GRACE_MS > respawnUntil) respawnUntil = ev.tick + RESPAWN_GRACE_MS;
                    var killer = ev.entB;
                    var dmgAtKo = Math.round(stockDmg.exists(victim) ? stockDmg.get(victim) : 0.0);
                    var atk = lastHitAtk.exists(victim) ? lastHitAtk.get(victim) : "";
                    if (killer <= 0 || killer == victim) {
                        out.push(makeAction(ev.tick, ev.tick, victim, 0, R_BLUNDER, "self_destruct",
                            isOpen, dmgAtKo, "", "Self-Destruct",
                            commentLine(R_BLUNDER, "self_destruct", nameOf(victim), "", dmgAtKo, "", coachName)));
                    } else {
                        var pk = killer + ":" + victim;
                        var cleanStock = !stockTookReturnDmg.get(pk);
                        var kHits = stockHitsDealt.exists(pk) ? stockHitsDealt.get(pk) : 0;
                        var kDmg = stockDmgDealt.exists(pk) ? stockDmgDealt.get(pk) : 0.0;
                        var isZtd = cleanStock && kHits >= 3 && kDmg >= ZTD_MIN_DMG;
                        var isGimp = (ev.offStage == true || dmgAtKo <= GIMP_MAX_DMG) && dmgAtKo <= GIMP_MAX_DMG;
                        var kr = (isZtd || isGimp) ? R_BRILLIANT : R_BEST;
                        var krule = isZtd ? "zero_to_death" : (isGimp ? "offstage_gimp" : "ko");
                        var ktitle = isZtd ? "0-to-Death KO" : (isGimp ? "Off-Stage Gimp" : "KO Converted");
                        out.push(makeAction(ev.tick, ev.tick, killer, victim, kr, krule,
                            isOpen, dmgAtKo, atk, ktitle,
                            commentLine(kr, krule, nameOf(killer), nameOf(victim), dmgAtKo, atk, coachName)));
                    }

                    // Reset per-stock tracking for victim
                    stockDmg.set(victim, 0.0);
                    lastHitAtk.remove(victim);
                    lastHitFrom.remove(victim);
                    lastDodgeByEnt.remove(victim);
                    teamChain.remove(victim);
                    for (p in players) {
                        stockTookReturnDmg.remove(p.entId + ":" + victim);
                        stockTookReturnDmg.remove(victim + ":" + p.entId);
                        stockHitsDealt.remove(p.entId + ":" + victim);
                        stockDmgDealt.remove(p.entId + ":" + victim);
                    }

                default:
            }
        }
    }

    static function findHitIndex(hits:Array<GameReviewEvent>, target:GameReviewEvent):Int {
        for (i in 0...hits.length) {
            var h = hits[i];
            if (h.tick == target.tick && h.entA == target.entA && h.entB == target.entB && h.seq == target.seq) return i;
        }
        return -1;
    }

    static function evDistance(a:GameReviewEvent, b:GameReviewEvent):Float {
        if (a.x == null || a.y == null || b.x == null || b.y == null) return -1.0;
        var dx:Float = a.x - b.x;
        var dy:Float = a.y - b.y;
        return Math.sqrt(dx * dx + dy * dy);
    }

    static function isHeavyAttackName(atkName:String):Bool {
        if (atkName == null || atkName == "") return false;
        return StringTools.endsWith(atkName, " Heavy")
            || StringTools.endsWith(atkName, " Recovery")
            || StringTools.endsWith(atkName, " Ground Pound");
    }

    static function firstOpponentOf(players:Array<GameReviewPlayer>, entId:Int, sameTeam:Int->Int->Bool):Int {
        for (p in players) {
            if (p.entId != entId && !sameTeam(p.entId, entId)) return p.entId;
        }
        return 0;
    }

    static function buildSummary(
        p:GameReviewPlayer,
        actions:Array<RatedAction>,
        events:Array<GameReviewEvent>,
        coachName:String
    ):PlayerReviewSummary {
        var br = 0; var be = 0; var ex = 0; var go = 0; var inacc = 0; var mi = 0; var bl = 0;
        var wSum = 0.0;
        var cnt = 0;
        var opRating = "";
        for (a in actions) {
            if (a.entId != p.entId) continue;
            if (a.isOpening && opRating == "") opRating = a.rating;
            cnt++;
            wSum += weightOf(a.rating);
            switch (a.rating) {
                case R_BRILLIANT: br++;
                case R_BEST: be++;
                case R_EXCELLENT: ex++;
                case R_GOOD: go++;
                case R_INACCURACY: inacc++;
                case R_MISTAKE: mi++;
                case R_BLUNDER: bl++;
                default:
            }
        }

        // Compute per-player attack hit rate, signature discipline, combo stun follow-up, and dodge mixup spread.
        var pwrHits = 0;
        var pwrTotal = 0;
        var sigTotal = 0;
        var hitTotal = 0;
        var stunHits = 0;
        for (ev in events) {
            if (ev.entA != p.entId) continue;
            if (ev.kind == GameReviewData.EV_POWER_USE && !ev.isThrow) {
                pwrTotal++;
                if (ev.hitLanded == true) pwrHits++;
                if (ev.atkName != null && StringTools.endsWith(ev.atkName, " Heavy")) sigTotal++;
            } else if (ev.kind == GameReviewData.EV_HIT && ev.entB != p.entId) {
                hitTotal++;
                if (ev.wasStunned) stunHits++;
            }
        }
        var atkRate = pwrTotal >= 5 ? (pwrHits / pwrTotal) : 0.45;
        var atkAdjust = pwrTotal >= 5 ? Math.max(-9.0, Math.min(4.0, (atkRate - 0.35) * 28.0)) : 0.0;
        var sigShare = pwrTotal >= 8 ? (sigTotal / pwrTotal) : 0.14;
        var sigAdjust = pwrTotal >= 8 ? Math.max(-5.0, Math.min(2.0, (0.14 - sigShare) * 22.0)) : 0.0;
        var stunRatio = hitTotal >= 8 ? (stunHits / hitTotal) : 0.65;

        var dgSum = 0; var dgMax = 0; var dgDirs = 0;
        if (p.dodgeGrid != null) {
            for (c in p.dodgeGrid) {
                dgSum += c;
                if (c > dgMax) dgMax = c;
                if (c > 0) dgDirs++;
            }
        }
        var dgMaxPct = dgSum >= 8 ? (dgMax / dgSum) : 0.30;
        var dgAdjust = dgSum >= 8
            ? Math.max(-7.0, Math.min(3.0, (dgDirs - 6.0) * 1.1 + (0.33 - dgMaxPct) * 12.0))
            : 0.0;

        // Blend action accuracy with attack hit rate, match dominance, speed, and defensive/sig habits.
        var rawAcc = cnt > 0 ? (wSum / cnt) * 100.0 : 60.0;
        var netKos = p.kos - p.falls;
        var dmgEff = (p.damageDealt + p.damageTaken) > 0
            ? ((p.damageDealt - p.damageTaken) / (p.damageDealt + p.damageTaken)) * 4.0
            : 0.0;
        var koFactor = Math.max(-5.0, Math.min(6.0, netKos * 1.0 + dmgEff));
        var apsBonus = p.apsAvg > 0 ? Math.max(-2.5, Math.min(2.5, (p.apsAvg * atkRate - 1.85) * 2.5)) : 0.0;

        var acc = Math.max(12.0, Math.min(99.5, Math.round((rawAcc + atkAdjust + sigAdjust + dgAdjust + koFactor + apsBonus) * 10.0) / 10.0));
        var dgElo = dgSum >= 8 ? Math.max(-160.0, Math.min(90.0, (dgDirs - 6.0) * 32.0 + (0.33 - dgMaxPct) * 280.0)) : 0.0;
        var sigElo = pwrTotal >= 8 ? Math.max(-140.0, Math.min(40.0, (0.14 - sigShare) * 520.0)) : 0.0;
        var stunElo = hitTotal >= 8 ? Math.max(-70.0, Math.min(50.0, (stunRatio - 0.65) * 200.0)) : 0.0;
        var elo = estimateElo(acc, cnt > 0 ? bl / cnt : 0.0, cnt > 0 ? mi / cnt : 0.0, p.selfKos, p.apsAvg, atkRate, dgElo + sigElo + stunElo);

        var verdict = if (bl >= 2) {
            coachName + ": Too many costly blunders — clean up throws and recovery.";
        } else if (br >= 2 || acc >= 85.0) {
            coachName + ": Sharp reads and ruthless conversions!";
        } else if (mi + inacc > br + be + ex) {
            coachName + ": Tighten your dodge discipline and punish whiffs harder.";
        } else {
            coachName + ": Solid neutral control — push off-stage edgeguards further.";
        };

        return {
            entId: p.entId,
            name: p.name,
            accuracy: acc,
            estElo: elo,
            brilliant: br,
            best: be,
            excellent: ex,
            good: go,
            inaccuracy: inacc,
            mistake: mi,
            blunder: bl,
            openingRating: opRating,
            verdict: verdict
        };
    }

    public static function estimateElo(
        accuracy:Float,
        blunderRate:Float,
        mistakeRate:Float,
        selfKos:Int,
        apsAvg:Float = 0.0,
        atkRate:Float = 0.45,
        habitDelta:Float = 0.0
    ):Int {
        var base = ELO_ANCHORS[0].elo * 1.0;
        if (accuracy >= ELO_ANCHORS[ELO_ANCHORS.length - 1].acc) {
            base = ELO_ANCHORS[ELO_ANCHORS.length - 1].elo;
        } else {
            for (i in 0...(ELO_ANCHORS.length - 1)) {
                var a0 = ELO_ANCHORS[i];
                var a1 = ELO_ANCHORS[i + 1];
                if (accuracy >= a0.acc && accuracy <= a1.acc) {
                    var t = (accuracy - a0.acc) / (a1.acc - a0.acc);
                    base = a0.elo + t * (a1.elo - a0.elo);
                    break;
                }
            }
        }
        var usefulAps = apsAvg > 0 ? apsAvg * atkRate : 0.0;
        var apsDelta = apsAvg > 0 ? Math.max(-90.0, Math.min(65.0, (usefulAps - 1.85) * 90.0)) : 0.0;
        var penalty = blunderRate * 150.0 + mistakeRate * 70.0 + selfKos * 25.0;
        var elo = Math.round((base + apsDelta + habitDelta - penalty) / 10.0) * 10;
        if (elo < 700) elo = 700;
        if (elo > 2600) elo = 2600;
        return elo;
    }

    static function makeAction(
        tick:Int, endTick:Int, entId:Int, targetId:Int, rating:String, rule:String,
        isOpening:Bool, damage:Int, attackName:String, title:String, coachLine:String
    ):RatedAction {
        return {
            tick: tick,
            endTick: endTick,
            entId: entId,
            targetId: targetId,
            rating: rating,
            rule: rule,
            isOpening: isOpening,
            damage: damage,
            attackName: attackName != null ? attackName : "",
            title: title,
            coachLine: coachLine
        };
    }

    static function commentLine(
        rating:String, rule:String, actor:String, target:String, dmg:Int, atk:String, coach:String
    ):String {
        var moveStr = atk != null && atk != "" ? (" with " + atk) : "";
        return switch (rule) {
            case "dodge_read":
                actor + " read " + target + "'s dodge" + moveStr + " for " + dmg + " dmg! Flow like water.";
            case "gc_punish":
                "Clean GC" + moveStr + " by " + actor + " caught " + target + " without a dodge (" + dmg + " dmg).";
            case "gc_hit":
                actor + " landed a Gravity Cancel" + moveStr + " on " + target + " (" + dmg + " dmg).";
            case "predictable_dodge":
                actor + "'s defensive dodge was caught by " + target + moveStr + (dmg > 0 ? " (" + dmg + " dmg)" : "") + " — vary timing and direction.";
            case "whiff_burst":
                actor + " whiffed " + dmg + " attacks in a row — slow down and wait for a real opening.";
            case "offstage_gimp":
                "Brilliant off-stage gimp! " + actor + " took " + target + "'s stock at just " + dmg + " dmg.";
            case "zero_to_death":
                "Untouchable! " + actor + " dismantled " + target + " for a clean 0-to-death!";
            case "ko":
                actor + " closed the stock on " + target + moveStr + " (" + dmg + " dmg). Best execution.";
            case "team_combo":
                actor + " synced up a 2v2 team combo on " + target + " (" + dmg + " dmg).";
            case "blackhole":
                "Devastating 2v2 blackhole by " + actor + " on " + target + " (" + dmg + " dmg)!";
            case "optimal_punish":
                actor + " punished the whiff" + moveStr + " for " + dmg + " dmg — textbook timing.";
            case "suboptimal_punish":
                actor + " caught the whiff (" + dmg + " dmg), though a heavier follow-up was open.";
            case "neutral_win":
                actor + " won neutral cleanly on " + target + " (" + dmg + " dmg).";
            case "wasted_dodge":
                actor + " burned dodge with no threat nearby — stay patient and hold your defense.";
            case "unpunished_dodge":
                actor + " let " + target + "'s dodge go unpunished — wait out the invulnerability and strike.";
            case "unpunished_whiff":
                actor + " let " + target + " recover after a whiff without contesting space.";
            case "self_destruct":
                actor + " self-destructed at " + dmg + " dmg! Watch your jumps and recovery options.";
            case "useless_throw":
                actor + " tossed their weapon away without pressure — keep your stance armed.";
            default:
                coach + ": " + actor + " (" + labelFor(rating) + ").";
        };
    }
}
