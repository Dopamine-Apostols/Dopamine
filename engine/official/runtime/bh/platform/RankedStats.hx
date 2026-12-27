package bh.platform;

import bh.platform.ProfileStats;
import flash.display.Bitmap;
import flash.display.BitmapData;
import flash.display.DisplayObject;
import flash.net.URLLoader;
import flash.net.URLRequest;
import flash.net.URLRequestHeader;

/**
 * Where the ranked loading-screen numbers come from, and the maths on them.
 *
 * - The match preview packet gives both players' user ID, current Elo, and picked legend.
 * - The game's own RatingInfo / HeroRatingInfo (sent at login for the local player) gives overall and legend records.
 * - Whatever is still missing (usually the opponent's record) comes from the keyless Brawlhalla v1 API
 *   (`/v1/player/stats?mode=ranked_1v1`), cached briefly in memory to avoid repeat hits on rematches.
 */
class RankedStats {
    static inline var API = "https://api.brawlhalla.com";
    static inline var BANNER_DIR = "images/UI/RankedBanner";
    static inline var REQUEST_GAP_MS:Int = 150;
    static inline var MAX_RETRIES:Int = 3;
    static inline var CACHE_MS:Int = 90000;
    static inline var CACHE_MAX:Int = 256;
    static inline var ALL_CACHE_MAX:Int = 48;

    static var banners:Map<String, BitmapData> = new Map();
    static var portraits:Map<String, BitmapData> = new Map();
    static var cache:Map<Int, {at:Int, data:Dynamic}> = new Map();
    static var cacheSize:Int = 0;
    static var teamCache:Map<Int, {at:Int, data:Dynamic}> = new Map();
    static var teamCacheSize:Int = 0;
    static var allCache:Map<Int, {at:Int, data:Dynamic}> = new Map();
    static var allCacheOrder:Array<Int> = [];
    static var allCacheSize:Int = 0;
    static var nextRequestAt:Int = 0;

    public static function clearCache():Void {
        cache.clear();
        cacheSize = 0;
        teamCache.clear();
        teamCacheSize = 0;
        allCache.clear();
        allCacheOrder = [];
        allCacheSize = 0;
        nextRequestAt = 0;
    }

    /** Computes delay (ms) until the next paced HTTP slot, advancing `nextRequestAt` to prevent v1 API bursts. */
    public static function reserveSlot(now:Int, minDelayMs:Int = 0):Int {
        var earliest = now + (minDelayMs > 0 ? minDelayMs : 0);
        var slot = earliest > nextRequestAt ? earliest : nextRequestAt;
        nextRequestAt = slot + REQUEST_GAP_MS;
        return slot - now;
    }

    static function scheduleRequest(minDelayMs:Int, fn:Void->Void):Void {
        var delay = reserveSlot(port.runtime.As3.getTimer(), minDelayMs);
        #if eval
        fn();
        #else
        if (delay <= 0) {
            fn();
            return;
        }
        try {
            haxe.Timer.delay(function():Void {
                try fn() catch (e:Dynamic) Platform.log("ranked stats: " + Std.string(e));
            }, delay);
        } catch (_:Dynamic) {
            fn();
        }
        #end
    }

    public static function isRetryable(status:Int):Bool {
        return status == 0 || status == 404 || status == 429 || (status >= 500 && status < 600);
    }

    public static function retryDelay(status:Int, retriesLeft:Int):Int {
        var attempt = MAX_RETRIES - retriesLeft;
        if (attempt < 0) attempt = 0;
        var base = status == 429 ? 1500 : 750;
        return base * (attempt + 1);
    }

    public static function placementGames(isTeam:Bool = false):Int {
        var playlist:Dynamic = isTeam ? PlaylistType.PLAYLIST_RANKED2V2 : PlaylistType.PLAYLIST_RANKED1V1;
        var n = playlist != null ? port.runtime.As3.toInt(playlist.mPlacementGames) : 0;
        return isTeam ? (n > 0 ? n : 0) : (n > 0 ? n : 10);
    }

    /**
     * Elo the player gains (win) or loses (loss) against `opponent`: Brawlhalla's Elo update,
     * K = 32 up to 2400 Elo and 10 above, tripled during placement matches,
     * new Elo rounded to the nearest whole number and never below 200.
     */
    public static function eloChange(elo:Int, opponent:Int, games:Int, win:Bool, isTeam:Bool = false):Int {
        if (elo <= 0 || opponent <= 0) return 0;
        var expected = 1.0 / (1.0 + Math.pow(10.0, (opponent - elo) / 400.0));
        var k = elo > 2400 ? 10.0 : 32.0;
        var p = placementGames(isTeam);
        if (p > 0 && games >= 0 && games < p) k *= 3.0;
        var next = Math.round(elo + k * ((win ? 1.0 : 0.0) - expected));
        if (next < 200) next = 200;
        return next - elo;
    }

    public static function starFromElo(elo:Int):Int {
        return elo > 0 ? port.runtime.As3.toInt(RatingInfo.CalculateStarRating(elo)) : 0;
    }

    /** "Gold 4", "Platinum 0", "Diamond", "Valhallan"... as the API writes tiers, to the game's tier index; -1 if unknown. */
    public static function starFromTierName(tier:String):Int {
        if (tier == null) return -1;
        var parts = StringTools.trim(tier).split(" ");
        var name = parts[0].toLowerCase();
        if (name == "valhallan") return 50;
        if (name == "unranked") return 0;
        if (name == "diamond") return port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
        var names:Dynamic = RatingInfo.TIER_NAMES;
        var count = port.runtime.As3.toInt(names.length);
        for (i in 0...count) {
            if (Std.string(port.runtime.As3.index(names, i)).toLowerCase() != name) continue;
            var notch = parts.length > 1 ? Std.parseInt(parts[1]) : null;
            if (notch == null || notch < 0 || notch > 5) return -1;
            var star = (i - 1) * 6 + notch + 1;
            return Std.string(RatingInfo.GetTierFromIndex(star)).toLowerCase() == name ? star : -1;
        }
        return -1;
    }

    /** Tier name as the game's banner files spell it: "Tin", "Gold", "Unranked"... */
    public static function tierName(star:Int):String {
        return Std.string(RatingInfo.GetTierFromIndex(star));
    }

    /** "GOLD 4", "DIAMOND", "UNRANKED". */
    public static function tierLabel(star:Int):String {
        var name = tierName(star);
        if (UIRank.ShouldHideNotches(star)) return name.toUpperCase();
        return (name + " " + port.runtime.As3.toInt(RatingInfo.GetNotchFromIndex(star))).toUpperCase();
    }

    public static function notch(star:Int):Int {
        return UIRank.ShouldHideNotches(star) ? 0 : port.runtime.As3.toInt(RatingInfo.GetNotchFromIndex(star));
    }

    /** First Elo above `elo` where a new tier starts, or -1 at Diamond and above. */
    public static function nextTierElo(elo:Int):Int {
        var table:Dynamic = RatingInfo.STAR_RANKING;
        var count = port.runtime.As3.toInt(table.length);
        for (i in 1...count) {
            var at = port.runtime.As3.toInt(port.runtime.As3.index(table, i));
            if (at > elo) return at;
        }
        return -1;
    }

    /** The game's own rank banner art: from its resource cache when loaded, else straight from the install folder. */
    public static function banner(tier:String):Null<BitmapData> {
        var known = banners.get(tier);
        if (known != null) return known;
        var path = BANNER_DIR + tier + ".png";
        var data:BitmapData = null;
        try {
            var cached:Bitmap = GameUtil.method_797(path, true);
            if (cached != null) data = cached.bitmapData;
        } catch (_:Dynamic) {}
        if (data == null) {
            var dir = Sys.getEnv("BH_PORT_APP_DIR");
            if (dir != null && dir != "") {
                data = BitmapData.fromFile(haxe.io.Path.join([dir, path]));
            }
        }
        if (data != null) banners.set(tier, data);
        return data;
    }

    /** Legend portrait icon from the game's UI image table (with direct disk/SWF fallback). */
    public static function portrait(portraitName:String, swfFile:String):Null<DisplayObject> {
        if (portraitName == null || portraitName == "") return null;
        var iconName = portraitName + "M";
        var data = portraits.get(iconName);
        if (data == null) {
            var file = findIconFile(iconName);
            if (file != null && file != "") {
                try {
                    var cached:Bitmap = GameUtil.method_797(file, true);
                    if (cached != null) data = cached.bitmapData;
                } catch (_:Dynamic) {}
                if (data == null) {
                    try data = UIManager.LoadImage2D(file) catch (_:Dynamic) {}
                }
                if (data == null) {
                    var dir = Sys.getEnv("BH_PORT_APP_DIR");
                    if (dir != null && dir != "") {
                        try data = BitmapData.fromFile(haxe.io.Path.join([dir, file])) catch (_:Dynamic) {}
                    }
                }
                // An empty bitmap means the game has not loaded the file yet: ask again next time.
                if (data != null && data.width > 0 && data.height > 0) portraits.set(iconName, data);
            }
        }
        if (data != null && data.width > 0 && data.height > 0) {
            var bmp = new Bitmap(data);
            bmp.smoothing = true;
            return bmp;
        }
        if (swfFile != null && swfFile != "") {
            try {
                var clip:DisplayObject = UIManager.CreateUIObject(iconName, swfFile);
                if (clip != null && clip.width > 0 && clip.height > 0) return clip;
            } catch (_:Dynamic) {}
        }
        return null;
    }

    static function findIconFile(iconName:String):Null<String> {
        try {
            for (name in Type.getClassFields(UIManager)) {
                var val:Dynamic = Reflect.field(UIManager, name);
                if (val == null || !Std.isOfType(val, haxe.ds.StringMap)) continue;
                var entry:Dynamic = (cast val : haxe.ds.StringMap<Dynamic>).get(iconName);
                if (entry != null && Reflect.field(entry, "file") != null) {
                    return Std.string(Reflect.field(entry, "file"));
                }
            }
        } catch (_:Dynamic) {}
        return null;
    }

    /** Numbers the game already has for this match preview player: Ranked Elo (when rankedMatch) & legend from preview, local records from RatingInfo/HeroRatingInfo. */
    public static function fromPreview(core:Dynamic, player:Dynamic, rankedMatch:Bool = true):RankedLine {
        var line = new RankedLine();
        line.showStake = rankedMatch;
        line.userId = port.runtime.As3.toInt(player.userID);
        line.elo = rankedMatch ? port.runtime.As3.toInt(player.eloRating) : 0;
        line.name = playerName(core, player);
        try {
            line.legendId = legendIdOf(player);
            if (line.legendId > 0 && HeroType.gHeroTypesByID != null) {
                var hero:Dynamic = port.runtime.As3.index(HeroType.gHeroTypesByID, line.legendId);
                if (hero != null) {
                    if (hero.mDisplayName != null) line.legendName = Std.string(hero.mDisplayName);
                    if (hero.mPortrait != null) line.legendPortrait = Std.string(hero.mPortrait);
                    line.legendPortraitFile = portraitSwfOf(hero);
                    if (hero.mBaseWeapon1 != null) line.weapon1Key = Std.string(hero.mBaseWeapon1);
                    if (hero.mBaseWeapon2 != null) line.weapon2Key = Std.string(hero.mBaseWeapon2);
                }
            }
        } catch (_:Dynamic) {}
        var info:Dynamic = null;
        try {
            if (PlaylistType.PLAYLIST_RANKED1V1 != null && line.userId > 0) {
                info = core.method_8490(PlaylistType.PLAYLIST_RANKED1V1, line.userId);
            }
        } catch (_:Dynamic) {}
        if (info != null) {
            applyRatingInfo(line, info);
        }
        if (info != null && line.legendId > 0) {
            try {
                var hinfo:Dynamic = core.mHeroRatingHash != null ? port.runtime.As3.index(core.mHeroRatingHash, line.legendId) : null;
                if (hinfo != null) {
                    line.legendGames = port.runtime.As3.toInt(hinfo.mGames);
                    var hstar = port.runtime.As3.toInt(hinfo.mStarRating);
                    if (hstar > 0) line.legendStar = hstar;
                    var dump = Std.string(hinfo);
                    var hw = parseIntLabel(dump, "Wins:");
                    var hr = parseIntLabel(dump, "Rating:");
                    if (hw >= 0) line.legendWins = hw;
                    if (hr > 0) line.legendElo = hr;
                } else {
                    line.legendGames = 0;
                    line.legendWins = 0;
                }
            } catch (_:Dynamic) {}
        }
        if (line.peak >= 0 && line.peak < line.elo) line.peak = line.elo;
        return line;
    }

    /** Team record for a Ranked 2v2 pair: local team's RatingInfo when known, else fetched from `/v1/player/teams`. */
    public static function fromTeamPreview(core:Dynamic, first:Dynamic, second:Dynamic):RankedLine {
        var line = new RankedLine();
        line.isTeam = true;
        line.userId = first != null ? port.runtime.As3.toInt(first.userID) : 0;
        line.teammateId = second != null ? port.runtime.As3.toInt(second.userID) : 0;
        var n1 = playerName(core, first);
        var n2 = playerName(core, second);
        line.name = n1 != "" && n2 != "" ? n1 + " + " + n2 : (n1 != "" ? n1 : n2);
        var info:Dynamic = null;
        try {
            if (line.userId > 0 && line.teammateId > 0) {
                info = core.method_4626(line.userId, line.teammateId, 0);
                if (info == null && core.mBestThreeTeams != null) {
                    var best:Dynamic = core.mBestThreeTeams;
                    var count = port.runtime.As3.toInt(best.length);
                    for (i in 0...count) {
                        var entry:Dynamic = port.runtime.As3.index(best, i);
                        if (entry == null) continue;
                        var u1 = port.runtime.As3.toInt(entry.userID);
                        var u2 = port.runtime.As3.toInt(entry.userIDTwo);
                        if ((u1 == line.userId && u2 == line.teammateId) || (u1 == line.teammateId && u2 == line.userId)) {
                            info = entry;
                            break;
                        }
                    }
                }
            }
        } catch (_:Dynamic) {}
        if (info != null) {
            applyRatingInfo(line, info);
        }
        if (line.elo > 0 && line.peak < line.elo) line.peak = line.elo;
        return line;
    }

    static function applyRatingInfo(line:RankedLine, info:Dynamic):Void {
        line.games = port.runtime.As3.toInt(info.games);
        var wins = parseIntLabel(Std.string(info), "Wins:");
        if (wins >= 0) line.wins = wins;
        var peak = port.runtime.As3.toInt(info.bestRating);
        if (peak > 0) line.peak = peak;
        line.rank = port.runtime.As3.toInt(info.rank);
        var star = port.runtime.As3.toInt(info.starRating);
        if (star > 0) line.star = star;
        if (line.elo <= 0) line.elo = port.runtime.As3.toInt(info.eloRating);
    }

    static function fieldNames(obj:Dynamic):Array<String> {
        if (obj == null) return [];
        var cls = Type.getClass(obj);
        return cls != null ? Type.getInstanceFields(cls) : Reflect.fields(obj);
    }

    static function playerName(core:Dynamic, player:Dynamic):String {
        if (player == null) return "";
        try {
            for (name in fieldNames(player)) {
                if (name == "clanName") continue;
                var val:Dynamic = Reflect.field(player, name);
                if (val == null || Reflect.isFunction(val)) continue;
                var raw:Dynamic = Reflect.field(val, "mCharName");
                if (raw == null) continue;
                try {
                    var formatted = StringTools.trim(Std.string(core.method_7571(val, false)));
                    if (formatted != "") return formatted;
                } catch (_:Dynamic) {}
                return StringTools.trim(Std.string(raw));
            }
        } catch (_:Dynamic) {}
        return "";
    }

    static function legendIdOf(player:Dynamic):Int {
        if (player == null) return 0;
        for (name in fieldNames(player)) {
            var val:Dynamic = Reflect.field(player, name);
            if (val == null || Reflect.isFunction(val) || !Std.isOfType(val, HeroData)) continue;
            for (hf in fieldNames(val)) {
                if (!StringTools.startsWith(hf, "var_")) continue;
                var hv:Dynamic = Reflect.field(val, hf);
                if (hv != null && !Reflect.isFunction(hv)) {
                    var id = port.runtime.As3.toInt(hv) & 0xFFFF;
                    if (id > 0) return id;
                }
            }
        }
        return 0;
    }

    static function portraitSwfOf(hero:Dynamic):String {
        if (hero == null) return "";
        for (name in fieldNames(hero)) {
            if (!StringTools.startsWith(name, "var_")) continue;
            var val:Dynamic = Reflect.field(hero, name);
            if (Std.isOfType(val, String)) {
                var s:String = cast val;
                if (StringTools.endsWith(s, ".swf")) return s;
            }
        }
        return "";
    }

    public static function parseIntLabel(text:String, label:String):Int {
        if (text == null) return -1;
        var pos = text.indexOf(label);
        if (pos < 0) return -1;
        var rest = StringTools.ltrim(text.substr(pos + label.length));
        var n = Std.parseInt(rest);
        return n != null ? n : -1;
    }

    public static function cacheGet(userId:Int, now:Int):Null<Dynamic> {
        var hit = cache.get(userId);
        if (hit == null) return null;
        var age = now - hit.at;
        if (age < 0 || age >= CACHE_MS) {
            cache.remove(userId);
            if (cacheSize > 0) cacheSize--;
            return null;
        }
        return hit.data;
    }

    public static function cachePut(userId:Int, data:Dynamic, now:Int):Void {
        if (!cache.exists(userId)) {
            if (cacheSize >= CACHE_MAX) {
                cache.clear();
                cacheSize = 0;
            }
            cacheSize++;
        }
        cache.set(userId, {at: now, data: data});
    }

    public static function teamCacheGet(userId:Int, now:Int):Null<Dynamic> {
        var hit = teamCache.get(userId);
        if (hit == null) return null;
        var age = now - hit.at;
        if (age < 0 || age >= CACHE_MS) {
            teamCache.remove(userId);
            if (teamCacheSize > 0) teamCacheSize--;
            return null;
        }
        return hit.data;
    }

    public static function teamCachePut(userId:Int, data:Dynamic, now:Int):Void {
        if (!teamCache.exists(userId)) {
            if (teamCacheSize >= CACHE_MAX) {
                teamCache.clear();
                teamCacheSize = 0;
            }
            teamCacheSize++;
        }
        teamCache.set(userId, {at: now, data: data});
    }

    public static function allCacheGet(userId:Int, now:Int):Null<Dynamic> {
        var hit = allCache.get(userId);
        if (hit == null) return null;
        var age = now - hit.at;
        if (age < 0 || age >= CACHE_MS) {
            allCache.remove(userId);
            allCacheOrder.remove(userId);
            allCacheSize = allCacheOrder.length;
            return null;
        }
        allCacheOrder.remove(userId);
        allCacheOrder.push(userId);
        return hit.data;
    }

    public static function allCachePut(userId:Int, data:Dynamic, now:Int):Void {
        if (allCache.exists(userId)) {
            allCacheOrder.remove(userId);
        }
        allCache.set(userId, {at: now, data: data});
        allCacheOrder.push(userId);
        while (allCacheOrder.length > ALL_CACHE_MAX) {
            var evict = allCacheOrder.shift();
            if (evict != null) allCache.remove(evict);
        }
        allCacheSize = allCacheOrder.length;
    }

    /** Fetches lifetime profile stats (`mode=all`) to fill picked legend overall winrate & weapon details. */
    public static function fetchProfile(line:RankedLine, done:Void->Void, retriesLeft:Int = MAX_RETRIES):Void {
        if (line == null || line.isTeam || line.userId <= 0 || line.legendId <= 0) return;
        var queryId = line.userId;
        var now = port.runtime.As3.getTimer();
        var cachedProfile = ProfileStats.cacheGet(queryId, now);
        if (cachedProfile != null && cachedProfile.allDone && !cachedProfile.allFailed) {
            applyProfileData(line, cachedProfile);
            line.profileStatus = "";
            notify(done);
            return;
        }
        var cached = allCacheGet(queryId, now);
        if (cached != null) {
            applyAll(line, cached);
            line.profileStatus = "";
            notify(done);
            return;
        }
        line.profileStatus = "loading";
        scheduleRequest(0, function():Void {
            var url = API + "/v1/player/stats?brawlhalla_id=" + queryId + "&mode=all";
            var request = new URLRequest(url);
            request.requestHeaders = [new URLRequestHeader("Accept", "application/json"), new URLRequestHeader("User-Agent", "DopamineBH")];
            var loader = new URLLoader();
            var status = 0;
            loader.addEventListener("httpStatus", function(e:Dynamic):Void {
                try {
                    status = port.runtime.As3.toInt(e.status);
                } catch (_:Dynamic) {}
            });
            loader.addEventListener("complete", function(_:Dynamic):Void {
                try {
                    var parsed:Dynamic = haxe.Json.parse(Std.string(loader.data));
                    allCachePut(queryId, parsed, port.runtime.As3.getTimer());
                    applyAll(line, parsed);
                    line.profileStatus = "";
                } catch (e:Dynamic) {
                    if (retriesLeft > 0) {
                        scheduleRequest(retryDelay(status, retriesLeft), function():Void {
                            fetchProfile(line, done, retriesLeft - 1);
                        });
                        return;
                    }
                    line.profileStatus = "failed";
                    Platform.log("ranked stats: unreadable profile reply for player " + queryId);
                }
                notify(done);
            });
            loader.addEventListener("ioError", function(e:Dynamic):Void {
                try {
                    if (retriesLeft > 0 && isRetryable(status)) {
                        scheduleRequest(retryDelay(status, retriesLeft), function():Void {
                            fetchProfile(line, done, retriesLeft - 1);
                        });
                        return;
                    }
                    line.profileStatus = "failed";
                    var errText = errorDetail(e);
                    Platform.log("ranked stats: profile API answered HTTP " + status + " for player " + queryId
                        + (status == 429 ? " (rate limited)" : "")
                        + (errText != "" ? " [" + errText + "]" : ""));
                } catch (_:Dynamic) {}
                notify(done);
            });
            try {
                loader.load(request);
            } catch (e:Dynamic) {
                line.profileStatus = "failed";
                Platform.log("ranked stats: profile request not sent: " + Std.string(e));
                notify(done);
            }
        });
    }

    /** Parses a `/v1/player/stats?mode=all` payload via ProfileStatsParser to populate legend overall WR and weapon stats. */
    public static function applyAll(line:RankedLine, data:Dynamic):Void {
        if (line == null || data == null || !Reflect.isObject(data)) return;
        var profile = new ProfileData(line.userId, line.name);
        ProfileStatsParser.applyAllStats(profile, data);
        applyProfileData(line, profile);
    }

    public static function applyProfileData(line:RankedLine, profile:ProfileData):Void {
        if (line == null || profile == null) return;
        if (line.legendId > 0) {
            var foundLegend = false;
            for (leg in profile.legends) {
                if (leg.legendId != line.legendId) continue;
                line.legendAllGames = leg.games >= 0 ? leg.games : 0;
                line.legendAllWins = leg.wins >= 0 ? leg.wins : 0;
                if (line.weapon1Key == "" && leg.weapon1 != "") line.weapon1Key = leg.weapon1;
                if (line.weapon2Key == "" && leg.weapon2 != "") line.weapon2Key = leg.weapon2;
                foundLegend = true;
                break;
            }
            if (!foundLegend) {
                line.legendAllGames = 0;
                line.legendAllWins = 0;
            }
        }
        applyWeaponFromProfile(line, profile, 1, line.weapon1Key);
        applyWeaponFromProfile(line, profile, 2, line.weapon2Key);
    }

    static function applyWeaponFromProfile(line:RankedLine, profile:ProfileData, slot:Int, key:String):Void {
        if (key == null || key == "") return;
        var needle = key.toLowerCase();
        var games = 0;
        var wins = 0;
        var dps = 0.0;
        var kos = 0;
        var time = 0.0;
        for (w in profile.weapons) {
            if (w.weaponKey != null && w.weaponKey.toLowerCase() == needle) {
                games = w.games >= 0 ? w.games : 0;
                wins = w.wins >= 0 ? w.wins : 0;
                dps = w.dps();
                kos = w.kos >= 0 ? w.kos : 0;
                time = w.timeHeld >= 0 ? w.timeHeld : 0.0;
                break;
            }
        }
        if (slot == 1) {
            line.weapon1Games = games;
            line.weapon1Wins = wins;
            line.weapon1Dps = dps;
            line.weapon1Kos = kos;
            line.weapon1Time = time;
        } else {
            line.weapon2Games = games;
            line.weapon2Wins = wins;
            line.weapon2Dps = dps;
            line.weapon2Kos = kos;
            line.weapon2Time = time;
        }
    }

    /** Fills what `line` is missing from the keyless Brawlhalla v1 API, then calls `done` (on the main thread). */
    public static function fetch(line:RankedLine, done:Void->Void, retried:Bool = false):Void {
        var retriesLeft = retried ? 0 : MAX_RETRIES;
        if (line.isTeam) {
            fetchTeam(line, done, retriesLeft);
        } else {
            fetchPlayer(line, done, retriesLeft);
        }
    }

    static function fetchPlayer(line:RankedLine, done:Void->Void, retriesLeft:Int):Void {
        var queryId = line.userId;
        if (queryId <= 0) return;
        var now = port.runtime.As3.getTimer();
        var cached = cacheGet(queryId, now);
        if (cached != null) {
            apply(line, cached);
            line.status = "";
            notify(done);
            return;
        }
        line.status = "loading";
        scheduleRequest(0, function():Void {
            var url = API + "/v1/player/stats?brawlhalla_id=" + queryId + "&mode=ranked_1v1";
            var request = new URLRequest(url);
            request.requestHeaders = [new URLRequestHeader("Accept", "application/json"), new URLRequestHeader("User-Agent", "DopamineBH")];
            var loader = new URLLoader();
            var status = 0;
            loader.addEventListener("httpStatus", function(e:Dynamic):Void {
                try {
                    status = port.runtime.As3.toInt(e.status);
                } catch (_:Dynamic) {}
            });
            loader.addEventListener("complete", function(_:Dynamic):Void {
                try {
                    var parsed:Dynamic = haxe.Json.parse(Std.string(loader.data));
                    var ts = port.runtime.As3.getTimer();
                    cachePut(queryId, parsed, ts);
                    apply(line, parsed);
                    line.status = "";
                } catch (e:Dynamic) {
                    if (retriesLeft > 0) {
                        scheduleRequest(retryDelay(status, retriesLeft), function():Void {
                            fetchPlayer(line, done, retriesLeft - 1);
                        });
                        return;
                    }
                    line.status = "failed";
                    Platform.log("ranked stats: unreadable API reply for player " + queryId);
                }
                notify(done);
            });
            loader.addEventListener("ioError", function(e:Dynamic):Void {
                try {
                    var errText = errorDetail(e);
                    if (retriesLeft > 0 && isRetryable(status)) {
                        scheduleRequest(retryDelay(status, retriesLeft), function():Void {
                            fetchPlayer(line, done, retriesLeft - 1);
                        });
                        return;
                    }
                    line.status = "failed";
                    Platform.log("ranked stats: Brawlhalla API answered HTTP " + status + " for player " + queryId
                        + (status == 429 ? " (rate limited)" : "")
                        + (errText != "" ? " [" + errText + "]" : ""));
                } catch (_:Dynamic) {}
                notify(done);
            });
            try {
                loader.load(request);
            } catch (e:Dynamic) {
                line.status = "failed";
                Platform.log("ranked stats: request not sent: " + Std.string(e));
                notify(done);
            }
        });
    }

    static function fetchTeam(line:RankedLine, done:Void->Void, retriesLeft:Int):Void {
        var now = port.runtime.As3.getTimer();
        var toQuery:Array<Int> = [];
        var alreadyCachedCount = 0;
        for (id in [line.userId, line.teammateId]) {
            if (id <= 0 || toQuery.indexOf(id) >= 0) continue;
            var cached = teamCacheGet(id, now);
            if (cached != null) {
                var entry = findTeamEntry(cached, line.userId, line.teammateId);
                if (entry != null) {
                    apply(line, entry);
                    line.status = "";
                    notify(done);
                    return;
                }
                alreadyCachedCount++;
            } else {
                toQuery.push(id);
            }
        }
        if (toQuery.length == 0) {
            if (alreadyCachedCount > 0) {
                markNewTeam(line);
                line.status = "";
                notify(done);
            }
            return;
        }
        line.status = "loading";
        var any200 = alreadyCachedCount > 0;
        var index = 0;
        var lastStatus = 0;
        var lastError = "";

        function next():Void {
            if (index >= toQuery.length) {
                if (any200) {
                    markNewTeam(line);
                    line.status = "";
                    notify(done);
                } else if (retriesLeft > 0 && isRetryable(lastStatus)) {
                    scheduleRequest(retryDelay(lastStatus, retriesLeft), function():Void {
                        fetchTeam(line, done, retriesLeft - 1);
                    });
                } else {
                    line.status = "failed";
                    Platform.log("ranked stats: Brawlhalla API failed for team " + line.userId + "+" + line.teammateId
                        + " (last HTTP " + lastStatus + (lastError != "" ? ", " + lastError : "") + ")");
                    notify(done);
                }
                return;
            }
            var queryId = toQuery[index++];
            var url = API + "/v1/player/teams?brawlhalla_id=" + queryId;
            var request = new URLRequest(url);
            request.requestHeaders = [new URLRequestHeader("Accept", "application/json"), new URLRequestHeader("User-Agent", "DopamineBH")];
            var loader = new URLLoader();
            var status = 0;
            loader.addEventListener("httpStatus", function(e:Dynamic):Void {
                try {
                    status = port.runtime.As3.toInt(e.status);
                } catch (_:Dynamic) {}
            });
            loader.addEventListener("complete", function(_:Dynamic):Void {
                try {
                    var parsed:Dynamic = haxe.Json.parse(Std.string(loader.data));
                    var ts = port.runtime.As3.getTimer();
                    teamCachePut(queryId, parsed, ts);
                    var entry = findTeamEntry(parsed, line.userId, line.teammateId);
                    if (entry != null) {
                        apply(line, entry);
                        line.status = "";
                        notify(done);
                        return;
                    }
                    any200 = true;
                } catch (e:Dynamic) {
                    Platform.log("ranked stats: unreadable API reply for player " + queryId);
                }
                next();
            });
            loader.addEventListener("ioError", function(e:Dynamic):Void {
                lastStatus = status;
                lastError = errorDetail(e);
                next();
            });
            scheduleRequest(0, function():Void {
                try {
                    loader.load(request);
                } catch (e:Dynamic) {
                    lastStatus = 0;
                    lastError = Std.string(e);
                    Platform.log("ranked stats: request not sent: " + Std.string(e));
                    next();
                }
            });
        }

        next();
    }

    static function errorDetail(e:Dynamic):String {
        if (e == null) return "";
        try {
            var text:Dynamic = Reflect.field(e, "text");
            if (text != null) return StringTools.trim(Std.string(text));
        } catch (_:Dynamic) {}
        return "";
    }

    public static function findTeamEntry(data:Dynamic, a:Int, b:Int):Null<Dynamic> {
        if (data == null || !Reflect.isObject(data)) return null;
        var container:Dynamic = Reflect.field(data, "teams");
        var raw:Dynamic = container != null && Reflect.isObject(container)
            ? Reflect.field(container, "ranked_2v2")
            : Reflect.field(data, "ranked_2v2");
        if (!Std.isOfType(raw, Array)) return null;
        var list:Array<Dynamic> = cast raw;
        for (entry in list) {
            if (entry == null || !Reflect.isObject(entry)) continue;
            var id1 = field(entry, "brawlhalla_id_one");
            var id2 = field(entry, "brawlhalla_id_two");
            if ((id1 == a && id2 == b) || (id1 == b && id2 == a)) {
                return entry;
            }
        }
        return null;
    }

    public static function markNewTeam(line:RankedLine):Void {
        if (line.games < 0) line.games = 0;
        if (line.wins < 0) line.wins = 0;
        if (line.rank < 0) line.rank = 0;
        if (line.elo <= 0) line.elo = 750;
        if (line.peak < 0) line.peak = line.elo;
    }

    /** Matches `(line.userId, line.teammateId)` inside a `/v1/player/teams` reply; marks 0 games (default 750 Elo) for brand-new duos. */
    public static function applyTeam(line:RankedLine, data:Dynamic):Bool {
        if (data == null || !Reflect.isObject(data)) return false;
        var entry = findTeamEntry(data, line.userId, line.teammateId);
        if (entry != null) {
            apply(line, entry);
            return true;
        }
        if (Reflect.hasField(data, "teams") || Reflect.hasField(data, "ranked_2v2")) {
            markNewTeam(line);
        }
        return false;
    }

    static function notify(done:Void->Void):Void {
        try done() catch (e:Dynamic) Platform.log("ranked stats: " + Std.string(e));
    }

    public static function apply(line:RankedLine, data:Dynamic):Void {
        if (data == null || !Reflect.isObject(data)) return;
        var games = field(data, "games");
        var wins = field(data, "wins");
        var peak = field(data, "peak_rating");
        var rating = field(data, "rating");
        if (line.games < 0 && games >= 0) line.games = games;
        if (line.wins < 0 && wins >= 0) line.wins = wins;
        if (line.peak < 0 && peak > 0) line.peak = peak;
        if (line.elo <= 0 && rating > 0) line.elo = rating;
        if (line.elo > 0 && line.peak < line.elo) line.peak = line.elo;
        if (line.rank <= 0) {
            var rank = extractRank(data);
            if (rank >= 0) line.rank = rank;
        }
        if (line.star < 0) {
            var tier:Dynamic = Reflect.field(data, "tier");
            var star = tier != null ? starFromTierName(Std.string(tier)) : -1;
            if (star > 0) line.star = star;
        }
        if (line.legendId > 0 && line.legendGames < 0) {
            applyLegend(line, Reflect.field(data, "legends"));
        }
    }

    /** Regional rank matching `data.region` first, else first positive `region_ranks` entry, else `global_rank`, else 0. */
    public static function extractRank(data:Dynamic):Int {
        var regionVal:Dynamic = Reflect.field(data, "region");
        var region = regionVal != null ? StringTools.trim(Std.string(regionVal)).toUpperCase() : "";
        var ranks:Dynamic = Reflect.field(data, "region_ranks");
        if (Std.isOfType(ranks, Array)) {
            var list:Array<Dynamic> = cast ranks;
            var fallback = 0;
            for (entry in list) {
                if (entry == null || !Reflect.isObject(entry)) continue;
                var r = field(entry, "rank");
                if (r <= 0) continue;
                var er:Dynamic = Reflect.field(entry, "region");
                if (region != "" && er != null && StringTools.trim(Std.string(er)).toUpperCase() == region) return r;
                if (fallback == 0) fallback = r;
            }
            if (fallback > 0) return fallback;
        }
        var global = field(data, "global_rank");
        return global > 0 ? global : 0;
    }

    static function applyLegend(line:RankedLine, legends:Dynamic):Void {
        if (!Std.isOfType(legends, Array)) return;
        var list:Array<Dynamic> = cast legends;
        for (entry in list) {
            if (entry == null || !Reflect.isObject(entry)) continue;
            if (field(entry, "legend_id") != line.legendId) continue;
            var g = field(entry, "games");
            var w = field(entry, "wins");
            line.legendGames = g >= 0 ? g : 0;
            line.legendWins = w >= 0 ? w : 0;
            var lr = field(entry, "rating");
            if (lr > 0) line.legendElo = lr;
            var lt:Dynamic = Reflect.field(entry, "tier");
            if (lt != null) {
                var ls = starFromTierName(Std.string(lt));
                if (ls >= 0) line.legendStar = ls;
            }
            return;
        }
        line.legendGames = 0;
        line.legendWins = 0;
    }

    static function field(data:Dynamic, name:String):Int {
        var value:Dynamic = Reflect.field(data, name);
        if (value == null) return -1;
        var number = Std.parseFloat(Std.string(value));
        return Math.isNaN(number) ? -1 : Std.int(number);
    }
}
