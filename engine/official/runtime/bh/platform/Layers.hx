package bh.platform;

import flash.display.DisplayObject;
import flash.display.DisplayObjectContainer;
import flash.display.Stage;
import flash.geom.Matrix;

class Layers {
    public static function screens():DisplayObjectContainer {
        return UIManager.var_15490;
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
        var m = holder == s ? new Matrix() : holder.transform.concatenatedMatrix.clone();
        m.invert();
        var now = layer.transform.matrix;
        if (now.a != m.a || now.b != m.b || now.c != m.c || now.d != m.d || now.tx != m.tx || now.ty != m.ty) {
            layer.transform.matrix = m;
        }
    }
}
