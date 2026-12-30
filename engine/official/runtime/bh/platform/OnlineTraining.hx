package bh.platform;

class OnlineTraining {
    public static inline var TRAINING_FLAG:UInt = 32768;
    public static inline var ENTITY_DUMMY:UInt = 128;
    public static inline var FLAG_TEAMS:UInt = 1;
    public static inline var FLAG_TEAM_DAMAGE:UInt = 2;

    public static var active:Bool = false;
    public static var teamDamage:Bool = true;
    public static var suppressSave:Bool = false;
    public static var localSlot:Int = 0;
    public static var partnerName:String = "";
    public static var seed:UInt = 0;
    public static var roomId:Int = 0;

    static var cachedFieldByClass:Map<String, String> = new Map();
    static var candidateFieldsByClass:Map<String, Array<String>> = new Map();
    static var cachedHasField:Map<String, Bool> = new Map();

    public static function core():Dynamic {
        try return ScreenManager.owner catch (_:Dynamic) return null;
    }

    public static function isTraining(c:Dynamic):Bool {
        if (c == null) return false;
        var s:UInt = port.runtime.As3.toUInt(c.mGameState);
        var bp:UInt = port.runtime.As3.toUInt(c.mGameStateBeforePause);
        return (s & TRAINING_FLAG) != 0 || ((s & 32) != 0 && (bp & TRAINING_FLAG) != 0);
    }

    // Entity.mEliminationTimestamp holds Entity flag bits (PLAYER | LOCAL | BOT | DUMMY) in 11.02+;
    // Entity.mAvatar is UInt (always != null in HL) and Entity.mEntFlags is the UI nameplate floater.
    public static inline function flags(ent:Dynamic):UInt {
        return ent == null ? 0 : port.runtime.As3.toUInt(ent.mEliminationTimestamp);
    }

    public static inline function setFlags(ent:Dynamic, f:UInt):Void {
        if (ent != null) ent.mEliminationTimestamp = f;
    }

    static function fieldByType(obj:Dynamic, targetClassName:String):Null<String> {
        if (obj == null) return null;
        var cls = Type.getClass(obj);
        if (cls == null) return null;
        var cacheKey = Type.getClassName(cls) + "|" + targetClassName;
        if (cachedFieldByClass.exists(cacheKey)) {
            return cachedFieldByClass.get(cacheKey);
        }
        var targetCls = Type.resolveClass(targetClassName);
        if (targetCls == null) return null;
        var candidates = candidateFieldsByClass.get(cacheKey);
        if (candidates != null) {
            for (name in candidates) {
                try {
                    var val:Dynamic = Reflect.field(obj, name);
                    if (val != null && Std.isOfType(val, targetCls)) {
                        cachedFieldByClass.set(cacheKey, name);
                        candidateFieldsByClass.remove(cacheKey);
                        return name;
                    }
                } catch (_:Dynamic) {}
            }
            return null;
        }
        // First miss on this class: keep only null object fields as candidates (skips ~280 methods/primitives/other objects
        // on every future tick while still detecting late mid-match attachment like bot takeover without pinning any Entity).
        var nextCandidates:Array<String> = [];
        for (name in Type.getInstanceFields(cls)) {
            try {
                var val:Dynamic = Reflect.field(obj, name);
                if (val == null) {
                    nextCandidates.push(name);
                } else if (!Reflect.isFunction(val) && Std.isOfType(val, targetCls)) {
                    cachedFieldByClass.set(cacheKey, name);
                    return name;
                }
            } catch (_:Dynamic) {}
        }
        candidateFieldsByClass.set(cacheKey, nextCandidates);
        return null;
    }

    public static function entityBrain(ent:Dynamic):Dynamic {
        var name = fieldByType(ent, "Brain");
        if (name == null) return null;
        try return Reflect.field(ent, name) catch (_:Dynamic) return null;
    }

    public static function clearController(obj:Dynamic):Void {
        var name = fieldByType(obj, "ControllerInput");
        if (name != null) {
            try Reflect.setField(obj, name, null) catch (_:Dynamic) {}
        }
    }

    public static function hasField(obj:Dynamic, fieldName:String):Bool {
        if (obj == null) return false;
        var cls = Type.getClass(obj);
        if (cls == null) return Reflect.hasField(obj, fieldName);
        var cacheKey = Type.getClassName(cls) + "#" + fieldName;
        if (cachedHasField.exists(cacheKey)) {
            return cachedHasField.get(cacheKey);
        }
        var found = Type.getInstanceFields(cls).indexOf(fieldName) >= 0;
        cachedHasField.set(cacheKey, found);
        return found;
    }

    public static function combatState(ent:Dynamic):Dynamic {
        var name = fieldByType(ent, "CombatState");
        if (name != null) {
            try return Reflect.field(ent, name) catch (_:Dynamic) {}
        }
        try {
            var cb:Dynamic = Reflect.field(ent, "mCombatBroadcast");
            if (cb != null && hasField(cb, "mEquippedItem")) return cb;
        } catch (_:Dynamic) {}
        return null;
    }

    public static function heroDataList(ent:Dynamic):Dynamic {
        if (ent == null) return null;
        var cls = Type.getClass(ent);
        if (cls != null) {
            var cacheKey = Type.getClassName(cls) + "|Vec<HeroData>";
            if (cachedFieldByClass.exists(cacheKey)) {
                try return Reflect.field(ent, cachedFieldByClass.get(cacheKey)) catch (_:Dynamic) {}
            }
            var hdCls = Type.resolveClass("HeroData");
            if (hdCls != null) {
                for (name in Type.getInstanceFields(cls)) {
                    try {
                        var val:Dynamic = Reflect.field(ent, name);
                        if (val == null || Reflect.isFunction(val) || Std.isOfType(val, String)
                            || Std.isOfType(val, Float) || Std.isOfType(val, Int) || Std.isOfType(val, Bool)) {
                            continue;
                        }
                        var first:Dynamic = port.runtime.As3.index(val, 0);
                        if (first != null && Std.isOfType(first, hdCls)) {
                            cachedFieldByClass.set(cacheKey, name);
                            return val;
                        }
                    } catch (_:Dynamic) {}
                }
            }
        }
        try return Reflect.field(ent, "mHeroDataList") catch (_:Dynamic) return null;
    }

    public static function entityHP(ent:Dynamic):Float {
        if (ent == null) return 0.0;
        if (hasField(ent, "mCurrHP")) return port.runtime.As3.toFloat(ent.mCurrHP);
        if (hasField(ent, "mCurrHeroDataIdx")) return port.runtime.As3.toFloat(ent.mCurrHeroDataIdx);
        return 0.0;
    }

    public static function entityStunState(ent:Dynamic):Int {
        if (ent == null) return 0;
        if (hasField(ent, "mTimeStampExitedStun")) return port.runtime.As3.toInt(ent.mTimeStampExitedStun);
        return port.runtime.As3.toInt(ent.mStunTimeStamp);
    }

    public static function isBot(ent:Dynamic):Bool {
        if (ent == null) return false;
        return (flags(ent) & (Entity.BOT | ENTITY_DUMMY)) != 0 || entityBrain(ent) != null;
    }

    public static function findDummy(c:Dynamic):Dynamic {
        if (c == null || c.mEntities == null) return null;
        var list:Dynamic = c.mEntities;
        var len:Int = port.runtime.As3.toInt(list.length);
        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(list, i);
            if (isBot(ent)) return ent;
        }
        return len >= 2 ? port.runtime.As3.index(list, 1) : null;
    }

    public static function findHumans(c:Dynamic):Array<Dynamic> {
        var out:Array<Dynamic> = [];
        if (c == null || c.mEntities == null) return out;
        var list:Dynamic = c.mEntities;
        var len:Int = port.runtime.As3.toInt(list.length);
        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(list, i);
            if (ent != null && !isBot(ent)) out.push(ent);
        }
        return out;
    }

    public static function findLocalHuman(c:Dynamic):Dynamic {
        if (c == null || c.mEntities == null) return c != null ? c.mClientEnt : null;
        if (!active && c.mClientEnt != null) return c.mClientEnt;
        var list:Dynamic = c.mEntities;
        var len:Int = port.runtime.As3.toInt(list.length);
        var seen = 0;
        var firstHuman:Dynamic = null;
        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(list, i);
            if (ent == null || isBot(ent)) continue;
            if (firstHuman == null) firstHuman = ent;
            if (active && seen == localSlot) return ent;
            seen++;
        }
        if (c.mClientEnt != null) return c.mClientEnt;
        return firstHuman;
    }

    public static function findRemoteHuman(c:Dynamic):Dynamic {
        if (c == null || c.mEntities == null) return null;
        var list:Dynamic = c.mEntities;
        var len:Int = port.runtime.As3.toInt(list.length);
        var rslot = localSlot == 0 ? 1 : 0;
        var seen = 0;
        var fallback:Dynamic = null;
        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(list, i);
            if (ent == null || isBot(ent)) continue;
            if (active && seen == rslot) return ent;
            if (fallback == null && ent != c.mClientEnt) fallback = ent;
            seen++;
        }
        return fallback;
    }

    public static function findNearestAttacker(c:Dynamic, dummy:Dynamic):Dynamic {
        if (c == null || c.mEntities == null) return null;
        var list:Dynamic = c.mEntities;
        var len:Int = port.runtime.As3.toInt(list.length);
        var dx:Float = dummy != null ? port.runtime.As3.toFloat(dummy.get_mPhysPosX()) : 0.0;
        var dy:Float = dummy != null ? port.runtime.As3.toFloat(dummy.get_mPhysPosY()) : 0.0;
        var best:Dynamic = null;
        var bestDist:Float = 1e18;
        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(list, i);
            if (ent == null || ent == dummy || isBot(ent)) continue;
            var ex:Float = port.runtime.As3.toFloat(ent.get_mPhysPosX());
            var ey:Float = port.runtime.As3.toFloat(ent.get_mPhysPosY());
            var d = (ex - dx) * (ex - dx) + (ey - dy) * (ey - dy);
            if (d < bestDist) {
                bestDist = d;
                best = ent;
            }
        }
        return best != null ? best : (len > 0 ? port.runtime.As3.index(list, 0) : null);
    }

    public static function applyTeamFlags(c:Dynamic, dmg:Bool):Void {
        teamDamage = dmg;
        if (c == null || c.mGameSettings == null) return;
        var flags:UInt = port.runtime.As3.toUInt(c.mGameSettings.mFlags);
        flags = flags | FLAG_TEAMS;
        if (dmg) flags = flags | FLAG_TEAM_DAMAGE;
        else flags = flags & ~FLAG_TEAM_DAMAGE;
        c.mGameSettings.mFlags = flags;
    }

    // Deterministic hash-based pseudo-random in [0, bound) so bot DI/recovery never desyncs online.
    public static function detRand(time:UInt, salt:UInt, bound:Int):Int {
        if (bound <= 1) return 0;
        var x:Int = (cast time) ^ (cast seed) ^ (cast salt);
        x = (x ^ (x >>> 16)) * 0x45d9f3b;
        x = (x ^ (x >>> 16)) * 0x45d9f3b;
        x = x ^ (x >>> 16);
        var u:Int = x & 0x7fffffff;
        return u % bound;
    }
}
