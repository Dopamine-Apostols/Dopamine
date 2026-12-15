import bh.platform.BotHumanMetrics;
import bh.platform.BotHumaniser;
import bh.platform.GameReviewData;
import bh.platform.Hooks;
import bh.platform.ModSettings;

class TestBotHumaniserMain {
    static function assertEq<T>(actual:T, expected:T, label:String):Void {
        if (actual != expected) {
            throw "ASSERTION FAILED (" + label + "): expected=" + Std.string(expected) + " actual=" + Std.string(actual);
        }
    }

    static function assertTrue(cond:Bool, label:String):Void {
        if (!cond) {
            throw "ASSERTION FAILED (" + label + ")";
        }
    }

    static function assertClose(actual:Float, expected:Float, eps:Float, label:String):Void {
        if (Math.abs(actual - expected) > eps) {
            throw "ASSERTION FAILED (" + label + "): expected=" + expected + " actual=" + actual;
        }
    }

    public static function main():Void {
        ModSettings.reset();
        BotHumaniser.init();

        // 1. Off by default: vanilla behaviour unchanged
        assertEq(BotHumaniser.mode, 0, "default mode is Off");
        assertEq(BotHumaniser.enabled, false, "disabled by default");
        assertEq(BotHumaniser.processInput(1, 10, 0x05), 0x05, "Off passes bits through immediately");

        // 2. Fixed delay buffering
        BotHumaniser.mode = 1;
        assertEq(BotHumaniser.enabled, true, "enabled when mode == 1");
        BotHumaniser.reactionMinFrames = 3;
        BotHumaniser.reactionMaxFrames = 3;
        BotHumaniser.errorRatePct = 0;
        BotHumaniser.reset(42);

        assertEq(BotHumaniser.processInput(1, 0, 0x04), 0, "delayed at frame 0");
        assertEq(BotHumaniser.processInput(1, 1, 0x04), 0, "delayed at frame 1");
        assertEq(BotHumaniser.processInput(1, 2, 0x04), 0, "delayed at frame 2");
        assertEq(BotHumaniser.processInput(1, 3, 0x04), 0x04, "delivered at frame 3");

        // 3. Variable delay does not suffer FIFO head-of-line blocking
        // Frame 0 scheduled far in the future; frame 1 with shorter delay delivers first and is not overwritten later.
        BotHumaniser.reset(7);
        assertEq(BotHumaniser.processInputProfile(9, 0, 0x04, 10, 10, 0), 0, "slow frame 0 queued");
        assertEq(BotHumaniser.processInputProfile(9, 1, 0x08, 2, 2, 0), 0, "fast frame 1 queued");
        assertEq(BotHumaniser.processInputProfile(9, 2, 0x08, 2, 2, 0), 0, "before fast deliver");
        assertEq(BotHumaniser.processInputProfile(9, 3, 0x08, 2, 2, 0), 0x08, "fast frame 1 delivers at frame 3 despite slow frame 0");
        for (f in 4...12) {
            assertEq(BotHumaniser.processInputProfile(9, cast f, 0x08, 2, 2, 0), 0x08, "stale frame 0 does not overwrite at frame " + f);
        }

        // 4. Determinism & rollback rewind
        BotHumaniser.reactionMinFrames = 2;
        BotHumaniser.reactionMaxFrames = 8;
        BotHumaniser.errorRatePct = 25;

        BotHumaniser.reset(12345);
        var runA:Array<UInt> = [];
        for (f in 0...30) {
            runA.push(BotHumaniser.processInput(2, cast f, (f % 3 == 0) ? 0x08 : 0x01));
        }

        BotHumaniser.reset(12345);
        var runB:Array<UInt> = [];
        for (f in 0...30) {
            runB.push(BotHumaniser.processInput(2, cast f, (f % 3 == 0) ? 0x08 : 0x01));
        }
        for (i in 0...30) {
            assertEq(runA[i], runB[i], "deterministic at frame " + i);
        }

        // Simulate P2P rollback back to frame 15 and re-evaluate frames 15..29
        var rolledBack:Array<UInt> = [];
        for (f in 15...30) {
            rolledBack.push(BotHumaniser.processInput(2, cast f, (f % 3 == 0) ? 0x08 : 0x01));
        }
        for (i in 0...15) {
            assertEq(rolledBack[i], runA[15 + i], "rollback deterministic at frame " + (15 + i));
        }

        // 5. Human ranks (101..104) bind to vanilla Brain difficulties (4/5/6/8) and stay active when mode == 0
        BotHumaniser.mode = 0;
        var chosenProf = BotHumaniser.profileFor(0, 104);
        assertEq(chosenProf.minFrames, 3, "Human Chosen minFrames");
        assertEq(chosenProf.maxFrames, 7, "Human Chosen maxFrames");
        assertEq(chosenProf.errorPct, 1, "Human Chosen errorPct");
        var godlikeProf = BotHumaniser.profileFor(5, 0);
        assertEq(godlikeProf.minFrames, 3, "Godlike matches Chosen minFrames");

        var ent10:Dynamic = {mEntID: 10, m18kwNUcbJumped_protected: {mDifficulty: 0}};
        var brain10:Dynamic = {mOwnerEnt: ent10, mDifficulty: 103};
        var mapped = BotHumaniser.bindBrain(brain10, 103);
        assertEq(mapped, 6, "Human (Hard) maps to vanilla Hard (6)");
        ent10.m18kwNUcbJumped_protected.mDifficulty = mapped;
        assertEq(BotHumaniser.rankForEntity(10), 103, "Human rank tracked for ent 10");

        var botInput:Dynamic = {mIsDownState: 0x04, mActionThisFrame: 0x80};
        var playerInput:Dynamic = {mPlayerEnt: ent10, mBotInput: botInput, owner: {mRandomSeed: 777}};
        var out0 = BotHumaniser.filterSample(playerInput, 0, 0x84);
        assertEq(out0, 0, "Human (Hard) delays input even when BotHumaniser.mode == 0");
        assertEq(botInput.mIsDownState, 0x04, "Brain KeyboardInput mIsDownState is not clobbered");

        // Switching back to vanilla difficulty clears Human rank
        var vanillaMapped = BotHumaniser.bindBrain(brain10, 5);
        assertEq(vanillaMapped, 5, "Vanilla Medium stays 5");
        assertEq(BotHumaniser.rankForEntity(10), 0, "Vanilla rank clears human tracking");
        assertEq(BotHumaniser.filterSample(playerInput, 16, 0x08), 0x08, "Vanilla bot passes through when mode == 0");

        // 6. matchStarted resets buffered state & matchEnded clears ranks
        BotHumaniser.mode = 1;
        BotHumaniser.reactionMinFrames = 3;
        BotHumaniser.reactionMaxFrames = 3;
        BotHumaniser.errorRatePct = 0;
        BotHumaniser.processInput(1, 0, 0x04);
        Hooks.matchStarted.fire0();
        assertEq(BotHumaniser.processInput(1, 0, 0x04), 0, "reset clears prior queue");
        BotHumaniser.bindBrain(brain10, 104);
        Hooks.matchEnded.fire1(0);
        assertEq(BotHumaniser.rankForEntity(10), 0, "matchEnded clears entityRanks");

        // 7. BotHumanMetrics on GameReviewFoldBuilder output (ms timestamps, real event kinds, bigrams)
        var fold = new GameReviewFold();
        var roster:Array<GameReviewRosterEntry> = [
            {entId: 1, userId: 0, name: "Human", team: 0, isLocal: true, legendId: 1, legendName: "Bodvar", portrait: "", portraitFile: ""},
            {entId: 2, userId: 0, name: "Bot", team: 0, isLocal: false, legendId: 2, legendName: "Cassidy", portrait: "", portraitFile: ""}
        ];
        fold.recordTick(0, 3, 0, 0);
        fold.recordTick(4000, 3, 0, 0);

        // Opponent (1) whiffs slight at t=500ms; Bot (2) reacts with dodge-left at t=680ms (180ms) and punishes with hit at t=900ms (400ms <= 500ms)
        fold.recordPowerUse(500, 1, "slight", "Side Light", "sword", 1);
        fold.recordDodge(680, 2, 4, false);
        fold.recordPowerUse(850, 2, "nlight", "Neutral Light", "blasters", 1);
        fold.recordHit(900, 2, 1, 14.0, false, "nlight", "Neutral Light", "blasters", 1, false);

        // Opponent (1) whiffs nsig at t=2000ms (unpunished); Bot (2) dodges right at t=2250ms (250ms), then uses slight at t=2600ms
        fold.recordPowerUse(2000, 1, "nsig", "Neutral Sig", "sword", 2);
        fold.recordDodge(2250, 2, 8, false);
        fold.recordPowerUse(2600, 2, "slight", "Side Light", "blasters", 2);

        // Bot actions so far: [D:4, A:nlight, D:8, A:slight] -> 4 distinct symbols -> entropy = 2.0 bits, repeatedPatternRate = 0.0
        var match = fold.build("STOCK", "Twilight Grove", false, roster, 0);
        var metrics = BotHumanMetrics.compute(match);
        assertEq(metrics.length, 2, "metrics for 2 players");

        var botM:Dynamic = metrics[1];
        assertEq(botM.entId, 2, "bot entId");
        assertClose(botM.aps, 1.0, 0.01, "4 actions / 4s = 1.0 APS");
        assertClose(botM.inputEntropy, 2.0, 0.01, "4 distinct actions -> 2.0 bits entropy");
        assertClose(botM.repeatedPatternRate, 0.0, 0.001, "no repeated bigrams");
        assertClose(botM.punishConversionRate, 0.5, 0.01, "1 punish out of 2 whiffs = 0.5");
        assertEq(botM.reactionTime.samples, 2, "2 reaction samples");
        assertEq(botM.reactionTime.minMs, 180, "min reaction 180ms");
        assertEq(botM.reactionTime.maxMs, 250, "max reaction 250ms");
        assertEq(botM.dodgeDistribution.left, 1, "1 left dodge");
        assertEq(botM.dodgeDistribution.right, 1, "1 right dodge");
        assertEq(botM.dodgeDistribution.neutral, 0, "0 neutral dodges");

        // Bigram [A, B, A] must NOT count as a repeated bigram, while [A, B, A, B] MUST count.
        var fold3 = new GameReviewFold();
        fold3.recordTick(0, 3, 0, 0);
        fold3.recordTick(3000, 3, 0, 0);
        fold3.recordPowerUse(200, 2, "nlight", "NLight", "sword", 1);
        fold3.recordPowerUse(600, 2, "slight", "SLight", "sword", 2);
        fold3.recordPowerUse(1000, 2, "nlight", "NLight", "sword", 3);
        var m3 = BotHumanMetrics.compute(fold3.build("STOCK", "", false, roster, 0))[1];
        assertClose(m3.repeatedPatternRate, 0.0, 0.001, "[A, B, A] is not a repeated bigram");

        fold3.recordPowerUse(1400, 2, "slight", "SLight", "sword", 4);
        var m4 = BotHumanMetrics.compute(fold3.build("STOCK", "", false, roster, 0))[1];
        assertClose(m4.repeatedPatternRate, 1.0, 0.001, "[A, B, A, B] has 1 repeated bigram");

        Sys.println("ALL_OK");
    }
}
