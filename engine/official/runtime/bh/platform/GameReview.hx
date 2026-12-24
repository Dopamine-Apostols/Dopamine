package bh.platform;

import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import flash.text.TextField;

/**
 * Controller for the Game Review feature:
 * - Shows a floating "GAME REVIEW" button (G key) on ScreenScoreboard and SubScreenReplays.
 * - Opens the full-modal GameReviewPanel from either the post-game match or a replay sidecar.
 * - Isolates keyboard & controller inputs while the modal is open.
 * Uses only stable/aliased identifiers.
 */
class GameReview {
    static inline var LOG_W:Float = 1280.0;
    static inline var LOG_H:Float = 720.0;


    static var stage:Null<Stage> = null;
    static var panel:GameReviewPanel = new GameReviewPanel();

    static var btnLayer:Null<Sprite> = null;
    static var scoreboardScreen:Dynamic = null;
    static var replaysScreen:Dynamic = null;
    static var selectedReplayName:Null<String> = null;
    static var selectedReplayPath:Null<String> = null;
    static var activeMatch:Null<GameReviewMatch> = null;
    static var btnContext:Int = 0; // 0 = none, 1 = scoreboard, 2 = replays
    static var btnEnabled:Bool = false;
    static var modalSource:Int = 0;

    static var lastBtnW:Int = 0;
    static var lastBtnH:Int = 0;

    public static function init():Void {
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.matchStarted.add(onNewMatch);
        #if !eval
        Hooks.matchEnded.add(function(_:UInt):Void GameReviewRecorder.onMatchEnded());
        #end
        Hooks.frameStarting.add(onFrame);
        Hooks.keyDown.add(onKeyDown);
        Hooks.uiInput.add(onUiInput);
    }

    public static function onNewMatch():Void {
        GameReviewRecorder.onMatchStart();
        activeMatch = null;
        onScoreboardCleared();
        close();
        #if !eval
        try {
            var core:Dynamic = ScreenManager.owner;
            var st = core != null ? port.runtime.As3.toUInt(core.mGameState) : 0;
            if ((st & (1024 | 2048 | 8192)) == 0) ReplayCoachOverlay.stop();
        } catch (_:Dynamic) {
            ReplayCoachOverlay.stop();
        }
        #end
    }

    public static function isOpen():Bool {
        return panel.isOpen;
    }

    public static function close():Void {
        if (!panel.isOpen) return;
        modalSource = 0;
        panel.close();
    }

    public static function onScoreboardShown(screen:Dynamic, scorecards:Dynamic):Void {
        if (screen == null) return;
        var match = GameReviewRecorder.finalize(screen.owner, scorecards);
        if (match == null) {
            onScoreboardCleared();
            return;
        }
        scoreboardScreen = screen;
        activeMatch = match;
        showButton(1, true);
    }

    public static function onScoreboardCleared():Void {
        scoreboardScreen = null;
        if (btnContext == 1) hideButton();
        if (modalSource == 1) close();
    }

    public static function onReplaysOpened(screen:Dynamic):Void {
        replaysScreen = screen;
        selectedReplayName = null;
        selectedReplayPath = null;
        if (btnContext == 2) hideButton();
    }

    public static function onReplayPreviewed(fileName:Null<String>, ?fullPath:Null<String>):Void {
        selectedReplayName = fileName;
        selectedReplayPath = fullPath;
        if (replaysScreen == null || fileName == null || fileName == "") {
            if (btnContext == 2) hideButton();
            return;
        }
        var review = GameReviewStore.load(fileName);
        if (review != null) {
            activeMatch = review;
            showButton(2, true);
        } else {
            activeMatch = null;
            showButton(2, false);
        }
    }

    public static function onReplaysCleared():Void {
        replaysScreen = null;
        selectedReplayName = null;
        selectedReplayPath = null;
        if (btnContext == 2) hideButton();
        if (modalSource == 2) close();
    }

    static function showButton(context:Int, enabled:Bool):Void {
        btnContext = context;
        btnEnabled = enabled;
        if (stage == null) return;
        if (btnLayer == null) btnLayer = new Sprite();
        rebuildButton();
        Layers.put(btnLayer, Layers.screens(), stage, false);
    }

    static function hideButton():Void {
        btnContext = 0;
        btnEnabled = false;
        if (btnLayer != null && btnLayer.parent != null) {
            btnLayer.parent.removeChild(btnLayer);
        }
    }

    static function rebuildButton():Void {
        if (btnLayer == null || stage == null || btnContext == 0) return;
        while (btnLayer.numChildren > 0) btnLayer.removeChildAt(0);
        btnLayer.graphics.clear();

        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : LOG_W;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : LOG_H;
        lastBtnW = Std.int(sw);
        lastBtnH = Std.int(sh);

        var sc = Math.min(sw / LOG_W, sh / LOG_H);
        if (sc <= 0) sc = 1.0;

        var ox = (sw - LOG_W * sc) * 0.5;
        var oy = (sh - LOG_H * sc) * 0.5;

        var w:Float = 192.0;
        var h:Float = 38.0;
        // Scoreboard: bottom-left clear of Next/Rematch top bar; Replays: bottom-right preview footer
        var lx:Float = btnContext == 1 ? 34.0 : 948.0;
        var ly:Float = btnContext == 1 ? 654.0 : 626.0;

        var btn = new Sprite();
        btn.x = Math.round(ox + lx * sc);
        btn.y = Math.round(oy + ly * sc);
        btn.scaleX = sc;
        btn.scaleY = sc;
        btn.buttonMode = btnEnabled;
        btn.useHandCursor = btnEnabled;
        btn.mouseEnabled = btnEnabled;

        // White plate with a key cap, like the vanilla buttons; dimmed when no review exists.
        var cut = 8.0;
        if (btnEnabled) {
            UiKit.plate(btn.graphics, 0, 0, w, h, UiKit.WHITE, 1.0, cut, 3.5);
            var tf = UiKit.text(btn, "GAME REVIEW", 0, 0, 15, UiKit.INK, UiKit.HEAVY);
            var capW = 22.0;
            var total = tf.width + 10 + capW;
            tf.x = Math.round((w - total) / 2);
            tf.y = Math.round((h - tf.height) / 2);
            UiKit.keyCap(btn, "G", tf.x + tf.width + 10, Math.round((h - capW) / 2), capW);
        } else {
            UiKit.plate(btn.graphics, 0, 0, w, h, UiKit.PANEL, 0.85, cut, 3.5);
            var tf = UiKit.text(btn, "NO REVIEW", 0, 0, 15, UiKit.DIM, UiKit.HEAVY);
            tf.x = Math.round((w - tf.width) / 2);
            tf.y = Math.round((h - tf.height) / 2);
        }

        if (btnEnabled) {
            btn.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
                if (e != null && e.stopPropagation != null) e.stopPropagation();
                openActive();
            });
        }
        btnLayer.addChild(btn);
    }

    public static function openActive():Void {
        if (stage == null || !btnEnabled || activeMatch == null) return;
        modalSource = btnContext;
        var rPath = resolveReplayPath(activeMatch);
        panel.onWatchReplay = rPath != null ? function(seekMs:Int):Void launchReplayReview(rPath, seekMs) : null;
        panel.open(activeMatch, stage, close);
    }

    static function resolveReplayPath(m:Null<GameReviewMatch>):Null<String> {
        #if (sys && !eval)
        if (btnContext == 2 && selectedReplayPath != null && selectedReplayPath != "" && sys.FileSystem.exists(selectedReplayPath)) {
            return selectedReplayPath;
        }
        if (btnContext == 1 && GameReviewRecorder.lastReplayPath != null && GameReviewRecorder.lastReplayPath != ""
            && sys.FileSystem.exists(GameReviewRecorder.lastReplayPath)) {
            return GameReviewRecorder.lastReplayPath;
        }
        if (m != null && m.replayFile != null && m.replayFile != "") {
            var cand1 = haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), "User", "BrawlhallaReplays", m.replayFile]);
            if (sys.FileSystem.exists(cand1)) return cand1;
            try {
                var docDir = flash.filesystem.File.documentsDirectory;
                if (docDir != null) {
                    var f = docDir.resolvePath("BrawlhallaReplays/" + m.replayFile);
                    if (f != null && f.nativePath != null && sys.FileSystem.exists(f.nativePath)) return f.nativePath;
                }
            } catch (_:Dynamic) {}
        }
        #end
        return null;
    }

    static function launchReplayReview(replayPath:String, initialSeekMs:Int):Void {
        #if (sys && !eval)
        if (stage == null || activeMatch == null || replayPath == null || !sys.FileSystem.exists(replayPath)) return;
        try {
            var core:Dynamic = ScreenManager.owner;
            if (core == null) return;
            var raw = sys.io.File.getBytes(replayPath);
            var ba = new flash.utils.ByteArray();
            for (i in 0...raw.length) ba.writeByte(raw.get(i));
            var fname = haxe.io.Path.withoutDirectory(replayPath);
            if (fname.indexOf("[sdr]") < 0) {
                ba.uncompress();
                ReplayWrite.EncryptDecryptReplay(ba);
            }
            ba.position = 0;
            var reviewData = activeMatch;
            close();
            if (scoreboardScreen != null) {
                try scoreboardScreen.Hide() catch (_:Dynamic) {}
            }
            ReplayCoachOverlay.start(reviewData, stage, initialSeekMs);
            core.ReplaySelected(fname, new BitStream(ba, 0));
        } catch (e:Dynamic) {
            Platform.log("launchReplayReview failed: " + e);
        }
        #end
    }

    static function onFrame():Void {
        if (ReplayCoachOverlay.active) {
            ReplayCoachOverlay.tick();
        }
        if (panel.isOpen) {
            panel.tick();
        }
        if (btnContext == 1 && !isScreenActive(scoreboardScreen)) {
            onScoreboardCleared();
        } else if (btnContext == 2 && !isScreenActive(replaysScreen)) {
            onReplaysCleared();
        }
        if (btnContext != 0 && btnLayer != null && stage != null) {
            if (stage.stageWidth != lastBtnW || stage.stageHeight != lastBtnH) {
                rebuildButton();
            }
            if (!panel.isOpen) {
                Layers.put(btnLayer, Layers.screens(), stage, false);
            }
        }
    }

    static function isScreenActive(screen:Dynamic):Bool {
        if (screen == null) return false;
        try {
            return port.runtime.As3.toBool(screen.isActive);
        } catch (_:Dynamic) {
            return false;
        }
    }

    static function onKeyDown(event:Dynamic):Bool {
        if (panel.isOpen) {
            if (event == null) return true;
            var code = port.runtime.As3.toUInt(event.keyCode);
            switch (code) {
                case 27, 90: // Esc or Z
                    close();
                case 49, 50, 51, 52: // 1 - 4
                    panel.setTab(Std.int(code) - 49);
                case 9: // Tab / Shift+Tab
                    if (port.runtime.As3.toBool(event.shiftKey)) panel.prevTab() else panel.nextTab();
                case 81, 219: // Q or [
                    panel.prevTab();
                case 69, 221: // E or ]
                    panel.nextTab();
                case 189, 109: // - / Numpad -
                    panel.cycleLeftPlayer(1);
                case 187, 107: // = / Numpad +
                    panel.cycleRightPlayer(1);
                case 37: // Left
                    if (panel.activeTab == 2 && panel.hasMoments()) panel.stepMoment(-1)
                    else if (panel.hasMultiPlayers() && panel.activeTab != 2) panel.cycleLeftPlayer(-1)
                    else panel.prevTab();
                case 39: // Right
                    if (panel.activeTab == 2 && panel.hasMoments()) panel.stepMoment(1)
                    else if (panel.hasMultiPlayers() && panel.activeTab != 2) panel.cycleRightPlayer(1)
                    else panel.nextTab();
                case 38: // Up
                    if (panel.activeTab == 0) panel.stepReviewMove(-1) else panel.scrollAttacks(-2, 0);
                case 40: // Down
                    if (panel.activeTab == 0) panel.stepReviewMove(1) else panel.scrollAttacks(2, 0);
                case 33: // PageUp
                    if (panel.activeTab == 0) panel.scrollReviewMoves(-5) else panel.scrollAttacks(-6, 0);
                case 34: // PageDown
                    if (panel.activeTab == 0) panel.scrollReviewMoves(5) else panel.scrollAttacks(6, 0);
                default:
            }
            return true;
        }

        if (ReplayCoachOverlay.active && event != null) {
            var code = port.runtime.As3.toUInt(event.keyCode);
            if (ReplayCoachOverlay.onKeyDown(code)) return true;
        }

        if (event != null && btnContext != 0 && btnEnabled) {
            var code = port.runtime.As3.toUInt(event.keyCode);
            if (code == 71 && !port.runtime.As3.toBool(event.ctrlKey) && !port.runtime.As3.toBool(event.altKey)) {
                var typing = stage != null && stage.focus != null && Std.isOfType(stage.focus, TextField);
                if (!typing) {
                    openActive();
                    return true;
                }
            }
        }
        return false;
    }

    static function onUiInput(code:Int):Bool {
        if (panel.isOpen) {
            switch (code) {
                case 18, 19: // Back / B / Circle
                    close();
                case 24, 26, 56: // LB / L1
                    panel.prevTab();
                case 25, 27, 57: // RB / R1
                    panel.nextTab();
                case 1: // D-Pad Left
                    if (panel.activeTab == 2 && panel.hasMoments()) panel.stepMoment(-1)
                    else if (panel.hasMultiPlayers() && panel.activeTab != 2) panel.cycleLeftPlayer(-1)
                    else panel.prevTab();
                case 2: // D-Pad Right
                    if (panel.activeTab == 2 && panel.hasMoments()) panel.stepMoment(1)
                    else if (panel.hasMultiPlayers() && panel.activeTab != 2) panel.cycleRightPlayer(1)
                    else panel.nextTab();
                case 4: // D-Pad Up
                    if (panel.activeTab == 0) panel.stepReviewMove(-1) else panel.scrollAttacks(-2, 0);
                case 5: // D-Pad Down
                    if (panel.activeTab == 0) panel.stepReviewMove(1) else panel.scrollAttacks(2, 0);
                case 20: // X / Square
                    if (panel.hasMultiPlayers()) panel.cycleLeftPlayer(1);
                case 21: // Y / Triangle
                    if (panel.hasMultiPlayers()) panel.cycleRightPlayer(1);
                default:
            }
            return true;
        }

        if (ReplayCoachOverlay.active && ReplayCoachOverlay.onUiInput(code)) {
            return true;
        }

        if (btnContext == 2 && btnEnabled && (code == 20 || code == 21)) {
            openActive();
            return true;
        }
        return false;
    }
}
