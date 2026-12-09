package bh.platform;

import bh.platform.ProfileStats;

/**
 * The local player's legend levels, from the game's own unlock data. The keyless v1 API leaves `level` and
 * `xp` out for some legends, even ones with thousands of games, so the Profile Analyzer would show them at
 * level 0. The game keeps one HeroUnlockInfo per legend (`mLevel`, `mXp`, and the hero ID in `var_12455`,
 * the field HeroType uses for its ID) in `UnlockManager.mHeroUnlockData`.
 */
class LocalLegends {
    /** Field names from the game core (or UnlockManager's statics, path starting with "") to the UnlockManager. */
    static var path:Null<Array<String>> = null;
    static var logged:Map<String, Bool> = new Map();

    /** Gives the profile's legends the levels the game has for them; only call it for the local player's profile. */
    public static function apply(profile:ProfileData, core:Dynamic):Void {
        if (profile == null || profile.legends.length == 0) return;
        var levels = read(core);
        if (levels == null) return;
        var filled = 0;
        var compared = 0;
        var differ = 0;
        for (leg in profile.legends) {
            var known = levels.get(leg.legendId);
            if (known == null || known.level <= 0) continue;
            if (leg.level > 0) {
                compared++;
                if (leg.level != known.level) differ++;
            } else {
                filled++;
            }
            leg.level = known.level;
            if (known.xp >= 0) leg.xp = known.xp;
            if (known.progress >= 0) leg.xpPercent = known.progress;
        }
        // The API's own levels double as a check that the unlock data is read right (legend IDs, levels).
        if (filled > 0 || compared > 0) {
            note("local legend levels: " + filled + " filled in, " + differ + " of " + compared + " differ from the API");
        }
    }

    static function read(core:Dynamic):Null<Map<Int, {level:Int, xp:Float, progress:Float}>> {
        var manager:Dynamic = null;
        try manager = find(core) catch (_:Dynamic) {}
        if (manager == null) {
            note("local legend levels: no UnlockManager found");
            return null;
        }
        var data:Dynamic = null;
        try data = manager.mHeroUnlockData catch (_:Dynamic) {}
        if (data == null) {
            note("local legend levels: UnlockManager has no hero unlock data");
            return null;
        }
        var out = new Map<Int, {level:Int, xp:Float, progress:Float}>();
        try {
            var it = port.runtime.As3.values(data);
            while (it.hasNext()) {
                var info:Dynamic = it.next();
                if (info == null || !Std.isOfType(info, HeroUnlockInfo)) continue;
                var id = port.runtime.As3.toInt(info.var_12455);
                var level = port.runtime.As3.toInt(info.mLevel);
                if (id <= 0 || level <= 0) continue;
                var xp = port.runtime.As3.toNumber(info.mXp);
                var from = port.runtime.As3.toNumber(info.mTotalXpToThisLevel);
                var to = port.runtime.As3.toNumber(info.mTotalXpToNextLevel);
                var progress = to > from && xp >= from && xp <= to ? (xp - from) / (to - from) : -1.0;
                out.set(id, {level: level, xp: Math.isNaN(xp) ? -1.0 : xp, progress: progress});
            }
        } catch (e:Dynamic) {
            note("local legend levels: reading hero unlock data failed: " + Std.string(e));
            return null;
        }
        note("local legend levels: " + Lambda.count(out) + " legends from the game's unlock data");
        return out;
    }

    /** The game's UnlockManager: a static singleton, else a field of the core or of one of the core's own objects. */
    static function find(core:Dynamic):Dynamic {
        if (path != null) {
            var known = follow(core, path);
            if (known != null) return known;
            path = null;
        }
        for (name in Type.getClassFields(UnlockManager)) {
            var v:Dynamic = Reflect.field(UnlockManager, name);
            if (v != null && Std.isOfType(v, UnlockManager)) {
                path = ["", name];
                return v;
            }
        }
        if (core == null) return null;
        var children:Array<{name:String, value:Dynamic}> = [];
        for (name in fieldsOf(core)) {
            var v:Dynamic = Reflect.field(core, name);
            if (v == null) continue;
            if (Std.isOfType(v, UnlockManager)) {
                path = [name];
                return v;
            }
            if (isGameObject(v)) children.push({name: name, value: v});
        }
        for (child in children) {
            for (name in fieldsOf(child.value)) {
                var v:Dynamic = Reflect.field(child.value, name);
                if (v != null && Std.isOfType(v, UnlockManager)) {
                    path = [child.name, name];
                    return v;
                }
            }
        }
        return null;
    }

    static function follow(core:Dynamic, names:Array<String>):Dynamic {
        var v:Dynamic = names[0] == "" ? UnlockManager : core;
        for (i in (names[0] == "" ? 1 : 0)...names.length) {
            if (v == null) return null;
            v = Reflect.field(v, names[i]);
        }
        return v != null && Std.isOfType(v, UnlockManager) ? v : null;
    }

    static function fieldsOf(obj:Dynamic):Array<String> {
        var cls = Type.getClass(obj);
        return cls != null ? Type.getInstanceFields(cls) : [];
    }

    /** One of the game's own objects (root package, not a String or an Array): worth one more level of search. */
    static function isGameObject(v:Dynamic):Bool {
        if (Reflect.isFunction(v) || Std.isOfType(v, String) || Std.isOfType(v, Array)) return false;
        var cls = Type.getClass(v);
        return cls != null && Type.getClassName(cls).indexOf(".") < 0;
    }

    /** Each distinct line once, so a missing level can be traced in boot.txt without flooding it. */
    static function note(line:String):Void {
        if (logged.exists(line)) return;
        logged.set(line, true);
        Platform.log(line);
    }
}
