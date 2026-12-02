package bh.platform;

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
    static inline var RETRY_MS:Int = 1500;
    static inline var CACHE_MS:Int = 90000;
    static inline var CACHE_MAX:Int = 256;

    static var banners:Map<String, BitmapData> = new Map();
    static var portraits:Map<String, BitmapData> = new Map();
    static var cache:Map<Int, {at:Int, data:Dynamic}> = new Map();
    static var cacheSize:Int = 0;
    static var teamCache:Map<Int, {at:Int, data:Dynamic}> = new Map();
    static var teamCacheSize:Int = 0;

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
            var cached:Bitmap = GameUtil.method_792(path, true);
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
            var file:Null<String> = null;
            try {
                var table:haxe.ds.StringMap<Dynamic> = cast UIManager.var_12390;
                var entry:Dynamic = table != null ? table.get(iconName) : null;
                if (entry != null && entry.file != null) file = Std.string(entry.file);
            } catch (_:Dynamic) {}
            if (file != null && file != "") {
                try {
                    var cached:Bitmap = GameUtil.method_792(file, true);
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
                if (data != null) portraits.set(iconName, data);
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

    /** Numbers the game already has for this match preview player: Elo & legend from preview, local records from RatingInfo/HeroRatingInfo. */
    public static function fromPreview(core:Dynamic, player:Dynamic):RankedLine {
        var line = new RankedLine();
        line.userId = port.runtime.As3.toInt(player.userID);
        line.elo = port.runtime.As3.toInt(player.eloRating);
        try {
            line.name = Std.string(core.method_7543(player.var_6422, false));
        } catch (_:Dynamic) {
            line.name = "";
        }
        try {
            if (player.var_2883 != null) {
                line.legendId = port.runtime.As3.toInt(player.var_2883.var_12052) & 0xFFFF;
            }
            if (line.legendId > 0 && HeroType.gHeroTypesByID != null) {
                var hero:Dynamic = port.runtime.As3.index(HeroType.gHeroTypesByID, line.legendId);
                if (hero != null) {
                    if (hero.mDisplayName != null) line.legendName = Std.string(hero.mDisplayName);
                    if (hero.mPortrait != null) line.legendPortrait = Std.string(hero.mPortrait);
                    if (hero.var_6446 != null) line.legendPortraitFile = Std.string(hero.var_6446);
                }
            }
        } catch (_:Dynamic) {}
        var info:Dynamic = null;
        try {
            if (PlaylistType.PLAYLIST_RANKED1V1 != null && line.userId > 0) {
                info = core.method_8457(PlaylistType.PLAYLIST_RANKED1V1, line.userId);
            }
        } catch (_:Dynamic) {}
        if (info != null) {
            line.games = port.runtime.As3.toInt(info.games);
            line.wins = port.runtime.As3.toInt(info.var_9142);
            line.peak = port.runtime.As3.toInt(info.bestRating);
            line.rank = port.runtime.As3.toInt(info.rank);
            var star = port.runtime.As3.toInt(info.starRating);
            if (star > 0) line.star = star;
            if (line.elo <= 0) line.elo = port.runtime.As3.toInt(info.eloRating);
        }
        var isLocal = false;
        try {
            isLocal = line.userId > 0 && port.runtime.As3.toUInt(player.userID) == port.runtime.As3.toUInt(core.var_14924);
        } catch (_:Dynamic) {}
        if (isLocal && line.legendId > 0) {
            try {
                var hinfo:Dynamic = core.mHeroRatingHash != null ? port.runtime.As3.index(core.mHeroRatingHash, line.legendId) : null;
                if (hinfo != null) {
                    line.legendGames = port.runtime.As3.toInt(hinfo.mGames);
                    line.legendWins = port.runtime.As3.toInt(hinfo.var_15230);
                    line.legendElo = port.runtime.As3.toInt(hinfo.mRating);
                    var hstar = port.runtime.As3.toInt(hinfo.mStarRating);
                    if (hstar > 0) line.legendStar = hstar;
                } else if (info != null) {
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
                info = core.method_4607(line.userId, line.teammateId);
            }
        } catch (_:Dynamic) {}
        if (info != null) {
            line.games = port.runtime.As3.toInt(info.games);
            line.wins = port.runtime.As3.toInt(info.var_9142);
            line.peak = port.runtime.As3.toInt(info.bestRating);
            line.rank = port.runtime.As3.toInt(info.rank);
            var star = port.runtime.As3.toInt(info.starRating);
            if (star > 0) line.star = star;
            line.elo = port.runtime.As3.toInt(info.eloRating);
        }
        if (line.peak >= 0 && line.peak < line.elo) line.peak = line.elo;
        return line;
    }

    static function playerName(core:Dynamic, player:Dynamic):String {
        if (player == null) return "";
        try {
            return StringTools.trim(Std.string(core.method_7543(player.var_6422, false)));
        } catch (_:Dynamic) {
            return "";
        }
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

    /** Fills what `line` is missing from the keyless Brawlhalla v1 API, then calls `done` (on the main thread). */
    public static function fetch(line:RankedLine, done:Void->Void, retried:Bool = false):Void {
        var queryId = line.userId > 0 ? line.userId : (line.isTeam ? line.teammateId : 0);
        if (queryId <= 0) return;
        var now = port.runtime.As3.getTimer();
        var cached = line.isTeam
            ? (teamCacheGet(queryId, now) != null ? teamCacheGet(queryId, now) : (line.teammateId > 0 ? teamCacheGet(line.teammateId, now) : null))
            : cacheGet(queryId, now);
        if (cached != null) {
            if (line.isTeam) applyTeam(line, cached) else apply(line, cached);
            line.status = "";
            notify(done);
            return;
        }
        var url = line.isTeam
            ? API + "/v1/player/teams?brawlhalla_id=" + queryId
            : API + "/v1/player/stats?brawlhalla_id=" + queryId + "&mode=ranked_1v1";
        var request = new URLRequest(url);
        request.requestHeaders = [new URLRequestHeader("Accept", "application/json"), new URLRequestHeader("User-Agent", "DopamineBH")];
        var loader = new URLLoader();
        var status = 0;
        line.status = "loading";
        loader.addEventListener("httpStatus", function(e:Dynamic):Void {
            try {
                status = port.runtime.As3.toInt(e.status);
            } catch (_:Dynamic) {}
        });
        loader.addEventListener("complete", function(_:Dynamic):Void {
            try {
                var parsed:Dynamic = haxe.Json.parse(Std.string(loader.data));
                var ts = port.runtime.As3.getTimer();
                if (line.isTeam) {
                    teamCachePut(queryId, parsed, ts);
                    applyTeam(line, parsed);
                } else {
                    cachePut(queryId, parsed, ts);
                    apply(line, parsed);
                }
                line.status = "";
            } catch (e:Dynamic) {
                line.status = "failed";
                Platform.log("ranked stats: unreadable API reply for player " + queryId);
            }
            notify(done);
        });
        loader.addEventListener("ioError", function(_:Dynamic):Void {
            try {
                // v1 occasionally answers transient 404 for existing players: ask once more.
                if (status == 404 && !retried) {
                    haxe.Timer.delay(function():Void {
                        try {
                            fetch(line, done, true);
                        } catch (_:Dynamic) {}
                    }, RETRY_MS);
                    return;
                }
                line.status = "failed";
                Platform.log("ranked stats: Brawlhalla API answered HTTP " + status + " for player " + queryId
                    + (status == 429 ? " (rate limited)" : ""));
            } catch (_:Dynamic) {}
            notify(done);
        });
        try {
            loader.load(request);
        } catch (e:Dynamic) {
            line.status = "failed";
            Platform.log("ranked stats: request not sent: " + Std.string(e));
        }
    }

    /** Matches `(line.userId, line.teammateId)` inside a `/v1/player/teams` reply; marks 0 games (default 750 Elo) for brand-new duos. */
    public static function applyTeam(line:RankedLine, data:Dynamic):Void {
        if (data == null || !Reflect.isObject(data)) return;
        var container:Dynamic = Reflect.field(data, "teams");
        var raw:Dynamic = container != null && Reflect.isObject(container)
            ? Reflect.field(container, "ranked_2v2")
            : Reflect.field(data, "ranked_2v2");
        if (!Std.isOfType(raw, Array)) return;
        var list:Array<Dynamic> = cast raw;
        var a = line.userId;
        var b = line.teammateId;
        for (entry in list) {
            if (entry == null || !Reflect.isObject(entry)) continue;
            var id1 = field(entry, "brawlhalla_id_one");
            var id2 = field(entry, "brawlhalla_id_two");
            if ((id1 == a && id2 == b) || (id1 == b && id2 == a)) {
                apply(line, entry);
                return;
            }
        }
        // Pair not listed yet: first match together this season.
        if (line.games < 0) line.games = 0;
        if (line.wins < 0) line.wins = 0;
        if (line.rank < 0) line.rank = 0;
        if (line.elo <= 0) line.elo = 750;
        if (line.peak < 0) line.peak = line.elo;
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
        if (line.peak >= 0 && line.peak < line.elo) line.peak = line.elo;
        if (line.rank <= 0) {
            var rank = extractRank(data);
            if (rank >= 0) line.rank = rank;
        }
        if (line.star < 0) {
            var tier:Dynamic = Reflect.field(data, "tier");
            var star = tier != null ? starFromTierName(Std.string(tier)) : -1;
            if (star >= 0) line.star = star;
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
