import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTrainingPanel;
import port.runtime.NcSteam;
import port.runtime.NcTrainLink;

class TestOnlineTrainingUxMain {
    static function assert(cond:Bool, msg:String):Void {
        if (!cond) throw "ASSERT FAILED: " + msg;
    }

    static function main():Void {
        port.runtime.services.Launch.dir = __STORAGE_DIR__;
        var nowMs = 10000.0;
        NcTrainLink.clockMs = function() return nowMs;

        var stage = new flash.display.Stage();
        OnlineTrainingPanel.init();
        Hooks.gameCreated.fire1({stage: stage});

        // Populate 8 Steam friends (non-Dopamine playing, online, and DopamineBH peers)
        NcSteam.friendList = [
            {id: "101", name: "ZedOnline", playing: false, online: true},
            {id: "102", name: "AlphaVanilla", playing: true, online: true},
            {id: "103", name: "BetaDopamine", playing: true, online: true},
            {id: "104", name: "CharlieOld", playing: true, online: true},
            {id: "105", name: "DeltaVanilla", playing: true, online: true},
            {id: "106", name: "EchoOnline", playing: false, online: true},
            {id: "107", name: "FoxtrotOnline", playing: false, online: true},
            {id: "108", name: "GolfDopamine", playing: true, online: true}
        ];

        // 1. Open panel -> sends unreliable presence ping to playing friends
        OnlineTrainingPanel.open();
        NcTrainLink.tick();
        var pingTargets = [for (s in NcSteam.sent) if (s.msg.indexOf('"ping"') >= 0 && !s.reliable) s.id];
        assert(pingTargets.indexOf("103") >= 0 && pingTargets.indexOf("102") >= 0, "playing friends are pinged unreliably");
        assert(pingTargets.indexOf("101") < 0, "non-Brawlhalla online friends are not pinged");

        // 2. Receive pong from 103 & 108, and old protocol pong from 104
        NcSteam.inbox.push({from: "103", data: haxe.io.Bytes.ofString('{"t":"pong","v":3}')});
        NcSteam.inbox.push({from: "108", data: haxe.io.Bytes.ofString('{"t":"pong","v":3}')});
        NcSteam.inbox.push({from: "104", data: haxe.io.Bytes.ofString('{"t":"pong","v":2}')});
        NcTrainLink.tick();

        var friends = NcTrainLink.listFriends();
        assert(friends[0].id == "103" && friends[0].dopamine, "DopamineBH friends sorted alphabetically first");
        assert(friends[1].id == "108" && friends[1].dopamine, "Second DopamineBH friend sorted second");
        assert(friends[2].id == "102" && friends[2].playing && !friends[2].dopamine, "Vanilla Brawlhalla friends come next");
        var oldPeer = friends.filter(f -> f.id == "104")[0];
        assert(oldPeer.mismatch && !oldPeer.dopamine, "Old protocol version marked as mismatch");

        // 3. Inviting non-DopamineBH friend times out in < 5s (at > 4000ms) with clear message
        NcTrainLink.invite("102", "AlphaVanilla");
        assert(NcTrainLink.state == "inviting", "entered inviting state");
        nowMs += 4100.0;
        NcTrainLink.tick();
        assert(NcTrainLink.state == "idle", "timed out non-DopamineBH invite in < 5s");
        assert(NcTrainLink.note.indexOf("not running DopamineBH") >= 0, "clear non-DopamineBH error message");

        // 4. Inviting confirmed DopamineBH friend keeps waiting past 4.1s (up to 30s) & carries pre-selected map
        NcTrainLink.cycleMap(1); // Demon Island (102)
        assert(NcTrainLink.chosenLevelId() == 102, "pre-invite map cycled to 102");
        NcSteam.sent = [];
        NcTrainLink.invite("103", "BetaDopamine");
        var invMsg = NcSteam.sent.filter(s -> s.msg.indexOf('"invite"') >= 0)[0].msg;
        assert(invMsg.indexOf('"level":102') >= 0 && invMsg.indexOf("Demon Island") >= 0, "invite payload carries pre-selected map");
        nowMs += 10000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.state == "inviting", "acked/DopamineBH peer does not premature-timeout at 4s");
        NcTrainLink.cancel();

        // 5. Incoming invite countdown + persistent notification when panel is closed
        OnlineTrainingPanel.close();
        NcSteam.inbox.push({from: "108", data: haxe.io.Bytes.ofString('{"t":"invite","name":"GolfDopamine","level":103,"levelName":"Mammoth Fortress","v":3}')});
        NcTrainLink.tick();
        var invs = NcTrainLink.listInvites();
        assert(invs.length == 1 && invs[0].level == 103, "incoming invite stored with map");
        assert(NcTrainLink.inviteRemainingSec(invs[0]) == 30, "initial countdown is 30s");
        nowMs += 10000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.inviteRemainingSec(NcTrainLink.listInvites()[0]) == 20, "countdown decrements to 20s");
        nowMs += 21000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.listInvites().length == 0, "invite expires after 30s");

        // 6. Controller routing: Y on Main Menu opens panel, Back closes panel, swallows uiInput while open
        assert(Hooks.uiInput.fireUntilHandled1(21), "Y on Main Menu opens OnlineTrainingPanel");
        assert(NcTrainLink.panelOpen, "panel marked open");
        assert(Hooks.uiInput.fireUntilHandled1(4), "D-Pad Up swallowed while panel open");
        // Search filter + scrolling with 8 friends (MAX_VISIBLE_FRIENDS = 5)
        OnlineTrainingPanel.open("Online");
        var filtered = @:privateAccess OnlineTrainingPanel.filteredFriends();
        assert(filtered.length == 3, "search 'Online' filters 8 friends down to 3");
        OnlineTrainingPanel.open("");
        assert(@:privateAccess OnlineTrainingPanel.filteredFriends().length == 8, "clearing search restores all 8 friends");
        Hooks.uiInput.fireUntilHandled1(25); // RB scrolls down
        assert(@:privateAccess OnlineTrainingPanel.friendScroll > 0, "RB scrolls friend list down");
        assert(Hooks.uiInput.fireUntilHandled1(18), "Back closes panel");
        assert(!NcTrainLink.panelOpen, "panel closed via controller Back");

        // 7. Social Hub Friends dropdown injects 2v2 Online Training option
        var hubFriends = new HubScreenFriends();
        hubFriends.mSelectedFriend.mCharName = "BetaDopamine";
        Hooks.dropdownBuilt.fire1(hubFriends);
        assert(hubFriends.mDropdownMenu.mOptionNames.indexOf("2v2 Online Training") >= 0, "Social Hub dropdown includes 2v2 Online Training");

        // 8. Rebindable keys persisted in ModSettings & routed during active TrainingSync
        assert(OnlineTrainingPanel.setBoundKey("pause", 80), "rebound pause to P (80)");
        assert(OnlineTrainingPanel.keyLabel(80) == "P", "keyLabel formats P");
        bh.platform.net.TrainingSync.usable = true;
        assert(Hooks.keyDown.fireUntilHandled1({keyCode: 80, ctrlKey: false, altKey: false}), "custom pause key triggers TrainingSync");
        assert(bh.platform.net.TrainingSync.pauseCalls.length == 1 && bh.platform.net.TrainingSync.pauseCalls[0] == "F7", "custom pause routes to CMD_PAUSE");
        OnlineTrainingPanel.resetDefaultKeys();
        assert(OnlineTrainingPanel.getBoundKey("pause") == 118, "resetDefaultKeys restores F7");

        // 9. Online Main Menu always has ScreenSocialHub.isActive == true; focus stays open unless hub owns it
        @:privateAccess OnlineTrainingPanel.autoOpenedOnce = false;
        ScreenManager.screenSocialHub = {
            isActive: true,
            HasFocus: function() return false,
            HasChildFocus: function() return false,
            IsNotInteractingWithGrandchildScreens: function() return true
        };
        assert(@:privateAccess OnlineTrainingPanel.isMainMenuFocused(), "Main Menu remains focused when SocialHub corner bar is passive");
        OnlineTrainingPanel.refreshIfOpen();
        assert(NcTrainLink.panelOpen, "DOPAMINE_OPEN_ONLINE_TRAINING=1 auto-opens panel once Main Menu is focused");
        OnlineTrainingPanel.close();
        OnlineTrainingPanel.refreshIfOpen();
        assert(@:privateAccess OnlineTrainingPanel.menuBtnLayer != null && @:privateAccess OnlineTrainingPanel.menuBtnLayer.parent != null, "Main Menu entry button is mounted when panel is closed");

        ScreenManager.screenSocialHub = {
            isActive: true,
            HasFocus: function() return false,
            HasChildFocus: function() return true,
            IsNotInteractingWithGrandchildScreens: function() return true
        };
        assert(!@:privateAccess OnlineTrainingPanel.isMainMenuFocused(), "SocialHub child focus blocks Main Menu overlay button");
    }
}
