package bh.platform;

import bh.platform.net.P2PSession;
import bh.platform.net.PeerTraining;
import bh.platform.net.TrainingSync;
import flash.display.Sprite;
import flash.display.Stage;
import flash.events.MouseEvent;
import port.runtime.NcSteam;
import port.runtime.NcTrainLink;

class OnlineTrainingPanel {
    public static inline var KEY_TOGGLE:UInt = 119; // F8
    static inline var PANEL_W:Float = 460.0;
    static inline var PANEL_H:Float = 500.0;
    static inline var BG_COLOR:Int = 0x0B1520;
    static inline var CARD_COLOR:Int = 0x132334;
    static inline var BTN_COLOR:Int = 0x1E3A52;
    static inline var BTN_ACCENT:Int = 0x246B64;
    static inline var BTN_DANGER:Int = 0x7A2732;

    static var stage:Null<Stage> = null;
    static var root:Null<Sprite> = null;
    static var visible:Bool = false;
    static var lastSig:String = "";
    static var mapPage:Int = 0;

    public static function init():Void {
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.keyDown.add(onKey);
    }

    static function onKey(event:Dynamic):Bool {
        if (event == null) return false;
        var code = port.runtime.As3.toUInt(event.keyCode);
        if (code == KEY_TOGGLE && !event.ctrlKey && !event.altKey) {
            toggle();
            return true;
        }
        if (visible && code == 27) { // Esc closes overlay
            close();
            return true;
        }
        return false;
    }

    public static function toggle():Void {
        if (visible) close() else open();
    }

    public static function open():Void {
        visible = true;
        lastSig = "";
        rebuild();
    }

    public static function close():Void {
        visible = false;
        if (root != null && root.parent != null) {
            root.parent.removeChild(root);
        }
    }

    public static function refreshIfOpen():Void {
        if (!visible) return;
        var sig = NcTrainLink.signature() + "|" + mapPage;
        if (sig != lastSig) rebuild();
    }

    static function makeBtn(parent:Sprite, label:String, x:Float, y:Float, w:Float, h:Float, fill:Int, onClick:Void->Void):Sprite {
        var btn = new Sprite();
        btn.x = x;
        btn.y = y;
        btn.buttonMode = true;
        btn.useHandCursor = true;
        btn.graphics.beginFill(fill, 0.96);
        btn.graphics.lineStyle(1, UiKit.TEAL, 0.45);
        btn.graphics.drawRoundRect(0, 0, w, h, 6, 6);
        btn.graphics.endFill();
        var tf = UiKit.text(btn, label, w * 0.5, (h - 18) * 0.5, 13, UiKit.WHITE, UiKit.BOLD, 0, true);
        UiKit.fit(tf, w - 12);
        tf.x = (w - tf.width) * 0.5;
        btn.addEventListener(MouseEvent.CLICK, function(_:Dynamic):Void {
            onClick();
            lastSig = "";
            rebuild();
        });
        parent.addChild(btn);
        return btn;
    }

    static function rebuild():Void {
        if (!visible || stage == null) return;
        lastSig = NcTrainLink.signature() + "|" + mapPage;

        if (root == null) root = new Sprite();
        while (root.numChildren > 0) root.removeChildAt(0);
        root.graphics.clear();

        var sw:Float = stage.stageWidth > 0 ? stage.stageWidth : 1280.0;
        var sh:Float = stage.stageHeight > 0 ? stage.stageHeight : 720.0;
        var px:Float = (sw - PANEL_W) * 0.5;
        var py:Float = (sh - PANEL_H) * 0.5;

        var box = new Sprite();
        box.x = px;
        box.y = py;
        box.graphics.beginFill(BG_COLOR, 0.94);
        box.graphics.lineStyle(2, UiKit.TEAL, 0.75);
        box.graphics.drawRoundRect(0, 0, PANEL_W, PANEL_H, 10, 10);
        box.graphics.endFill();
        root.addChild(box);

        // Header
        UiKit.text(box, "ONLINE TRAINING (2v2 P2P)", 16, 12, 18, UiKit.TEAL, UiKit.BOLD);
        makeBtn(box, "Close (F8)", PANEL_W - 104, 10, 88, 26, BTN_COLOR, close);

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

        // 2v2 Team Damage toggle
        var tdOn = TrainingSync.displayTeamDamage();
        UiKit.text(box, "2v2 Team Damage (Host + Guest vs Dummy)", 16, y + 4, 13, UiKit.WHITE, UiKit.BOLD);
        makeBtn(box, tdOn ? "ON" : "OFF", PANEL_W - 86, y, 70, 26, tdOn ? BTN_ACCENT : BTN_COLOR, function() {
            TrainingSync.setTeamDamage(!TrainingSync.displayTeamDamage());
        });
        y += 38;

        // Active Session panel
        if (st == "running") {
            var card = new Sprite();
            card.x = 16;
            card.y = y;
            card.graphics.beginFill(CARD_COLOR, 0.95);
            card.graphics.drawRoundRect(0, 0, PANEL_W - 32, 134, 8, 8);
            card.graphics.endFill();
            box.addChild(card);

            UiKit.text(card, "Partner: " + NcTrainLink.partnerName + "   |   Map: " + PeerTraining.currentMap(), 12, 10, 13, UiKit.WHITE, UiKit.BOLD, PANEL_W - 56);
            var stats = "Ping: " + P2PSession.ping + " ms   Delay: " + P2PSession.inputDelay
                + "f   Rollbacks: " + P2PSession.rollbackCount
                + "   Desyncs: " + P2PSession.desyncCount
                + (P2PSession.peerLost ? "   [PEER LOST]" : "");
            UiKit.text(card, stats, 12, 32, 12, UiKit.LIGHT, UiKit.MEDIUM, PANEL_W - 56);
            UiKit.text(card, "Shared Controls: F7 Pause  |  F6 Step+  |  F5 Step-", 12, 54, 11.5, UiKit.GREY, UiKit.MEDIUM, PANEL_W - 56);

            makeBtn(card, "Leave Online Training", 12, 92, 180, 30, BTN_DANGER, function() {
                NcTrainLink.cancel();
            });
            y += 146;

            // Map switcher
            UiKit.text(box, "Switch Map (syncs to both PCs):", 16, y, 13, UiKit.TEAL, UiKit.BOLD);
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
            for (i in start...end) {
                var idx = i - start;
                var col = idx % 2;
                var row = Std.int(idx / 2);
                var lv = allMaps[i];
                makeBtn(box, lv.name, 16 + col * (colW + 12), y + row * 34, colW, 28, BTN_COLOR, function() {
                    NcTrainLink.pickMap(lv.id);
                    close();
                });
            }
        } else {
            // Pending invite cancel bar
            if (st == "inviting" || st == "accepting") {
                UiKit.text(box, (st == "inviting" ? "Waiting for " : "Joining ") + NcTrainLink.partnerName + "...", 16, y + 4, 13, UiKit.TEAL, UiKit.BOLD);
                makeBtn(box, "Cancel", PANEL_W - 96, y, 80, 26, BTN_DANGER, function() {
                    NcTrainLink.cancel();
                });
                y += 38;
            }

            // Incoming invites
            var invs = NcTrainLink.listInvites();
            if (invs.length > 0) {
                UiKit.text(box, "Incoming Invites", 16, y, 13, UiKit.TEAL, UiKit.BOLD);
                y += 22;
                for (inv in invs) {
                    if (y > PANEL_H - 60) break;
                    var t = UiKit.text(box, inv.name, 16, y + 4, 13, UiKit.WHITE, UiKit.MEDIUM);
                    UiKit.fit(t, PANEL_W - 210);
                    makeBtn(box, "Accept", PANEL_W - 178, y, 76, 26, BTN_ACCENT, function() {
                        NcTrainLink.accept(inv.id);
                    });
                    makeBtn(box, "Decline", PANEL_W - 94, y, 78, 26, BTN_DANGER, function() {
                        NcTrainLink.decline(inv.id);
                    });
                    y += 32;
                }
                y += 6;
            }

            // Steam Friends list
            UiKit.text(box, "Steam Friends", 16, y, 13, UiKit.TEAL, UiKit.BOLD);
            y += 24;
            var friends = NcTrainLink.listFriends();
            if (friends.length == 0) {
                var hint = NcSteam.open()
                    ? "No online Steam friends found."
                    : "Steam P2P unavailable (launch in Official or P2P Only mode with Steam running).";
                UiKit.text(box, hint, 16, y, 12, UiKit.GREY, UiKit.MEDIUM, PANEL_W - 32);
            } else {
                for (f in friends) {
                    if (y > PANEL_H - 42) break;
                    var tag = f.playing ? " [Brawlhalla]" : " [Online]";
                    var tf = UiKit.text(box, f.name + tag, 16, y + 4, 13, f.playing ? UiKit.WHITE : UiKit.LIGHT, UiKit.MEDIUM);
                    UiKit.fit(tf, PANEL_W - 130);
                    if (st == "idle") {
                        makeBtn(box, "Invite", PANEL_W - 96, y, 80, 26, f.playing ? BTN_ACCENT : BTN_COLOR, function() {
                            NcTrainLink.invite(f.id, f.name);
                        });
                    }
                    y += 32;
                }
            }
        }

        Layers.put(root, Layers.screens(), stage, false);
    }
}
