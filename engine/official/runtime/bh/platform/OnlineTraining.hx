package bh.platform;

class OnlineTraining {
    public static inline var TRAINING_FLAG:UInt = 32768;
    public static inline var FLAG_TEAMS:UInt = 1;
    public static inline var FLAG_TEAM_DAMAGE:UInt = 2;

    public static var active:Bool = false;
    public static var teamDamage:Bool = true;
    public static var suppressSave:Bool = false;
    public static var localSlot:Int = 0;
    public static var partnerName:String = "";
    public static var seed:UInt = 0;
    public static var roomId:Int = 0;

    public static function core():Dynamic {
        try return ScreenManager.owner catch (_:Dynamic) return null;
    }

    public static function isTraining(c:Dynamic):Bool {
        if (c == null) return false;
        var s:UInt = port.runtime.As3.toUInt(c.mGameState);
        var bp:UInt = port.runtime.As3.toUInt(c.mGameStateBeforePause);
        return (s & TRAINING_FLAG) != 0 || ((s & 32) != 0 && (bp & TRAINING_FLAG) != 0);
    }

    public static function isBot(ent:Dynamic):Bool {
        if (ent == null) return false;
        return (port.runtime.As3.toUInt(ent.var_7882) & Entity.BOT) != 0 || ent.mAvatar != null;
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
        var humans = findHumans(c);
        if (active && localSlot >= 0 && localSlot < humans.length) return humans[localSlot];
        if (c != null && c.mClientEnt != null) return c.mClientEnt;
        return humans.length > 0 ? humans[0] : null;
    }

    public static function findRemoteHuman(c:Dynamic):Dynamic {
        var humans = findHumans(c);
        var rslot = localSlot == 0 ? 1 : 0;
        if (active && rslot >= 0 && rslot < humans.length) return humans[rslot];
        for (ent in humans) {
            if (ent != c.mClientEnt) return ent;
        }
        return null;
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
