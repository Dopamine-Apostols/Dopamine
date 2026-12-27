package port.runtime.swf;

import haxe.io.Bytes;

/**
 * Persistent content-addressed SWF spill & metadata cache (v2).
 * Cold boots pack each SWF's spillable tags into one contiguous block written asynchronously
 * and record compact post-spill metadata + kept body bytes in swf-meta-v2.bin.
 * Warm boots hash compressed SWF bytes via native 128-bit hash and reconstruct SwfLibrary
 * directly from swf-meta-v2.bin with ZERO zlib inflate, ZERO body copy, and ZERO re-indexing.
 */
class SwfSpill {
    public static var bytesSpilled(default, null):Float = 0;
    public static var bytesReused(default, null):Float = 0;
    public static var metaHits(default, null):Int = 0;
    public static var reads(default, null):Int = 0;
    public static var waitMs(default, null):Float = 0;
    public static var readMs(default, null):Float = 0;

    static inline var FLUSH_BYTES = 8 << 20;
    static inline var MAX_PERSISTENT_BYTES = 1024 << 20;
    static inline var MAX_META_BYTES = 256 << 20;
    static inline var INDEX_HEADER = "DSPILL4";

    static var out:sys.io.FileOutput = null;
    static var input:sys.io.FileInput = null;
    static var sharedInput:sys.io.FileInput = null;
    static var metaOut:sys.io.FileOutput = null;
    static var metaInput:sys.io.FileInput = null;
    static var size:Int = 0;
    static var sharedSize:Int = 0;
    static var metaSize:Int = 0;
    static var state = 0;
    static var persistable = false;
    static var instanceTag:String = "";
    static var lockPath:String = null;
    static var queue:sys.thread.Deque<SpillChunk>;
    static var lost:sys.thread.Deque<SpillChunk>;
    static var heldChunks:Array<SpillChunk> = [];
    static var mutex:sys.thread.Mutex;
    static var durable = 0;
    static var workerDone:Bool = false;
    static var path:String;
    static var sharedPath:String;
    static var metaPath:String;
    static var indexPath:String;
    static var blocks:Map<String, SpillBlockEntry> = new Map();
    static var metas:Map<String, SpillBlockEntry> = new Map();
    static var indexDirty:Bool = false;

    /** Fast full-content 128-bit key over compressed SWF bytes (computed BEFORE inflating). */
    public static function keyForSource(bytes:Bytes, length:Int):String {
        if (bytes == null || length <= 0) return "";
        var n = length < bytes.length ? length : bytes.length;
        #if dopamine_official
        return port.runtime.DopaminePerf.hash128(bytes, n) + "_" + n;
        #else
        var h1:Int = 0x811c9dc5;
        var h2:Int = 0x9e3779b9;
        var i = 0;
        while (i + 4 <= n) {
            var v = bytes.getInt32(i);
            h1 = (h1 ^ v) * 16777619;
            h2 = ((h2 << 5) - h2) ^ v;
            i += 4;
        }
        while (i < n) {
            var b = bytes.get(i++);
            h1 = (h1 ^ b) * 16777619;
            h2 = ((h2 << 5) - h2) ^ b;
        }
        return StringTools.hex(h1, 8) + StringTools.hex(h2, 8) + "_" + n;
        #end
    }

    public static function hasMeta(key:String):Bool {
        if (state == 0) open();
        if (state != 1 || key == null || key == "") return false;
        var e = metas.get(key);
        return e != null && e.at >= 0 && e.length > 0 && e.at + e.length <= metaSize;
    }

    public static function readMeta(key:String):Null<Bytes> {
        if (state == 0) open();
        if (state != 1 || key == null || key == "") return null;
        var e = metas.get(key);
        if (e == null || e.at < 0 || e.length <= 0 || e.at + e.length > metaSize) return null;
        try {
            if (metaInput == null) metaInput = sys.io.File.read(metaPath, true);
            metaInput.seek(e.at, sys.io.FileSeek.SeekBegin);
            var buf = Bytes.alloc(e.length);
            metaInput.readFullBytes(buf, 0, e.length);
            metaHits++;
            return buf;
        } catch (_:Dynamic) {
            return null;
        }
    }

    public static function writeMeta(key:String, data:Bytes):Void {
        if (state == 0) open();
        if (state != 1 || !persistable || metaOut == null || key == null || key == "" || data == null || data.length <= 0) return;
        if (metas.exists(key)) return;
        if (metaSize + data.length > MAX_META_BYTES || metaSize + data.length < metaSize) return;
        try {
            var at = metaSize;
            metaOut.writeFullBytes(data, 0, data.length);
            metaOut.flush();
            metaSize += data.length;
            metas.set(key, new SpillBlockEntry(at, data.length));
            indexDirty = true;
        } catch (_:Dynamic) {}
    }

    public static function write(body:Bytes, pos:Int, length:Int):Int {
        if (state == 0) open();
        if (state != 1 || size + length < size) return -1;
        var at = size;
        size += length;
        bytesSpilled += length;
        queue.add(new SpillChunk(body, pos, length, at));
        return at;
    }

    public static function writeOwned(slice:Bytes):Int {
        if (slice == null || slice.length == 0) return -1;
        return write(slice, 0, slice.length);
    }

    /** Return existing persistent offset for a content-addressed SWF block, or -1 on cache miss. */
    public static function lookupBlock(key:String, length:Int):Int {
        if (state == 0) open();
        if (state != 1 || key == null || key == "" || length <= 0) return -1;
        var entry = blocks.get(key);
        if (entry != null && entry.length == length && entry.at >= 0 && entry.at + length <= size) {
            bytesReused += length;
            return entry.at;
        }
        return -1;
    }

    /** Write a single contiguous SWF/ANM block slice [0..length) and register it in the persistent index. */
    public static function writeBlockSlice(key:String, block:Bytes, length:Int):Int {
        if (block == null || length <= 0 || length > block.length) return -1;
        var at = write(block, 0, length);
        if (at >= 0 && key != null && key != "" && persistable) {
            blocks.set(key, new SpillBlockEntry(at, length));
            indexDirty = true;
        }
        return at;
    }

    /** Write a single contiguous SWF block and register it in the persistent index. */
    public static function writeBlock(key:String, block:Bytes):Int {
        if (block == null || block.length == 0) return -1;
        return writeBlockSlice(key, block, block.length);
    }

    /** Persist index metadata once background writes reach current size so next launch skips inflating & rewriting. */
    public static function flushIndex():Void {
        if (state != 1 || !persistable || indexPath == null) return;
        touchLock();
        if (!indexDirty) return;
        if (durableTo() < size) {
            var deadline = Sys.time() + 1.5;
            while (durableTo() < size && Sys.time() < deadline) Sys.sleep(0.001);
        }
        var committedSize = durableTo();
        if (committedSize <= 0) return;
        try {
            var buf = new StringBuf();
            buf.add(INDEX_HEADER);
            buf.add("\t");
            buf.add(committedSize);
            buf.add("\t");
            buf.add(metaSize);
            buf.add("\n");
            for (k => e in blocks) {
                if (e.at + e.length <= committedSize) {
                    buf.add("B\t");
                    buf.add(k);
                    buf.add("\t");
                    buf.add(e.at);
                    buf.add("\t");
                    buf.add(e.length);
                    buf.add("\n");
                }
            }
            for (k => e in metas) {
                var blk = blocks.get(k);
                // Only advertise metadata if its corresponding spill block (if any) is also durable on disk.
                if (e.at + e.length <= metaSize && (blk == null || blk.at + blk.length <= committedSize)) {
                    buf.add("M\t");
                    buf.add(k);
                    buf.add("\t");
                    buf.add(e.at);
                    buf.add("\t");
                    buf.add(e.length);
                    buf.add("\n");
                }
            }
            var tmp = indexPath + ".tmp." + instanceTag;
            sys.io.File.saveContent(tmp, buf.toString());
            try sys.FileSystem.rename(tmp, indexPath) catch (_:Dynamic) {
                sys.io.File.saveContent(indexPath, buf.toString());
                try sys.FileSystem.deleteFile(tmp) catch (_:Dynamic) {}
            }
            if (committedSize >= size) {
                indexDirty = false;
            }
        } catch (_:Dynamic) {}
    }

    /** Final flush and cleanup at process exit: releases the write lock and removes instance-private spill files. */
    public static function shutdown():Void {
        if (state != 1) return;
        flushIndex();
        state = -1;
        if (queue != null) {
            queue.add(new SpillChunk(null, 0, -1, 0));
            var deadline = Sys.time() + 1.0;
            while (Sys.time() < deadline) {
                mutex.acquire();
                var done = workerDone;
                mutex.release();
                if (done) break;
                Sys.sleep(0.001);
            }
        }
        if (input != null) { try input.close() catch (_:Dynamic) {} input = null; }
        if (sharedInput != null) { try sharedInput.close() catch (_:Dynamic) {} sharedInput = null; }
        if (metaInput != null) { try metaInput.close() catch (_:Dynamic) {} metaInput = null; }
        if (metaOut != null) {
            try metaOut.flush() catch (_:Dynamic) {}
            try metaOut.close() catch (_:Dynamic) {}
            metaOut = null;
        }
        if (persistable) {
            persistable = false;
            releaseLock();
        } else if (path != null && path.indexOf("swf-spill-inst-") >= 0) {
            try sys.FileSystem.deleteFile(path) catch (_:Dynamic) {}
        }
    }

    public static function read(at:Int, length:Int):Bytes {
        if (durableTo() < at + length) {
            var started = Sys.time();
            while (durableTo() < at + length) Sys.sleep(0.0005);
            waitMs += (Sys.time() - started) * 1000;
        }
        var chunk = lost.pop(false);
        while (chunk != null) {
            heldChunks.push(chunk);
            chunk = lost.pop(false);
        }
        reads++;
        if (heldChunks.length > 0) {
            for (c in heldChunks) {
                if (at >= c.at && at + length <= c.at + c.length) {
                    return at == c.at && length == c.length ? c.body : c.body.sub(at - c.at, length);
                }
            }
        }
        var readStart = Sys.time();
        if (!persistable && sharedPath != null && at + length <= sharedSize) {
            if (sharedInput == null) sharedInput = sys.io.File.read(sharedPath, true);
            sharedInput.seek(at, sys.io.FileSeek.SeekBegin);
            var bytes = Bytes.alloc(length);
            sharedInput.readFullBytes(bytes, 0, length);
            readMs += (Sys.time() - readStart) * 1000;
            return bytes;
        }
        if (input == null) input = sys.io.File.read(path, true);
        var filePos = (!persistable && sharedPath != null) ? (at - sharedSize) : at;
        input.seek(filePos, sys.io.FileSeek.SeekBegin);
        var bytes = Bytes.alloc(length);
        input.readFullBytes(bytes, 0, length);
        readMs += (Sys.time() - readStart) * 1000;
        return bytes;
    }

    static function durableTo():Int {
        mutex.acquire();
        var to = durable;
        mutex.release();
        return to;
    }

    static function work():Void {
        var failed = false, unflushed = 0, end = durable;
        while (true) {
            var chunk = queue.pop(false);
            if (chunk == null) {
                if (unflushed > 0 && !failed) failed = !flushed();
                unflushed = 0;
                publish(end);
                chunk = queue.pop(true);
            }
            if (chunk.length < 0) {
                if (unflushed > 0 && !failed) failed = !flushed();
                unflushed = 0;
                publish(end);
                if (out != null) {
                    try out.close() catch (_:Dynamic) {}
                    out = null;
                }
                mutex.acquire();
                workerDone = true;
                mutex.release();
                return;
            }
            if (!failed) {
                try {
                    out.writeFullBytes(chunk.body, chunk.pos, chunk.length);
                } catch (e:Dynamic) {
                    failed = true;
                }
            }
            if (failed) lost.add(new SpillChunk(chunk.body.sub(chunk.pos, chunk.length), 0, chunk.length, chunk.at));
            end = chunk.at + chunk.length;
            unflushed += chunk.length;
            if (unflushed >= FLUSH_BYTES) {
                if (!failed) failed = !flushed();
                unflushed = 0;
                publish(end);
            }
        }
    }

    static function flushed():Bool {
        return try {
            out.flush();
            true;
        } catch (e:Dynamic) false;
    }

    static function publish(end:Int):Void {
        mutex.acquire();
        if (end > durable) durable = end;
        mutex.release();
    }

    static function tryAcquireLock(dir:String):Bool {
        lockPath = haxe.io.Path.join([dir, "swf-spill-v4.lock"]);
        try {
            if (sys.FileSystem.exists(lockPath)) {
                var st = sys.FileSystem.stat(lockPath);
                var ageSec = Date.now().getTime() / 1000.0 - st.mtime.getTime() / 1000.0;
                // Another instance holds the write lock; fall back to read-only shared + isolated writes.
                if (ageSec >= -5.0 && ageSec < 1800.0) return false;
            }
            sys.io.File.saveContent(lockPath, instanceTag);
            return true;
        } catch (_:Dynamic) {
            return false;
        }
    }

    static function touchLock():Void {
        if (lockPath == null || !persistable) return;
        try sys.io.File.saveContent(lockPath, instanceTag) catch (_:Dynamic) {}
    }

    static function releaseLock():Void {
        if (lockPath == null) return;
        try {
            if (sys.FileSystem.exists(lockPath) && sys.io.File.getContent(lockPath) == instanceTag) {
                sys.FileSystem.deleteFile(lockPath);
            }
        } catch (_:Dynamic) {}
    }

    static function tryLoadPersistent(readOnly:Bool):Bool {
        if (!sys.FileSystem.exists(sharedPath) || !sys.FileSystem.exists(metaPath) || !sys.FileSystem.exists(indexPath)) return false;
        try {
            var stat = sys.FileSystem.stat(sharedPath);
            var diskSize = stat.size;
            var mStat = sys.FileSystem.stat(metaPath);
            var diskMetaSize = mStat.size;
            if (diskSize <= 0 || diskSize > MAX_PERSISTENT_BYTES || diskMetaSize < 0 || diskMetaSize > MAX_META_BYTES) return false;
            var text = sys.io.File.getContent(indexPath);
            var lines = text.split("\n");
            if (lines.length == 0) return false;
            var hdr = lines[0].split("\t");
            if (hdr.length < 3 || hdr[0] != INDEX_HEADER) return false;
            var expectedSize = Std.parseInt(hdr[1]);
            var expectedMeta = Std.parseInt(hdr[2]);
            if (expectedSize == null || expectedSize <= 0 || expectedSize > diskSize) return false;
            if (expectedMeta == null || expectedMeta < 0 || expectedMeta > diskMetaSize) return false;
            var loadedBlocks = new Map<String, SpillBlockEntry>();
            var loadedMetas = new Map<String, SpillBlockEntry>();
            for (i in 1...lines.length) {
                var line = lines[i];
                if (line.length == 0) continue;
                var parts = line.split("\t");
                if (parts.length < 4) continue;
                var kind = parts[0];
                var at = Std.parseInt(parts[2]);
                var len = Std.parseInt(parts[3]);
                if (at == null || len == null || at < 0 || len <= 0) continue;
                if (kind == "B" && at + len <= expectedSize) {
                    loadedBlocks.set(parts[1], new SpillBlockEntry(at, len));
                } else if (kind == "M" && at + len <= expectedMeta) {
                    loadedMetas.set(parts[1], new SpillBlockEntry(at, len));
                }
            }
            if (!readOnly) {
                out = sys.io.File.append(sharedPath, true);
                metaOut = sys.io.File.append(metaPath, true);
            }
            blocks = loadedBlocks;
            metas = loadedMetas;
            sharedSize = diskSize;
            size = diskSize;
            durable = diskSize;
            metaSize = diskMetaSize;
            return true;
        } catch (_:Dynamic) {
            return false;
        }
    }

    static function open():Void {
        state = -1;
        if (Sys.getEnv("BH_PORT_SPILL") == "0") return;
        try {
            var dir = Sys.getEnv("BH_PORT_CACHE_DIR");
            if (dir == null || dir == "") dir = haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), "BhPort", "Cache"]);
            sys.FileSystem.createDirectory(dir);
            instanceTag = Std.string(Std.int(Sys.time() % 1000000000)) + "_" + Std.string(Std.random(1000000));
            // Clean up legacy per-launch swf-shapes-* / v1 / v2 / v3 spill files and only stale (>24h) instance-private files.
            var nowSec = Date.now().getTime() / 1000.0;
            for (name in sys.FileSystem.readDirectory(dir)) {
                if (StringTools.startsWith(name, "swf-shapes-")
                    || StringTools.startsWith(name, "swf-spill-v1.")
                    || StringTools.startsWith(name, "swf-spill-v2.")
                    || StringTools.startsWith(name, "swf-meta-v2.")
                    || StringTools.startsWith(name, "swf-spill-v3.")
                    || StringTools.startsWith(name, "swf-meta-v3.")) {
                    try sys.FileSystem.deleteFile(haxe.io.Path.join([dir, name])) catch (_:Dynamic) {}
                } else if (StringTools.startsWith(name, "swf-spill-inst-")) {
                    var fp = haxe.io.Path.join([dir, name]);
                    try {
                        var st = sys.FileSystem.stat(fp);
                        if (nowSec - st.mtime.getTime() / 1000.0 > 86400.0) sys.FileSystem.deleteFile(fp);
                    } catch (_:Dynamic) {}
                }
            }
            sharedPath = haxe.io.Path.join([dir, "swf-spill-v4.bin"]);
            metaPath = haxe.io.Path.join([dir, "swf-meta-v4.bin"]);
            indexPath = haxe.io.Path.join([dir, "swf-spill-v4.idx"]);
            var allowPersist = Sys.getEnv("BH_PORT_SPILL_PERSIST") != "0";
            persistable = allowPersist && tryAcquireLock(dir);
            var reuse = allowPersist && tryLoadPersistent(!persistable);
            if (persistable) {
                path = sharedPath;
                if (!reuse) {
                    blocks = new Map();
                    metas = new Map();
                    sharedSize = 0;
                    size = 0;
                    durable = 0;
                    metaSize = 0;
                    out = sys.io.File.write(sharedPath, true);
                    metaOut = sys.io.File.write(metaPath, true);
                    try if (sys.FileSystem.exists(indexPath)) sys.FileSystem.deleteFile(indexPath) catch (_:Dynamic) {}
                }
            } else {
                // Multi-instance or non-persistent fallback: isolate writes to an instance-private file.
                path = haxe.io.Path.join([dir, "swf-spill-inst-" + instanceTag + ".bin"]);
                out = sys.io.File.write(path, true);
                if (!reuse) {
                    blocks = new Map();
                    metas = new Map();
                    sharedPath = null;
                    sharedSize = 0;
                    size = 0;
                    durable = 0;
                    metaSize = 0;
                }
            }
            queue = new sys.thread.Deque();
            lost = new sys.thread.Deque();
            mutex = new sys.thread.Mutex();
            workerDone = false;
            sys.thread.Thread.create(work);
            state = 1;
        } catch (e:Dynamic) {
            out = null;
        }
    }
}

private class SpillBlockEntry {
    public var at:Int;
    public var length:Int;

    public function new(at:Int, length:Int) {
        this.at = at;
        this.length = length;
    }
}

class SpillChunk {
    public var body(default, null):Bytes;
    public var pos(default, null):Int;
    public var length(default, null):Int;
    public var at(default, null):Int;

    public function new(body, pos, length, at) {
        this.body = body;
        this.pos = pos;
        this.length = length;
        this.at = at;
    }
}
