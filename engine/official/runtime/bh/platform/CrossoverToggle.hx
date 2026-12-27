package bh.platform;

/**
 * Allows replacing crossover and epic/mythic skin signature animations, VFX, and SFX
 * with their parent legend's base versions while keeping the skin model, colors,
 * weapons, and taunts intact.
 */
class CrossoverToggle {
    public static inline var SETTING = "crossoverAnims";

    public static inline var MODE_ORIGINAL:Int = 0;
    public static inline var MODE_OPPONENTS:Int = 1;
    public static inline var MODE_ALL:Int = 2;

    public static final MODES:Array<String> = ["Original", "Opponents Only", "All Players"];

    static var pendingPower:Dynamic = null;
    static var pendingRevert:Bool = false;
    static var costumeToBase:Null<Map<Int, Int>> = null;
    static var lastRawMode:Dynamic = null;
    static var hasCachedMode:Bool = false;
    static var cachedMode:Int = MODE_ORIGINAL;

    public static var mode(get, set):Int;

    public static function init():Void {
        resetPending();
        Hooks.matchEnded.add(function(_:UInt):Void resetPending());
    }

    public static function resetPending():Void {
        pendingPower = null;
        pendingRevert = false;
    }

    public static function resetCache():Void {
        costumeToBase = null;
        hasCachedMode = false;
        lastRawMode = null;
        cachedMode = MODE_ORIGINAL;
        resetPending();
    }

    static function get_mode():Int {
        var v:Dynamic = ModSettings.value(SETTING);
        if (hasCachedMode && v == lastRawMode) return cachedMode;
        var resolved = MODE_ORIGINAL;
        if (Std.isOfType(v, Int) || Std.isOfType(v, Float)) {
            var m = Std.int(v);
            resolved = (m >= 0 && m < MODES.length) ? m : MODE_ORIGINAL;
        } else if (Std.isOfType(v, Bool)) {
            resolved = (v : Bool) ? MODE_ALL : MODE_ORIGINAL;
        } else if (Std.isOfType(v, String)) {
            var s = StringTools.trim((v : String)).toLowerCase();
            if (s == "opponents" || s == "opponents only" || s == "1") resolved = MODE_OPPONENTS;
            else if (s == "all" || s == "all players" || s == "2" || s == "parent") resolved = MODE_ALL;
        }
        lastRawMode = v;
        hasCachedMode = true;
        cachedMode = resolved;
        return resolved;
    }

    static function set_mode(m:Int):Int {
        if (m < 0 || m >= MODES.length) m = MODE_ORIGINAL;
        ModSettings.setValue(SETTING, m);
        lastRawMode = m;
        hasCachedMode = true;
        cachedMode = m;
        Platform.log("crossover animations: " + MODES[m]);
        return m;
    }

    public static function isOpponent(ent:Dynamic):Bool {
        if (ent == null) return false;
        var core:Dynamic = ent.owner;
        if (core == null) return false;
        var local:Dynamic = OnlineTraining.active ? OnlineTraining.findLocalHuman(core) : core.mClientEnt;
        if (local == null) return false;
        if (ent == local) return false;
        if (core.mGameSettings != null && (port.runtime.As3.toUInt(core.mGameSettings.mFlags) & 1) != 0) {
            var localTeam:UInt = port.runtime.As3.toUInt(local.mTeam);
            var entTeam:UInt = port.runtime.As3.toUInt(ent.mTeam);
            if (localTeam != 0 && entTeam == localTeam) return false;
        }
        return true;
    }

    public static function shouldRevertEntity(ent:Dynamic):Bool {
        var m = mode;
        if (m == MODE_ORIGINAL || ent == null) return false;
        if (m == MODE_ALL) return true;
        return isOpponent(ent);
    }

    public static function isTauntPower(power:Dynamic):Bool {
        return power != null && port.runtime.As3.toBool(power.mbIsTaunt);
    }

    public static function shouldRevertPower(ent:Dynamic, power:Dynamic):Bool {
        if (isTauntPower(power)) return false;
        return shouldRevertEntity(ent);
    }

    public static function shouldRevertCostumeGfx(ent:Dynamic):Bool {
        if (!shouldRevertEntity(ent)) return false;
        try {
            if (ent.mCombatBroadcast != null && ent.mCombatBroadcast.mActivePower != null
                && isTauntPower(ent.mCombatBroadcast.mActivePower.mPowerType)) {
                return false;
            }
        } catch (_:Dynamic) {}
        return true;
    }

    public static function beginPower(ent:Dynamic, power:Dynamic):Void {
        if (ent != null && power != null && shouldRevertPower(ent, power)) {
            pendingPower = power;
            pendingRevert = true;
        } else {
            pendingPower = null;
            pendingRevert = false;
        }
    }

    public static function consumeRevert(power:Dynamic):Bool {
        var hit = pendingRevert && power != null && pendingPower == power;
        pendingPower = null;
        pendingRevert = false;
        return hit;
    }

    static function ensureBaseMap():Null<Map<Int, Int>> {
        if (costumeToBase != null) return costumeToBase;
        var heroes:Dynamic = HeroType.gHeroTypesList;
        if (heroes == null) return null;
        var hlen:Int = port.runtime.As3.toInt(heroes.length);
        if (hlen <= 0) return null;
        var map = new Map<Int, Int>();
        for (i in 0...hlen) {
            var hero:Dynamic = port.runtime.As3.index(heroes, i);
            if (hero == null || hero.mCostumeName == null) continue;
            var base:Dynamic = CostumeType.GetCostumeByName(Std.string(hero.mCostumeName));
            if (base == null) continue;
            var baseId:Int = port.runtime.As3.toInt(base.mCostumeID);
            if (baseId == 0) continue;
            var costumes:Dynamic = hero.mCostumes;
            if (costumes == null) continue;
            var clen:Int = port.runtime.As3.toInt(costumes.length);
            for (j in 0...clen) {
                var c:Dynamic = port.runtime.As3.index(costumes, j);
                if (c != null) {
                    var cid:Int = port.runtime.As3.toInt(c.mCostumeID);
                    if (cid != 0) map.set(cid, baseId);
                }
            }
        }
        if (map.iterator().hasNext()) {
            costumeToBase = map;
        }
        return map;
    }

    public static function baseCostumeId(costume:Dynamic):UInt {
        if (costume == null) return 0;
        var cid:UInt = port.runtime.As3.toUInt(costume.mCostumeID);
        var map = ensureBaseMap();
        if (map != null && map.exists(Std.int(cid))) {
            return port.runtime.As3.toUInt(map.get(Std.int(cid)));
        }
        return cid;
    }
}
