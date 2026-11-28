package bh.platform;

import flash.display.Sprite;
import flash.text.Font;
import flash.text.TextField;
import flash.text.TextFieldAutoSize;
import flash.text.TextFormat;

class UiKit {
    public static inline var TEAL:Int = 0x4FE3D0;
    public static inline var WHITE:Int = 0xFFFFFF;
    public static inline var GREY:Int = 0x7F8C99;
    public static inline var LIGHT:Int = 0xC8D2DC;
    public static inline var NAVY_TEXT:Int = 0x0B2336;

    public static inline var BOLD = "BMG Bespoke Sans Bold";
    public static inline var MEDIUM = "BMG Author Medium";

    static var fontsChecked = false;
    static var gameFonts = false;

    static function fontsReady():Bool {
        if (!fontsChecked) {
            fontsChecked = true;
            try {
                var list:Array<Dynamic> = Font.enumerateFonts(false);
                if (list != null) {
                    for (f in list) {
                        if (f != null && f.fontName == BOLD) {
                            gameFonts = true;
                            break;
                        }
                    }
                }
            } catch (_:Dynamic) {}
        }
        return gameFonts;
    }

    public static function text(
        parent:Sprite,
        s:String,
        x:Float,
        y:Float,
        size:Float,
        color:Int,
        font:String,
        width:Float = 0,
        center:Bool = false
    ):TextField {
        var t = new TextField();
        t.selectable = false;
        t.mouseEnabled = false;
        t.embedFonts = fontsReady();
        t.defaultTextFormat = new TextFormat(t.embedFonts ? font : "_sans", size, color, !t.embedFonts && font != MEDIUM);
        t.autoSize = TextFieldAutoSize.LEFT;
        if (width > 0) {
            t.multiline = true;
            t.wordWrap = true;
            t.width = width;
        }
        t.text = s;
        t.x = center ? x - t.width / 2 : x;
        t.y = y;
        parent.addChild(t);
        return t;
    }

    public static function fit(t:TextField, width:Float):TextField {
        var s = t.text;
        while (t.width > width && s.length > 1) {
            s = s.substr(0, s.length - 1);
            t.text = s + "...";
        }
        return t;
    }
}
