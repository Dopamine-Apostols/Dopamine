package port.runtime.services;

import port.runtime.services.Extensions.ExtensionImpl;
import port.runtime.NcSteam.NcSteamAir;

class BuiltinExtensions {
    public static var refreshRate:() -> Int = () -> 60;

    public static function registerAll():Void {
        Extensions.register("DesktopExtension", (_) -> new ExtensionImpl()
            .define("DesktopExtension_GetCommandLine", (_) -> commandLine()));
        Extensions.register("SteamAir", (_) -> steamAir());
        Extensions.register("SoundEngineExtension", (_) -> {
            var real = NativeAne.load(Launch.applicationDirectory(), "SoundEngineExtension",
                "SoundEngineExtInitializer", "SoundEngineExtFinalizer", false);
            real != null ? (new ModAudioProxy(real) : ExtensionImpl) : soundEngineStub();
        });
        Extensions.register("DnaManager", (_) -> (NativeAne.load(Launch.applicationDirectory(), "DnaManager",
            "DnaInitializer", "DnaFinalizer") : ExtensionImpl));
        Extensions.register("MultiKeyboard", (_) -> (NativeAne.load(Launch.applicationDirectory(), "MultiKeyboard",
            "ExtInitializer", "ExtFinalizer", false) : ExtensionImpl));
        Extensions.register("RawData", (_) -> SwzArchive.extension());
        Extensions.register("WindowsExtensionWrapper", (_) -> new ExtensionImpl()
            .define("as_getRefreshRate", (_) -> (refreshRate() : Dynamic))
            .define("as_setHookingEnabled", (_) -> null)
            .define("as_setOpMode", (_) -> null));
    }

    public static function soundEngineStub():ExtensionImpl {
        return new NoopSoundEngine();
    }

    public static function steamAir():ExtensionImpl {
        var none = (_:Array<Dynamic>) -> (null:Dynamic);
        var no = (_:Array<Dynamic>) -> (false:Dynamic);
        var yes = (_:Array<Dynamic>) -> (true:Dynamic);
        var user = #if sys Sys.getEnv("USERNAME") #else null #end;
        #if sys
        if (user == null || user == "") user = Sys.getEnv("USER");
        #end
        var impl = new ExtensionImpl();
        var started = false;
        var fired = false;

        var offlineMode = #if sys (Sys.getEnv("BH_PORT_OFFLINE") == "1" || Sys.getEnv("DOPAMINE_OFFLINE") == "1") #else false #end;

        var start = (_:Array<Dynamic>) -> {
            if (!started) {
                started = true;
                if (offlineMode) {
                    Pump.add(() -> {
                        if (!fired) {
                            impl.status("1", "1");
                            fired = true;
                        }
                        return false;
                    });
                } else if (!NcSteamAir.start()) {
                    Pump.add(() -> {
                        if (!fired) {
                            impl.status("1", "2");
                            fired = true;
                        }
                        return false;
                    });
                } else {
                    var lastPumpAt = 0.0;
                    Pump.add(() -> {
                        if (fired) {
                            var now = haxe.Timer.stamp();
                            if (now - lastPumpAt < 0.2) return true;
                            lastPumpAt = now;
                        }
                        NcSteamAir.pump();
                        if (!fired) {
                            var ev = NcSteamAir.takeEvent();
                            if (ev != 0) {
                                impl.status("1", ev == 1 ? "1" : (ev == 3 ? "3" : (ev == 6 ? "6" : "2")));
                                fired = true;
                                lastPumpAt = haxe.Timer.stamp();
                            }
                        }
                        return true;
                    });
                }
            }
            (true : Dynamic);
        };

        return impl
            .define("SteamAir_Init", start)
            .define("SteamAir_RestartAppIfNecessary", no)
            .define("SteamAir_IsSubscribedApp", yes)
            .define("SteamAir_GetEncryptedAppTicket", (_) -> {
                var bytes = NcSteamAir.ticket();
                if (bytes == null || bytes.length == 0) return (Vector.ofArray(([] : Array<Int>)) : Dynamic);
                var n = bytes.length;
                var arr:Array<Int> = [];
                for (i in 0...n) arr.push(bytes.get(i));
                arr.push(n);
                (Vector.ofArray(arr) : Dynamic);
            })
            .define("SteamAir_RunCallbacks", (_) -> {
                NcSteamAir.pump();
                (null : Dynamic);
            })
            .define("SteamAir_GetPersonaName", (_) -> {
                var p = NcSteamAir.persona();
                if (p == null || p == "") p = (user == null || user == "") ? "Player" : user;
                (p : Dynamic);
            })
            .define("SteamAir_GetSteamID", (_) -> (NcSteamAir.steamId() : Dynamic))
            .define("SteamAir_GetOrderID", (_) -> ("" : Dynamic))
            .define("SteamAir_IsOverlayEnabled", no)
            .define("SteamAir_ActivateGameOverlayToUser", none)
            .define("SteamAir_GetSteamOrder", (_) -> ([] : Array<Dynamic>))
            .define("SteamAir_GetIcon", none)
            .define("SteamAir_GetPersonaID", (_) -> (NcSteamAir.personaId() : Dynamic))
            .define("SteamAir_GetLanguage", (_) -> (NcSteamAir.language() : Dynamic))
            .define("SteamAir_ActivateGameOverlayToStore", none)
            .define("SteamAir_BIsDLCInstalled", yes)
            .define("SteamAir_TriggerAchievement", none)
            .define("SteamAir_PullAchievementDataFromSteam", none)
            .define("SteamAir_CommitAchievementDataToSteam", none)
            .define("SteamAir_GetAchievement", no)
            .define("SteamAir_DevClearAchievements", no)
            .define("SteamAir_IsSteamDeck", no)
            .define("SteamAir_IsSteamInBigPicture", no)
            .define("SteamAir_RequestNewTicketSilently", (_) -> {
                NcSteamAir.start();
                (true : Dynamic);
            })
            .define("SteamAir_ToggleFloatingKeyboard", none)
            .define("SteamAir_ShowGamepadTextInput", no)
            .define("SteamAir_GetEnteredGamepadTextInput", (_) -> ("" : Dynamic));
    }

    public static function commandLine():String {
        var parts = [];
        #if sys
        var exe = Sys.programPath();
        if (exe != null) parts.push(exe.indexOf(" ") >= 0 ? '"' + exe + '"' : exe);
        #end
        for (arg in Launch.arguments()) parts.push(arg);
        return parts.join(" ");
    }
}

private class ModAudioProxy extends ExtensionImpl {
    var inner:ExtensionImpl;
    var basePath:Null<String> = null;

    public function new(inner:ExtensionImpl) {
        super();
        this.inner = inner;
    }

    override public function call(name:String, args:Array<Dynamic>):Dynamic {
        if ((name == "Init" || name == "SetBasePath") && args.length > 0 && args[0] != null) {
            basePath = Std.string(args[0]);
        } else if (name == "LoadBank" && args.length > 0 && args[0] != null) {
            var bank = Std.string(args[0]);
            if (port.runtime.ModManager.hasAudioOverride(bank) && basePath != null) {
                var modDir = port.runtime.ModManager.materializeAudioDir();
                if (modDir != null) {
                    inner.call("SetBasePath", [modDir]);
                    var res = inner.call(name, args);
                    inner.call("SetBasePath", [basePath]);
                    port.runtime.ModManager.say("mods: audio bank override " + bank);
                    return res;
                }
            }
        }
        return inner.call(name, args);
    }

    override public function dispose():Void {
        inner.dispose();
        super.dispose();
    }
}

private class NoopSoundEngine extends ExtensionImpl {
    public function new() {
        super();
    }

    override public function call(name:String, args:Array<Dynamic>):Dynamic {
        return switch (name) {
            case "Init", "SetBasePath", "LoadBank", "UnloadBank",
                 "RegisterGameObj", "UnregisterGameObj",
                 "SetDefaultListeners", "SetDefaultListener",
                 "SetRtpcValue", "SetRtpcValueByPlayingID",
                 "SetPosition", "SetListenerPosition",
                 "StopPlaying", "TickSoundEngineExtension": (1 : Dynamic);
            case "PostEvent": (0 : Dynamic);
            case "Dispose", "RenderAudio": null;
            default: (0 : Dynamic);
        };
    }
}
