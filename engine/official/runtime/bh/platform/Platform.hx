package bh.platform;

class Platform {
    public static final MATCH_RUNNING:UInt = 6;
    static inline var ONLINE_LOADING:UInt = 2;
    static inline var ONLINE_LIVE:UInt = 4;

    public static var matchRunning:Bool = false;

    static var started = false;
    static var mainMenuSeen = false;

    public static function init():Void {
        if (started) return;
        started = true;
        Hooks.gameStateChanging.add(onGameStateChanging);
        safeInit("DummyDrift", DummyDrift.init);
        safeInit("DummyRecovery", DummyRecovery.init);
        safeInit("BotHumaniser", BotHumaniser.init);
        safeInit("TrainingSettings", TrainingSettings.init);
        safeInit("TrainingMenu", TrainingMenu.init);
        safeInit("InputDisplay", InputDisplay.init);
        safeInit("RankedPreview", RankedPreview.init);
        safeInit("CrossoverToggle", CrossoverToggle.init);
        safeInit("ProfileAnalyzer", ProfileAnalyzer.init);
        safeInit("GameReview", GameReview.init);
        safeInit("OnlineTrainingPanel", OnlineTrainingPanel.init);
        safeInit("TrainingSync", bh.platform.net.TrainingSync.init);
        safeInit("BenchDriver", BenchDriver.init);
        port.runtime.DopaminePerf.onPlatformExit = function() {
            if (bh.platform.net.P2PSession.isActive()) bh.platform.net.P2PSession.stop();
        };
        safeInit("DiscordPresenceMod", bh.mods.discordpresence.DiscordPresenceMod.register);
        Hooks.frameStarting.add(onFrameStarting);
        Hooks.frameStarting.add(port.runtime.NcTrainLink.tick);
        Hooks.beforeSimulation.add(bh.platform.net.P2PSession.beforeSimulation);
        Hooks.inputsFlushed.add(bh.platform.net.P2PSession.onInputsFlushed);
        Hooks.trainingRowChange.add(bh.platform.net.TrainingSync.onMenuChange);
    }

    static function safeInit(name:String, fn:Void->Void):Void {
        try fn() catch (e:Dynamic) log(name + ".init: " + Std.string(e));
    }

    public static function runningIn(state:UInt, flags:UInt):Bool {
        return state == MATCH_RUNNING || (state == 3 && (flags & ONLINE_LIVE) != 0);
    }

    public static function live(core:Dynamic):Bool {
        if (core == null) return false;
        var state:UInt = port.runtime.As3.toUInt(core.gameState);
        var flags:UInt = port.runtime.As3.toUInt(core.mGameState);
        return runningIn(state, flags) && !(state == MATCH_RUNNING && (flags & ONLINE_LOADING) != 0);
    }

    static function onFrameStarting():Void {
        if (!mainMenuSeen) {
            var menu:Dynamic = ScreenManager.screenMainMenu;
            if (menu != null && port.runtime.As3.toBool(menu.isActive)) {
                mainMenuSeen = true;
                port.runtime.DopaminePerf.markMainMenuReady();
            }
        }
        var core:Dynamic = ScreenManager.owner;
        var loading = false;
        if (core != null) {
            var state:UInt = port.runtime.As3.toUInt(core.gameState);
            var flags:UInt = port.runtime.As3.toUInt(core.mGameState);
            loading = state == MATCH_RUNNING && (flags & ONLINE_LOADING) != 0;
        }
        port.runtime.DopaminePerf.sessionPaused = loading;
    }

    static function onGameStateChanging(from:UInt, to:UInt):Void {
        var core:Dynamic = ScreenManager.owner;
        var flags:UInt = core != null ? port.runtime.As3.toUInt(core.mGameState) : 0;
        var was = matchRunning;
        matchRunning = runningIn(to, flags);
        port.runtime.DopaminePerf.setInMatch(matchRunning);
        if (matchRunning && !was) Hooks.matchStarted.fire0();
        else if (was && !matchRunning) {
            Hooks.matchEnded.fire1(to);
            if (port.runtime.DopaminePerf.consumeDeferredGc()) {
                openfl.system.System.gc();
            }
        }
    }

    public static function dataPath(name:String):String {
        return haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), name]);
    }

    public static function log(text:String):Void {
        port.runtime.NcLog.say("bh: " + text);
    }
}
