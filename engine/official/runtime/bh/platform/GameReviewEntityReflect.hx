package bh.platform;

import bh.platform.GameReviewData;

/**
 * Structural reflection helpers for reading entity IDs, combat state, hero metadata,
 * match settings, and scorecards without hardcoded FFDec identifiers.
 */
class GameReviewEntityReflect {
    #if !eval
    static var entIdField:Null<String> = null;
    static var gameStatsField:Null<String> = null;
    static var gameStatsChecked:Bool = false;
    static var combatStateField:Null<String> = null;
    static var combatStateChecked:Bool = false;
    static var useDirectCombatState:Bool = false;
    static var heroPortraitSwfField:Null<String> = null;
    static var heroPortraitSwfChecked:Bool = false;

    public static inline function readEntityX(ent:Dynamic):Float {
        return try port.runtime.As3.toFloat(ent.get_mPhysPosX()) catch (_:Dynamic) 0.0;
    }

    public static inline function readEntityY(ent:Dynamic):Float {
        return try port.runtime.As3.toFloat(ent.get_mPhysPosY()) catch (_:Dynamic) 0.0;
    }

    public static function readEntityPos(ent:Dynamic):{x:Float, y:Float} {
        return {x: readEntityX(ent), y: readEntityY(ent)};
    }

    public static function resolveEntId(core:Dynamic, ent:Dynamic):Int {
        if (ent == null) return 0;
        try {
            if (Std.isOfType(ent.mEntID, Int)) {
                var direct = port.runtime.As3.toInt(ent.mEntID);
                if (direct > 0) return direct;
            }
        } catch (_:Dynamic) {}
        if (entIdField != null) {
            try {
                var v:Dynamic = Reflect.field(ent, entIdField);
                if (Std.isOfType(v, Int)) {
                    var id = port.runtime.As3.toInt(v);
                    if (id > 0) return id;
                }
            } catch (_:Dynamic) {}
        }
        try {
            var c:Dynamic = core != null ? core : ent.owner;
            if (c != null && c.mEntitiesHash != null) {
                var imap:haxe.ds.IntMap<Dynamic> = cast c.mEntitiesHash;
                for (k in imap.keys()) {
                    if (imap.get(k) == ent && k > 0) {
                        if (entIdField == null) {
                            var cls = Type.getClass(ent);
                            var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                            for (f in fields) {
                                var fv:Dynamic = Reflect.field(ent, f);
                                if (Std.isOfType(fv, Int) && port.runtime.As3.toInt(fv) == k) {
                                    entIdField = f;
                                    break;
                                }
                            }
                        }
                        return k;
                    }
                }
            }
        } catch (_:Dynamic) {}
        return 0;
    }

    public static function hasGameStats(ent:Dynamic):Bool {
        if (ent == null) return false;
        try {
            if (ent.mGameStats != null) return true;
        } catch (_:Dynamic) {}
        if (!gameStatsChecked) {
            gameStatsChecked = true;
            try {
                var cls = Type.getClass(ent);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                for (f in fields) {
                    var v:Dynamic = Reflect.field(ent, f);
                    if (v != null && Std.isOfType(v, GameStats)) {
                        gameStatsField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (gameStatsField != null) {
            try {
                if (Reflect.field(ent, gameStatsField) != null) return true;
            } catch (_:Dynamic) {}
        }
        return ent.mPlayerInput != null;
    }

    public static function isSwinging(ent:Dynamic):Bool {
        if (ent == null) return false;
        if (useDirectCombatState) {
            try {
                var cs:Dynamic = ent.mCombatState;
                return cs != null && cs.mActivePower != null;
            } catch (_:Dynamic) {
                return false;
            }
        }
        if (!combatStateChecked) {
            combatStateChecked = true;
            try {
                var direct:Dynamic = ent.mCombatState;
                if (direct != null && Std.isOfType(direct, CombatState)) {
                    useDirectCombatState = true;
                    return direct.mActivePower != null;
                }
            } catch (_:Dynamic) {}
            try {
                var cls = Type.getClass(ent);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                for (f in fields) {
                    var v:Dynamic = Reflect.field(ent, f);
                    if (v != null && Std.isOfType(v, CombatState)) {
                        combatStateField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (combatStateField != null) {
            try {
                var cs:Dynamic = Reflect.field(ent, combatStateField);
                return cs != null && cs.mActivePower != null;
            } catch (_:Dynamic) {}
        }
        try {
            return ent.mCombatState != null && ent.mCombatState.mActivePower != null;
        } catch (_:Dynamic) {}
        return false;
    }

    public static function isActiveEntity(ent:Dynamic):Bool {
        if (ent == null) return false;
        try {
            var nf = port.runtime.As3.toUInt(ent.mEntState);
            if (nf <= 10) return nf == 0 || nf == 5 || nf == 6;
        } catch (_:Dynamic) {}
        return true;
    }

    public static function captureMatchMeta(core:Dynamic):{mode:String, map:String, isTeams:Bool} {
        var mode = "STOCK";
        var map = "";
        var isTeams = false;
        try {
            var gs:Dynamic = core.mGameSettings;
            if (gs != null) {
                if (gs.mScoringType != null && gs.mScoringType.mScoringName != null) {
                    mode = StringTools.trim(Std.string(gs.mScoringType.mScoringName)).toUpperCase();
                }
                isTeams = (port.runtime.As3.toUInt(gs.mFlags) & 1) != 0;
            }
        } catch (_:Dynamic) {}
        try {
            var lid = port.runtime.As3.toInt(core.mLevelID);
            if (LevelType.gLevelById != null && lid > 0) {
                var lvl:Dynamic = port.runtime.As3.index(LevelType.gLevelById, lid);
                if (lvl != null) {
                    var nm = lvl.mShortenedDisplayName != null ? Std.string(lvl.mShortenedDisplayName) : "";
                    if (nm == "" && lvl.mDisplayName != null) nm = Std.string(lvl.mDisplayName);
                    map = nm;
                }
            }
        } catch (_:Dynamic) {}
        return {mode: mode, map: map, isTeams: isTeams};
    }

    public static function resolveHeroForEntity(ent:Dynamic, costumeToHero:Null<Map<Int, Dynamic>>):Dynamic {
        try {
            var costume:Dynamic = ent.mCosmetic_RotationOffsetY;
            if (costume != null && costumeToHero != null) {
                var cid = port.runtime.As3.toInt(costume.mCostumeID);
                if (costumeToHero.exists(cid)) return costumeToHero.get(cid);
            }
        } catch (_:Dynamic) {}
        // Structural reflection fallback: look for an instance field with mDisplayName and mPortrait
        try {
            var cls = Type.getClass(ent);
            var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
            for (f in fields) {
                var v:Dynamic = Reflect.field(ent, f);
                if (v == null || Reflect.isFunction(v)) continue;
                if (Reflect.field(v, "mDisplayName") != null && Reflect.field(v, "mPortrait") != null) {
                    return v;
                }
            }
        } catch (_:Dynamic) {}
        return null;
    }

    public static function findHeroId(hero:Dynamic):Int {
        try {
            var arr:Dynamic = HeroType.gHeroTypesByID;
            if (arr != null) {
                var len = port.runtime.As3.toInt(arr.length);
                for (i in 0...len) {
                    if (port.runtime.As3.index(arr, i) == hero) return i;
                }
            }
        } catch (_:Dynamic) {}
        return 0;
    }

    public static function findSwfField(hero:Dynamic):String {
        if (hero == null) return "";
        if (!heroPortraitSwfChecked) {
            heroPortraitSwfChecked = true;
            try {
                var cls = Type.getClass(hero);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(hero);
                for (f in fields) {
                    var val:Dynamic = Reflect.field(hero, f);
                    if (Std.isOfType(val, String) && StringTools.endsWith((val : String).toLowerCase(), ".swf")) {
                        heroPortraitSwfField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (heroPortraitSwfField != null) {
            var v:Dynamic = Reflect.field(hero, heroPortraitSwfField);
            if (v != null) return Std.string(v);
        }
        return "";
    }

    public static function extractCharName(obj:Dynamic):String {
        if (obj == null) return "";
        try {
            var cls = Type.getClass(obj);
            var names = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(obj);
            for (name in names) {
                if (name == "clanName") continue;
                var val:Dynamic = Reflect.field(obj, name);
                if (val == null || Reflect.isFunction(val)) continue;
                var raw:Dynamic = Reflect.field(val, "mCharName");
                if (raw != null) {
                    var s = StringTools.trim(Std.string(raw));
                    if (s != "") return s;
                }
            }
        } catch (_:Dynamic) {}
        return "";
    }

    public static function findRosterForScorecard(
        sc:Dynamic,
        idx:Int,
        totalCards:Int,
        roster:Array<GameReviewRosterEntry>,
        rosterByEnt:Map<Int, GameReviewRosterEntry>
    ):Null<GameReviewRosterEntry> {
        try {
            if (Std.isOfType(sc.mEntID, Int)) {
                var eid = port.runtime.As3.toInt(sc.mEntID);
                if (eid > 0 && rosterByEnt.exists(eid)) return rosterByEnt.get(eid);
            }
        } catch (_:Dynamic) {}
        var uid = 0;
        try uid = port.runtime.As3.toInt(sc.mUncappedVelocityY) catch (_:Dynamic) {}
        if (uid > 0) {
            for (r in roster) if (r.userId == uid) return r;
        }
        var nm = extractCharName(sc);
        if (nm != "") {
            for (r in roster) if (r.name == nm) return r;
        }
        if (totalCards == roster.length && idx >= 0 && idx < roster.length) return roster[idx];
        return null;
    }
    #end
}
