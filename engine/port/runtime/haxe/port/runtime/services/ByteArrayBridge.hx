package port.runtime.services;

import flash.utils.ByteArray;

class ByteArrayBridge {
    public static function readInto(source:DataBuffer, bytes:ByteArray, offset:Int, length:Int):Void {
        if (length == 0) length = source.bytesAvailable;
        if (length > source.bytesAvailable) throw new ServiceError(2030, "End of file was encountered.");
        var keep = bytes.position;
        #if ((openfl || heaps) && !flash)
        if (length > 0) {
            var needed = offset + length;
            var curLen:Int = cast bytes.length;
            if (needed > curLen) bytes.length = needed;
            var dst:haxe.io.Bytes = bytes;
            source.readIntoBytes(dst, offset, length);
        }
        #else
        bytes.position = offset;
        for (i in 0...length) bytes.writeByte(source.readUnsignedByte());
        #end
        bytes.position = keep;
    }

    public static function writeFrom(target:DataBuffer, bytes:ByteArray, offset:Int, length:Int):Void {
        var chunk = slice(bytes, offset, length);
        if (chunk.length > 0) target.writeBytes(chunk, 0, chunk.length);
    }

    public static function slice(bytes:ByteArray, offset:Int, length:Int):haxe.io.Bytes {
        var total:Int = cast bytes.length;
        if (length == 0) length = total - offset;
        if (offset < 0 || length < 0 || offset + length > total)
            throw new ServiceError(2006, "The supplied index is out of bounds.");
        #if ((openfl || heaps) && !flash)
        var raw:haxe.io.Bytes = bytes;
        return raw.sub(offset, length);
        #else
        var keep = bytes.position;
        bytes.position = offset;
        var chunk = haxe.io.Bytes.alloc(length);
        for (i in 0...length) chunk.set(i, bytes.readUnsignedByte());
        bytes.position = keep;
        return chunk;
        #end
    }

    public static function wrap(data:haxe.io.Bytes):ByteArray {
        #if ((openfl || heaps) && !flash)
        var out = ByteArray.fromBytes(data);
        out.position = 0;
        return out;
        #else
        var out = new ByteArray();
        for (i in 0...data.length) out.writeByte(data.get(i));
        out.position = 0;
        return out;
        #end
    }
}
