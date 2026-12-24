package port.runtime.swf;

import haxe.io.Bytes;

/**
 * Persistent content-addressed SWF spill store.
 * Cold boots pack each SWF's spillable tags into one contiguous block written asynchronously;
 * warm boots reuse cached offsets directly with zero disk writes when SWF content is unchanged.
 */
class SwfSpill {
    public static var bytesSpilled(default, null):Float = 0;
    public static var bytesReused(default, null):Float = 0;
    public static var reads(default, null):Int = 0;
    public static var waitMs(default, null):Float = 0;

    static inline var FLUSH_BYTES = 8 << 20;
    static inline var MAX_PERSISTENT_BYTES = 768 << 20;
    static inline var INDEX_HEADER = "DSPILL1";

    static var out:sys.io.FileOutput = null;
    static var input:sys.io.FileInput = null;
    static var size:Int = 0;
    static var state = 0;
    static var queue:sys.thread.Deque<SpillChunk>;
    static var lost:sys.thread.Deque<SpillChunk>;
    static var held:Map<Int, Bytes> = new Map();
    static var mutex:sys.thread.Mutex;
    static var durable = 0;
    static var path:String;
    static var indexPath:String;
    static var blocks:Map<String, SpillBlockEntry> = new Map();
    static var indexDirty:Bool = false;

    public static function write(body:Bytes, pos:Int, length:Int):Int {
        if (state == 0) open();
        if (state != 1 || size + length < size) return -1;
        var at = size;
        size += length;
        bytesSpilled += length;
        queue.add(new SpillChunk(body, pos, length, at));
        return at;
    }

    /** Enqueue a standalone owned slice so the caller's full SWF body buffer is never pinned in the spill queue. */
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

    /** Write a single contiguous SWF block and register it in the persistent index. */
    public static function writeBlock(key:String, block:Bytes):Int {
        if (block == null || block.length == 0) return -1;
        var at = write(block, 0, block.length);
        if (at >= 0 && key != null && key != "") {
            blocks.set(key, new SpillBlockEntry(at, block.length));
            indexDirty = true;
        }
        return at;
    }

    /** Persist index metadata once background writes reach current size so next launch skips rewriting. */
    public static function flushIndex():Void {
        if (state != 1 || !indexDirty || indexPath == null) return;
        // Wait briefly for pending spill chunks to flush before advertising them in the index.
        if (durableTo() < size) {
            var deadline = Sys.time() + 1.0;
            while (durableTo() < size && Sys.time() < deadline) Sys.sleep(0.001);
        }
        var committedSize = durableTo();
        if (committedSize <= 0) return;
        try {
            var buf = new StringBuf();
            buf.add(INDEX_HEADER);
            buf.add("\t");
            buf.add(committedSize);
            buf.add("\n");
            for (k => e in blocks) {
                if (e.at + e.length <= committedSize) {
                    buf.add(k);
                    buf.add("\t");
                    buf.add(e.at);
                    buf.add("\t");
                    buf.add(e.length);
                    buf.add("\n");
                }
            }
            var tmp = indexPath + ".tmp";
            sys.io.File.saveContent(tmp, buf.toString());
            try sys.FileSystem.rename(tmp, indexPath) catch (_:Dynamic) {
                sys.io.File.saveContent(indexPath, buf.toString());
                try sys.FileSystem.deleteFile(tmp) catch (_:Dynamic) {}
            }
            if (committedSize >= size) indexDirty = false;
        } catch (_:Dynamic) {}
    }

    public static function read(at:Int, length:Int):Bytes {
        if (durableTo() < at + length) {
            var started = Sys.time();
            while (durableTo() < at + length) Sys.sleep(0.0005);
            waitMs += (Sys.time() - started) * 1000;
        }
        var chunk = lost.pop(false);
        while (chunk != null) {
            held.set(chunk.at, chunk.body);
            chunk = lost.pop(false);
        }
        reads++;
        var kept = held.get(at);
        if (kept != null) return kept;
        if (input == null) input = sys.io.File.read(path, true);
        input.seek(at, sys.io.FileSeek.SeekBegin);
        var bytes = Bytes.alloc(length);
        input.readFullBytes(bytes, 0, length);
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
            if (!failed) {
                try {
                    out.writeBytes(chunk.body, chunk.pos, chunk.length);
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

    static function tryLoadPersistent():Bool {
        if (!sys.FileSystem.exists(path) || !sys.FileSystem.exists(indexPath)) return false;
        try {
            var stat = sys.FileSystem.stat(path);
            var diskSize = stat.size;
            if (diskSize <= 0 || diskSize > MAX_PERSISTENT_BYTES) return false;
            var text = sys.io.File.getContent(indexPath);
            var lines = text.split("\n");
            if (lines.length == 0) return false;
            var hdr = lines[0].split("\t");
            if (hdr.length < 2 || hdr[0] != INDEX_HEADER) return false;
            var expectedSize = Std.parseInt(hdr[1]);
            if (expectedSize == null || expectedSize <= 0 || expectedSize > diskSize) return false;
            var loaded = new Map<String, SpillBlockEntry>();
            for (i in 1...lines.length) {
                var line = lines[i];
                if (line.length == 0) continue;
                var parts = line.split("\t");
                if (parts.length < 3) continue;
                var at = Std.parseInt(parts[1]);
                var len = Std.parseInt(parts[2]);
                if (at != null && len != null && at >= 0 && len > 0 && at + len <= expectedSize) {
                    loaded.set(parts[0], new SpillBlockEntry(at, len));
                }
            }
            // Append starting at exact diskSize so offsets remain consistent with OS append pointer.
            out = sys.io.File.append(path, true);
            blocks = loaded;
            size = diskSize;
            durable = diskSize;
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
            // Clean up legacy per-launch swf-shapes-*.bin files from older builds.
            for (name in sys.FileSystem.readDirectory(dir)) {
                if (StringTools.startsWith(name, "swf-shapes-")) {
                    try sys.FileSystem.deleteFile(haxe.io.Path.join([dir, name])) catch (e:Dynamic) {}
                }
            }
            path = haxe.io.Path.join([dir, "swf-spill-v1.bin"]);
            indexPath = haxe.io.Path.join([dir, "swf-spill-v1.idx"]);
            var reuse = Sys.getEnv("BH_PORT_SPILL_PERSIST") != "0" && tryLoadPersistent();
            if (!reuse) {
                blocks = new Map();
                size = 0;
                durable = 0;
                out = sys.io.File.write(path, true);
                try if (sys.FileSystem.exists(indexPath)) sys.FileSystem.deleteFile(indexPath) catch (_:Dynamic) {}
            }
            queue = new sys.thread.Deque();
            lost = new sys.thread.Deque();
            mutex = new sys.thread.Mutex();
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

    public function new(body:Bytes, pos:Int, length:Int, at:Int) {
        this.body = body;
        this.pos = pos;
        this.length = length;
        this.at = at;
    }
}
