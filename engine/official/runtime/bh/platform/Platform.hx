package bh.platform;

class Platform {
    public static final MATCH_RUNNING:UInt = 6;
    static inline var ONLINE_LOADING:UInt = 2;
    static inline var ONLINE_LIVE:UInt = 4;
    static inline var MENU_OR_LOBBY:UInt = 1 | 8;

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
            bh.platform.GameReviewData.GameReviewStore.flushAsync(1.0);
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
        if ((flags & MENU_OR_LOBBY) != 0) return false;
        return state == MATCH_RUNNING || (state == 3 && (flags & ONLINE_LIVE) != 0);
    }

    public static function live(core:Dynamic):Bool {
        if (core == null) return false;
        var state:UInt = port.runtime.As3.toUInt(core.gameState);
        var flags:UInt = port.runtime.As3.toUInt(core.mGameState);
        return runningIn(state, flags) && !(state == MATCH_RUNNING && (flags & ONLINE_LOADING) != 0);
    }

    public static function onMatchClockStarted(core:Dynamic):Void {
        if (core != null && live(core)) {
            port.runtime.DopaminePerf.setInMatch(true);
            if (!matchRunning) {
                matchRunning = true;
                Hooks.matchStarted.fire0();
            }
        }
    }

    static function syncMatchState(core:Dynamic, toState:UInt):Void {
        var nowLive = live(core);
        var inCombat = nowLive && port.runtime.As3.toUInt(core.mGameStartTime) > 0;
        port.runtime.DopaminePerf.setInMatch(inCombat);
        var was = matchRunning;
        matchRunning = nowLive;
        if (matchRunning && !was) {
            Hooks.matchStarted.fire0();
        } else if (was && !matchRunning) {
            Hooks.matchEnded.fire1(toState);
            if (port.runtime.DopaminePerf.consumeDeferredGc()) {
                openfl.system.System.gc();
            }
        }
    }

    public static function onMatchEnded():Void {
        var core:Dynamic = ScreenManager.owner;
        var toState:UInt = core != null ? port.runtime.As3.toUInt(core.gameState) : 0;
        port.runtime.DopaminePerf.setInMatch(false);
        if (matchRunning) {
            matchRunning = false;
            Hooks.matchEnded.fire1(toState);
            if (port.runtime.DopaminePerf.consumeDeferredGc()) {
                openfl.system.System.gc();
            }
        }
    }

    static function onFrameStarting():Void {
        if (!mainMenuSeen) {
            var menu:Dynamic = ScreenManager.screenMainMenu;
            if (menu != null && port.runtime.As3.toBool(menu.isActive)) {
                mainMenuSeen = true;
                port.runtime.DopaminePerf.markMainMenuReady();
                // Drop uncompressed CPU copies of untouched file-backed PNG/JPG assets before HeapsMain's single post-boot GC.
                flash.display.BitmapData.releaseIdleFileBuffers();
            }
        }
        var core:Dynamic = ScreenManager.owner;
        var loading = false;
        if (core != null) {
            var state:UInt = port.runtime.As3.toUInt(core.gameState);
            var flags:UInt = port.runtime.As3.toUInt(core.mGameState);
            var previewLoading = port.runtime.As3.toUInt(core.mDisplayMatchPreviewTimeStamp) != 0;
            loading = (state == MATCH_RUNNING && (flags & ONLINE_LOADING) != 0) || previewLoading;
            // Continuously reconcile live match state so EndStateCouch / disconnects / timeouts never leave inMatch stuck true.
            syncMatchState(core, state);
        } else if (matchRunning || port.runtime.DopaminePerf.inMatch) {
            onMatchEnded();
        }
        port.runtime.DopaminePerf.sessionPaused = loading;
    }

    static function onGameStateChanging(from:UInt, to:UInt):Void {
        var core:Dynamic = ScreenManager.owner;
        var flags:UInt = core != null ? port.runtime.As3.toUInt(core.mGameState) : 0;
        var nowRunning = runningIn(to, flags) && !(to == MATCH_RUNNING && (flags & ONLINE_LOADING) != 0);
        var inCombat = nowRunning && core != null && port.runtime.As3.toUInt(core.mGameStartTime) > 0;
        port.runtime.DopaminePerf.setInMatch(inCombat);
        var was = matchRunning;
        matchRunning = nowRunning;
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
