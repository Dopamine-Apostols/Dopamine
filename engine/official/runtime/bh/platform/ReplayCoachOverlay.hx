package bh.platform;

import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewData;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;

/**
 * Live in-replay Chess.com-style Coach HUD:
 * - Syncs bidirectionally to GameCore.mServerTimeThisTick (matching the replay scrubber clock).
 * - Plays from the start (or jumps straight to a chosen move timestamp).
 * - Auto-pauses on Opening and key moments (Brilliant, Mistake, Blunder, KO).
 * - Renders the animated CoachWidget (Lin Fei default) + progress bar + step/resume/mode controls.
 * Uses only stable/aliased identifiers.
 */
class ReplayCoachOverlay {
    public static final SIZES:Array<Int> = [55, 70, 85, 100];
    static inline var SETTING_SIZE:String = "replayReviewSize";
    static inline var DEFAULT_SIZE:Int = 70;

    static inline var LOG_W:Float = 1280.0;
    static inline var LOG_H:Float = 720.0;
    static inline var CARD_W:Float = 680.0;
    static inline var CARD_H:Float = 178.0;

    public static var overlaySize(get, set):Int;
    static var cachedOverlaySize:Int = -1;

    static function get_overlaySize():Int {
        if (cachedOverlaySize >= 0) return cachedOverlaySize;
        var v:Dynamic = ModSettings.value(SETTING_SIZE);
        if (v != null) {
            var n = port.runtime.As3.toInt(v);
            if (SIZES.indexOf(n) >= 0) return cachedOverlaySize = n;
        }
        return cachedOverlaySize = DEFAULT_SIZE;
    }

    static function set_overlaySize(percent:Int):Int {
        if (SIZES.indexOf(percent) < 0) percent = DEFAULT_SIZE;
        cachedOverlaySize = percent;
        ModSettings.setValue(SETTING_SIZE, percent);
        if (active) layout();
        return cachedOverlaySize;
    }

    // 0 = Continuous (manual pause), 1 = Key Moments + Opening, 2 = Every Rated Move
    public static inline var MODE_OFF:Int = 0;
    public static inline var MODE_KEY:Int = 1;
    public static inline var MODE_ALL:Int = 2;

    public static var active(default, null):Bool = false;

    static var stage:Null<Stage> = null;
    static var root:Null<Sprite> = null;
    static var hudLayer:Null<Sprite> = null;
    static var cardHost:Null<Sprite> = null;
    static var meterFill:Null<Sprite> = null;
    static var playheadBar:Null<Sprite> = null;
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
    static var prevRelMs:Int = -1;
    static var lastRelMs:Int = 0;
    static var lastPausedState:Bool = false;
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
            currentIdx = nextTriggerIdx > 0 ? nextTriggerIdx - 1 : -1;
        }
        sawReplayState = false;
        pausedByCoach = false;
        prevRelMs = -1;
        lastRelMs = pendingSeekMs >= 0 ? pendingSeekMs : 0;
        lastPausedState = false;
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
        prevRelMs = -1;
        match = null;
        report = null;
        actions = [];
        stage = null;
        if (coach != null) {
            coach.destroy();
            coach = null;
        }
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
            var targetSeek = pendingSeekMs;
            pendingSeekMs = -1;
            seekTo(targetSeek, true);
            prevRelMs = targetSeek;
            lastRelMs = targetSeek;
            redraw();
            return;
        }

        // mServerTimeThisTick is the exact replay playback clock used by ScreenReplayPlaybackControls2.
        var srvTick = port.runtime.As3.toInt(core.mServerTimeThisTick);
        if (srvTick <= 0) return;
        var relMs = srvTick - t0;
        if (relMs < 0) relMs = 0;

        var dirty = false;
        var pausedNow = isReplayPaused();
        if (pausedNow != lastPausedState) {
            lastPausedState = pausedNow;
            dirty = true;
        }

        if (prevRelMs < 0) {
            prevRelMs = relMs;
        }

        // Detect manual scrub / rewind / fast-forward and resync timeline cursor cleanly.
        if (relMs < prevRelMs - 250) {
            var idx = 0;
            while (idx < actions.length && actions[idx].tick <= relMs) idx++;
            nextTriggerIdx = idx;
            currentIdx = idx - 1;
            dirty = true;
        } else if (relMs > prevRelMs + 1500) {
            var idx = nextTriggerIdx;
            while (idx < actions.length && actions[idx].tick <= relMs) idx++;
            if (idx != nextTriggerIdx) {
                nextTriggerIdx = idx;
                currentIdx = idx - 1;
                dirty = true;
            }
        } else if (nextTriggerIdx < actions.length && relMs >= actions[nextTriggerIdx].tick) {
            var act = actions[nextTriggerIdx];
            nextTriggerIdx++;
            currentIdx = nextTriggerIdx - 1;
            if (shouldAutoPause(act)) {
                setPaused(true);
                lastPausedState = true;
            }
            redraw();
            if (coach != null) coach.triggerReaction(act.rating);
            prevRelMs = relMs;
            lastRelMs = relMs;
            return;
        }

        // Refresh progress bar playhead cheaply without rebuilding the card tree at 4 Hz.
        var bucketChanged = Std.int(relMs / 250) != Std.int(lastRelMs / 250);
        prevRelMs = relMs;
        lastRelMs = relMs;
        if (dirty) {
            redraw();
        } else if (bucketChanged) {
            updatePlayhead();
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
            lastPausedState = isReplayPaused();
            redraw();
        } catch (_:Dynamic) {}
        #end
    }

    public static function setPaused(pause:Bool):Void {
        #if !eval
        try {
            var core:Dynamic = ScreenManager.owner;
            if (core != null) {
                core.mbGameSteppingPaused = pause;
                core.mbGameIsStepping = false;
            }
            var ctrl:Dynamic = ScreenManager.screenReplayPlaybackControls;
            if (ctrl != null) {
                ctrl.mMode = port.runtime.As3.toUInt(pause ? 1 : 0);
                ctrl.mbPaused = pause;
            }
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
        var seekMs = act.tick > 500 ? act.tick - 350 : act.tick;
        prevRelMs = seekMs;
        lastRelMs = seekMs;
        seekTo(seekMs, true);
        lastPausedState = true;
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
            core.mbGameSteppingPaused = pauseAfter;
            core.mbGameIsStepping = false;
            ctrl.scrubToThisTime = port.runtime.As3.toUInt(target);
            ctrl.mModeBeforeScrub = port.runtime.As3.toUInt(pauseAfter ? 1 : 0);
            ctrl.mMode = port.runtime.As3.toUInt(4);
            ctrl.mbPaused = pauseAfter;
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
            hudLayer = new Sprite();
            hudLayer.mouseEnabled = false;
            root.addChild(hudLayer);
            cardHost = new Sprite();
            hudLayer.addChild(cardHost);
        }
        if (stage != null) Layers.put(root, Layers.screens(), stage, false);
    }

    static function layout():Void {
        if (hudLayer == null || stage == null) return;
        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : LOG_W;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : LOG_H;
        lastStageW = Std.int(sw);
        lastStageH = Std.int(sh);
        var sc = Math.min(sw / LOG_W, sh / LOG_H);
        if (sc <= 0) sc = 1.0;
        // Scale hudLayer rather than root: Layers.put() resets root.transform.matrix every frame.
        hudLayer.scaleX = sc;
        hudLayer.scaleY = sc;
        hudLayer.x = Math.round((sw - LOG_W * sc) * 0.5);
        hudLayer.y = Math.round((sh - LOG_H * sc) * 0.5);
        if (cardHost != null) {
            var cs = overlaySize / 100.0;
            cardHost.scaleX = cs;
            cardHost.scaleY = cs;
            cardHost.x = Math.round((LOG_W - CARD_W * cs) * 0.5);
            cardHost.y = 10.0;
        }
    }

    static function redraw():Void {
        if (cardHost == null) return;
        while (cardHost.numChildren > 0) cardHost.removeChildAt(0);
        cardHost.graphics.clear();

        var w = CARD_W;
        var h = CARD_H;
        UiKit.panel(cardHost.graphics, 0, 0, w, h, 12, 4);

        if (coach == null) coach = new CoachWidget(112);
        coach.refreshCoach();
        coach.view.x = 14;
        coach.view.y = 12;
        cardHost.addChild(coach.view);

        var speechW = w - 154.0;
        var act:Null<RatedAction> = (currentIdx >= 0 && currentIdx < actions.length) ? actions[currentIdx] : null;
        if (act != null) {
            var actorName = playerName(act.entId);
            var hdr = GameReviewData.formatDuration(act.tick) + " · " + actorName.toUpperCase() + " · " + act.title;
            coach.setSpeech(hdr, act.coachLine, act.rating, speechW, act.isOpening);
        } else {
            coach.setSpeech(
                "REPLAY REVIEW (" + GameReviewData.formatDuration(lastRelMs) + ")",
                "Playing from start — pauses automatically on Opening and key moments.",
                "", speechW, false
            );
        }

        // Live timeline bar: static track + lightweight playhead/fill sprites + move dots.
        var barX = 14.0;
        var barY = 132.0;
        var barW = w - 28.0;
        var barH = 6.0;
        var dur = match != null && match.durationMs > 0 ? match.durationMs : 60000;
        var frac = Math.min(1.0, Math.max(0.0, lastRelMs / dur));
        cardHost.graphics.beginFill(UiKit.WELL, 1.0);
        cardHost.graphics.drawRoundRect(barX, barY, barW, barH, barH, barH);
        cardHost.graphics.endFill();

        if (meterFill == null) {
            meterFill = new Sprite();
            meterFill.mouseEnabled = false;
            meterFill.graphics.beginFill(UiKit.CYAN, 1.0);
            meterFill.graphics.drawRoundRect(0, 0, barW, barH, barH, barH);
            meterFill.graphics.endFill();
        }
        meterFill.x = barX;
        meterFill.y = barY;
        meterFill.scaleX = frac;
        meterFill.visible = frac > 0.001;
        cardHost.addChild(meterFill);

        var dotsLayer = new Sprite();
        dotsLayer.mouseEnabled = false;
        for (i in 0...actions.length) {
            var a = actions[i];
            var ax = barX + Math.min(1.0, Math.max(0.0, a.tick / dur)) * barW;
            var col = CoachWidget.ratingColor(a.rating);
            var isCur = (i == currentIdx);
            dotsLayer.graphics.beginFill(col, isCur ? 1.0 : 0.75);
            dotsLayer.graphics.drawCircle(ax, barY + barH * 0.5, isCur ? 4.5 : 2.5);
            dotsLayer.graphics.endFill();
        }
        cardHost.addChild(dotsLayer);

        if (playheadBar == null) {
            playheadBar = new Sprite();
            playheadBar.mouseEnabled = false;
            playheadBar.graphics.beginFill(UiKit.WHITE, 1.0);
            playheadBar.graphics.drawRect(-1.5, -3, 3, barH + 6);
            playheadBar.graphics.endFill();
        }
        playheadBar.x = barX + frac * barW;
        playheadBar.y = barY;
        cardHost.addChild(playheadBar);

        // High-contrast controls row at bottom of card.
        var by = 144.0;
        var bh = 26.0;
        var modeLabel = autoPauseMode == MODE_KEY ? "AUTO: KEY" : (autoPauseMode == MODE_ALL ? "AUTO: ALL" : "AUTO: OFF");
        var modeCol = autoPauseMode == MODE_KEY ? UiKit.YELLOW : (autoPauseMode == MODE_ALL ? UiKit.CYAN : UiKit.SOFT);
        var isPaused = isReplayPaused();

        UiKit.button(cardHost, "< PREV", 14, by, 82, bh, UiKit.WHITE, 12, function():Void stepMove(-1));
        UiKit.button(cardHost, isPaused ? "PLAY" : "PAUSE", 104, by, 84, bh, isPaused ? UiKit.CYAN : UiKit.WHITE, 12.5, function():Void togglePause());
        UiKit.button(cardHost, "NEXT >", 196, by, 82, bh, UiKit.WHITE, 12, function():Void stepMove(1));
        UiKit.button(cardHost, modeLabel, 288, by, 118, bh, modeCol, 12, function():Void cyclePauseMode());
        UiKit.button(cardHost, "SUMMARY", 414, by, 102, bh, UiKit.WHITE, 12, function():Void {
            stop();
            GameReview.openActive();
        });
        UiKit.button(cardHost, "HIDE", 524, by, 74, bh, UiKit.SOFT, 12, function():Void stop());

        var timeTxt = actions.length > 0
            ? ((currentIdx >= 0 ? (currentIdx + 1) : 0) + "/" + actions.length)
            : GameReviewData.formatDuration(lastRelMs);
        clockText = UiKit.textAt(cardHost, timeTxt, w - 44, by + bh * 0.5, 13, UiKit.WHITE, UiKit.HEAVY);
        lastClockSec = Std.int(lastRelMs / 1000);
    }

    static var clockText:Null<flash.text.TextField> = null;
    static var lastClockSec:Int = -1;

    static function updatePlayhead():Void {
        if (meterFill == null || playheadBar == null) return;
        var barX = 14.0;
        var barW = CARD_W - 28.0;
        var dur = match != null && match.durationMs > 0 ? match.durationMs : 60000;
        var frac = Math.min(1.0, Math.max(0.0, lastRelMs / dur));
        meterFill.scaleX = frac;
        meterFill.visible = frac > 0.001;
        playheadBar.x = barX + frac * barW;
        if (actions.length == 0 && clockText != null) {
            var sec = Std.int(lastRelMs / 1000);
            if (sec != lastClockSec) {
                lastClockSec = sec;
                clockText.text = GameReviewData.formatDuration(lastRelMs);
            }
        }
    }

    static function isReplayPaused():Bool {
        #if !eval
        try {
            var core:Dynamic = ScreenManager.owner;
            if (core != null) return port.runtime.As3.toBool(core.mbGameSteppingPaused);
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
