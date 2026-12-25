package port.runtime;

import flash.utils.ByteArray;
import flash.utils.ByteArray.ByteArrayData;
import flash.utils.Endian;
import haxe.io.Bytes;
import port.runtime.swf.SwfSpill;

/**
 * Spills uncompressed `.anm` ByteArray blobs (~105 MiB across 109 animation banks)
 * into SwfSpill's content-addressed persistent cache right after AnimDef headers are
 * parsed, and restores active banks on demand through a small LRU cache.
 */
@:access(haxe.io.Bytes)
@:access(flash.utils.ByteArray.ByteArrayData)
class AnmSpill {
    static inline var LRU_CAP = 8;
    static var EMPTY = Bytes.alloc(0);

    static var entries:Map<ByteArrayData, AnmSpillEntry> = new Map();
    static var lruKeys:Array<ByteArrayData> = [];
    static var lruVals:Array<ByteArray> = [];
    public static var spilledCount(default, null):Int = 0;
    public static var spilledBytes(default, null):Float = 0;
    public static var restores(default, null):Int = 0;

    public static function spill(ba:ByteArray):Void {
        if (ba == null) return;
        var d:ByteArrayData = ba;
        var len = d.length;
        if (len < 4096) return;
        #if hl
        // Opt-in only (BH_PORT_ANM_SPILL=1): keeping the 109 .anm banks (~105 MiB) in RAM prevents
        // menu/Character Select/Mallhalla preview stutters while staying well below the official client.
        if (Sys.getEnv("BH_PORT_ANM_SPILL") != "1") return;
        var raw = new Bytes(d.b, len);
        var key = "anm_" + SwfSpill.keyForSource(raw, len);
        var at = SwfSpill.lookupBlock(key, len);
        if (at < 0) {
            at = SwfSpill.writeBlockSlice(key, raw, len);
        }
        if (at < 0) return;
        entries.set(d, new AnmSpillEntry(at, len));
        d.__setData(EMPTY);
        d.__length = 0;
        d.position = 0;
        spilledCount++;
        spilledBytes += len;
        #end
    }

    public static function read(ba:ByteArray):ByteArray {
        if (ba == null) return null;
        var d:ByteArrayData = ba;
        var e = entries.get(d);
        if (e == null) return ba;
        for (i in 0...lruKeys.length) {
            if (lruKeys[i] == d) {
                var hit = lruVals[i];
                if (i != lruKeys.length - 1) {
                    lruKeys.splice(i, 1);
                    lruVals.splice(i, 1);
                    lruKeys.push(d);
                    lruVals.push(hit);
                }
                return hit;
            }
        }
        var bytes = SwfSpill.read(e.at, e.len);
        var restored = ByteArray.fromBytes(bytes);
        restored.endian = Endian.LITTLE_ENDIAN;
        restores++;
        if (lruKeys.length >= LRU_CAP) {
            lruKeys.shift();
            var evicted = lruVals.shift();
            if (evicted != null) {
                var ed:ByteArrayData = evicted;
                ed.__setData(EMPTY);
                ed.__length = 0;
                ed.position = 0;
            }
        }
        lruKeys.push(d);
        lruVals.push(restored);
        return restored;
    }
}

private class AnmSpillEntry {
    public var at:Int;
    public var len:Int;

    public function new(at:Int, len:Int) {
        this.at = at;
        this.len = len;
    }
}
