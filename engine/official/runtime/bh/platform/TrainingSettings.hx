package bh.platform;

private typedef VanillaRow = {
    name:String,
    index:Int,
    kind:Int,
    maxLen:Int,
    get:Dynamic->Int,
    set:Dynamic->Int->Void
};

class TrainingSettings {
    public static inline var KEY = "training";
    public static inline var VERSION = 1;

    static inline var KIND_BOOL = 0;
    static inline var KIND_ENUM = 1;
    static inline var KIND_DAMAGE = 2;

    static var rows:Null<Array<VanillaRow>> = null;
    static var loggedBadSection:Bool = false;

    public static function init():Void {
        OnlineTraining.teamDamage = loadTeamDamage();
        bh.platform.net.TrainingSync.onTeamDamageSaved = saveTeamDamage;
        Hooks.trainingStarting.add(applySaved);
        Hooks.trainingRowChanged.add(onRowChanged);
    }

    static function defs():Array<VanillaRow> {
        if (rows != null) return rows;
        rows = [
            boolRow("Player_ShowDamage", 6,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_12992) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_12992 = v != 0),
            boolRow("Player_ShowImpulse", 7,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_8694) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_8694 = v != 0),
            boolRow("Player_ShowStun", 8,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_15222) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_15222 = v != 0),
            boolRow("Player_ShowHitboxes", 9,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_863) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_863 = v != 0),
            boolRow("Player_ShowHurtBoxes", 10,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_15724) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_15724 = v != 0),
            boolRow("Player_ShowSpawnPoints", 11,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_904) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_904 = v != 0),
            boolRow("Player_ItemsToggle", 12,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_2848) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_2848 = v != 0),
            enumRow("Bot_Difficulty", 18, 12,
                function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_1685),
                function(s:Dynamic, v:Int):Void s.var_1685 = port.runtime.As3.toUInt(v)),
            enumRow("Bot_Constraint", 19, 16,
                function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_13060),
                function(s:Dynamic, v:Int):Void s.var_13060 = port.runtime.As3.toUInt(v)),
            enumRow("Bot_ReactionDodge", 20, 11,
                function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_1079),
                function(s:Dynamic, v:Int):Void s.var_1079 = port.runtime.As3.toUInt(v)),
            enumRow("Bot_ReactionJump", 21, 5,
                function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_12820),
                function(s:Dynamic, v:Int):Void s.var_12820 = port.runtime.As3.toUInt(v)),
            enumRow("Bot_ReactionAttack", 22, 8,
                function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_10648),
                function(s:Dynamic, v:Int):Void s.var_10648 = port.runtime.As3.toUInt(v)),
            {
                name: "Bot_SetDamage",
                index: 23,
                kind: KIND_DAMAGE,
                maxLen: 700,
                get: function(s:Dynamic):Int return port.runtime.As3.toInt(s.var_3068),
                set: function(s:Dynamic, v:Int):Void s.var_3068 = v
            },
            boolRow("Bot_HealthResetToggle", 24,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_2845) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_2845 = v != 0),
            boolRow("Bot_ResetMode", 26,
                function(s:Dynamic):Int return port.runtime.As3.toBool(s.var_11971) ? 1 : 0,
                function(s:Dynamic, v:Int):Void s.var_11971 = v != 0)
        ];
        return rows;
    }

    static function boolRow(name:String, index:Int, get:Dynamic->Int, set:Dynamic->Int->Void):VanillaRow {
        return {name: name, index: index, kind: KIND_BOOL, maxLen: 2, get: get, set: set};
    }

    static function enumRow(name:String, index:Int, maxLen:Int, get:Dynamic->Int, set:Dynamic->Int->Void):VanillaRow {
        return {name: name, index: index, kind: KIND_ENUM, maxLen: maxLen, get: get, set: set};
    }

    static function isObj(v:Dynamic):Bool {
        return v != null && Reflect.isObject(v) && !Std.isOfType(v, Array);
    }

    static function asInt(v:Dynamic):Null<Int> {
        if (v == null || Std.isOfType(v, Bool) || Std.isOfType(v, String)) return null;
        if (Std.isOfType(v, Int)) return (v : Int);
        return null;
    }

    static function readSection():Dynamic {
        var raw:Dynamic = ModSettings.value(KEY);
        if (raw == null) return null;
        if (!isObj(raw)) {
            if (!loggedBadSection) {
                loggedBadSection = true;
                Platform.log("training settings unreadable, using defaults");
            }
            return null;
        }
        var ver:Dynamic = Reflect.field(raw, "version");
        if (ver != null && asInt(ver) != VERSION) {
            if (!loggedBadSection) {
                loggedBadSection = true;
                Platform.log("training settings version unsupported (" + Std.string(ver) + "), using defaults");
            }
            return null;
        }
        return raw;
    }

    static function writeSection():Dynamic {
        var raw:Dynamic = ModSettings.value(KEY);
        var ver:Dynamic = isObj(raw) ? Reflect.field(raw, "version") : null;
        var sec:Dynamic = (isObj(raw) && (ver == null || asInt(ver) == VERSION))
            ? raw
            : {version: VERSION, teamDamage: OnlineTraining.teamDamage, vanilla: {}};
        Reflect.setField(sec, "version", VERSION);
        if (!isObj(Reflect.field(sec, "vanilla"))) {
            Reflect.setField(sec, "vanilla", {});
        }
        return sec;
    }

    public static function loadTeamDamage():Bool {
        var sec = readSection();
        if (sec == null) return true;
        var td:Dynamic = Reflect.field(sec, "teamDamage");
        return Std.isOfType(td, Bool) ? (td : Bool) : true;
    }

    public static function saveTeamDamage(on:Bool):Void {
        var sec = writeSection();
        Reflect.setField(sec, "teamDamage", on);
        ModSettings.setValue(KEY, sec);
    }

    static function findByName(name:String):Null<VanillaRow> {
        for (d in defs()) {
            if (d.name == name) return d;
        }
        return null;
    }

    static function findByEnum(e:Dynamic):Null<VanillaRow> {
        if (e == null) return null;
        if (e.tag != null) {
            var hit = findByName(Std.string(e.tag));
            if (hit != null) return hit;
        }
        var idx = port.runtime.As3.toInt(e.index);
        for (d in defs()) {
            if (d.index == idx) return d;
        }
        return null;
    }

    static function enumLen(d:VanillaRow):Int {
        var arr:Dynamic = try {
            switch (d.index) {
                case 18: ScreenTrainingMenu.BOT_ATTACK_LABELS;
                case 19: ScreenTrainingMenu.var_3973;
                case 20: ScreenTrainingMenu.BOT_CPU_LABELS;
                case 21: ScreenTrainingMenu.BOT_JUMP_LABELS;
                case 22: ScreenTrainingMenu.BOT_DODGE_LABELS;
                default: null;
            }
        } catch (_:Dynamic) null;
        if (arr != null) {
            var n = port.runtime.As3.toInt(arr.length);
            if (n > 0) return n;
        }
        return d.maxLen;
    }

    static function parseValue(d:VanillaRow, raw:Dynamic):Null<Int> {
        switch (d.kind) {
            case KIND_BOOL:
                if (Std.isOfType(raw, Bool)) return (raw : Bool) ? 1 : 0;
                var n = asInt(raw);
                return (n == 0 || n == 1) ? n : null;
            case KIND_ENUM:
                var n = asInt(raw);
                var len = enumLen(d);
                return (n != null && n >= 0 && n < len) ? n : null;
            case KIND_DAMAGE:
                var n = asInt(raw);
                var minD = 0;
                var maxD = d.maxLen;
                try {
                    if (ScreenTrainingMenu.DAMAGE_MAX > ScreenTrainingMenu.DAMAGE_MIN) {
                        minD = ScreenTrainingMenu.DAMAGE_MIN;
                        maxD = ScreenTrainingMenu.DAMAGE_MAX;
                    }
                } catch (_:Dynamic) {}
                return (n != null && n >= minD && n <= maxD) ? n : null;
            default:
                return null;
        }
    }

    public static function applySaved(screen:Dynamic):Void {
        if (screen == null || OnlineTraining.active) return;
        var sec = readSection();
        if (sec == null) return;
        var vanilla:Dynamic = Reflect.field(sec, "vanilla");
        if (!isObj(vanilla)) return;
        for (key in Reflect.fields(vanilla)) {
            var d = findByName(key);
            if (d == null) continue;
            var parsed = parseValue(d, Reflect.field(vanilla, key));
            if (parsed == null) continue;
            d.set(screen, parsed);
        }
        if (port.runtime.As3.toBool(screen.var_904)) {
            try screen.owner.mItemManager.method_2267() catch (_:Dynamic) {}
        }
    }

    public static function onRowChanged(screen:Dynamic, row:Dynamic):Void {
        if (screen == null || row == null || OnlineTraining.active) return;
        var d = findByEnum(row.var_5222);
        if (d == null) return;
        var sec = writeSection();
        var vanilla:Dynamic = Reflect.field(sec, "vanilla");
        Reflect.setField(vanilla, d.name, d.get(screen));
        if (d.index == 18) {
            Reflect.setField(vanilla, "Bot_Constraint", port.runtime.As3.toInt(screen.var_13060));
        }
        ModSettings.setValue(KEY, sec);
    }
}
