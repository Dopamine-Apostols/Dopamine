package port.runtime;

class NcPresence {
    static inline var CLIENT_ID = "828146347348721694";

    static var lastJson = "";
    static var lastSent:Float = 0.0;
    static var lastCheck:Float = 0.0;
    static var dirty = false;

    public static function notifyChanged():Void {
        dirty = true;
        lastCheck = 0.0;
    }

    public static function tick():Void {
        var now = haxe.Timer.stamp();
        if (!dirty && now - lastCheck < 2.0) return;
        lastCheck = now;
        dirty = false;

        var on = bh.mods.discordpresence.DiscordPresenceMod.enabled;
        if (!on && lastJson == "") return;

        var json = !on
            ? "null"
            : try haxe.Json.stringify(bh.mods.discordpresence.DiscordPresenceMod.buildActivity())
              catch (_:Dynamic) '{"details":"In the menus","instance":false}';

        if (json == lastJson && (!on || now - lastSent < 15.0)) return;
        lastJson = json;
        lastSent = now;
        #if hl
        Native.discord_set(@:privateAccess CLIENT_ID.toUtf8(), @:privateAccess json.toUtf8());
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
