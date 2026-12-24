package bh.platform;

import bh.platform.net.P2PSession;
import bh.platform.net.PeerTraining;
import bh.platform.net.TrainingSync;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.Event;
import flash.events.FocusEvent;
import flash.events.MouseEvent;
import flash.text.TextField;
import flash.text.TextFieldType;
import flash.text.TextFormat;
import port.runtime.NcSteam;
import port.runtime.NcTrainLink;

private typedef FocusItem = {
    x:Float,
    y:Float,
    w:Float,
    h:Float,
    onActivate:Void->Void,
    onLeft:Null<Void->Void>,
    onRight:Null<Void->Void>,
    friendSlot:Int
};

class OnlineTrainingPanel {
    public static inline var DEFAULT_KEY_TOGGLE:Int = 119; // F8
    public static inline var DEFAULT_KEY_PAUSE:Int = 118;  // F7
    public static inline var DEFAULT_KEY_STEP_FWD:Int = 117; // F6
    public static inline var DEFAULT_KEY_STEP_BACK:Int = 116; // F5
    public static var KEY_TOGGLE:UInt = DEFAULT_KEY_TOGGLE;

    static inline var LOG_W:Float = 1280.0;
    static inline var LOG_H:Float = 720.0;
    static inline var PANEL_W:Float = 560.0;
    static inline var PANEL_H:Float = 576.0;
    static inline var MAX_VISIBLE_FRIENDS:Int = 5;

    static inline var BG_COLOR:Int = 0x0B1520;
    static inline var CARD_COLOR:Int = 0x132334;
    static inline var BTN_COLOR:Int = 0x1E3A52;
    static inline var BTN_ACCENT:Int = 0x246B64;
    static inline var BTN_DANGER:Int = 0x7A2732;
    static inline var OPTION_LABEL:String = "2v2 Online Training";

    static var stage:Null<Stage> = null;
    static var root:Null<Sprite> = null;
    static var inviteLayer:Null<Sprite> = null;
    static var menuBtnLayer:Null<Sprite> = null;
    static var searchField:Null<TextField> = null;

    static var visible:Bool = false;
    static var lastSig:String = "";
    static var lastInviteSig:String = "";
    static var lastMenuBtnSig:String = "";
    static var lastSw:Int = 0;
    static var lastSh:Int = 0;

    static var mapPage:Int = 0;
    static var friendScroll:Int = 0;
    static var searchQuery:String = "";
    static var showPreMapGrid:Bool = false;
    static var showHelp:Bool = false;
    static var rebindingAction:Null<String> = null;
    static var autoOpenedOnce:Bool = false;

    static var focusItems:Array<FocusItem> = [];
    static var focusIdx:Int = 0;
    static var focusBox:Null<Sprite> = null;
    static var wheelHooked:Bool = false;

    static var keysLoaded:Bool = false;
    static var keyToggle:Int = DEFAULT_KEY_TOGGLE;
    static var keyPause:Int = DEFAULT_KEY_PAUSE;
    static var keyStepFwd:Int = DEFAULT_KEY_STEP_FWD;
    static var keyStepBack:Int = DEFAULT_KEY_STEP_BACK;

    public static function init():Void {
        loadKeys();
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.keyDown.add(onKey);
        Hooks.uiInput.add(onUiInput);
        Hooks.dropdownBuilt.add(onDropdownBuilt);
    }

    static function loadKeys():Void {
        if (keysLoaded) return;
        keysLoaded = true;
        try {
            var stored:Dynamic = ModSettings.value("onlineTrainingKeys");
            if (stored != null && Reflect.isObject(stored)) {
                keyToggle = validKey(Reflect.field(stored, "panel"), DEFAULT_KEY_TOGGLE);
                keyPause = validKey(Reflect.field(stored, "pause"), DEFAULT_KEY_PAUSE);
                keyStepFwd = validKey(Reflect.field(stored, "stepFwd"), DEFAULT_KEY_STEP_FWD);
                keyStepBack = validKey(Reflect.field(stored, "stepBack"), DEFAULT_KEY_STEP_BACK);
            }
        } catch (_:Dynamic) {}
        KEY_TOGGLE = cast keyToggle;
    }

    static function validKey(v:Dynamic, fallback:Int):Int {
        if (v == null) return fallback;
        var k = port.runtime.As3.toInt(v);
        return (k > 0 && k != 27) ? k : fallback;
    }

    static function saveKeys():Void {
        KEY_TOGGLE = cast keyToggle;
        ModSettings.setValue("onlineTrainingKeys", {
            panel: keyToggle,
            pause: keyPause,
            stepFwd: keyStepFwd,
            stepBack: keyStepBack
        });
    }

    public static function resetDefaultKeys():Void {
        keyToggle = DEFAULT_KEY_TOGGLE;
        keyPause = DEFAULT_KEY_PAUSE;
        keyStepFwd = DEFAULT_KEY_STEP_FWD;
        keyStepBack = DEFAULT_KEY_STEP_BACK;
        saveKeys();
    }

    public static function setBoundKey(action:String, code:Int):Bool {
        if (code <= 0 || code == 27 || code == 16 || code == 17 || code == 18 || code == 91 || code == 93) {
            return false;
        }
        switch (action) {
            case "panel": keyToggle = code;
            case "pause": keyPause = code;
            case "stepFwd": keyStepFwd = code;
            case "stepBack": keyStepBack = code;
            default: return false;
        }
        saveKeys();
        return true;
    }

    public static function getBoundKey(action:String):Int {
        loadKeys();
        return switch (action) {
            case "panel": keyToggle;
            case "pause": keyPause;
            case "stepFwd": keyStepFwd;
            case "stepBack": keyStepBack;
            default: 0;
        };
    }

    public static function keyLabel(code:Int):String {
        if (code >= 112 && code <= 123) return "F" + (code - 111);
        if (code >= 65 && code <= 90) return String.fromCharCode(code);
        if (code >= 48 && code <= 57) return String.fromCharCode(code);
        return switch (code) {
            case 8: "Backspace";
            case 9: "Tab";
            case 13: "Enter";
            case 27: "Esc";
            case 32: "Space";
            case 33: "PgUp";
            case 34: "PgDn";
            case 35: "End";
            case 36: "Home";
            case 37: "Left";
            case 38: "Up";
            case 39: "Right";
            case 40: "Down";
            case 45: "Ins";
            case 46: "Del";
            case 186: ";";
            case 187: "=";
            case 188: ",";
            case 189: "-";
            case 190: ".";
            case 191: "/";
            case 192: "`";
            case 219: "[";
            case 220: "\\";
            case 221: "]";
            case 222: "'";
            default: "Key " + code;
        };
    }

    static function isTypingInSearch():Bool {
        return visible && stage != null && searchField != null && stage.focus == searchField;
    }

    static function onKey(event:Dynamic):Bool {
        if (event == null) return false;
        loadKeys();
        var code = port.runtime.As3.toInt(event.keyCode);
        var ctrl = port.runtime.As3.toBool(event.ctrlKey);
        var alt = port.runtime.As3.toBool(event.altKey);

        if (visible && rebindingAction != null) {
            if (code == 27) {
                rebindingAction = null;
                rebuild();
                return true;
            }
            if (setBoundKey(rebindingAction, code)) {
                rebindingAction = null;
                rebuild();
            }
            return true;
        }

        if (isTypingInSearch()) {
            if (code == 27) {
                if (searchQuery != "") {
                    searchQuery = "";
                    searchField.text = "";
                    friendScroll = 0;
                }
                stage.focus = null;
                rebuild();
                return true;
            }
            if (code == 13) {
                stage.focus = null;
                rebuild();
                return true;
            }
            if (code == keyToggle && !ctrl && !alt) {
                toggle();
                return true;
            }
            return false;
        }

        if (code == keyToggle && !ctrl && !alt) {
            toggle();
            return true;
        }

        // Custom rebinds for shared training controls when active online
        if (!visible && TrainingSync.usable && !ctrl && !alt) {
            if (keyPause != DEFAULT_KEY_PAUSE && code == keyPause) {
                TrainingSync.pauseKey(OnlineTraining.core(), "F7", 0);
                return true;
            }
            if (keyStepFwd != DEFAULT_KEY_STEP_FWD && code == keyStepFwd) {
                TrainingSync.pauseKey(OnlineTraining.core(), "F6", 1);
                return true;
            }
            if (keyStepBack != DEFAULT_KEY_STEP_BACK && code == keyStepBack) {
                TrainingSync.pauseKey(OnlineTraining.core(), "F5", 1);
                return true;
            }
        }

        if (!visible) return false;

        switch (code) {
            case 27: // Esc
                if (showHelp) {
                    showHelp = false;
                    rebuild();
                } else if (showPreMapGrid) {
                    showPreMapGrid = false;
                    rebuild();
                } else {
                    close();
                }
                return true;
            case 38: // Up
                moveFocus(-1);
                return true;
            case 40: // Down
                moveFocus(1);
                return true;
            case 37: // Left
                triggerSide(-1);
                return true;
            case 39: // Right
                triggerSide(1);
                return true;
            case 13, 32: // Enter / Space
                activateFocused();
                return true;
            case 33: // PgUp
                scrollFriendsBy(-MAX_VISIBLE_FRIENDS);
                return true;
            case 34: // PgDn
                scrollFriendsBy(MAX_VISIBLE_FRIENDS);
                return true;
            default:
                return false;
        }
    }

    static function onUiInput(code:Int):Bool {
        if (!visible) {
            if (code == 21 && isMainMenuFocused()) { // Y / Triangle on Main Menu
                open();
                return true;
            }
            return false;
        }
        if (rebindingAction != null) {
            if (code == 18 || code == 19) {
                rebindingAction = null;
                rebuild();
            }
            return true;
        }
        switch (code) {
            case 18, 19: // Back / B / Circle
                if (showHelp) {
                    showHelp = false;
                    rebuild();
                } else if (showPreMapGrid) {
                    showPreMapGrid = false;
                    rebuild();
                } else {
                    close();
                }
            case 4: // D-Pad Up
                moveFocus(-1);
            case 5: // D-Pad Down
                moveFocus(1);
            case 1: // D-Pad Left
                triggerSide(-1);
            case 2: // D-Pad Right
                triggerSide(1);
            case 6, 11, 17, 23: // Confirm / A / Cross
                activateFocused();
            case 20: // X / Square: quick Team Damage toggle
                if (showHelp) resetDefaultKeys()
                else TrainingSync.setTeamDamage(!TrainingSync.displayTeamDamage());
                lastSig = "";
                rebuild();
            case 21: // Y / Triangle: toggle Controls / Help
                showHelp = !showHelp;
                rebindingAction = null;
                lastSig = "";
                rebuild();
            case 24, 26, 56: // LB / L1
                if (NcTrainLink.state == "running" || showPreMapGrid) {
                    var total = totalMapPages();
                    mapPage = (mapPage - 1 + total) % total;
                    rebuild();
                } else {
                    scrollFriendsBy(-MAX_VISIBLE_FRIENDS);
                }
            case 25, 27, 57: // RB / R1
                if (NcTrainLink.state == "running" || showPreMapGrid) {
                    var total = totalMapPages();
                    mapPage = (mapPage + 1) % total;
                    rebuild();
                } else {
                    scrollFriendsBy(MAX_VISIBLE_FRIENDS);
                }
            default:
        }
        return true;
    }

    public static function toggle():Void {
        if (visible) close() else open();
    }

    public static function open(?initialSearch:String):Void {
        if (initialSearch != null) {
            searchQuery = StringTools.trim(initialSearch);
            friendScroll = 0;
            if (searchField != null) searchField.text = searchQuery;
        }
        visible = true;
        showHelp = false;
        rebindingAction = null;
        NcTrainLink.panelOpen = true;
        NcTrainLink.probeFriends(true);
        lastSig = "";
        attachWheel();
        hideOverlayChrome();
        rebuild();
    }

    public static function close():Void {
        visible = false;
        showHelp = false;
        rebindingAction = null;
        NcTrainLink.panelOpen = false;
        detachWheel();
        if (stage != null && searchField != null && stage.focus == searchField) {
            stage.focus = null;
        }
        if (root != null && root.parent != null) {
            root.parent.removeChild(root);
        }
        lastInviteSig = "";
        lastMenuBtnSig = "";
    }

    public static function refreshIfOpen():Void {
        if (stage == null) return;
        checkAutoOpen();

        if (visible) {
            var sw = stage.stageWidth > 0 ? Std.int(stage.stageWidth) : Std.int(LOG_W);
            var sh = stage.stageHeight > 0 ? Std.int(stage.stageHeight) : Std.int(LOG_H);
            var sig = NcTrainLink.signature() + "|" + mapPage + "|" + friendScroll + "|" + searchQuery
                + "|" + (showPreMapGrid ? "1" : "0") + "|" + (showHelp ? "1" : "0") + "|" + Std.string(rebindingAction);
            if (sig != lastSig || sw != lastSw || sh != lastSh) {
                rebuild();
            } else if (root != null) {
                Layers.put(root, Layers.screens(), stage, false);
            }
            return;
        }

        updateInviteBanner();
        updateMainMenuButton();
    }

    static function checkAutoOpen():Void {
        if (autoOpenedOnce) return;
        if (Sys.getEnv("DOPAMINE_OPEN_ONLINE_TRAINING") != "1") {
            autoOpenedOnce = true;
            return;
        }
        if (isMainMenuFocused()) {
            autoOpenedOnce = true;
            Platform.log("online training: auto-opened from launcher");
            open();
        }
    }

    static var cachedHub:Dynamic = null;
    static var cachedHasFocusFn:Dynamic = null;
    static var cachedHasChildFn:Dynamic = null;
    static var cachedGrandFn:Dynamic = null;

    static function hubBlockingMainMenu(hub:Dynamic):Bool {
        if (hub == null || !port.runtime.As3.toBool(hub.isActive)) return false;
        if (hub != cachedHub) {
            cachedHub = hub;
            cachedHasFocusFn = Reflect.field(hub, "HasFocus");
            cachedHasChildFn = Reflect.field(hub, "HasChildFocus");
            cachedGrandFn = Reflect.field(hub, "IsNotInteractingWithGrandchildScreens");
        }
        var hasFocusFn = cachedHasFocusFn;
        var hasChildFn = cachedHasChildFn;
        var grandFn = cachedGrandFn;
        if (!Reflect.isFunction(hasFocusFn) && !Reflect.isFunction(hasChildFn)) {
            return true;
        }
        if (Reflect.isFunction(hasFocusFn) && port.runtime.As3.toBool(hub.HasFocus())) return true;
        if (Reflect.isFunction(hasChildFn) && port.runtime.As3.toBool(hub.HasChildFocus())) return true;
        if (Reflect.isFunction(grandFn) && !port.runtime.As3.toBool(hub.IsNotInteractingWithGrandchildScreens())) return true;
        return false;
    }

    static function isMainMenuFocused():Bool {
        if (OnlineTraining.active) return false;
        try {
            var mm:Dynamic = ScreenManager.screenMainMenu;
            if (mm == null || !port.runtime.As3.toBool(mm.isActive)) return false;
            if (hubBlockingMainMenu(ScreenManager.screenSocialHub)) return false;
            if (GameReview.isOpen() || ProfileAnalyzer.isOpen()) return false;
            return port.runtime.As3.toBool(mm.HasFocus());
        } catch (_:Dynamic) {
            return false;
        }
    }

    static function hideOverlayChrome():Void {
        if (inviteLayer != null && inviteLayer.parent != null) inviteLayer.parent.removeChild(inviteLayer);
        if (menuBtnLayer != null && menuBtnLayer.parent != null) menuBtnLayer.parent.removeChild(menuBtnLayer);
    }

    static function attachWheel():Void {
        if (wheelHooked || stage == null) return;
        wheelHooked = true;
        stage.addEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
    }

    static function detachWheel():Void {
        if (!wheelHooked || stage == null) return;
        wheelHooked = false;
        stage.removeEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
    }

    static function onWheel(e:MouseEvent):Void {
        if (!visible || showHelp || NcTrainLink.state == "running") return;
        scrollFriendsBy(e.delta > 0 ? -1 : 1);
    }

    static function scrollFriendsBy(delta:Int):Void {
        var total = filteredFriends().length;
        var maxScroll = total > MAX_VISIBLE_FRIENDS ? total - MAX_VISIBLE_FRIENDS : 0;
        var next = clampInt(friendScroll + delta, 0, maxScroll);
        if (next != friendScroll) {
            friendScroll = next;
            rebuild();
        }
    }

    static function clampInt(v:Int, lo:Int, hi:Int):Int {
        return v < lo ? lo : (v > hi ? hi : v);
    }

    static function totalMapPages():Int {
        var n = PeerTraining.maps().length;
        return n > 0 ? Std.int((n + 5) / 6) : 1;
    }

    static function stageScale():{sw:Float, sh:Float, sc:Float, ox:Float, oy:Float} {
        var sw:Float = stage != null && stage.stageWidth > 0 ? stage.stageWidth : LOG_W;
        var sh:Float = stage != null && stage.stageHeight > 0 ? stage.stageHeight : LOG_H;
        var sc = Math.min(sw / LOG_W, sh / LOG_H);
        if (sc <= 0) sc = 1.0;
        return {sw: sw, sh: sh, sc: sc, ox: (sw - LOG_W * sc) * 0.5, oy: (sh - LOG_H * sc) * 0.5};
    }

    // ------------------------------------------------------------------ Persistent Invite Card

    static function updateInviteBanner():Void {
        var inv = NcTrainLink.firstInvite();
        if (inv == null) {
            if (inviteLayer != null && inviteLayer.parent != null) {
                inviteLayer.parent.removeChild(inviteLayer);
                lastInviteSig = "";
            }
            return;
        }
        var rem = NcTrainLink.inviteRemainingSec(inv);
        var blocked = PeerTraining.notReady();
        var m = stageScale();
        var sig = inv.id + "|" + rem + "|" + Std.string(blocked) + "|" + Std.int(m.sw) + "x" + Std.int(m.sh);
        if (sig == lastInviteSig && inviteLayer != null && inviteLayer.parent != null) {
            Layers.put(inviteLayer, Layers.screens(), stage, false);
            return;
        }
        lastInviteSig = sig;
        if (inviteLayer == null) inviteLayer = new Sprite();
        while (inviteLayer.numChildren > 0) inviteLayer.removeChildAt(0);
        inviteLayer.graphics.clear();

        var bw:Float = 344.0;
        var bh:Float = blocked != null ? 118.0 : 104.0;
        var card = new Sprite();
        card.x = Math.round(m.ox + (LOG_W - bw - 18.0) * m.sc);
        card.y = Math.round(m.oy + 18.0 * m.sc);
        card.scaleX = m.sc;
        card.scaleY = m.sc;
        UiKit.panel(card.graphics, 0, 0, bw, bh, 12.0, 4.0, 0.96);

        UiKit.text(card, "2V2 TRAINING INVITE", 14, 10, 14, UiKit.CYAN, UiKit.HEAVY);
        UiKit.chip(card, rem + "s", bw - 56, 10, rem <= 7 ? UiKit.ORANGE : UiKit.YELLOW, 20.0);

        var sub = inv.name + (inv.levelName != "" ? "  ·  " + inv.levelName : "");
        var subTf = UiKit.text(card, sub, 14, 34, 13, UiKit.WHITE, UiKit.BOLD);
        UiKit.fit(subTf, bw - 28);

        if (blocked != null) {
            var bTf = UiKit.text(card, "Cannot join yet: " + blocked, 14, 56, 11.5, UiKit.YELLOW, UiKit.MEDIUM);
            UiKit.fit(bTf, bw - 28);
        }

        var btnY = bh - 38.0;
        if (blocked == null) {
            UiKit.button(card, "ACCEPT", 14, btnY, 104, 28, UiKit.CYAN, 13, function() {
                NcTrainLink.accept(inv.id);
                open();
            });
        } else {
            UiKit.button(card, "OPEN PANEL", 14, btnY, 114, 28, UiKit.WHITE, 12, function() {
                open();
            });
        }
        UiKit.button(card, "DECLINE", blocked == null ? 128 : 138, btnY, 96, 28, UiKit.WHITE, 13, function() {
            NcTrainLink.decline(inv.id);
            updateInviteBanner();
        });
        UiKit.keyCap(card, keyLabel(keyToggle), bw - 82, btnY + 5, 19);
        UiKit.text(card, "PANEL", bw - 48, btnY + 6, 11, UiKit.CAPTION, UiKit.HEAVY);

        inviteLayer.addChild(card);
        Layers.put(inviteLayer, Layers.screens(), stage, false);
    }

    // ------------------------------------------------------------------ Main Menu & Social Hub Entry Points

    static function updateMainMenuButton():Void {
        var show = isMainMenuFocused();
        if (!show) {
            if (menuBtnLayer != null && menuBtnLayer.parent != null) {
                menuBtnLayer.parent.removeChild(menuBtnLayer);
                lastMenuBtnSig = "";
            }
            return;
        }
        var m = stageScale();
        var invCount = NcTrainLink.inviteCount();
        var sig = Std.int(m.sw) + "x" + Std.int(m.sh) + "|" + keyToggle + "|" + invCount;
        if (sig == lastMenuBtnSig && menuBtnLayer != null && menuBtnLayer.parent != null) {
            Layers.put(menuBtnLayer, Layers.screens(), stage, false);
            return;
        }
        lastMenuBtnSig = sig;
        if (menuBtnLayer == null) menuBtnLayer = new Sprite();
        while (menuBtnLayer.numChildren > 0) menuBtnLayer.removeChildAt(0);
        menuBtnLayer.graphics.clear();

        var w:Float = 266.0;
        var h:Float = 40.0;
        var btn = new Sprite();
        btn.x = Math.round(m.ox + (LOG_W - w - 28.0) * m.sc);
        btn.y = Math.round(m.oy + (LOG_H - h - 78.0) * m.sc);
        btn.scaleX = m.sc;
        btn.scaleY = m.sc;
        btn.buttonMode = true;
        btn.useHandCursor = true;
        btn.mouseChildren = false;

        UiKit.plate(btn.graphics, 0, 0, w, h, invCount > 0 ? UiKit.CYAN : UiKit.WHITE, 1.0, 9.0, 3.5);
        var label = invCount > 0 ? "2V2 TRAINING (" + invCount + " INVITE)" : "2V2 ONLINE TRAINING";
        var tf = UiKit.text(btn, label, 14, 0, 14, UiKit.INK, UiKit.HEAVY);
        UiKit.fit(tf, w - 82);
        tf.y = Math.round((h - tf.height) / 2);
        var capW = UiKit.keyCap(btn, keyLabel(keyToggle), w - 66, Math.round((h - 22) / 2), 22.0);
        UiKit.keyCap(btn, "Y", w - 66 + capW + 4, Math.round((h - 22) / 2), 22.0);

        btn.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
            if (e != null && e.stopPropagation != null) e.stopPropagation();
            open();
        });
        menuBtnLayer.addChild(btn);
        Layers.put(menuBtnLayer, Layers.screens(), stage, false);
    }

    static function onDropdownBuilt(screen:Dynamic):Void {
        if (screen == null) return;
        try {
            if (!Std.isOfType(screen, HubScreenFriends)) return;
            var friends:HubScreenFriends = cast screen;
            var dd:UIDropdownMenu = friends.mDropdownMenu;
            if (dd == null) return;
            if (dd.mOptionNames != null) {
                var len = port.runtime.As3.toInt(dd.mOptionNames.length);
                for (i in 0...len) {
                    if (Std.string(port.runtime.As3.index(dd.mOptionNames, i)) == OPTION_LABEL) return;
                }
            }
            var fr:Friend = friends.mSelectedFriend;
            var targetName = fr != null && fr.mCharName != null ? StringTools.trim(Std.string(fr.mCharName)) : "";
            dd.LoadOption(OPTION_LABEL, "", function(_:Bool):Void {
                open(targetName);
            }, false, true, false);
            if (port.runtime.As3.toBool(dd.mbActive) && port.runtime.As3.toBool(dd.mbRedraw)) {
                dd.UpdateOptions();
                dd.UpdateFrame();
                dd.mbRedraw = false;
            }
        } catch (e:Dynamic) {
            Platform.log("online training dropdown: " + Std.string(e));
        }
    }

    // ------------------------------------------------------------------ Focus & Controller Helpers

    static function addFocus(
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        onActivate:Void->Void,
        ?onLeft:Void->Void,
        ?onRight:Void->Void,
        friendSlot:Int = -1
    ):Void {
        focusItems.push({
            x: x,
            y: y,
            w: w,
            h: h,
            onActivate: onActivate,
            onLeft: onLeft,
            onRight: onRight,
            friendSlot: friendSlot
        });
    }

    static function moveFocus(delta:Int):Void {
        if (focusItems.length == 0) return;
        var cur = focusItems[clampInt(focusIdx, 0, focusItems.length - 1)];
        var filtered = filteredFriends();
        if (cur.friendSlot >= 0) {
            if (delta < 0 && cur.friendSlot == 0 && friendScroll > 0) {
                friendScroll--;
                rebuild();
                return;
            }
            var maxVisible = Std.int(Math.min(MAX_VISIBLE_FRIENDS, filtered.length - friendScroll));
            if (delta > 0 && cur.friendSlot == maxVisible - 1 && friendScroll + MAX_VISIBLE_FRIENDS < filtered.length) {
                friendScroll++;
                rebuild();
                return;
            }
        }
        focusIdx = (focusIdx + delta + focusItems.length) % focusItems.length;
        drawFocusHighlight();
    }

    static function triggerSide(dir:Int):Void {
        if (focusItems.length == 0) return;
        var item = focusItems[clampInt(focusIdx, 0, focusItems.length - 1)];
        var fn = dir < 0 ? item.onLeft : item.onRight;
        if (fn != null) {
            fn();
            lastSig = "";
            rebuild();
        } else {
            moveFocus(dir);
        }
    }

    static function activateFocused():Void {
        if (focusItems.length == 0) return;
        var item = focusItems[clampInt(focusIdx, 0, focusItems.length - 1)];
        item.onActivate();
        lastSig = "";
        rebuild();
    }

    static function drawFocusHighlight():Void {
        if (focusBox == null) return;
        focusBox.graphics.clear();
        if (focusItems.length == 0) return;
        focusIdx = clampInt(focusIdx, 0, focusItems.length - 1);
        var it = focusItems[focusIdx];
        focusBox.graphics.lineStyle(2.5, UiKit.YELLOW, 0.95);
        focusBox.graphics.drawRoundRect(it.x - 2, it.y - 2, it.w + 4, it.h + 4, 7, 7);
    }

    // ------------------------------------------------------------------ Friends Filtering

    static function filteredFriends():Array<FriendInfo> {
        var all = NcTrainLink.listFriends();
        var q = StringTools.trim(searchQuery).toLowerCase();
        if (q == "") return all;
        return all.filter(f -> f.name.toLowerCase().indexOf(q) >= 0);
    }

    static var searchBg:Null<Sprite> = null;
    static var searchPlaceholder:Null<TextField> = null;
    static var restoreSearchFocus:Bool = false;

    static function ensureSearchField(box:Sprite, x:Float, y:Float, w:Float, h:Float):Void {
        if (searchBg == null) searchBg = new Sprite();
        searchBg.x = x;
        searchBg.y = y;
        box.addChild(searchBg);

        if (searchField == null) {
            searchField = new TextField();
            searchField.type = TextFieldType.INPUT;
            searchField.selectable = true;
            searchField.mouseEnabled = true;
            searchField.multiline = false;
            searchField.wordWrap = false;
            searchField.maxChars = 32;
            searchField.defaultTextFormat = new TextFormat("_sans", 13, UiKit.WHITE, false);
            searchField.text = searchQuery;
            searchField.addEventListener(Event.CHANGE, function(_:Dynamic):Void {
                searchQuery = searchField.text;
                friendScroll = 0;
                lastSig = "";
                rebuild();
            });
            searchField.addEventListener(FocusEvent.FOCUS_IN, function(_:Dynamic):Void {
                drawSearchBorder(w, h, true);
                if (searchPlaceholder != null) searchPlaceholder.visible = false;
            });
            searchField.addEventListener(FocusEvent.FOCUS_OUT, function(_:Dynamic):Void {
                drawSearchBorder(w, h, false);
                if (searchPlaceholder != null) searchPlaceholder.visible = (searchQuery == "");
            });
        }
        var isFoc = restoreSearchFocus || (stage != null && stage.focus == searchField);
        drawSearchBorder(w, h, isFoc);
        searchField.x = x + 8;
        searchField.y = y + 3;
        searchField.width = w - 16;
        searchField.height = h - 4;
        if (searchField.text != searchQuery) searchField.text = searchQuery;
        box.addChild(searchField);
        searchPlaceholder = UiKit.text(box, "Search friends...", x + 8, y + 4, 12, UiKit.DIM, UiKit.MEDIUM);
        searchPlaceholder.visible = (searchQuery == "" && !isFoc);
    }

    static function drawSearchBorder(w:Float, h:Float, focused:Bool):Void {
        if (searchBg == null) return;
        searchBg.graphics.clear();
        searchBg.graphics.beginFill(UiKit.WELL, 0.92);
        searchBg.graphics.lineStyle(1.2, focused ? UiKit.CYAN : UiKit.EDGE, focused ? 0.9 : 0.35);
        searchBg.graphics.drawRoundRect(0, 0, w, h, 5, 5);
        searchBg.graphics.endFill();
    }

    // ------------------------------------------------------------------ UI Rendering

    static function makeBtn(
        parent:Sprite,
        label:String,
        x:Float,
        y:Float,
        w:Float,
        h:Float,
        fill:Int,
        onClick:Void->Void,
        ?onLeft:Void->Void,
        ?onRight:Void->Void,
        friendSlot:Int = -1
    ):Sprite {
        var btn = new Sprite();
        btn.x = x;
        btn.y = y;
        btn.buttonMode = true;
        btn.useHandCursor = true;
        btn.mouseChildren = false;
        btn.graphics.beginFill(fill, 0.96);
        btn.graphics.lineStyle(1, UiKit.TEAL, 0.45);
        btn.graphics.drawRoundRect(0, 0, w, h, 6, 6);
        btn.graphics.endFill();
        var tf = UiKit.text(btn, label, w * 0.5, (h - 18) * 0.5, 12.5, UiKit.WHITE, UiKit.BOLD, 0, true);
        UiKit.fit(tf, w - 10);
        tf.x = (w - tf.width) * 0.5;
        btn.addEventListener(MouseEvent.CLICK, function(e:Dynamic):Void {
            if (e != null && e.stopPropagation != null) e.stopPropagation();
            onClick();
            lastSig = "";
            rebuild();
        });
        parent.addChild(btn);
        addFocus(x, y, w, h, onClick, onLeft, onRight, friendSlot);
        return btn;
    }

    static function rebuild():Void {
        if (!visible || stage == null) return;
        loadKeys();
        restoreSearchFocus = isTypingInSearch();

        var m = stageScale();
        lastSw = Std.int(m.sw);
        lastSh = Std.int(m.sh);
        lastSig = NcTrainLink.signature() + "|" + mapPage + "|" + friendScroll + "|" + searchQuery
            + "|" + (showPreMapGrid ? "1" : "0") + "|" + (showHelp ? "1" : "0") + "|" + Std.string(rebindingAction);

        if (root == null) root = new Sprite();
        while (root.numChildren > 0) root.removeChildAt(0);
        root.graphics.clear();
        focusItems = [];

        // Semi-transparent modal scrim swallowing background clicks
        root.graphics.beginFill(0x020916, 0.62);
        root.graphics.drawRect(0, 0, m.sw, m.sh);
        root.graphics.endFill();

        var box = new Sprite();
        box.scaleX = m.sc;
        box.scaleY = m.sc;
        box.x = Math.round((m.sw - PANEL_W * m.sc) * 0.5);
        box.y = Math.round((m.sh - PANEL_H * m.sc) * 0.5);
        box.graphics.beginFill(BG_COLOR, 0.96);
        box.graphics.lineStyle(2, UiKit.TEAL, 0.78);
        box.graphics.drawRoundRect(0, 0, PANEL_W, PANEL_H, 12, 12);
        box.graphics.endFill();
        root.addChild(box);

        // Header
        UiKit.text(box, "ONLINE TRAINING (2v2 P2P)", 16, 12, 18, UiKit.TEAL, UiKit.BOLD);
        makeBtn(box, showHelp ? "Back" : "Keys", PANEL_W - 182, 10, 68, 26, showHelp ? BTN_ACCENT : BTN_COLOR, function() {
            showHelp = !showHelp;
            rebindingAction = null;
        });
        makeBtn(box, "Close (" + keyLabel(keyToggle) + ")", PANEL_W - 108, 10, 92, 26, BTN_COLOR, close);

        var y:Float = 46.0;
        var st = NcTrainLink.state;
        var modeEnv = Sys.getEnv("DOPAMINE_ONLINE_MODE");
        var modeTag = (modeEnv == null || modeEnv == "") ? "official" : modeEnv;
        var statusLine = "State: " + st.toUpperCase() + "   |   Mode: " + modeTag.toUpperCase()
            + "   |   Steam: " + (NcSteam.open() ? "READY" : "UNAVAILABLE");
        UiKit.text(box, statusLine, 16, y, 12, UiKit.LIGHT, UiKit.MEDIUM, PANEL_W - 32);
        y += 22;

        if (NcTrainLink.note != "") {
            UiKit.text(box, NcTrainLink.note, 16, y, 12, UiKit.TEAL, UiKit.MEDIUM, PANEL_W - 32);
            y += 22;
        }

        if (showHelp) {
            y = renderHelpView(box, y);
        } else {
            // 2v2 Team Damage toggle
            var tdOn = TrainingSync.displayTeamDamage();
            UiKit.text(box, "2v2 Team Damage (Host + Guest vs Dummy)", 16, y + 4, 13, UiKit.WHITE, UiKit.BOLD);
            var toggleTd = function() {
                TrainingSync.setTeamDamage(!TrainingSync.displayTeamDamage());
            };
            makeBtn(box, tdOn ? "ON" : "OFF", PANEL_W - 86, y, 70, 26, tdOn ? BTN_ACCENT : BTN_COLOR, toggleTd, toggleTd, toggleTd);
            y += 34;

            if (st == "running") {
                y = renderRunningView(box, y);
            } else {
                y = renderLobbyView(box, y, st);
            }
        }

        // Bottom controller/keyboard hint bar
        UiKit.text(box, "D-Pad / Arrows: Navigate   A / Enter: Select   B / Esc: Back   Y: Keys", 16, PANEL_H - 24, 11, UiKit.DIM, UiKit.MEDIUM, PANEL_W - 32);

        focusBox = new Sprite();
        box.addChild(focusBox);
        drawFocusHighlight();

        Layers.put(root, Layers.screens(), stage, false);
        if (restoreSearchFocus && searchField != null && searchField.stage != null) {
            stage.focus = searchField;
        }
        restoreSearchFocus = false;
    }

    static function renderHelpView(box:Sprite, y:Float):Float {
        UiKit.text(box, "SHARED CONTROLS & KEYBINDS", 16, y, 14, UiKit.CYAN, UiKit.HEAVY);
        y += 24;
        UiKit.text(box, "Click a key button (or press A/Enter) then press any key to rebind. Esc cancels.", 16, y, 11.5, UiKit.LIGHT, UiKit.MEDIUM, PANEL_W - 32);
        y += 24;

        var rows:Array<{id:String, title:String, desc:String}> = [
            {id: "panel", title: "Toggle Online Training Panel", desc: "Open / close this overlay anywhere"},
            {id: "pause", title: "Shared Pause / Unpause", desc: "Pauses or resumes both peers in 2v2"},
            {id: "stepFwd", title: "Shared Frame-Step Forward", desc: "Advance 1 frame while paused"},
            {id: "stepBack", title: "Shared Frame-Step Back", desc: "Rewind 1 frame while paused"},
        ];
        for (r in rows) {
            box.graphics.beginFill(CARD_COLOR, 0.9);
            box.graphics.drawRoundRect(16, y, PANEL_W - 32, 46, 6, 6);
            box.graphics.endFill();
            UiKit.text(box, r.title, 26, y + 6, 13, UiKit.WHITE, UiKit.BOLD);
            UiKit.text(box, r.desc, 26, y + 24, 11, UiKit.CAPTION, UiKit.MEDIUM);
            var waiting = rebindingAction == r.id;
            var btnLbl = waiting ? "Press key..." : keyLabel(getBoundKey(r.id));
            makeBtn(box, btnLbl, PANEL_W - 126, y + 9, 100, 28, waiting ? BTN_ACCENT : BTN_COLOR, function() {
                rebindingAction = r.id;
            });
            y += 54;
        }

        UiKit.text(box, "Fixed Dummy Shortcuts: Ctrl+F4 (DI / Drift)   |   Shift+F4 (Recovery)", 16, y + 4, 12, UiKit.GREY, UiKit.MEDIUM, PANEL_W - 32);
        y += 28;
        makeBtn(box, "Reset Default Keys (F5-F8)", 16, y, 220, 28, BTN_DANGER, function() {
            rebindingAction = null;
            resetDefaultKeys();
        });
        return y + 38;
    }

    static function renderRunningView(box:Sprite, y:Float):Float {
        var card = new Sprite();
        card.x = 16;
        card.y = y;
        card.graphics.beginFill(CARD_COLOR, 0.95);
        card.graphics.drawRoundRect(0, 0, PANEL_W - 32, 126, 8, 8);
        card.graphics.endFill();
        box.addChild(card);

        UiKit.text(card, "Partner: " + NcTrainLink.partnerName + "   |   Map: " + PeerTraining.currentMap(), 12, 10, 13, UiKit.WHITE, UiKit.BOLD, PANEL_W - 56);
        var stats = "Ping: " + P2PSession.ping + " ms   Delay: " + P2PSession.inputDelay
            + "f   Rollbacks: " + P2PSession.rollbackCount
            + "   Desyncs: " + P2PSession.desyncCount
            + (P2PSession.peerLost ? "   [PEER LOST]" : "");
        UiKit.text(card, stats, 12, 32, 12, UiKit.LIGHT, UiKit.MEDIUM, PANEL_W - 56);
        var keysHint = "Controls: " + keyLabel(keyPause) + " Pause  |  " + keyLabel(keyStepFwd)
            + " Step+  |  " + keyLabel(keyStepBack) + " Step-";
        UiKit.text(card, keysHint, 12, 54, 11.5, UiKit.GREY, UiKit.MEDIUM, PANEL_W - 56);

        makeBtn(box, "Leave Online Training", 28, y + 84, 190, 30, BTN_DANGER, function() {
            NcTrainLink.cancel();
        });
        y += 138;

        return renderMapGrid(box, y, "Switch Map (syncs to both PCs):", true);
    }

    static function renderLobbyView(box:Sprite, y:Float, st:String):Float {
        // Pre-invite Map selector
        UiKit.text(box, "Map:", 16, y + 4, 13, UiKit.TEAL, UiKit.BOLD);
        var mapBtnW = PANEL_W - 220;
        var prevMap = function() NcTrainLink.cycleMap(-1);
        var nextMap = function() NcTrainLink.cycleMap(1);
        makeBtn(box, "<", 64, y, 28, 26, BTN_COLOR, prevMap);
        makeBtn(box, NcTrainLink.chosenMapName(), 96, y, mapBtnW, 26, CARD_COLOR, function() {
            showPreMapGrid = !showPreMapGrid;
        }, prevMap, nextMap);
        makeBtn(box, ">", 100 + mapBtnW, y, 28, 26, BTN_COLOR, nextMap);
        makeBtn(box, showPreMapGrid ? "Friends" : "Grid", PANEL_W - 86, y, 70, 26, showPreMapGrid ? BTN_ACCENT : BTN_COLOR, function() {
            showPreMapGrid = !showPreMapGrid;
        });
        y += 34;

        if (showPreMapGrid) {
            return renderMapGrid(box, y, "Pick Starting Map:", false);
        }

        // Pending invite cancel bar
        if (st == "inviting" || st == "accepting") {
            UiKit.text(box, (st == "inviting" ? "Waiting for " : "Joining ") + NcTrainLink.partnerName + "...", 16, y + 4, 13, UiKit.TEAL, UiKit.BOLD);
            makeBtn(box, "Cancel", PANEL_W - 96, y, 80, 26, BTN_DANGER, function() {
                NcTrainLink.cancel();
            });
            y += 36;
        }

        // Incoming invites with live countdown
        var invs = NcTrainLink.listInvites();
        if (invs.length > 0) {
            UiKit.text(box, "Incoming Invites", 16, y, 13, UiKit.TEAL, UiKit.BOLD);
            y += 22;
            var shownInvs = 0;
            for (inv in invs) {
                if (shownInvs >= 2) break;
                var rem = NcTrainLink.inviteRemainingSec(inv);
                var label = inv.name + (inv.levelName != "" ? " [" + inv.levelName + "]" : "") + " (" + rem + "s)";
                var t = UiKit.text(box, label, 16, y + 4, 12.5, UiKit.WHITE, UiKit.MEDIUM);
                UiKit.fit(t, PANEL_W - 210);
                makeBtn(box, "Accept", PANEL_W - 178, y, 76, 26, BTN_ACCENT, function() {
                    NcTrainLink.accept(inv.id);
                });
                makeBtn(box, "Decline", PANEL_W - 94, y, 78, 26, BTN_DANGER, function() {
                    NcTrainLink.decline(inv.id);
                });
                y += 32;
                shownInvs++;
            }
            y += 6;
        }

        // Friends header + Search bar + Scroll controls
        var friends = filteredFriends();
        var maxScroll = friends.length > MAX_VISIBLE_FRIENDS ? friends.length - MAX_VISIBLE_FRIENDS : 0;
        if (friendScroll > maxScroll) friendScroll = maxScroll;

        UiKit.text(box, "Steam Friends", 16, y + 2, 13, UiKit.TEAL, UiKit.BOLD);
        var searchW = searchQuery != "" ? 196.0 : 226.0;
        ensureSearchField(box, 128, y, searchW, 24);
        if (searchQuery != "") {
            makeBtn(box, "X", 128 + searchW + 4, y, 26, 24, BTN_COLOR, function() {
                searchQuery = "";
                if (searchField != null) searchField.text = "";
                friendScroll = 0;
            });
        }
        if (friends.length > MAX_VISIBLE_FRIENDS) {
            makeBtn(box, "^", PANEL_W - 82, y, 30, 24, BTN_COLOR, function() scrollFriendsBy(-1));
            makeBtn(box, "v", PANEL_W - 46, y, 30, 24, BTN_COLOR, function() scrollFriendsBy(1));
        } else {
            makeBtn(box, "Refresh", PANEL_W - 86, y, 70, 24, BTN_COLOR, function() {
                NcTrainLink.probeFriends(true);
            });
        }
        y += 32;

        if (friends.length == 0) {
            var hint = !NcSteam.open()
                ? "Steam P2P unavailable (launch in Official or P2P Only mode with Steam running)."
                : (searchQuery != "" ? "No Steam friends matching \"" + searchQuery + "\"." : "No online Steam friends found.");
            UiKit.text(box, hint, 16, y, 12, UiKit.GREY, UiKit.MEDIUM, PANEL_W - 32);
            return y + 32;
        }

        var start = friendScroll;
        var end = start + MAX_VISIBLE_FRIENDS;
        if (end > friends.length) end = friends.length;
        for (i in start...end) {
            var f = friends[i];
            var slot = i - start;
            var tag = f.dopamine ? " [DopamineBH]" : (f.mismatch ? " [Old Version]" : (f.playing ? " [Brawlhalla]" : " [Online]"));
            var col = f.dopamine ? UiKit.CYAN : (f.mismatch ? UiKit.ORANGE : (f.playing ? UiKit.WHITE : UiKit.LIGHT));
            var tf = UiKit.text(box, f.name + tag, 16, y + 4, 12.5, col, f.dopamine ? UiKit.BOLD : UiKit.MEDIUM);
            UiKit.fit(tf, PANEL_W - 122);
            if (st == "idle") {
                makeBtn(box, "Invite", PANEL_W - 96, y, 80, 26, f.dopamine || f.playing ? BTN_ACCENT : BTN_COLOR, function() {
                    NcTrainLink.invite(f.id, f.name);
                }, null, null, slot);
            }
            y += 32;
        }
        if (friends.length > MAX_VISIBLE_FRIENDS) {
            var rangeTxt = "Showing " + (start + 1) + "-" + end + " of " + friends.length + " (scroll / PgUp-PgDn)";
            UiKit.text(box, rangeTxt, 16, y + 2, 11, UiKit.DIM, UiKit.MEDIUM);
            y += 20;
        }
        return y;
    }

    static function renderMapGrid(box:Sprite, y:Float, title:String, isRunning:Bool):Float {
        UiKit.text(box, title, 16, y, 13, UiKit.TEAL, UiKit.BOLD);
        var allMaps = PeerTraining.maps();
        var perPage = 6;
        var totalPages = allMaps.length > 0 ? Std.int((allMaps.length + perPage - 1) / perPage) : 1;
        if (mapPage >= totalPages) mapPage = 0;
        makeBtn(box, "<", PANEL_W - 84, y - 2, 30, 22, BTN_COLOR, function() {
            mapPage = (mapPage - 1 + totalPages) % totalPages;
        });
        makeBtn(box, ">", PANEL_W - 46, y - 2, 30, 22, BTN_COLOR, function() {
            mapPage = (mapPage + 1) % totalPages;
        });
        y += 28;
        var start = mapPage * perPage;
        var end = start + perPage;
        if (end > allMaps.length) end = allMaps.length;
        var colW = (PANEL_W - 44) * 0.5;
        var curId = NcTrainLink.chosenLevelId();
        for (i in start...end) {
            var idx = i - start;
            var col = idx % 2;
            var row = Std.int(idx / 2);
            var lv = allMaps[i];
            var selected = lv.id == curId;
            makeBtn(box, lv.name, 16 + col * (colW + 12), y + row * 34, colW, 28, selected ? BTN_ACCENT : BTN_COLOR, function() {
                NcTrainLink.selectMap(lv.id);
                if (isRunning) close() else showPreMapGrid = false;
            });
        }
        return y + 110;
    }
}
