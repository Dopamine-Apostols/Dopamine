package bh.platform;

/**
 * One player's ranked 1v1 numbers on the loading screen.
 * Counts are -1 while unknown; `elo` is 0 while unknown.
 */
class RankedLine {
    public var userId:Int = 0;
    public var teammateId:Int = 0;
    public var isTeam:Bool = false;
    public var showStake:Bool = true;
    public var name:String = "";
    public var elo:Int = 0;
    public var opponentElo:Int = 0;
    public var games:Int = -1;
    public var wins:Int = -1;
    public var peak:Int = -1;
    /** Regional leaderboard rank; 0 when the player is not on the leaderboard. */
    public var rank:Int = -1;
    /** The game's tier index (RatingInfo star rating); -1 until known, then derived from `elo` if nothing better arrives. */
    public var star:Int = -1;
    /** "" when settled, "loading" while the API answers, "failed" when it could not. */
    public var status:String = "";
    /** Separate status for the lifetime profile (`mode=all`) request so it never masks ranked stats. */
    public var profileStatus:String = "";
    /** Picked legend identity & ranked 1v1 record (-1 games while unknown, 0 = not played ranked). */
    public var legendId:Int = 0;
    public var legendName:String = "";
    public var legendPortrait:String = "";
    public var legendPortraitFile:String = "";
    public var legendElo:Int = 0;
    public var legendGames:Int = -1;
    public var legendWins:Int = -1;
    public var legendStar:Int = -1;
    /** Picked legend lifetime (profile `mode=all`) record (-1 while unknown). */
    public var legendAllGames:Int = -1;
    public var legendAllWins:Int = -1;
    /** Picked legend's two weapons & profile-wide lifetime weapon stats (-1 games while unknown). */
    public var weapon1Key:String = "";
    public var weapon1Games:Int = -1;
    public var weapon1Wins:Int = -1;
    public var weapon1Dps:Float = 0.0;
    public var weapon1Kos:Int = 0;
    public var weapon1Time:Float = 0.0;
    public var weapon2Key:String = "";
    public var weapon2Games:Int = -1;
    public var weapon2Wins:Int = -1;
    public var weapon2Dps:Float = 0.0;
    public var weapon2Kos:Int = 0;
    public var weapon2Time:Float = 0.0;

    public function new() {}

    public function losses():Int {
        return games >= 0 && wins >= 0 && games >= wins ? games - wins : -1;
    }

    public function legendLosses():Int {
        return legendGames >= 0 && legendWins >= 0 && legendGames >= legendWins ? legendGames - legendWins : -1;
    }

    public function inPlacement():Bool {
        var p = RankedStats.placementGames(isTeam);
        return p > 0 && games >= 0 && games < p;
    }

    /** True when nothing is missing that the ranked API could fill in. */
    public function complete():Bool {
        return elo > 0 && games >= 0 && wins >= 0 && peak >= 0 && rank >= 0 && (isTeam || legendId <= 0 || legendGames >= 0);
    }

    /** True when lifetime legend & weapon profile stats are populated (or not applicable). */
    public function profileComplete():Bool {
        return isTeam || legendId <= 0 || (legendAllGames >= 0 && (weapon1Key == "" || weapon1Games >= 0) && (weapon2Key == "" || weapon2Games >= 0));
    }

    /** Tier shown on the panel: the server's or the API's tier when known, else the one the Elo falls in. */
    public function tierStar():Int {
        if (inPlacement()) return 0;
        if (star >= 0) return star;
        return elo > 0 ? RankedStats.starFromElo(elo) : 0;
    }

    public function winDelta():Int {
        return RankedStats.eloChange(elo, opponentElo, games, true, isTeam);
    }

    public function lossDelta():Int {
        return RankedStats.eloChange(elo, opponentElo, games, false, isTeam);
    }

    public function canPredict():Bool {
        return showStake && elo > 0 && opponentElo > 0;
    }
}
