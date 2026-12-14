package bh.platform;

import bh.platform.ProfileStats;

/**
 * Defensive JSON payload parsers and legend/weapon aggregators for Brawlhalla v1 profile responses.
 */
class ProfileStatsParser {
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
                w = new WeaponStat(key, ProfileStatsMath.weaponDisplayName(key), false);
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
