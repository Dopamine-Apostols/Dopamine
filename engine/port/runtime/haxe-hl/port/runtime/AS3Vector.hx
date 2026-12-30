package port.runtime;

class AS3Vector {
   var items:Array<Dynamic>;
   var floats:Array<Float>;
   var ints:Array<Int>;
   public static var intDemotions = 0;
   public var data(get, set):Array<Dynamic>;
   public var fixed:Bool;
   public var fill:Dynamic;

   static inline var BOX_MIN = -128;
   static inline var BOX_COUNT = 4224;
   static var boxes:hl.NativeArray<Dynamic>;

   static function makeBoxes():hl.NativeArray<Dynamic> {
      var out = new hl.NativeArray<Dynamic>(BOX_COUNT);
      for (i in 0...BOX_COUNT) out[i] = (i + BOX_MIN : Dynamic);
      return boxes = out;
   }

   public static inline function box(value:Dynamic):Dynamic {
      return value != null && hl.Type.getDynamic(value).kind == hl.Type.TypeKind.HI32 ? shared(value) : value;
   }

   static function shared(value:Dynamic):Dynamic {
      var i:Int = value;
      var at = i - BOX_MIN;
      return at >= 0 && at < BOX_COUNT ? (boxes == null ? makeBoxes() : boxes)[at] : value;
   }

   static function boxInt(value:Int):Dynamic {
      var at = value - BOX_MIN;
      return at >= 0 && at < BOX_COUNT ? (boxes == null ? makeBoxes() : boxes)[at] : (value : Dynamic);
   }

   static inline function isInt(value:Dynamic):Bool {
      return value != null && hl.Type.getDynamic(value).kind == hl.Type.TypeKind.HI32;
   }

   public function new(length:Int = 0, fixed:Bool = false, ?fill:Dynamic) {
      fill = box(fill);
      this.fill = fill;
      if (fill != null && hl.Type.getDynamic(fill).kind == hl.Type.TypeKind.HF64) {
         floats = [];
         if (length > 0) {
            floats.resize(length);
            var zero:Float = fill;
            if (zero != 0.0) {
               for (i in 0...length) floats[i] = zero;
            }
         }
      #if !as3_boxed_int_vectors
      } else if (isInt(fill)) {
         ints = [];
         if (length > 0) {
            ints.resize(length);
            var zero:Int = fill;
            if (zero != 0) {
               for (i in 0...length) ints[i] = zero;
            }
         }
      #end
      } else {
         items = [];
         if (length > 0) {
            items.resize(length);
            if (fill != null) {
               for (i in 0...length) items[i] = fill;
            }
         }
      }
      this.fixed = fixed;
   }

   public static function fromFloats(values:Array<Float>, fixed:Bool = false):AS3Vector {
      var out = new AS3Vector(0, fixed, 0.0);
      out.floats = values;
      return out;
   }

   public static function fromInts(values:Array<Int>, fixed:Bool = false):AS3Vector {
      #if !as3_boxed_int_vectors
      var out = new AS3Vector(0, fixed, 0);
      out.ints = values;
      return out;
      #else
      var out = new AS3Vector(0, fixed, 0);
      out.items = [for (i in 0...values.length) boxInt(values[i])];
      return out;
      #end
   }

   public static function wrap(values:Array<Dynamic>, ?fill:Dynamic):AS3Vector {
      var out = new AS3Vector(0, false, fill);
      if (out.floats != null) {
         var n = values.length;
         if (n > 0) {
            out.floats.resize(n);
            for (i in 0...n) out.floats[i] = number(values[i]);
         }
         return out;
      }
      if (out.ints != null) {
         var all = true;
         for (i in 0...values.length) {
            if (!isInt(values[i])) {
               all = false;
               break;
            }
         }
         if (all) {
            var n = values.length;
            if (n > 0) {
               out.ints.resize(n);
               for (i in 0...n) out.ints[i] = values[i];
            }
            return out;
         }
         out.ints = null;
      }
      for (i in 0...values.length) values[i] = box(values[i]);
      out.items = values;
      return out;
   }

   static inline function number(value:Dynamic):Float {
      return value != null && hl.Type.getDynamic(value).kind == hl.Type.TypeKind.HF64 ? (value : Float)
         : As3.toFloatValue(value);
   }

   public inline function isFloatStore():Bool {
      return floats != null;
   }

   public inline function isIntStore():Bool {
      return ints != null;
   }

   inline function get_data():Array<Dynamic> {
      if (floats != null) demote();
      if (ints != null) demoteInts();
      return items;
   }

   function set_data(values:Array<Dynamic>):Array<Dynamic> {
      floats = null;
      ints = null;
      return items = values;
   }

   function demoteInts():Void {
      var values:Array<Dynamic> = [];
      for (i in 0...ints.length) values.push(boxInt(ints[i]));
      items = values;
      ints = null;
      intDemotions++;
   }

   public function getInt(index:Int):Int {
      if (ints != null) {
         if (index < 0 || index >= ints.length) {
            throw outOfRange(index);
         }
         return ints[index];
      }
      return As3.toIntValue(get(index));
   }

   public function getNumber(index:Int):Float {
      if (floats != null) {
         return getFloat(index);
      }
      if (ints != null) {
         if (index < 0 || index >= ints.length) {
            throw outOfRange(index);
         }
         return ints[index];
      }
      return As3.toFloatValue(get(index));
   }

   public function setInt(index:Int, value:Int):Int {
      if (ints != null) {
         if (index < 0 || index > ints.length || (index == ints.length && fixed)) {
            throw outOfRange(index);
         }
         ints[index] = value;
         return value;
      }
      set(index, value);
      return value;
   }

   function demote():Void {
      var values:Array<Dynamic> = [];
      for (i in 0...floats.length) values.push((floats[i] : Dynamic));
      items = values;
      floats = null;
   }

   public function getFloat(index:Int):Float {
      if (floats != null) {
         if (index < 0 || index >= floats.length) {
            throw outOfRange(index);
         }
         return floats[index];
      }
      return get(index);
   }

   public function setFloat(index:Int, value:Float):Float {
      if (floats != null) {
         if (index < 0 || index > floats.length || (index == floats.length && fixed)) {
            throw outOfRange(index);
         }
         floats[index] = value;
         return value;
      }
      set(index, value);
      return value;
   }

   public inline function floatAt(index:Int):Float {
      return floats != null ? floats[index] : ints != null ? ints[index] : (items[index] : Float);
   }

   public inline function intAt(index:Int):Int {
      return ints != null ? ints[index] : (items[index] : Int);
   }

   public var length(get, set):Int;

   @:keep function get_length():Int {
      return getLength();
   }

   @:keep function set_length(value:Int):Int {
      return setLength(value);
   }

   @:keep function __get_field(fid:Int):Dynamic {
      if (fid == untyped $hash("length")) {
         return getLength();
      }
      return null;
   }

   public inline function getLength():Int {
      return floats != null ? floats.length : ints != null ? ints.length : items.length;
   }

   public function setLength(value:Int):Int {
      checkFixed();
      if (value < 0) value = 0;
      if (ints != null) {
         var oldLen = ints.length;
         ints.resize(value);
         if (value > oldLen) {
            var zero:Int = fill;
            if (zero != 0) {
               for (i in oldLen...value) ints[i] = zero;
            }
         }
         return value;
      }
      if (floats != null) {
         var oldLen = floats.length;
         floats.resize(value);
         if (value > oldLen) {
            var zero:Float = fill;
            if (zero != 0.0) {
               for (i in oldLen...value) floats[i] = zero;
            }
         }
         return value;
      }
      var oldLen = items.length;
      items.resize(value);
      if (value > oldLen && fill != null) {
         for (i in oldLen...value) items[i] = fill;
      }
      return value;
   }

   public function get(index:Int):Dynamic {
      if (floats != null) {
         return getFloat(index);
      }
      if (ints != null) {
         if (index < 0 || index >= ints.length) {
            throw outOfRange(index);
         }
         return boxInt(ints[index]);
      }
      if (index < 0 || index >= items.length) {
         throw outOfRange(index);
      }
      return items[index];
   }

   public function set(index:Int, value:Dynamic):Dynamic {
      if (floats != null) {
         setFloat(index, number(value));
         return value;
      }
      if (ints != null) {
         if (isInt(value)) {
            setInt(index, value);
            return value;
         }
         demoteInts();
      }
      if (index < 0 || index > items.length || (index == items.length && fixed)) {
         throw outOfRange(index);
      }
      items[index] = box(value);
      return value;
   }

   public function push(value:Dynamic):Int {
      checkFixed();
      if (floats != null) {
         return floats.push(number(value));
      }
      if (ints != null) {
         if (isInt(value)) {
            return ints.push(value);
         }
         demoteInts();
      }
      return items.push(box(value));
   }

   public function pushFloat(value:Float):Int {
      if (floats != null) {
         checkFixed();
         return floats.push(value);
      }
      return push(value);
   }

   public function pushInt(value:Int):Int {
      if (ints != null) {
         checkFixed();
         return ints.push(value);
      }
      return push(value);
   }

   public function pop():Dynamic {
      checkFixed();
      if (floats != null) {
         return floats.length == 0 ? fill : (floats.pop() : Dynamic);
      }
      if (ints != null) {
         return ints.length == 0 ? fill : boxInt(ints.pop());
      }
      return items.length == 0 ? fill : items.pop();
   }

   public function shift():Dynamic {
      checkFixed();
      if (floats != null) {
         return floats.length == 0 ? fill : (floats.shift() : Dynamic);
      }
      if (ints != null) {
         return ints.length == 0 ? fill : boxInt(ints.shift());
      }
      return items.length == 0 ? fill : items.shift();
   }

   public function unshift(value:Dynamic):Int {
      checkFixed();
      if (floats != null) {
         floats.unshift(number(value));
         return floats.length;
      }
      if (ints != null && isInt(value)) {
         ints.unshift(value);
         return ints.length;
      }
      data.unshift(box(value));
      return data.length;
   }

   public function insertAt(index:Int, value:Dynamic):Void {
      checkFixed();
      var at = clampIndex(index);
      if (floats != null) {
         floats.insert(at, number(value));
         return;
      }
      if (ints != null && isInt(value)) {
         ints.insert(at, value);
         return;
      }
      data.insert(at, box(value));
   }

   public function removeAt(index:Int):Dynamic {
      checkFixed();
      var len = getLength();
      var at = index < 0 ? index + len : index;
      if (at < 0 || at >= len) {
         throw outOfRange(index);
      }
      if (floats != null) return (floats.splice(at, 1)[0] : Dynamic);
      if (ints != null) return boxInt(ints.splice(at, 1)[0]);
      return items.splice(at, 1)[0];
   }

   public function splice(start:Int, deleteCount:Int, add:Array<Dynamic>):AS3Vector {
      var len = getLength();
      var at = clampIndex(start);
      var count = deleteCount < 0 ? 0 : deleteCount;
      if (count > len - at) {
         count = len - at;
      }
      if (fixed && count != add.length) {
         throw notFixed();
      }
      if (floats != null) {
         var removed = floats.splice(at, count);
         for (i in 0...add.length) floats.insert(at + i, number(add[i]));
         return fromFloats(removed);
      }
      if (ints != null) {
         var allInts = true;
         for (i in 0...add.length) {
            if (!isInt(add[i])) {
               allInts = false;
               break;
            }
         }
         if (allInts) {
            var removed = ints.splice(at, count);
            for (i in 0...add.length) ints.insert(at + i, add[i]);
            return fromInts(removed);
         }
      }
      var removed = data.splice(at, count);
      for (i in 0...add.length) {
         data.insert(at + i, box(add[i]));
      }
      return wrap(removed, fill);
   }

   public function slice(start:Int = 0, end:Int = 0x7fffffff):AS3Vector {
      var s = clampIndex(start);
      var e = clampIndex(end);
      if (floats != null) return fromFloats(floats.slice(s, e));
      if (ints != null) return fromInts(ints.slice(s, e));
      return wrap(items.slice(s, e), fill);
   }

   public function concat(other:Dynamic):AS3Vector {
      if (floats != null) {
         var out = fromFloats(floats.copy());
         if (other != null) {
            if (Std.isOfType(other, AS3Vector)) {
               var ov:AS3Vector = cast other;
               if (ov.floats != null) {
                  for (v in ov.floats) out.floats.push(v);
               } else {
                  for (i in 0...ov.getLength()) out.floats.push(ov.getNumber(i));
               }
            } else {
               var values:Array<Dynamic> = other;
               for (item in values) out.floats.push(number(item));
            }
         }
         return out;
      }
      if (ints != null) {
         var out = fromInts(ints.copy());
         if (other != null) {
            if (Std.isOfType(other, AS3Vector)) {
               var ov:AS3Vector = cast other;
               if (ov.ints != null) {
                  for (v in ov.ints) out.ints.push(v);
               } else {
                  for (i in 0...ov.getLength()) out.push(ov.get(i));
               }
            } else {
               var values:Array<Dynamic> = other;
               for (item in values) out.push(item);
            }
         }
         return out;
      }
      var out = wrap(items.copy(), fill);
      if (other != null) {
         if (Std.isOfType(other, AS3Vector)) {
            var ov:AS3Vector = cast other;
            for (i in 0...ov.getLength()) {
               out.items.push(box(ov.get(i)));
            }
         } else {
            var values:Array<Dynamic> = other;
            for (item in values) {
               out.items.push(box(item));
            }
         }
      }
      return out;
   }

   public function indexOf(value:Dynamic, from:Int = 0):Int {
      if (floats != null) {
         if (value == null || (!Std.isOfType(value, Float) && !Std.isOfType(value, Int))) return -1;
         var wanted:Float = value;
         var i = from < 0 ? Std.int(Math.max(0, floats.length + from)) : from;
         while (i < floats.length) {
            if (floats[i] == wanted) return i;
            i++;
         }
         return -1;
      }
      if (ints != null) {
         if (!isInt(value)) {
            if (!Std.isOfType(value, Float)) return -1;
            var f:Float = value;
            var wi = Std.int(f);
            if (wi != f) return -1;
            var i = from < 0 ? Std.int(Math.max(0, ints.length + from)) : from;
            while (i < ints.length) {
               if (ints[i] == wi) return i;
               i++;
            }
            return -1;
         }
         var wanted:Int = value;
         var i = from < 0 ? Std.int(Math.max(0, ints.length + from)) : from;
         while (i < ints.length) {
            if (ints[i] == wanted) return i;
            i++;
         }
         return -1;
      }
      var i = from < 0 ? Std.int(Math.max(0, items.length + from)) : from;
      while (i < items.length) {
         if (items[i] == value) return i;
         i++;
      }
      return -1;
   }

   public function lastIndexOf(value:Dynamic, from:Int = 0x7fffffff):Int {
      if (floats != null) {
         if (value == null || (!Std.isOfType(value, Float) && !Std.isOfType(value, Int))) return -1;
         var wanted:Float = value;
         var i = from < 0 ? floats.length + from : (from >= floats.length ? floats.length - 1 : from);
         while (i >= 0) {
            if (floats[i] == wanted) return i;
            i--;
         }
         return -1;
      }
      if (ints != null) {
         var wanted:Int;
         if (isInt(value)) {
            wanted = value;
         } else if (Std.isOfType(value, Float)) {
            var f:Float = value;
            wanted = Std.int(f);
            if (wanted != f) return -1;
         } else {
            return -1;
         }
         var i = from < 0 ? ints.length + from : (from >= ints.length ? ints.length - 1 : from);
         while (i >= 0) {
            if (ints[i] == wanted) return i;
            i--;
         }
         return -1;
      }
      var i = from < 0 ? items.length + from : (from >= items.length ? items.length - 1 : from);
      while (i >= 0) {
         if (items[i] == value) return i;
         i--;
      }
      return -1;
   }

   public function join(separator:String = ","):String {
      var len = getLength();
      if (len == 0) return "";
      var buf = new StringBuf();
      if (floats != null) {
         for (i in 0...len) {
            if (i > 0) buf.add(separator);
            buf.add(floats[i]);
         }
         return buf.toString();
      }
      if (ints != null) {
         for (i in 0...len) {
            if (i > 0) buf.add(separator);
            buf.add(ints[i]);
         }
         return buf.toString();
      }
      for (i in 0...len) {
         if (i > 0) buf.add(separator);
         var item = items[i];
         buf.add(item == null ? "null" : Std.string(item));
      }
      return buf.toString();
   }

   public function reverse():AS3Vector {
      if (floats != null) floats.reverse();
      else if (ints != null) ints.reverse();
      else items.reverse();
      return this;
   }

   public function sort(compare:Dynamic):AS3Vector {
      if (floats != null) {
         if (Reflect.isFunction(compare)) {
            floats.sort(function(a:Float, b:Float):Int {
               var r:Float = compare(a, b);
               return r < 0 ? -1 : (r > 0 ? 1 : 0);
            });
         } else {
            var options:Int = compare == null ? 0 : Std.int(compare);
            var numeric = options & 16 != 0;
            var descending = options & 2 != 0;
            floats.sort(function(a:Float, b:Float):Int {
               var r = if (numeric) (a < b ? -1 : (a > b ? 1 : 0)) else {
                  var x = Std.string(a), y = Std.string(b);
                  x < y ? -1 : (x > y ? 1 : 0);
               };
               return descending ? -r : r;
            });
         }
         return this;
      }
      if (ints != null) {
         if (Reflect.isFunction(compare)) {
            ints.sort(function(a:Int, b:Int):Int {
               var r:Float = compare(boxInt(a), boxInt(b));
               return r < 0 ? -1 : (r > 0 ? 1 : 0);
            });
         } else {
            var options:Int = compare == null ? 0 : Std.int(compare);
            var numeric = options & 16 != 0;
            var descending = options & 2 != 0;
            ints.sort(function(a:Int, b:Int):Int {
               var r = if (numeric) (a < b ? -1 : (a > b ? 1 : 0)) else {
                  var x = Std.string(a), y = Std.string(b);
                  x < y ? -1 : (x > y ? 1 : 0);
               };
               return descending ? -r : r;
            });
         }
         return this;
      }
      if (Reflect.isFunction(compare)) {
         items.sort(function(a, b) {
            var r:Float = compare(a, b);
            return r < 0 ? -1 : (r > 0 ? 1 : 0);
         });
      } else {
         var options:Int = compare == null ? 0 : Std.int(compare);
         var numeric = options & 16 != 0;
         var caseless = options & 1 != 0;
         var descending = options & 2 != 0;
         items.sort(function(a, b) {
            var r = 0;
            if (numeric) {
               var x:Float = a;
               var y:Float = b;
               r = x < y ? -1 : (x > y ? 1 : 0);
            } else {
               var x = Std.string(a);
               var y = Std.string(b);
               if (caseless) {
                  x = x.toLowerCase();
                  y = y.toLowerCase();
               }
               r = x < y ? -1 : (x > y ? 1 : 0);
            }
            return descending ? -r : r;
         });
      }
      return this;
   }

   public function iterator():Iterator<Dynamic> {
      return new AS3VectorIterator(this);
   }

   public function keyValueIterator():KeyValueIterator<Int, Dynamic> {
      return new AS3VectorKeyValueIterator(this);
   }

   public function filter(callback:Dynamic, ?thisObject:Dynamic):AS3Vector {
      var len = getLength();
      var out = new AS3Vector(0, false, fill);
      for (i in 0...len) {
         var item = get(i);
         if (As3.toBoolValue(callback(item, i, this))) {
            out.push(item);
         }
      }
      return out;
   }

   public function map(callback:Dynamic, ?thisObject:Dynamic):AS3Vector {
      var len = getLength();
      var out = new AS3Vector(0, false, fill);
      for (i in 0...len) {
         out.push(callback(get(i), i, this));
      }
      return out;
   }

   public function forEach(callback:Dynamic, ?thisObject:Dynamic):Void {
      var len = getLength();
      for (i in 0...len) {
         callback(get(i), i, this);
      }
   }

   public function some(callback:Dynamic, ?thisObject:Dynamic):Bool {
      var len = getLength();
      for (i in 0...len) {
         if (As3.toBoolValue(callback(get(i), i, this))) {
            return true;
         }
      }
      return false;
   }

   public function every(callback:Dynamic, ?thisObject:Dynamic):Bool {
      var len = getLength();
      for (i in 0...len) {
         if (!As3.toBoolValue(callback(get(i), i, this))) {
            return false;
         }
      }
      return true;
   }

   public function toString():String {
      return join(",");
   }

   inline function clampIndex(index:Int):Int {
      var len = getLength();
      return index < 0 ? Std.int(Math.max(0, len + index)) : (index > len ? len : index);
   }

   inline function checkFixed():Void {
      if (fixed) {
         throw notFixed();
      }
   }

   function outOfRange(index:Int):Dynamic {
      return new openfl.errors.RangeError("Error #1125: The index " + index + " is out of range " + getLength()
         + ".");
   }

   function notFixed():Dynamic {
      return new openfl.errors.RangeError("Error #1126: Cannot change the length of a fixed Vector.");
   }
}

private class AS3VectorIterator {
   var vec:AS3Vector;
   var idx:Int = 0;

   public inline function new(vec:AS3Vector) {
      this.vec = vec;
   }

   public inline function hasNext():Bool {
      return idx < vec.getLength();
   }

   public inline function next():Dynamic {
      return vec.get(idx++);
   }
}

private class AS3VectorKeyValueIterator {
   var vec:AS3Vector;
   var idx:Int = 0;

   public inline function new(vec:AS3Vector) {
      this.vec = vec;
   }

   public inline function hasNext():Bool {
      return idx < vec.getLength();
   }

   public inline function next():{key:Int, value:Dynamic} {
      var k = idx++;
      return {key: k, value: vec.get(k)};
   }
}
