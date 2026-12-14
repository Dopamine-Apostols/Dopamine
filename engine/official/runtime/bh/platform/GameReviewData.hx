package bh.platform;

import haxe.Json;

class GameReviewAttack {
    public var key:String;
    public var name:String;
    public var weaponKey:String;
    public var damage:Int;
    public var hits:Int;
    public var kos:Int;
    public var uses:Int;

    public function new(key:String, name:String, weaponKey:String) {
        this.key = key;
        this.name = name;
        this.weaponKey = weaponKey;
        this.damage = 0;
        this.hits = 0;
        this.kos = 0;
        this.uses = 0;
    }
}

class GameReviewDamagePoint {
    public var timeMs:Int;
    public var damage:Int;
    public var isKO:Bool;
    /** On a KO point: the killer's entId, 0 for a self-KO, -1 when unknown (older sidecars). */
    public var killerEnt:Int = -1;
    /** On a KO point: display name of the attack that landed the KO, "" when unknown. */
    public var attack:String = "";

    public function new(timeMs:Int, damage:Int, isKO:Bool = false) {
        this.timeMs = timeMs;
        this.damage = damage;
        this.isKO = isKO;
    }
}

class GameReviewPlayer {
    public var entId:Int;
    public var userId:Int;
    public var name:String;
    public var team:Int;
    public var isLocal:Bool;
    public var legendId:Int;
    public var legendName:String;
    public var portrait:String;
    public var portraitFile:String;
    public var color:Int;
    public var damageDealt:Int;
    public var damageTaken:Int;
    public var kos:Int;
    public var falls:Int;
    public var selfKos:Int;
    public var dodges:Int;
    public var airDodges:Int;
    public var dodgeGrid:Array<Int>;
    public var dashes:Int;
    public var jumps:Int;
    public var airPct:Int;
    public var wallPct:Int;
    public var clashes:Int;
    public var trueCombos:Int;
    public var strings:Int;
    public var bestComboHits:Int;
    public var bestComboDamage:Int;
    public var bestStringHits:Int;
    public var bestStringDamage:Int;
    public var apsPeak:Int;
    public var apsAvg:Float;
    public var apsMedian:Float;
    public var apsLowest:Int;
    /** Ground-truth Ranked 1v1 Elo / peak / tier from Brawlhalla v1 API for Elo calibration (0 / "" when unavailable). */
    public var apiElo:Int;
    public var apiPeakElo:Int;
    public var apiTier:String;
    public var damageCurve:Array<GameReviewDamagePoint>;
    public var attacks:Array<GameReviewAttack>;

    public function new() {
        entId = 0;
        userId = 0;
        name = "";
        team = 0;
        isLocal = false;
        legendId = 0;
        legendName = "";
        portrait = "";
        portraitFile = "";
        color = 0xE85555;
        damageDealt = 0;
        damageTaken = 0;
        kos = 0;
        falls = 0;
        selfKos = 0;
        dodges = 0;
        airDodges = 0;
        dodgeGrid = [0, 0, 0, 0, 0, 0, 0, 0, 0];
        dashes = 0;
        jumps = 0;
        airPct = 0;
        wallPct = 0;
        clashes = 0;
        trueCombos = 0;
        strings = 0;
        bestComboHits = 0;
        bestComboDamage = 0;
        bestStringHits = 0;
        bestStringDamage = 0;
        apsPeak = 0;
        apsAvg = 0.0;
        apsMedian = 0.0;
        apsLowest = 0;
        apiElo = 0;
        apiPeakElo = 0;
        apiTier = "";
        damageCurve = [];
        attacks = [];
    }
}

class GameReviewMatch {
    public static inline var VERSION:Int = 3;

    public var version:Int;
    public var mode:String;
    public var mapName:String;
    public var durationMs:Int;
    public var isTeams:Bool;
    public var savedAt:Float;
    public var replayFile:String;
    public var players:Array<GameReviewPlayer>;
    public var events:Array<GameReviewEvent>;

    public function new() {
        version = VERSION;
        mode = "STOCK";
        mapName = "";
        durationMs = 0;
        isTeams = false;
        savedAt = 0;
        replayFile = "";
        players = [];
        events = [];
    }
}

typedef GameReviewRosterEntry = {
    entId:Int,
    userId:Int,
    name:String,
    team:Int,
    isLocal:Bool,
    legendId:Int,
    legendName:String,
    portrait:String,
    portraitFile:String
};

typedef GameReviewEvent = {
    kind:Int,
    tick:Int,
    entA:Int,
    entB:Int,
    dirMask:Int,
    airborne:Bool,
    wasStunned:Bool,
    damage:Float,
    seq:Int,
    isThrow:Bool,
    atkKey:String,
    atkName:String,
    weaponKey:String,
    ?x:Int,
    ?y:Int,
    ?offStage:Bool,
    ?threat:Bool,
    ?hitLanded:Bool
};

private class FoldAttackAcc {
    public var atk:GameReviewAttack;
    public var dmgF:Float = 0.0;

    public function new(key:String, name:String, weaponKey:String) {
        this.atk = new GameReviewAttack(key, name, weaponKey);
    }
}

private class FoldChainState {
    public var attackerId:Int;
    public var victimId:Int;
    public var trueHits:Int = 0;
    public var trueDmgF:Float = 0.0;
    public var strHits:Int = 0;
    public var strDmgF:Float = 0.0;
    public var lastStrTick:Int = 0;
    public var lastHitKey:Int = 0;
    public var hasLastHitKey:Bool = false;

    public function new(attackerId:Int, victimId:Int) {
        this.attackerId = attackerId;
        this.victimId = victimId;
    }
}

private class FoldPlayerAcc {
    public var player:GameReviewPlayer;
    public var dmgDealtF:Float = 0.0;
    public var dmgTakenF:Float = 0.0;
    public var stockDmgF:Float = 0.0;
    public var attackMap:Map<String, FoldAttackAcc> = new Map();
    public var lastHitAttackerId:Int = 0;
    public var lastHitAttackKey:String = "";
    public var lastHitTick:Int = -1;
    public var bestComboDmgF:Float = 0.0;
    public var bestStringDmgF:Float = 0.0;
    public var apsBuckets:Array<Int> = [];

    public function new(p:GameReviewPlayer) {
        this.player = p;
    }

    public function getOrCreateAttack(key:String, name:String, weaponKey:String):FoldAttackAcc {
        var acc = attackMap.get(key);
        if (acc == null) {
            acc = new FoldAttackAcc(key, name, weaponKey);
            attackMap.set(key, acc);
        } else {
            if (acc.atk.name == "" && name != "") acc.atk.name = name;
            if (acc.atk.weaponKey == "" && weaponKey != "") acc.atk.weaponKey = weaponKey;
        }
        return acc;
    }
}

class GameReviewData {
    public static inline var EV_DODGE:Int = 1;
    public static inline var EV_DASH:Int = 2;
    public static inline var EV_JUMP:Int = 3;
    public static inline var EV_CLASH:Int = 4;
    public static inline var EV_POWER_USE:Int = 5;
    public static inline var EV_HIT:Int = 6;
    public static inline var EV_KILL:Int = 7;
    public static inline var EV_INPUT:Int = 8;

    public static inline var STRING_WINDOW_MS:Int = 1500;

    public static final PALETTE:Array<Int> = [
        0xE85555,
        0x4A9EF5,
        0x52D17C,
        0xF2B830,
        0xB47AF5,
        0xF59242,
        0x4FE3D0,
        0xF270B0
    ];

    static final TEAM_RED:Array<Int> = [0xE85555, 0xF59242, 0xF270B0, 0xF2B830];
    static final TEAM_BLUE:Array<Int> = [0x4A9EF5, 0x4FE3D0, 0x52D17C, 0xB47AF5];

    /** Converts Brawlhalla directional bitmask (1=up, 2=down, 4=left, 8=right) to row-major 3x3 index 0..8. */
    public static function dodgeDirectionIndex(dirMask:Int):Int {
        var up = (dirMask & 1) != 0;
        var down = (dirMask & 2) != 0;
        var left = (dirMask & 4) != 0;
        var right = (dirMask & 8) != 0;
        if (up && down) {
            up = false;
            down = false;
        }
        if (left && right) {
            left = false;
            right = false;
        }
        var row = up ? 0 : (down ? 2 : 1);
        var col = left ? 0 : (right ? 2 : 1);
        return row * 3 + col;
    }

    public static function assignColors(players:Array<GameReviewPlayer>, isTeams:Bool):Void {
        if (players == null) return;
        if (!isTeams) {
            for (i in 0...players.length) {
                players[i].color = PALETTE[i % PALETTE.length];
            }
            return;
        }
        var teamCounts = new Map<Int, Int>();
        for (i in 0...players.length) {
            var p = players[i];
            var idx = teamCounts.exists(p.team) ? teamCounts.get(p.team) : 0;
            teamCounts.set(p.team, idx + 1);
            if (p.team == 1) {
                p.color = TEAM_RED[idx % TEAM_RED.length];
            } else if (p.team == 2) {
                p.color = TEAM_BLUE[idx % TEAM_BLUE.length];
            } else {
                p.color = PALETTE[i % PALETTE.length];
            }
        }
    }

    public static function formatDuration(ms:Int):String {
        if (ms < 0) ms = 0;
        var totalSec = Std.int(Math.floor(ms / 1000.0));
        var mins = Std.int(totalSec / 60);
        var secs = totalSec % 60;
        return mins + ":" + (secs < 10 ? "0" + secs : "" + secs);
    }

    public static function popcount(mask:Int):Int {
        var m = mask;
        var count = 0;
        while (m != 0) {
            m &= m - 1;
            count++;
        }
        return count;
    }

    public static function formatDecimal(v:Float, forceDecimal:Bool = false):String {
        var neg = v < 0;
        var absV = neg ? -v : v;
        var tenths = Math.round(absV * 10.0);
        var whole = Std.int(tenths / 10);
        var frac = tenths % 10;
        var prefix = (neg && tenths > 0) ? "-" : "";
        if (frac == 0 && !forceDecimal) return prefix + whole;
        return prefix + whole + "." + frac;
    }

    public static function toJson(match:GameReviewMatch):String {
        if (match == null) return "{}";
        var pList:Array<Dynamic> = [];
        for (p in match.players) {
            var curve:Array<Dynamic> = [];
            for (pt in p.damageCurve) {
                var o:Dynamic = {t: pt.timeMs, d: pt.damage, k: pt.isKO};
                if (pt.isKO && pt.killerEnt >= 0) {
                    o.ke = pt.killerEnt;
                    o.a = pt.attack;
                }
                curve.push(o);
            }
            var atks:Array<Dynamic> = [];
            for (a in p.attacks) {
                atks.push({
                    k: a.key,
                    n: a.name,
                    w: a.weaponKey,
                    d: a.damage,
                    h: a.hits,
                    ko: a.kos,
                    u: a.uses
                });
            }
            var po:Dynamic = {
                entId: p.entId,
                userId: p.userId,
                name: p.name,
                team: p.team,
                isLocal: p.isLocal,
                legendId: p.legendId,
                legendName: p.legendName,
                portrait: p.portrait,
                portraitFile: p.portraitFile,
                color: p.color,
                damageDealt: p.damageDealt,
                damageTaken: p.damageTaken,
                kos: p.kos,
                falls: p.falls,
                selfKos: p.selfKos,
                dodges: p.dodges,
                airDodges: p.airDodges,
                dodgeGrid: p.dodgeGrid,
                dashes: p.dashes,
                jumps: p.jumps,
                airPct: p.airPct,
                wallPct: p.wallPct,
                clashes: p.clashes,
                trueCombos: p.trueCombos,
                strings: p.strings,
                bestComboHits: p.bestComboHits,
                bestComboDamage: p.bestComboDamage,
                bestStringHits: p.bestStringHits,
                bestStringDamage: p.bestStringDamage,
                apsPeak: p.apsPeak,
                apsAvg: p.apsAvg,
                apsMedian: p.apsMedian,
                apsLowest: p.apsLowest,
                damageCurve: curve,
                attacks: atks
            };
            if (p.apiElo > 0) po.apiElo = p.apiElo;
            if (p.apiPeakElo > 0) po.apiPeakElo = p.apiPeakElo;
            if (p.apiTier != null && p.apiTier != "") po.apiTier = p.apiTier;
            pList.push(po);
        }
        var evList:Array<Dynamic> = [];
        if (match.events != null) {
            for (ev in match.events) {
                if (ev.kind == EV_INPUT) continue;
                var o:Dynamic = {k: ev.kind, t: ev.tick, a: ev.entA};
                if (ev.entB != 0) o.b = ev.entB;
                if (ev.dirMask != 0) o.m = ev.dirMask;
                if (ev.airborne) o.air = 1;
                if (ev.wasStunned) o.st = 1;
                if (ev.damage != 0) o.d = Math.round(ev.damage * 10) / 10;
                if (ev.seq != 0) o.s = ev.seq;
                if (ev.isThrow) o.th = 1;
                if (ev.atkKey != null && ev.atkKey != "") o.ak = ev.atkKey;
                if (ev.atkName != null && ev.atkName != "") o.an = ev.atkName;
                if (ev.weaponKey != null && ev.weaponKey != "") o.wk = ev.weaponKey;
                if (ev.x != null && ev.x != 0) o.x = ev.x;
                if (ev.y != null && ev.y != 0) o.y = ev.y;
                if (ev.offStage == true) o.off = 1;
                if (ev.threat == true) o.thr = 1;
                if (ev.hitLanded == true) o.hl = 1;
                evList.push(o);
            }
        }
        return Json.stringify({
            version: match.version,
            mode: match.mode,
            mapName: match.mapName,
            durationMs: match.durationMs,
            isTeams: match.isTeams,
            savedAt: match.savedAt,
            replayFile: match.replayFile,
            players: pList,
            events: evList
        });
    }

    public static function fromJson(raw:String):Null<GameReviewMatch> {
        if (raw == null || StringTools.trim(raw) == "") return null;
        try {
            var obj:Dynamic = Json.parse(raw);
            if (obj == null || obj.players == null) return null;
            var arr:Array<Dynamic> = cast obj.players;
            if (!Std.isOfType(arr, Array) || arr.length == 0) return null;

            var m = new GameReviewMatch();
            m.version = asInt(obj.version, 1);
            m.mode = asStr(obj.mode, "STOCK");
            m.mapName = asStr(obj.mapName, "");
            m.durationMs = asInt(obj.durationMs, 0);
            m.isTeams = obj.isTeams == true;
            m.savedAt = asFloat(obj.savedAt, 0.0);
            m.replayFile = asStr(obj.replayFile, "");

            for (item in arr) {
                if (item == null) continue;
                var p = new GameReviewPlayer();
                p.entId = asInt(item.entId, 0);
                p.userId = asInt(item.userId, 0);
                p.name = asStr(item.name, "Player");
                p.team = asInt(item.team, 0);
                p.isLocal = item.isLocal == true;
                p.legendId = asInt(item.legendId, 0);
                p.legendName = asStr(item.legendName, "");
                p.portrait = asStr(item.portrait, "");
                p.portraitFile = asStr(item.portraitFile, "");
                p.color = asInt(item.color, 0xE85555);
                p.damageDealt = asInt(item.damageDealt, 0);
                p.damageTaken = asInt(item.damageTaken, 0);
                p.kos = asInt(item.kos, 0);
                p.falls = asInt(item.falls, 0);
                p.selfKos = asInt(item.selfKos, 0);
                p.dodges = asInt(item.dodges, 0);
                p.airDodges = asInt(item.airDodges, 0);
                if (item.dodgeGrid != null && Std.isOfType(item.dodgeGrid, Array)) {
                    var gArr:Array<Dynamic> = cast item.dodgeGrid;
                    for (gi in 0...9) {
                        p.dodgeGrid[gi] = gi < gArr.length ? asInt(gArr[gi], 0) : 0;
                    }
                }
                p.dashes = asInt(item.dashes, 0);
                p.jumps = asInt(item.jumps, 0);
                p.airPct = asInt(item.airPct, 0);
                p.wallPct = asInt(item.wallPct, 0);
                p.clashes = asInt(item.clashes, 0);
                p.trueCombos = asInt(item.trueCombos, 0);
                p.strings = asInt(item.strings, 0);
                p.bestComboHits = asInt(item.bestComboHits, 0);
                p.bestComboDamage = asInt(item.bestComboDamage, 0);
                p.bestStringHits = asInt(item.bestStringHits, 0);
                p.bestStringDamage = asInt(item.bestStringDamage, 0);
                p.apsPeak = asInt(item.apsPeak, 0);
                p.apsAvg = asFloat(item.apsAvg, 0.0);
                p.apsMedian = asFloat(item.apsMedian, 0.0);
                p.apsLowest = asInt(item.apsLowest, 0);
                p.apiElo = asInt(item.apiElo, 0);
                p.apiPeakElo = asInt(item.apiPeakElo, 0);
                p.apiTier = asStr(item.apiTier, "");

                if (item.damageCurve != null && Std.isOfType(item.damageCurve, Array)) {
                    var cArr:Array<Dynamic> = cast item.damageCurve;
                    for (pt in cArr) {
                        if (pt == null) continue;
                        var point = new GameReviewDamagePoint(asInt(pt.t, 0), asInt(pt.d, 0), pt.k == true);
                        if (point.isKO && pt.ke != null) {
                            point.killerEnt = asInt(pt.ke, -1);
                            point.attack = pt.a != null ? Std.string(pt.a) : "";
                        }
                        p.damageCurve.push(point);
                    }
                }
                if (item.attacks != null && Std.isOfType(item.attacks, Array)) {
                    var aArr:Array<Dynamic> = cast item.attacks;
                    for (ak in aArr) {
                        if (ak == null) continue;
                        var a = new GameReviewAttack(
                            asStr(ak.k, ""),
                            asStr(ak.n, "Attack"),
                            asStr(ak.w, "")
                        );
                        a.damage = asInt(ak.d, 0);
                        a.hits = asInt(ak.h, 0);
                        a.kos = asInt(ak.ko, 0);
                        a.uses = asInt(ak.u, 0);
                        p.attacks.push(a);
                    }
                }
                m.players.push(p);
            }
            if (obj.events != null && Std.isOfType(obj.events, Array)) {
                var eArr:Array<Dynamic> = cast obj.events;
                for (eo in eArr) {
                    if (eo == null) continue;
                    m.events.push({
                        kind: asInt(eo.k, 0),
                        tick: asInt(eo.t, 0),
                        entA: asInt(eo.a, 0),
                        entB: asInt(eo.b, 0),
                        dirMask: asInt(eo.m, 0),
                        airborne: eo.air == 1 || eo.air == true,
                        wasStunned: eo.st == 1 || eo.st == true,
                        damage: asFloat(eo.d, 0.0),
                        seq: asInt(eo.s, 0),
                        isThrow: eo.th == 1 || eo.th == true,
                        atkKey: asStr(eo.ak, ""),
                        atkName: asStr(eo.an, ""),
                        weaponKey: asStr(eo.wk, ""),
                        x: eo.x != null ? asInt(eo.x, 0) : null,
                        y: eo.y != null ? asInt(eo.y, 0) : null,
                        offStage: eo.off == 1 || eo.off == true,
                        threat: eo.thr == 1 || eo.thr == true,
                        hitLanded: eo.hl == 1 || eo.hl == true
                    });
                }
            }
            return m.players.length > 0 ? m : null;
        } catch (_:Dynamic) {
            return null;
        }
    }

    static function asInt(v:Dynamic, def:Int):Int {
        if (v == null) return def;
        if (Std.isOfType(v, Int)) return cast v;
        if (Std.isOfType(v, Float)) return Math.round((v : Float));
        var parsed = Std.parseInt(Std.string(v));
        return parsed != null ? parsed : def;
    }

    static function asFloat(v:Dynamic, def:Float):Float {
        if (v == null) return def;
        if (Std.isOfType(v, Float) || Std.isOfType(v, Int)) return (v : Float);
        var parsed = Std.parseFloat(Std.string(v));
        return Math.isNaN(parsed) ? def : parsed;
    }

    static function asStr(v:Dynamic, def:String):String {
        return v == null ? def : Std.string(v);
    }
}

/**
 * Pure rollback-safe event log & tick accumulator.
 * On rollback, events and tick samples with `tick >= rollbackTick` are popped in O(k),
 * then `build()` folds the remaining timeline deterministically into a `GameReviewMatch`.
 */
class GameReviewFold {
    public var tickTimes:Array<Int> = [];
    public var activeMasks:Array<Int> = [];
    public var airMasks:Array<Int> = [];
    public var wallMasks:Array<Int> = [];
    public var events:Array<GameReviewEvent> = [];
    public var entIdToSlot:Map<Int, Int> = new Map();

    public function new() {}

    public function reset():Void {
        tickTimes = [];
        activeMasks = [];
        airMasks = [];
        wallMasks = [];
        events = [];
        entIdToSlot = new Map();
    }

    public function slotFor(entId:Int):Int {
        var s = entIdToSlot.get(entId);
        if (s != null) return s;
        var next = 0;
        for (_ in entIdToSlot) next++;
        if (next >= 16) return -1;
        entIdToSlot.set(entId, next);
        return next;
    }

    public function recordTick(tick:Int, activeMask:Int, airMask:Int, wallMask:Int):Void {
        if (tickTimes.length > 0 && tickTimes[tickTimes.length - 1] == tick) {
            activeMasks[activeMasks.length - 1] = activeMask;
            airMasks[airMasks.length - 1] = airMask;
            wallMasks[wallMasks.length - 1] = wallMask;
            return;
        }
        tickTimes.push(tick);
        activeMasks.push(activeMask);
        airMasks.push(airMask);
        wallMasks.push(wallMask);
    }

    public function recordDodge(
        tick:Int,
        entId:Int,
        dirMask:Int,
        airborne:Bool,
        x:Int = 0,
        y:Int = 0,
        offStage:Bool = false,
        threat:Bool = false
    ):Void {
        events.push({
            kind: GameReviewData.EV_DODGE,
            tick: tick,
            entA: entId,
            entB: 0,
            dirMask: dirMask,
            airborne: airborne,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: "",
            x: x,
            y: y,
            offStage: offStage,
            threat: threat
        });
    }

    public function recordDash(tick:Int, entId:Int):Void {
        events.push({
            kind: GameReviewData.EV_DASH,
            tick: tick,
            entA: entId,
            entB: 0,
            dirMask: 0,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: ""
        });
    }

    public function recordJump(tick:Int, entId:Int):Void {
        events.push({
            kind: GameReviewData.EV_JUMP,
            tick: tick,
            entA: entId,
            entB: 0,
            dirMask: 0,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: ""
        });
    }

    public function recordClash(tick:Int, entA:Int, entB:Int):Void {
        var i = events.length - 1;
        while (i >= 0 && events[i].tick == tick) {
            var ev = events[i];
            if (ev.kind == GameReviewData.EV_CLASH
                && ((ev.entA == entA && ev.entB == entB) || (ev.entA == entB && ev.entB == entA))) {
                return;
            }
            i--;
        }
        events.push({
            kind: GameReviewData.EV_CLASH,
            tick: tick,
            entA: entA,
            entB: entB,
            dirMask: 0,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: ""
        });
    }

    public function recordPowerUse(
        tick:Int,
        entId:Int,
        atkKey:String,
        atkName:String,
        weaponKey:String,
        seq:Int,
        isThrow:Bool = false,
        x:Int = 0,
        y:Int = 0,
        offStage:Bool = false,
        threat:Bool = false
    ):Void {
        events.push({
            kind: GameReviewData.EV_POWER_USE,
            tick: tick,
            entA: entId,
            entB: 0,
            dirMask: 0,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: seq,
            isThrow: isThrow,
            atkKey: atkKey,
            atkName: atkName,
            weaponKey: weaponKey,
            x: x,
            y: y,
            offStage: offStage,
            threat: threat,
            hitLanded: false
        });
    }

    public function recordHit(
        tick:Int,
        attackerId:Int,
        victimId:Int,
        damage:Float,
        wasStunned:Bool,
        atkKey:String,
        atkName:String,
        weaponKey:String,
        seq:Int,
        isThrow:Bool,
        x:Int = 0,
        y:Int = 0,
        offStage:Bool = false
    ):Void {
        events.push({
            kind: GameReviewData.EV_HIT,
            tick: tick,
            entA: attackerId,
            entB: victimId,
            dirMask: 0,
            airborne: false,
            wasStunned: wasStunned,
            damage: damage,
            seq: seq,
            isThrow: isThrow,
            atkKey: atkKey,
            atkName: atkName,
            weaponKey: weaponKey,
            x: x,
            y: y,
            offStage: offStage
        });
    }

    public function recordKill(tick:Int, victimId:Int, killerId:Int, x:Int = 0, y:Int = 0, offStage:Bool = false):Void {
        events.push({
            kind: GameReviewData.EV_KILL,
            tick: tick,
            entA: victimId,
            entB: killerId,
            dirMask: 0,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: "",
            x: x,
            y: y,
            offStage: offStage
        });
    }

    public function recordInputPresses(tick:Int, entId:Int, count:Int):Void {
        if (count <= 0) return;
        events.push({
            kind: GameReviewData.EV_INPUT,
            tick: tick,
            entA: entId,
            entB: 0,
            dirMask: count,
            airborne: false,
            wasStunned: false,
            damage: 0.0,
            seq: 0,
            isThrow: false,
            atkKey: "",
            atkName: "",
            weaponKey: ""
        });
    }

    public function rollback(rollbackTick:Int):Void {
        while (events.length > 0 && events[events.length - 1].tick >= rollbackTick) {
            events.pop();
        }
        while (tickTimes.length > 0 && tickTimes[tickTimes.length - 1] >= rollbackTick) {
            tickTimes.pop();
            activeMasks.pop();
            airMasks.pop();
            wallMasks.pop();
        }
    }

    public function build(
        mode:String,
        mapName:String,
        isTeams:Bool,
        roster:Array<GameReviewRosterEntry>,
        startTick:Int = -1
    ):GameReviewMatch {
        var match = new GameReviewMatch();
        match.mode = mode != null && mode != "" ? mode.toUpperCase() : "STOCK";
        match.mapName = mapName != null ? mapName : "";
        match.isTeams = isTeams;
        match.savedAt = Date.now().getTime();

        var accByEnt = new Map<Int, FoldPlayerAcc>();
        for (entry in roster) {
            var p = new GameReviewPlayer();
            p.entId = entry.entId;
            p.userId = entry.userId;
            p.name = entry.name != null && entry.name != "" ? entry.name : ("Player " + entry.entId);
            p.team = entry.team;
            p.isLocal = entry.isLocal;
            p.legendId = entry.legendId;
            p.legendName = entry.legendName != null ? entry.legendName : "";
            p.portrait = entry.portrait != null ? entry.portrait : "";
            p.portraitFile = entry.portraitFile != null ? entry.portraitFile : "";
            p.damageCurve.push(new GameReviewDamagePoint(0, 0, false));
            match.players.push(p);
            accByEnt.set(p.entId, new FoldPlayerAcc(p));
        }

        GameReviewData.assignColors(match.players, isTeams);

        var t0 = startTick;
        if (t0 < 0) {
            if (tickTimes.length > 0) t0 = tickTimes[0];
            else if (events.length > 0) t0 = events[0].tick;
            else t0 = 0;
        }
        var tEnd = t0;
        for (t in tickTimes) if (t > tEnd) tEnd = t;
        for (ev in events) if (ev.tick > tEnd) tEnd = ev.tick;
        match.durationMs = tEnd > t0 ? (tEnd - t0) : 0;

        var numSecs = Std.int(Math.floor(match.durationMs / 1000.0));
        if (numSecs <= 0 && match.durationMs > 0) numSecs = 1;
        for (acc in accByEnt) {
            acc.apsBuckets = [for (_ in 0...numSecs) 0];
        }

        // Air & Wall time percentages from tick masks
        var activeTicks = new Map<Int, Int>();
        var airTicks = new Map<Int, Int>();
        var wallTicks = new Map<Int, Int>();
        for (ti in 0...tickTimes.length) {
            var act = activeMasks[ti];
            var air = airMasks[ti];
            var wal = wallMasks[ti];
            for (entId => slot in entIdToSlot) {
                var bit = 1 << slot;
                if ((act & bit) != 0) {
                    activeTicks.set(entId, (activeTicks.exists(entId) ? activeTicks.get(entId) : 0) + 1);
                    if ((air & bit) != 0) {
                        airTicks.set(entId, (airTicks.exists(entId) ? airTicks.get(entId) : 0) + 1);
                    }
                    if ((wal & bit) != 0) {
                        wallTicks.set(entId, (wallTicks.exists(entId) ? wallTicks.get(entId) : 0) + 1);
                    }
                }
            }
        }
        for (entId => acc in accByEnt) {
            var tot = activeTicks.exists(entId) ? activeTicks.get(entId) : 0;
            if (tot > 0) {
                var aCnt = airTicks.exists(entId) ? airTicks.get(entId) : 0;
                var wCnt = wallTicks.exists(entId) ? wallTicks.get(entId) : 0;
                acc.player.airPct = Math.round(aCnt * 100.0 / tot);
                acc.player.wallPct = Math.round(wCnt * 100.0 / tot);
            }
        }

        // Active (attacker -> victim) combo & string chains
        var chains = new Map<String, FoldChainState>();

        inline function flushTrue(ch:FoldChainState):Void {
            if (ch.trueHits >= 2) {
                var atk = accByEnt.get(ch.attackerId);
                if (atk != null) {
                    atk.player.trueCombos++;
                    var rounded = Math.round(ch.trueDmgF);
                    if (ch.trueHits > atk.player.bestComboHits
                        || (ch.trueHits == atk.player.bestComboHits && ch.trueDmgF > atk.bestComboDmgF)) {
                        atk.player.bestComboHits = ch.trueHits;
                        atk.bestComboDmgF = ch.trueDmgF;
                        atk.player.bestComboDamage = rounded;
                    }
                }
            }
            ch.trueHits = 0;
            ch.trueDmgF = 0.0;
        }

        inline function flushString(ch:FoldChainState):Void {
            if (ch.strHits >= 2) {
                var atk = accByEnt.get(ch.attackerId);
                if (atk != null) {
                    atk.player.strings++;
                    var rounded = Math.round(ch.strDmgF);
                    if (ch.strHits > atk.player.bestStringHits
                        || (ch.strHits == atk.player.bestStringHits && ch.strDmgF > atk.bestStringDmgF)) {
                        atk.player.bestStringHits = ch.strHits;
                        atk.bestStringDmgF = ch.strDmgF;
                        atk.player.bestStringDamage = rounded;
                    }
                }
            }
            ch.strHits = 0;
            ch.strDmgF = 0.0;
            ch.lastStrTick = 0;
        }

        inline function flushChain(ch:FoldChainState):Void {
            flushTrue(ch);
            flushString(ch);
            ch.hasLastHitKey = false;
        }

        inline function getChain(attackerId:Int, victimId:Int):FoldChainState {
            var k = attackerId + ":" + victimId;
            var ch = chains.get(k);
            if (ch == null) {
                ch = new FoldChainState(attackerId, victimId);
                chains.set(k, ch);
            }
            return ch;
        }

        var powerBySeq = new Map<String, GameReviewEvent>();
        for (ev in events) {
            var relMs = ev.tick > t0 ? (ev.tick - t0) : 0;
            if (ev.kind != GameReviewData.EV_INPUT) {
                var copy:GameReviewEvent = {
                    kind: ev.kind,
                    tick: relMs,
                    entA: ev.entA,
                    entB: ev.entB,
                    dirMask: ev.dirMask,
                    airborne: ev.airborne,
                    wasStunned: ev.wasStunned,
                    damage: ev.damage,
                    seq: ev.seq,
                    isThrow: ev.isThrow,
                    atkKey: ev.atkKey,
                    atkName: ev.atkName,
                    weaponKey: ev.weaponKey,
                    x: ev.x,
                    y: ev.y,
                    offStage: ev.offStage,
                    threat: ev.threat,
                    hitLanded: ev.hitLanded
                };
                match.events.push(copy);
                if (copy.kind == GameReviewData.EV_POWER_USE && copy.seq > 0) {
                    powerBySeq.set(copy.entA + ":" + (copy.isThrow ? "T" : "A") + ":" + copy.seq, copy);
                } else if (copy.kind == GameReviewData.EV_HIT && copy.seq > 0 && copy.entA != copy.entB) {
                    var src = powerBySeq.get(copy.entA + ":" + (copy.isThrow ? "T" : "A") + ":" + copy.seq);
                    if (src != null) src.hitLanded = true;
                }
            }
            switch (ev.kind) {
                case GameReviewData.EV_DODGE:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) {
                        acc.player.dodges++;
                        if (ev.airborne) acc.player.airDodges++;
                        var cell = GameReviewData.dodgeDirectionIndex(ev.dirMask);
                        acc.player.dodgeGrid[cell]++;
                    }

                case GameReviewData.EV_DASH:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) acc.player.dashes++;

                case GameReviewData.EV_JUMP:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null) acc.player.jumps++;

                case GameReviewData.EV_CLASH:
                    var a = accByEnt.get(ev.entA);
                    var b = accByEnt.get(ev.entB);
                    if (a != null) a.player.clashes++;
                    if (b != null && ev.entB != ev.entA) b.player.clashes++;

                case GameReviewData.EV_POWER_USE:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null && ev.atkKey != "") {
                        var atkAcc = acc.getOrCreateAttack(ev.atkKey, ev.atkName, ev.weaponKey);
                        atkAcc.atk.uses++;
                    }

                case GameReviewData.EV_HIT:
                    var atk = accByEnt.get(ev.entA);
                    var vic = accByEnt.get(ev.entB);
                    var dmg = ev.damage;
                    var isFriendly = isTeams && atk != null && vic != null && atk.player.team != 0 && atk.player.team == vic.player.team;

                    if (vic != null) {
                        vic.dmgTakenF += dmg;
                        var prevRounded = Math.round(vic.stockDmgF);
                        vic.stockDmgF += dmg;
                        var nextRounded = Math.round(vic.stockDmgF);
                        var curve = vic.player.damageCurve;
                        if (curve.length > 0 && relMs > curve[curve.length - 1].timeMs) {
                            curve.push(new GameReviewDamagePoint(relMs, prevRounded, false));
                        }
                        if (curve.length > 0 && curve[curve.length - 1].timeMs == relMs && !curve[curve.length - 1].isKO && curve[curve.length - 1].damage == nextRounded) {
                            // avoid duplicate identical point
                        } else {
                            curve.push(new GameReviewDamagePoint(relMs, nextRounded, false));
                        }
                    }

                    if (atk != null && !isFriendly && ev.entA != ev.entB) {
                        atk.dmgDealtF += dmg;
                        var atkAcc = atk.getOrCreateAttack(ev.atkKey, ev.atkName, ev.weaponKey);
                        atkAcc.dmgF += dmg;

                        // Multi-hit deduplication key
                        var hitKey = ev.isThrow ? -1 - ev.seq : (ev.seq > 0 ? ev.seq : ev.tick);
                        var ch = getChain(ev.entA, ev.entB);
                        var isNewHit = !ch.hasLastHitKey || ch.lastHitKey != hitKey;

                        if (isNewHit) {
                            atkAcc.atk.hits++;
                            ch.lastHitKey = hitKey;
                            ch.hasLastHitKey = true;

                            if (vic != null) {
                                vic.lastHitAttackerId = ev.entA;
                                vic.lastHitAttackKey = ev.atkKey;
                                vic.lastHitTick = ev.tick;
                            }

                            // Victim hitting back breaks victim -> attacker chains
                            var rev = chains.get(ev.entB + ":" + ev.entA);
                            if (rev != null) flushChain(rev);

                            // True combo tracking
                            if (ev.wasStunned && ch.trueHits >= 1) {
                                ch.trueHits++;
                                ch.trueDmgF += dmg;
                            } else {
                                flushTrue(ch);
                                ch.trueHits = 1;
                                ch.trueDmgF = dmg;
                            }

                            // String tracking
                            if (ch.strHits >= 1 && (ev.wasStunned || (ev.tick - ch.lastStrTick) <= GameReviewData.STRING_WINDOW_MS)) {
                                ch.strHits++;
                                ch.strDmgF += dmg;
                                ch.lastStrTick = ev.tick;
                            } else {
                                flushString(ch);
                                ch.strHits = 1;
                                ch.strDmgF = dmg;
                                ch.lastStrTick = ev.tick;
                            }
                        } else {
                            if (ch.trueHits >= 1) ch.trueDmgF += dmg;
                            if (ch.strHits >= 1) {
                                ch.strDmgF += dmg;
                                ch.lastStrTick = ev.tick;
                            }
                        }
                    }

                case GameReviewData.EV_KILL:
                    var vic = accByEnt.get(ev.entA);
                    var killerId = ev.entB;
                    if (vic != null) {
                        vic.player.falls++;
                        var koBy = 0;
                        var koAttack = "";
                        if (killerId <= 0 || killerId == ev.entA) {
                            vic.player.selfKos++;
                        } else {
                            var killer = accByEnt.get(killerId);
                            var teamKill = isTeams && killer != null && killer.player.team != 0 && killer.player.team == vic.player.team;
                            if (killer != null) koBy = killerId;
                            if (killer != null && vic.lastHitAttackerId == killerId && vic.lastHitAttackKey != "") {
                                var kAtk = killer.attackMap.get(vic.lastHitAttackKey);
                                if (kAtk != null) {
                                    koAttack = kAtk.atk.name;
                                    if (!teamKill) kAtk.atk.kos++;
                                }
                            }
                            if (killer != null && !teamKill) killer.player.kos++;
                        }
                        var peakRounded = Math.round(vic.stockDmgF);
                        var curve = vic.player.damageCurve;
                        if (curve.length > 0) {
                            var koPoint = new GameReviewDamagePoint(relMs, peakRounded, true);
                            koPoint.killerEnt = koBy;
                            koPoint.attack = koAttack;
                            curve.push(koPoint);
                        }
                        curve.push(new GameReviewDamagePoint(relMs, 0, false));
                        vic.stockDmgF = 0.0;
                        vic.lastHitAttackerId = 0;
                        vic.lastHitAttackKey = "";
                    }
                    for (ch in chains) {
                        if (ch.attackerId == ev.entA || ch.victimId == ev.entA) {
                            flushChain(ch);
                        }
                    }

                case GameReviewData.EV_INPUT:
                    var acc = accByEnt.get(ev.entA);
                    if (acc != null && numSecs > 0) {
                        var secIdx = Std.int(Math.floor(relMs / 1000.0));
                        if (secIdx >= 0 && secIdx < numSecs) {
                            acc.apsBuckets[secIdx] += ev.dirMask;
                        }
                    }

                default:
            }
        }

        for (ch in chains) {
            flushChain(ch);
        }

        for (acc in accByEnt) {
            var p = acc.player;
            p.damageDealt = Math.round(acc.dmgDealtF);
            p.damageTaken = Math.round(acc.dmgTakenF);

            if (numSecs > 0 && acc.apsBuckets.length == numSecs) {
                var sum = 0;
                var peak = acc.apsBuckets[0];
                var lowest = acc.apsBuckets[0];
                for (c in acc.apsBuckets) {
                    sum += c;
                    if (c > peak) peak = c;
                    if (c < lowest) lowest = c;
                }
                p.apsPeak = peak;
                p.apsLowest = lowest;
                p.apsAvg = Math.round((sum / numSecs) * 10.0) / 10.0;
                var sorted = acc.apsBuckets.copy();
                sorted.sort(function(a:Int, b:Int):Int return a - b);
                var mid = Std.int(numSecs / 2);
                if ((numSecs & 1) == 1) {
                    p.apsMedian = sorted[mid];
                } else {
                    p.apsMedian = Math.round(((sorted[mid - 1] + sorted[mid]) * 0.5) * 10.0) / 10.0;
                }
            }

            var endRounded = Math.round(acc.stockDmgF);
            var curve = p.damageCurve;
            if (curve.length == 0 || curve[curve.length - 1].timeMs < match.durationMs) {
                curve.push(new GameReviewDamagePoint(match.durationMs, endRounded, false));
            }

            var list:Array<GameReviewAttack> = [];
            for (aAcc in acc.attackMap) {
                aAcc.atk.damage = Math.round(aAcc.dmgF);
                if (aAcc.atk.uses > 0 || aAcc.atk.hits > 0 || aAcc.atk.damage > 0) {
                    list.push(aAcc.atk);
                }
            }
            list.sort(function(a:GameReviewAttack, b:GameReviewAttack):Int {
                if (b.damage != a.damage) return b.damage - a.damage;
                if (b.hits != a.hits) return b.hits - a.hits;
                return b.uses - a.uses;
            });
            p.attacks = list;
        }

        return match;
    }
}

/**
 * JSON sidecar persistence for replay Game Review data.
 * Uses `dirOverride` in unit tests and `Platform.dataPath("game-reviews")` in game runtime.
 */
class GameReviewStore {
    public static var dirOverride:Null<String> = null;
    static var cache:Map<String, Null<GameReviewMatch>> = new Map();

    public static function sanitizeKey(replayName:String):String {
        if (replayName == null) return "unknown.json";
        var base = replayName;
        var s1 = base.lastIndexOf("/");
        if (s1 >= 0) base = base.substr(s1 + 1);
        var s2 = base.lastIndexOf("\\");
        if (s2 >= 0) base = base.substr(s2 + 1);
        base = StringTools.trim(base);
        if (base == "") base = "unknown";
        var buf = new StringBuf();
        for (i in 0...base.length) {
            var c = base.charCodeAt(i);
            var ok = (c >= 48 && c <= 57) // 0-9
                || (c >= 65 && c <= 90) // A-Z
                || (c >= 97 && c <= 122) // a-z
                || c == 46 || c == 95 || c == 45 || c == 32 || c == 40 || c == 41 || c == 91 || c == 93;
            buf.addChar(ok ? c : 95);
        }
        return buf.toString() + ".json";
    }

    public static function baseDir():String {
        if (dirOverride != null && dirOverride != "") return dirOverride;
        return haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), "game-reviews"]);
    }

    public static function pathFor(replayName:String):String {
        return haxe.io.Path.join([baseDir(), sanitizeKey(replayName)]);
    }

    public static function clearCache():Void {
        cache = new Map();
    }

    public static function save(replayName:String, match:GameReviewMatch):Bool {
        if (replayName == null || replayName == "" || match == null) return false;
        #if sys
        try {
            var dir = baseDir();
            if (!sys.FileSystem.exists(dir)) {
                sys.FileSystem.createDirectory(dir);
            }
            var key = sanitizeKey(replayName);
            var p = haxe.io.Path.join([dir, key]);
            sys.io.File.saveContent(p, GameReviewData.toJson(match));
            cache.set(key, match);
            return true;
        } catch (_:Dynamic) {}
        #end
        return false;
    }

    public static function load(replayName:String):Null<GameReviewMatch> {
        if (replayName == null || replayName == "") return null;
        var key = sanitizeKey(replayName);
        if (cache.exists(key)) return cache.get(key);
        #if sys
        try {
            var p = haxe.io.Path.join([baseDir(), key]);
            if (!sys.FileSystem.exists(p) || sys.FileSystem.isDirectory(p)) {
                cache.set(key, null);
                return null;
            }
            var parsed = GameReviewData.fromJson(sys.io.File.getContent(p));
            cache.set(key, parsed);
            return parsed;
        } catch (_:Dynamic) {}
        #end
        return null;
    }

    public static function has(replayName:String):Bool {
        return load(replayName) != null;
    }
}
