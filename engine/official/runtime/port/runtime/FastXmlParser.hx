package port.runtime;

#if (dopamine_official && !eval)
/**
 * High-speed drop-in implementation of haxe.xml.LegacyParser.doParse.
 * Eliminates per-character Null<Int> boxing, As3.stringSubstr overhead, and O(N^2) Class_615 string
 * concatenation while preserving 100% identical LegacyXml DOM output and strict-mode semantics.
 */
class FastXmlParser {
    static inline function isValidChar(c:Int):Bool {
        return (c >= 97 && c <= 122) || (c >= 65 && c <= 90) || (c >= 48 && c <= 57)
            || c == 58 || c == 46 || c == 95 || c == 45;
    }

    static inline function decodeEscape(name:String):Null<String> {
        return switch (name) {
            case "lt": "<";
            case "gt": ">";
            case "amp": "&";
            case "quot": "\"";
            case "apos": "'";
            default: null;
        };
    }

    public static function doParse(str:String, strict:Bool, p:Int = 0, parent:LegacyXml = null):Int {
        var len = str.length;
        var xml:LegacyXml = null;
        var state = 1;
        var next = 1;
        var aname:String = null;
        var start = 0;
        var nsubs = 0;
        var nbrackets = 0;
        var buf:StringBuf = null;
        var escapeNext = 1;
        var attrValQuote = -1;

        while (p < len) {
            var c = StringTools.fastCodeAt(str, p);
            if (c == 0) break;
            var reprocess = true;
            while (reprocess) {
                reprocess = false;
                switch (state) {
                    case 0: // IGNORE_SPACES
                        switch (c) {
                            case 9, 10, 13, 32:
                            default:
                                state = next;
                                reprocess = true;
                        }
                    case 1: // BEGIN
                        if (c == 60) { // '<'
                            state = 0;
                            next = 2;
                        } else {
                            start = p;
                            state = 13;
                            reprocess = true;
                        }
                    case 2: // BEGIN_NODE
                        switch (c) {
                            case 33: // '!'
                                if (p + 1 < len && StringTools.fastCodeAt(str, p + 1) == 91) { // '['
                                    p += 2;
                                    if (str.substr(p, 6).toUpperCase() != "CDATA[")
                                        throw new haxe.xml.LegacyXmlParserException("Expected <![CDATA[", str, p);
                                    p += 5;
                                    state = 17;
                                    start = p + 1;
                                } else if (p + 1 < len && (StringTools.fastCodeAt(str, p + 1) == 68 || StringTools.fastCodeAt(str, p + 1) == 100)) {
                                    if (str.substr(p + 2, 6).toUpperCase() != "OCTYPE")
                                        throw new haxe.xml.LegacyXmlParserException("Expected <!DOCTYPE", str, p);
                                    p += 8;
                                    state = 16;
                                    start = p + 1;
                                } else {
                                    if (p + 2 >= len || StringTools.fastCodeAt(str, p + 1) != 45 || StringTools.fastCodeAt(str, p + 2) != 45)
                                        throw new haxe.xml.LegacyXmlParserException("Expected <!--", str, p);
                                    p += 2;
                                    state = 15;
                                    start = p + 1;
                                }
                            case 47: // '/'
                                if (parent == null)
                                    throw new haxe.xml.LegacyXmlParserException("Expected node name", str, p);
                                start = p + 1;
                                state = 0;
                                next = 10;
                            case 63: // '?'
                                state = 14;
                                start = p;
                            default:
                                state = 3;
                                start = p;
                                reprocess = true;
                        }
                    case 3: // TAG_NAME
                        if (!isValidChar(c)) {
                            if (p == start)
                                throw new haxe.xml.LegacyXmlParserException("Expected node name", str, p);
                            xml = LegacyXml.createElement(str.substr(start, p - start));
                            parent.addChild(xml);
                            nsubs++;
                            state = 0;
                            next = 4;
                            reprocess = true;
                        }
                    case 4: // BODY
                        switch (c) {
                            case 47: // '/'
                                state = 11;
                            case 62: // '>'
                                state = 9;
                            default:
                                state = 5;
                                start = p;
                                reprocess = true;
                        }
                    case 5: // ATTRIB_NAME
                        if (!isValidChar(c)) {
                            if (start == p)
                                throw new haxe.xml.LegacyXmlParserException("Expected attribute name", str, p);
                            aname = str.substr(start, p - start);
                            if (xml.exists(aname))
                                throw new haxe.xml.LegacyXmlParserException("Duplicate attribute [" + aname + "]", str, p);
                            state = 0;
                            next = 6;
                            reprocess = true;
                        }
                    case 6: // EQUALS
                        if (c == 61) { // '='
                            state = 0;
                            next = 7;
                        } else {
                            throw new haxe.xml.LegacyXmlParserException("Expected =", str, p);
                        }
                    case 7: // ATTVAL_BEGIN
                        if (c == 34 || c == 39) {
                            buf = null;
                            state = 8;
                            start = p + 1;
                            attrValQuote = c;
                        } else {
                            throw new haxe.xml.LegacyXmlParserException("Expected \"", str, p);
                        }
                    case 8: // ATTRIB_VAL
                        if (c == 38) { // '&'
                            if (buf == null) buf = new StringBuf();
                            if (p > start) buf.addSub(str, start, p - start);
                            state = 18;
                            escapeNext = 8;
                            start = p + 1;
                        } else if ((c == 60 || c == 62) && strict) {
                            throw new haxe.xml.LegacyXmlParserException("Invalid unescaped " + String.fromCharCode(c) + " in attribute value", str, p);
                        } else if (c == attrValQuote) {
                            var val:String;
                            if (buf != null) {
                                if (p > start) buf.addSub(str, start, p - start);
                                val = buf.toString();
                                buf = null;
                            } else {
                                val = p > start ? str.substr(start, p - start) : "";
                            }
                            xml.method_65(aname, val);
                            state = 0;
                            next = 4;
                        }
                    case 9: // CHILDS
                        p = doParse(str, strict, p, xml);
                        start = p;
                        state = 1;
                    case 10: // CLOSE
                        if (!isValidChar(c)) {
                            if (start == p)
                                throw new haxe.xml.LegacyXmlParserException("Expected node name", str, p);
                            var v = str.substr(start, p - start);
                            if (parent.nodeType != LegacyXml.Element)
                                throw (cast ("Bad node type, expected Element but found " + parent.nodeType) : port.runtime.RawString);
                            if (v != parent.nodeName)
                                throw new haxe.xml.LegacyXmlParserException("Expected </" + parent.nodeName + ">", str, p);
                            state = 0;
                            next = 12;
                            reprocess = true;
                        }
                    case 11: // WAIT_END
                        if (c == 62) state = 1;
                        else throw new haxe.xml.LegacyXmlParserException("Expected >", str, p);
                    case 12: // WAIT_END_RET
                        if (c == 62) {
                            if (nsubs == 0) parent.addChild(LegacyXml.createPCData(""));
                            return p;
                        }
                        throw new haxe.xml.LegacyXmlParserException("Expected >", str, p);
                    case 13: // PCDATA
                        if (c == 60) { // '<'
                            var text:String;
                            if (buf != null) {
                                if (p > start) buf.addSub(str, start, p - start);
                                text = buf.toString();
                                buf = null;
                            } else {
                                text = p > start ? str.substr(start, p - start) : "";
                            }
                            parent.addChild(LegacyXml.createPCData(text));
                            nsubs++;
                            state = 0;
                            next = 2;
                        } else if (c == 38) { // '&'
                            if (buf == null) buf = new StringBuf();
                            if (p > start) buf.addSub(str, start, p - start);
                            state = 18;
                            escapeNext = 13;
                            start = p + 1;
                        }
                    case 14: // HEADER
                        if (c == 63 && p + 1 < len && StringTools.fastCodeAt(str, p + 1) == 62) {
                            p++;
                            parent.addChild(LegacyXml.createProcessingInstruction(str.substr(start + 1, p - start - 2)));
                            nsubs++;
                            state = 1;
                        }
                    case 15: // COMMENT
                        if (c == 45 && p + 2 < len && StringTools.fastCodeAt(str, p + 1) == 45 && StringTools.fastCodeAt(str, p + 2) == 62) {
                            parent.addChild(LegacyXml.createComment(str.substr(start, p - start)));
                            nsubs++;
                            p += 2;
                            state = 1;
                        }
                    case 16: // DOCTYPE
                        if (c == 91) nbrackets++;
                        else if (c == 93) nbrackets--;
                        else if (c == 62 && nbrackets == 0) {
                            parent.addChild(LegacyXml.createDocType(str.substr(start, p - start)));
                            nsubs++;
                            state = 1;
                        }
                    case 17: // CDATA
                        if (c == 93 && p + 2 < len && StringTools.fastCodeAt(str, p + 1) == 93 && StringTools.fastCodeAt(str, p + 2) == 62) {
                            parent.addChild(LegacyXml.createCData(str.substr(start, p - start)));
                            nsubs++;
                            p += 2;
                            state = 1;
                        }
                    case 18: // ESCAPE
                        if (c == 59) { // ';'
                            var s = str.substr(start, p - start);
                            if (s.length > 0 && StringTools.fastCodeAt(s, 0) == 35) { // '#'
                                var code:Null<Int> = s.length > 1 && StringTools.fastCodeAt(s, 1) == 120
                                    ? Std.parseInt("0" + s.substr(1))
                                    : Std.parseInt(s.substr(1));
                                buf.addChar(code != null ? code : 0);
                            } else {
                                var esc = decodeEscape(s);
                                if (esc == null) {
                                    if (strict) throw new haxe.xml.LegacyXmlParserException("Undefined entity: " + s, str, p);
                                    buf.add("&");
                                    buf.add(s);
                                    buf.add(";");
                                } else {
                                    buf.add(esc);
                                }
                            }
                            start = p + 1;
                            state = escapeNext;
                        } else if (!isValidChar(c) && c != 35) {
                            if (strict)
                                throw new haxe.xml.LegacyXmlParserException("Invalid character in entity: " + String.fromCharCode(c), str, p);
                            buf.add("&");
                            if (p > start) buf.addSub(str, start, p - start);
                            start = p--;
                            state = escapeNext;
                        }
                }
            }
            p++;
        }

        if (state == 1) {
            start = p;
            state = 13;
        }
        if (state == 13) {
            if (p != start || nsubs == 0) {
                var text:String;
                if (buf != null) {
                    if (p > start) buf.addSub(str, start, p - start);
                    text = buf.toString();
                } else {
                    text = p > start ? str.substr(start, p - start) : "";
                }
                parent.addChild(LegacyXml.createPCData(text));
                nsubs++;
            }
            return p;
        }
        if (!strict && state == 18 && escapeNext == 13) {
            buf.add("&");
            if (p > start) buf.addSub(str, start, p - start);
            parent.addChild(LegacyXml.createPCData(buf.toString()));
            nsubs++;
            return p;
        }
        throw new haxe.xml.LegacyXmlParserException("Unexpected end", str, p);
    }
}
#end
