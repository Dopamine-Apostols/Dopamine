import bh.platform.ProfileStats;
import bh.platform.RankedStats;

class TestProfileMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function assertTrue(cond:Bool, msg:String) {
        if (!cond) throw msg + ": expected true";
    }

    static function main() {
        // 1. Legacy concatenated fields + stringified numbers + weapon aggregation across 2 legends sharing Hammer
        var allLegacy = '{"brawlhalla_id":777,"name":"VikingPro","level":100,"xp":999999,"xp_percentage":0.75,"games":120,"wins":78,"matchtime":"36000","kos":310,"falls":155,"suicides":5,"teamkos":2,"damagedealt":"95000","damagetaken":"60000","damagebomb":"1200","kobomb":4,"damagemine":600,"komine":2,"legends":[{"legend_id":3,"legend_name_key":"bodvar","level":42,"xp":50000,"xp_percentage":0.5,"games":80,"wins":54,"matchtime":24000,"kos":210,"falls":100,"suicides":3,"teamkos":1,"damagedealt":"64000","damagetaken":"40000","damageweaponone":"28000","damageweapontwo":"30000","koweaponone":95,"koweapontwo":100,"timeheldweaponone":10000,"timeheldweapontwo":11000,"damageunarmed":"4000","kounarmed":10,"damagethrownitem":"1500","kothrownitem":3,"damagegadgets":500,"kogadgets":2},{"legend_id":4,"legend_name_key":"cassidy","level":20,"xp":12000,"xp_percentage":0.2,"games":40,"wins":24,"matchtime":12000,"kos":100,"falls":55,"suicides":2,"teamkos":1,"damagedealt":"31000","damagetaken":"20000","damageweaponone":"16000","damageweapontwo":"12000","koweaponone":50,"koweapontwo":40,"timeheldweaponone":5000,"timeheldweapontwo":4000,"damageunarmed":"2000","kounarmed":6,"damagethrownitem":"1000","kothrownitem":4,"damagegadgets":0,"kogadgets":0}]}';

        // 2. Snake_case fields check as well
        var allSnake = '{"brawlhalla_id":888,"name":"SnakeCase","level":50,"xp":40000,"xp_percent":0.4,"games":10,"wins":6,"match_time":1800,"kos":25,"falls":15,"suicides":1,"team_kos":0,"damage_dealt":5000,"damage_taken":3500,"damage_spikeball":400,"ko_spikeball":1,"legends":[{"legend_id":3,"legend_name_key":"bodvar","level":10,"games":10,"wins":6,"match_time":1800,"kos":25,"falls":15,"damage_dealt":5000,"damage_taken":3500,"damage_weapon_one":2500,"damage_weapon_two":2000,"ko_weapon_one":12,"ko_weapon_two":10,"time_held_weapon_one":800,"time_held_weapon_two":700,"damage_unarmed":300,"ko_unarmed":2,"damage_thrown_item":200,"ko_thrown_item":1}]}';
        var pSnake = new ProfileData(888, "");
        ProfileStats.applyAllStats(pSnake, haxe.Json.parse(allSnake));
        assertEq(pSnake.name, "SnakeCase", "snake name");
        assertEq(pSnake.matchTime, 1800.0, "snake match_time");
        assertEq(pSnake.damageDealt, 5000.0, "snake damage_dealt");
        assertEq(pSnake.dmgSpikeball, 400.0, "snake damage_spikeball");
        assertEq(pSnake.legends.length, 1, "snake legend parsed");
        assertEq(pSnake.legends[0].dmgW1, 2500.0, "snake damage_weapon_one");

        // 3. Full fetchProfile pipeline with mock URLLoader (all + ranked_1v1 + teams + 404 r3v3 + guild)
        var calls = 0;
        var ranked1v1Json = '{"brawlhalla_id":777,"name":"VikingPro","rating":2050,"peak_rating":2120,"games":140,"wins":98,"tier":"Diamond","region":"EU","region_ranks":[{"region":"EU","rank":420}],"global_rank":1200,"legends":[{"legend_id":3,"rating":2040,"peak_rating":2090,"games":90,"wins":66,"tier":"Diamond"}]}';
        var teamsJson = '{"brawlhalla_id":777,"teams":{"ranked_2v2":[{"teamname":"VikingPro + DuoMate","brawlhalla_id_one":777,"brawlhalla_id_two":999,"rating":2150,"peak_rating":2180,"tier":"Diamond","wins":45,"games":60,"region":"EU"}]}}';
        var guildJson = '{"clan_id":1234,"clan_name":"Valhalla Elite","clan_xp":"900000","clan_create_date":1500000000,"clan":[{"brawlhalla_id":777,"name":"VikingPro","rank":"Officer","join_date":1600000000,"xp":250000},{"brawlhalla_id":999,"name":"DuoMate","rank":"Member","xp":100000}]}';

        flash.net.URLLoader.handler = function(url:String) {
            calls++;
            if (url.indexOf("mode=all") >= 0) return {status: 200, body: allLegacy};
            if (url.indexOf("mode=ranked_1v1") >= 0) return {status: 200, body: ranked1v1Json};
            if (url.indexOf("/teams") >= 0) return {status: 200, body: teamsJson};
            if (url.indexOf("mode=ranked_3v3") >= 0) return {status: 404, body: "Not found"};
            if (url.indexOf("/guild") >= 0) return {status: 200, body: guildJson};
            return {status: 404, body: ""};
        };

        var updates = 0;
        var p = ProfileStats.fetchProfile(777, "", true, function(_:ProfileData) updates++);
        assertTrue(!p.isLoading(), "profile finished loading in eval mode");
        assertTrue(!p.anyError(), "404 on ranked_3v3 is not treated as error");
        assertEq(p.name, "VikingPro", "merged name");
        assertEq(p.region, "EU", "merged region");
        assertEq(p.games, 120, "all games");
        assertEq(p.ranked1v1.elo, 2050, "1v1 elo");
        assertEq(p.ranked1v1.regionRank, 420, "1v1 region rank");
        assertEq(p.legends.length, 2, "2 legends");
        assertEq(p.legends[0].rankedElo, 2040, "legend ranked elo merged");
        assertEq(p.teams.length, 1, "1 team");
        assertEq(p.teams[0].partnerName, "DuoMate", "partner extracted");
        assertTrue(p.clan != null, "clan parsed");
        assertEq(p.clan.name, "Valhalla Elite", "clan name");
        assertEq(p.clan.memberRank, "Officer", "clan member rank");
        assertEq(p.clan.memberCount, 2, "clan member count");

        // Weapon aggregation: Hammer shared by Bodvar (10000s, 28000dmg, 95ko) + Cassidy (4000s, 12000dmg, 40ko)
        var hammer:WeaponStat = null;
        var unarmed:WeaponStat = null;
        for (w in p.weapons) {
            if (w.weaponKey == "Hammer") hammer = w;
            if (w.weaponKey == "Unarmed") unarmed = w;
        }
        assertTrue(hammer != null, "Hammer aggregated");
        assertEq(hammer.legendCount, 2, "Hammer legend count");
        assertEq(hammer.timeHeld, 14000.0, "Hammer timeHeld");
        assertEq(hammer.damage, 40000.0, "Hammer damage");
        assertEq(hammer.kos, 135, "Hammer KOs");
        assertTrue(unarmed != null && unarmed.isSpecial, "Unarmed special row present");

        // 4. Glory & Soft Reset formulas across brackets
        assertEq(ProfileStats.gloryFromBestRating(1150), 250, "glory <1200");
        assertTrue(ProfileStats.gloryFromBestRating(1250) > 250 && ProfileStats.gloryFromBestRating(1250) < 1000, "glory 1250");
        assertTrue(ProfileStats.gloryFromBestRating(1350) > 1000 && ProfileStats.gloryFromBestRating(1350) < 1750, "glory 1350");
        assertTrue(ProfileStats.gloryFromBestRating(1500) > 1870 && ProfileStats.gloryFromBestRating(1500) < 3000, "glory 1500");
        assertTrue(ProfileStats.gloryFromBestRating(1800) > 3000 && ProfileStats.gloryFromBestRating(1800) < 4370, "glory 1800");
        assertTrue(ProfileStats.gloryFromBestRating(2100) > 4370 && ProfileStats.gloryFromBestRating(2100) < 5800, "glory 2100");
        assertTrue(ProfileStats.gloryFromBestRating(2400) >= 5800, "glory 2400+");

        assertEq(ProfileStats.gloryFromWins(100), 2000, "glory wins <=150");
        assertEq(ProfileStats.gloryFromWins(150), 3000, "glory wins 150");
        assertTrue(ProfileStats.gloryFromWins(300) > 3000, "glory wins >150");

        var glory = ProfileStats.estimateGlory(p);
        assertTrue(glory.eligible, "glory eligible");
        assertEq(glory.peak, 2180, "best season peak uses max(1v1, 2v2, legends)");
        assertEq(glory.wins, 143, "total season wins = 98 + 45");
        assertEq(glory.total, glory.fromRating + glory.fromWins, "glory total sum");

        assertEq(ProfileStats.softResetElo(1320), 1320, "soft reset <1400 unchanged");
        assertEq(ProfileStats.softResetElo(1400), 1400, "soft reset 1400");
        assertTrue(ProfileStats.softResetElo(2000) > 1400 && ProfileStats.softResetElo(2000) < 2000, "soft reset 2000 compressed");
        assertTrue(ProfileStats.softResetElo(2600) > 1800 && ProfileStats.softResetElo(2600) < 2600, "soft reset 2600 compressed");

        // 5. Cache hit vs forceRefresh bypass
        var callsBeforeCache = calls;
        port.runtime.As3.timerNow = 30000;
        ProfileStats.fetchProfile(777, "", false, function(_:ProfileData) {});
        assertEq(calls, callsBeforeCache, "cache hit triggers zero HTTP requests");

        ProfileStats.fetchProfile(777, "", true, function(_:ProfileData) {});
        assertTrue(calls > callsBeforeCache, "forceRefresh bypasses cache");

        // 6. Graceful 404 on optional endpoints (guild & teams 404)
        ProfileStats.clearCache();
        RankedStats.cachePut(901, null, 0);
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("mode=all") >= 0) return {status: 200, body: '{"brawlhalla_id":901,"name":"SoloPlayer","games":5,"wins":2,"legends":[]}'};
            return {status: 404, body: "Not found"};
        };
        var p404 = ProfileStats.fetchProfile(901, "SoloPlayer", true, function(_:ProfileData) {});
        assertTrue(!p404.isLoading(), "404 optional profile settles");
        assertTrue(!p404.anyError(), "404 on optional endpoints does not trigger anyError");
        assertEq(p404.clan, null, "no clan on 404");
        assertEq(p404.teams.length, 0, "no teams on 404");
    }
}
