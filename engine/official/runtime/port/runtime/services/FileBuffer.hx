package port.runtime.services;

import haxe.io.Bytes;
import haxe.io.BytesBuffer;

class FileBuffer extends DataBuffer {
    public static inline var READ = "read";
    public static inline var WRITE = "write";
    public static inline var APPEND = "append";
    public static inline var UPDATE = "update";
    static inline var STREAM_FLUSH_BYTES = 4096;

    var path:String;
    var mode:String;
    var dirty:Bool = false;
    var open:Bool = true;
    var writeOnly:Bool;
    #if sys
    var out:Null<sys.io.FileOutput> = null;
    var streamOffset:Int = 0;
    #end

    public function new(path:String, mode:String) {
        super(0);
        this.path = path;
        this.mode = mode;
        writeOnly = mode == WRITE || mode == APPEND;
        switch (mode) {
            case READ:
                load(true);
            case WRITE:
                #if sys
                openStream(false);
                #end
                data = Bytes.alloc(256);
                dirty = true;
            case APPEND:
                #if sys
                openStream(true);
                data = Bytes.alloc(256);
                #else
                load(false);
                pos = len;
                #end
                if (!Files.exists(path)) dirty = true;
            case UPDATE:
                load(false);
                if (!Files.exists(path)) dirty = true;
            default:
                throw new ServiceError(2008, "Parameter mode must be one of the accepted values.");
        }
    }

    #if sys
    function openStream(append:Bool):Void {
        try {
            var parent = Paths.parent(path);
            if (parent != null && !Files.exists(parent)) Files.createDirectory(parent);
            if (append && Files.exists(path) && !Files.isDirectory(path)) {
                streamOffset = Std.int(Files.size(path));
                out = sys.io.File.append(path, true);
            } else {
                streamOffset = 0;
                out = sys.io.File.write(path, true);
            }
        } catch (e:ServiceError) {
            throw e;
        } catch (e:Dynamic) {
            throw new ServiceError(2038, "File I/O Error.");
        }
    }

    function dropStreamToBuffer():Void {
        if (out == null) return;
        var savedPos = streamOffset + pos;
        flushStream();
        try out.close() catch (_:Dynamic) {}
        out = null;
        streamOffset = 0;
        pos = 0;
        len = 0;
        load(false);
        pos = savedPos;
    }

    function flushStream():Void {
        if (out == null) return;
        if (len > 0) {
            try {
                out.writeFullBytes(data, 0, len);
                out.flush();
            } catch (e:Dynamic) {
                throw new ServiceError(2038, "File I/O Error.");
            }
            streamOffset += len;
            len = 0;
            pos = 0;
        }
        dirty = false;
    }

    override function get_position():Int {
        return out != null ? streamOffset + pos : pos;
    }

    override function set_position(v:Int):Int {
        var clamped = v < 0 ? 0 : v;
        if (out != null) {
            if (clamped == streamOffset + pos) return clamped;
            if (mode == APPEND) return streamOffset + pos;
            dropStreamToBuffer();
        }
        pos = clamped;
        return pos;
    }

    override function get_length():Int {
        return out != null ? streamOffset + len : len;
    }
    #end

    function load(mustExist:Bool):Void {
        if (Files.exists(path) && !Files.isDirectory(path)) {
            var bytes = try Files.readBytes(path) catch (e:ServiceError) throw e catch (e:Dynamic) throw new ServiceError(2038, "File I/O Error.");
            if (mode == READ) {
                // Zero-copy in READ mode: room() forbids writes.
                data = bytes;
                len = bytes.length;
            } else {
                data = Bytes.alloc(bytes.length > 256 ? bytes.length : 256);
                data.blit(0, bytes, 0, bytes.length);
                len = bytes.length;
            }
        } else if (mustExist) {
            throw new ServiceError(3003, "File or directory does not exist: " + path);
        } else {
            data = Bytes.alloc(256);
        }
    }

    override function need(n:Int):Void {
        checkOpen();
        if (writeOnly) throw new ServiceError(2002, "The stream is not open for reading.");
        super.need(n);
    }

    function checkOpen():Void {
        if (!open) throw new ServiceError(2029, "The stream is closed.");
    }

    override function room(n:Int):Void {
        checkOpen();
        if (mode == READ) throw new ServiceError(2002, "The stream is not open for writing.");
        if (mode == APPEND) pos = len;
        super.room(n);
    }

    override function wrote(n:Int):Void {
        super.wrote(n);
        dirty = true;
        #if sys
        if (out != null && len >= STREAM_FLUSH_BYTES) {
            flushStream();
        }
        #end
    }

    public function truncate():Void {
        checkOpen();
        #if sys
        if (out != null) {
            var cur = streamOffset + pos;
            dropStreamToBuffer();
            pos = cur;
        }
        #end
        if (pos < len) {
            len = pos;
            dirty = true;
        }
    }

    public function flush():Void {
        #if sys
        if (out != null) {
            flushStream();
            return;
        }
        #end
        if (dirty && mode != READ) {
            try Files.writeBytes(path, data.sub(0, len)) catch (e:ServiceError) throw e catch (e:Dynamic) throw new ServiceError(2038, "File I/O Error.");
            dirty = false;
        }
    }

    override public function contents():Bytes {
        #if sys
        if (out != null) dropStreamToBuffer();
        #end
        return super.contents();
    }

    override public function clear():Void {
        #if sys
        if (out != null) {
            try out.close() catch (_:Dynamic) {}
            out = null;
            streamOffset = 0;
            openStream(false);
        }
        #end
        super.clear();
        dirty = true;
    }

    public function close():Void {
        if (!open) return;
        var flushErr:Dynamic = null;
        try flush() catch (e:Dynamic) flushErr = e;
        #if sys
        if (out != null) {
            try out.close() catch (_:Dynamic) {}
            out = null;
        }
        #end
        open = false;
        if (flushErr != null) throw flushErr;
    }
}
