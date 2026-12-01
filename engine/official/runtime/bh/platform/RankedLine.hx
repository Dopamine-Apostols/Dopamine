package bh.platform;

/**
 * One player's ranked 1v1 numbers on the loading screen.
 * Counts are -1 while unknown; `elo` is 0 while unknown.
 */
class RankedLine {
    public var userId:Int = 0;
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

    public function new() {}

    public function losses():Int {
        return games >= 0 && wins >= 0 && games >= wins ? games - wins : -1;
    }

    public function inPlacement():Bool {
        return games >= 0 && games < RankedStats.placementGames();
    }

    /** True when nothing is missing that the API could fill in. */
    public function complete():Bool {
        return elo > 0 && games >= 0 && wins >= 0 && peak >= 0 && rank >= 0;
    }

    /** Tier shown on the panel: the server's or the API's tier when known, else the one the Elo falls in. */
    public function tierStar():Int {
        if (inPlacement()) return 0;
        if (star >= 0) return star;
        return elo > 0 ? RankedStats.starFromElo(elo) : 0;
    }

    public function winDelta():Int {
        return RankedStats.eloChange(elo, opponentElo, games, true);
    }

    public function lossDelta():Int {
        return RankedStats.eloChange(elo, opponentElo, games, false);
    }

    public function canPredict():Bool {
        return elo > 0 && opponentElo > 0;
    }
}
