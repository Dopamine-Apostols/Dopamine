package bh.platform;

import flash.display.DisplayObject;
import flash.display.DisplayObjectContainer;
import flash.display.Stage;
import flash.geom.Matrix;

class Layers {
    static final scratchMatrix = new Matrix();

    public static function screens():DisplayObjectContainer {
        return UIManager.var_15573;
    }

    public static function put(layer:DisplayObject, holder:DisplayObjectContainer, s:Stage, bottom:Bool = false):Void {
        if (layer == null) return;
        if (holder == null || holder.stage == null) holder = s;
        if (holder == null) return;
        if (layer.parent != holder) {
            holder.addChildAt(layer, bottom ? 0 : holder.numChildren);
        } else {
            var at = bottom ? 0 : holder.numChildren - 1;
            if (holder.getChildIndex(layer) != at) {
                holder.setChildIndex(layer, at);
            }
        }
        var m = scratchMatrix;
        if (holder == s) {
            m.a = 1.0; m.b = 0.0; m.c = 0.0; m.d = 1.0; m.tx = 0.0; m.ty = 0.0;
        } else {
            var cm = holder.transform.concatenatedMatrix;
            m.a = cm.a; m.b = cm.b; m.c = cm.c; m.d = cm.d; m.tx = cm.tx; m.ty = cm.ty;
            m.invert();
        }
        var now = layer.transform.matrix;
        if (now.a != m.a || now.b != m.b || now.c != m.c || now.d != m.d || now.tx != m.tx || now.ty != m.ty) {
            now.a = m.a; now.b = m.b; now.c = m.c; now.d = m.d; now.tx = m.tx; now.ty = m.ty;
            layer.transform.matrix = now;
        }
    }
}
