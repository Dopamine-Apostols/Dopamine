package bh.platform;

import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;

/**
 * Live in-replay Chess.com-style Coach HUD:
 * - Plays from the start (or jumps straight to a chosen move timestamp).
 * - Auto-pauses on Opening and key moments (Brilliant, Mistake, Blunder, KO).
 * - Renders the animated CoachWidget (Lin Fei default) + step/resume/mode controls.
 * Uses only stable/aliased identifiers.
 */
class ReplayCoachOverlay {
    static inline var LOG_W:Float = 1280.0;
    static inline var LOG_H:Float = 720.0;

    // 0 = Continuous (manual pause), 1 = Key Moments + Opening, 2 = Every Rated Move
    public static inline var MODE_OFF:Int = 0;
    public static inline var MODE_KEY:Int = 1;
    public static inline var MODE_ALL:Int = 2;

    public static var active(default, null):Bool = false;

    static var stage:Null<Stage> = null;
    static var root:Null<Sprite> = null;
    static var cardHost:Null<Sprite> = null;
    static var coach:Null<CoachWidget> = null;

    static var match:Null<GameReviewMatch> = null;
    static var report:Null<MatchReviewReport> = null;
    static var actions:Array<RatedAction> = [];
    static var currentIdx:Int = -1;
    static var nextTriggerIdx:Int = 0;
    static var autoPauseMode:Int = MODE_KEY;
    static var pendingSeekMs:Int = -1;
    static var sawReplayState:Bool = false;
    static var pausedByCoach:Bool = false;
    static var lastStamp:Float = 0.0;
    static var lastStageW:Int = 0;
    static var lastStageH:Int = 0;

    public static function start(
        data:GameReviewMatch,
        stageRef:Stage,
        initialSeekMs:Int = -1
    ):Void {
        if (data == null || stageRef == null) return;
        match = data;
        report = GameReviewAnalyzer.analyze(data, CoachWidget.selectedCoachName());
        actions = report.actions != null ? report.actions : [];
        stage = stageRef;
        currentIdx = -1;
        nextTriggerIdx = 0;
        pendingSeekMs = initialSeekMs >= 0 ? initialSeekMs : -1;
        if (pendingSeekMs > 0) {
            while (nextTriggerIdx < actions.length && actions[nextTriggerIdx].tick < pendingSeekMs) {
                nextTriggerIdx++;
            }
        }
        sawReplayState = false;
        pausedByCoach = false;
        active = true;
        lastStamp = haxe.Timer.stamp();
        ensureTree();
        layout();
        redraw();
    }

    public static function stop():Void {
        if (!active) return;
        active = false;
        pausedByCoach = false;
        pendingSeekMs = -1;
        if (root != null && root.parent != null) {
            root.parent.removeChild(root);
        }
    }

    public static function tick():Void {
        if (!active || stage == null) return;
        #if !eval
        var core:Dynamic = null;
        try core = ScreenManager.owner catch (_:Dynamic) {}
        if (core == null) return;

        var gState = port.runtime.As3.toUInt(core.mGameState);
        var inReplay = (gState & (1024 | 2048 | 8192)) != 0;
        if (inReplay) {
            sawReplayState = true;
        } else if (sawReplayState) {
            stop();
            return;
        }

        Layers.put(root, Layers.screens(), stage, false);
        if (stage.stageWidth != lastStageW || stage.stageHeight != lastStageH) {
            layout();
        }

        var now = haxe.Timer.stamp();
        var dt = lastStamp > 0 ? (now - lastStamp) : 0.016;
        lastStamp = now;
        if (coach != null) coach.tick(dt);

        if (!inReplay) return;
        var t0 = port.runtime.As3.toInt(core.mGameStartTime);
        if (t0 <= 0) return;

        if (pendingSeekMs >= 0) {
            seekTo(pendingSeekMs, true);
            pendingSeekMs = -1;
            return;
        }

        var relMs = port.runtime.As3.toInt(core.mTimeThisTick) - t0;
        if (relMs < 0) relMs = 0;

        // Trigger upcoming rated move when replay reaches its timestamp.
        if (nextTriggerIdx < actions.length && relMs >= actions[nextTriggerIdx].tick) {
            var act = actions[nextTriggerIdx];
            nextTriggerIdx++;
            currentIdx = nextTriggerIdx - 1;
            if (shouldAutoPause(act)) {
                setPaused(true);
            }
            redraw();
            if (coach != null) coach.triggerReaction(act.rating);
        }
        #end
    }

    static function shouldAutoPause(act:RatedAction):Bool {
        if (autoPauseMode == MODE_OFF) return false;
        if (autoPauseMode == MODE_ALL) return true;
        if (act.isOpening) return true;
        return switch (act.rating) {
            case GameReviewAnalyzer.R_BRILLIANT, GameReviewAnalyzer.R_MISTAKE, GameReviewAnalyzer.R_BLUNDER: true;
            case GameReviewAnalyzer.R_BEST: act.rule == "ko" || act.rule == "team_combo";
            default: false;
        };
    }

    public static function togglePause():Void {
        if (!active) return;
        #if !eval
        try {
            var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
            if (ctrl == null) return;
            var cur = port.runtime.As3.toUInt(ctrl.mMode);
            setPaused(cur != 1);
            redraw();
        } catch (_:Dynamic) {}
        #end
    }

    public static function setPaused(pause:Bool):Void {
        #if !eval
        try {
            var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
            if (ctrl == null) return;
            ctrl.mMode = port.runtime.As3.toUInt(pause ? 1 : 0);
            ctrl.mbPaused = pause;
            pausedByCoach = pause;
        } catch (_:Dynamic) {}
        #end
    }

    public static function stepMove(delta:Int):Void {
        if (!active || actions.length == 0) return;
        var base = currentIdx < 0 ? 0 : currentIdx;
        var target = base + delta;
        if (target < 0) target = 0;
        if (target >= actions.length) target = actions.length - 1;
        currentIdx = target;
        nextTriggerIdx = target + 1;
        var act = actions[target];
        var seekMs = act.tick > 600 ? act.tick - 400 : act.tick;
        seekTo(seekMs, true);
        redraw();
        if (coach != null) coach.triggerReaction(act.rating);
    }

    public static function cyclePauseMode():Void {
        autoPauseMode = (autoPauseMode + 1) % 3;
        redraw();
    }

    static function seekTo(relMs:Int, pauseAfter:Bool):Void {
        #if !eval
        try {
            var core:Dynamic = ScreenManager.owner;
            var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
            if (core == null || ctrl == null) return;
            var t0 = port.runtime.As3.toInt(core.mGameStartTime);
            if (t0 <= 0) return;
            var target = t0 + (relMs < 0 ? 0 : relMs);
            ctrl.scrubToThisTime = port.runtime.As3.toUInt(target);
            ctrl.mModeBeforeScrub = port.runtime.As3.toUInt(pauseAfter ? 1 : 0);
            ctrl.mMode = port.runtime.As3.toUInt(4);
            pausedByCoach = pauseAfter;
        } catch (_:Dynamic) {}
        #end
    }

    public static function onKeyDown(code:UInt):Bool {
        if (!active) return false;
        switch (code) {
            case 32: // Space -> Play/Pause
                togglePause();
                return true;
            case 37: // Left -> Previous move
                stepMove(-1);
                return true;
            case 39: // Right -> Next move
                stepMove(1);
                return true;
            case 80: // P -> Cycle auto-pause mode
                cyclePauseMode();
                return true;
            case 71: // G -> Stop overlay and reopen GameReviewPanel
                stop();
                GameReview.openActive();
                return true;
            default:
                return false;
        }
    }

    public static function onUiInput(code:Int):Bool {
        if (!active) return false;
        switch (code) {
            case 1: // D-Pad Left
                stepMove(-1);
                return true;
            case 2: // D-Pad Right
                stepMove(1);
                return true;
            case 6, 11, 17, 23: // Confirm / A
                togglePause();
                return true;
            case 21: // Y / Triangle
                cyclePauseMode();
                return true;
            default:
                return false;
        }
    }

    static function ensureTree():Void {
        if (root == null) {
            root = new Sprite();
            root.mouseEnabled = false;
            cardHost = new Sprite();
            cardHost.x = 796.0;
            cardHost.y = 14.0;
            root.addChild(cardHost);
        }
        if (stage != null) Layers.put(root, Layers.screens(), stage, false);
    }

    static function layout():Void {
        if (root == null || stage == null) return;
        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : LOG_W;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : LOG_H;
        lastStageW = Std.int(sw);
        lastStageH = Std.int(sh);
        var sc = Math.min(sw / LOG_W, sh / LOG_H);
        if (sc <= 0) sc = 1.0;
        root.scaleX = sc;
        root.scaleY = sc;
        root.x = Math.round((sw - LOG_W * sc) * 0.5);
        root.y = Math.round((sh - LOG_H * sc) * 0.5);
    }

    static function redraw():Void {
        if (cardHost == null) return;
        while (cardHost.numChildren > 0) cardHost.removeChildAt(0);
        cardHost.graphics.clear();

        var w = 468.0;
        var h = 114.0;
        UiKit.panel(cardHost.graphics, 0, 0, w, h, 10, 4);

        if (coach == null) coach = new CoachWidget(66);
        coach.refreshCoach();
        coach.view.x = 12;
        coach.view.y = 10;
        cardHost.addChild(coach.view);

        var act:Null<RatedAction> = (currentIdx >= 0 && currentIdx < actions.length) ? actions[currentIdx] : null;
        if (act != null) {
            var actorName = playerName(act.entId);
            var hdr = GameReviewData.formatDuration(act.tick) + " · " + actorName.toUpperCase() + " · " + act.title;
            coach.setSpeech(hdr, act.coachLine, act.rating, w - 92, act.isOpening);
        } else {
            coach.setSpeech("REPLAY REVIEW", "Playing from start — pausing on Opening and key moments.", "", w - 92, false);
        }

        // Control strip at bottom of HUD
        var by = 84.0;
        var modeLabel = autoPauseMode == MODE_KEY ? "AUTO: KEY" : (autoPauseMode == MODE_ALL ? "AUTO: ALL" : "AUTO: OFF");
        var isPaused = isReplayPaused();
        UiKit.button(cardHost, "<", 12, by, 28, 22, UiKit.WHITE, 12, function():Void stepMove(-1));
        UiKit.button(cardHost, isPaused ? "PLAY" : "PAUSE", 46, by, 68, 22, isPaused ? UiKit.CYAN : UiKit.WHITE, 11, function():Void togglePause());
        UiKit.button(cardHost, ">", 120, by, 28, 22, UiKit.WHITE, 12, function():Void stepMove(1));
        UiKit.button(cardHost, modeLabel, 156, by, 96, 22, UiKit.WELL, 10.5, function():Void cyclePauseMode());
        UiKit.button(cardHost, "SUMMARY", 260, by, 84, 22, UiKit.WHITE, 10.5, function():Void {
            stop();
            GameReview.openActive();
        });
        UiKit.button(cardHost, "HIDE", 352, by, 60, 22, UiKit.PANEL, 10.5, function():Void stop());
        if (actions.length > 0) {
            var idxTxt = (currentIdx >= 0 ? (currentIdx + 1) : 0) + "/" + actions.length;
            UiKit.textAt(cardHost, idxTxt, 438, by + 11, 11, UiKit.SOFT, UiKit.HEAVY);
        }
    }

    static function isReplayPaused():Bool {
        #if !eval
        try {
            var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
            if (ctrl != null) return port.runtime.As3.toUInt(ctrl.mMode) == 1;
        } catch (_:Dynamic) {}
        #end
        return pausedByCoach;
    }

    static function playerName(eid:Int):String {
        if (match != null && match.players != null) {
            for (p in match.players) if (p.entId == eid) return p.name;
        }
        return "Player " + eid;
    }
}
