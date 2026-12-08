package bh.platform;

import flash.display.DisplayObject;
import flash.net.URLLoader;
import flash.net.URLRequest;
import flash.net.URLRequestHeader;

class RankedSummary {
    public var elo:Int = 0;
    public var peak:Int = 0;
    public var games:Int = 0;
    public var wins:Int = 0;
    public var tier:String = "";
    public var star:Int = 0;
    public var region:String = "";
    public var globalRank:Int = 0;
    public var regionRank:Int = 0;
    public var hasData:Bool = false;

    public function new() {}

    public function losses():Int {
        return games >= wins ? games - wins : 0;
    }
}

class LegendStat {
    public var legendId:Int = 0;
    public var name:String = "";
    public var portrait:String = "";
    public var portraitFile:String = "";
    public var weapon1:String = "";
    public var weapon2:String = "";
    public var level:Int = 0;
    public var xp:Float = 0;
    public var xpPercent:Float = 0;
    public var games:Int = 0;
    public var wins:Int = 0;
    public var matchTime:Float = 0;
    public var kos:Int = 0;
    public var falls:Int = 0;
    public var suicides:Int = 0;
    public var teamKos:Int = 0;
    public var damageDealt:Float = 0;
    public var damageTaken:Float = 0;
    public var dmgW1:Float = 0;
    public var dmgW2:Float = 0;
    public var koW1:Int = 0;
    public var koW2:Int = 0;
    public var timeW1:Float = 0;
    public var timeW2:Float = 0;
    public var dmgUnarmed:Float = 0;
    public var koUnarmed:Int = 0;
    public var dmgThrown:Float = 0;
    public var koThrown:Int = 0;
    public var dmgGadgets:Float = 0;
    public var koGadgets:Int = 0;
    public var rankedElo:Int = 0;
    public var rankedPeak:Int = 0;
    public var rankedGames:Int = 0;
    public var rankedWins:Int = 0;
    public var rankedTier:String = "";
    public var rankedStar:Int = 0;

    public function new(legendId:Int = 0) {
        this.legendId = legendId;
    }

    public function losses():Int {
        return games >= wins ? games - wins : 0;
    }

    public function rankedLosses():Int {
        return rankedGames >= rankedWins ? rankedGames - rankedWins : 0;
    }

    public function kd():Float {
        return falls > 0 ? kos / falls : (kos > 0 ? kos * 1.0 : 0.0);
    }
}

class WeaponStat {
    public var weaponKey:String = "";
    public var displayName:String = "";
    public var games:Int = 0;
    public var wins:Int = 0;
    public var timeHeld:Float = 0;
    public var damage:Float = 0;
    public var kos:Int = 0;
    public var legendCount:Int = 0;
    public var isSpecial:Bool = false;

    public function new(weaponKey:String, displayName:String, isSpecial:Bool = false) {
        this.weaponKey = weaponKey;
        this.displayName = displayName;
        this.isSpecial = isSpecial;
    }

    public function dps():Float {
        return timeHeld > 0 ? damage / timeHeld : 0.0;
    }

    public function secPerKo():Float {
        return kos > 0 && timeHeld > 0 ? timeHeld / kos : 0.0;
    }
}

class TeamEntry {
    public var teamName:String = "";
    public var partnerName:String = "";
    public var id1:Int = 0;
    public var id2:Int = 0;
    public var rating:Int = 0;
    public var peak:Int = 0;
    public var tier:String = "";
    public var star:Int = 0;
    public var games:Int = 0;
    public var wins:Int = 0;
    public var region:String = "";

    public function new() {}

    public function losses():Int {
        return games >= wins ? games - wins : 0;
    }
}

class ClanInfo {
    public var clanId:Int = 0;
    public var name:String = "";
    public var xp:Float = 0;
    public var createDate:Float = 0;
    public var memberRank:String = "";
    public var memberXp:Float = 0;
    public var memberJoinDate:Float = 0;
    public var memberCount:Int = 0;

    public function new() {}
}

class ProfileData {
    public var userId:Int = 0;
    public var name:String = "";
    public var region:String = "";
    public var level:Int = 0;
    public var xp:Float = 0;
    public var xpPercent:Float = 0;

    public var games:Int = 0;
    public var wins:Int = 0;
    public var matchTime:Float = 0;
    public var kos:Int = 0;
    public var falls:Int = 0;
    public var suicides:Int = 0;
    public var teamKos:Int = 0;
    public var damageDealt:Float = 0;
    public var damageTaken:Float = 0;
    public var dmgUnarmed:Float = 0;
    public var koUnarmed:Int = 0;
    public var dmgThrown:Float = 0;
    public var koThrown:Int = 0;
    public var dmgGadgets:Float = 0;
    public var koGadgets:Int = 0;

    public var koBomb:Int = 0;
    public var dmgBomb:Float = 0;
    public var koMine:Int = 0;
    public var dmgMine:Float = 0;
    public var koSpikeball:Int = 0;
    public var dmgSpikeball:Float = 0;
    public var koSnowball:Int = 0;
    public var dmgSnowball:Float = 0;
    public var koSidekick:Int = 0;
    public var dmgSidekick:Float = 0;

    public var ranked1v1:RankedSummary = new RankedSummary();
    public var ranked3v3:RankedSummary = new RankedSummary();
    public var teams:Array<TeamEntry> = [];
    public var legends:Array<LegendStat> = [];
    public var weapons:Array<WeaponStat> = [];
    public var clan:Null<ClanInfo> = null;

    public var allDone:Bool = false;
    public var allFailed:Bool = false;
    public var rankedDone:Bool = false;
    public var rankedFailed:Bool = false;
    public var teamsDone:Bool = false;
    public var teamsFailed:Bool = false;
    public var r3v3Done:Bool = false;
    public var guildDone:Bool = false;

    public var generation:Int = 0;

    public function new(userId:Int = 0, name:String = "") {
        this.userId = userId;
        this.name = name;
    }

    public function losses():Int {
        return games >= wins ? games - wins : 0;
    }

    public function kd():Float {
        return falls > 0 ? kos / falls : (kos > 0 ? kos * 1.0 : 0.0);
    }

    public function weaponDamage():Float {
        var total = 0.0;
        for (l in legends) total += l.dmgW1 + l.dmgW2;
        return total;
    }

    public function isLoading():Bool {
        return !(allDone && rankedDone && teamsDone && r3v3Done && guildDone);
    }

    public function anyError():Bool {
        return allFailed && rankedFailed && teamsFailed;
    }

    public function loadingSummary():String {
        var done = 0;
        if (allDone) done++;
        if (rankedDone) done++;
        if (teamsDone) done++;
        if (r3v3Done) done++;
        if (guildDone) done++;
        if (done < 5) return "SYNCING " + done + "/5";
        if (anyError()) return "API UNAVAILABLE";
        if (allFailed || rankedFailed) return "PARTIAL DATA";
        return "LIVE API";
    }
}

typedef GloryEstimate = {
    eligible:Bool,
    peak:Int,
    wins:Int,
    fromRating:Int,
    fromWins:Int,
    total:Int
};

/**
 * Keyless Brawlhalla v1 API client, profile cache, legend/weapon aggregator,
 * Glory & Elo soft-reset math, and asset helpers for the Profile Analyzer.
 */
class ProfileStats {
    static inline var API = "https://api.brawlhalla.com";
    static inline var CACHE_MS:Int = 120000;
    static inline var CACHE_MAX:Int = 64;
    static inline var RETRY_MS:Int = 1000;

    static var profileCache:Map<Int, {at:Int, data:ProfileData}> = new Map();
    static var profileCacheSize:Int = 0;

    static var WEAPON_NAMES:Map<String, String> = [
        "Sword" => "Sword",
        "Hammer" => "Grapple Hammer",
        "RocketLance" => "Rocket Lance",
        "Lance" => "Rocket Lance",
        "Pistol" => "Blasters",
        "Blasters" => "Blasters",
        "Spear" => "Spear",
        "Katar" => "Katars",
        "Katars" => "Katars",
        "Axe" => "Axe",
        "Bow" => "Bow",
        "Fists" => "Gauntlets",
        "Gauntlets" => "Gauntlets",
        "Scythe" => "Scythe",
        "Cannon" => "Cannon",
        "Orb" => "Orb",
        "Greatsword" => "Greatsword",
        "Boots" => "Battle Boots",
        "BattleBoots" => "Battle Boots",
        "Chakram" => "Chakram",
        "Unarmed" => "Unarmed",
        "Thrown" => "Thrown"
    ];

    public static function clearCache():Void {
        profileCache.clear();
        profileCacheSize = 0;
    }

    public static function cacheGet(userId:Int, now:Int):Null<ProfileData> {
        var hit = profileCache.get(userId);
        if (hit == null) return null;
        var age = now - hit.at;
        if (age < 0 || age >= CACHE_MS) {
            profileCache.remove(userId);
            if (profileCacheSize > 0) profileCacheSize--;
            return null;
        }
        return hit.data;
    }

    public static function cachePut(userId:Int, data:ProfileData, now:Int):Void {
        if (userId <= 0 || data == null) return;
        if (!profileCache.exists(userId)) {
            if (profileCacheSize >= CACHE_MAX) {
                profileCache.clear();
                profileCacheSize = 0;
            }
            profileCacheSize++;
        }
        profileCache.set(userId, {at: now, data: data});
    }

    public static function weaponDisplayName(key:String):String {
        if (key == null || key == "") return "Unknown";
        var mapped = WEAPON_NAMES.get(key);
        return mapped != null ? mapped : key;
    }

    public static function weaponIcon(key:String):Null<DisplayObject> {
        if (key == null || key == "" || key == "Unarmed" || key == "Thrown") return null;
        try {
            var obj:Dynamic = UIManager.CreateUIObject("a_WeaponIcon_" + key, "UI_Icons");
            if (obj != null && Std.isOfType(obj, DisplayObject)) {
                return cast obj;
            }
        } catch (_:Dynamic) {}
        return null;
    }

    /** Seeds local player 1v1 ranked info from the game's RatingInfo when available. */
    public static function seedLocalPlayer(profile:ProfileData, core:Dynamic):Void {
        if (profile == null || core == null || profile.userId <= 0) return;
        try {
            var line = RankedStats.fromPreview(core, {userID: profile.userId}, true);
            if (line.elo > 0 || line.games > 0) {
                var r = profile.ranked1v1;
                if (r.elo <= 0 && line.elo > 0) r.elo = line.elo;
                if (r.peak <= 0 && line.peak > 0) r.peak = line.peak;
                if (r.games <= 0 && line.games >= 0) r.games = line.games;
                if (r.wins <= 0 && line.wins >= 0) r.wins = line.wins;
                if (r.regionRank <= 0 && line.rank > 0) r.regionRank = line.rank;
                if (r.star <= 0) {
                    var s = line.tierStar();
                    if (s > 0) {
                        r.star = s;
                        r.tier = RankedStats.tierLabel(s);
                    }
                }
                r.hasData = true;
            }
        } catch (_:Dynamic) {}
    }

    /**
     * Fetches complete stats from the keyless Brawlhalla v1 API (`mode=all`, `mode=ranked_1v1`,
     * `teams`, `mode=ranked_3v3`, `guild`). Calls `onUpdate(profile)` progressively as replies arrive.
     */
    public static function fetchProfile(
        userId:Int,
        initialName:String,
        forceRefresh:Bool,
        onUpdate:ProfileData->Void
    ):ProfileData {
        var now = port.runtime.As3.getTimer();
        if (!forceRefresh) {
            var cached = cacheGet(userId, now);
            if (cached != null) {
                if (initialName != null && initialName != "" && cached.name == "") {
                    cached.name = initialName;
                }
                if (!cached.isLoading()) {
                    notify(onUpdate, cached);
                    return cached;
                }
            }
        }

        var profile = new ProfileData(userId, initialName != null ? initialName : "");
        profile.generation = now;
        cachePut(userId, profile, now);

        if (userId <= 0) {
            profile.allDone = true;
            profile.allFailed = true;
            profile.rankedDone = true;
            profile.rankedFailed = true;
            profile.teamsDone = true;
            profile.teamsFailed = true;
            profile.r3v3Done = true;
            profile.guildDone = true;
            notify(onUpdate, profile);
            return profile;
        }

        // Reuse RankedStats caches immediately if already fetched on loading screen
        if (!forceRefresh) {
            var cached1v1 = RankedStats.cacheGet(userId, now);
            if (cached1v1 != null) {
                applyRanked1v1(profile, cached1v1);
                profile.rankedDone = true;
            }
            var cachedTeams = RankedStats.teamCacheGet(userId, now);
            if (cachedTeams != null) {
                applyTeams(profile, cachedTeams);
                profile.teamsDone = true;
            }
        }

        // 1. Lifetime stats + legend/weapon breakdown
        fetchJson(
            API + "/v1/player/stats?brawlhalla_id=" + userId + "&mode=all",
            true,
            2,
            function(data:Dynamic):Void {
                if (data != null) applyAllStats(profile, data);
                else profile.allFailed = true;
                profile.allDone = true;
                notify(onUpdate, profile);
            }
        );

        // 2. Ranked 1v1 stats (unless cached)
        if (!profile.rankedDone) {
            scheduleFetch(60, function():Void {
                fetchJson(
                    API + "/v1/player/stats?brawlhalla_id=" + userId + "&mode=ranked_1v1",
                    true,
                    2,
                    function(data:Dynamic):Void {
                        if (data != null) {
                            RankedStats.cachePut(userId, data, port.runtime.As3.getTimer());
                            applyRanked1v1(profile, data);
                        } else {
                            profile.rankedFailed = true;
                        }
                        profile.rankedDone = true;
                        notify(onUpdate, profile);
                    }
                );
            });
        }

        // 3. Ranked 2v2 teams (unless cached)
        if (!profile.teamsDone) {
            scheduleFetch(140, function():Void {
                fetchJson(
                    API + "/v1/player/teams?brawlhalla_id=" + userId,
                    false,
                    1,
                    function(data:Dynamic):Void {
                        if (data != null) {
                            RankedStats.teamCachePut(userId, data, port.runtime.As3.getTimer());
                            applyTeams(profile, data);
                        } else {
                            profile.teamsFailed = true;
                        }
                        profile.teamsDone = true;
                        notify(onUpdate, profile);
                    }
                );
            });
        }

        // 4. Ranked 3v3 / seasonal queue
        scheduleFetch(220, function():Void {
            fetchJson(
                API + "/v1/player/stats?brawlhalla_id=" + userId + "&mode=ranked_3v3",
                false,
                1,
                function(data:Dynamic):Void {
                    if (data != null) applyRanked3v3(profile, data);
                    profile.r3v3Done = true;
                    notify(onUpdate, profile);
                }
            );
        });

        // 5. Guild / Clan info
        scheduleFetch(300, function():Void {
            fetchJson(
                API + "/v1/player/guild?brawlhalla_id=" + userId,
                false,
                1,
                function(data:Dynamic):Void {
                    if (data != null) applyGuild(profile, data);
                    profile.guildDone = true;
                    notify(onUpdate, profile);
                }
            );
        });

        notify(onUpdate, profile);
        return profile;
    }

    static function scheduleFetch(delayMs:Int, fn:Void->Void):Void {
        #if eval
        fn();
        #else
        try {
            haxe.Timer.delay(fn, delayMs);
        } catch (_:Dynamic) {
            fn();
        }
        #end
    }

    static function fetchJson(
        url:String,
        retry404:Bool,
        retriesLeft:Int,
        done:Null<Dynamic>->Void
    ):Void {
        var request = new URLRequest(url);
        request.requestHeaders = [
            new URLRequestHeader("Accept", "application/json"),
            new URLRequestHeader("User-Agent", "DopamineBH")
        ];
        var loader = new URLLoader();
        var status = 0;
        loader.addEventListener("httpStatus", function(e:Dynamic):Void {
            try {
                status = port.runtime.As3.toInt(e.status);
            } catch (_:Dynamic) {}
        });
        loader.addEventListener("complete", function(_:Dynamic):Void {
            var parsed:Dynamic = null;
            try {
                parsed = haxe.Json.parse(Std.string(loader.data));
            } catch (_:Dynamic) {
                Platform.log("profile stats: unreadable reply from " + url);
            }
            done(parsed);
        });
        loader.addEventListener("ioError", function(_:Dynamic):Void {
            var canRetry = retriesLeft > 0 && (
                status == 429 || status == 502 || status == 503 || status == 0
                || (retry404 && status == 404)
            );
            if (canRetry) {
                scheduleFetch(RETRY_MS, function():Void {
                    fetchJson(url, retry404, retriesLeft - 1, done);
                });
                return;
            }
            if (status != 404) {
                Platform.log("profile stats: HTTP " + status + " on " + url);
            }
            done(null);
        });
        try {
            loader.load(request);
        } catch (e:Dynamic) {
            Platform.log("profile stats: request failed: " + Std.string(e));
            done(null);
        }
    }

    static function notify(cb:ProfileData->Void, profile:ProfileData):Void {
        if (cb == null) return;
        try cb(profile) catch (e:Dynamic) Platform.log("profile stats cb: " + Std.string(e));
    }

    public static function applyAllStats(profile:ProfileData, data:Dynamic):Void {
        if (profile == null || data == null || !Reflect.isObject(data)) return;

        var nm = strAny(data, ["name", "player_name"]);
        if (nm != "") profile.name = nm;
        var reg = strAny(data, ["region"]);
        if (reg != "") profile.region = reg;

        var lvl = intAny(data, ["level"]);
        if (lvl > 0) profile.level = lvl;
        var xp = floatAny(data, ["xp"]);
        if (xp >= 0) profile.xp = xp;
        var xpp = floatAny(data, ["xp_percentage", "xp_percent"]);
        if (xpp >= 0) profile.xpPercent = xpp;

        var g = intAny(data, ["games"]);
        if (g >= 0) profile.games = g;
        var w = intAny(data, ["wins"]);
        if (w >= 0) profile.wins = w;
        var mt = floatAny(data, ["match_time", "matchtime"]);
        if (mt >= 0) profile.matchTime = mt;
        var ks = intAny(data, ["kos"]);
        if (ks >= 0) profile.kos = ks;
        var fl = intAny(data, ["falls"]);
        if (fl >= 0) profile.falls = fl;
        var su = intAny(data, ["suicides"]);
        if (su >= 0) profile.suicides = su;
        var tk = intAny(data, ["team_kos", "teamkos"]);
        if (tk >= 0) profile.teamKos = tk;
        var dd = floatAny(data, ["damage_dealt", "damagedealt"]);
        if (dd >= 0) profile.damageDealt = dd;
        var dt = floatAny(data, ["damage_taken", "damagetaken"]);
        if (dt >= 0) profile.damageTaken = dt;

        // Gadgets
        var db = floatAny(data, ["damage_bomb", "damagebomb"]);
        if (db >= 0) profile.dmgBomb = db;
        var kb = intAny(data, ["ko_bomb", "kobomb"]);
        if (kb >= 0) profile.koBomb = kb;

        var dm = floatAny(data, ["damage_mine", "damagemine"]);
        if (dm >= 0) profile.dmgMine = dm;
        var km = intAny(data, ["ko_mine", "komine"]);
        if (km >= 0) profile.koMine = km;

        var ds = floatAny(data, ["damage_spikeball", "damagespikeball"]);
        if (ds >= 0) profile.dmgSpikeball = ds;
        var ksp = intAny(data, ["ko_spikeball", "kospikeball"]);
        if (ksp >= 0) profile.koSpikeball = ksp;

        var dsn = floatAny(data, ["damage_snowball", "damagesnowball"]);
        if (dsn >= 0) profile.dmgSnowball = dsn;
        var ksn = intAny(data, ["ko_snowball", "kosnowball"]);
        if (ksn >= 0) profile.koSnowball = ksn;

        var dsk = floatAny(data, ["damage_sidekick", "damagesidekick"]);
        if (dsk >= 0) profile.dmgSidekick = dsk;
        var ksk = intAny(data, ["ko_sidekick", "kosidekick"]);
        if (ksk >= 0) profile.koSidekick = ksk;

        // Optional nested clan inside mode=all
        var clanObj:Dynamic = Reflect.field(data, "clan");
        if (clanObj == null) clanObj = Reflect.field(data, "guild");
        if (clanObj != null && Reflect.isObject(clanObj) && profile.clan == null) {
            applyGuild(profile, clanObj);
        }

        // Legends list
        var rawLegends:Dynamic = Reflect.field(data, "legends");
        if (Std.isOfType(rawLegends, Array)) {
            var list:Array<Dynamic> = cast rawLegends;
            var sumTime = 0.0;
            var sumKos = 0;
            var sumFalls = 0;
            var sumSuicides = 0;
            var sumTeamKos = 0;
            var sumDmgDealt = 0.0;
            var sumDmgTaken = 0.0;
            var sumDmgUnarmed = 0.0;
            var sumKoUnarmed = 0;
            var sumDmgThrown = 0.0;
            var sumKoThrown = 0;
            var sumDmgGadgets = 0.0;
            var sumKoGadgets = 0;

            for (entry in list) {
                if (entry == null || !Reflect.isObject(entry)) continue;
                var lid = intAny(entry, ["legend_id", "id"]);
                if (lid <= 0) continue;
                var leg = getOrCreateLegend(profile, lid);

                var rawKey = strAny(entry, ["legend_name_key", "name"]);
                resolveHeroMeta(leg, rawKey);

                var llvl = intAny(entry, ["level"]);
                if (llvl > 0) leg.level = llvl;
                var lxp = floatAny(entry, ["xp"]);
                if (lxp >= 0) leg.xp = lxp;
                var lxpp = floatAny(entry, ["xp_percentage", "xp_percent"]);
                if (lxpp >= 0) leg.xpPercent = lxpp;

                var lg = intAny(entry, ["games"]);
                if (lg >= 0) leg.games = lg;
                var lw = intAny(entry, ["wins"]);
                if (lw >= 0) leg.wins = lw;
                var lmt = floatAny(entry, ["match_time", "matchtime"]);
                if (lmt >= 0) leg.matchTime = lmt;
                var lko = intAny(entry, ["kos"]);
                if (lko >= 0) leg.kos = lko;
                var lfl = intAny(entry, ["falls"]);
                if (lfl >= 0) leg.falls = lfl;
                var lsu = intAny(entry, ["suicides"]);
                if (lsu >= 0) leg.suicides = lsu;
                var ltk = intAny(entry, ["team_kos", "teamkos"]);
                if (ltk >= 0) leg.teamKos = ltk;
                var ldd = floatAny(entry, ["damage_dealt", "damagedealt"]);
                if (ldd >= 0) leg.damageDealt = ldd;
                var ldt = floatAny(entry, ["damage_taken", "damagetaken"]);
                if (ldt >= 0) leg.damageTaken = ldt;

                var dw1 = floatAny(entry, ["damage_weapon_one", "damageweaponone"]);
                if (dw1 >= 0) leg.dmgW1 = dw1;
                var dw2 = floatAny(entry, ["damage_weapon_two", "damageweapontwo"]);
                if (dw2 >= 0) leg.dmgW2 = dw2;
                var kw1 = intAny(entry, ["ko_weapon_one", "koweaponone"]);
                if (kw1 >= 0) leg.koW1 = kw1;
                var kw2 = intAny(entry, ["ko_weapon_two", "koweapontwo"]);
                if (kw2 >= 0) leg.koW2 = kw2;
                var tw1 = floatAny(entry, ["time_held_weapon_one", "timeheldweaponone"]);
                if (tw1 >= 0) leg.timeW1 = tw1;
                var tw2 = floatAny(entry, ["time_held_weapon_two", "timeheldweapontwo"]);
                if (tw2 >= 0) leg.timeW2 = tw2;

                var du = floatAny(entry, ["damage_unarmed", "damageunarmed"]);
                if (du >= 0) leg.dmgUnarmed = du;
                var ku = intAny(entry, ["ko_unarmed", "kounarmed"]);
                if (ku >= 0) leg.koUnarmed = ku;
                var dth = floatAny(entry, ["damage_thrown_item", "damagethrownitem"]);
                if (dth >= 0) leg.dmgThrown = dth;
                var kth = intAny(entry, ["ko_thrown_item", "kothrownitem"]);
                if (kth >= 0) leg.koThrown = kth;
                var dg = floatAny(entry, ["damage_gadgets", "damagegadgets"]);
                if (dg >= 0) leg.dmgGadgets = dg;
                var kg = intAny(entry, ["ko_gadgets", "kogadgets"]);
                if (kg >= 0) leg.koGadgets = kg;

                sumTime += leg.matchTime;
                sumKos += leg.kos;
                sumFalls += leg.falls;
                sumSuicides += leg.suicides;
                sumTeamKos += leg.teamKos;
                sumDmgDealt += leg.damageDealt;
                sumDmgTaken += leg.damageTaken;
                sumDmgUnarmed += leg.dmgUnarmed;
                sumKoUnarmed += leg.koUnarmed;
                sumDmgThrown += leg.dmgThrown;
                sumKoThrown += leg.koThrown;
                sumDmgGadgets += leg.dmgGadgets;
                sumKoGadgets += leg.koGadgets;
            }

            // Backfill top-level sums when the endpoint omits them or sets them to 0
            if (profile.matchTime <= 0 && sumTime > 0) profile.matchTime = sumTime;
            if (profile.kos <= 0 && sumKos > 0) profile.kos = sumKos;
            if (profile.falls <= 0 && sumFalls > 0) profile.falls = sumFalls;
            if (profile.suicides <= 0 && sumSuicides > 0) profile.suicides = sumSuicides;
            if (profile.teamKos <= 0 && sumTeamKos > 0) profile.teamKos = sumTeamKos;
            if (profile.damageDealt <= 0 && sumDmgDealt > 0) profile.damageDealt = sumDmgDealt;
            if (profile.damageTaken <= 0 && sumDmgTaken > 0) profile.damageTaken = sumDmgTaken;
            profile.dmgUnarmed = sumDmgUnarmed;
            profile.koUnarmed = sumKoUnarmed;
            profile.dmgThrown = sumDmgThrown;
            profile.koThrown = sumKoThrown;
            profile.dmgGadgets = sumDmgGadgets;
            profile.koGadgets = sumKoGadgets;

            rebuildWeapons(profile);
        }
    }

    public static function applyRanked1v1(profile:ProfileData, data:Dynamic):Void {
        if (profile == null || data == null || !Reflect.isObject(data)) return;
        var nm = strAny(data, ["name", "player_name"]);
        if (nm != "" && profile.name == "") profile.name = nm;
        var reg = strAny(data, ["region"]);
        if (reg != "") profile.region = reg;

        applyRankedSummary(profile.ranked1v1, data);

        var rawLegends:Dynamic = Reflect.field(data, "legends");
        if (Std.isOfType(rawLegends, Array)) {
            var list:Array<Dynamic> = cast rawLegends;
            for (entry in list) {
                if (entry == null || !Reflect.isObject(entry)) continue;
                var lid = intAny(entry, ["legend_id", "id"]);
                if (lid <= 0) continue;
                var leg = getOrCreateLegend(profile, lid);
                resolveHeroMeta(leg, strAny(entry, ["legend_name_key", "name"]));
                var lr = intAny(entry, ["rating", "elo"]);
                var lp = intAny(entry, ["peak_rating", "peak"]);
                var lg = intAny(entry, ["games"]);
                var lw = intAny(entry, ["wins"]);
                var lt = strAny(entry, ["tier"]);
                if (lr > 0) leg.rankedElo = lr;
                if (lp > 0) leg.rankedPeak = lp;
                if (leg.rankedElo > 0 && leg.rankedPeak < leg.rankedElo) leg.rankedPeak = leg.rankedElo;
                if (lg >= 0) leg.rankedGames = lg;
                if (lw >= 0) leg.rankedWins = lw;
                if (lt != "") {
                    leg.rankedTier = lt;
                    var ls = RankedStats.starFromTierName(lt);
                    if (ls >= 0) leg.rankedStar = ls;
                } else if (leg.rankedElo > 0) {
                    leg.rankedStar = RankedStats.starFromElo(leg.rankedElo);
                    leg.rankedTier = RankedStats.tierLabel(leg.rankedStar);
                }
            }
        }
    }

    public static function applyRanked3v3(profile:ProfileData, data:Dynamic):Void {
        if (profile == null || data == null || !Reflect.isObject(data)) return;
        applyRankedSummary(profile.ranked3v3, data);
    }

    static function applyRankedSummary(summary:RankedSummary, data:Dynamic):Void {
        var r = intAny(data, ["rating", "elo"]);
        var p = intAny(data, ["peak_rating", "peak"]);
        var g = intAny(data, ["games"]);
        var w = intAny(data, ["wins"]);
        var t = strAny(data, ["tier"]);
        var reg = strAny(data, ["region"]);
        var gr = intAny(data, ["global_rank"]);
        var rr = RankedStats.extractRank(data);

        if (r > 0) summary.elo = r;
        if (p > 0) summary.peak = p;
        if (summary.elo > 0 && summary.peak < summary.elo) summary.peak = summary.elo;
        if (g >= 0) summary.games = g;
        if (w >= 0) summary.wins = w;
        if (reg != "") summary.region = reg;
        if (gr > 0) summary.globalRank = gr;
        if (rr > 0) summary.regionRank = rr;
        if (t != "") {
            summary.tier = t;
            var s = RankedStats.starFromTierName(t);
            if (s >= 0) summary.star = s;
        } else if (summary.elo > 0) {
            summary.star = RankedStats.starFromElo(summary.elo);
            summary.tier = RankedStats.tierLabel(summary.star);
        }
        if (summary.elo > 0 || summary.games > 0 || summary.peak > 0) {
            summary.hasData = true;
        }
    }

    public static function applyTeams(profile:ProfileData, data:Dynamic):Void {
        if (profile == null || data == null) return;
        var raw:Dynamic = null;
        if (Std.isOfType(data, Array)) {
            raw = data;
        } else if (Reflect.isObject(data)) {
            var container:Dynamic = Reflect.field(data, "teams");
            if (Std.isOfType(container, Array)) {
                raw = container;
            } else if (container != null && Reflect.isObject(container)) {
                raw = Reflect.field(container, "ranked_2v2");
            }
            if (raw == null) raw = Reflect.field(data, "ranked_2v2");
        }
        if (!Std.isOfType(raw, Array)) return;

        var list:Array<Dynamic> = cast raw;
        var out:Array<TeamEntry> = [];
        for (entry in list) {
            if (entry == null || !Reflect.isObject(entry)) continue;
            var t = new TeamEntry();
            t.teamName = strAny(entry, ["teamname", "team_name", "name"]);
            t.id1 = intAny(entry, ["brawlhalla_id_one", "id_one"]);
            t.id2 = intAny(entry, ["brawlhalla_id_two", "id_two"]);
            t.rating = intAny(entry, ["rating", "elo"]);
            t.peak = intAny(entry, ["peak_rating", "peak"]);
            if (t.rating > 0 && t.peak < t.rating) t.peak = t.rating;
            t.games = intAny(entry, ["games"]);
            if (t.games < 0) t.games = 0;
            t.wins = intAny(entry, ["wins"]);
            if (t.wins < 0) t.wins = 0;
            t.region = strAny(entry, ["region"]);
            t.tier = strAny(entry, ["tier"]);
            if (t.tier != "") {
                var s = RankedStats.starFromTierName(t.tier);
                if (s >= 0) t.star = s;
            } else if (t.rating > 0) {
                t.star = RankedStats.starFromElo(t.rating);
                t.tier = RankedStats.tierLabel(t.star);
            }
            t.partnerName = extractPartnerName(t.teamName, profile.name);
            out.push(t);
        }
        out.sort(function(a:TeamEntry, b:TeamEntry):Int {
            return b.rating - a.rating;
        });
        profile.teams = out;
    }

    static function extractPartnerName(teamName:String, selfName:String):String {
        if (teamName == null || teamName == "") return "";
        var sep = teamName.indexOf("+");
        if (sep < 0) return teamName;
        var p1 = StringTools.trim(teamName.substr(0, sep));
        var p2 = StringTools.trim(teamName.substr(sep + 1));
        if (selfName != null && selfName != "") {
            var selfLower = StringTools.trim(selfName).toLowerCase();
            if (p1.toLowerCase() == selfLower) return p2;
            if (p2.toLowerCase() == selfLower) return p1;
        }
        return teamName;
    }

    public static function applyGuild(profile:ProfileData, data:Dynamic):Void {
        if (profile == null || data == null || !Reflect.isObject(data)) return;
        var root:Dynamic = data;
        var g:Dynamic = Reflect.field(data, "guild");
        if (g != null && Reflect.isObject(g)) root = g;
        else {
            var c:Dynamic = Reflect.field(data, "clan");
            if (c != null && Reflect.isObject(c) && !Std.isOfType(c, Array)) root = c;
        }

        var cid = intAny(root, ["clan_id", "guild_id", "id"]);
        var cname = strAny(root, ["clan_name", "guild_name", "name"]);
        if (cid <= 0 && cname == "") return;

        var info = new ClanInfo();
        info.clanId = cid > 0 ? cid : 0;
        info.name = cname;
        var cxp = floatAny(root, ["clan_xp", "guild_xp", "xp"]);
        if (cxp >= 0) info.xp = cxp;
        var cdate = floatAny(root, ["clan_create_date", "guild_create_date", "create_date"]);
        if (cdate > 0) info.createDate = cdate;

        var membersRaw:Dynamic = Reflect.field(root, "clan");
        if (!Std.isOfType(membersRaw, Array)) membersRaw = Reflect.field(root, "members");
        if (!Std.isOfType(membersRaw, Array)) membersRaw = Reflect.field(root, "member");
        if (Std.isOfType(membersRaw, Array)) {
            var members:Array<Dynamic> = cast membersRaw;
            info.memberCount = members.length;
            for (m in members) {
                if (m == null || !Reflect.isObject(m)) continue;
                var mid = intAny(m, ["brawlhalla_id", "id"]);
                if (mid == profile.userId) {
                    info.memberRank = strAny(m, ["rank", "role"]);
                    var mxp = floatAny(m, ["xp", "guild_points"]);
                    if (mxp >= 0) info.memberXp = mxp;
                    var jdate = floatAny(m, ["join_date"]);
                    if (jdate > 0) info.memberJoinDate = jdate;
                    break;
                }
            }
        }
        profile.clan = info;
    }

    public static function rebuildWeapons(profile:ProfileData):Void {
        var map = new Map<String, WeaponStat>();
        var list:Array<WeaponStat> = [];

        function addWeapon(key:String, games:Int, wins:Int, timeHeld:Float, damage:Float, kos:Int):Void {
            if (key == null || key == "") return;
            var w = map.get(key);
            if (w == null) {
                w = new WeaponStat(key, weaponDisplayName(key), false);
                map.set(key, w);
                list.push(w);
            }
            w.games += games;
            w.wins += wins;
            w.timeHeld += timeHeld;
            w.damage += damage;
            w.kos += kos;
            w.legendCount += 1;
        }

        var unarmedDmg = 0.0;
        var unarmedKo = 0;
        var thrownDmg = 0.0;
        var thrownKo = 0;

        for (leg in profile.legends) {
            if (leg.weapon1 != "") addWeapon(leg.weapon1, leg.games, leg.wins, leg.timeW1, leg.dmgW1, leg.koW1);
            if (leg.weapon2 != "" && leg.weapon2 != leg.weapon1) addWeapon(leg.weapon2, leg.games, leg.wins, leg.timeW2, leg.dmgW2, leg.koW2);
            unarmedDmg += leg.dmgUnarmed;
            unarmedKo += leg.koUnarmed;
            thrownDmg += leg.dmgThrown;
            thrownKo += leg.koThrown;
        }

        if (unarmedDmg > 0 || unarmedKo > 0) {
            var uw = new WeaponStat("Unarmed", "Unarmed", true);
            uw.damage = unarmedDmg;
            uw.kos = unarmedKo;
            uw.games = profile.games;
            uw.wins = profile.wins;
            list.push(uw);
        }
        if (thrownDmg > 0 || thrownKo > 0) {
            var tw = new WeaponStat("Thrown", "Thrown Items", true);
            tw.damage = thrownDmg;
            tw.kos = thrownKo;
            tw.games = profile.games;
            tw.wins = profile.wins;
            list.push(tw);
        }

        list.sort(function(a:WeaponStat, b:WeaponStat):Int {
            if (a.timeHeld != b.timeHeld) return b.timeHeld > a.timeHeld ? 1 : -1;
            if (a.damage != b.damage) return b.damage > a.damage ? 1 : -1;
            return b.kos - a.kos;
        });
        profile.weapons = list;
    }

    static function getOrCreateLegend(profile:ProfileData, legendId:Int):LegendStat {
        for (l in profile.legends) {
            if (l.legendId == legendId) return l;
        }
        var leg = new LegendStat(legendId);
        profile.legends.push(leg);
        return leg;
    }

    static function resolveHeroMeta(leg:LegendStat, rawKey:String):Void {
        try {
            if (leg.legendId > 0 && HeroType.gHeroTypesByID != null) {
                var hero:Dynamic = port.runtime.As3.index(HeroType.gHeroTypesByID, leg.legendId);
                if (hero != null) {
                    if (hero.mDisplayName != null && leg.name == "") leg.name = Std.string(hero.mDisplayName);
                    if (hero.mPortrait != null && leg.portrait == "") leg.portrait = Std.string(hero.mPortrait);
                    if (leg.portraitFile == "") leg.portraitFile = portraitSwfOf(hero);
                    if (hero.mBaseWeapon1 != null && leg.weapon1 == "") leg.weapon1 = Std.string(hero.mBaseWeapon1);
                    if (hero.mBaseWeapon2 != null && leg.weapon2 == "") leg.weapon2 = Std.string(hero.mBaseWeapon2);
                }
            }
        } catch (_:Dynamic) {}
        if (leg.name == "" && rawKey != null && rawKey != "") {
            leg.name = titleCaseKey(rawKey);
        }
        if (leg.name == "") {
            leg.name = "Legend #" + leg.legendId;
        }
    }

    static function titleCaseKey(s:String):String {
        var clean = StringTools.replace(StringTools.trim(s), "_", " ");
        var words = clean.split(" ");
        var out:Array<String> = [];
        for (w in words) {
            if (w == "") continue;
            out.push(w.substr(0, 1).toUpperCase() + w.substr(1).toLowerCase());
        }
        return out.join(" ");
    }

    static function portraitSwfOf(hero:Dynamic):String {
        if (hero == null) return "";
        try {
            var cls = Type.getClass(hero);
            var names = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(hero);
            for (name in names) {
                var val:Dynamic = Reflect.field(hero, name);
                if (Std.isOfType(val, String)) {
                    var s:String = cast val;
                    if (StringTools.endsWith(s, ".swf")) return s;
                }
            }
        } catch (_:Dynamic) {}
        return "";
    }

    public static function bestSeasonPeak(profile:ProfileData):Int {
        var best = 0;
        if (profile.ranked1v1.peak > best) best = profile.ranked1v1.peak;
        if (profile.ranked1v1.elo > best) best = profile.ranked1v1.elo;
        if (profile.ranked3v3.peak > best) best = profile.ranked3v3.peak;
        if (profile.ranked3v3.elo > best) best = profile.ranked3v3.elo;
        for (t in profile.teams) {
            if (t.peak > best) best = t.peak;
            if (t.rating > best) best = t.rating;
        }
        for (l in profile.legends) {
            if (l.rankedPeak > best) best = l.rankedPeak;
            if (l.rankedElo > best) best = l.rankedElo;
        }
        return best;
    }

    public static function totalSeasonWins(profile:ProfileData):Int {
        var total = profile.ranked1v1.wins + profile.ranked3v3.wins;
        for (t in profile.teams) total += t.wins;
        return total;
    }

    public static function totalSeasonGames(profile:ProfileData):Int {
        var total = profile.ranked1v1.games + profile.ranked3v3.games;
        for (t in profile.teams) total += t.games;
        return total;
    }

    /** Official Brawlhalla piecewise Glory curve from highest seasonal peak rating. */
    public static function gloryFromBestRating(peak:Int):Int {
        if (peak <= 0) return 0;
        if (peak < 1200) return 250;
        if (peak <= 1285) return Math.floor(10.0 * (25.0 + 0.872093023 * (86.0 - (1286.0 - peak))));
        if (peak <= 1389) return Math.floor(10.0 * (100.0 + 0.721153846 * (104.0 - (1390.0 - peak))));
        if (peak <= 1679) return Math.floor(10.0 * (187.0 + 0.389655172 * (290.0 - (1680.0 - peak))));
        if (peak <= 1999) return Math.floor(10.0 * (300.0 + 0.428125 * (320.0 - (2000.0 - peak))));
        if (peak <= 2299) return Math.floor(10.0 * (437.0 + 0.476666667 * (300.0 - (2300.0 - peak))));
        return Math.floor(10.0 * (580.0 + Math.log((peak - 2300.0) / 100.0 + 1.0) * 137.0));
    }

    /** Official Brawlhalla Glory reward from total ranked wins (20 per win up to 150, log tail after). */
    public static function gloryFromWins(wins:Int):Int {
        if (wins <= 0) return 0;
        if (wins <= 150) return wins * 20;
        return Math.floor(245.0 + 450.0 * Math.pow(Math.log(wins * 2.0) / Math.log(10.0), 2));
    }

    public static function estimateGlory(profile:ProfileData):GloryEstimate {
        var peak = bestSeasonPeak(profile);
        var wins = totalSeasonWins(profile);
        var games = totalSeasonGames(profile);
        var eligible = games >= 10 || (peak >= 1200 && wins >= 1);
        if (!eligible) {
            return {eligible: false, peak: peak, wins: wins, fromRating: 0, fromWins: 0, total: 0};
        }
        var fr = gloryFromBestRating(peak);
        var fw = gloryFromWins(wins);
        return {eligible: true, peak: peak, wins: wins, fromRating: fr, fromWins: fw, total: fr + fw};
    }

    /** Official Brawlhalla seasonal Elo soft-reset formula. */
    public static function softResetElo(elo:Int):Int {
        if (elo <= 0) return 0;
        if (elo < 1400) return elo;
        var capped = elo > 2900 ? 2900.0 : elo * 1.0;
        return Math.floor(1400.0 + (elo - 1400.0) / (3.0 - (3000.0 - capped) / 800.0));
    }

    public static function formatDuration(seconds:Float):String {
        if (seconds <= 0) return "0m";
        var s = Math.floor(seconds);
        var h = Math.floor(s / 3600);
        var m = Math.floor((s % 3600) / 60);
        var rem = s % 60;
        if (h >= 100) return formatNumber(h) + "h " + m + "m";
        if (h > 0) return h + "h " + m + "m";
        if (m > 0) return m + "m " + rem + "s";
        return rem + "s";
    }

    public static function formatNumber(n:Float):String {
        if (Math.isNaN(n)) return "0";
        var neg = n < 0;
        var whole = Std.string(Math.round(Math.abs(n)));
        var out = "";
        var count = 0;
        var i = whole.length - 1;
        while (i >= 0) {
            if (count > 0 && count % 3 == 0) out = "," + out;
            out = whole.charAt(i) + out;
            count++;
            i--;
        }
        return neg ? "-" + out : out;
    }

    public static function formatWinrate(wins:Int, games:Int):String {
        if (games <= 0) return "-";
        var pct = Math.round(wins * 1000.0 / games) / 10.0;
        return Std.string(pct) + "%";
    }

    public static function intAny(obj:Dynamic, keys:Array<String>):Int {
        if (obj == null) return -1;
        for (k in keys) {
            if (!Reflect.hasField(obj, k)) continue;
            var v:Dynamic = Reflect.field(obj, k);
            if (v == null) continue;
            var n = Std.parseFloat(Std.string(v));
            if (!Math.isNaN(n)) return Std.int(n);
        }
        return -1;
    }

    public static function floatAny(obj:Dynamic, keys:Array<String>):Float {
        if (obj == null) return -1.0;
        for (k in keys) {
            if (!Reflect.hasField(obj, k)) continue;
            var v:Dynamic = Reflect.field(obj, k);
            if (v == null) continue;
            var n = Std.parseFloat(Std.string(v));
            if (!Math.isNaN(n)) return n;
        }
        return -1.0;
    }

    public static function strAny(obj:Dynamic, keys:Array<String>):String {
        if (obj == null) return "";
        for (k in keys) {
            if (!Reflect.hasField(obj, k)) continue;
            var v:Dynamic = Reflect.field(obj, k);
            if (v == null) continue;
            var s = StringTools.trim(Std.string(v));
            if (s != "") return s;
        }
        return "";
    }
}
