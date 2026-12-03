package bh.platform.net;

import bh.platform.Hooks;
import bh.platform.OnlineTraining;
import bh.platform.Platform;
import flash.utils.ByteArray;
import haxe.ds.IntMap;

typedef Pipe = {
    name:String,
    send:(Dynamic, ByteArray)->Void
};

private typedef PendingCmd = {
    seq:Int,
    execFrame:Int,
    cmdId:Int,
    arg1:Int,
    arg2:Int,
    sentAt:Float,
    executed:Bool
};

class P2PSession {
    static inline var PKT_READY:Int = 1;
    static inline var PKT_INPUT:Int = 2;
    static inline var PKT_PING:Int = 3;
    static inline var PKT_PONG:Int = 4;
    static inline var PKT_HASH:Int = 5;
    static inline var PKT_CMD:Int = 6;
    static inline var PKT_CMD_ACK:Int = 7;

    static inline var REDUNDANCY:Int = 12;
    static inline var MAX_PREDICTION:Int = 8;
    static inline var HASH_INTERVAL:Int = 30;
    static inline var PING_MS:Float = 400.0;
    static inline var READY_MS:Float = 80.0;
    static inline var RESEND_INPUT_MS:Float = 50.0;
    static inline var CMD_RESEND_MS:Float = 80.0;
    static inline var PEER_TIMEOUT_MS:Float = 12000.0;

    public static var pipe:Null<Pipe> = null;
    public static var pathName:String = "";
    public static var ping:Int = 0;
    public static var inputDelay:Int = 2;
    public static var rollbackCount:Int = 0;
    public static var deepestRollback:Int = 0;
    public static var waitCount:Int = 0;
    public static var desyncCount:Int = 0;
    public static var peerLost:Bool = false;
    public static var ready:Bool = false;

    public static var onCommand:Null<(Int, Int, Int)->Void> = null;
    public static var onDesync:Null<(Int, Int, Int)->Void> = null;

    static var registered:Bool = false;
    static var active:Bool = false;
    static var roomId:Int = 0;
    static var localSlot:Int = 0;
    static var readyLocal:Bool = false;
    static var readyRemote:Bool = false;
    static var lastRecvAt:Float = 0.0;
    static var lastPingAt:Float = 0.0;
    static var lastReadyAt:Float = 0.0;
    static var lastInputSendAt:Float = 0.0;

    static var localInputs:IntMap<UInt> = new IntMap();
    static var localBotInputs:IntMap<UInt> = new IntMap();
    static var remoteInputs:IntMap<UInt> = new IntMap();
    static var remoteBotInputs:IntMap<UInt> = new IntMap();
    static var predictedInputs:IntMap<UInt> = new IntMap();
    static var predictedBotInputs:IntMap<UInt> = new IntMap();
    static var localHashes:IntMap<Int> = new IntMap();
    static var remoteHashes:IntMap<Int> = new IntMap();

    static var localLatestFrame:Int = -1;
    static var remoteConfirmedFrame:Int = -1;
    static var lastSimulatedFrame:Int = -1;
    static var lastHashedFrame:Int = -1;
    static var earliestMispredict:Int = 0x7fffffff;

    static var nextCmdSeq:Int = 1;
    static var outCmds:Array<PendingCmd> = [];
    static var inCmdQueue:Array<PendingCmd> = [];
    static var seenRemoteSeq:IntMap<Bool> = new IntMap();

    static function now():Float {
        return haxe.Timer.stamp() * 1000.0;
    }

    public static function register():Void {
        if (registered) return;
        registered = true;
        Hooks.inputSampled.add(onLocalInputSampled);
        Hooks.matchEnded.add(function(_:Dynamic):Void stop());
    }

    public static function start(room:Int, slot:Int):Void {
        register();
        active = true;
        roomId = room;
        localSlot = slot;
        pathName = pipe != null ? pipe.name : "none";
        ping = 0;
        // Fixed match input delay so GameCore never skips or duplicates local frames mid-match.
        inputDelay = (pipe != null && pipe.name == "local link") ? 1 : 2;
        rollbackCount = 0;
        deepestRollback = 0;
        waitCount = 0;
        desyncCount = 0;
        peerLost = false;
        ready = false;
        readyLocal = false;
        readyRemote = false;
        lastRecvAt = now();
        lastPingAt = 0.0;
        lastReadyAt = 0.0;
        lastInputSendAt = 0.0;
        localInputs = new IntMap();
        localBotInputs = new IntMap();
        remoteInputs = new IntMap();
        remoteBotInputs = new IntMap();
        predictedInputs = new IntMap();
        predictedBotInputs = new IntMap();
        localHashes = new IntMap();
        remoteHashes = new IntMap();
        localLatestFrame = -1;
        remoteConfirmedFrame = -1;
        lastSimulatedFrame = -1;
        lastHashedFrame = -1;
        earliestMispredict = 0x7fffffff;
        nextCmdSeq = 1;
        outCmds = [];
        inCmdQueue = [];
        seenRemoteSeq = new IntMap();
        sendPing();
        Platform.log("p2p: session started room=" + room + " slot=" + slot + " delay=" + inputDelay + " via " + pathName);
    }

    public static function stop():Void {
        if (!active && pipe == null) return;
        active = false;
        ready = false;
        readyLocal = false;
        readyRemote = false;
        OnlineTraining.active = false;
        outCmds = [];
        inCmdQueue = [];
        Platform.log("p2p: session stopped (rollbacks=" + rollbackCount + ", deepest=" + deepestRollback + ", waits=" + waitCount + ", desyncs=" + desyncCount + ", ping=" + ping + "ms)");
    }

    public static function isActive():Bool {
        return active && pipe != null;
    }

    public static function currentFrame(core:Dynamic):Int {
        if (core == null) return 0;
        return Std.int(port.runtime.As3.toUInt(core.mServerTimeThisTick)) >> 4;
    }

    public static function scheduleCommand(core:Dynamic, cmdId:Int, arg1:Int, arg2:Int, delayFrames:Int = -1):Void {
        if (!isActive()) return;
        var base = currentFrame(core);
        var lead = delayFrames >= 0 ? delayFrames : (inputDelay + 3);
        var execFrame = base + lead;
        if (execFrame < 1) execFrame = 1;
        var cmd:PendingCmd = {
            seq: nextCmdSeq++,
            execFrame: execFrame,
            cmdId: cmdId,
            arg1: arg1,
            arg2: arg2,
            sentAt: 0.0,
            executed: false
        };
        outCmds.push(cmd);
        inCmdQueue.push(cmd);
        sendCmdPacket(cmd);
    }

    static function sendPacket(b:ByteArray):Void {
        if (pipe == null) return;
        b.position = 0;
        try pipe.send(null, b) catch (_:Dynamic) {}
    }

    static function sendReady():Void {
        var b = new ByteArray();
        b.writeByte(PKT_READY);
        b.writeInt(roomId);
        b.writeByte(localSlot);
        sendPacket(b);
        lastReadyAt = now();
    }

    static function sendPing():Void {
        var b = new ByteArray();
        b.writeByte(PKT_PING);
        b.writeInt(roomId);
        b.writeUnsignedInt(Std.int(now()) & 0x7fffffff);
        sendPacket(b);
        lastPingAt = now();
    }

    static function sendPong(stamp:UInt):Void {
        var b = new ByteArray();
        b.writeByte(PKT_PONG);
        b.writeInt(roomId);
        b.writeUnsignedInt(stamp);
        sendPacket(b);
    }

    static function sendHash(frame:Int, hash:Int):Void {
        var b = new ByteArray();
        b.writeByte(PKT_HASH);
        b.writeInt(roomId);
        b.writeUnsignedInt(frame);
        b.writeInt(hash);
        sendPacket(b);
    }

    static function sendCmdPacket(c:PendingCmd):Void {
        var b = new ByteArray();
        b.writeByte(PKT_CMD);
        b.writeInt(roomId);
        b.writeInt(c.seq);
        b.writeInt(c.execFrame);
        b.writeByte(c.cmdId);
        b.writeInt(c.arg1);
        b.writeInt(c.arg2);
        sendPacket(b);
        c.sentAt = now();
    }

    static function sendCmdAck(seq:Int):Void {
        var b = new ByteArray();
        b.writeByte(PKT_CMD_ACK);
        b.writeInt(roomId);
        b.writeInt(seq);
        sendPacket(b);
    }

    static function sendLocalInputs(upToFrame:Int):Void {
        if (upToFrame < 0) return;
        var start = upToFrame - REDUNDANCY + 1;
        if (start < 0) start = 0;
        var count = upToFrame - start + 1;
        if (count <= 0) return;
        var b = new ByteArray();
        b.writeByte(PKT_INPUT);
        b.writeInt(roomId);
        b.writeByte(localSlot);
        b.writeInt(remoteConfirmedFrame);
        b.writeByte(count);
        for (f in start...(upToFrame + 1)) {
            var bits:UInt = localInputs.exists(f) ? localInputs.get(f) : 0;
            var botBits:UInt = localBotInputs.exists(f) ? localBotInputs.get(f) : 0;
            b.writeInt(f);
            b.writeShort(cast (bits & 0xffff));
            b.writeShort(cast (botBits & 0xffff));
        }
        sendPacket(b);
        lastInputSendAt = now();
    }

    static function onLocalInputSampled(state:Dynamic, time:UInt, bits:UInt):Void {
        if (!isActive() || !OnlineTraining.active) return;
        var core:Dynamic = state != null ? state.owner : null;
        if (core == null || state.mPlayerEnt == null) return;
        var frame = Std.int(time) >> 4;
        if (frame < 0) return;

        // Host (slot 0) captures authoritative dummy bot inputs to mirror onto Guest.
        if (localSlot == 0 && OnlineTraining.isBot(state.mPlayerEnt)) {
            localBotInputs.set(frame, bits);
            var bprune = frame - 128;
            if (bprune >= 0 && localBotInputs.exists(bprune)) localBotInputs.remove(bprune);
            // Re-send if human input for this frame was already sent earlier in the same tick.
            if (frame <= localLatestFrame) sendLocalInputs(localLatestFrame);
            return;
        }

        var localEnt = OnlineTraining.findLocalHuman(core);
        if (state.mPlayerEnt != localEnt) return;

        var prev = localLatestFrame;
        if (prev >= 0 && frame > prev + 1) {
            var held:UInt = localInputs.exists(prev) ? localInputs.get(prev) : 0;
            var heldBot:UInt = localBotInputs.exists(prev) ? localBotInputs.get(prev) : 0;
            for (f in (prev + 1)...frame) {
                localInputs.set(f, held);
                if (localSlot == 0 && !localBotInputs.exists(f)) localBotInputs.set(f, heldBot);
            }
        }
        localInputs.set(frame, bits);
        if (frame > localLatestFrame) localLatestFrame = frame;
        sendLocalInputs(localLatestFrame);
        var prune = localLatestFrame - 128;
        if (prune >= 0 && localInputs.exists(prune)) localInputs.remove(prune);
    }

    public static function pipeReceived(b:ByteArray):Void {
        if (!active || b == null || b.length < 5) return;
        b.position = 0;
        var kind = b.readUnsignedByte();
        var pktRoom = b.readInt();
        if (pktRoom != roomId) return;
        lastRecvAt = now();
        peerLost = false;
        switch (kind) {
            case PKT_READY:
                if (!readyRemote) {
                    readyRemote = true;
                    if (readyLocal) sendReady();
                    Platform.log("p2p: peer ready");
                }
            case PKT_INPUT:
                if (b.bytesAvailable < 6) return;
                var senderSlot = b.readUnsignedByte();
                var _ack = b.readInt();
                var count = b.readUnsignedByte();
                var core = OnlineTraining.core();
                var remoteEnt = OnlineTraining.findRemoteHuman(core);
                var dummyEnt = (localSlot == 1 && senderSlot == 0) ? OnlineTraining.findDummy(core) : null;
                for (_ in 0...count) {
                    if (b.bytesAvailable < 8) break;
                    var f = b.readInt();
                    var bits:UInt = port.runtime.As3.toUInt(b.readUnsignedShort());
                    var botBits:UInt = port.runtime.As3.toUInt(b.readUnsignedShort());
                    if (f < 0) continue;

                    var already = remoteInputs.exists(f);
                    var prevBits:UInt = already ? remoteInputs.get(f) : 0;
                    if (!already || prevBits != bits) {
                        remoteInputs.set(f, bits);
                        if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                            RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), bits);
                        }
                        if (f <= lastSimulatedFrame) {
                            var pred:UInt = predictedInputs.exists(f) ? predictedInputs.get(f) : lastConfirmedBefore(remoteInputs, f);
                            if (pred != bits && f < earliestMispredict) {
                                earliestMispredict = f;
                            }
                            predictedInputs.set(f, bits);
                        }
                    }

                    if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                        var bAlready = remoteBotInputs.exists(f);
                        var prevBot:UInt = bAlready ? remoteBotInputs.get(f) : 0;
                        if (!bAlready || prevBot != botBits) {
                            remoteBotInputs.set(f, botBits);
                            RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), botBits);
                            if (f <= lastSimulatedFrame) {
                                var bPred:UInt = predictedBotInputs.exists(f) ? predictedBotInputs.get(f) : lastConfirmedBefore(remoteBotInputs, f);
                                if (bPred != botBits && f < earliestMispredict) {
                                    earliestMispredict = f;
                                }
                                predictedBotInputs.set(f, botBits);
                            }
                        }
                    }

                    if (f > remoteConfirmedFrame) {
                        if (remoteConfirmedFrame >= 0 && f > remoteConfirmedFrame + 1) {
                            var hold:UInt = remoteInputs.exists(remoteConfirmedFrame) ? remoteInputs.get(remoteConfirmedFrame) : 0;
                            var holdB:UInt = remoteBotInputs.exists(remoteConfirmedFrame) ? remoteBotInputs.get(remoteConfirmedFrame) : 0;
                            for (g in (remoteConfirmedFrame + 1)...f) {
                                if (!remoteInputs.exists(g)) {
                                    remoteInputs.set(g, hold);
                                    if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                                        RemoteInput.feed(remoteEnt.mPlayerInput, cast (g << 4), hold);
                                    }
                                }
                                if (dummyEnt != null && dummyEnt.mPlayerInput != null && !remoteBotInputs.exists(g)) {
                                    remoteBotInputs.set(g, holdB);
                                    RemoteInput.feed(dummyEnt.mPlayerInput, cast (g << 4), holdB);
                                }
                            }
                        }
                        remoteConfirmedFrame = f;
                    }
                }
            case PKT_PING:
                if (b.bytesAvailable < 4) return;
                sendPong(b.readUnsignedInt());
            case PKT_PONG:
                if (b.bytesAvailable < 4) return;
                var sent:Int = cast b.readUnsignedInt();
                var cur:Int = Std.int(now()) & 0x7fffffff;
                var rtt = cur - sent;
                if (rtt >= 0 && rtt < 5000) {
                    ping = ping == 0 ? rtt : Std.int((ping * 3 + rtt) / 4);
                    // Only adjust inputDelay BEFORE simulation starts so mInputDelay never jumps mid-match.
                    if (!ready) {
                        var target = Std.int(Math.ceil(ping / 32.0));
                        if (target < 2) target = 2;
                        if (target > 5) target = 5;
                        inputDelay = target;
                    }
                }
            case PKT_HASH:
                if (b.bytesAvailable < 8) return;
                var hf:Int = cast b.readUnsignedInt();
                var hv:Int = b.readInt();
                remoteHashes.set(hf, hv);
                checkHash(hf);
            case PKT_CMD:
                if (b.bytesAvailable < 17) return;
                var seq = b.readInt();
                var execF = b.readInt();
                var cmdId = b.readUnsignedByte();
                var a1 = b.readInt();
                var a2 = b.readInt();
                sendCmdAck(seq);
                if (!seenRemoteSeq.exists(seq)) {
                    seenRemoteSeq.set(seq, true);
                    inCmdQueue.push({
                        seq: seq,
                        execFrame: execF,
                        cmdId: cmdId,
                        arg1: a1,
                        arg2: a2,
                        sentAt: 0.0,
                        executed: false
                    });
                    if (execF <= lastSimulatedFrame && execF < earliestMispredict) {
                        earliestMispredict = execF;
                    }
                }
            case PKT_CMD_ACK:
                if (b.bytesAvailable < 4) return;
                var ackSeq = b.readInt();
                outCmds = outCmds.filter(c -> c.seq != ackSeq);
        }
    }

    static function lastConfirmedBefore(map:IntMap<UInt>, frame:Int):UInt {
        var f = frame - 1;
        while (f >= 0 && f >= frame - 64) {
            if (map.exists(f)) return map.get(f);
            f--;
        }
        return 0;
    }

    static function computeStateHash(core:Dynamic):Int {
        var h:Int = 0x811c9dc5;
        inline function mix(v:Int):Void {
            h = (h ^ v) * 0x01000193;
        }
        try {
            var list:Dynamic = core.mEntities;
            if (list != null) {
                var len = port.runtime.As3.toInt(list.length);
                mix(len);
                for (i in 0...len) {
                    var e:Dynamic = port.runtime.As3.index(list, i);
                    if (e == null) continue;
                    mix(Std.int(port.runtime.As3.toFloat(e.get_mPhysPosX()) * 10));
                    mix(Std.int(port.runtime.As3.toFloat(e.get_mPhysPosY()) * 10));
                    mix(Std.int(port.runtime.As3.toFloat(e.get_mVelocityX()) * 10));
                    mix(Std.int(port.runtime.As3.toFloat(e.get_mVelocityY()) * 10));
                    mix(port.runtime.As3.toInt(e.mCurrHP));
                    mix(port.runtime.As3.toInt(e.mCurrLives));
                    mix(port.runtime.As3.toInt(e.mStunTimeStamp));
                }
            }
            mix(port.runtime.As3.toInt(ItemData.sItemIdCounter));
        } catch (_:Dynamic) {}
        return h;
    }

    static function describeEntities(core:Dynamic):String {
        var parts:Array<String> = [];
        try {
            var list:Dynamic = core.mEntities;
            if (list != null) {
                var len = port.runtime.As3.toInt(list.length);
                for (i in 0...len) {
                    var e:Dynamic = port.runtime.As3.index(list, i);
                    if (e == null) continue;
                    parts.push("e" + i + "=(" + Std.int(port.runtime.As3.toFloat(e.get_mPhysPosX()))
                        + "," + Std.int(port.runtime.As3.toFloat(e.get_mPhysPosY())) + ")");
                }
            }
        } catch (_:Dynamic) {}
        return parts.join(" ");
    }

    static function checkHash(frame:Int):Void {
        if (!localHashes.exists(frame) || !remoteHashes.exists(frame)) return;
        var lh = localHashes.get(frame);
        var rh = remoteHashes.get(frame);
        localHashes.remove(frame);
        remoteHashes.remove(frame);
        if (lh != rh) {
            desyncCount++;
            Platform.log("p2p: DESYNC at frame " + frame + " local=" + lh + " remote=" + rh
                + " " + describeEntities(OnlineTraining.core()));
            if (onDesync != null) onDesync(frame, lh, rh);
        }
    }

    // Called from GameCore right before TickGamePlay executes rollback + simulation steps.
    public static function beforeSimulation(core:Dynamic):Void {
        if (!isActive() || !OnlineTraining.active || core == null) return;
        var t = now();
        if (t - lastPingAt >= PING_MS) sendPing();

        // Wait until the Match Preview finishes (mbHasReceivedGameTime == true) on BOTH peers
        // before letting simulation frame 1 begin.
        var gameTimeLive = port.runtime.As3.toBool(core.mbHasReceivedGameTime);
        if (!gameTimeLive) {
            return;
        }
        if (!readyLocal) {
            readyLocal = true;
            sendReady();
        }
        core.mInputDelay = port.runtime.As3.toUInt(inputDelay * 16);

        if (!readyRemote) {
            if (t - lastReadyAt >= READY_MS) sendReady();
            core.mServerTimeThisTick = port.runtime.As3.toUInt(0);
            core.mServerTimeLastTick = port.runtime.As3.toUInt(0);
            if (t - lastRecvAt > PEER_TIMEOUT_MS) peerLost = true;
            return;
        }
        if (!ready) {
            ready = true;
            // Seed frame 0..inputDelay with neutral inputs so neither peer stalls on startup.
            for (f in 0...(inputDelay + 1)) {
                if (!localInputs.exists(f)) localInputs.set(f, 0);
                if (localSlot == 0 && !localBotInputs.exists(f)) localBotInputs.set(f, 0);
            }
            if (localLatestFrame < inputDelay) localLatestFrame = inputDelay;
            sendLocalInputs(localLatestFrame);
            Platform.log("p2p: both peers past preview, starting simulation (delay=" + inputDelay + "f, ping=" + ping + "ms)");
        }
        if (t - lastRecvAt > PEER_TIMEOUT_MS) peerLost = true;

        // Retransmit unacked training commands
        for (c in outCmds) {
            if (t - c.sentAt >= CMD_RESEND_MS) sendCmdPacket(c);
        }
        // Periodic retransmit of already-sampled inputs so packet loss heals even when stalled/paused
        if (localLatestFrame >= 0 && t - lastInputSendAt >= RESEND_INPUT_MS) {
            sendLocalInputs(localLatestFrame);
        }

        var paused = port.runtime.As3.toBool(core.mbGameSteppingPaused);
        var curTime:UInt = port.runtime.As3.toUInt(core.mServerTimeThisTick);
        var lastTime:UInt = port.runtime.As3.toUInt(core.mServerTimeLastTick);
        var curFrame = Std.int(curTime) >> 4;
        var lastFrame = Std.int(lastTime) >> 4;

        // Bound prediction lead so rollback window stays tight
        var maxLead = remoteConfirmedFrame < 0 ? MAX_PREDICTION : (remoteConfirmedFrame + MAX_PREDICTION);
        if (!paused && curFrame > maxLead) {
            core.mServerTimeThisTick = lastTime;
            curFrame = lastFrame;
            waitCount++;
        }

        // Fill predicted inputs for remote frames not yet confirmed (human + host-authoritative dummy on Guest)
        var remoteEnt = OnlineTraining.findRemoteHuman(core);
        var dummyEnt = localSlot == 1 ? OnlineTraining.findDummy(core) : null;
        if (curFrame > remoteConfirmedFrame) {
            var holdRemote:UInt = remoteConfirmedFrame >= 0 && remoteInputs.exists(remoteConfirmedFrame)
                ? remoteInputs.get(remoteConfirmedFrame) : 0;
            var holdBot:UInt = remoteConfirmedFrame >= 0 && remoteBotInputs.exists(remoteConfirmedFrame)
                ? remoteBotInputs.get(remoteConfirmedFrame) : 0;
            var startPred = remoteConfirmedFrame < 0 ? 0 : remoteConfirmedFrame + 1;
            for (f in startPred...(curFrame + 1)) {
                if (remoteEnt != null && remoteEnt.mPlayerInput != null && !predictedInputs.exists(f)) {
                    predictedInputs.set(f, holdRemote);
                    RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), holdRemote);
                }
                if (dummyEnt != null && dummyEnt.mPlayerInput != null && !predictedBotInputs.exists(f)) {
                    predictedBotInputs.set(f, holdBot);
                    RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), holdBot);
                }
            }
        }

        // Execute due scheduled training commands deterministically
        if (inCmdQueue.length > 0) {
            var keep:Array<PendingCmd> = [];
            for (c in inCmdQueue) {
                if (!c.executed && c.execFrame <= curFrame) {
                    c.executed = true;
                    if (onCommand != null) onCommand(c.cmdId, c.arg1, c.arg2);
                }
                if (!c.executed) keep.push(c);
            }
            inCmdQueue = keep;
        }

        // Trigger native GameCore rollback on misprediction
        if (earliestMispredict <= lastSimulatedFrame && earliestMispredict >= 0) {
            var depth = lastSimulatedFrame - earliestMispredict;
            rollbackCount++;
            if (depth > deepestRollback) deepestRollback = depth;
            // Re-propagate updated remote hold prediction from remoteConfirmedFrame+1..curFrame
            if (curFrame > remoteConfirmedFrame && remoteConfirmedFrame >= 0) {
                var newHold:UInt = remoteInputs.exists(remoteConfirmedFrame) ? remoteInputs.get(remoteConfirmedFrame) : 0;
                var newHoldB:UInt = remoteBotInputs.exists(remoteConfirmedFrame) ? remoteBotInputs.get(remoteConfirmedFrame) : 0;
                for (f in (remoteConfirmedFrame + 1)...(curFrame + 1)) {
                    if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                        predictedInputs.set(f, newHold);
                        RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), newHold);
                    }
                    if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                        predictedBotInputs.set(f, newHoldB);
                        RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), newHoldB);
                    }
                }
            }
            try core.CheckShouldRollback(port.runtime.As3.toUInt(earliestMispredict << 4), true) catch (_:Dynamic) {}
            earliestMispredict = 0x7fffffff;
        }

        if (curFrame > lastSimulatedFrame) lastSimulatedFrame = curFrame;

        // Periodic desync check on confirmed frames
        if (remoteConfirmedFrame > 0 && curFrame == remoteConfirmedFrame &&
            curFrame >= lastHashedFrame + HASH_INTERVAL) {
            lastHashedFrame = curFrame;
            var h = computeStateHash(core);
            localHashes.set(curFrame, h);
            sendHash(curFrame, h);
            checkHash(curFrame);
        }
    }
}
