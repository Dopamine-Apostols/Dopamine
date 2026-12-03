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

    static inline var REDUNDANCY:Int = 10;
    static inline var MAX_PREDICTION:Int = 8;
    static inline var HASH_INTERVAL:Int = 30;
    static inline var PING_MS:Float = 500.0;
    static inline var READY_MS:Float = 100.0;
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
    static var readyRemote:Bool = false;
    static var lastRecvAt:Float = 0.0;
    static var lastPingAt:Float = 0.0;
    static var lastReadyAt:Float = 0.0;

    static var localInputs:IntMap<UInt> = new IntMap();
    static var remoteInputs:IntMap<UInt> = new IntMap();
    static var predictedInputs:IntMap<UInt> = new IntMap();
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
        inputDelay = (pipe != null && pipe.name == "local link") ? 1 : 2;
        rollbackCount = 0;
        deepestRollback = 0;
        waitCount = 0;
        desyncCount = 0;
        peerLost = false;
        ready = false;
        readyRemote = false;
        lastRecvAt = now();
        lastPingAt = 0.0;
        lastReadyAt = 0.0;
        localInputs = new IntMap();
        remoteInputs = new IntMap();
        predictedInputs = new IntMap();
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
        sendReady();
        Platform.log("p2p: session started room=" + room + " slot=" + slot + " via " + pathName);
    }

    public static function stop():Void {
        if (!active && pipe == null) return;
        active = false;
        ready = false;
        readyRemote = false;
        OnlineTraining.active = false;
        outCmds = [];
        inCmdQueue = [];
        Platform.log("p2p: session stopped (rollbacks=" + rollbackCount + ", deepest=" + deepestRollback + ", waits=" + waitCount + ", desyncs=" + desyncCount + ")");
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
            b.writeInt(f);
            b.writeShort(cast (bits & 0xffff));
        }
        sendPacket(b);
    }

    static function onLocalInputSampled(state:Dynamic, time:UInt, bits:UInt):Void {
        if (!isActive() || !OnlineTraining.active) return;
        var core:Dynamic = state != null ? state.owner : null;
        if (core == null || state.mPlayerEnt != core.mClientEnt) return;
        var frame = Std.int(time) >> 4;
        var prev = localLatestFrame;
        if (prev >= 0 && frame > prev + 1) {
            var held:UInt = localInputs.exists(prev) ? localInputs.get(prev) : 0;
            for (f in (prev + 1)...frame) {
                localInputs.set(f, held);
            }
        }
        localInputs.set(frame, bits);
        if (frame > localLatestFrame) localLatestFrame = frame;
        sendLocalInputs(localLatestFrame);
        // Prune old input history beyond 128 frames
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
                    sendReady();
                    Platform.log("p2p: peer ready");
                }
            case PKT_INPUT:
                if (b.bytesAvailable < 6) return;
                var _slot = b.readUnsignedByte();
                var _ack = b.readInt();
                var count = b.readUnsignedByte();
                var core = OnlineTraining.core();
                var remoteEnt = OnlineTraining.findRemoteHuman(core);
                for (_ in 0...count) {
                    if (b.bytesAvailable < 6) break;
                    var f = b.readInt();
                    var bits:UInt = port.runtime.As3.toUInt(b.readUnsignedShort());
                    if (f < 0) continue;
                    var already = remoteInputs.exists(f);
                    var prevBits:UInt = already ? remoteInputs.get(f) : 0;
                    if (!already || prevBits != bits) {
                        remoteInputs.set(f, bits);
                        if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                            RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), bits);
                        }
                        if (f <= lastSimulatedFrame) {
                            var pred:UInt = predictedInputs.exists(f) ? predictedInputs.get(f) : lastConfirmedBefore(f);
                            if (pred != bits && f < earliestMispredict) {
                                earliestMispredict = f;
                            }
                        }
                    }
                    if (f > remoteConfirmedFrame) {
                        // Fill any contiguous gap with the previous confirmed bits
                        if (remoteConfirmedFrame >= 0 && f > remoteConfirmedFrame + 1) {
                            var hold:UInt = remoteInputs.exists(remoteConfirmedFrame) ? remoteInputs.get(remoteConfirmedFrame) : 0;
                            for (g in (remoteConfirmedFrame + 1)...f) {
                                if (!remoteInputs.exists(g)) {
                                    remoteInputs.set(g, hold);
                                    if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                                        RemoteInput.feed(remoteEnt.mPlayerInput, cast (g << 4), hold);
                                    }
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
                    var target = Std.int(Math.ceil(ping / 32.0));
                    if (target < 1) target = 1;
                    if (target > 6) target = 6;
                    inputDelay = target;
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

    static function lastConfirmedBefore(frame:Int):UInt {
        var f = frame - 1;
        while (f >= 0 && f >= frame - 64) {
            if (remoteInputs.exists(f)) return remoteInputs.get(f);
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

    static function checkHash(frame:Int):Void {
        if (!localHashes.exists(frame) || !remoteHashes.exists(frame)) return;
        var lh = localHashes.get(frame);
        var rh = remoteHashes.get(frame);
        localHashes.remove(frame);
        remoteHashes.remove(frame);
        if (lh != rh) {
            desyncCount++;
            Platform.log("p2p: DESYNC at frame " + frame + " local=" + lh + " remote=" + rh);
            if (onDesync != null) onDesync(frame, lh, rh);
        }
    }

    // Called from GameCore right before TickGamePlay executes rollback + simulation steps.
    public static function beforeSimulation(core:Dynamic):Void {
        if (!isActive() || !OnlineTraining.active || core == null) return;
        var t = now();
        if (!readyRemote) {
            if (t - lastReadyAt >= READY_MS) sendReady();
            // Hold clock at 0 until both peers finish loading the map.
            core.mServerTimeThisTick = port.runtime.As3.toUInt(0);
            core.mServerTimeLastTick = port.runtime.As3.toUInt(0);
            if (t - lastRecvAt > PEER_TIMEOUT_MS) peerLost = true;
            return;
        }
        if (!ready) {
            ready = true;
            Platform.log("p2p: both peers synced, starting simulation");
        }
        if (t - lastPingAt >= PING_MS) sendPing();
        if (t - lastRecvAt > PEER_TIMEOUT_MS) peerLost = true;

        // Retransmit unacked training commands
        for (c in outCmds) {
            if (t - c.sentAt >= CMD_RESEND_MS) sendCmdPacket(c);
        }

        // Apply adaptive input delay to local sampling
        core.mInputDelay = port.runtime.As3.toUInt(inputDelay * 16);

        var paused = port.runtime.As3.toBool(core.mbGameSteppingPaused);
        var curTime:UInt = port.runtime.As3.toUInt(core.mServerTimeThisTick);
        var lastTime:UInt = port.runtime.As3.toUInt(core.mServerTimeLastTick);
        var curFrame = Std.int(curTime) >> 4;
        var lastFrame = Std.int(lastTime) >> 4;

        // Re-send latest local input heartbeat even when idle so peer advances remoteConfirmedFrame
        var sampleFrame = curFrame + inputDelay;
        if (sampleFrame > localLatestFrame) {
            var holdLocal:UInt = localLatestFrame >= 0 && localInputs.exists(localLatestFrame)
                ? localInputs.get(localLatestFrame) : 0;
            for (f in (localLatestFrame + 1)...(sampleFrame + 1)) {
                localInputs.set(f, holdLocal);
            }
            localLatestFrame = sampleFrame;
            sendLocalInputs(localLatestFrame);
        }

        // Bound prediction lead so rollback window stays tight
        if (!paused && remoteConfirmedFrame >= 0 && curFrame > remoteConfirmedFrame + MAX_PREDICTION) {
            core.mServerTimeThisTick = lastTime;
            curFrame = lastFrame;
            waitCount++;
        }

        // Record predicted inputs for remote frames not yet confirmed
        var remoteEnt = OnlineTraining.findRemoteHuman(core);
        if (remoteEnt != null && remoteEnt.mPlayerInput != null && curFrame > remoteConfirmedFrame) {
            var holdRemote:UInt = remoteConfirmedFrame >= 0 && remoteInputs.exists(remoteConfirmedFrame)
                ? remoteInputs.get(remoteConfirmedFrame) : 0;
            for (f in (remoteConfirmedFrame + 1)...(curFrame + 1)) {
                if (!predictedInputs.exists(f)) {
                    predictedInputs.set(f, holdRemote);
                    RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), holdRemote);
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
