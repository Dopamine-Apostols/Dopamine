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
 * Keyless Brawlhalla v1 API client, profile cache, and public facade over
 * ProfileStatsParser (payload parsing/aggregation) and ProfileStatsMath (Glory/Elo/formatting).
 */
class ProfileStats {
    static inline var API = "https://api.brawlhalla.com";
    static inline var CACHE_MS:Int = 120000;
    static inline var CACHE_MAX:Int = 64;
    static inline var RETRY_MS:Int = 1000;

    static var profileCache:Map<Int, {at:Int, data:ProfileData}> = new Map();
    static var profileCacheSize:Int = 0;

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
        return ProfileStatsMath.weaponDisplayName(key);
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
        ProfileStatsParser.applyAllStats(profile, data);
    }

    public static function applyRanked1v1(profile:ProfileData, data:Dynamic):Void {
        ProfileStatsParser.applyRanked1v1(profile, data);
    }

    public static function applyRanked3v3(profile:ProfileData, data:Dynamic):Void {
        ProfileStatsParser.applyRanked3v3(profile, data);
    }

    public static function applyTeams(profile:ProfileData, data:Dynamic):Void {
        ProfileStatsParser.applyTeams(profile, data);
    }

    public static function applyGuild(profile:ProfileData, data:Dynamic):Void {
        ProfileStatsParser.applyGuild(profile, data);
    }

    public static function rebuildWeapons(profile:ProfileData):Void {
        ProfileStatsParser.rebuildWeapons(profile);
    }

    public static function bestSeasonPeak(profile:ProfileData):Int {
        return ProfileStatsMath.bestSeasonPeak(profile);
    }

    public static function totalSeasonWins(profile:ProfileData):Int {
        return ProfileStatsMath.totalSeasonWins(profile);
    }

    public static function totalSeasonGames(profile:ProfileData):Int {
        return ProfileStatsMath.totalSeasonGames(profile);
    }

    public static function gloryFromBestRating(peak:Int):Int {
        return ProfileStatsMath.gloryFromBestRating(peak);
    }

    public static function gloryFromWins(wins:Int):Int {
        return ProfileStatsMath.gloryFromWins(wins);
    }

    public static function estimateGlory(profile:ProfileData):GloryEstimate {
        return ProfileStatsMath.estimateGlory(profile);
    }

    public static function softResetElo(elo:Int):Int {
        return ProfileStatsMath.softResetElo(elo);
    }

    public static function formatDuration(seconds:Float):String {
        return ProfileStatsMath.formatDuration(seconds);
    }

    public static function formatNumber(n:Float):String {
        return ProfileStatsMath.formatNumber(n);
    }

    public static function formatWinrate(wins:Int, games:Int):String {
        return ProfileStatsMath.formatWinrate(wins, games);
    }

    public static function intAny(obj:Dynamic, keys:Array<String>):Int {
        return ProfileStatsParser.intAny(obj, keys);
    }

    public static function floatAny(obj:Dynamic, keys:Array<String>):Float {
        return ProfileStatsParser.floatAny(obj, keys);
    }

    public static function strAny(obj:Dynamic, keys:Array<String>):String {
        return ProfileStatsParser.strAny(obj, keys);
    }
}
