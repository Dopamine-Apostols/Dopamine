package bh.platform;

import bh.platform.ProfileStats;
import flash.display.Stage;

/**
 * Controller for the Profile Analyzer:
 * - Injects "Analyze Profile" into player dropdowns across Social Hub (Room, Friends, Clan) and ScreenParty.
 * - Resolves the selected player's Brawlhalla ID and display name without FFDec identifiers.
 * - Routes mouse, keyboard, and controller input when the ProfilePanel modal is open.
 */
class ProfileAnalyzer {
    static inline var OPTION_LABEL = "Analyze Profile";

    static var stage:Null<Stage> = null;
    static var panel:ProfilePanel = new ProfilePanel();
    static var generation:Int = 0;
    static var currentUserId:Int = 0;
    static var currentName:String = "";
    static var currentCore:Dynamic = null;

    public static function init():Void {
        Hooks.gameCreated.add(function(main:Dynamic):Void {
            if (main != null) stage = main.stage;
        });
        Hooks.dropdownBuilt.add(onDropdownBuilt);
        Hooks.keyDown.add(onKeyDown);
        Hooks.uiInput.add(onUiInput);
        Hooks.matchStarted.add(function():Void close());
        Hooks.frameStarting.add(onFrame);
    }

    public static function isOpen():Bool {
        return panel.isOpen;
    }

    public static function close():Void {
        if (!panel.isOpen) return;
        generation++;
        panel.close();
    }

    public static function openFor(userId:Int, name:String, core:Dynamic = null, forceRefresh:Bool = false):Void {
        if (stage == null || userId <= 0) return;
        var ticket = ++generation;
        currentUserId = userId;
        currentName = name != null ? StringTools.trim(name) : "";
        currentCore = core;

        var initial = new ProfileData(userId, currentName);
        if (core != null && port.runtime.As3.toInt(core.mUncappedVelocityY) == userId) {
            ProfileStats.seedLocalPlayer(initial, core);
            LocalLegends.apply(initial, core);
        }
        panel.open(initial, stage, close, refresh);

        ProfileStats.fetchProfile(userId, currentName, forceRefresh, function(updated:ProfileData):Void {
            if (ticket != generation || !panel.isOpen) return;
            if (core != null && port.runtime.As3.toInt(core.mUncappedVelocityY) == userId) {
                ProfileStats.seedLocalPlayer(updated, core);
                LocalLegends.apply(updated, core);
            }
            panel.update(updated);
        });
    }

    static function refresh():Void {
        if (!panel.isOpen || currentUserId <= 0) return;
        openFor(currentUserId, currentName, currentCore, true);
    }

    static function onFrame():Void {
        if (panel.isOpen) panel.tick();
    }

    static function onDropdownBuilt(screen:Dynamic):Void {
        if (screen == null) return;
        try {
            var isTargetScreen = Std.isOfType(screen, HubScreenLobby)
                || Std.isOfType(screen, HubScreenFriends)
                || Std.isOfType(screen, HubScreenClan)
                || Std.isOfType(screen, ScreenParty);
            if (!isTargetScreen) return;

            var dd:UIDropdownMenu = screen.mDropdownMenu;
            if (dd == null) return;

            var target = resolveTarget(screen);
            if (target == null || target.userId <= 0) return;

            // Idempotent: avoid adding duplicates if OnRefreshScreen or fast path runs
            if (dd.mOptionNames != null) {
                var len = port.runtime.As3.toInt(dd.mOptionNames.length);
                for (i in 0...len) {
                    if (Std.string(port.runtime.As3.index(dd.mOptionNames, i)) == OPTION_LABEL) {
                        return;
                    }
                }
            }

            dd.LoadOption(OPTION_LABEL, "", function(_:Bool):Void {
                onAnalyzeClicked(screen);
            }, false, true, false);

            if (port.runtime.As3.toBool(dd.mbActive) && port.runtime.As3.toBool(dd.mbRedraw)) {
                dd.UpdateOptions();
                dd.UpdateFrame();
                dd.mbRedraw = false;
            }
        } catch (e:Dynamic) {
            Platform.log("profile analyzer dropdown: " + Std.string(e));
        }
    }

    static function onAnalyzeClicked(screen:Dynamic):Void {
        var target = resolveTarget(screen);
        if (target == null || target.userId <= 0) return;
        var core:Dynamic = null;
        try core = screen.owner catch (_:Dynamic) {}
        openFor(target.userId, target.name, core, false);
    }

    static function resolveTarget(screen:Dynamic):Null<{userId:Int, name:String}> {
        if (screen == null) return null;
        try {
            if (Std.isOfType(screen, HubScreenLobby)) {
                var lobby:HubScreenLobby = cast screen;
                var user:SocialPerson = lobby.GetSelectedUser();
                if (user == null) return null;
                var uid = port.runtime.As3.toInt(user.mUncappedVelocityY);
                if (uid <= 0) return null;
                return {userId: uid, name: extractCharName(user)};
            }
            if (Std.isOfType(screen, HubScreenFriends)) {
                var friends:HubScreenFriends = cast screen;
                var fr:Friend = friends.mSelectedFriend;
                if (fr == null) return null;
                var uid = port.runtime.As3.toInt(fr.mUncappedVelocityY);
                if (uid <= 0) return null;
                var nm = fr.mCharName != null ? StringTools.trim(Std.string(fr.mCharName)) : "";
                return {userId: uid, name: nm};
            }
            if (Std.isOfType(screen, HubScreenClan)) {
                var clan:HubScreenClan = cast screen;
                var cm:ClanMemberData = clan.GetSelectedUser();
                if (cm == null) return null;
                var uid = port.runtime.As3.toInt(cm.mUncappedVelocityY);
                if (uid <= 0) return null;
                var nm = cm.mUserName != null ? StringTools.trim(Std.string(cm.mUserName)) : "";
                return {userId: uid, name: nm};
            }
            if (Std.isOfType(screen, ScreenParty)) {
                var party:ScreenParty = cast screen;
                var core = party.owner;
                if (core == null || core.mCustomGameData == null) return null;
                var player:CustomGamePlayer = core.mCustomGameData.GetPlayerAtPlayerIndex(party.mCursorLocation);
                if (player == null || !port.runtime.As3.toBool(player.IsAHuman())) return null;
                var uid = port.runtime.As3.toInt(player.mUncappedVelocityY);
                if (uid <= 0) return null;
                return {userId: uid, name: extractCharName(player)};
            }
        } catch (_:Dynamic) {}
        return null;
    }

    /** Reflects over `obj` for the player's name struct (`mCharName`, excluding `clanName`) with zero FFDec IDs. */
    static function extractCharName(obj:Dynamic):String {
        if (obj == null) return "";
        try {
            var cls = Type.getClass(obj);
            var names = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(obj);
            for (name in names) {
                if (name == "clanName") continue;
                var val:Dynamic = Reflect.field(obj, name);
                if (val == null || Reflect.isFunction(val)) continue;
                var raw:Dynamic = Reflect.field(val, "mCharName");
                if (raw != null) {
                    var s = StringTools.trim(Std.string(raw));
                    if (s != "") return s;
                }
            }
        } catch (_:Dynamic) {}
        return "";
    }

    static function onKeyDown(event:Dynamic):Bool {
        if (!panel.isOpen) return false;
        if (event == null) return true;
        var code = port.runtime.As3.toUInt(event.keyCode);
        switch (code) {
            case 27: // Esc
                close();
            case 49, 50, 51, 52, 53, 54: // 1 - 6
                panel.setTab(Std.int(code) - 49);
            case 9: // Tab / Shift+Tab
                if (port.runtime.As3.toBool(event.shiftKey)) panel.prevTab() else panel.nextTab();
            case 81, 219: // Q or [
                panel.prevTab();
            case 69, 221: // E or ]
                panel.nextTab();
            case 37, 33: // Left / PageUp
                if (panel.isPagedTab()) panel.prevPage() else panel.prevTab();
            case 39, 34: // Right / PageDown
                if (panel.isPagedTab()) panel.nextPage() else panel.nextTab();
            case 38: // Up
                panel.prevPage();
            case 40: // Down
                panel.nextPage();
            case 83: // S
                panel.cycleSort();
            case 68: // D
                panel.toggleSortDir();
            case 82: // R
                refresh();
            default:
        }
        return true;
    }

    static function onUiInput(code:Int):Bool {
        if (!panel.isOpen) return false;
        switch (code) {
            case 18, 19: // Back / B / Circle
                close();
            case 24, 26, 56: // LB / L1
                panel.prevTab();
            case 25, 27, 57: // RB / R1
                panel.nextTab();
            case 1: // D-Pad Left
                if (panel.isPagedTab()) panel.prevPage() else panel.prevTab();
            case 2: // D-Pad Right
                if (panel.isPagedTab()) panel.nextPage() else panel.nextTab();
            case 4: // D-Pad Up
                panel.prevPage();
            case 5: // D-Pad Down
                panel.nextPage();
            case 20: // X / Square: the footer's "X SORT" hint
                panel.cycleSort();
            case 6, 11, 17, 23: // A / Cross / Confirm
                panel.toggleSortDir();
            case 21: // Y / Triangle
                refresh();
            default:
        }
        return true;
    }
}
