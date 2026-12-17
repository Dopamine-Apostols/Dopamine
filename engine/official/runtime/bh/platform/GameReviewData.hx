package bh.platform;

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
        return GameReviewCodec.toJson(match);
    }

    public static function fromJson(raw:String):Null<GameReviewMatch> {
        return GameReviewCodec.fromJson(raw);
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
        offStage:Bool = false,
        dirMask:Int = 0
    ):Void {
        events.push({
            kind: GameReviewData.EV_HIT,
            tick: tick,
            entA: attackerId,
            entB: victimId,
            dirMask: dirMask,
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
        return GameReviewFoldBuilder.build(this, mode, mapName, isTeams, roster, startTick);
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
