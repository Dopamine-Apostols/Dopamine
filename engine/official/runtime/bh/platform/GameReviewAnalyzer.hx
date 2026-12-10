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
    public static inline var DODGE_READ_MAX_MS:Int = 780;
    public static inline var PUNISH_MIN_MS:Int = 100;
    public static inline var PUNISH_MAX_MS:Int = 950;
    public static inline var NEUTRAL_RESET_MS:Int = 1800;
    public static inline var NEUTRAL_WIN_MIN_DMG:Float = 22.0;
    public static inline var OPTIMAL_BEST_DMG:Float = 32.0;
    public static inline var OPTIMAL_EXCELLENT_DMG:Float = 20.0;
    public static inline var GIMP_MAX_DMG:Float = 100.0;
    public static inline var ZTD_MIN_DMG:Float = 95.0;
    public static inline var TEAM_COMBO_WINDOW_MS:Int = 1500;
    public static inline var BLACKHOLE_MIN_HITS:Int = 4;
    public static inline var BLACKHOLE_MIN_DMG:Float = 75.0;
    public static inline var USELESS_THROW_PUNISH_MS:Int = 2200;
    public static inline var DEDUP_WINDOW_MS:Int = 450;

    // Accuracy weights per rating tier.
    public static inline var W_BRILLIANT:Float = 1.00;
    public static inline var W_BEST:Float = 1.00;
    public static inline var W_EXCELLENT:Float = 0.90;
    public static inline var W_GOOD:Float = 0.72;
    public static inline var W_INACCURACY:Float = 0.45;
    public static inline var W_MISTAKE:Float = 0.20;
    public static inline var W_BLUNDER:Float = 0.00;

    /** Parameterized (accuracy%, baseElo) anchors for calibration on mixed-Elo .replay datasets. */
    public static final ELO_ANCHORS:Array<{acc:Float, elo:Int}> = [
        {acc: 25.0, elo: 850},
        {acc: 40.0, elo: 1050},
        {acc: 55.0, elo: 1280},
        {acc: 68.0, elo: 1520},
        {acc: 78.0, elo: 1760},
        {acc: 86.0, elo: 2000},
        {acc: 92.0, elo: 2240},
        {acc: 97.0, elo: 2450}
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
            analyzeEvents(rawEvents, players, playerByEnt, match.isTeams, nameOf, sameTeam, coachName, actions);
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
            var s = buildSummary(p, deduped, coachName);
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

        // Active 2v2 team combo tracking per victim.
        var teamChain = new Map<Int, {team:Int, lastAtk:Int, lastTick:Int, startTick:Int, hits:Int, dmg:Float, actors:Array<Int>}>();

        // Neutral reset & sequence tracking.
        var lastGlobalHitTick = -10000;
        var neutralWinnerClaimed = false;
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

        // First pass over hits for dodge-reads, neutral wins, and 2v2 team combos, plus stock tracking.
        var hitCursor = 0;
        for (i in 0...events.length) {
            var ev = events[i];
            var isOpen = ev.tick <= OPENING_MAX_MS;

            switch (ev.kind) {
                case GameReviewData.EV_DODGE:
                    lastDodgeByEnt.set(ev.entA, ev);

                    // Look ahead for punish hit on ev.entA or missed punish by nearby opponent.
                    var punishedHitIdx = -1;
                    var oppWhiffed = false;
                    var j = i + 1;
                    while (j < events.length && events[j].tick - ev.tick <= PUNISH_MAX_MS) {
                        var nxt = events[j];
                        if (nxt.kind == GameReviewData.EV_HIT && nxt.entB == ev.entA && nxt.entA != ev.entA && !sameTeam(nxt.entA, ev.entA)) {
                            if (nxt.tick - ev.tick >= DODGE_READ_MIN_MS && nxt.tick - ev.tick <= DODGE_READ_MAX_MS) {
                                punishedHitIdx = j;
                            }
                            break;
                        }
                        if (nxt.kind == GameReviewData.EV_HIT && nxt.entA == ev.entA) {
                            break; // Dodger hit opponent first, not punished.
                        }
                        if (nxt.kind == GameReviewData.EV_POWER_USE && nxt.entA != ev.entA && !sameTeam(nxt.entA, ev.entA)
                            && nxt.hitLanded != true && nxt.threat == true) {
                            oppWhiffed = true;
                        }
                        j++;
                    }

                    if (punishedHitIdx < 0) {
                        if (ev.threat != true) {
                            var r = ev.offStage == true ? R_MISTAKE : R_INACCURACY;
                            out.push(makeAction(ev.tick, ev.tick, ev.entA, 0, r, "wasted_dodge",
                                isOpen, 0, "", "Wasted Dodge",
                                commentLine(r, "wasted_dodge", nameOf(ev.entA), "", 0, "", coachName)));
                        } else if (oppWhiffed) {
                            // Nearest opponent swung & missed punishing the dodge.
                            var missActor = 0;
                            var k = i + 1;
                            while (k < events.length && events[k].tick - ev.tick <= PUNISH_MAX_MS) {
                                var nk = events[k];
                                if (nk.kind == GameReviewData.EV_POWER_USE && nk.entA != ev.entA && !sameTeam(nk.entA, ev.entA) && nk.hitLanded != true) {
                                    missActor = nk.entA;
                                    break;
                                }
                                k++;
                            }
                            if (missActor > 0) {
                                out.push(makeAction(ev.tick, ev.tick + 400, missActor, ev.entA, R_MISTAKE, "unpunished_dodge",
                                    isOpen, 0, "", "Missed Dodge Punish",
                                    commentLine(R_MISTAKE, "unpunished_dodge", nameOf(missActor), nameOf(ev.entA), 0, "", coachName)));
                            }
                        }
                    }

                case GameReviewData.EV_POWER_USE:
                    if (ev.isThrow) {
                        if (ev.hitLanded != true && ev.offStage != true && ev.threat != true) {
                            // Check if thrower was punished soon after or simply tossed weapon with no threat.
                            var punishedSoon = false;
                            var k = i + 1;
                            while (k < events.length && events[k].tick - ev.tick <= USELESS_THROW_PUNISH_MS) {
                                if (events[k].kind == GameReviewData.EV_HIT && events[k].entB == ev.entA) {
                                    punishedSoon = true;
                                    break;
                                }
                                k++;
                            }
                            if (punishedSoon || ev.threat != true) {
                                out.push(makeAction(ev.tick, ev.tick, ev.entA, 0, R_BLUNDER, "useless_throw",
                                    isOpen, 0, ev.atkName, "Wasted Weapon Throw",
                                    commentLine(R_BLUNDER, "useless_throw", nameOf(ev.entA), "", 0, ev.atkName, coachName)));
                            }
                        }
                    } else if (ev.hitLanded != true && ev.threat == true) {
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
                                var pr = burst.dmg >= OPTIMAL_BEST_DMG ? R_BEST : (burst.dmg >= OPTIMAL_EXCELLENT_DMG ? R_EXCELLENT : R_GOOD);
                                var prule = pr == R_GOOD ? "suboptimal_punish" : "optimal_punish";
                                var ptitle = pr == R_BEST ? "Optimal Whiff Punish" : (pr == R_EXCELLENT ? "Strong Whiff Punish" : "Sub-Optimal Punish");
                                out.push(makeAction(ph.tick, burst.endTick, ph.entA, ph.entB, pr, prule,
                                    ph.tick <= OPENING_MAX_MS, Math.round(burst.dmg), ph.atkName, ptitle,
                                    commentLine(pr, prule, nameOf(ph.entA), nameOf(ph.entB), Math.round(burst.dmg), ph.atkName, coachName)));
                                punishClaimedAt.set(hIdx, 1);
                            }
                        } else if (ev.offStage != true) {
                            // Pick primary nearby opponent if 1v1
                            var opp = firstOpponentOf(players, ev.entA, sameTeam);
                            if (opp > 0 && players.length == 2) {
                                out.push(makeAction(ev.tick, ev.tick + 400, opp, ev.entA, R_INACCURACY, "unpunished_whiff",
                                    isOpen, 0, ev.atkName, "Unpunished Whiff",
                                    commentLine(R_INACCURACY, "unpunished_whiff", nameOf(opp), nameOf(ev.entA), 0, ev.atkName, coachName)));
                            }
                        }
                    }

                case GameReviewData.EV_HIT:
                    if (ev.entA == ev.entB || sameTeam(ev.entA, ev.entB)) continue;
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

                    // Dodge read check!
                    var lastDodge = lastDodgeByEnt.get(ev.entB);
                    if (lastDodge != null && (ev.tick - lastDodge.tick) >= DODGE_READ_MIN_MS && (ev.tick - lastDodge.tick) <= DODGE_READ_MAX_MS) {
                        var burst = curHitIdx >= 0 ? burstDamageFrom(curHitIdx, ev.entA, ev.entB) : {dmg: ev.damage, endTick: ev.tick, hits: 1, killed: false};
                        out.push(makeAction(ev.tick, burst.endTick, ev.entA, ev.entB, R_BRILLIANT, "dodge_read",
                            isOpen, Math.round(burst.dmg), ev.atkName, "Dodge Read",
                            commentLine(R_BRILLIANT, "dodge_read", nameOf(ev.entA), nameOf(ev.entB), Math.round(burst.dmg), ev.atkName, coachName)));
                        lastDodgeByEnt.remove(ev.entB);
                        if (curHitIdx >= 0) punishClaimedAt.set(curHitIdx, 1);
                    }

                    // 2v2 Team combo / blackhole check
                    if (isTeams) {
                        var pa = playerByEnt.get(ev.entA);
                        var teamId = pa != null ? pa.team : 0;
                        if (teamId != 0) {
                            var tc = teamChain.get(ev.entB);
                            if (tc != null && tc.team == teamId && (ev.tick - tc.lastTick) <= TEAM_COMBO_WINDOW_MS) {
                                if (tc.lastAtk != ev.entA) {
                                    tc.hits++;
                                    tc.lastAtk = ev.entA;
                                    if (tc.actors.indexOf(ev.entA) < 0) tc.actors.push(ev.entA);
                                }
                                tc.dmg += ev.damage;
                                tc.lastTick = ev.tick;
                                if (tc.actors.length >= 2 && tc.hits >= 2) {
                                    var isBlackhole = tc.hits >= BLACKHOLE_MIN_HITS || tc.dmg >= BLACKHOLE_MIN_DMG;
                                    var tr = isBlackhole ? R_EXCELLENT : R_BEST;
                                    var trule = isBlackhole ? "blackhole" : "team_combo";
                                    var ttitle = isBlackhole ? "2v2 Blackhole Combo" : "2v2 Team Combo";
                                    out.push(makeAction(tc.startTick, tc.lastTick, ev.entA, ev.entB, tr, trule,
                                        tc.startTick <= OPENING_MAX_MS, Math.round(tc.dmg), ev.atkName, ttitle,
                                        commentLine(tr, trule, nameOf(tc.actors[0]) + " & " + nameOf(tc.actors[1]), nameOf(ev.entB), Math.round(tc.dmg), "", coachName)));
                                }
                            } else {
                                teamChain.set(ev.entB, {
                                    team: teamId, lastAtk: ev.entA, lastTick: ev.tick, startTick: ev.tick,
                                    hits: 1, dmg: ev.damage, actors: [ev.entA]
                                });
                            }
                        }
                    }

                    // Neutral win check after a neutral reset gap.
                    if ((ev.tick - lastGlobalHitTick) >= NEUTRAL_RESET_MS) {
                        neutralWinnerClaimed = false;
                    }
                    if (!neutralWinnerClaimed && curHitIdx >= 0 && !punishClaimedAt.exists(curHitIdx)) {
                        var nb = burstDamageFrom(curHitIdx, ev.entA, ev.entB);
                        if (nb.dmg >= NEUTRAL_WIN_MIN_DMG || nb.hits >= 2) {
                            neutralWinnerClaimed = true;
                            out.push(makeAction(ev.tick, nb.endTick, ev.entA, ev.entB, R_EXCELLENT, "neutral_win",
                                isOpen, Math.round(nb.dmg), ev.atkName, "Neutral Win",
                                commentLine(R_EXCELLENT, "neutral_win", nameOf(ev.entA), nameOf(ev.entB), Math.round(nb.dmg), ev.atkName, coachName)));
                        }
                    }
                    lastGlobalHitTick = ev.tick;

                case GameReviewData.EV_KILL:
                    var victim = ev.entA;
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

    static function firstOpponentOf(players:Array<GameReviewPlayer>, entId:Int, sameTeam:Int->Int->Bool):Int {
        for (p in players) {
            if (p.entId != entId && !sameTeam(p.entId, entId)) return p.entId;
        }
        return 0;
    }

    static function buildSummary(p:GameReviewPlayer, actions:Array<RatedAction>, coachName:String):PlayerReviewSummary {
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

        // Blend action accuracy with baseline match execution so low-event matches stay reasonable.
        var rawAcc = cnt > 0 ? (wSum / cnt) * 100.0 : 65.0;
        var koFactor = (p.kos - p.selfKos * 1.5) * 2.5;
        var acc = Math.max(10.0, Math.min(99.5, Math.round((rawAcc + koFactor) * 10.0) / 10.0));
        var elo = estimateElo(acc, cnt > 0 ? bl / cnt : 0.0, cnt > 0 ? mi / cnt : 0.0, p.selfKos);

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

    public static function estimateElo(accuracy:Float, blunderRate:Float, mistakeRate:Float, selfKos:Int):Int {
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
        var penalty = blunderRate * 220.0 + mistakeRate * 95.0 + selfKos * 45.0;
        var elo = Math.round((base - penalty) / 10.0) * 10;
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
