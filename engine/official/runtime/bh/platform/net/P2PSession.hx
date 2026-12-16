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
    senderSlot:Int,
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

    static inline var CMD_PAUSE_ID:Int = 1;
    static inline var CMD_STEP_FWD_ID:Int = 2;
    static inline var CMD_STEP_BACK_ID:Int = 3;

    static inline var REDUNDANCY:Int = 12;
    static inline var MAX_FRAMES_PER_PKT:Int = 64;
    static inline var MAX_CHUNKS_PER_SEND:Int = 2;
    static inline var MAX_LOCAL_HISTORY:Int = 1800;
    static inline var KEEP_CONFIRMED_HISTORY:Int = 256;
    static inline var MAX_PREDICTION:Int = 8;
    static inline var HASH_INTERVAL:Int = 30;
    static inline var PING_MS:Float = 400.0;
    static inline var PRE_READY_PING_MS:Float = 100.0;
    static inline var READY_MS:Float = 80.0;
    static inline var RESEND_INPUT_MS:Float = 50.0;
    static inline var CMD_RESEND_MS:Float = 80.0;
    static inline var PEER_TIMEOUT_MS:Float = 12000.0;

    public static var pipe:Null<Pipe> = null;
    public static var pathName:String = "";
    public static var ping:Int = 0;
    public static var inputDelay:Int = 0;
    public static var rollbackCount:Int = 0;
    public static var deepestRollback:Int = 0;
    public static var waitCount:Int = 0;
    public static var desyncCount:Int = 0;
    public static var peerLost:Bool = false;
    public static var ready:Bool = false;

    public static var onCommand:Null<(Int, Int, Int)->Void> = null;
    public static var onSimCommand:Null<(Int, Int, Int, Int, Int, Int, Bool)->Void> = null;
    public static var onBeforeRollback:Null<(Dynamic, Int)->Void> = null;
    public static var onDesync:Null<(Int, Int, Int)->Void> = null;

    static var startStamp:Float = haxe.Timer.stamp();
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
    static var pendingHashes:IntMap<Int> = new IntMap();
    static var remoteHashes:IntMap<Int> = new IntMap();

    static var lastLocalHumanBits:UInt = 0;
    static var lastLocalBotBits:UInt = 0;
    static var localLatestFrame:Int = -1;
    static var remoteConfirmedFrame:Int = -1;
    static var peerAckFrame:Int = -1;
    static var prunedLocalUpTo:Int = -1;
    static var prunedRemoteUpTo:Int = -1;
    static var lastSimulatedFrame:Int = -1;
    static var nextHashFrame:Int = HASH_INTERVAL;
    static var earliestMispredict:Int = 0x7fffffff;

    static var nextCmdSeq:Int = 1;
    static var expectedRemoteSeq:Int = 1;
    static var outCmds:Array<PendingCmd> = [];
    static var inCmdQueue:Array<PendingCmd> = [];
    static var simCmdLog:Array<PendingCmd> = [];
    static var remoteCmdReorder:IntMap<PendingCmd> = new IntMap();
    static var pendingPauseFrame:Int = -1;
    static var pausedAtFrame:Int = -1;

    // Relative monotonic milliseconds (avoids 32-bit Int overflow of epoch ms on HashLink).
    static function now():Float {
        return (haxe.Timer.stamp() - startStamp) * 1000.0;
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
        // Start at 0-frame local delay for instant feel; raised to 1f/2f before frame 1 only if ping > 60/120ms.
        inputDelay = 0;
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
        pendingHashes = new IntMap();
        remoteHashes = new IntMap();
        lastLocalHumanBits = 0;
        lastLocalBotBits = 0;
        localLatestFrame = -1;
        remoteConfirmedFrame = -1;
        peerAckFrame = -1;
        prunedLocalUpTo = -1;
        prunedRemoteUpTo = -1;
        lastSimulatedFrame = -1;
        nextHashFrame = HASH_INTERVAL;
        earliestMispredict = 0x7fffffff;
        nextCmdSeq = 1;
        expectedRemoteSeq = 1;
        outCmds = [];
        inCmdQueue = [];
        simCmdLog = [];
        remoteCmdReorder = new IntMap();
        pendingPauseFrame = -1;
        pausedAtFrame = -1;
        sendPing();
        Platform.log("p2p: session started room=" + room + " slot=" + slot + " via " + pathName);
    }

    public static function stop():Void {
        if (!active && pipe == null) return;
        active = false;
        ready = false;
        readyLocal = false;
        readyRemote = false;
        OnlineTraining.active = false;
        localHashes = new IntMap();
        pendingHashes = new IntMap();
        remoteHashes = new IntMap();
        outCmds = [];
        inCmdQueue = [];
        simCmdLog = [];
        remoteCmdReorder = new IntMap();
        pendingPauseFrame = -1;
        pausedAtFrame = -1;
        Platform.log("p2p: session stopped (rollbacks=" + rollbackCount + ", deepest=" + deepestRollback
            + ", waits=" + waitCount + ", desyncs=" + desyncCount + ", ping=" + ping + "ms, delay=" + inputDelay + "f)");
    }

    public static function isActive():Bool {
        return active && pipe != null;
    }

    public static function currentFrame(core:Dynamic):Int {
        if (core == null) return 0;
        return Std.int(port.runtime.As3.toUInt(core.mServerTimeThisTick)) >> 4;
    }

    public static function isControlCommand(cmdId:Int):Bool {
        return cmdId == CMD_PAUSE_ID || cmdId == CMD_STEP_FWD_ID || cmdId == CMD_STEP_BACK_ID;
    }

    public static function hasPendingPause():Bool {
        return pendingPauseFrame >= 0;
    }

    static function insertSimCmd(cmd:PendingCmd):Void {
        var idx = simCmdLog.length;
        while (idx > 0) {
            var prev = simCmdLog[idx - 1];
            if (prev.execFrame < cmd.execFrame) break;
            if (prev.execFrame == cmd.execFrame) {
                if (prev.senderSlot < cmd.senderSlot) break;
                if (prev.senderSlot == cmd.senderSlot && prev.seq <= cmd.seq) break;
            }
            idx--;
        }
        simCmdLog.insert(idx, cmd);
    }

    static function enqueueCommand(cmd:PendingCmd):Void {
        if (isControlCommand(cmd.cmdId)) {
            inCmdQueue.push(cmd);
            if (cmd.cmdId == CMD_PAUSE_ID && cmd.arg1 != 0) {
                if (pendingPauseFrame < 0 || cmd.execFrame < pendingPauseFrame) {
                    pendingPauseFrame = cmd.execFrame;
                }
            }
            return;
        }
        insertSimCmd(cmd);
        if (cmd.execFrame <= lastSimulatedFrame) {
            // GameCore saves snapshots when (frame % 5 == 1). If execFrame itself is a
            // snapshot frame, roll back to execFrame - 1 so snapFrame < execFrame and
            // onSimStep re-executes the command before GameCore re-saves that snapshot.
            var rbFrame = (cmd.execFrame > 1 && (cmd.execFrame % 5) == 1) ? (cmd.execFrame - 1) : cmd.execFrame;
            if (rbFrame < 1) rbFrame = 1;
            if (rbFrame < earliestMispredict) {
                earliestMispredict = rbFrame;
            }
        }
    }

    public static function scheduleCommand(core:Dynamic, cmdId:Int, arg1:Int, arg2:Int, delayFrames:Int = -1):Void {
        if (!isActive()) return;
        var base = currentFrame(core);
        var isPaused = (core != null && port.runtime.As3.toBool(core.mbGameSteppingPaused)) || TrainingSync.paused;
        var execFrame:Int;
        if (isControlCommand(cmdId)) {
            if (cmdId == CMD_PAUSE_ID && arg1 != 0) {
                var lead = delayFrames >= 0 ? delayFrames : (inputDelay + 3);
                if (lead < 2) lead = 2;
                execFrame = base + lead;
            } else if (cmdId == CMD_PAUSE_ID && arg1 == 0) {
                execFrame = base;
                if (pendingPauseFrame > execFrame) execFrame = pendingPauseFrame;
            } else {
                execFrame = base;
            }
        } else if (isPaused) {
            // While paused at frame P, schedule gameplay mutations for P + 1 so both peers
            // apply them inside onSimStep at the exact same tick (P + 1) * 16 with clean snapshots.
            execFrame = base + 1;
        } else if (pendingPauseFrame > 0) {
            execFrame = pendingPauseFrame + 1;
        } else {
            var lead = delayFrames >= 0 ? delayFrames : (inputDelay + 3);
            if (lead < 2) lead = 2;
            execFrame = base + lead;
        }
        if (execFrame < 1) execFrame = 1;
        var cmd:PendingCmd = {
            seq: nextCmdSeq++,
            senderSlot: localSlot,
            execFrame: execFrame,
            cmdId: cmdId,
            arg1: arg1,
            arg2: arg2,
            sentAt: 0.0,
            executed: false
        };
        outCmds.push(cmd);
        enqueueCommand(cmd);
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

    static function pruneLocalHistory():Void {
        var safe = peerAckFrame - REDUNDANCY;
        var hardMin = localLatestFrame - MAX_LOCAL_HISTORY;
        var target = safe > hardMin ? safe : hardMin;
        if (target > localLatestFrame - 128) target = localLatestFrame - 128;
        if (target > prunedLocalUpTo) {
            for (f in (prunedLocalUpTo + 1)...(target + 1)) {
                localInputs.remove(f);
                localBotInputs.remove(f);
            }
            prunedLocalUpTo = target;
        }
    }

    static function pruneRemoteHistory():Void {
        var target = remoteConfirmedFrame - KEEP_CONFIRMED_HISTORY;
        if (target > prunedRemoteUpTo) {
            for (f in (prunedRemoteUpTo + 1)...(target + 1)) {
                remoteInputs.remove(f);
                remoteBotInputs.remove(f);
                predictedInputs.remove(f);
                predictedBotInputs.remove(f);
            }
            prunedRemoteUpTo = target;
        }
    }

    static function sendLocalInputs(upToFrame:Int):Void {
        if (upToFrame < 0) return;
        var start = upToFrame - REDUNDANCY + 1;
        var unacked = peerAckFrame + 1;
        if (unacked < start) start = unacked;
        var oldest = prunedLocalUpTo + 1;
        if (start < oldest) start = oldest;
        if (start < 0) start = 0;
        if (start > upToFrame) return;

        var cursor = start;
        var chunks = 0;
        while (cursor <= upToFrame && chunks < MAX_CHUNKS_PER_SEND) {
            var end = cursor + MAX_FRAMES_PER_PKT - 1;
            if (end > upToFrame) end = upToFrame;
            var count = end - cursor + 1;
            var b = new ByteArray();
            b.writeByte(PKT_INPUT);
            b.writeInt(roomId);
            b.writeByte(localSlot);
            b.writeInt(remoteConfirmedFrame);
            b.writeByte(count);
            for (f in cursor...(end + 1)) {
                var bits:UInt = localInputs.exists(f) ? localInputs.get(f) : lastLocalHumanBits;
                var botBits:UInt = localBotInputs.exists(f) ? localBotInputs.get(f) : lastLocalBotBits;
                b.writeInt(f);
                b.writeShort(cast (bits & 0xffff));
                b.writeShort(cast (botBits & 0xffff));
            }
            sendPacket(b);
            cursor = end + 1;
            chunks++;
        }
        lastInputSendAt = now();
    }

    // Records each local entity's bits during GameCore's entity sampling loop WITHOUT sending yet;
    // onInputsFlushed() sends ONE atomic packet after BOTH Host and Dummy are sampled for the tick.
    static function onLocalInputSampled(state:Dynamic, time:UInt, bits:UInt):Void {
        if (!isActive() || !OnlineTraining.active) return;
        var core:Dynamic = state != null ? state.owner : null;
        if (core == null || state.mPlayerEnt == null) return;
        var frame = Std.int(time) >> 4;
        if (frame < 0) return;

        if (localSlot == 0 && OnlineTraining.isBot(state.mPlayerEnt)) {
            localBotInputs.set(frame, bits);
            lastLocalBotBits = bits;
            return;
        }

        var localEnt = OnlineTraining.findLocalHuman(core);
        if (state.mPlayerEnt == localEnt) {
            localInputs.set(frame, bits);
            lastLocalHumanBits = bits;
        }
    }

    public static function onInputsFlushed(time:UInt):Void {
        if (!isActive() || !OnlineTraining.active || !ready) return;
        var frame = Std.int(time) >> 4;
        if (frame < 0) return;

        var prev = localLatestFrame;
        var prevH:UInt = (prev >= 0 && localInputs.exists(prev)) ? localInputs.get(prev) : lastLocalHumanBits;
        var prevB:UInt = (prev >= 0 && localBotInputs.exists(prev)) ? localBotInputs.get(prev) : lastLocalBotBits;
        if (prev >= 0 && frame > prev + 1) {
            for (f in (prev + 1)...frame) {
                if (!localInputs.exists(f)) localInputs.set(f, prevH);
                if (localSlot == 0 && !localBotInputs.exists(f)) localBotInputs.set(f, prevB);
            }
        }
        if (!localInputs.exists(frame)) localInputs.set(frame, prevH);
        if (localSlot == 0 && !localBotInputs.exists(frame)) localBotInputs.set(frame, prevB);

        if (frame > localLatestFrame) localLatestFrame = frame;
        sendLocalInputs(localLatestFrame);
        pruneLocalHistory();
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
                var ack = b.readInt();
                if (ack > peerAckFrame) peerAckFrame = ack;
                var count = b.readUnsignedByte();
                var core = OnlineTraining.core();
                var remoteEnt = OnlineTraining.findRemoteHuman(core);
                var isHostSender = (localSlot == 1 && senderSlot == 0);
                var dummyEnt = isHostSender ? OnlineTraining.findDummy(core) : null;
                for (_ in 0...count) {
                    if (b.bytesAvailable < 8) break;
                    var f = b.readInt();
                    var bits:UInt = port.runtime.As3.toUInt(b.readUnsignedShort());
                    var botBits:UInt = port.runtime.As3.toUInt(b.readUnsignedShort());
                    if (f < 0 || f <= prunedRemoteUpTo) continue;

                    var already = remoteInputs.exists(f);
                    var prevBits:UInt = already ? remoteInputs.get(f) : 0;
                    if (!already || prevBits != bits) {
                        remoteInputs.set(f, bits);
                        if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                            RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), bits);
                        }
                        if (f <= lastSimulatedFrame) {
                            var pred:UInt = predictedInputs.exists(f) ? predictedInputs.get(f)
                                : (already ? prevBits : lastConfirmedBefore(remoteInputs, f));
                            if (pred != bits && f < earliestMispredict) {
                                earliestMispredict = f;
                            }
                            predictedInputs.set(f, bits);
                        }
                    }

                    if (isHostSender) {
                        var bAlready = remoteBotInputs.exists(f);
                        var prevBot:UInt = bAlready ? remoteBotInputs.get(f) : 0;
                        if (!bAlready || prevBot != botBits) {
                            remoteBotInputs.set(f, botBits);
                            if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                                RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), botBits);
                            }
                            if (f <= lastSimulatedFrame) {
                                var bPred:UInt = predictedBotInputs.exists(f) ? predictedBotInputs.get(f)
                                    : (bAlready ? prevBot : lastConfirmedBefore(remoteBotInputs, f));
                                if (bPred != botBits && f < earliestMispredict) {
                                    earliestMispredict = f;
                                }
                                predictedBotInputs.set(f, botBits);
                            }
                        }
                    }
                }
                // Advance remoteConfirmedFrame strictly contiguously; never fabricate or skip missing frames.
                while (remoteInputs.exists(remoteConfirmedFrame + 1)
                    && (!isHostSender || remoteBotInputs.exists(remoteConfirmedFrame + 1))) {
                    remoteConfirmedFrame++;
                }
                pruneRemoteHistory();
            case PKT_PING:
                if (b.bytesAvailable < 4) return;
                sendPong(b.readUnsignedInt());
            case PKT_PONG:
                if (b.bytesAvailable < 4) return;
                var sent:Int = cast b.readUnsignedInt();
                var cur:Int = Std.int(now()) & 0x7fffffff;
                var rtt = cur - sent;
                if (rtt >= 0 && rtt < 5000) {
                    if (!ready) {
                        // Ignore preview asset-load hitches by keeping the lowest RTT before frame 1.
                        ping = (ping == 0 || rtt < ping) ? rtt : ping;
                        inputDelay = ping >= 120 ? 2 : (ping >= 60 ? 1 : 0);
                    } else {
                        ping = ping == 0 ? rtt : Std.int((ping * 3 + rtt) / 4);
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
                if (seq < expectedRemoteSeq) return;
                if (!remoteCmdReorder.exists(seq)) {
                    remoteCmdReorder.set(seq, {
                        seq: seq,
                        senderSlot: 1 - localSlot,
                        execFrame: execF,
                        cmdId: cmdId,
                        arg1: a1,
                        arg2: a2,
                        sentAt: 0.0,
                        executed: false
                    });
                }
                while (remoteCmdReorder.exists(expectedRemoteSeq)) {
                    var nextCmd = remoteCmdReorder.get(expectedRemoteSeq);
                    remoteCmdReorder.remove(expectedRemoteSeq);
                    expectedRemoteSeq++;
                    enqueueCommand(nextCmd);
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
                    mix(Std.int(OnlineTraining.entityHP(e) * 10));
                    mix(OnlineTraining.entityStunState(e));
                    // Mask out peer-local Entity.LOCAL (Host and Guest intentionally own different slots)
                    mix(port.runtime.As3.toInt(OnlineTraining.flags(e) & ~Entity.LOCAL));
                    // Entity.mCurrLives in 11.02+ stores (var_1362 ^ aerialJumps) with un-synced local RNG,
                    // so only include mCurrLives on legacy/test entities that expose unmasked mCurrHP.
                    if (OnlineTraining.hasField(e, "mCurrHP")) {
                        mix(port.runtime.As3.toInt(e.mCurrLives));
                    }
                    var cs:Dynamic = OnlineTraining.combatState(e);
                    if (cs != null && cs.mEquippedItem != null) {
                        mix(1);
                        mix(port.runtime.As3.toInt(cs.mEquippedItem.mOwnerEntityID));
                    } else {
                        mix(0);
                    }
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
                    var itemName = "-";
                    try {
                        var cs:Dynamic = OnlineTraining.combatState(e);
                        if (cs != null && cs.mEquippedItem != null && cs.mEquippedItem.mItemType != null) {
                            itemName = port.runtime.As3.coerceString(cs.mEquippedItem.mItemType.mItemName);
                        }
                    } catch (_:Dynamic) {}
                    var heroId = 0;
                    try {
                        var hdList:Dynamic = OnlineTraining.heroDataList(e);
                        if (hdList != null) {
                            var hd:Dynamic = port.runtime.As3.index(hdList, 0);
                            if (hd != null) heroId = port.runtime.As3.toInt(hd.var_12111) & 0xFFFF;
                        }
                    } catch (_:Dynamic) {}
                    parts.push("e" + i + "=(" + Std.int(port.runtime.As3.toFloat(e.get_mPhysPosX()))
                        + "," + Std.int(port.runtime.As3.toFloat(e.get_mPhysPosY()))
                        + ",dmg=" + Std.int(OnlineTraining.entityHP(e))
                        + ",h=" + heroId + ",it=" + itemName + ")");
                }
            }
            parts.push("ic=" + port.runtime.As3.toInt(ItemData.sItemIdCounter));
        } catch (_:Dynamic) {}
        return parts.join(" ");
    }

    static function clearHashesAfter(frame:Int):Void {
        var dropLocal:Array<Int> = [];
        for (k in localHashes.keys()) if (k > frame) dropLocal.push(k);
        for (k in dropLocal) localHashes.remove(k);
        var dropPending:Array<Int> = [];
        for (k in pendingHashes.keys()) if (k > frame) dropPending.push(k);
        for (k in dropPending) pendingHashes.remove(k);
        var dropRemote:Array<Int> = [];
        for (k in remoteHashes.keys()) if (k > frame) dropRemote.push(k);
        for (k in dropRemote) remoteHashes.remove(k);
        // Skip one hash interval past frame so any pre-pause in-flight PKT_HASH cannot collide.
        nextHashFrame = (Std.int(frame / HASH_INTERVAL) + 2) * HASH_INTERVAL;
    }

    static function trimInputHistory(playerInput:Dynamic, maxTime:UInt):Void {
        if (playerInput == null) return;
        var history:Array<Dynamic> = playerInput.mConfirmedInputs;
        if (history == null) return;
        while (history.length > 0 && port.runtime.As3.toUInt(history[history.length - 1].mInputTime) > maxTime) {
            history.pop();
        }
        var lastBits:UInt = history.length > 0 ? port.runtime.As3.toUInt(history[history.length - 1].mInputData) : 0;
        playerInput.var_14156 = lastBits;
    }

    static function trimIntMapAfter(map:IntMap<UInt>, maxFrame:Int):Void {
        var drop:Array<Int> = [];
        for (k in map.keys()) if (k > maxFrame) drop.push(k);
        for (k in drop) map.remove(k);
    }

    static function trimRemoteAfterPause(core:Dynamic, maxFrame:Int):Void {
        var maxTime:UInt = port.runtime.As3.toUInt(maxFrame << 4);
        trimIntMapAfter(remoteInputs, maxFrame);
        trimIntMapAfter(remoteBotInputs, maxFrame);
        trimIntMapAfter(predictedInputs, maxFrame);
        trimIntMapAfter(predictedBotInputs, maxFrame);
        var remoteEnt = OnlineTraining.findRemoteHuman(core);
        if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
            trimInputHistory(remoteEnt.mPlayerInput, maxTime);
        }
        if (localSlot == 1) {
            var dummyEnt = OnlineTraining.findDummy(core);
            if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                trimInputHistory(dummyEnt.mPlayerInput, maxTime);
            }
        }
        if (remoteConfirmedFrame > maxFrame) remoteConfirmedFrame = maxFrame;
        if (peerAckFrame > maxFrame) peerAckFrame = maxFrame;
    }

    // Rewinds a peer that simulated past pauseFrame back to pauseFrame so BOTH peers
    // sit frozen at the exact same simulation frame (pauseFrame * 16) while paused.
    static function rewindToPauseFrame(core:Dynamic, pauseFrame:Int):Void {
        var pauseTime:UInt = port.runtime.As3.toUInt(pauseFrame << 4);
        core.mServerTimeThisTick = pauseTime;
        core.mServerTimeLastTick = pauseTime;

        var maxLocalFrame = pauseFrame + inputDelay;
        var maxLocalTime:UInt = port.runtime.As3.toUInt(maxLocalFrame << 4);
        trimIntMapAfter(localInputs, maxLocalFrame);
        trimIntMapAfter(localBotInputs, maxLocalFrame);
        trimRemoteAfterPause(core, maxLocalFrame);

        var localEnt = OnlineTraining.findLocalHuman(core);
        if (localEnt != null && localEnt.mPlayerInput != null) {
            trimInputHistory(localEnt.mPlayerInput, maxLocalTime);
        }
        if (localSlot == 0) {
            var dummyEnt = OnlineTraining.findDummy(core);
            if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                trimInputHistory(dummyEnt.mPlayerInput, maxLocalTime);
            }
        }
        if (localLatestFrame > maxLocalFrame) localLatestFrame = maxLocalFrame;
        if (localLatestFrame >= 0) {
            if (localInputs.exists(localLatestFrame)) lastLocalHumanBits = localInputs.get(localLatestFrame);
            if (localSlot == 0 && localBotInputs.exists(localLatestFrame)) lastLocalBotBits = localBotInputs.get(localLatestFrame);
        }
        lastSimulatedFrame = pauseFrame;
        if (pauseFrame < earliestMispredict) {
            earliestMispredict = pauseFrame;
        }
    }

    // Called from GameCore's per-frame simulation loop right before snapshots and entity ticks
    // for simTime (which is always stepFrame * 16). Runs every deterministic simulation command
    // scheduled for stepFrame in canonical (senderSlot, seq) order on both normal and rollback steps,
    // and computes the confirmed periodic state hash at exact simulation boundaries.
    public static function onSimStep(core:Dynamic, simTime:UInt):Void {
        if (!OnlineTraining.active) return;
        var stepFrame = Std.int(simTime) >> 4;
        var isRollback = port.runtime.As3.toBool(core.mbDoRollback);
        var snapFrame = isRollback ? ((Std.int(port.runtime.As3.toUInt(core.mServerTimeRollback)) >> 4) + 1) : -1;

        if (simCmdLog.length > 0) {
            var savedTick = core.mServerTimeThisTick;
            core.mServerTimeThisTick = simTime;
            for (cmd in simCmdLog) {
                if (cmd.execFrame > stepFrame) break;
                if (cmd.execFrame == stepFrame) {
                    if (isRollback && stepFrame <= snapFrame) continue;
                    var isReplay = cmd.executed;
                    cmd.executed = true;
                    if (onSimCommand != null) {
                        onSimCommand(cmd.execFrame, cmd.senderSlot, cmd.seq, cmd.cmdId, cmd.arg1, cmd.arg2, isReplay);
                    }
                }
            }
            core.mServerTimeThisTick = savedTick;

            if (!isRollback) {
                var curF = currentFrame(core);
                if (curF > 120 && simCmdLog.length > 0 && simCmdLog[0].execFrame < curF - 120) {
                    var cutoff = curF - 120;
                    simCmdLog = simCmdLog.filter(c -> c.execFrame >= cutoff || !c.executed);
                }
            }
        }

        // Record deterministic state hashes at every HASH_INTERVAL simulation frame (overwritten on
        // rollbacks across that boundary), and flush them only once remote inputs through that
        // frame are confirmed with no rollback pending.
        if (ready && stepFrame >= nextHashFrame && (stepFrame % HASH_INTERVAL) == 0) {
            pendingHashes.set(stepFrame, computeStateHash(core));
            if (!isRollback && remoteConfirmedFrame >= stepFrame && earliestMispredict > stepFrame) {
                flushPendingHashes(core, stepFrame);
            }
        }
    }

    static function flushPendingHashes(core:Dynamic, maxConfirmed:Int):Void {
        if (!ready || port.runtime.As3.toBool(core.mbDoRollback)) return;
        var readyFrames:Array<Int> = [];
        for (k in pendingHashes.keys()) {
            if (k <= maxConfirmed && earliestMispredict > k && k >= nextHashFrame) {
                readyFrames.push(k);
            }
        }
        if (readyFrames.length == 0) return;
        readyFrames.sort(function(a:Int, b:Int):Int return a - b);
        for (k in readyFrames) {
            var h = pendingHashes.get(k);
            pendingHashes.remove(k);
            localHashes.set(k, h);
            sendHash(k, h);
            checkHash(k);
            if (k + HASH_INTERVAL > nextHashFrame) {
                nextHashFrame = k + HASH_INTERVAL;
            }
        }
        var oldCutoff = readyFrames[readyFrames.length - 1] - 300;
        if (oldCutoff > 0) {
            var staleL:Array<Int> = [];
            for (k in localHashes.keys()) if (k < oldCutoff) staleL.push(k);
            for (k in staleL) localHashes.remove(k);
            var staleP:Array<Int> = [];
            for (k in pendingHashes.keys()) if (k < oldCutoff) staleP.push(k);
            for (k in staleP) pendingHashes.remove(k);
            var staleR:Array<Int> = [];
            for (k in remoteHashes.keys()) if (k < oldCutoff) staleR.push(k);
            for (k in staleR) remoteHashes.remove(k);
        }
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
        var pingInterval = ready ? PING_MS : PRE_READY_PING_MS;
        if (t - lastPingAt >= pingInterval) sendPing();

        // Wait until the Match Preview finishes (mbHasReceivedGameTime == true) on BOTH peers
        // before letting simulation frame 1 begin.
        if (!port.runtime.As3.toBool(core.mbHasReceivedGameTime)) {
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
            for (f in 0...(inputDelay + 1)) {
                if (!localInputs.exists(f)) localInputs.set(f, 0);
                if (localSlot == 0 && !localBotInputs.exists(f)) localBotInputs.set(f, 0);
            }
            if (localLatestFrame < inputDelay) localLatestFrame = inputDelay;
            sendLocalInputs(localLatestFrame);
            Platform.log("p2p: both peers past preview, starting simulation (delay=" + inputDelay + "f, ping=" + ping + "ms)");
        }
        if (t - lastRecvAt > PEER_TIMEOUT_MS) peerLost = true;

        for (c in outCmds) {
            if (t - c.sentAt >= CMD_RESEND_MS) sendCmdPacket(c);
        }
        if (localLatestFrame >= 0 && t - lastInputSendAt >= RESEND_INPUT_MS) {
            sendLocalInputs(localLatestFrame);
        }

        var paused = port.runtime.As3.toBool(core.mbGameSteppingPaused);
        var curTime:UInt = port.runtime.As3.toUInt(core.mServerTimeThisTick);
        var lastTime:UInt = port.runtime.As3.toUInt(core.mServerTimeLastTick);
        var curFrame = Std.int(curTime) >> 4;
        var lastFrame = Std.int(lastTime) >> 4;

        // Smooth 1ms clock nudge when drifting > 2 frames ahead of peer (prevents stall hitches),
        // plus hard cap at MAX_PREDICTION frames (even before frame 0 is confirmed).
        if (!paused) {
            var confirmedFloor = remoteConfirmedFrame < 0 ? 0 : remoteConfirmedFrame;
            if (curFrame > confirmedFloor + MAX_PREDICTION) {
                core.mServerTimeThisTick = lastTime;
                curFrame = lastFrame;
                waitCount++;
                if (localLatestFrame >= 0 && t - lastInputSendAt >= 16.0) {
                    sendLocalInputs(localLatestFrame);
                }
            } else if (remoteConfirmedFrame >= 0) {
                var halfRttFrames = ping > 0 ? Std.int((ping + 15) / 32) : 1;
                var targetLead = halfRttFrames - inputDelay + 1;
                if (targetLead < 1) targetLead = 1;
                if (curFrame > remoteConfirmedFrame + targetLead) {
                    core.var_888 = -1;
                }
            }
        }

        // During intro/spawn-in (mGameStartTime == 0), GameCore skips input sampling so
        // Hooks.inputsFlushed does not fire; send neutral (0) frames so peers don't stall at MAX_PREDICTION.
        if (!paused && port.runtime.As3.toUInt(core.mGameStartTime) == 0) {
            var target = curFrame + inputDelay;
            if (target > localLatestFrame) {
                for (f in (localLatestFrame + 1)...(target + 1)) {
                    if (!localInputs.exists(f)) localInputs.set(f, 0);
                    if (localSlot == 0 && !localBotInputs.exists(f)) localBotInputs.set(f, 0);
                }
                localLatestFrame = target;
                sendLocalInputs(localLatestFrame);
            }
        }

        var remoteEnt = OnlineTraining.findRemoteHuman(core);
        var dummyEnt = localSlot == 1 ? OnlineTraining.findDummy(core) : null;
        if (curFrame > remoteConfirmedFrame) {
            var holdRemote:UInt = remoteConfirmedFrame >= 0 && remoteInputs.exists(remoteConfirmedFrame)
                ? remoteInputs.get(remoteConfirmedFrame) : 0;
            var holdBot:UInt = remoteConfirmedFrame >= 0 && remoteBotInputs.exists(remoteConfirmedFrame)
                ? remoteBotInputs.get(remoteConfirmedFrame) : 0;
            var startPred = remoteConfirmedFrame < 0 ? 0 : remoteConfirmedFrame + 1;
            for (f in startPred...(curFrame + 1)) {
                if (remoteInputs.exists(f)) {
                    holdRemote = remoteInputs.get(f);
                    predictedInputs.set(f, holdRemote);
                } else if (predictedInputs.exists(f)) {
                    holdRemote = predictedInputs.get(f);
                } else if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                    predictedInputs.set(f, holdRemote);
                    RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), holdRemote);
                }
                if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                    if (remoteBotInputs.exists(f)) {
                        holdBot = remoteBotInputs.get(f);
                        predictedBotInputs.set(f, holdBot);
                    } else if (predictedBotInputs.exists(f)) {
                        holdBot = predictedBotInputs.get(f);
                    } else {
                        predictedBotInputs.set(f, holdBot);
                        RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), holdBot);
                    }
                }
            }
        }

        if (inCmdQueue.length > 0) {
            var keep:Array<PendingCmd> = [];
            var blocked = false;
            for (c in inCmdQueue) {
                if (blocked || c.executed) {
                    if (!c.executed) keep.push(c);
                    continue;
                }
                if (c.cmdId == CMD_PAUSE_ID && c.arg1 != 0) {
                    if (curFrame >= c.execFrame || paused) {
                        c.executed = true;
                        var pFrame = c.execFrame;
                        if (paused && pausedAtFrame > 0 && pFrame > pausedAtFrame) pFrame = pausedAtFrame;
                        if (onCommand != null) onCommand(c.cmdId, c.arg1, c.arg2);
                        paused = true;
                        pausedAtFrame = pFrame;
                        pendingPauseFrame = -1;
                        clearHashesAfter(pFrame);
                        if ((lastFrame >= pFrame && curFrame > pFrame) || lastSimulatedFrame > pFrame) {
                            rewindToPauseFrame(core, pFrame);
                            curTime = port.runtime.As3.toUInt(pFrame << 4);
                            lastTime = curTime;
                            curFrame = pFrame;
                            lastFrame = pFrame;
                        } else if (curFrame > pFrame) {
                            trimRemoteAfterPause(core, pFrame + inputDelay);
                            curTime = port.runtime.As3.toUInt(pFrame << 4);
                            core.mServerTimeThisTick = curTime;
                            curFrame = pFrame;
                        } else {
                            trimRemoteAfterPause(core, pFrame + inputDelay);
                            curTime = port.runtime.As3.toUInt(pFrame << 4);
                            core.mServerTimeThisTick = curTime;
                            if (lastFrame == pFrame) {
                                lastTime = curTime;
                                core.mServerTimeLastTick = curTime;
                            }
                        }
                    } else {
                        blocked = true;
                        keep.push(c);
                    }
                } else if (c.cmdId == CMD_PAUSE_ID && c.arg1 == 0) {
                    if (paused || curFrame >= c.execFrame) {
                        c.executed = true;
                        if (onCommand != null) onCommand(c.cmdId, c.arg1, c.arg2);
                        paused = false;
                        pausedAtFrame = -1;
                        pendingPauseFrame = -1;
                    } else {
                        blocked = true;
                        keep.push(c);
                    }
                } else {
                    if (paused || curFrame >= c.execFrame) {
                        c.executed = true;
                        if (onCommand != null) onCommand(c.cmdId, c.arg1, c.arg2);
                    } else {
                        blocked = true;
                        keep.push(c);
                    }
                }
            }
            inCmdQueue = keep;
        }

        if (earliestMispredict <= lastSimulatedFrame && earliestMispredict >= 0) {
            if (earliestMispredict < 1) earliestMispredict = 1;
            var depth = lastSimulatedFrame - earliestMispredict;
            rollbackCount++;
            if (depth > deepestRollback) deepestRollback = depth;
            if (curFrame > remoteConfirmedFrame) {
                var newHold:UInt = remoteConfirmedFrame >= 0 && remoteInputs.exists(remoteConfirmedFrame)
                    ? remoteInputs.get(remoteConfirmedFrame) : 0;
                var newHoldB:UInt = remoteConfirmedFrame >= 0 && remoteBotInputs.exists(remoteConfirmedFrame)
                    ? remoteBotInputs.get(remoteConfirmedFrame) : 0;
                var startRef = remoteConfirmedFrame < 0 ? 0 : remoteConfirmedFrame + 1;
                for (f in startRef...(curFrame + 1)) {
                    if (remoteInputs.exists(f)) {
                        newHold = remoteInputs.get(f);
                        predictedInputs.set(f, newHold);
                    } else if (remoteEnt != null && remoteEnt.mPlayerInput != null) {
                        predictedInputs.set(f, newHold);
                        RemoteInput.feed(remoteEnt.mPlayerInput, cast (f << 4), newHold);
                    }
                    if (dummyEnt != null && dummyEnt.mPlayerInput != null) {
                        if (remoteBotInputs.exists(f)) {
                            newHoldB = remoteBotInputs.get(f);
                            predictedBotInputs.set(f, newHoldB);
                        } else {
                            predictedBotInputs.set(f, newHoldB);
                            RemoteInput.feed(dummyEnt.mPlayerInput, cast (f << 4), newHoldB);
                        }
                    }
                }
            }
            try core.CheckShouldRollback(port.runtime.As3.toUInt(earliestMispredict << 4), true) catch (_:Dynamic) {}
            earliestMispredict = 0x7fffffff;
        }

        // Notify TrainingSync before GameCore restores any rollback snapshot (covers P2P rollbacks,
        // pause rewinds, and F5 step-back rollbacks alike) so non-snapshotted state like HeroType
        // can be reverted to its pre-command value prior to SavedEntityState.ReadState.
        if (port.runtime.As3.toBool(core.mbDoRollback)) {
            var snapFrame = (Std.int(port.runtime.As3.toUInt(core.mServerTimeRollback)) >> 4) + 1;
            if (onBeforeRollback != null) onBeforeRollback(core, snapFrame);
        } else {
            flushPendingHashes(core, remoteConfirmedFrame);
        }

        if (curFrame > lastSimulatedFrame) lastSimulatedFrame = curFrame;
    }
}
