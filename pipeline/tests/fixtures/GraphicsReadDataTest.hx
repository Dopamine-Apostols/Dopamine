import flash.display.GraphicsEndFill;
import flash.display.GraphicsGradientFill;
import flash.display.GraphicsPath;
import flash.display.GraphicsSolidFill;
import flash.display.GraphicsStroke;
import flash.display.Shape;
import flash.display.Sprite;
import flash.geom.Matrix;

class GraphicsReadDataTest {
    static function main() {
        var root = new Sprite();
        root.visible = false; // queried root must still be read

        var stroked = new Shape();
        stroked.graphics.lineStyle(2.0, 0x112233, 1.0);
        stroked.graphics.moveTo(0, 0);
        stroked.graphics.lineTo(10, 10);
        root.addChild(stroked);

        var hidden = new Shape();
        hidden.visible = false;
        hidden.graphics.beginFill(0xABCDEF, 1.0);
        hidden.graphics.drawRect(0, 0, 5, 5);
        hidden.graphics.endFill();
        root.addChild(hidden);

        var maskShape = new Shape();
        maskShape.graphics.beginFill(0x999999, 1.0);
        maskShape.graphics.drawRect(0, 0, 5, 5);
        maskShape.graphics.endFill();
        root.addChild(maskShape);

        var filled = new Shape();
        filled.mask = maskShape;
        filled.graphics.beginFill(0x445566, 1.0);
        filled.graphics.drawRect(1, 2, 10, 20);
        filled.graphics.endFill();
        root.addChild(filled);

        var gradChild = new Shape();
        gradChild.x = 12;
        gradChild.y = 34;
        gradChild.graphics.beginGradientFill(flash.display.GradientType.LINEAR, [0x111111, 0x222222], [1.0, 1.0], [0, 255], null);
        gradChild.graphics.drawRect(0, 0, 8, 8);
        gradChild.graphics.endFill();
        root.addChild(gradChild);

        var data = root.graphics.readGraphicsData(true);
        // Expected 3 items (stroke) + 3 items (solid fill) + 3 items (gradient fill) = 9
        if (data.length != 9) throw "expected 9 items, got " + data.length;
        if (!Std.isOfType(data[0], GraphicsStroke) || (cast data[0] : GraphicsStroke).fill == null) throw "item 0 should be active stroke";
        if (!Std.isOfType(data[1], GraphicsPath)) throw "item 1 should be stroke path";
        if (!Std.isOfType(data[2], GraphicsStroke) || (cast data[2] : GraphicsStroke).fill != null) throw "item 2 should be closing empty stroke";
        if (!Std.isOfType(data[3], GraphicsSolidFill) || (cast data[3] : GraphicsSolidFill).color != 0x445566) throw "item 3 should be solid fill on stride-3 alignment";
        if (!Std.isOfType(data[4], GraphicsPath)) throw "item 4 should be fill path";
        if (!Std.isOfType(data[5], GraphicsEndFill)) throw "item 5 should be endFill";
        if (!Std.isOfType(data[6], GraphicsGradientFill)) throw "item 6 should be gradient fill on stride-3 alignment";
        var gm = (cast data[6] : GraphicsGradientFill).matrix;
        if (gm == null || Math.abs(gm.tx - 12) > 1e-6 || Math.abs(gm.ty - 34) > 1e-6) throw "gradient fill lost parent transform";

        // Perform stride-3 color swap like GraphicsRender.CreateSrcBitmap and replay via drawGraphicsData
        var count = Std.int(data.length / 3);
        for (i in 0...count) {
            var item = data[i * 3];
            if (Std.isOfType(item, GraphicsSolidFill)) {
                (cast item : GraphicsSolidFill).color = 0xFF00AA;
            }
        }
        var out = new Sprite();
        out.graphics.drawGraphicsData(data);
        if (out.graphics.strokes.length != 1) throw "stroke leaked into subsequent fills: strokes=" + out.graphics.strokes.length;
        if (out.graphics.fills.length != 2) throw "expected 2 fills, got " + out.graphics.fills.length;
        if (out.graphics.fills[0].paint.color != 0xFF00AA) throw "solid fill color swap missed";
    }
}
