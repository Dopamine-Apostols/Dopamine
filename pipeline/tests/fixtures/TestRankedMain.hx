import bh.platform.RankedLine;
import bh.platform.RankedStats;

class TestRankedMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function main() {
        // 1. v1 payload with region_ranks populated + played legend
        var godly = haxe.Json.parse('{"brawlhalla_id":5156845,"name":"LGN | Godly","games":220,"wins":197,"rating":2728,"peak_rating":2738,"region":"EU","region_ranks":[{"region":"US-E","rank":99},{"region":"EU","rank":1}],"global_rank":18,"legends":[{"legend_id":39,"games":139,"wins":129,"rating":2617,"peak_rating":2617,"tier":"Diamond"}]}');
        var l1 = new RankedLine();
        l1.userId = 5156845;
        l1.legendId = 39;
        RankedStats.apply(l1, godly);
        assertEq(l1.games, 220, "games");
        assertEq(l1.wins, 197, "wins");
        assertEq(l1.peak, 2738, "peak");
        assertEq(l1.elo, 2728, "elo");
        assertEq(l1.rank, 1, "matching region rank");
        assertEq(l1.legendGames, 139, "legend games");
        assertEq(l1.legendWins, 129, "legend wins");
        assertEq(l1.legendLosses(), 10, "legend losses");
        assertEq(l1.legendElo, 2617, "legend elo");
        assertEq(l1.legendStar, 31, "legend diamond star");
        assertEq(l1.complete(), true, "complete");

        // 2. v1 payload with empty region_ranks -> global_rank fallback, unplayed legend, optional top-level tier
        var otsh = haxe.Json.parse('{"brawlhalla_id":4423461,"games":894,"wins":604,"rating":2758,"peak_rating":2768,"tier":"Valhallan","region":"EU","region_ranks":[],"global_rank":11,"legends":[{"legend_id":10,"games":3,"wins":3,"rating":1061,"tier":"Bronze 4"}]}');
        var l2 = new RankedLine();
        l2.userId = 4423461;
        l2.legendId = 99;
        RankedStats.apply(l2, otsh);
        assertEq(l2.rank, 11, "global_rank fallback");
        assertEq(l2.star, 50, "valhallan tier parsed when present");
        assertEq(l2.legendGames, 0, "unplayed legend marked 0");
        assertEq(l2.complete(), true, "complete with unplayed legend");

        // 3. TTL cache hit, expiry, and wrap safety
        RankedStats.cachePut(42, otsh, 10000);
        assertEq(RankedStats.cacheGet(42, 50000) != null, true, "cache hit within TTL");
        assertEq(RankedStats.cacheGet(42, 100000), null, "cache expired at 90s");
        assertEq(RankedStats.cacheGet(42, 10000), null, "evicted entry stays gone");

        // 4. v1 Ranked 2v2 teams payload (reversed IDs, null tier, empty region_ranks -> global_rank, new duo fallback)
        var teamsJson = haxe.Json.parse('{"brawlhalla_id":2768493,"teams":{"ranked_2v2":[{"brawlhalla_id_one":2768493,"brawlhalla_id_two":14615301,"rating":2856,"peak_rating":2879,"tier":null,"wins":277,"games":336,"region":"EU","region_ranks":[],"global_rank":2},{"brawlhalla_id_one":1766641,"brawlhalla_id_two":2768493,"rating":2714,"peak_rating":2724,"tier":null,"wins":412,"games":594,"region":"EU","region_ranks":[{"region":"EU","rank":7}],"global_rank":18}]}}');
        var t1 = new RankedLine();
        t1.isTeam = true;
        t1.userId = 2768493;
        t1.teammateId = 14615301;
        RankedStats.applyTeam(t1, teamsJson);
        assertEq(t1.elo, 2856, "team1 elo");
        assertEq(t1.peak, 2879, "team1 peak");
        assertEq(t1.wins, 277, "team1 wins");
        assertEq(t1.games, 336, "team1 games");
        assertEq(t1.rank, 2, "team1 global_rank fallback");
        assertEq(t1.inPlacement(), false, "2v2 team not in placement");
        assertEq(t1.complete(), true, "team1 complete");

        var t2 = new RankedLine();
        t2.isTeam = true;
        t2.userId = 2768493;
        t2.teammateId = 1766641;
        RankedStats.applyTeam(t2, teamsJson);
        assertEq(t2.elo, 2714, "reversed-id team elo");
        assertEq(t2.rank, 7, "reversed-id team region rank");

        var tNew = new RankedLine();
        tNew.isTeam = true;
        tNew.userId = 2768493;
        tNew.teammateId = 99999999;
        RankedStats.applyTeam(tNew, teamsJson);
        assertEq(tNew.games, 0, "new duo games");
        assertEq(tNew.elo, 750, "new duo default elo");
        assertEq(tNew.rank, 0, "new duo rank");
        assertEq(tNew.complete(), true, "new duo complete");

        // 5. Unranked/private 1v1 hides Elo stake, ignores preview eloRating, and parses patch-proof fields
        var coreStub:Dynamic = {method_7571: function(a:Dynamic, b:Bool) return a.mCharName, method_8490: function(p:Dynamic, u:Int) return null, mHeroRatingHash: null};
        var pStub:Dynamic = {userID: 5156845, eloRating: 9999, clanName: {mCharName: "CLAN"}, var_6446: {mCharName: "Opp"}, var_2890: new HeroData(39)};
        var casual = RankedStats.fromPreview(coreStub, pStub, false);
        assertEq(casual.name, "Opp", "casual reads non-clan mCharName");
        assertEq(casual.legendId, 39, "casual reads HeroData var_* id");
        assertEq(casual.elo, 0, "casual ignores preview eloRating");
        assertEq(casual.showStake, false, "casual hides stake");
        casual.elo = 1600;
        casual.opponentElo = 1600;
        assertEq(casual.canPredict(), false, "casual never predicts Elo delta");
        assertEq(RankedStats.parseIntLabel("Hero ID: 35\nRating: 2103\nWins: 693\nBestRating:2160", "Rating:"), 2103, "parseIntLabel rating");
        assertEq(RankedStats.parseIntLabel("Games: 12, Wins: 9\n", "Wins:"), 9, "parseIntLabel wins");

        RankedStats.teamCachePut(2768493, teamsJson, 1000);
        assertEq(RankedStats.teamCacheGet(2768493, 20000) != null, true, "team cache hit");
        assertEq(RankedStats.teamCacheGet(2768493, 91000), null, "team cache expired");

        // 6. fromTeamPreview calls 3-arg method_4626 and falls back to mBestThreeTeams
        var called3Args = false;
        var teamCoreStub:Dynamic = {
            method_7571: function(a:Dynamic, b:Bool) return a.mCharName,
            method_4626: function(a:Int, b:Int, c:Int) {
                called3Args = true;
                return {games: 40, bestRating: 2150, rank: 12, starRating: 31, eloRating: 2100, toString: function() return "Wins: 25"};
            },
            mBestThreeTeams: null
        };
        var tp1:Dynamic = {userID: 100, var_6446: {mCharName: "Alice"}};
        var tp2:Dynamic = {userID: 200, var_6446: {mCharName: "Bob"}};
        var localTeam = RankedStats.fromTeamPreview(teamCoreStub, tp1, tp2);
        assertEq(called3Args, true, "fromTeamPreview calls 3-arg method_4626");
        assertEq(localTeam.elo, 2100, "local team elo");
        assertEq(localTeam.peak, 2150, "local team peak");
        assertEq(localTeam.wins, 25, "local team wins");
        assertEq(localTeam.games, 40, "local team games");

        var bestThreeCoreStub:Dynamic = {
            method_7571: function(a:Dynamic, b:Bool) return a.mCharName,
            method_4626: function(a:Int, b:Int, c:Int) return null,
            mBestThreeTeams: [
                {userID: 200, userIDTwo: 100, games: 15, rank: 5, starRating: 31, eloRating: 2300, bestRating: 0, toString: function() return "Wins: 11"}
            ]
        };
        var fallbackTeam = RankedStats.fromTeamPreview(bestThreeCoreStub, tp1, tp2);
        assertEq(fallbackTeam.elo, 2300, "mBestThreeTeams fallback elo");
        assertEq(fallbackTeam.peak, 2300, "mBestThreeTeams fallback peak clamped to elo");
        assertEq(fallbackTeam.wins, 11, "mBestThreeTeams fallback wins");
        assertEq(fallbackTeam.games, 15, "mBestThreeTeams fallback games");
        assertEq(fallbackTeam.complete(), true, "mBestThreeTeams fallback complete");

        // 7. applyTeam handles empty teams / null ranked_2v2 as new team
        var emptyTeams = new RankedLine();
        emptyTeams.isTeam = true;
        emptyTeams.userId = 111;
        emptyTeams.teammateId = 222;
        assertEq(RankedStats.applyTeam(emptyTeams, haxe.Json.parse('{"brawlhalla_id":111,"teams":{}}')), false, "empty teams returns false");
        assertEq(emptyTeams.elo, 750, "empty teams default elo");
        assertEq(emptyTeams.games, 0, "empty teams games");

        var nullRanked = new RankedLine();
        nullRanked.isTeam = true;
        nullRanked.userId = 111;
        nullRanked.teammateId = 222;
        assertEq(RankedStats.applyTeam(nullRanked, haxe.Json.parse('{"brawlhalla_id":111,"teams":{"ranked_2v2":null}}')), false, "null ranked_2v2 returns false");
        assertEq(nullRanked.elo, 750, "null ranked_2v2 default elo");
        assertEq(nullRanked.games, 0, "null ranked_2v2 games");

        // 8. apply ignores "Unranked" tier when rating > 0 and clamps peak when peak_rating == 0
        var unrankedTierLine = new RankedLine();
        RankedStats.apply(unrankedTierLine, haxe.Json.parse('{"games":10,"wins":6,"rating":1650,"peak_rating":0,"tier":"Unranked","region_ranks":[],"global_rank":0}'));
        assertEq(unrankedTierLine.star, -1, "Unranked tier does not set star=0");
        assertEq(unrankedTierLine.tierStar() > 0, true, "tierStar falls back to elo");
        assertEq(unrankedTierLine.peak, 1650, "peak clamped to elo when peak_rating is 0");

        // 9. fetchTeam fallback to teammateId on 404 or missing pair, new duo, and failure
        var pairPayload = '{"brawlhalla_id":402,"teams":{"ranked_2v2":[{"brawlhalla_id_one":401,"brawlhalla_id_two":402,"rating":2120,"peak_rating":2140,"tier":"Diamond","wins":30,"games":45,"region":"EU","region_ranks":[{"region":"EU","rank":99}],"global_rank":400}]}}';
        var emptyPayload = '{"brawlhalla_id":501,"teams":{"ranked_2v2":[]}}';

        // 9a. userId returns 404, teammateId returns 200 with pair
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("401") >= 0) return {status: 404, body: "Player teams not found"};
            return {status: 200, body: pairPayload};
        };
        var f1 = new RankedLine();
        f1.isTeam = true;
        f1.userId = 401;
        f1.teammateId = 402;
        var f1Done = false;
        RankedStats.fetch(f1, function() f1Done = true);
        assertEq(f1Done, true, "404->200 done");
        assertEq(f1.status, "", "404->200 status");
        assertEq(f1.elo, 2120, "404->200 elo");

        // 9b. userId returns 200 without pair, teammateId returns 200 with pair
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("411") >= 0) return {status: 200, body: emptyPayload};
            return {status: 200, body: pairPayload.split("401").join("411").split("402").join("412")};
        };
        var f2 = new RankedLine();
        f2.isTeam = true;
        f2.userId = 411;
        f2.teammateId = 412;
        var f2Done = false;
        RankedStats.fetch(f2, function() f2Done = true);
        assertEq(f2Done, true, "200(miss)->200(hit) done");
        assertEq(f2.status, "", "200(miss)->200(hit) status");
        assertEq(f2.elo, 2120, "200(miss)->200(hit) elo");

        // 9c. userId returns 200 without pair, teammateId returns 404 -> new team
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("501") >= 0) return {status: 200, body: emptyPayload};
            return {status: 404, body: "Player teams not found"};
        };
        var f3 = new RankedLine();
        f3.isTeam = true;
        f3.userId = 501;
        f3.teammateId = 502;
        var f3Done = false;
        RankedStats.fetch(f3, function() f3Done = true);
        assertEq(f3Done, true, "200(miss)+404 done");
        assertEq(f3.status, "", "200(miss)+404 status");
        assertEq(f3.elo, 750, "200(miss)+404 new team elo");
        assertEq(f3.games, 0, "200(miss)+404 new team games");

        // 9d. both fail with HTTP errors (retried=true) -> status failed
        flash.net.URLLoader.handler = function(url:String) {
            return {status: 503, body: "Service Unavailable"};
        };
        var f4 = new RankedLine();
        f4.isTeam = true;
        f4.userId = 601;
        f4.teammateId = 602;
        var f4Done = false;
        RankedStats.fetch(f4, function() f4Done = true, true);
        assertEq(f4Done, true, "both fail done");
        assertEq(f4.status, "failed", "both fail status");
    }
}
