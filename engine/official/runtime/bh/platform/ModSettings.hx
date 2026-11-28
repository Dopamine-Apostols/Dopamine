package bh.platform;

class ModSettings {
    public static inline var FILE = "bh-mod-settings.json";

    static var data:Dynamic = null;

    static function load():Dynamic {
        if (data != null) return data;
        data = {};
        try {
            var path = Platform.dataPath(FILE);
            if (sys.FileSystem.exists(path)) {
                var parsed:Dynamic = haxe.Json.parse(sys.io.File.getContent(path));
                if (parsed != null && Reflect.isObject(parsed) && !Std.isOfType(parsed, Array)) {
                    data = parsed;
                }
            }
        } catch (e:Dynamic) {
            Platform.log("mod settings unreadable, starting empty: " + Std.string(e));
        }
        return data;
    }

    static function save():Void {
        try {
            var path = Platform.dataPath(FILE);
            var dir = haxe.io.Path.directory(path);
            if (dir != "" && !sys.FileSystem.exists(dir)) {
                sys.FileSystem.createDirectory(dir);
            }
            sys.io.File.saveContent(path, haxe.Json.stringify(load(), null, "  "));
        } catch (e:Dynamic) {
            Platform.log("mod settings not saved: " + Std.string(e));
        }
    }

    public static function value(name:String):Dynamic {
        return Reflect.field(load(), name);
    }

    public static function setValue(name:String, v:Dynamic):Void {
        Reflect.setField(load(), name, v);
        save();
    }

    public static function flag(name:String, unset:Bool = false):Bool {
        var v:Dynamic = Reflect.field(load(), name);
        return Std.isOfType(v, Bool) ? (v : Bool) : unset;
    }

    public static function setFlag(name:String, on:Bool):Void {
        Reflect.setField(load(), name, on);
        save();
    }
}
