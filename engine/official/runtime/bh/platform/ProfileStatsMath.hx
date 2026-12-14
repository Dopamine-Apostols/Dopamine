package bh.platform;

import bh.platform.ProfileStats;

/**
 * Glory, seasonal Elo soft-reset, weapon display names, and value formatting helpers
 * for the Profile Analyzer.
 */
class ProfileStatsMath {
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

    public static function weaponDisplayName(key:String):String {
        if (key == null || key == "") return "Unknown";
        var mapped = WEAPON_NAMES.get(key);
        return mapped != null ? mapped : key;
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
}
