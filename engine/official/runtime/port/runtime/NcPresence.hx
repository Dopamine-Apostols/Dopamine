package port.runtime;

class NcPresence {
    public static inline var DEFAULT_CLIENT_ID = "828146347348721694";

    static var cachedClientId:Null<String> = null;
    static var lastJson = "";
    static var lastSent:Float = 0.0;
    static var lastCheck:Float = 0.0;
    static var dirty = false;

    public static function clientId():String {
        if (cachedClientId != null) return cachedClientId;
        var env = Sys.getEnv("DOPAMINE_DISCORD_CLIENT_ID");
        if (env != null && StringTools.trim(env) != "") {
            cachedClientId = StringTools.trim(env);
            return cachedClientId;
        }
        var saved:Dynamic = bh.platform.ModSettings.value("discordClientId");
        if (saved != null && StringTools.trim(Std.string(saved)) != "") {
            cachedClientId = StringTools.trim(Std.string(saved));
            return cachedClientId;
        }
        cachedClientId = DEFAULT_CLIENT_ID;
        return cachedClientId;
    }

    public static function usesCustomApp():Bool {
        return clientId() != DEFAULT_CLIENT_ID;
    }

    public static function notifyChanged():Void {
        dirty = true;
        lastCheck = 0.0;
    }

    public static function tick():Void {
        var now = haxe.Timer.stamp();
        if (!dirty && now - lastCheck < 5.0) return;
        lastCheck = now;
        dirty = false;

        var on = bh.mods.discordpresence.DiscordPresenceMod.enabled;
        if (!on && lastJson == "") return;

        var json = !on
            ? "null"
            : try haxe.Json.stringify(bh.mods.discordpresence.DiscordPresenceMod.buildActivity())
              catch (_:Dynamic) '{"details":"In the menus · (Dopamined)","instance":false}';

        // Discord preserves active presence and native reconnect replays g_pending_json; skip identical payloads.
        if (json == lastJson) return;
        lastJson = json;
        lastSent = now;
        var id = clientId();
        #if hl
        Native.discord_set(@:privateAccess id.toUtf8(), @:privateAccess json.toUtf8());
        #end
    }

    public static function shutdown():Void {
        #if hl
        Native.discord_close();
        #end
        lastJson = "";
    }
}

#if hl
@:hlNative("dopamine")
private extern class Native {
    static function discord_set(clientId:hl.Bytes, activityJson:hl.Bytes):Void;
    static function discord_close():Void;
}
#end
