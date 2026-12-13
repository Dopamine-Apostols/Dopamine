package bh.mods.discordpresence;

import bh.platform.CrossoverToggle;
import bh.platform.Hooks;
import bh.platform.InputDisplay;
import bh.platform.ModSettings;
import bh.platform.Platform;
import bh.platform.RankedPreview;
import bh.platform.ReplayCoachOverlay;
import flash.events.MouseEvent;
import flash.net.SharedObject;

class DiscordPresenceMod {
    public static inline var PREF_ENABLED = "bhDiscordPresence";
    public static inline var ART_URL = "https://api.saorax.com/game/";

    static var loaded = false;
    public static var enabled:Bool = true;
    static var matchStartedAt:Int = 0;
    static var queueStartedAt:Int = 0;
    static var mapUrls:Map<String, String> = new Map();

    static final ART_KEYS:Map<String, Bool> = [
        "legend_3" => true, "legend_4" => true, "legend_5" => true, "legend_6" => true, "legend_7" => true,
        "legend_8" => true, "legend_9" => true, "legend_10" => true, "legend_11" => true, "legend_12" => true,
        "legend_13" => true, "legend_14" => true, "legend_15" => true, "legend_16" => true, "legend_17" => true,
        "legend_18" => true, "legend_19" => true, "legend_20" => true, "legend_21" => true, "legend_22" => true,
        "legend_23" => true, "legend_24" => true, "legend_25" => true, "legend_26" => true, "legend_27" => true,
        "legend_28" => true, "legend_29" => true, "legend_30" => true, "legend_31" => true, "legend_32" => true,
        "legend_33" => true, "legend_34" => true, "legend_35" => true, "legend_36" => true, "legend_37" => true,
        "legend_38" => true, "legend_39" => true, "legend_40" => true, "legend_41" => true, "legend_42" => true,
        "legend_43" => true, "legend_44" => true, "legend_45" => true, "legend_46" => true, "legend_47" => true,
        "legend_48" => true, "legend_49" => true, "legend_50" => true, "legend_51" => true, "legend_52" => true,
        "legend_53" => true, "legend_54" => true, "legend_55" => true, "legend_56" => true, "legend_57" => true,
        "legend_58" => true, "legend_59" => true, "legend_60" => true, "legend_61" => true, "legend_62" => true,
        "legend_63" => true, "legend_64" => true, "legend_65" => true, "legend_66" => true, "legend_67" => true,
        "legend_68" => true, "legend_69" => true, "legend_70" => true, "legend_71" => true, "legend_72" => true,
        "map_1" => true, "map_2" => true, "map_3" => true, "map_6" => true, "map_7" => true, "map_8" => true,
        "map_10" => true, "map_11" => true, "map_12" => true, "map_15" => true, "map_16" => true, "map_17" => true,
        "map_18" => true, "map_19" => true, "map_20" => true, "map_22" => true, "map_24" => true, "map_25" => true,
        "map_26" => true, "map_28" => true, "map_29" => true, "map_31" => true, "map_33" => true, "map_35" => true,
        "map_39" => true, "map_40" => true, "map_42" => true, "map_43" => true, "map_46" => true, "map_47" => true,
        "map_55" => true, "map_56" => true, "map_57" => true, "map_58" => true, "map_59" => true, "map_62" => true,
        "map_63" => true, "map_64" => true, "map_65" => true, "map_70" => true, "map_73" => true, "map_74" => true,
        "map_75" => true, "map_76" => true, "map_81" => true, "map_84" => true, "map_89" => true, "map_90" => true,
        "map_91" => true, "map_94" => true, "map_95" => true, "map_99" => true, "map_100" => true, "map_105" => true,
        "map_112" => true, "map_115" => true, "map_123" => true, "map_124" => true, "map_127" => true, "map_128" => true,
        "map_129" => true, "map_130" => true, "map_131" => true, "map_132" => true, "map_135" => true, "map_136" => true,
        "map_137" => true, "map_138" => true, "map_139" => true, "map_140" => true, "map_141" => true, "map_143" => true,
        "map_144" => true, "map_146" => true, "map_150" => true, "map_151" => true, "map_152" => true, "map_153" => true,
        "map_154" => true, "map_174" => true, "map_175" => true, "map_177" => true, "map_178" => true, "map_180" => true,
        "map_184" => true, "map_185" => true, "map_186" => true, "map_187" => true, "map_188" => true, "map_190" => true,
        "map_191" => true, "map_210" => true, "map_211" => true, "map_212" => true, "map_216" => true, "map_217" => true,
        "map_220" => true, "map_221" => true, "map_222" => true, "map_223" => true, "map_226" => true, "map_227" => true,
        "map_229" => true, "map_231" => true, "map_232" => true, "map_233" => true, "map_234" => true, "map_235" => true,
        "map_236" => true, "map_237" => true, "map_238" => true, "map_242" => true, "map_246" => true, "map_249" => true,
        "map_250" => true, "map_251" => true, "map_252" => true, "map_253" => true, "map_254" => true, "map_255" => true,
        "map_258" => true, "map_266" => true, "map_269" => true, "map_271" => true
    ];

    public static function register():Void {
        Hooks.settingsAttached.add(onSettingsAttached);
        onSettingsAttached(GameApp.savedGameData);
        enabled = readPreference(PREF_ENABLED, true);
        Hooks.stringsLoaded.add(addStrings);
        if (Class_262.var_6082 != null) addStrings(Class_262.var_6082);
        Hooks.screenCreated.add(addSettings);
        Hooks.matchStarted.add(function():Void {
            matchStartedAt = now();
            port.runtime.NcPresence.notifyChanged();
        });
        Hooks.matchEnded.add(function(_:UInt):Void {
            matchStartedAt = 0;
            port.runtime.NcPresence.notifyChanged();
        });
        Hooks.gameCreated.add(function(_:Dynamic):Void {
            port.runtime.NcPresence.notifyChanged();
        });
    }

    static function onSettingsAttached(value:Dynamic):Void {
        if (loaded || value == null || value != GameApp.savedGameData) return;
        loaded = true;
        enabled = readPreference(PREF_ENABLED, true);
        port.runtime.NcPresence.notifyChanged();
    }

    static function readPreference(key:String, fallback:Bool):Bool {
        try {
            var store:SharedObject = GameApp.savedGameData;
            if (store != null && store.data != null && Reflect.hasField(store.data, key)) {
                fallback = port.runtime.As3.toBool(Reflect.field(store.data, key));
            }
        } catch (_:Dynamic) {}
        return ModSettings.flag(key, fallback);
    }

    static function setEnabled(value:Bool):Void {
        enabled = value;
        ModSettings.setFlag(PREF_ENABLED, value);
        port.runtime.NcPresence.notifyChanged();
    }

    static function addStrings(language:Dynamic):Void {
        if (language == null || language.var_15426 == null) return;
        var strings:haxe.ds.StringMap<Dynamic> = cast language.var_15426;
        strings.set("UI_Bifrost_DiscordPresence", "Discord Rich Presence");
        strings.set("UI_Bifrost_DiscordPresence_Tooltip", "Show what you are playing on your Discord profile.");
        strings.set("UI_Dopamine_InputDisplay", "Input Display");
        strings.set("UI_Dopamine_InputDisplay_Tooltip", "Shows the keys or buttons each player on this PC presses, in matches and Training.");
        strings.set("UI_Dopamine_InputDisplaySize", "Input Display Size");
        strings.set("UI_Dopamine_InputDisplaySize_Tooltip", "How big the input display is. A panel fades when a legend is behind it.");
        strings.set("UI_Dopamine_InputDisplayOthers", "Other Players' Inputs");
        strings.set("UI_Dopamine_InputDisplayOthers_Tooltip", "Also shows teammates' or everyone's inputs while Input Display is on.");
        strings.set("UI_Dopamine_RankedPreview", "Ranked Loading Stats");
        strings.set("UI_Dopamine_RankedPreview_Tooltip",
            "Shows tier, Elo, peak, wins, losses, win rate, rank (and Elo at stake in Ranked) on Ranked 1v1/2v2 and unranked/private 1v1 loading screens. Opponent stats come from the official Brawlhalla v1 API.");
        strings.set("UI_Dopamine_CrossoverAnims", "Crossover Animations");
        strings.set("UI_Dopamine_CrossoverAnims_Tooltip",
            "Replaces crossover and epic/mythic skin signature animations, VFX, and sounds with their parent legend's while keeping the skin model.");
        for (i in 0...CrossoverToggle.MODES.length) {
            strings.set("UI_Dopamine_CrossoverAnims_" + i, CrossoverToggle.MODES[i]);
        }
        for (i in 0...InputDisplay.POSITIONS.length) {
            strings.set("UI_Dopamine_IDPos_" + i, InputDisplay.POSITIONS[i]);
        }
        for (i in 0...InputDisplay.SIZES.length) {
            strings.set("UI_Dopamine_IDSize_" + i, InputDisplay.SIZES[i] + "%");
        }
        for (i in 0...InputDisplay.OTHERS.length) {
            strings.set("UI_Dopamine_IDOthers_" + i, InputDisplay.OTHERS[i]);
        }
        strings.set("UI_Dopamine_ReplayReviewSize", "Replay Review Size");
        strings.set("UI_Dopamine_ReplayReviewSize_Tooltip", "Adjusts the size and height of the in-replay Coach review overlay.");
        for (i in 0...ReplayCoachOverlay.SIZES.length) {
            strings.set("UI_Dopamine_RRSize_" + i, ReplayCoachOverlay.SIZES[i] + "%");
        }
    }

    static function addSettings(screenObj:Dynamic):Void {
        if (!Std.isOfType(screenObj, ScreenSystemSettings)) return;
        var screen:ScreenSystemSettings = cast screenObj;
        if (Class_262.var_6082 != null) addStrings(Class_262.var_6082);
        var list:Class_727 = screen.var_4928;
        if (list == null) return;

        // Options -> PREFERENCES: Discord Rich Presence (on by default)
        list.method_8066(
            "UI_Bifrost_DiscordPresence",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                setEnabled(!enabled);
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void list.method_801(index, enabled ? "UI_On" : "UI_Off", 0.0),
            "a_SocialHubBtnArrows",
            false
        );

        // Options -> PREFERENCES: Input Display controls
        list.method_8066(
            "UI_Dopamine_InputDisplay",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                var dir = change == 0 ? 1 : change;
                var n = InputDisplay.POSITIONS.length;
                InputDisplay.position = (InputDisplay.position + dir + n) % n;
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void list.method_801(index, "UI_Dopamine_IDPos_" + InputDisplay.position, 0.0),
            "a_SocialHubBtnArrows",
            false
        );

        list.method_8066(
            "UI_Dopamine_InputDisplaySize",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                var dir = change == 0 ? 1 : change;
                var sizes = InputDisplay.SIZES;
                var cur = sizes.indexOf(InputDisplay.size);
                if (cur < 0) cur = 1;
                InputDisplay.size = sizes[(cur + dir + sizes.length) % sizes.length];
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void {
                var idx = InputDisplay.SIZES.indexOf(InputDisplay.size);
                list.method_801(index, "UI_Dopamine_IDSize_" + (idx >= 0 ? idx : 1), 0.0);
            },
            "a_SocialHubBtnArrows",
            false
        );

        list.method_8066(
            "UI_Dopamine_InputDisplayOthers",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                var dir = change == 0 ? 1 : change;
                var n = InputDisplay.OTHERS.length;
                InputDisplay.others = (InputDisplay.others + dir + n) % n;
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void list.method_801(index, "UI_Dopamine_IDOthers_" + InputDisplay.others, 0.0),
            "a_SocialHubBtnArrows",
            false
        );

        // Options -> PREFERENCES: Ranked 1v1 loading-screen stats (on by default)
        list.method_8066(
            "UI_Dopamine_RankedPreview",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                RankedPreview.enabled = !RankedPreview.enabled;
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void list.method_801(index, RankedPreview.enabled ? "UI_On" : "UI_Off", 0.0),
            "a_SocialHubBtnArrows",
            false
        );

        // Options -> PREFERENCES: Crossover & Epic/Mythic signature animations (Original by default)
        list.method_8066(
            "UI_Dopamine_CrossoverAnims",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                var dir = change == 0 ? 1 : change;
                var n = CrossoverToggle.MODES.length;
                CrossoverToggle.mode = (CrossoverToggle.mode + dir + n) % n;
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void list.method_801(index, "UI_Dopamine_CrossoverAnims_" + CrossoverToggle.mode, 0.0),
            "a_SocialHubBtnArrows",
            false
        );

        // Options -> PREFERENCES: In-replay Coach Review overlay size
        list.method_8066(
            "UI_Dopamine_ReplayReviewSize",
            function(e:MouseEvent, index:UInt, change:Int):Void {
                var dir = change == 0 ? 1 : change;
                var sizes = ReplayCoachOverlay.SIZES;
                var cur = sizes.indexOf(ReplayCoachOverlay.overlaySize);
                if (cur < 0) cur = 1;
                ReplayCoachOverlay.overlaySize = sizes[(cur + dir + sizes.length) % sizes.length];
                screen.UpdateTooltips(index);
            },
            screen.OverButton,
            function(index:UInt):Void {
                var idx = ReplayCoachOverlay.SIZES.indexOf(ReplayCoachOverlay.overlaySize);
                list.method_801(index, "UI_Dopamine_RRSize_" + (idx >= 0 ? idx : 1), 0.0);
            },
            "a_SocialHubBtnArrows",
            false
        );

        list.method_5475();
        var tip = screen.var_10839;
        if (list.var_5177 != null) {
            var tipH = tip != null ? tip.height : 0.0;
            var totalH = list.var_2893 + tipH;
            var sc = 1.0;
            if (list.var_5177.y + totalH > 748.0) {
                list.var_5177.y = 24.0;
                if (24.0 + totalH > 748.0 && totalH > 0.0) {
                    sc = (748.0 - 24.0) / totalH;
                    list.SetScale(sc, sc);
                }
            }
            if (tip != null) {
                tip.scaleX = sc;
                tip.scaleY = sc;
                tip.x = list.var_5177.x;
                tip.y = list.var_5177.y + list.var_2893 * sc;
            }
        }
    }

    static function tagDetails(text:String):String {
        return port.runtime.NcPresence.usesCustomApp() ? shorten(text) : shorten(text + " · (Dopamined)");
    }

    public static function buildActivity():Dynamic {
        var activity:Dynamic = {details: tagDetails("In the menus"), instance: false};
        if (GameApp.mainInstance == null) return activity;
        try {
            var core:Dynamic = GameApp.mainInstance.game;
            var lobby:Dynamic = core != null ? core.mCustomGameData : null;
            if (core == null || lobby == null) return activity;

            var inMatch = Platform.live(core);
            var spectating = port.runtime.As3.toUInt(lobby.mSocialState) == 1
                || (inMatch && (port.runtime.As3.toUInt(core.mGameState) & (262144 | 524288)) != 0);
            var inLobby = lobby.method_5263() != null || spectating || inMatch;
            if (!inLobby) return activity;

            var lobbyName = modeName(core, lobby);
            var teams = participantNames(core, lobby, true);
            var opponents = participantNames(core, lobby, false);
            var withText = teams.length > 0 ? " with " + teams.join(", ") : "";
            var searching = port.runtime.As3.toBool(lobby.mbInQueue) || port.runtime.As3.toBool(lobby.mbStartMatch);

            if (spectating) {
                activity.details = inMatch ? "Spectating a match · " + lobbyName : "Spectating · " + lobbyName;
            } else if (searching) {
                activity.details = "In queue · " + lobbyName + withText;
            } else if (inMatch) {
                activity.details = "Playing " + lobbyName + withText;
            } else {
                activity.details = "In lobby · " + lobbyName + withText;
            }
            activity.details = tagDetails(Std.string(activity.details));

            var mode:UInt = port.runtime.As3.toUInt(lobby.mScreenMode);
            if (mode != 4 && mode != 32 && opponents.length > 0 && !searching) {
                activity.state = shorten("Versus " + opponents.join(", "));
            }

            if (searching) {
                if (queueStartedAt == 0) queueStartedAt = now();
                activity.timestamps = {start: queueStartedAt};
            } else {
                queueStartedAt = 0;
            }
            if (inMatch && !searching) {
                if (matchStartedAt == 0) matchStartedAt = now();
                activity.timestamps = {start: matchStartedAt};
            } else if (!inMatch) {
                matchStartedAt = 0;
            }

            var map:Dynamic = searching ? null : currentMap(core, lobby, inMatch);
            var legend = currentLegend(core, lobby, inMatch, searching);
            var assets:Dynamic = {};
            var hasAssets = false;
            if (map != null) {
                var levelId:UInt = port.runtime.As3.toUInt(map.mLevelID);
                assets.large_image = artKey("map", levelId, mapUrl(map));
                var mapName = map.mDisplayName != null && Std.string(map.mDisplayName) != "" ? Std.string(map.mDisplayName) : "Unknown Map";
                assets.large_text = shorten(mapName + " · Level " + levelId);
                hasAssets = true;
            }
            if (legend != "") {
                var hero:Dynamic = currentHero(core, lobby, inMatch, searching);
                assets.small_image = hero != null
                    ? artKey("legend", port.runtime.As3.toUInt(hero.var_12455), legendUrl(hero))
                    : "legend_placeholder";
                assets.small_text = shorten(legend);
                hasAssets = true;
            }
            if (hasAssets) activity.assets = assets;

            var room:UInt = port.runtime.As3.toUInt(lobby.mGameName);
            if (mode == 4 && room != 0) {
                var players:UInt = activePlayers(lobby);
                if (players < 1) players = 1;
                var most:UInt = port.runtime.As3.toUInt(lobby.mMaxCustomPlayersAllowed);
                if (most < players) most = players;
                var cap:UInt = players >= most ? players + 1 : most;
                activity.party = {
                    id: "dopamine-" + GameUtil.GAME_CRASH_VERSION + "-" + room,
                    size: [Std.int(players), Std.int(cap)]
                };
            }
        } catch (e:Dynamic) {
            Platform.log("presence snapshot failed: " + Std.string(e));
        }
        return activity;
    }

    static function modeName(core:Dynamic, lobby:Dynamic):String {
        if (lobby.var_2444 != null) {
            var localized = Class_262.method_1376(Std.string(lobby.var_2444.mDisplayNameKey));
            if (localized != null && localized != "") return localized;
        }
        return switch (port.runtime.As3.toUInt(lobby.mScreenMode)) {
            case 2: "Couch Party";
            case 4: "Custom Lobby";
            case 16: "Tournament";
            case 32: "Training";
            case 64: "Arcade";
            default: "Online Lobby";
        };
    }

    static function participantNames(core:Dynamic, lobby:Dynamic, teammates:Bool):Array<String> {
        var result:Array<String> = [];
        try {
            var local:Dynamic = lobby.method_5263();
            if (local == null) return result;
            var teamGame = (port.runtime.As3.toUInt(core.mGameSettings.mFlags) & 1) != 0;
            var members:Dynamic = lobby.mPlayers;
            if (members == null) return result;
            var count = port.runtime.As3.toInt(members.length);
            for (i in 0...count) {
                var member:Dynamic = port.runtime.As3.index(members, i);
                if (member == null || member == local) continue;
                var st = port.runtime.As3.toUInt(member.var_12804);
                if (st == 0 || st == 1) continue;
                var localTeam = port.runtime.As3.toUInt(local.mTeam);
                var sameTeam = teamGame && localTeam != 0 && port.runtime.As3.toUInt(member.mTeam) == localTeam;
                if (sameTeam == teammates) {
                    var cname = member.var_6450 != null && member.var_6450.mCharName != null && Std.string(member.var_6450.mCharName) != ""
                        ? Std.string(member.var_6450.mCharName)
                        : "Player";
                    if (result.indexOf(cname) < 0) result.push(cname);
                }
            }
        } catch (_:Dynamic) {}
        return result;
    }

    static function currentLegend(core:Dynamic, lobby:Dynamic, inMatch:Bool, searching:Bool):String {
        try {
            if (inMatch && !searching && core.mClientEnt != null && core.mClientEnt.mHeroType != null) {
                return Std.string(core.mClientEnt.mHeroType.mDisplayName);
            }
            var member:Dynamic = lobby.method_5263();
            if (member == null) return "";
            if (port.runtime.As3.toUInt(member.var_6754) == 0 && !searching) return "";
            if (member.mHeroData != null && port.runtime.As3.toBool(member.mHeroData.mbRandom)) return "Random";
            var hero:Dynamic = member.method_4860();
            return hero != null && hero.mDisplayName != null ? Std.string(hero.mDisplayName) : "";
        } catch (_:Dynamic) {}
        return "";
    }

    static function currentHero(core:Dynamic, lobby:Dynamic, inMatch:Bool, searching:Bool):Dynamic {
        try {
            if (inMatch && !searching && core.mClientEnt != null && core.mClientEnt.mHeroType != null) {
                return core.mClientEnt.mHeroType;
            }
            var member:Dynamic = lobby.method_5263();
            if (member == null || (member.mHeroData != null && port.runtime.As3.toBool(member.mHeroData.mbRandom))) return null;
            return member.method_4860();
        } catch (_:Dynamic) {}
        return null;
    }

    static function artKey(kind:String, id:UInt, fallback:String):String {
        if (port.runtime.NcPresence.usesCustomApp()) return fallback;
        var key = kind + "_" + id;
        return ART_KEYS.exists(key) ? key : fallback;
    }

    static function mapUrl(map:Dynamic):String {
        var id = Std.string(port.runtime.As3.toUInt(map.mLevelID));
        var cached = mapUrls.get(id);
        if (cached != null) return cached;
        var url = "map_placeholder";
        try {
            var desc:Dynamic = Class_256.method_3531(cast map);
            var it:Dynamic = desc != null ? desc.elements() : null;
            while (it != null && it.hasNext()) {
                var el:Dynamic = it.next();
                if (el.nodeName == "Background" && el.exists("AssetName")) {
                    url = ART_URL + "maps/asset?dir=Backgrounds&name=" + StringTools.urlEncode(Std.string(el.method_5062("AssetName")));
                    break;
                }
            }
        } catch (_:Dynamic) {}
        mapUrls.set(id, url);
        return url;
    }

    static function legendUrl(hero:Dynamic):String {
        var portrait = hero.mPortrait != null ? Std.string(hero.mPortrait) : "";
        if (portrait == "") return "legend_placeholder";
        var swf = hero.var_6473 != null && Std.string(hero.var_6473) != "" ? Std.string(hero.var_6473) : "UI_Icons";
        var swfBase = ~/\.swf$/i.replace(swf, "");
        return ART_URL + "getGfx/" + StringTools.urlEncode(swfBase) + "/" + StringTools.urlEncode(portrait + "M") + "?format=png";
    }

    static function currentMap(core:Dynamic, lobby:Dynamic, inMatch:Bool):Dynamic {
        try {
            if (inMatch && core.var_14991 != null && core.var_14991.mLevelType != null) {
                return core.var_14991.mLevelType;
            }
            return lobby.mTargetLevelType;
        } catch (_:Dynamic) {}
        return null;
    }

    static function activePlayers(lobby:Dynamic):UInt {
        var count:UInt = 0;
        try {
            var members:Dynamic = lobby.mPlayers;
            if (members == null) return 0;
            var len = port.runtime.As3.toInt(members.length);
            for (i in 0...len) {
                var member:Dynamic = port.runtime.As3.index(members, i);
                if (member != null) {
                    var st = port.runtime.As3.toUInt(member.var_12804);
                    if (st != 0 && st != 1) count++;
                }
            }
        } catch (_:Dynamic) {}
        return count;
    }

    static function shorten(text:String):String {
        if (text == null) return "";
        return text.length > 128 ? text.substr(0, 125) + "..." : text;
    }

    static function now():Int {
        return Std.int(Date.now().getTime() / 1000.0);
    }
}
