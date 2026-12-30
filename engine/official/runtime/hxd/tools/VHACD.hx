package hxd.tools;

#if (hl && hl_ver >= version("1.15.0"))
enum abstract FillMode(Int) {
	var FLOOD_FILL = 0;
	var SURFACE_ONLY = 1;
	var RAYCAST_FILL = 2;
}

abstract Pointer(haxe.Int64) from haxe.Int64 to haxe.Int64 {}

@:struct class Parameters {
	var _unused0 : Pointer = haxe.Int64.make(0, 0);
	var _unused1 : Pointer = haxe.Int64.make(0, 0);
	var _unused2 : Pointer = haxe.Int64.make(0, 0);
	public var maxConvexHulls : Int = 64;
	public var maxResolution : Int = 400000;
	public var minimumVolumePercentErrorAllowed : Float = 1;
	public var maxRecursionDepth : Int = 10;
	public var shrinkWrap : Bool = true;
	public var fillMode : FillMode = FLOOD_FILL;
	public var maxNumVerticesPerCH : Int = 64;
	public var asyncACD : Bool = false;
	public var minEdgeLength : Int = 2;
	public var findBestPlane : Bool = false;
	public function new() {}
}

@:struct class ConvexHull {
	public var points : hl.Bytes;
	public var triangles : hl.Bytes;
	public var pointCount : Int;
	public var triangleCount : Int;
	public var volume : Float;
	public var centerX : Float;
	public var centerY : Float;
	public var centerZ : Float;
	public var meshId : Int;
	public var boundsMinX : Float;
	public var boundsMinY : Float;
	public var boundsMinZ : Float;
	public var boundsMaxX : Float;
	public var boundsMaxY : Float;
	public var boundsMaxZ : Float;
	public function new() {}
}

/** Stubbed out in DopamineBH: 3D convex decomposition is unused by Brawlhalla and drops ~380 KB of C++ code. */
class VHACD {
	public function new() {}
	public function compute(points:hl.Bytes, countPoints:Int, triangles:hl.Bytes, countTriangle:Int, params:Parameters):Bool return false;
	public function getConvexHullCount():Int return 0;
	public function getConvexHull(index:Int, convexHull:ConvexHull):Bool return false;
	public function clean():Void {}
	public function release():Void {}
}
#end
