package bh.platform;

import bh.platform.GameReviewData;
import haxe.Json;

/**
 * JSON serializer and v1/v2/v3 backward-compatible deserializer for GameReviewMatch.
 */
class GameReviewCodec {
    public static function toJson(match:GameReviewMatch):String {
        if (match == null) return "{}";
        var pList:Array<Dynamic> = [];
        for (p in match.players) {
            var curve:Array<Dynamic> = [];
            for (pt in p.damageCurve) {
                var o:Dynamic = {t: pt.timeMs, d: pt.damage, k: pt.isKO};
                if (pt.isKO && pt.killerEnt >= 0) {
                    o.ke = pt.killerEnt;
                    o.a = pt.attack;
                }
                curve.push(o);
            }
            var atks:Array<Dynamic> = [];
            for (a in p.attacks) {
                atks.push({
                    k: a.key,
                    n: a.name,
                    w: a.weaponKey,
                    d: a.damage,
                    h: a.hits,
                    ko: a.kos,
                    u: a.uses
                });
            }
            var po:Dynamic = {
                entId: p.entId,
                userId: p.userId,
                name: p.name,
                team: p.team,
                isLocal: p.isLocal,
                legendId: p.legendId,
                legendName: p.legendName,
                portrait: p.portrait,
                portraitFile: p.portraitFile,
                color: p.color,
                damageDealt: p.damageDealt,
                damageTaken: p.damageTaken,
                kos: p.kos,
                falls: p.falls,
                selfKos: p.selfKos,
                dodges: p.dodges,
                airDodges: p.airDodges,
                dodgeGrid: p.dodgeGrid,
                dashes: p.dashes,
                jumps: p.jumps,
                airPct: p.airPct,
                wallPct: p.wallPct,
                clashes: p.clashes,
                trueCombos: p.trueCombos,
                strings: p.strings,
                bestComboHits: p.bestComboHits,
                bestComboDamage: p.bestComboDamage,
                bestStringHits: p.bestStringHits,
                bestStringDamage: p.bestStringDamage,
                apsPeak: p.apsPeak,
                apsAvg: p.apsAvg,
                apsMedian: p.apsMedian,
                apsLowest: p.apsLowest,
                damageCurve: curve,
                attacks: atks
            };
            if (p.apiElo > 0) po.apiElo = p.apiElo;
            if (p.apiPeakElo > 0) po.apiPeakElo = p.apiPeakElo;
            if (p.apiTier != null && p.apiTier != "") po.apiTier = p.apiTier;
            pList.push(po);
        }
        var evList:Array<Dynamic> = [];
        if (match.events != null) {
            for (ev in match.events) {
                if (ev.kind == GameReviewData.EV_INPUT) continue;
                var o:Dynamic = {k: ev.kind, t: ev.tick, a: ev.entA};
                if (ev.entB != 0) o.b = ev.entB;
                if (ev.dirMask != 0) o.m = ev.dirMask;
                if (ev.airborne) o.air = 1;
                if (ev.wasStunned) o.st = 1;
                if (ev.damage != 0) o.d = Math.round(ev.damage * 10) / 10;
                if (ev.seq != 0) o.s = ev.seq;
                if (ev.isThrow) o.th = 1;
                if (ev.atkKey != null && ev.atkKey != "") o.ak = ev.atkKey;
                if (ev.atkName != null && ev.atkName != "") o.an = ev.atkName;
                if (ev.weaponKey != null && ev.weaponKey != "") o.wk = ev.weaponKey;
                if (ev.x != null && ev.x != 0) o.x = ev.x;
                if (ev.y != null && ev.y != 0) o.y = ev.y;
                if (ev.offStage == true) o.off = 1;
                if (ev.threat == true) o.thr = 1;
                if (ev.hitLanded == true) o.hl = 1;
                evList.push(o);
            }
        }
        return Json.stringify({
            version: match.version,
            mode: match.mode,
            mapName: match.mapName,
            durationMs: match.durationMs,
            isTeams: match.isTeams,
            savedAt: match.savedAt,
            replayFile: match.replayFile,
            players: pList,
            events: evList
        });
    }

    public static function fromJson(raw:String):Null<GameReviewMatch> {
        if (raw == null || StringTools.trim(raw) == "") return null;
        try {
            var obj:Dynamic = Json.parse(raw);
            if (obj == null || obj.players == null) return null;
            var arr:Array<Dynamic> = cast obj.players;
            if (!Std.isOfType(arr, Array) || arr.length == 0) return null;

            var m = new GameReviewMatch();
            m.version = asInt(obj.version, 1);
            m.mode = asStr(obj.mode, "STOCK");
            m.mapName = asStr(obj.mapName, "");
            m.durationMs = asInt(obj.durationMs, 0);
            m.isTeams = obj.isTeams == true;
            m.savedAt = asFloat(obj.savedAt, 0.0);
            m.replayFile = asStr(obj.replayFile, "");

            for (item in arr) {
                if (item == null) continue;
                var p = new GameReviewPlayer();
                p.entId = asInt(item.entId, 0);
                p.userId = asInt(item.userId, 0);
                p.name = asStr(item.name, "Player");
                p.team = asInt(item.team, 0);
                p.isLocal = item.isLocal == true;
                p.legendId = asInt(item.legendId, 0);
                p.legendName = asStr(item.legendName, "");
                p.portrait = asStr(item.portrait, "");
                p.portraitFile = asStr(item.portraitFile, "");
                p.color = asInt(item.color, 0xE85555);
                p.damageDealt = asInt(item.damageDealt, 0);
                p.damageTaken = asInt(item.damageTaken, 0);
                p.kos = asInt(item.kos, 0);
                p.falls = asInt(item.falls, 0);
                p.selfKos = asInt(item.selfKos, 0);
                p.dodges = asInt(item.dodges, 0);
                p.airDodges = asInt(item.airDodges, 0);
                if (item.dodgeGrid != null && Std.isOfType(item.dodgeGrid, Array)) {
                    var gArr:Array<Dynamic> = cast item.dodgeGrid;
                    for (gi in 0...9) {
                        p.dodgeGrid[gi] = gi < gArr.length ? asInt(gArr[gi], 0) : 0;
                    }
                }
                p.dashes = asInt(item.dashes, 0);
                p.jumps = asInt(item.jumps, 0);
                p.airPct = asInt(item.airPct, 0);
                p.wallPct = asInt(item.wallPct, 0);
                p.clashes = asInt(item.clashes, 0);
                p.trueCombos = asInt(item.trueCombos, 0);
                p.strings = asInt(item.strings, 0);
                p.bestComboHits = asInt(item.bestComboHits, 0);
                p.bestComboDamage = asInt(item.bestComboDamage, 0);
                p.bestStringHits = asInt(item.bestStringHits, 0);
                p.bestStringDamage = asInt(item.bestStringDamage, 0);
                p.apsPeak = asInt(item.apsPeak, 0);
                p.apsAvg = asFloat(item.apsAvg, 0.0);
                p.apsMedian = asFloat(item.apsMedian, 0.0);
                p.apsLowest = asInt(item.apsLowest, 0);
                p.apiElo = asInt(item.apiElo, 0);
                p.apiPeakElo = asInt(item.apiPeakElo, 0);
                p.apiTier = asStr(item.apiTier, "");

                if (item.damageCurve != null && Std.isOfType(item.damageCurve, Array)) {
                    var cArr:Array<Dynamic> = cast item.damageCurve;
                    for (pt in cArr) {
                        if (pt == null) continue;
                        var point = new GameReviewDamagePoint(asInt(pt.t, 0), asInt(pt.d, 0), pt.k == true);
                        if (point.isKO && pt.ke != null) {
                            point.killerEnt = asInt(pt.ke, -1);
                            point.attack = pt.a != null ? Std.string(pt.a) : "";
                        }
                        p.damageCurve.push(point);
                    }
                }
                if (item.attacks != null && Std.isOfType(item.attacks, Array)) {
                    var aArr:Array<Dynamic> = cast item.attacks;
                    for (ak in aArr) {
                        if (ak == null) continue;
                        var a = new GameReviewAttack(
                            asStr(ak.k, ""),
                            asStr(ak.n, "Attack"),
                            asStr(ak.w, "")
                        );
                        a.damage = asInt(ak.d, 0);
                        a.hits = asInt(ak.h, 0);
                        a.kos = asInt(ak.ko, 0);
                        a.uses = asInt(ak.u, 0);
                        p.attacks.push(a);
                    }
                }
                m.players.push(p);
            }
            if (obj.events != null && Std.isOfType(obj.events, Array)) {
                var eArr:Array<Dynamic> = cast obj.events;
                for (eo in eArr) {
                    if (eo == null) continue;
                    m.events.push({
                        kind: asInt(eo.k, 0),
                        tick: asInt(eo.t, 0),
                        entA: asInt(eo.a, 0),
                        entB: asInt(eo.b, 0),
                        dirMask: asInt(eo.m, 0),
                        airborne: eo.air == 1 || eo.air == true,
                        wasStunned: eo.st == 1 || eo.st == true,
                        damage: asFloat(eo.d, 0.0),
                        seq: asInt(eo.s, 0),
                        isThrow: eo.th == 1 || eo.th == true,
                        atkKey: asStr(eo.ak, ""),
                        atkName: asStr(eo.an, ""),
                        weaponKey: asStr(eo.wk, ""),
                        x: eo.x != null ? asInt(eo.x, 0) : null,
                        y: eo.y != null ? asInt(eo.y, 0) : null,
                        offStage: eo.off == 1 || eo.off == true,
                        threat: eo.thr == 1 || eo.thr == true,
                        hitLanded: eo.hl == 1 || eo.hl == true
                    });
                }
            }
            return m.players.length > 0 ? m : null;
        } catch (_:Dynamic) {
            return null;
        }
    }

    static function asInt(v:Dynamic, def:Int):Int {
        if (v == null) return def;
        if (Std.isOfType(v, Int)) return cast v;
        if (Std.isOfType(v, Float)) return Math.round((v : Float));
        var parsed = Std.parseInt(Std.string(v));
        return parsed != null ? parsed : def;
    }

    static function asFloat(v:Dynamic, def:Float):Float {
        if (v == null) return def;
        if (Std.isOfType(v, Float) || Std.isOfType(v, Int)) return (v : Float);
        var parsed = Std.parseFloat(Std.string(v));
        return Math.isNaN(parsed) ? def : parsed;
    }

    static function asStr(v:Dynamic, def:String):String {
        return v == null ? def : Std.string(v);
    }
}
