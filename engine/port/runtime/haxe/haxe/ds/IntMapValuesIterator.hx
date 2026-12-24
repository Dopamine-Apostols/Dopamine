package haxe.ds;

@:native("haxe.ds._IntMap.IntMapValuesIterator")
class IntMapValuesIterator<T> {
   var h:Dynamic;
   var keys:Array<String>;
   var index:Int = 0;
   #if hl
   var nativeValues:hl.NativeArray<Dynamic>;
   #end

   public function new(h:Dynamic) {
      this.h = h;
      #if hl
      if (Std.isOfType(h, port.runtime.HashTable.IntTable)) {
         nativeValues = (cast h : port.runtime.HashTable.IntTable).valuesNative();
         return;
      }
      #end
      keys = Reflect.fields(h);
   }

   public function hasNext():Bool {
      #if hl
      if (nativeValues != null) return index < nativeValues.length;
      #end
      return index < keys.length;
   }

   public function next():T {
      #if hl
      if (nativeValues != null) return nativeValues[index++];
      #end
      return Reflect.field(h, keys[index++]);
   }
}
