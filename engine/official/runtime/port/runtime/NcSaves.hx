package port.runtime;

class NcSaves {
    public static function start():Void {
        #if port_smoke
        NcLog.say("saves: separate (test build)");
        #else
        if (Sys.getEnv("NC_SEPARATE_SAVES") == "1" || Sys.getEnv("BH_PORT_OFFLINE") == "1") {
            NcLog.say("saves: separate (isolated storage)");
            return;
        }
        var roaming = Sys.getEnv("APPDATA");
        var folder:Null<String> = null;
        if (roaming != null && roaming != "") {
            folder = haxe.io.Path.join([roaming, "BrawlhallaAir", "Local Store"]);
        } else if (Sys.systemName() == "Mac") {
            var home = Sys.getEnv("HOME");
            if (home != null && home != "") {
                folder = haxe.io.Path.join([home, "Library", "Preferences", "BrawlhallaAir", "Local Store"]);
            }
        }
        if (folder == null) {
            NcLog.say("saves: separate (default storage)");
            return;
        }
        try {
            if (!sys.FileSystem.exists(folder)) sys.FileSystem.createDirectory(folder);
        } catch (e:Dynamic) {
            NcLog.say("saves: separate (" + folder + ": " + e + ")");
            return;
        }
        PortStorage.gameFolder = folder;
        NcLog.say("saves: the live client's, " + folder);
        #end
    }
}
