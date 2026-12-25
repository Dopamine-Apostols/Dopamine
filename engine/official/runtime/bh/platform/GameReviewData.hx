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

class GameReviewEvent {
    public var kind:Int;
    public var tick:Int;
    public var entA:Int;
    public var entB:Int;
    public var dirMask:Int;
    public var airborne:Bool;
    public var wasStunned:Bool;
    public var damage:Float;
    public var seq:Int;
    public var isThrow:Bool;
    public var atkKey:String;
    public var atkName:String;
    public var weaponKey:String;
    public var x:Null<Int>;
    public var y:Null<Int>;
    public var offStage:Null<Bool>;
    public var threat:Null<Bool>;
    public var hitLanded:Null<Bool>;

    public function new(
        kind:Int,
        tick:Int,
        entA:Int,
        entB:Int = 0,
        dirMask:Int = 0,
        airborne:Bool = false,
        wasStunned:Bool = false,
        damage:Float = 0.0,
        seq:Int = 0,
        isThrow:Bool = false,
        atkKey:String = "",
        atkName:String = "",
        weaponKey:String = "",
        ?x:Null<Int>,
        ?y:Null<Int>,
        ?offStage:Null<Bool>,
        ?threat:Null<Bool>,
        ?hitLanded:Null<Bool>
    ) {
        this.kind = kind;
        this.tick = tick;
        this.entA = entA;
        this.entB = entB;
        this.dirMask = dirMask;
        this.airborne = airborne;
        this.wasStunned = wasStunned;
        this.damage = damage;
        this.seq = seq;
        this.isThrow = isThrow;
        this.atkKey = atkKey;
        this.atkName = atkName;
        this.weaponKey = weaponKey;
        this.x = x;
        this.y = y;
        this.offStage = offStage;
        this.threat = threat;
        this.hitLanded = hitLanded;
    }

    public function withTick(newTick:Int):GameReviewEvent {
        return new GameReviewEvent(
            kind, newTick, entA, entB, dirMask, airborne, wasStunned, damage, seq, isThrow,
            atkKey, atkName, weaponKey, x, y, offStage, threat, hitLanded
        );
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
        events.push(new GameReviewEvent(
            GameReviewData.EV_DODGE, tick, entId, 0, dirMask, airborne,
            false, 0.0, 0, false, "", "", "", x, y, offStage, threat
        ));
    }

    public function recordDash(tick:Int, entId:Int):Void {
        events.push(new GameReviewEvent(GameReviewData.EV_DASH, tick, entId));
    }

    public function recordJump(tick:Int, entId:Int):Void {
        events.push(new GameReviewEvent(GameReviewData.EV_JUMP, tick, entId));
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
        events.push(new GameReviewEvent(GameReviewData.EV_CLASH, tick, entA, entB));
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
        events.push(new GameReviewEvent(
            GameReviewData.EV_POWER_USE, tick, entId, 0, 0, false, false, 0.0,
            seq, isThrow, atkKey, atkName, weaponKey, x, y, offStage, threat, false
        ));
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
        events.push(new GameReviewEvent(
            GameReviewData.EV_HIT, tick, attackerId, victimId, dirMask, false, wasStunned,
            damage, seq, isThrow, atkKey, atkName, weaponKey, x, y, offStage
        ));
    }

    public function recordKill(tick:Int, victimId:Int, killerId:Int, x:Int = 0, y:Int = 0, offStage:Bool = false):Void {
        events.push(new GameReviewEvent(
            GameReviewData.EV_KILL, tick, victimId, killerId, 0, false, false,
            0.0, 0, false, "", "", "", x, y, offStage
        ));
    }

    public function recordInputPresses(tick:Int, entId:Int, count:Int):Void {
        if (count <= 0) return;
        events.push(new GameReviewEvent(GameReviewData.EV_INPUT, tick, entId, 0, count));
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
    static inline var CACHE_MAX:Int = 8;
    static var cache:Map<String, GameReviewMatch> = new Map();
    static var cacheOrder:Array<String> = [];
    static var missing:Map<String, Bool> = new Map();

    static function cacheTouch(key:String):Void {
        var idx = cacheOrder.indexOf(key);
        if (idx >= 0) cacheOrder.splice(idx, 1);
        cacheOrder.push(key);
    }

    static function cachePut(key:String, match:GameReviewMatch):Void {
        missing.remove(key);
        cache.set(key, match);
        cacheTouch(key);
        while (cacheOrder.length > CACHE_MAX) {
            var evict = cacheOrder.shift();
            if (evict != null) cache.remove(evict);
        }
    }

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
        cacheOrder = [];
        missing = new Map();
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
            var json = withMatchLock(() -> GameReviewData.toJson(match));
            writeAtomic(p, json);
            cachePut(key, match);
            return true;
        } catch (_:Dynamic) {}
        #end
        return false;
    }

    #if (hl && sys)
    static var matchMutex:sys.thread.Mutex = new sys.thread.Mutex();
    static var saveQueue:sys.thread.Deque<{dir:String, path:String, match:GameReviewMatch}> = null;
    static var saveStateMutex:sys.thread.Mutex = new sys.thread.Mutex();
    static var pendingSaves:Int = 0;

    static function ensureWriter():Void {
        if (saveQueue != null) return;
        saveQueue = new sys.thread.Deque();
        sys.thread.Thread.create(function() {
            while (true) {
                var job = saveQueue.pop(true);
                if (job == null) continue;
                try {
                    if (!sys.FileSystem.exists(job.dir)) {
                        sys.FileSystem.createDirectory(job.dir);
                    }
                    var json = withMatchLock(() -> GameReviewData.toJson(job.match));
                    writeAtomic(job.path, json);
                } catch (_:Dynamic) {}
                saveStateMutex.acquire();
                if (pendingSaves > 0) pendingSaves--;
                saveStateMutex.release();
            }
        });
    }
    #end

    public static function withMatchLock<T>(fn:Void->T):T {
        #if (hl && sys)
        matchMutex.acquire();
        try {
            var r = fn();
            matchMutex.release();
            return r;
        } catch (e:Dynamic) {
            matchMutex.release();
            throw e;
        }
        #else
        return fn();
        #end
    }

    #if sys
    static function writeAtomic(path:String, content:String):Void {
        var tmp = path + ".tmp";
        try {
            sys.io.File.saveContent(tmp, content);
            try sys.FileSystem.rename(tmp, path) catch (_:Dynamic) {
                sys.io.File.saveContent(path, content);
                try sys.FileSystem.deleteFile(tmp) catch (_:Dynamic) {}
            }
        } catch (_:Dynamic) {
            try sys.FileSystem.deleteFile(tmp) catch (_:Dynamic) {}
            sys.io.File.saveContent(path, content);
        }
    }
    #end

    /** Cache immediately on main thread and serialize + write sidecar JSON off-thread on HashLink. */
    public static function saveAsync(replayName:String, match:GameReviewMatch):Bool {
        if (replayName == null || replayName == "" || match == null) return false;
        #if (hl && sys)
        try {
            var dir = baseDir();
            var key = sanitizeKey(replayName);
            var p = haxe.io.Path.join([dir, key]);
            cachePut(key, match);
            ensureWriter();
            saveStateMutex.acquire();
            pendingSaves++;
            saveStateMutex.release();
            try {
                saveQueue.add({dir: dir, path: p, match: match});
            } catch (e:Dynamic) {
                saveStateMutex.acquire();
                if (pendingSaves > 0) pendingSaves--;
                saveStateMutex.release();
                throw e;
            }
            return true;
        } catch (_:Dynamic) {
            return false;
        }
        #else
        return save(replayName, match);
        #end
    }

    public static function flushAsync(timeoutSec:Float = 1.0):Void {
        #if (hl && sys)
        if (saveQueue == null) return;
        var deadline = Sys.time() + timeoutSec;
        while (Sys.time() < deadline) {
            saveStateMutex.acquire();
            var left = pendingSaves;
            saveStateMutex.release();
            if (left <= 0) return;
            Sys.sleep(0.002);
        }
        #end
    }

    public static function load(replayName:String):Null<GameReviewMatch> {
        if (replayName == null || replayName == "") return null;
        var key = sanitizeKey(replayName);
        if (cache.exists(key)) {
            cacheTouch(key);
            return cache.get(key);
        }
        if (missing.exists(key)) return null;
        #if sys
        try {
            var p = haxe.io.Path.join([baseDir(), key]);
            if (!sys.FileSystem.exists(p) || sys.FileSystem.isDirectory(p)) {
                missing.set(key, true);
                return null;
            }
            var parsed = GameReviewData.fromJson(sys.io.File.getContent(p));
            if (parsed != null) cachePut(key, parsed) else missing.set(key, true);
            return parsed;
        } catch (_:Dynamic) {}
        #end
        return null;
    }

    public static function has(replayName:String):Bool {
        return load(replayName) != null;
    }
}
