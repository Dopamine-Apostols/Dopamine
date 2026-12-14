import bh.platform.GameReviewData;
import bh.platform.GameReviewMoments;
import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewRecorder;

class TestGameReviewMain {
    static function assertEq(actual:Dynamic, expected:Dynamic, label:String):Void {
        if (actual != expected) throw label + ": expected " + expected + ", got " + actual;
    }

    static function main():Void {
        // 1. Dodge direction 3x3 grid + opposing-bit cancellation
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 4), 0, "UL = 0");
        assertEq(GameReviewData.dodgeDirectionIndex(1), 1, "U = 1");
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 8), 2, "UR = 2");
        assertEq(GameReviewData.dodgeDirectionIndex(4), 3, "L = 3");
        assertEq(GameReviewData.dodgeDirectionIndex(0), 4, "Spot = 4");
        assertEq(GameReviewData.dodgeDirectionIndex(8), 5, "R = 5");
        assertEq(GameReviewData.dodgeDirectionIndex(2 | 4), 6, "DL = 6");
        assertEq(GameReviewData.dodgeDirectionIndex(2), 7, "D = 7");
        assertEq(GameReviewData.dodgeDirectionIndex(2 | 8), 8, "DR = 8");
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 2 | 4 | 8), 4, "opposing bits cancel to Spot = 4");

        // 2. Attack label resolution
        var l1 = GameReviewRecorder.resolveLabel("HammerNair", "Hammer", 4, false, true);
        assertEq(l1.name, "Hammer Neutral Air", "slot 4 Hammer -> Hammer Neutral Air");
        assertEq(l1.weaponKey, "Hammer", "weaponKey Hammer");
        var l2 = GameReviewRecorder.resolveLabel("", "RocketLance", 0, true, false);
        assertEq(l2.name, "Rocket Lance Throw", "throw RocketLance -> Rocket Lance Throw");
        assertEq(l2.weaponKey, "RocketLance", "weaponKey RocketLance");
        var l3 = GameReviewRecorder.resolveLabel("KatarSlight", "", 0, false, false);
        assertEq(l3.name, "Katar Side Light", "heuristic KatarSlight");
        assertEq(l3.weaponKey, "Katar", "heuristic weaponKey Katar");
        var l4 = GameReviewRecorder.resolveLabel("UnarmedNlight", "Unarmed", 1, false, false);
        assertEq(l4.name, "Unarmed Neutral Light", "unarmed label");
        assertEq(l4.weaponKey, "", "unarmed has empty weaponKey");

        // 3. Full 1v1 timeline with multi-hit, true combo, string, counter-hit break, clash, KO, and rollback
        var fold = new GameReviewFold();
        var s1 = fold.slotFor(1);
        var s2 = fold.slotFor(2);
        assertEq(s1, 0, "slot 1");
        assertEq(s2, 1, "slot 2");

        var roster:Array<GameReviewRosterEntry> = [
            {entId: 1, userId: 101, name: "Scarlet", team: 0, isLocal: true, legendId: 9, legendName: "Scarlet", portrait: "Scarlet", portraitFile: ""},
            {entId: 2, userId: 202, name: "Ember", team: 0, isLocal: false, legendId: 22, legendName: "Ember", portrait: "Ember", portraitFile: ""}
        ];

        // 4 ticks: p1 airborne on 2, wall on 1; p2 airborne on 1, wall on 0
        fold.recordTick(1000, 3, 1, 1);
        fold.recordTick(1016, 3, 3, 0);
        fold.recordTick(1032, 3, 0, 0);
        fold.recordTick(1048, 3, 0, 0);

        fold.recordDodge(1016, 1, 4, true); // p1 air left dodge
        fold.recordDodge(1032, 2, 0, false); // p2 ground spot dodge
        fold.recordDash(1032, 2);
        fold.recordJump(1032, 1);
        fold.recordClash(1048, 1, 2);
        fold.recordClash(1048, 2, 1); // duplicate reverse-pair in same tick must be deduplicated

        // Multi-hit move (seq 1) should count as 1 hit with summed damage
        fold.recordPowerUse(1064, 1, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1);
        fold.recordHit(1080, 1, 2, 10.0, false, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1, false);
        fold.recordHit(1096, 1, 2, 12.0, true, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1, false);

        // Follow-up true combo (seq 2 while stunned) -> true combo 2 hits, 38 dmg (10+12+16)
        fold.recordPowerUse(1150, 1, "Hammer_Side Air", "Hammer Side Air", "Hammer", 2);
        fold.recordHit(1166, 1, 2, 16.0, true, "Hammer_Side Air", "Hammer Side Air", "Hammer", 2, false);

        // Delayed follow-up within 1500ms while not stunned -> extends string to 3 hits, 58 dmg
        fold.recordPowerUse(1600, 1, "Hammer_Down Heavy", "Hammer Down Heavy", "Hammer", 3);
        fold.recordHit(1616, 1, 2, 20.0, false, "Hammer_Down Heavy", "Hammer Down Heavy", "Hammer", 3, false);

        // Rollback test: record bogus event at tick 2000 then roll back to 1700
        fold.recordDash(2000, 1);
        fold.recordHit(2016, 2, 1, 99.0, false, "Katar_Side Light", "Katar Side Light", "Katar", 99, false);
        fold.recordTick(2016, 3, 3, 3);
        fold.rollback(1700);

        // Victim KOs after Hammer Down Heavy
        fold.recordKill(1800, 2, 1);
        // Self-KO for p1
        fold.recordKill(2200, 1, 0);

        var m = fold.build("STOCK", "Brawlhaven", false, roster, 1000);
        assertEq(m.durationMs, 1200, "duration 2200 - 1000 = 1200ms");
        assertEq(m.players.length, 2, "2 players");

        var p1 = m.players[0];
        var p2 = m.players[1];
        assertEq(p1.damageDealt, 58, "p1 damage dealt");
        assertEq(p2.damageTaken, 58, "p2 damage taken");
        assertEq(p1.damageTaken, 0, "rolled back hit removed from p1 damageTaken");
        assertEq(p1.kos, 1, "p1 kos");
        assertEq(p2.falls, 1, "p2 falls");
        assertEq(p2.selfKos, 0, "p2 selfKos");
        assertEq(p1.falls, 1, "p1 falls");
        assertEq(p1.selfKos, 1, "p1 selfKos");
        assertEq(p1.dodges, 1, "p1 dodges");
        assertEq(p1.airDodges, 1, "p1 airDodges");
        assertEq(p1.dodgeGrid[3], 1, "p1 left dodge cell");
        assertEq(p2.dodgeGrid[4], 1, "p2 spot dodge cell");
        assertEq(p2.dashes, 1, "p2 dashes (bogus p1 dash rolled back)");
        assertEq(p1.dashes, 0, "p1 dashes rolled back");
        assertEq(p1.jumps, 1, "p1 jumps");
        assertEq(p1.airPct, 50, "p1 2/4 air = 50%");
        assertEq(p1.wallPct, 25, "p1 1/4 wall = 25%");
        assertEq(p1.clashes, 1, "p1 clash");
        assertEq(p2.clashes, 1, "p2 clash");
        assertEq(p1.trueCombos, 1, "p1 1 true combo");
        assertEq(p1.bestComboHits, 2, "p1 best true combo 2 hits");
        assertEq(p1.bestComboDamage, 38, "p1 best true combo 38 dmg");
        assertEq(p1.strings, 1, "p1 1 string");
        assertEq(p1.bestStringHits, 3, "p1 best string 3 hits");
        assertEq(p1.bestStringDamage, 58, "p1 best string 58 dmg");

        // KO attribution on p2's last killer attack (Hammer Down Heavy)
        var foundDHeavy = false;
        for (a in p1.attacks) {
            if (a.key == "Hammer_Down Heavy") {
                foundDHeavy = true;
                assertEq(a.kos, 1, "Hammer Down Heavy credited with 1 KO");
                assertEq(a.hits, 1, "Hammer Down Heavy 1 hit");
                assertEq(a.damage, 20, "Hammer Down Heavy 20 dmg");
            }
            if (a.key == "Hammer_Neutral Air") {
                assertEq(a.hits, 1, "multi-hit Nair deduplicated to 1 hit");
                assertEq(a.damage, 22, "multi-hit Nair summed to 22 dmg");
            }
        }
        assertEq(foundDHeavy, true, "found Hammer Down Heavy");

        // Damage curve KO marker check on p2
        var koMarker = false;
        for (pt in p2.damageCurve) {
            if (pt.isKO && pt.damage == 58) koMarker = true;
        }
        assertEq(koMarker, true, "p2 damage curve has KO marker at 58 dmg");

        // KO points carry the killer and the attack (Game Review damage tab KO cards)
        var koPt:GameReviewDamagePoint = null;
        for (pt in p2.damageCurve) if (pt.isKO) koPt = pt;
        assertEq(koPt.killerEnt, 1, "p2 KO point credits entId 1");
        assertEq(koPt.attack, "Hammer Down Heavy", "p2 KO point attack name");
        var selfPt:GameReviewDamagePoint = null;
        for (pt in p1.damageCurve) if (pt.isKO) selfPt = pt;
        assertEq(selfPt.killerEnt, 0, "p1 self-KO point has killerEnt 0");
        assertEq(selfPt.attack, "", "p1 self-KO point has no attack");

        // 4. 4-player teams friendly-fire exclusion
        var f4 = new GameReviewFold();
        f4.slotFor(1); f4.slotFor(2); f4.slotFor(3); f4.slotFor(4);
        var r4:Array<GameReviewRosterEntry> = [
            {entId: 1, userId: 1, name: "A", team: 1, isLocal: true, legendId: 1, legendName: "Bodvar", portrait: "", portraitFile: ""},
            {entId: 2, userId: 2, name: "B", team: 1, isLocal: false, legendId: 2, legendName: "Cassidy", portrait: "", portraitFile: ""},
            {entId: 3, userId: 3, name: "C", team: 2, isLocal: false, legendId: 3, legendName: "Orion", portrait: "", portraitFile: ""},
            {entId: 4, userId: 4, name: "D", team: 2, isLocal: false, legendId: 4, legendName: "Lord Vraxx", portrait: "", portraitFile: ""}
        ];
        f4.recordTick(100, 15, 0, 0);
        // Teammate hit should not count as damageDealt for attacker or combo, but victim still takes damage
        f4.recordHit(116, 1, 2, 15.0, false, "Sword_Side Light", "Sword Side Light", "Sword", 1, false);
        f4.recordHit(132, 1, 3, 20.0, false, "Sword_Side Light", "Sword Side Light", "Sword", 2, false);
        var m4 = f4.build("STOCK", "Mammoth Fortress", true, r4, 100);
        assertEq(m4.players.length, 4, "4 players");
        assertEq(m4.players[0].damageDealt, 20, "team friendly-fire excluded from attacker damageDealt");
        assertEq(m4.players[1].damageTaken, 15, "teammate still records damageTaken");

        // 5. Actions per second (popcount, formatDecimal, even & odd medians, partial-second exclusion, rollback)
        assertEq(GameReviewData.popcount(0), 0, "popcount(0)");
        assertEq(GameReviewData.popcount(0x3FDF), 13, "popcount(0x3FDF)");
        assertEq(GameReviewData.formatDecimal(5.0, false), "5", "formatDecimal 5.0 no force");
        assertEq(GameReviewData.formatDecimal(5.0, true), "5.0", "formatDecimal 5.0 forced");
        assertEq(GameReviewData.formatDecimal(4.67, false), "4.7", "formatDecimal rounding");

        // 4 full seconds + 250ms trailing partial second: buckets [2, 8, 4, 6]
        var fAps = new GameReviewFold();
        fAps.slotFor(1); fAps.slotFor(2);
        fAps.recordTick(1000, 3, 0, 0);
        fAps.recordInputPresses(1100, 1, 2); // sec 0 -> 2
        fAps.recordInputPresses(2100, 1, 5);
        fAps.recordInputPresses(2500, 1, 3); // sec 1 -> 8
        fAps.recordInputPresses(3200, 1, 4); // sec 2 -> 4
        fAps.recordInputPresses(4400, 1, 6); // sec 3 -> 6
        fAps.recordInputPresses(5100, 1, 99); // bogus rollback press
        fAps.rollback(5050);
        fAps.recordInputPresses(5150, 1, 1); // trailing partial second (4250ms total -> 4 full secs)
        fAps.recordTick(5250, 3, 0, 0);
        var mAps = fAps.build("STOCK", "Brawlhaven", false, roster, 1000);
        var pAps = mAps.players[0];
        assertEq(pAps.apsPeak, 8, "APS even peak");
        assertEq(pAps.apsLowest, 2, "APS even lowest (partial second excluded)");
        assertEq(pAps.apsAvg, 5.0, "APS even average");
        assertEq(pAps.apsMedian, 5.0, "APS even median (4+6)/2");

        // Odd-length match (3 full seconds): buckets [1, 9, 4]
        var fOdd = new GameReviewFold();
        fOdd.slotFor(1); fOdd.slotFor(2);
        fOdd.recordTick(1000, 3, 0, 0);
        fOdd.recordInputPresses(1100, 1, 1); // sec 0 -> 1
        fOdd.recordInputPresses(2200, 1, 9); // sec 1 -> 9
        fOdd.recordInputPresses(3300, 1, 4); // sec 2 -> 4
        fOdd.recordTick(4000, 3, 0, 0);
        var mOdd = fOdd.build("STOCK", "Brawlhaven", false, roster, 1000);
        assertEq(mOdd.players[0].apsPeak, 9, "APS odd peak");
        assertEq(mOdd.players[0].apsLowest, 1, "APS odd lowest");
        assertEq(mOdd.players[0].apsAvg, 4.7, "APS odd avg 14/3 = 4.7");
        assertEq(mOdd.players[0].apsMedian, 4.0, "APS odd median = 4");

        // 6. JSON round-trip & GameReviewStore persistence
        GameReviewStore.dirOverride = __JSON_DIR__;
        GameReviewStore.clearCache();
        var replayName = "[2026-12-06] Scarlet vs Ember (1).replay";
        assertEq(GameReviewStore.has(replayName), false, "no sidecar yet");
        var saved = GameReviewStore.save(replayName, mAps);
        assertEq(saved, true, "sidecar saved");
        GameReviewStore.clearCache();
        assertEq(GameReviewStore.has(replayName), true, "sidecar exists after cache clear");
        var loaded = GameReviewStore.load(replayName);
        assertEq(loaded != null, true, "loaded non-null");
        assertEq(loaded.players[0].apsPeak, 8, "loaded p1 apsPeak");
        assertEq(loaded.players[0].apsAvg, 5.0, "loaded p1 apsAvg");
        assertEq(loaded.players[0].apsMedian, 5.0, "loaded p1 apsMedian");
        assertEq(loaded.players[0].apsLowest, 2, "loaded p1 apsLowest");
        m.players[0].apiElo = 2150;
        m.players[0].apiPeakElo = 2210;
        m.players[0].apiTier = "VALHALLAN";
        var saved1 = GameReviewStore.save(replayName, m);
        assertEq(saved1, true, "sidecar overwritten");
        GameReviewStore.clearCache();
        loaded = GameReviewStore.load(replayName);
        assertEq(loaded.players[0].apiElo, 2150, "loaded p1 apiElo");
        assertEq(loaded.players[0].apiPeakElo, 2210, "loaded p1 apiPeakElo");
        assertEq(loaded.players[0].apiTier, "VALHALLAN", "loaded p1 apiTier");
        assertEq(loaded.players[1].apiElo, 0, "loaded p2 unset apiElo defaults 0");
        assertEq(loaded.players[1].apiTier, "", "loaded p2 unset apiTier defaults empty");
        assertEq(loaded.players[0].damageDealt, 58, "loaded p1 damageDealt");
        assertEq(loaded.players[0].bestStringHits, 3, "loaded p1 bestStringHits");
        assertEq(loaded.players[0].dodgeGrid[3], 1, "loaded p1 dodgeGrid");
        assertEq(loaded.players[1].damageCurve.length, m.players[1].damageCurve.length, "loaded curve length");
        var loadedKo:GameReviewDamagePoint = null;
        for (pt in loaded.players[1].damageCurve) if (pt.isKO) loadedKo = pt;
        assertEq(loadedKo.killerEnt, 1, "loaded KO point killer");
        assertEq(loadedKo.attack, "Hammer Down Heavy", "loaded KO point attack");
        var plain = new GameReviewDamagePoint(5, 10, false);
        assertEq(plain.killerEnt, -1, "non-KO point has unknown killer");

        // 7. v3 event serialization + v1/v2 backward-compatibility + <200 KB 1v1 size
        assertEq(loaded.version, GameReviewMatch.VERSION, "v3 sidecar version");
        assertEq(loaded.events.length > 0, true, "v3 sidecar preserves events");
        var hasInputEv = false;
        for (ev in loaded.events) if (ev.kind == GameReviewData.EV_INPUT) hasInputEv = true;
        assertEq(hasInputEv, false, "EV_INPUT excluded from v3 events");

        var v1Json = '{"version":1,"mode":"STOCK","mapName":"Brawlhaven","durationMs":60000,"isTeams":false,"savedAt":0,"replayFile":"old.replay","players":[{"entId":1,"userId":101,"name":"Scarlet","team":1,"isLocal":true,"damageCurve":[{"t":0,"d":0,"k":false},{"t":30000,"d":120,"k":true,"ke":2,"a":"Bow Dlight"}],"attacks":[]},{"entId":2,"userId":202,"name":"Ember","team":2,"isLocal":false,"damageCurve":[{"t":0,"d":0,"k":false},{"t":60000,"d":0,"k":false}],"attacks":[]}]}';
        var v1Loaded = GameReviewData.fromJson(v1Json);
        assertEq(v1Loaded != null, true, "v1 sidecar parses");
        assertEq(v1Loaded.version, 1, "v1 version preserved");
        assertEq(v1Loaded.events.length, 0, "v1 events empty");
        var v1Moments = GameReviewMoments.fromMatch(v1Loaded);
        assertEq(v1Moments.length, 1, "v1 fallback extracts KO moment");
        assertEq(v1Moments[0].type, GameReviewMoments.MOMENT_KO, "v1 fallback moment type");

        var bigFold = new GameReviewFold();
        bigFold.slotFor(1); bigFold.slotFor(2);
        for (i in 0...200) {
            var t = 1000 + i * 850;
            bigFold.recordHit(t, 1, 2, 12.0, false, "SwordSlight", "Sword Side Light", "Sword", i, false);
            bigFold.recordDodge(t + 100, 2, 4, true);
            bigFold.recordDash(t + 200, 1);
            bigFold.recordJump(t + 300, 2);
            bigFold.recordPowerUse(t + 400, 1, "SwordSlight", "Sword Side Light", "Sword", i);
        }
        bigFold.recordKill(180000, 2, 1);
        var bigMatch = bigFold.build("STOCK", "Brawlhaven", false, roster, 1000);
        var bigJson = GameReviewData.toJson(bigMatch);
        assertEq(bigJson.length < 200000, true, "typical 1v1 v2 sidecar < 200 KB");

        // 8. Pure key-moment detection on synthetic timeline
        var synthEvents:Array<GameReviewEvent> = [
            // 3-hit true combo (56 dmg) + damage swing >= 50 in < 5s
            {kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 18.0, seq: 1, isThrow: false, atkKey: "A", atkName: "Sword Dlight", weaponKey: "Sword"},
            {kind: GameReviewData.EV_HIT, tick: 2300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: true, damage: 18.0, seq: 2, isThrow: false, atkKey: "B", atkName: "Sword Sair", weaponKey: "Sword"},
            {kind: GameReviewData.EV_HIT, tick: 2600, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: true, damage: 20.0, seq: 3, isThrow: false, atkKey: "C", atkName: "Sword Recovery", weaponKey: "Sword"},
            // Low-damage KO at 56 dmg
            {kind: GameReviewData.EV_KILL, tick: 4000, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: ""},
            // Missed KO: ent 2 reaches 160 dmg at 10000 and is only KO'd at 25000 (survived 15s >= 10s)
            {kind: GameReviewData.EV_HIT, tick: 10000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 160.0, seq: 4, isThrow: false, atkKey: "D", atkName: "Sword Nlight", weaponKey: "Sword"},
            {kind: GameReviewData.EV_KILL, tick: 25000, entA: 2, entB: 1, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: ""}
        ];
        var moments = GameReviewMoments.detect(synthEvents, m.players, 30000);
        var hasLowKo = false;
        var hasKo = false;
        var hasCombo = false;
        var hasSwing = false;
        var hasMissed = false;
        var prevTick = -1;
        for (mo in moments) {
            assertEq(mo.tick >= prevTick, true, "moments sorted by tick");
            prevTick = mo.tick;
            assertEq(mo.explanation != "", true, "moment has explanation");
            assertEq(mo.players.length > 0, true, "moment has players");
            if (mo.type == GameReviewMoments.MOMENT_LOW_DMG_KO) hasLowKo = true;
            if (mo.type == GameReviewMoments.MOMENT_KO) hasKo = true;
            if (mo.type == GameReviewMoments.MOMENT_LONGEST_COMBO) hasCombo = true;
            if (mo.type == GameReviewMoments.MOMENT_DAMAGE_SWING) hasSwing = true;
            if (mo.type == GameReviewMoments.MOMENT_MISSED_KO) hasMissed = true;
        }
        assertEq(hasLowKo, true, "detected low-dmg KO");
        assertEq(hasKo, true, "detected normal KO");
        assertEq(hasCombo, true, "detected longest combo");
        assertEq(hasSwing, true, "detected damage swing");
        assertEq(hasMissed, true, "detected missed KO");

        // 9. Chess.com-style GameReviewAnalyzer (ratings, Opening, 2v2 blackhole, accuracy & Elo)
        var am = new GameReviewMatch();
        am.isTeams = false;
        am.durationMs = 45000;
        var p1 = new GameReviewPlayer(); p1.entId = 1; p1.name = "Alpha"; p1.team = 1; p1.kos = 2;
        var p2 = new GameReviewPlayer(); p2.entId = 2; p2.name = "Beta"; p2.team = 2; p2.selfKos = 1;
        am.players = [p1, p2];
        am.events = [
            // Alpha neutral win -> EXCELLENT (Opening)
            {kind: GameReviewData.EV_HIT, tick: 4000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 26.0, seq: 1, isThrow: false, atkKey: "S1", atkName: "Sword Side Light", weaponKey: "Sword"},
            // Airborne wasted dodge by Beta (no threat, outside pressure window) -> INACCURACY
            {kind: GameReviewData.EV_DODGE, tick: 5600, entA: 2, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: false, offStage: false},
            // Beta dodge read by Alpha -> BRILLIANT
            {kind: GameReviewData.EV_DODGE, tick: 7000, entA: 2, entB: 0, dirMask: 4, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false},
            {kind: GameReviewData.EV_HIT, tick: 7350, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 24.0, seq: 2, isThrow: false, atkKey: "S2", atkName: "Sword Neutral Air", weaponKey: "Sword"},
            // Beta useless weapon throw followed by getting punished while unarmed -> BLUNDER
            {kind: GameReviewData.EV_POWER_USE, tick: 12000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 1, isThrow: true, atkKey: "T1", atkName: "Throw", weaponKey: "Bow", threat: false, offStage: false, hitLanded: false},
            {kind: GameReviewData.EV_HIT, tick: 12600, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 15.0, seq: 5, isThrow: false, atkKey: "S5", atkName: "Sword Down Air", weaponKey: "Sword"},
            // Beta fights the air (3 consecutive whiffs) -> whiff_burst INACCURACY
            {kind: GameReviewData.EV_POWER_USE, tick: 14000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 2, isThrow: false, atkKey: "B2", atkName: "Bow Side Light", weaponKey: "Bow", hitLanded: false},
            {kind: GameReviewData.EV_POWER_USE, tick: 14600, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 3, isThrow: false, atkKey: "B3", atkName: "Bow Neutral Light", weaponKey: "Bow", hitLanded: false},
            {kind: GameReviewData.EV_POWER_USE, tick: 15200, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 4, isThrow: false, atkKey: "B4", atkName: "Bow Down Light", weaponKey: "Bow", hitLanded: false},
            // Alpha Gravity Cancel (dodge at 16000 -> nsig at 16040 -> hits Beta whose dodge was burned at 14200? Put dodge at 14800)
            {kind: GameReviewData.EV_DODGE, tick: 14800, entA: 2, entB: 0, dirMask: 8, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true},
            {kind: GameReviewData.EV_DODGE, tick: 16000, entA: 1, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true},
            {kind: GameReviewData.EV_POWER_USE, tick: 16040, entA: 1, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 6, isThrow: false, atkKey: "S6", atkName: "Sword Neutral Heavy", weaponKey: "Sword", hitLanded: true},
            {kind: GameReviewData.EV_HIT, tick: 16200, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 26.0, seq: 6, isThrow: false, atkKey: "S6", atkName: "Sword Neutral Heavy", weaponKey: "Sword"},
            // Alpha whiffs in threat range, Beta gets sub-optimal 10 dmg punish -> GOOD
            {kind: GameReviewData.EV_POWER_USE, tick: 18000, entA: 1, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 3, isThrow: false, atkKey: "S3", atkName: "Sword Down Light", weaponKey: "Sword", threat: true, offStage: false, hitLanded: false},
            {kind: GameReviewData.EV_HIT, tick: 18300, entA: 2, entB: 1, dirMask: 0, airborne: false, wasStunned: false, damage: 10.0, seq: 2, isThrow: false, atkKey: "B1", atkName: "Bow Neutral Light", weaponKey: "Bow"},
            // Alpha KO at 120 dmg -> BEST
            {kind: GameReviewData.EV_HIT, tick: 25000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 80.0, seq: 4, isThrow: false, atkKey: "S4", atkName: "Sword Side Heavy", weaponKey: "Sword"},
            {kind: GameReviewData.EV_KILL, tick: 25500, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: false},
            // Beta SD -> BLUNDER
            {kind: GameReviewData.EV_KILL, tick: 35000, entA: 2, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true}
        ];
        var rep = GameReviewAnalyzer.analyze(am, "Lin Fei");
        assertEq(rep.actions.length >= 6, true, "analyzer rated actions");
        var seenRules = new Map<String, Bool>();
        var anyOpening = false;
        for (a in rep.actions) {
            seenRules.set(a.rule, true);
            if (a.isOpening) anyOpening = true;
            assertEq(a.coachLine != "", true, "action has coachLine");
        }
        assertEq(anyOpening, true, "opening tagged");
        assertEq(seenRules.exists("wasted_dodge"), true, "detected wasted_dodge");
        assertEq(seenRules.exists("dodge_read"), true, "detected dodge_read");
        assertEq(seenRules.exists("useless_throw"), true, "detected useless_throw");
        assertEq(seenRules.exists("whiff_burst"), true, "detected whiff_burst");
        assertEq(seenRules.exists("gc_punish") || seenRules.exists("gc_hit"), true, "detected GC punish/hit");
        assertEq(seenRules.exists("suboptimal_punish"), true, "detected suboptimal_punish");
        assertEq(seenRules.exists("self_destruct"), true, "detected self_destruct");
        var s1 = rep.byEnt.get(1);
        var s2 = rep.byEnt.get(2);
        assertEq(s1.accuracy > s2.accuracy, true, "winner accuracy higher");
        assertEq(s1.estElo > s2.estElo, true, "winner estElo higher");

        // 2v2 Team Combo & Blackhole test
        var tMatch = new GameReviewMatch();
        tMatch.isTeams = true;
        tMatch.durationMs = 20000;
        var t1 = new GameReviewPlayer(); t1.entId = 1; t1.name = "P1"; t1.team = 1;
        var t2 = new GameReviewPlayer(); t2.entId = 2; t2.name = "P2"; t2.team = 1;
        var t3 = new GameReviewPlayer(); t3.entId = 3; t3.name = "Opp"; t3.team = 2;
        tMatch.players = [t1, t2, t3];
        tMatch.events = [
            {kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 3, dirMask: 0, airborne: false, wasStunned: false, damage: 20.0, seq: 1, isThrow: false, atkKey: "A", atkName: "Spear Slight", weaponKey: "Spear"},
            {kind: GameReviewData.EV_HIT, tick: 2400, entA: 2, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 20.0, seq: 1, isThrow: false, atkKey: "B", atkName: "Sword Nlight", weaponKey: "Sword"},
            {kind: GameReviewData.EV_HIT, tick: 2800, entA: 1, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 20.0, seq: 2, isThrow: false, atkKey: "C", atkName: "Spear Dlight", weaponKey: "Spear"},
            {kind: GameReviewData.EV_HIT, tick: 3200, entA: 2, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 25.0, seq: 2, isThrow: false, atkKey: "D", atkName: "Sword Sair", weaponKey: "Sword"}
        ];
        var tRep = GameReviewAnalyzer.analyze(tMatch, "Lin Fei");
        var sawBlackhole = false;
        var bhActors = new Map<Int, Bool>();
        for (a in tRep.actions) {
            if (a.rule == "blackhole") {
                sawBlackhole = true;
                bhActors.set(a.entId, true);
            }
        }
        assertEq(sawBlackhole, true, "2v2 blackhole detected");
        assertEq(bhActors.exists(1) && bhActors.exists(2), true, "2v2 blackhole credits both teammates");

        // 10. Evaluation rule gap coverage: passive missed dodge punish, grounded wasted dodge,
        // predictable_dodge severity escalation, and kill-percent punish context.
        var em = new GameReviewMatch();
        em.isTeams = false;
        em.durationMs = 45000;
        var ep1 = new GameReviewPlayer(); ep1.entId = 1; ep1.name = "Hero"; ep1.team = 1;
        var ep2 = new GameReviewPlayer(); ep2.entId = 2; ep2.name = "Foe"; ep2.team = 2;
        em.players = [ep1, ep2];
        em.events = [
            // Initial contact so grace period ends before our test events
            {kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 15.0, seq: 1, isThrow: false, atkKey: "A1", atkName: "Sword Side Light", weaponKey: "Sword"},
            // Grounded spot-dodge out of threat/pressure -> wasted_dodge
            {kind: GameReviewData.EV_DODGE, tick: 5000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: false, offStage: false},
            // Close spot dodge where Hero fails to swing at all -> unpunished_dodge (R_INACCURACY)
            {kind: GameReviewData.EV_DODGE, tick: 9000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false},
            // Close threat dodge where Hero swings a Heavy and whiffs -> unpunished_dodge (R_MISTAKE)
            {kind: GameReviewData.EV_DODGE, tick: 13000, entA: 2, entB: 0, dirMask: 4, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false},
            {kind: GameReviewData.EV_POWER_USE, tick: 13300, entA: 1, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 2, isThrow: false, atkKey: "A2", atkName: "Sword Down Heavy", weaponKey: "Sword", threat: true, hitLanded: false},
            // On-stage light predictable dodge -> R_INACCURACY
            {kind: GameReviewData.EV_DODGE, tick: 16000, entA: 2, entB: 0, dirMask: 4, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false},
            {kind: GameReviewData.EV_HIT, tick: 16300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 14.0, seq: 3, isThrow: false, atkKey: "A3", atkName: "Sword Neutral Light", weaponKey: "Sword"},
            // Off-stage predictable dodge read that KOs Foe (stock 1) -> R_BLUNDER
            {kind: GameReviewData.EV_DODGE, tick: 19000, entA: 2, entB: 0, dirMask: 2, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: true},
            {kind: GameReviewData.EV_HIT, tick: 19300, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 22.0, seq: 4, isThrow: false, atkKey: "A4", atkName: "Sword Ground Pound", weaponKey: "Sword"},
            {kind: GameReviewData.EV_KILL, tick: 19900, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true},
            // Fresh stock after respawn grace (> 19900 + 3200 = 23100): build Foe to 130 dmg, Hero whiffs? No, Hero hits 130, Foe whiffs -> Hero lands non-killing 22 dmg light -> suboptimal_punish
            {kind: GameReviewData.EV_HIT, tick: 25000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 130.0, seq: 5, isThrow: false, atkKey: "A5", atkName: "Sword Down Light", weaponKey: "Sword"},
            {kind: GameReviewData.EV_POWER_USE, tick: 28000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 6, isThrow: false, atkKey: "B1", atkName: "Bow Side Heavy", weaponKey: "Bow", threat: true, offStage: false, hitLanded: false},
            {kind: GameReviewData.EV_HIT, tick: 28300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 22.0, seq: 6, isThrow: false, atkKey: "A6", atkName: "Sword Side Light", weaponKey: "Sword"},
            // Later, Foe at 152 dmg whiffs again; Hero punishes with 18 dmg Recovery that kills -> optimal_punish (R_BEST)
            {kind: GameReviewData.EV_POWER_USE, tick: 32000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 7, isThrow: false, atkKey: "B2", atkName: "Bow Down Heavy", weaponKey: "Bow", threat: true, offStage: false, hitLanded: false},
            {kind: GameReviewData.EV_HIT, tick: 32300, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 18.0, seq: 7, isThrow: false, atkKey: "A7", atkName: "Sword Recovery", weaponKey: "Sword"},
            {kind: GameReviewData.EV_KILL, tick: 32900, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true}
        ];
        var eRep = GameReviewAnalyzer.analyze(em, "Lin Fei");
        var sawGroundWaste = false;
        var sawPassiveMiss = false;
        var sawWhiffMiss = false;
        var sawLightPred = false;
        var sawFatalOffPred = false;
        var sawKillPctSubopt = false;
        var sawKillOpt = false;
        for (a in eRep.actions) {
            if (a.rule == "wasted_dodge" && a.tick == 5000) sawGroundWaste = true;
            if (a.rule == "unpunished_dodge" && a.tick == 9000 && a.rating == GameReviewAnalyzer.R_INACCURACY) sawPassiveMiss = true;
            if (a.rule == "unpunished_dodge" && a.tick == 13000 && a.rating == GameReviewAnalyzer.R_MISTAKE) sawWhiffMiss = true;
            if (a.rule == "predictable_dodge" && a.tick == 16000 && a.rating == GameReviewAnalyzer.R_INACCURACY) sawLightPred = true;
            if (a.rule == "predictable_dodge" && a.tick == 19000 && a.rating == GameReviewAnalyzer.R_BLUNDER) sawFatalOffPred = true;
            if (a.rule == "suboptimal_punish" && a.tick == 28300 && a.rating == GameReviewAnalyzer.R_GOOD) sawKillPctSubopt = true;
            if (a.rule == "optimal_punish" && a.tick == 32300 && a.rating == GameReviewAnalyzer.R_BEST) sawKillOpt = true;
        }
        assertEq(sawGroundWaste, true, "grounded spot-dodge flagged as wasted_dodge");
        assertEq(sawPassiveMiss, true, "passive missed dodge punish flagged as INACCURACY");
        assertEq(sawWhiffMiss, true, "whiffed missed dodge punish flagged as MISTAKE");
        assertEq(sawLightPred, true, "on-stage light predictable_dodge is INACCURACY");
        assertEq(sawFatalOffPred, true, "off-stage KO predictable_dodge escalates to BLUNDER");
        assertEq(sawKillPctSubopt, true, "non-killing 22 dmg poke at 130% flagged as suboptimal_punish");
        assertEq(sawKillOpt, true, "18 dmg killing recovery whiff punish rated BEST optimal_punish");

        // 11. 2v2 spatial filter: cross-map whiff (> 620px) is not blamed as unpunished_dodge
        var dm = new GameReviewMatch();
        dm.isTeams = true;
        dm.durationMs = 20000;
        var d1 = new GameReviewPlayer(); d1.entId = 1; d1.name = "A"; d1.team = 1;
        var d2 = new GameReviewPlayer(); d2.entId = 2; d2.name = "B"; d2.team = 1;
        var d3 = new GameReviewPlayer(); d3.entId = 3; d3.name = "C"; d3.team = 2;
        var d4 = new GameReviewPlayer(); d4.entId = 4; d4.name = "D"; d4.team = 2;
        dm.players = [d1, d2, d3, d4];
        dm.events = [
            {kind: GameReviewData.EV_HIT, tick: 1000, entA: 1, entB: 3, dirMask: 0, airborne: false, wasStunned: false, damage: 12.0, seq: 1, isThrow: false, atkKey: "A", atkName: "Sword Side Light", weaponKey: "Sword"},
            {kind: GameReviewData.EV_DODGE, tick: 5000, entA: 1, entB: 0, dirMask: 4, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", x: 0, y: 0, threat: true, offStage: false},
            {kind: GameReviewData.EV_POWER_USE, tick: 5200, entA: 4, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 2, isThrow: false, atkKey: "B", atkName: "Hammer Down Heavy", weaponKey: "Hammer", x: 1200, y: 0, threat: true, hitLanded: false}
        ];
        var dRep = GameReviewAnalyzer.analyze(dm, "Lin Fei");
        var sawCrossMap = false;
        for (a in dRep.actions) if (a.rule == "unpunished_dodge" && a.entId == 4) sawCrossMap = true;
        assertEq(sawCrossMap, false, "cross-map >620px whiff not flagged as unpunished_dodge in 2v2");

        // 12. Habit discrimination: diverse dodges + low sig share scores higher Elo than repetitive dodge + sig spam
        var hm = new GameReviewMatch();
        hm.isTeams = false;
        hm.durationMs = 30000;
        var h1 = new GameReviewPlayer(); h1.entId = 1; h1.name = "Mixup"; h1.team = 1; h1.apsAvg = 5.8;
        h1.dodgeGrid = [3, 3, 2, 3, 2, 3, 2, 2, 2]; // 8+ dirs, balanced mix
        var h2 = new GameReviewPlayer(); h2.entId = 2; h2.name = "Habit"; h2.team = 2; h2.apsAvg = 5.8;
        h2.dodgeGrid = [0, 0, 0, 0, 16, 0, 2, 2, 0]; // 3 dirs, 80% single dodge habit
        hm.players = [h1, h2];
        hm.events = [];
        for (k in 0...10) {
            var tk = 2000 + k * 2500;
            hm.events.push({kind: GameReviewData.EV_POWER_USE, tick: tk, entA: 1, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: k, isThrow: false, atkKey: "L", atkName: k == 0 ? "Sword Side Heavy" : "Sword Side Light", weaponKey: "Sword", hitLanded: k < 5});
            hm.events.push({kind: GameReviewData.EV_POWER_USE, tick: tk + 500, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: k, isThrow: false, atkKey: "H", atkName: k < 5 ? "Hammer Down Heavy" : "Hammer Side Light", weaponKey: "Hammer", hitLanded: k < 2});
        }
        var hRep = GameReviewAnalyzer.analyze(hm, "Lin Fei");
        assertEq(hRep.byEnt.get(1).estElo > hRep.byEnt.get(2).estElo + 200, true, "dodge mixup + low sig share scores meaningfully higher Elo");
    }
}
