package bh.platform;

import flash.display.DisplayObject;
import flash.display.DisplayObjectContainer;
import flash.display.Stage;
import flash.geom.Matrix;

@:access(flash.display.DisplayObject)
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
            holder.__concatenatedInto(m);
            m.invert();
        }
        layer.__setMatrix(m.a, m.b, m.c, m.d, m.tx, m.ty);
    }
}
