package port.runtime;

import bh.platform.DummyDrift;
import bh.platform.Hooks;
import bh.platform.OnlineTraining;
import bh.platform.OnlineTrainingPanel;
import bh.platform.net.P2PSession;
import bh.platform.net.PeerTraining;
import bh.platform.net.TrainingSync;

typedef TrainInvite = {id:String, name:String, at:Float, level:Int, levelName:String};
typedef FriendInfo = {id:String, name:String, playing:Bool, online:Bool, dopamine:Bool, mismatch:Bool};

class NcTrainLink {
    static inline var CONTROL:Int = 0;
    static inline var GAME:Int = 1;
    static inline var PROTOCOL:Int = 3;
    public static inline var INVITE_MS:Float = 30000.0;
    static inline var REACH_MS:Float = 4000.0;
    static inline var PING_INTERVAL_MS:Float = 4000.0;
    static inline var PEER_TTL_MS:Float = 15000.0;
    static inline var START_GRACE_MS:Float = 5000.0;
    static inline var JOIN_MS:Float = 15000.0;
    static inline var CLOSE_MS:Float = 2000.0;
    static inline var PROBE_CLOSE_MS:Float = 4500.0;
    static inline var PUMP_MS:Float = 100.0;
    static inline var ACCEPT_MS:Float = 1000.0;
    static inline var IDLE_POLL_MS:Float = 150.0;
    static inline var PANEL_POLL_MS:Float = 100.0;
    static inline var STEAM_OK:Int = 1;
    static inline var LINK_CONNECTED:Int = 3;
    static inline var LINK_CLOSED_BY_PEER:Int = 4;
    static inline var LINK_PROBLEM:Int = 5;

    public static var clockMs:Null<Void->Float> = null;
    public static var panelOpen:Bool = false;
    public static var selectedLevelId:Int = -1;

    static var opened:Bool = false;
    static var udp:sys.net.UdpSocket = null;
    static var udpPeer:sys.net.Address = null;
    static var udpRole:String = "";
    static var auto:Bool = false;
    static var autoDone:Bool = false;

    public static var partner:String = null;
    public static var partnerName:String = "";
    public static var state:String = "idle";
    public static var note:String = "";

    static var localSlot:Int = 0;
    static var invitedAt:Float = 0.0;
    static var inviteAcked:Bool = false;
    static var startedAt:Float = 0.0;
    static var joinedAt:Float = 0.0;
    static var menuPaused:Bool = false;
    static var closing:Map<String, Float> = new Map();
    static var closingCount:Int = 0;
    static var invites:Array<TrainInvite> = [];
    static var friendCache:Array<{id:String, name:String, playing:Bool, online:Bool}> = [];
    static var friendsAt:Float = -1e9;
    static var polledAt:Float = -1e9;
    static var pumpedAt:Float = -1e9;
    static var acceptedAt:Float = -1e9;
    static var pingedAt:Float = -1e9;
    static var linkState:Int = -1;
    static var linkUp:Bool = false;
    static var heard:Map<String, Bool> = new Map();
    static var incoming:Map<String, Int> = new Map();
    static var peerSeen:Map<String, Float> = new Map();
    static var peerMismatch:Map<String, Int> = new Map();
    static var pending:Dynamic = null;
    static var leftAt:Float = 0.0;
    static var outAt:Float = -1.0;

    static function now():Float {
        return clockMs != null ? clockMs() : haxe.Timer.stamp() * 1000.0;
    }

    static function open():Void {
        if (opened) return;
        opened = true;
        auto = false;
        TrainingSync.init();
        Hooks.pauseMenuPausing.add(pauseMenuOpened);
        var spec = Sys.getEnv("DOPAMINE_TRAIN_UDP");
        if (spec == null || spec == "") spec = Sys.getEnv("NC_TRAIN_UDP");
        if (spec != null && spec != "") {
            var parts = spec.split(":");
            try {
                udp = new sys.net.UdpSocket();
                udp.bind(new sys.net.Host("127.0.0.1"), Std.parseInt(parts[0]));
                udp.setBlocking(false);
                udpPeer = new sys.net.Address();
                udpPeer.host = new sys.net.Host("127.0.0.1").ip;
                udpPeer.port = Std.parseInt(parts[1]);
                udpRole = parts.length > 2 ? parts[2] : "";
                NcLog.say("online training: local UDP link " + spec);
                auto = Sys.getEnv("DOPAMINE_TRAIN_AUTO") == "1" || Sys.getEnv("NC_TRAIN_AUTO") == "1";
            } catch (e:Dynamic) {
                udp = null;
                NcLog.say("online training: no local UDP link (" + e + ")");
            }
        }
    }

    static function sendRaw(channel:Int, data:haxe.io.Bytes, reliable:Bool = true):Int {
        if (partner == null) return -1;
        if (udp != null) {
            var out = haxe.io.Bytes.alloc(data.length + 1);
            out.set(0, channel);
            out.blit(1, data, 0, data.length);
            try udp.sendTo(out, 0, out.length, udpPeer) catch (_:Dynamic) {}
            return STEAM_OK;
        }
        return NcSteam.send(partner, data, channel, channel == CONTROL && reliable);
    }

    static function control(message:Dynamic, ?to:String, reliable:Bool = true):Int {
        var keep = partner;
        if (to != null) partner = to;
        message.v = PROTOCOL;
        var result = sendRaw(CONTROL, haxe.io.Bytes.ofString(haxe.Json.stringify(message)), reliable);
        if (result != STEAM_OK && reliable) NcLog.say("online training: sending " + message.t + " failed, Steam result " + result);
        partner = keep;
        return result;
    }

    static function received(from:String, channel:Int, data:haxe.io.Bytes):Void {
        if (channel == GAME) {
            if (state == "running" && from == partner) {
                var b = new flash.utils.ByteArray();
                for (i in 0...data.length) b.writeByte(data.get(i));
                b.position = 0;
                P2PSession.pipeReceived(b);
            }
            return;
        }
        var m:Dynamic = try haxe.Json.parse(data.toString()) catch (_:Dynamic) null;
        if (m == null) return;
        var kind = Std.string(m.t);
        if (m.v != PROTOCOL) {
            peerMismatch.set(from, Std.isOfType(m.v, Int) ? (m.v : Int) : -1);
            peerSeen.remove(from);
            if (kind != "ping" && kind != "pong") {
                say("Version mismatch with " + friendName(from) + " (protocol " + m.v + " vs " + PROTOCOL + ") - update both clients");
            }
            if (kind == "invite") control({t: "decline", why: "different DopamineBH versions"}, from);
            if (from == partner && (state == "inviting" || state == "accepting")) reset();
            return;
        }
        peerSeen.set(from, now());
        peerMismatch.remove(from);
        if (state == "inviting" && from == partner) inviteAcked = true;
        switch (kind) {
            case "ping":
                if (udp == null) NcSteam.accept(from);
                control({t: "pong"}, from, false);
            case "pong", "invite_ack":
                // Presence & reachability recorded above
            case "invite":
                if (state != "idle") {
                    control({t: "decline", why: "busy"}, from);
                    closeSoon(from);
                    return;
                }
                control({t: "invite_ack"}, from, false);
                var lvl = m.level != null ? Std.int(m.level) : 0;
                var lvlName = m.levelName != null ? Std.string(m.levelName) : "";
                invites = invites.filter(i -> i.id != from);
                invites.push({id: from, name: Std.string(m.name), at: now(), level: lvl, levelName: lvlName});
                note = Std.string(m.name) + " invites you to 2v2 Online Training";
                NcLog.say("online training: " + note);
                if (autoMenuReady()) accept(from);
            case "cancel":
                invites = invites.filter(i -> i.id != from);
            case "decline":
                if (state == "inviting" && from == partner) {
                    say(partnerName + " declined" + (m.why != null ? " (" + m.why + ")" : ""));
                    reset();
                } else if (state == "accepting" && from == partner) {
                    say("Couldn't join " + partnerName + (m.why != null ? ": " + m.why : ""));
                    reset();
                }
            case "accept":
                if (state == "inviting" && from == partner) {
                    start(m.records);
                } else if (from != partner) {
                    control({t: "decline", why: "the invite expired"}, from);
                    closeSoon(from);
                }
            case "start":
                if (state == "accepting" && from == partner) {
                    localSlot = 1;
                    var td = m.teamDamage != null ? (m.teamDamage == true) : true;
                    begin(m.records, m.room, m.seed, m.level, 1, td);
                }
            case "map":
                if (state == "running" && from == partner) {
                    say(partnerName + " changed the map");
                    var td = m.teamDamage != null ? (m.teamDamage == true) : OnlineTraining.teamDamage;
                    begin(m.records, m.room, m.seed, m.level, localSlot, td);
                }
            case "bye":
                if (from == partner && state != "idle") {
                    say(partnerName + " left online training");
                    PeerTraining.leaveMatch();
                    reset();
                }
        }
    }

    static function drainChannel(channel:Int):Void {
        for (_ in 0...256) {
            var m = NcSteam.receive(channel);
            if (m == null) break;
            received(m.from, channel, m.data);
        }
    }

    static var udpBuf:haxe.io.Bytes = null;
    static var udpFrom:sys.net.Address = null;

    static function poll():Void {
        if (udp != null) {
            if (udpBuf == null) udpBuf = haxe.io.Bytes.alloc(4096);
            if (udpFrom == null) udpFrom = new sys.net.Address();
            for (_ in 0...256) {
                var n = try udp.readFrom(udpBuf, 0, udpBuf.length, udpFrom) catch (_:Dynamic) -1;
                if (n <= 0) break;
                if (partner == null && udpRole != "") partner = "udp";
                received("udp", udpBuf.get(0), udpBuf.sub(1, n - 1));
            }
            return;
        }
        var at = now();
        if (state == "idle" && clockMs == null) {
            var interval = panelOpen ? PANEL_POLL_MS : IDLE_POLL_MS;
            if (at - polledAt < interval) return;
        }
        polledAt = at;
        if (!NcSteam.open()) return;
        if (at - pumpedAt >= PUMP_MS) {
            pumpedAt = at;
            NcSteam.pump();
            watchLink();
        }
        var id:String;
        while ((id = NcSteam.request()) != null) {
            NcLog.say("online training: Steam asked about a link from " + friendName(id) + ", state " + state);
            if (isFriend(id)) {
                var accepted = NcSteam.accept(id);
                heardFrom(id, "Steam's request, accepted " + accepted);
            } else {
                NcSteam.close(id);
                NcLog.say("online training: refused link from non-friend (" + friendCache.length + " friends known)");
            }
        }
        if (at - acceptedAt >= ACCEPT_MS && (state != "idle" || !PeerTraining.inMatch())) {
            acceptedAt = at;
            for (f in friends(true)) if (f.id != partner && NcSteam.accept(f.id)) heardFrom(f.id, "friend poll");
        }
        drainChannel(CONTROL);
        if (state == "running") {
            drainChannel(GAME);
        } else {
            // Drain and discard any stale GAME packets arriving during leaving/idle so they never leak into the next session.
            for (_ in 0...64) if (NcSteam.receive(GAME) == null) break;
        }
    }

    static function heardFrom(id:String, how:String):Void {
        if (heard.exists(id)) return;
        heard.set(id, true);
        for (f in friendCache) if (f.id == id) NcLog.say("online training: Steam link from " + f.name + " (" + how + ")");
    }

    static function linkName(s:Int):String {
        return switch (s) {
            case 0: "none";
            case 1: "connecting";
            case 2: "finding a route";
            case 3: "connected";
            case 4: "closed by peer";
            case 5: "problem on this PC";
            default: "state " + s;
        }
    }

    static function friendName(id:String):String {
        for (f in friendCache) if (f.id == id) return f.name;
        return "someone";
    }

    static function watchIncoming():Void {
        for (id in heard.keys()) {
            if (id == partner) continue;
            var current = NcSteam.connection(id);
            if (incoming.get(id) == current) continue;
            incoming.set(id, current);
            NcLog.say("online training: Steam link from " + friendName(id) + ": " + linkName(current));
        }
    }

    static function watchLink():Void {
        if (udp != null) return;
        watchIncoming();
        if (partner == null) return;
        var current = NcSteam.connection(partner);
        if (current == linkState) return;
        linkState = current;
        if (current == LINK_CONNECTED) linkUp = true;
        var broken = current == LINK_CLOSED_BY_PEER || current == LINK_PROBLEM;
        NcLog.say("online training: Steam link to " + partnerName + ": " + linkName(current)
            + (broken ? " [" + NcSteam.link(partner) + "]; " + NcSteam.status() : ""));
        if (broken && state == "inviting") {
            say(partnerName + " is not running DopamineBH (or closed connection)");
            reset();
        }
    }

    public static function probeFriends(force:Bool = false):Void {
        if (udp != null) {
            peerSeen.set("udp", now());
            return;
        }
        if (!NcSteam.open()) return;
        var at = now();
        var minGap = force ? 1000.0 : PING_INTERVAL_MS;
        if (at - pingedAt < minGap) return;
        pingedAt = at;
        for (f in friends(true)) {
            if (f.id == partner) continue;
            control({t: "ping"}, f.id, false);
            if (!isPeerDopamine(f.id)) closeSoon(f.id, PROBE_CLOSE_MS);
        }
    }

    static function isPeerDopamine(id:String):Bool {
        var seen = peerSeen.get(id);
        return seen != null && (now() - seen) <= PEER_TTL_MS;
    }

    public static function tick():Void {
        try step() catch (e:Dynamic) NcLog.say("online training: " + e + haxe.CallStack.toString(haxe.CallStack.exceptionStack()));
    }

    static function autoMenuReady():Bool {
        if (!auto || udp == null) return false;
        if (PeerTraining.notReady() != null) return false;
        if (PeerTraining.inMatch()) return true;
        var menu:Dynamic = ScreenManager.screenMainMenu;
        return menu != null && port.runtime.As3.toBool(menu.isActive);
    }

    static function step():Void {
        open();
        if (state == "idle") PeerTraining.stopIfIdle();
        try poll() catch (e:Dynamic) NcLog.say("online training: " + e);
        if (state == "inviting") {
            var elapsed = now() - invitedAt;
            var reachLimit = (udp != null && auto) ? INVITE_MS : REACH_MS;
            if (!inviteAcked && !linkUp && elapsed > reachLimit) {
                say(partnerName + " is not running DopamineBH (or is on a different version)");
                control({t: "cancel"});
                reset();
                autoDone = false;
            } else if (elapsed > INVITE_MS) {
                say(partnerName + " didn't answer");
                control({t: "cancel"});
                reset();
                autoDone = false;
            }
        }
        if (state == "accepting" && now() - joinedAt > JOIN_MS) {
            say(partnerName + " didn't start the training: invite may have expired");
            reset();
        }
        if (invites.length > 0) {
            var t = now();
            var i = invites.length - 1;
            while (i >= 0) {
                if (t - invites[i].at >= INVITE_MS) invites.splice(i, 1);
                i--;
            }
        }
        if (panelOpen) probeFriends(false);
        if (closingCount > 0) closeDue();
        watchPauseMenu();
        if (state == "leaving") leaving();
        if (state == "running" && now() - startedAt > START_GRACE_MS && !OnlineTraining.active) {
            control({t: "bye"});
            say("Online training ended");
            reset();
        }
        if (udp != null && PeerTraining.notReady() == null) PeerTraining.offlineId(udpRole == "host" ? 1 : 2);
        if (!autoDone && udpRole == "host" && state == "idle" && autoMenuReady()) {
            autoDone = true;
            partner = "udp";
            invite("udp", "Local test");
        }
        if (state == "idle" && invites.length > 0 && autoMenuReady()) {
            accept(invites[0].id);
        }
        OnlineTrainingPanel.refreshIfOpen();
    }

    public static function report():String {
        var line = state + " with " + (partnerName == "" ? "-" : partnerName) + ", invites " + invites.length + "; "
            + PeerTraining.describe();
        if (P2PSession.pipe != null) {
            line += "; P2P " + P2PSession.pathName + ", ping " + P2PSession.ping + "ms, delay " + P2PSession.inputDelay
                + ", rollbacks " + P2PSession.rollbackCount + ", deepest " + P2PSession.deepestRollback
                + ", waits " + P2PSession.waitCount + ", desyncs " + P2PSession.desyncCount
                + (P2PSession.peerLost ? ", peer lost" : "");
        }
        NcLog.say("online training report: " + line);
        return line;
    }

    static function isFriend(id:String):Bool {
        for (f in friends(false)) if (f.id == id) return true;
        return false;
    }

    public static function friends(playingOnly:Bool):Array<{id:String, name:String, playing:Bool, online:Bool}> {
        if (now() - friendsAt > 5000) {
            friendsAt = now();
            friendCache = NcSteam.friends();
        }
        return playingOnly ? friendCache.filter(f -> f.playing) : friendCache;
    }

    public static function listFriends():Array<FriendInfo> {
        var out:Array<FriendInfo> = [];
        for (f in friends(false)) {
            if (!f.playing && !f.online) continue;
            var dop = isPeerDopamine(f.id);
            var mis = !dop && peerMismatch.exists(f.id);
            out.push({id: f.id, name: f.name, playing: f.playing, online: f.online, dopamine: dop, mismatch: mis});
        }
        if (udp != null) {
            out.push({id: "udp", name: "Local test (UDP)", playing: true, online: true, dopamine: isPeerDopamine("udp"), mismatch: false});
        }
        out.sort(function(a:FriendInfo, b:FriendInfo):Int {
            if (a.dopamine != b.dopamine) return a.dopamine ? -1 : 1;
            if (a.playing != b.playing) return a.playing ? -1 : 1;
            var an = a.name.toLowerCase();
            var bn = b.name.toLowerCase();
            return an < bn ? -1 : (an > bn ? 1 : 0);
        });
        return out;
    }

    public static function listInvites():Array<TrainInvite> {
        return invites.copy();
    }

    public static inline function inviteCount():Int {
        return invites.length;
    }

    public static inline function firstInvite():Null<TrainInvite> {
        return invites.length > 0 ? invites[0] : null;
    }

    public static function inviteRemainingSec(inv:TrainInvite):Int {
        var rem = INVITE_MS - (now() - inv.at);
        return rem > 0 ? Std.int(Math.ceil(rem / 1000.0)) : 0;
    }

    public static function chosenLevelId():Int {
        return selectedLevelId > 0 ? selectedLevelId : PeerTraining.levelId();
    }

    public static function chosenMapName():String {
        var id = chosenLevelId();
        for (m in PeerTraining.maps()) {
            if (m.id == id) return m.name;
        }
        return PeerTraining.currentMap();
    }

    public static function cycleMap(delta:Int):Void {
        var all = PeerTraining.maps();
        if (all.length == 0) return;
        var curId = chosenLevelId();
        var curIdx = 0;
        for (i in 0...all.length) {
            if (all[i].id == curId) {
                curIdx = i;
                break;
            }
        }
        var next = (curIdx + delta % all.length + all.length) % all.length;
        selectedLevelId = all[next].id;
    }

    public static function selectMap(levelId:Int):Void {
        selectedLevelId = levelId;
        if (state == "running") pickMap(levelId);
    }

    static function myName():String {
        var me = udp != null ? null : NcSteam.me();
        return me != null && me.name != "" ? me.name : "Player " + PeerTraining.myId();
    }

    public static function invite(id:String, name:String):Void {
        if (state != "idle") return;
        var why = PeerTraining.notReady();
        if (why != null) {
            say("Can't invite: " + why);
            return;
        }
        partner = id;
        partnerName = name;
        state = "inviting";
        invitedAt = now();
        inviteAcked = isPeerDopamine(id);
        var sent = control({t: "invite", name: myName(), level: chosenLevelId(), levelName: chosenMapName()});
        if (sent != STEAM_OK) {
            say("Couldn't send invite to " + name + " (Steam result " + sent + ")");
            reset();
            return;
        }
        NcLog.say("online training: Steam at invite: " + (udp != null ? "local link" : NcSteam.status()));
        say("Invited " + name + " to 2v2 online training");
    }

    public static function accept(id:String):Void {
        var why = PeerTraining.notReady();
        var from = invites.filter(i -> i.id == id);
        if (from.length == 0) return;
        if (why != null) {
            say("Can't accept yet: " + why);
            return;
        }
        invites = invites.filter(i -> i.id != id);
        partner = id;
        partnerName = from[0].name;
        state = "accepting";
        joinedAt = now();
        var mine = PeerTraining.localRecords(null, myName()).filter((r:Dynamic) -> Std.int(r[0]) != 3);
        control({t: "accept", records: mine});
        say("Joining " + partnerName + "'s 2v2 online training...");
    }

    public static function decline(id:String):Void {
        invites = invites.filter(i -> i.id != id);
        control({t: "decline"}, id);
        closeSoon(id);
    }

    public static function cancel():Void {
        NcLog.say("online training: cancelled while " + state + " with " + partnerName);
        if (state == "inviting") control({t: "cancel"});
        else if (state == "running") {
            control({t: "bye"});
            PeerTraining.leaveMatch();
        }
        reset();
    }

    static function start(guest:Array<Dynamic>):Void {
        var local:Array<Dynamic> = PeerTraining.localRecords(null, myName());
        var mine = local.filter((r:Dynamic) -> Std.int(r[0]) != 3);
        var bots = local.filter((r:Dynamic) -> Std.int(r[0]) == 3);
        if (mine.length < 1 || guest == null || guest.length < 1) {
            say("Online training couldn't start (players don't match)");
            control({t: "decline", why: "players don't match"});
            reset();
            return;
        }
        // 2v2 combo setup: Host (Team 1) + Guest (Team 1) + Dummy Bot (Team 2)
        var records:Array<Dynamic> = [mine[0], guest[0]].concat(bots.length > 0 ? [bots[0]] : []);
        var room = 1 + Std.random(0x3FFFFFFF);
        var seed = Std.random(0x3FFFFFFF);
        var level = chosenLevelId();
        var td = OnlineTraining.teamDamage;
        localSlot = 0;
        control({t: "start", records: records, room: room, seed: seed, level: level, teamDamage: td});
        begin(records, room, seed, level, 0, td);
    }

    static function begin(records:Array<Dynamic>, room:Dynamic, seed:Dynamic, level:Dynamic, slot:Int, td:Bool):Void {
        pending = {records: records, room: Std.int(room), seed: Std.int(seed), level: Std.int(level), slot: slot, teamDamage: td};
        state = "leaving";
        leftAt = now();
        outAt = -1.0;
        P2PSession.stop();
        TrainingSync.reset();
        PeerTraining.leaveMatch();
    }

    static function leaving():Void {
        if (PeerTraining.inMatch()) {
            outAt = -1.0;
            if (now() - leftAt > 15000) {
                fail("the Training match didn't close");
            } else if (Std.int(now() - leftAt) % 1500 < 20) {
                PeerTraining.leaveMatch();
            }
            return;
        }
        if (outAt < 0) outAt = now();
        if (now() - outAt < 400) return;
        P2PSession.register();
        P2PSession.pipe = {name: udp != null ? "local link" : "Steam", send: sendGame};
        state = "running";
        startedAt = now();
        OnlineTraining.partnerName = partnerName;
        try {
            PeerTraining.apply(null, pending.records, pending.slot, pending.teamDamage);
            if (!PeerTraining.launch(null, pending.room, pending.seed, pending.level, pending.slot, pending.teamDamage)) {
                throw "the level isn't known";
            }
            say("2v2 Online Training with " + partnerName);
        } catch (e:Dynamic) {
            NcLog.say("online training: could not start: " + e + haxe.CallStack.toString(haxe.CallStack.exceptionStack()));
            fail("it couldn't start");
        }
        pending = null;
    }

    static function fail(why:String):Void {
        say("Online training stopped: " + why);
        control({t: "bye"});
        reset();
    }

    static function sendGame(_id:Dynamic, body:flash.utils.ByteArray):Void {
        var at = body.position;
        body.position = 0;
        var out = haxe.io.Bytes.alloc(body.length);
        for (i in 0...body.length) out.set(i, body.readUnsignedByte());
        body.position = at;
        sendRaw(GAME, out);
    }

    static function reset():Void {
        if (partner != null && udp == null) {
            NcLog.say("online training: closing Steam link to " + partnerName + " [" + NcSteam.link(partner) + "]");
        }
        P2PSession.stop();
        P2PSession.pipe = null;
        TrainingSync.reset();
        if (partner != null) closeSoon(partner);
        state = "idle";
        partner = null;
        partnerName = "";
        OnlineTraining.partnerName = "";
        linkState = -1;
        linkUp = false;
        inviteAcked = false;
        heard = new Map();
        incoming = new Map();
        menuPaused = false;
    }

    static function pauseMenuOpened(core:Dynamic):Bool {
        if (state != "running" || !TrainingSync.usable) return false;
        if (!TrainingSync.paused && !P2PSession.hasPendingPause()) {
            TrainingSync.pauseKey(core, "F7", 0);
            menuPaused = true;
            NcLog.say("online training: menu opened, pausing both peers");
        }
        return true;
    }

    static function watchPauseMenu():Void {
        if (!menuPaused) return;
        var pMenu:Dynamic = ScreenManager.screenPause;
        var tMenu:Dynamic = ScreenManager.screenTrainingMenu;
        var pOpen = pMenu != null && port.runtime.As3.toBool(pMenu.isActive);
        var tOpen = tMenu != null && port.runtime.As3.toBool(tMenu.isActive);
        if (pOpen || tOpen) return;
        menuPaused = false;
        if (state != "running" || !TrainingSync.usable) return;
        if (!TrainingSync.paused && !P2PSession.hasPendingPause()) return;
        P2PSession.scheduleCommand(OnlineTraining.core(), TrainingSync.CMD_PAUSE, 0, 0, 0);
        NcLog.say("online training: menu closed, resuming both peers");
    }

    static function closeSoon(id:String, delayMs:Float = CLOSE_MS):Void {
        if (udp == null) {
            if (!closing.exists(id)) closingCount++;
            closing.set(id, now() + delayMs);
        }
    }

    static function closeDue():Void {
        if (closingCount == 0) return;
        var t = now();
        var due:Array<String> = null;
        for (id => at in closing) {
            if (t >= at) {
                if (due == null) due = [];
                due.push(id);
            }
        }
        if (due == null) return;
        for (id in due) {
            if (closing.remove(id)) closingCount--;
            if (id != partner && !isPeerDopamine(id)) NcSteam.close(id);
        }
    }

    static function say(text:String):Void {
        note = text;
        NcLog.say("online training: " + text);
        try DummyDrift.show(text, 4000) catch (_:Dynamic) {}
    }

    public static function pickMap(level:Int):Void {
        if (state != "running") return;
        selectedLevelId = level;
        var records:Array<Dynamic> = PeerTraining.currentRecords();
        var room = 1 + Std.random(0x3FFFFFFF);
        var seed = Std.random(0x3FFFFFFF);
        var td = OnlineTraining.teamDamage;
        control({t: "map", records: records, room: room, seed: seed, level: level, teamDamage: td});
        say("Changing map...");
        begin(records, room, seed, level, localSlot, td);
    }

    public static function signature():String {
        var invSig = [for (i in invites) i.id + ":" + inviteRemainingSec(i)].join(",");
        var dopCount = 0;
        var misCount = 0;
        for (f in friends(true)) {
            if (isPeerDopamine(f.id)) dopCount++;
            else if (peerMismatch.exists(f.id)) misCount++;
        }
        return state + "|" + partnerName + "|" + invSig + "|" + friends(true).length
            + "|" + dopCount + "|" + misCount + "|" + chosenLevelId() + "|" + note
            + "|" + PeerTraining.currentMap() + "|" + (TrainingSync.displayTeamDamage() ? "1" : "0")
            + "|" + P2PSession.ping + "|" + P2PSession.rollbackCount + "|" + P2PSession.desyncCount;
    }
}
