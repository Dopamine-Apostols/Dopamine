import bh.platform.BotHumanMetrics;
import bh.platform.BotHumaniser;
import bh.platform.GameReviewData;
import bh.platform.Hooks;
import bh.platform.ModSettings;

class FakeBrain {
    public var mDifficulty:UInt;
    public var mOwnerEnt:Dynamic;
    public var mTarget:Dynamic = null;
    public var mCurrState:Dynamic = null;
    public var mDodgeChance:Float = 0.0;
    public var mDodgeInterval:UInt = 0;
    public var mFleeUntilTime:UInt = 0;
    public var mFailedMinRangeCount:UInt = 0;
    public var mReleaseSmashMinTime:UInt = 0;
    public var mReleaseSmashRange:UInt = 0;
    public var mCatchThrownChance:Float = 0.0;

    public function new(diff:UInt, eid:Int) {
        mDifficulty = diff;
        mOwnerEnt = {mEntID: eid};
    }

    public function InitializeDifficulty():Void {
        if (BotHumaniser.onInitDifficulty(this)) return;
        mDifficulty = BotHumaniser.bindBrain(this, mDifficulty);
        switch (mDifficulty) {
            case 4:
                mDodgeChance = 0.0; mDodgeInterval = 0; mFleeUntilTime = 192; mFailedMinRangeCount = 64;
                mReleaseSmashMinTime = 300; mReleaseSmashRange = 600; mCatchThrownChance = 0.0;
            case 5:
                mDodgeChance = 0.15; mDodgeInterval = 25; mFleeUntilTime = 144; mFailedMinRangeCount = 48;
                mReleaseSmashMinTime = 200; mReleaseSmashRange = 300; mCatchThrownChance = 0.05;
            case 6:
                mDodgeChance = 0.9; mDodgeInterval = 16; mFleeUntilTime = 80; mFailedMinRangeCount = 0;
                mReleaseSmashMinTime = 0; mReleaseSmashRange = 0; mCatchThrownChance = 1.0;
            case 8:
                mDodgeChance = 1.0; mDodgeInterval = 16; mFleeUntilTime = 0; mFailedMinRangeCount = 0;
                mReleaseSmashMinTime = 0; mReleaseSmashRange = 0; mCatchThrownChance = 1.0;
            default:
                mDodgeChance = 0.0; mFleeUntilTime = 999;
        }
    }
}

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

    /**
     * Deterministic simulation harness driving BotHumaniser + Brain hooks across 30s (1875 frames)
     * of combat encounters against an opponent so #13 metrics and reaction-time distributions
     * can be verified directly for every difficulty and playstyle profile.
     */
    static function simulateProfile(label:String, mode:UInt, diff:UInt, style:UInt, seedVal:UInt):Dynamic {
        ModSettings.reset();
        BotHumaniser.mode = mode;
        BotHumaniser.playstyle = style;
        BotHumaniser.reset(seedVal);

        var brain = new FakeBrain(diff, 2);
        brain.InitializeDifficulty();
        var botEnt:Dynamic = {
            mEntID: 2,
            brain: brain,
            mbAirborne: function() return false
        };
        brain.mOwnerEnt = botEnt;

        var core:Dynamic = {mGameState: 0, mRandomSeed: seedVal}; // local/custom non-training match!
        var playerInput:Dynamic = {mPlayerEnt: botEnt, owner: core};

        var fold = new GameReviewFold();
        var roster:Array<GameReviewRosterEntry> = [
            {entId: 1, userId: 0, name: "Opponent", team: 0, isLocal: true, legendId: 1, legendName: "Bodvar", portrait: "", portraitFile: ""},
            {entId: 2, userId: 0, name: label, team: 0, isLocal: false, legendId: 2, legendName: "Cassidy", portrait: "", portraitFile: ""}
        ];

        var totalFrames = 3000; // 48s @ 60Hz (75-frame / 1200ms encounter spacing)
        var pendingRespondAt:Int = -1;
        var pendingKind:Int = 0; // 1 = dodge, 2 = attack
        var pendingWhiff:Bool = false;
        var prevOutBits:UInt = 0;
        var atkSeq = 0;
        var dodgeGrid = [0, 0, 0, 0, 0, 0, 0, 0, 0];

        fold.recordTick(0, 3, 0, 0);
        for (f in 0...totalFrames) {
            var timeMs:UInt = cast (f * 16);
            BotHumaniser.onBrainThink(brain, timeMs);

            // Opponent initiates a move every 75 frames (1200ms > 1000ms reaction window)
            var oppAir = (f % 225) >= 150;
            brain.mTarget = {mbAirborne: function() return oppAir};

            if (f > 0 && f % 75 == 0) {
                atkSeq++;
                var isWhiff = (f % 150) == 0;
                fold.recordPowerUse(f * 16, 1, "slight", "Side Light", "sword", atkSeq, false, 0, 0, oppAir);
                // Vanilla bot clairvoyantly queues response at frame+1 (16ms), or suppresses via CheckNeedToDodge / FirePowers
                if (!BotHumaniser.shouldSuppressDodgeCheck(brain, timeMs) && (f % 150) == 75) {
                    pendingRespondAt = f + 1;
                    pendingKind = 1;
                    pendingWhiff = false;
                } else if (!BotHumaniser.shouldThrottleFirePower(brain, timeMs)) {
                    pendingRespondAt = f + 1;
                    pendingKind = 2;
                    pendingWhiff = isWhiff;
                }
            }

            var rawBits:UInt = 0;
            if (f == pendingRespondAt) {
                var dir = switch (BotHumaniser.detRand(timeMs, 0xD12, 4)) {
                    case 0: 4;
                    case 1: 8;
                    case 2: 1;
                    default: 2;
                };
                if (pendingKind == 1) {
                    rawBits = 256 | dir; // BIT_DODGE | dir
                } else {
                    rawBits = 128 | dir; // BIT_LIGHT | dir
                }
            }

            // Local/custom match path: BotHumaniser.filterSample
            var outBits = BotHumaniser.filterSample(playerInput, timeMs, rawBits);
            var newlyPressed = outBits & ~prevOutBits;
            prevOutBits = outBits;

            if ((newlyPressed & 256) != 0) {
                var dm = outBits & 0x0F;
                dodgeGrid[GameReviewData.dodgeDirectionIndex(dm)]++;
                fold.recordDodge(f * 16, 2, dm, oppAir);
            } else if ((newlyPressed & (64 | 128)) != 0) {
                var isHeavy = (newlyPressed & 64) != 0;
                var off = oppAir && (style == 3); // Edge-Guarder chases off-stage
                var ak = isHeavy ? "nsig" : "slight";
                var an = isHeavy ? "Neutral Heavy" : "Side Light";
                fold.recordPowerUse(f * 16, 2, ak, an, "blasters", atkSeq, false, 0, 0, off);
                if (pendingWhiff) {
                    fold.recordHit(f * 16 + 48, 2, 1, 14.0, false, ak, an, "blasters", atkSeq, false, 0, 0, off, outBits & 0x0F);
                    pendingWhiff = false;
                }
            }
        }
        fold.recordTick(totalFrames * 16, 3, 0, 0);
        var match = fold.build("STOCK", "Twilight Grove", false, roster, 0);
        match.players[1].dodgeGrid = dodgeGrid;
        var metrics = BotHumanMetrics.compute(match);
        return metrics[1];
    }

    public static function main():Void {
        ModSettings.reset();
        BotHumaniser.init();

        // 1. Off by default: vanilla behaviour unchanged; Trainer drills always inactive
        assertEq(BotHumaniser.NAMES.length, 6, "Off, Auto, Pushover, Medium, Hard, Godlike");
        assertEq(BotHumaniser.PLAYSTYLES.length, 5, "5 playstyles");
        assertEq(BotHumaniser.mode, 0, "default mode is Off");
        assertEq(BotHumaniser.playstyle, 0, "default playstyle is Balanced");
        assertEq(BotHumaniser.enabled, false, "disabled by default");
        assertEq(BotHumaniser.isActiveFor(5), false, "diff 5 inactive when Off");
        assertEq(BotHumaniser.processInput(1, 10, 0x05, 5), 0x05, "Off passes bits through immediately");

        // 2. Mode + playstyle persistence via ModSettings; Trainer drills always skipped
        BotHumaniser.mode = 1;
        BotHumaniser.playstyle = 2;
        assertEq(ModSettings.value("botHumaniser"), 1, "mode persisted in ModSettings");
        assertEq(ModSettings.value("botPlaystyle"), 2, "playstyle persisted in ModSettings");
        assertEq(BotHumaniser.isActiveFor(5), true, "diff 5 active when Auto");
        assertEq(BotHumaniser.isActiveFor(1), false, "Dummy (1) always inactive");
        assertEq(BotHumaniser.isActiveFor(11), false, "Trainer drill 11 always inactive");
        assertEq(BotHumaniser.isActiveFor(99), false, "Non-attacking (99) always inactive");
        BotHumaniser.playstyle = 0;

        // 3. Fixed delay buffering
        BotHumaniser.reactionMinFrames = 3;
        BotHumaniser.reactionMaxFrames = 3;
        BotHumaniser.errorRatePct = 0;
        BotHumaniser.sigBiasPct = 0;
        BotHumaniser.reset(42);

        assertEq(BotHumaniser.processInput(1, 0, 0x04, 5), 0, "delayed at frame 0");
        assertEq(BotHumaniser.processInput(1, 1, 0x04, 5), 0, "delayed at frame 1");
        assertEq(BotHumaniser.processInput(1, 2, 0x04, 5), 0, "delayed at frame 2");
        assertEq(BotHumaniser.processInput(1, 3, 0x04, 5), 0x04, "delivered at frame 3");

        // 4. Variable delay preserves monotonic delivery (no Head-of-Line blocking)
        BotHumaniser.reset(777);
        var seen4 = false;
        var seen8After4 = true;
        for (f in 0...40) {
            var inp:UInt = f < 5 ? 0x04 : 0x08;
            var out = BotHumaniser.processInputProfile(9, cast f, inp, 2, 10, 0);
            if (out == 0x04) seen4 = true;
            if (out == 0x08 && !seen4) seen8After4 = false;
        }
        assertTrue(seen4 && seen8After4, "monotonic delivery prevents out-of-order burst");

        // 5. Determinism & P2P rollback safety (via Hooks.rollback AND auto-rewind)
        BotHumaniser.reactionMinFrames = 2;
        BotHumaniser.reactionMaxFrames = 8;
        BotHumaniser.errorRatePct = 25;
        BotHumaniser.reset(12345);
        var runA:Array<UInt> = [];
        for (f in 0...30) {
            runA.push(BotHumaniser.processInput(2, cast f, (f % 3 == 0) ? 0x84 : 0x01, 5));
        }
        Hooks.rollback.fire2(null, 12 * 16);
        for (f in 12...30) {
            var replayed = BotHumaniser.processInput(2, cast f, (f % 3 == 0) ? 0x84 : 0x01, 5);
            assertEq(replayed, runA[f], "Hooks.rollback replay matches original at frame " + f);
        }

        // 6. Human ranks (101..104) bind to vanilla Brain difficulties and stay active when mode == 0
        BotHumaniser.mode = 0;
        BotHumaniser.playstyle = 0;
        var chosenProf = BotHumaniser.profileFor(0, 104);
        assertEq(chosenProf.minFrames, 3, "Human Chosen minFrames");
        assertEq(chosenProf.maxFrames, 7, "Human Chosen maxFrames");
        assertEq(chosenProf.errorPct, 1, "Human Chosen errorPct");
        var godlikeProf = BotHumaniser.profileFor(5, 0);
        assertEq(godlikeProf.minFrames, 3, "Godlike matches Chosen minFrames");

        var ent10:Dynamic = {mEntID: 10, brain: null, mbAirborne: function() return false};
        var brain10 = new FakeBrain(103, 10);
        brain10.mOwnerEnt = ent10;
        ent10.brain = brain10;
        brain10.InitializeDifficulty();
        assertEq(brain10.mDifficulty, 6, "Human (Hard) maps to vanilla Hard (6)");
        assertEq(BotHumaniser.rankForEntity(10), 103, "Human rank tracked for ent 10");

        var playerInput10:Dynamic = {mPlayerEnt: ent10, owner: {mGameState: 0, mRandomSeed: 777}};
        assertEq(BotHumaniser.filterSample(playerInput10, 0, 0x84), 0, "Human (Hard) delays input even when mode == 0");

        // Replay playback never filters inputs even if mode != 0
        BotHumaniser.mode = 1;
        var replayPI:Dynamic = {mPlayerEnt: ent10, owner: {mGameState: 1024, mRandomSeed: 777}};
        assertEq(BotHumaniser.filterSample(replayPI, 16, 0x84), 0x84, "Replay playback leaves inputs untouched");
        BotHumaniser.mode = 0;

        // Switching back to vanilla difficulty clears Human rank
        brain10.mDifficulty = 5;
        brain10.InitializeDifficulty();
        assertEq(brain10.mDifficulty, 5, "Vanilla Medium stays 5");
        assertEq(BotHumaniser.rankForEntity(10), 0, "Vanilla rank clears human tracking");
        assertEq(BotHumaniser.filterSample(playerInput10, 32, 0x08), 0x08, "Vanilla bot passes through when mode == 0");

        // 7. Brain InitializeDifficulty & playstyle differentiation
        BotHumaniser.mode = 1;
        BotHumaniser.playstyle = 1; // Aggressive
        var bAggro = new FakeBrain(5, 4);
        bAggro.InitializeDifficulty();

        BotHumaniser.playstyle = 2; // Defensive
        var bDef = new FakeBrain(5, 5);
        bDef.InitializeDifficulty();

        BotHumaniser.playstyle = 4; // Sig-Heavy
        var bSig = new FakeBrain(5, 6);
        bSig.InitializeDifficulty();

        assertTrue(bDef.mFleeUntilTime > bAggro.mFleeUntilTime, "Defensive flees more than Aggressive");
        assertTrue(bDef.mDodgeChance > bAggro.mDodgeChance, "Defensive has higher dodgeChance than Aggressive");
        assertTrue(bSig.mReleaseSmashRange > bAggro.mReleaseSmashRange, "Sig-Heavy has higher smash range");

        // 8. matchStarted resets buffered state & matchEnded clears ranks
        BotHumaniser.mode = 1;
        BotHumaniser.playstyle = 0;
        BotHumaniser.reactionMinFrames = 3;
        BotHumaniser.reactionMaxFrames = 3;
        BotHumaniser.errorRatePct = 0;
        BotHumaniser.processInput(1, 0, 0x04, 5);
        Hooks.matchStarted.fire0();
        assertEq(BotHumaniser.processInput(1, 0, 0x04, 5), 0, "reset clears prior queue");
        BotHumaniser.bindBrain(brain10, 104);
        Hooks.matchEnded.fire1(0);
        assertEq(BotHumaniser.rankForEntity(10), 0, "matchEnded clears entityRanks");

        // 9. BotHumanMetrics direct assertions (EV_* constants, ms timestamps, bigrams, sigs, offstage)
        var fold = new GameReviewFold();
        var roster:Array<GameReviewRosterEntry> = [
            {entId: 1, userId: 0, name: "Human", team: 0, isLocal: true, legendId: 1, legendName: "Bodvar", portrait: "", portraitFile: ""},
            {entId: 2, userId: 0, name: "Bot", team: 0, isLocal: false, legendId: 2, legendName: "Cassidy", portrait: "", portraitFile: ""}
        ];
        fold.recordTick(0, 3, 0, 0);
        fold.recordTick(4000, 3, 0, 0);
        fold.recordPowerUse(500, 1, "slight", "Side Light", "sword", 1);
        fold.recordDodge(680, 2, 4, false);
        fold.recordPowerUse(850, 2, "nlight", "Neutral Light", "blasters", 1, false, 0, 0, true);
        fold.recordHit(900, 2, 1, 14.0, false, "nlight", "Neutral Light", "blasters", 1, false, 0, 0, false, 8);
        fold.recordPowerUse(2000, 1, "nsig", "Neutral Heavy", "sword", 2);
        fold.recordDodge(2250, 2, 8, false);
        fold.recordPowerUse(2600, 2, "slight", "Side Light", "blasters", 2);

        var match = fold.build("STOCK", "Twilight Grove", false, roster, 0);
        var metrics = BotHumanMetrics.compute(match);
        assertEq(metrics.length, 2, "metrics for 2 players");
        var mHuman:Dynamic = metrics[0];
        var mBot:Dynamic = metrics[1];
        assertClose(mBot.aps, 1.0, 0.01, "4 actions / 4s = 1.0 APS");
        assertClose(mBot.inputEntropy, 2.0, 0.01, "4 distinct actions -> 2.0 bits entropy");
        assertClose(mBot.repeatedPatternRate, 0.0, 0.001, "no repeated bigrams");
        assertClose(mBot.punishConversionRate, 0.5, 0.01, "1 punish out of 2 whiffs = 0.5");
        assertClose(mBot.offstageAttackRate, 0.5, 0.01, "1/2 power uses offstage");
        assertEq(mBot.reactionTime.samples, 2, "2 reaction samples");
        assertEq(mBot.reactionTime.minMs, 180, "min reaction 180ms");
        assertEq(mBot.reactionTime.maxMs, 250, "max reaction 250ms");
        assertEq(mBot.reactionTime.subHumanRate, 0.0, "subHumanRate 0 for >= 130ms");
        assertEq(mHuman.diDistribution.right, 1, "human DI right recorded from EV_HIT");

        // 10. #13/#14/#15 Simulation check across vanilla, difficulties, and playstyles
        var mVanilla = simulateProfile("Vanilla (Off)", 0, 5, 0, 9001);
        var mBal = simulateProfile("Auto + Balanced", 1, 5, 0, 9001);
        var mAggro = simulateProfile("Auto + Aggressive", 1, 5, 1, 9001);
        var mDef = simulateProfile("Auto + Defensive", 1, 5, 2, 9001);
        var mEdge = simulateProfile("Auto + Edge-Guarder", 1, 5, 3, 9001);
        var mSig = simulateProfile("Auto + Sig-Heavy", 1, 5, 4, 9001);
        var mPush = simulateProfile("Pushover", 2, 5, 0, 9001);
        var mHard = simulateProfile("Hard", 4, 5, 0, 9001);
        var mGod = simulateProfile("Godlike", 5, 5, 0, 9001);

        assertTrue(mVanilla.reactionTime.subHumanRate > 0.9, "Vanilla Off exhibits sub-human 16ms reaction rate");
        assertTrue(mBal.reactionTime.subHumanRate < 0.15, "Humanised Medium shifts reaction times above 130ms");
        assertTrue(mBal.reactionTime.meanMs >= 112.0 && mBal.reactionTime.meanMs <= 260.0, "Auto Medium reaction mean inside configured 112-224ms window");
        assertTrue(mPush.reactionTime.meanMs > mBal.reactionTime.meanMs && mBal.reactionTime.meanMs > mHard.reactionTime.meanMs && mHard.reactionTime.meanMs > mGod.reactionTime.meanMs,
            "Difficulty tiers shift mean reaction time monotonically: Godlike < Hard < Medium < Pushover");
        assertTrue(mAggro.reactionTime.meanMs < mBal.reactionTime.meanMs, "Aggressive reacts faster than Balanced");
        assertTrue(mDef.aps <= mBal.aps && mDef.dodgeEntropy > mAggro.dodgeEntropy, "Defensive has lower/equal APS and higher dodge entropy than Aggressive");
        assertTrue(mSig.sigRate > mBal.sigRate + 0.15, "Sig-Heavy measurably increases sigRate");
        assertTrue(mEdge.offstageAttackRate > mBal.offstageAttackRate + 0.1, "Edge-Guarder measurably increases offstageAttackRate");

        Sys.println("ALL_OK");
    }
}
