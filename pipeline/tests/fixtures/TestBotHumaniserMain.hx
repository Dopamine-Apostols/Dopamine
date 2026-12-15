import bh.platform.BotHumaniser;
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

    public static function main():Void {
        ModSettings.reset();
        BotHumaniser.init();

        // 1. Off by default: vanilla behaviour unchanged
        assertEq(BotHumaniser.mode, 0, "default mode is Off");
        assertEq(BotHumaniser.enabled, false, "disabled by default");
        assertEq(BotHumaniser.processInput(1, 10, 0x05), 0x05, "Off passes bits through immediately");

        // 2. On mode: deterministic delay & execution error
        BotHumaniser.mode = 1;
        assertEq(BotHumaniser.enabled, true, "enabled when mode == 1");
        BotHumaniser.reactionMinFrames = 3;
        BotHumaniser.reactionMaxFrames = 3;
        BotHumaniser.errorRatePct = 0;
        BotHumaniser.reset(42);

        // Frame 0: input 0x04 scheduled for frame 3 -> returns 0 now
        assertEq(BotHumaniser.processInput(1, 0, 0x04), 0, "delayed at frame 0");
        assertEq(BotHumaniser.processInput(1, 1, 0x04), 0, "delayed at frame 1");
        assertEq(BotHumaniser.processInput(1, 2, 0x04), 0, "delayed at frame 2");
        assertEq(BotHumaniser.processInput(1, 3, 0x04), 0x04, "delivered at frame 3");

        // 3. Determinism: same seed produces identical sequence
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

        // 4. matchStarted resets buffered state
        Hooks.matchStarted.fire0();
        assertEq(BotHumaniser.processInput(1, 0, 0x04), 0, "reset clears prior queue");

        Sys.println("ALL_OK");
    }
}
