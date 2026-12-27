package port.runtime;

import StringTools;

/**
 * Typed, zero-boxing CSV row scanner and quoted-field unescaper replacing
 * Brawlhalla's AS3-transpiled CSV scanner (which boxed every character into
 * Dynamic and used O(N^2) string concatenation on escaped quotes).
 */
class FastCsvScanner {
    /**
     * Scan the next CSV record from `data` starting at `pos` (up to `len`),
     * recording each column's start index into `outCols` and a sentinel index
     * one past the last character of the final column (matching original `Class_103`).
     * Returns the new cursor offset after skipping trailing CR/LF, or -1 at EOF
     * without a terminating newline.
     */
    public static function scanRow(data:String, pos:Int, len:Int, outCols:Vector<Int>):Int {
        var inQuotes = false;
        var col = 0;
        outCols[col++] = pos;
        var p = pos;
        while (p < len) {
            var c = StringTools.fastCodeAt(data, p);
            p++;
            if (c != 10 && c != 13) {
                if (c == 34) {
                    if (inQuotes) {
                        if (p < len && StringTools.fastCodeAt(data, p) == 34) {
                            p++;
                        } else {
                            inQuotes = false;
                        }
                    } else {
                        inQuotes = true;
                    }
                } else if (c == 44) {
                    if (!inQuotes) {
                        outCols[col++] = p;
                    }
                }
                continue;
            }
            if (!inQuotes) {
                outCols[col++] = p;
                while (p < len) {
                    var nc = StringTools.fastCodeAt(data, p);
                    if (nc != 10 && nc != 13) break;
                    p++;
                }
                return p;
            }
        }
        return -1;
    }

    /**
     * Extract and unescape a CSV field spanning `[start, end - 1)` from `data`,
     * matching original `Class_103.method_3235` semantics exactly.
     */
    public static function readField(data:String, start:Int, end:Int):String {
        var fieldLen = end - start - 1;
        if (fieldLen <= 0) return "";
        if (StringTools.fastCodeAt(data, start) == 34) {
            var buf:StringBuf = null;
            var p = start + 1;
            var seg = p;
            var dataLen = data.length;
            while (p < end) {
                if (StringTools.fastCodeAt(data, p) == 34) {
                    if (p + 1 >= dataLen || StringTools.fastCodeAt(data, p + 1) != 34) {
                        if (buf == null) return data.substr(seg, p - seg);
                        buf.addSub(data, seg, p - seg);
                        break;
                    }
                    if (buf == null) buf = new StringBuf();
                    buf.addSub(data, seg, p - seg + 1);
                    seg = p + 2;
                    p += 2;
                    continue;
                }
                p++;
            }
            return buf != null ? buf.toString() : "";
        }
        return data.substr(start, fieldLen);
    }
}
