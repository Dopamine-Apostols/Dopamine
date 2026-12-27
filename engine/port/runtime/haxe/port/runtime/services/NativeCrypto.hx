package port.runtime.services;

import haxe.io.Bytes;

/**
 * Native C-accelerated SHA-256 matching Brawlhalla's Crypto.hx exact semantics
 * (Latin-1 low-byte string encoding, raw ByteArray hashing, and pre-padded big-endian word blocks).
 */
class NativeCrypto {
    #if hl
    static var hexScratch:Bytes = Bytes.alloc(65);

    public static function sha256ByteArray(ba:Dynamic):String {
        if (ba == null) return sha256Bytes(Bytes.alloc(0), 0);
        #if (openfl || heaps)
        var arr:openfl.utils.ByteArray = ba;
        var raw:Bytes = (cast arr : openfl.utils.ByteArray.ByteArrayData);
        return sha256Bytes(raw, arr.length);
        #else
        var raw:Bytes = cast ba;
        return sha256Bytes(raw, raw.length);
        #end
    }

    public static function sha256Latin1(text:String):String {
        if (text == null) text = "null";
        var n = text.length;
        var buf = Bytes.alloc(n);
        for (i in 0...n) {
            buf.set(i, StringTools.fastCodeAt(text, i) & 0xFF);
        }
        return sha256Bytes(buf, n);
    }

    public static function sha256Bytes(bytes:Bytes, length:Int):String {
        if (bytes == null || length < 0) length = 0;
        if (length > bytes.length) length = bytes.length;
        Native.sha256_bytes(bytes.getData(), length, hexScratch.getData());
        return hexScratch.getString(0, 64);
    }

    public static function sha256Words(words:Array<Dynamic>):String {
        if (words != null && words.length == 1 && Std.isOfType(words[0], String)) {
            return (cast words[0] : String);
        }
        var n = words == null ? 0 : words.length;
        var buf = Bytes.alloc(n * 4);
        for (i in 0...n) {
            buf.setInt32(i * 4, port.runtime.As3.toInt(words[i]));
        }
        Native.sha256_words(buf.getData(), n, hexScratch.getData());
        return hexScratch.getString(0, 64);
    }
    #else
    public static function sha256ByteArray(ba:Dynamic):String {
        var raw:Bytes = cast ba;
        return haxe.crypto.Sha256.make(raw).toHex();
    }

    public static function sha256Latin1(text:String):String {
        if (text == null) text = "null";
        var n = text.length;
        var buf = Bytes.alloc(n);
        for (i in 0...n) buf.set(i, StringTools.fastCodeAt(text, i) & 0xFF);
        return haxe.crypto.Sha256.make(buf).toHex();
    }

    public static function sha256Words(words:Array<Dynamic>):String {
        if (words != null && words.length == 1 && Std.isOfType(words[0], String)) {
            return (cast words[0] : String);
        }
        var n = words == null ? 0 : words.length;
        var buf = Bytes.alloc(n * 4);
        for (i in 0...n) {
            var w = port.runtime.As3.toInt(words[i]);
            buf.set(i * 4, (w >>> 24) & 0xFF);
            buf.set(i * 4 + 1, (w >>> 16) & 0xFF);
            buf.set(i * 4 + 2, (w >>> 8) & 0xFF);
            buf.set(i * 4 + 3, w & 0xFF);
        }
        return haxe.crypto.Sha256.make(buf).toHex();
    }
    #end
}

#if hl
@:hlNative("ncane")
private extern class Native {
    static function sha256_bytes(data:hl.Bytes, len:Int, outHex:hl.Bytes):Void;
    static function sha256_words(words:hl.Bytes, wordCount:Int, outHex:hl.Bytes):Void;
}
#end
