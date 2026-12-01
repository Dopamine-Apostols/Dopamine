package bh.platform;

import flash.display.Bitmap;
import flash.display.BitmapData;
import flash.net.URLLoader;
import flash.net.URLRequest;
import flash.net.URLRequestHeader;

/**
 * Where the ranked loading-screen numbers come from, and the maths on them.
 *
 * - The match preview packet gives both players' user ID and current Elo.
 * - The game's own RatingInfo (sent at login for the local player) gives games, wins, peak, rank and tier.
 * - Whatever is still missing (usually the opponent's record) comes from the official Brawlhalla API:
 *   `/player/{id}/ranked` with `BH_API_KEY`, else the keyless `/v1/player/stats` (no tier or rank there).
 */
class RankedStats {
    static inline var API = "https://api.brawlhalla.com";
    static inline var BANNER_DIR = "images/UI/RankedBanner";
    static inline var RETRY_MS:Int = 1500;

    static var banners:Map<String, BitmapData> = new Map();

    public static function placementGames():Int {
        var playlist:Dynamic = PlaylistType.PLAYLIST_RANKED1V1;
        var n = playlist != null ? port.runtime.As3.toInt(playlist.mPlacementGames) : 0;
        return n > 0 ? n : 10;
    }

    /**
     * Elo the player gains (win) or loses (loss) against `opponent`: Brawlhalla's Elo update,
     * K = 32 up to 2400 Elo and 10 above, tripled during placement matches,
     * new Elo rounded to the nearest whole number and never below 200.
     */
    public static function eloChange(elo:Int, opponent:Int, games:Int, win:Bool):Int {
        if (elo <= 0 || opponent <= 0) return 0;
        var expected = 1.0 / (1.0 + Math.pow(10.0, (opponent - elo) / 400.0));
        var k = elo > 2400 ? 10.0 : 32.0;
        if (games >= 0 && games < placementGames()) k *= 3.0;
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
        var names:Dynamic = RatingInfo.TIER_NAMES;
        var count = port.runtime.As3.toInt(names.length);
        for (i in 0...count) {
            if (Std.string(port.runtime.As3.index(names, i)).toLowerCase() != name) continue;
            if (name == "diamond") return port.runtime.As3.toInt(RatingInfo.STAR_RATING_DIAMOND);
            if (name == "valhallan") return 50;
            if (name == "unranked") return 0;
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

    /** Numbers the game already has for this match preview player: Elo from the preview, the rest from its RatingInfo when it has one. */
    public static function fromPreview(core:Dynamic, player:Dynamic):RankedLine {
        var line = new RankedLine();
        line.userId = port.runtime.As3.toInt(player.userID);
        line.elo = port.runtime.As3.toInt(player.eloRating);
        try {
            line.name = Std.string(core.method_7543(player.var_6422, false));
        } catch (_:Dynamic) {
            line.name = "";
        }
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
        if (line.peak >= 0 && line.peak < line.elo) line.peak = line.elo;
        return line;
    }

    public static function apiKey():String {
        var key = Sys.getEnv("BH_API_KEY");
        return key == null ? "" : StringTools.trim(key);
    }

    /** Fills what `line` is missing from the Brawlhalla API, then calls `done` (on the main thread). */
    public static function fetch(line:RankedLine, done:Void->Void, retried:Bool = false):Void {
        if (line.userId <= 0) return;
        var key = apiKey();
        var keyed = key != "";
        var url = keyed
            ? API + "/player/" + line.userId + "/ranked?api_key=" + StringTools.urlEncode(key)
            : API + "/v1/player/stats?brawlhalla_id=" + line.userId + "&mode=ranked_1v1";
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
                apply(line, haxe.Json.parse(Std.string(loader.data)), keyed);
                line.status = "";
            } catch (e:Dynamic) {
                line.status = "failed";
                Platform.log("ranked stats: unreadable API reply for player " + line.userId);
            }
            notify(done);
        });
        loader.addEventListener("ioError", function(_:Dynamic):Void {
            try {
                // The keyless API sometimes answers 404 for a few seconds for players that exist: ask once more.
                if (!keyed && status == 404 && !retried) {
                    haxe.Timer.delay(function():Void {
                        try {
                            fetch(line, done, true);
                        } catch (_:Dynamic) {}
                    }, RETRY_MS);
                    return;
                }
                line.status = "failed";
                // Never log the URL: it carries the API key.
                Platform.log("ranked stats: Brawlhalla API answered HTTP " + status + " for player " + line.userId
                    + (status == 403 ? " (BH_API_KEY refused)" : (status == 429 ? " (rate limited)" : "")));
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

    static function notify(done:Void->Void):Void {
        try done() catch (e:Dynamic) Platform.log("ranked stats: " + Std.string(e));
    }

    static function apply(line:RankedLine, data:Dynamic, keyed:Bool):Void {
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
        if (keyed) {
            var rank = field(data, "region_rank");
            if (line.rank <= 0 && rank >= 0) line.rank = rank;
            if (line.star < 0) {
                var tier:Dynamic = Reflect.field(data, "tier");
                var star = tier != null ? starFromTierName(Std.string(tier)) : -1;
                if (star >= 0) line.star = star;
            }
        }
    }

    static function field(data:Dynamic, name:String):Int {
        var value:Dynamic = Reflect.field(data, name);
        if (value == null) return -1;
        var number = Std.parseFloat(Std.string(value));
        return Math.isNaN(number) ? -1 : Std.int(number);
    }
}
