package port.engine.art;

class GpuFilters {
	var engine:h3d.Engine;
	var planeShader = new PlaneShader();
	var passShader = new PassShader();
	var blurPassShader = new BlurPassShader();
	var glowShader = new GlowShader();
	var matrixShader = new MatrixShader();
	var planeFx:h3d.pass.ScreenFx<PlaneShader>;
	var passFx:h3d.pass.ScreenFx<PassShader>;
	var blurPassFx:h3d.pass.ScreenFx<BlurPassShader>;
	var glowFx:h3d.pass.ScreenFx<GlowShader>;
	var matrixFx:h3d.pass.ScreenFx<MatrixShader>;
	var table:h3d.mat.Texture;
	var tableBytes = haxe.io.Bytes.alloc(256 * 4);

	static var matrices = Sys.getEnv("BH_PORT_GPU_MATRICES") != "0";

	public static var layers(default, null) = 0;
	public static var passes(default, null) = 0;

	public function new(engine:h3d.Engine) {
		this.engine = engine;
		planeFx = new h3d.pass.ScreenFx(planeShader);
		passFx = new h3d.pass.ScreenFx(passShader);
		blurPassFx = new h3d.pass.ScreenFx(blurPassShader);
		glowFx = new h3d.pass.ScreenFx(glowShader);
		matrixFx = new h3d.pass.ScreenFx(matrixShader);
		for (p in [planeFx.pass, passFx.pass, blurPassFx.pass, glowFx.pass, matrixFx.pass]) p.blend(One, Zero);
		table = new h3d.mat.Texture(256, 1);
		table.filter = Nearest;
	}

	static function quarters(blur:Float):Array<Int> {
		var weights = FilterMath.kernel(blur);
		var n = weights.length >> 1;
		if (n == 0) return [0, 1, 0];
		var inner = weights[1], end = weights[0];
		var blur4 = 4 / inner, q = end * 4 / inner;
		var den = Math.round(blur4), endQ = Math.round(q);
		return Math.abs(blur4 - den) < 1e-9 && Math.abs(q - endQ) < 1e-9 && den > 0 ? [n, den, endQ] : null;
	}

	public static function describe(f:flash.filters.BitmapFilter):String {
		if (Std.isOfType(f, flash.filters.GlowFilter)) {
			var g:flash.filters.GlowFilter = cast f;
			return "(" + g.blurX + "x" + g.blurY + " q" + g.quality + (quarters(g.blurX) == null || quarters(g.blurY) == null ? " not quarters" : "") + ")";
		}
		if (Std.isOfType(f, flash.filters.DropShadowFilter)) {
			var d:flash.filters.DropShadowFilter = cast f;
			return "(" + d.blurX + "x" + d.blurY + " q" + d.quality + " d" + d.distance + " a" + d.angle + (d.inner ? " inner" : "")
				+ (d.knockout ? " knockout" : "") + (d.hideObject ? " hide" : "") + ")";
		}
		if (Std.isOfType(f, flash.filters.BlurFilter)) {
			var b:flash.filters.BlurFilter = cast f;
			return "(" + b.blurX + "x" + b.blurY + " q" + b.quality + ")";
		}
		return "";
	}

	public static function supported(filters:Array<flash.filters.BitmapFilter>):Bool {
		for (f in filters) {
			var cls = Type.getClass(f);
			if (matrices && cls == flash.filters.ColorMatrixFilter
				&& matrixFits((cast f : flash.filters.ColorMatrixFilter).__values())) continue;
			if (cls == flash.filters.GlowFilter) {
				var g:flash.filters.GlowFilter = cast f;
				if (quarters(g.blurX) == null || quarters(g.blurY) == null) return false;
				continue;
			}
			if (cls == flash.filters.DropShadowFilter) {
				var d:flash.filters.DropShadowFilter = cast f;
				if (quarters(d.blurX) == null || quarters(d.blurY) == null) return false;
				continue;
			}
			if (cls == flash.filters.BlurFilter) {
				var b:flash.filters.BlurFilter = cast f;
				if (quarters(b.blurX) == null || quarters(b.blurY) == null) return false;
				continue;
			}
			return false;
		}
		return true;
	}

	public function apply(source:h3d.mat.Texture, w:Int, h:Int, filters:Array<flash.filters.BitmapFilter>,
			out:h3d.mat.Texture, borrow:(Int, Int) -> h3d.mat.Texture, ?giveBack:h3d.mat.Texture -> Void):Void {
		var a = borrow(w, h), b = borrow(w, h);
		var scratch = [a, b];
		var src = source;
		for (i in 0...filters.length) {
			var dest = i == filters.length - 1 ? out : borrow(w, h);
			if (dest != out) scratch.push(dest);
			var f = filters[i];
			if (Std.isOfType(f, flash.filters.ColorMatrixFilter))
				matrix(src, (cast f : flash.filters.ColorMatrixFilter).__values(), dest);
			else if (Std.isOfType(f, flash.filters.BlurFilter))
				blur(src, w, h, cast f, a, b, dest);
			else if (Std.isOfType(f, flash.filters.DropShadowFilter))
				dropShadow(src, w, h, cast f, a, b, dest);
			else
				glow(src, w, h, cast f, a, b, dest);
			src = dest;
		}
		if (giveBack != null) for (t in scratch) giveBack(t);
		layers++;
	}

	function render<T:h3d.shader.ScreenShader>(fx:h3d.pass.ScreenFx<T>, target:h3d.mat.Texture):Void {
		engine.pushTarget(target);
		fx.render();
		engine.popTarget();
	}

	function matrix(src:h3d.mat.Texture, m:Array<Float>, dest:h3d.mat.Texture):Void {
		src.filter = Nearest;
		var q = FilterMath.fixedMatrix(m);
		var hi = [for (v in q) Math.ffloor(v / 256)];
		var lo = [for (i in 0...20) q[i] - hi[i] * 256];
		var sh = matrixShader;
		sh.source = src;
		for (part in 0...2) {
			var v = part == 0 ? hi : lo;
			(part == 0 ? sh.hiR : sh.loR).set(v[0], v[1], v[2], v[3]);
			(part == 0 ? sh.hiG : sh.loG).set(v[5], v[6], v[7], v[8]);
			(part == 0 ? sh.hiB : sh.loB).set(v[10], v[11], v[12], v[13]);
			(part == 0 ? sh.hiA : sh.loA).set(v[15], v[16], v[17], v[18]);
			(part == 0 ? sh.hiOff : sh.loOff).set(v[4], v[9], v[14], v[19]);
		}
		render(matrixFx, dest);
	}

	static function matrixFits(m:Array<Float>):Bool {
		for (i in 0...20) if (Math.abs(m[i]) > (i % 5 == 4 ? 4096 : 16)) return false;
		return true;
	}

	function blur(src:h3d.mat.Texture, w:Int, h:Int, bf:flash.filters.BlurFilter, a:h3d.mat.Texture, b:h3d.mat.Texture,
			dest:h3d.mat.Texture):Void {
		src.filter = Nearest;
		a.filter = Nearest;
		b.filter = Nearest;
		dest.filter = Nearest;
		var kx = quarters(bf.blurX);
		var ky = quarters(bf.blurY);
		var qCount = bf.quality < 1 ? 0 : bf.quality;
		var totalPasses = (kx[0] > 0 ? qCount : 0) + (ky[0] > 0 ? qCount : 0);
		blurPassShader.size.set(w, h);
		if (totalPasses == 0) {
			blurPassShader.N = 0;
			blurPassShader.den = 4;
			blurPassShader.endQ = 0;
			blurPassShader.dir.set(1, 0);
			blurPassShader.clampAlpha = true;
			blurPassShader.source = src;
			render(blurPassFx, dest);
			passes++;
			return;
		}
		var cur = src;
		var done = 0;
		for (horizontal in [true, false]) {
			var k = horizontal ? kx : ky;
			if (k[0] == 0) continue;
			blurPassShader.N = k[0];
			blurPassShader.den = k[1];
			blurPassShader.endQ = k[2];
			blurPassShader.dir.set(horizontal ? 1 : 0, horizontal ? 0 : 1);
			for (_ in 0...qCount) {
				done++;
				var isLast = done == totalPasses;
				var target = isLast ? dest : (cur == a ? b : a);
				blurPassShader.clampAlpha = isLast;
				blurPassShader.source = cur;
				render(blurPassFx, target);
				cur = target;
				passes++;
			}
		}
	}

	function dropShadow(src:h3d.mat.Texture, w:Int, h:Int, d:flash.filters.DropShadowFilter, a:h3d.mat.Texture, b:h3d.mat.Texture,
			dest:h3d.mat.Texture):Void {
		var off = FilterMath.shadowOffset(d);
		glowCore(src, w, h, d.color, d.alpha, d.blurX, d.blurY, d.strength, d.quality, d.inner, d.knockout,
			off[0], off[1], d.hideObject, a, b, dest);
	}

	function glow(src:h3d.mat.Texture, w:Int, h:Int, g:flash.filters.GlowFilter, a:h3d.mat.Texture, b:h3d.mat.Texture,
			dest:h3d.mat.Texture):Void {
		glowCore(src, w, h, g.color, g.alpha, g.blurX, g.blurY, g.strength, g.quality, g.inner, g.knockout,
			0.0, 0.0, false, a, b, dest);
	}

	function glowCore(src:h3d.mat.Texture, w:Int, h:Int, color:Int, alpha:Float, blurX:Float, blurY:Float,
			strength:Float, quality:Int, inner:Bool, knockout:Bool, offsetX:Float, offsetY:Float, hideObject:Bool,
			a:h3d.mat.Texture, b:h3d.mat.Texture, dest:h3d.mat.Texture):Void {
		src.filter = Nearest;
		a.filter = Nearest;
		b.filter = Nearest;
		dest.filter = Nearest;
		planeShader.source = src;
		planeShader.inner = inner;
		render(planeFx, a);
		var cur = a, other = b;
		passShader.size.set(w, h);
		for (horizontal in [true, false]) {
			var k = quarters(horizontal ? blurX : blurY);
			if (k[0] == 0) continue;
			passShader.N = k[0];
			passShader.den = k[1];
			passShader.endQ = k[2];
			passShader.dir.set(horizontal ? 1 : 0, horizontal ? 0 : 1);
			for (q in 0...quality) {
				passShader.source = cur;
				render(passFx, other);
				var t = cur;
				cur = other;
				other = t;
				passes++;
			}
		}
		var alpha8 = Std.int(alpha * 255);
		for (v in 0...256) {
			var ga = Std.int((Std.int(Math.min(255, v * strength)) * alpha8 + 127) / 255);
			tableBytes.setInt32(v * 4, ga | 0xFF000000);
		}
		table.uploadPixels(new hxd.Pixels(256, 1, tableBytes, RGBA));
		glowShader.source = src;
		glowShader.plane = cur;
		glowShader.table = table;
		glowShader.color.set((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF);
		glowShader.inner = inner;
		glowShader.knockout = knockout;
		glowShader.hideObject = hideObject;
		var hasShift = offsetX != 0 || offsetY != 0;
		glowShader.shifted = hasShift;
		if (hasShift) {
			var ix = Math.floor(offsetX), iy = Math.floor(offsetY);
			glowShader.shiftInt.set(ix, iy);
			glowShader.shiftFrac.set(offsetX - ix, offsetY - iy);
			glowShader.size.set(w, h);
		}
		render(glowFx, dest);
	}
}

private class PlaneShader extends h3d.shader.ScreenShader {
	static var SRC = {
		@param var source : Sampler2D;
		@const var inner : Bool;
		function fragment() {
			var v = floor(source.get(calculatedUV).a * 255.0 + 0.5);
			if( inner ) v = 255.0 - v;
			pixelColor = vec4(v / 255.0, 0, 0, 1);
		}
	};
}

private class PassShader extends h3d.shader.ScreenShader {
	static var SRC = {
		@param var source : Sampler2D;
		@param var size : Vec2;
		@param var dir : Vec2;
		@const var N : Int;
		@param var den : Float;
		@param var endQ : Float;
		function value(p : Vec2) : Float {
			var v = floor(source.get(p / size).r * 255.0 + 0.5);
			return (p.x > 0.0 && p.y > 0.0 && p.x < size.x && p.y < size.y) ? v : 0.0;
		}
		function idiv(a : Float, d : Float) : Float {
			var q = floor(a / d);
			if( q * d > a ) q -= 1.0;
			if( (q + 1.0) * d <= a ) q += 1.0;
			return q;
		}
		function fragment() {
			var p = floor(calculatedUV * size) + vec2(0.5);
			var sum = 0.0;
			@unroll for( k in -N + 1...N ) sum += value(p + dir * float(k));
			var ends = value(p - dir * float(N)) + value(p + dir * float(N));
			pixelColor = vec4(idiv(sum * 4.0 + ends * endQ, den) / 255.0, 0, 0, 1);
		}
	};
}

private class BlurPassShader extends h3d.shader.ScreenShader {
	static var SRC = {
		@param var source : Sampler2D;
		@param var size : Vec2;
		@param var dir : Vec2;
		@const var N : Int;
		@const var clampAlpha : Bool;
		@param var den : Float;
		@param var endQ : Float;
		function value(p : Vec2) : Vec4 {
			var v = floor(source.get(p / size) * 255.0 + vec4(0.5));
			return (p.x > 0.0 && p.y > 0.0 && p.x < size.x && p.y < size.y) ? v : vec4(0.0);
		}
		function idiv(a : Float, d : Float) : Float {
			var q = floor(a / d);
			if( q * d > a ) q -= 1.0;
			if( (q + 1.0) * d <= a ) q += 1.0;
			return q;
		}
		function fragment() {
			var p = floor(calculatedUV * size) + vec2(0.5);
			var c = vec4(0.0);
			if( N == 0 ) {
				c = value(p);
			} else {
				var sum = vec4(0.0);
				@unroll for( k in -N + 1...N ) sum += value(p + dir * float(k));
				var ends = value(p - dir * float(N)) + value(p + dir * float(N));
				var num = sum * 4.0 + ends * endQ;
				c = vec4(idiv(num.r, den), idiv(num.g, den), idiv(num.b, den), idiv(num.a, den));
			}
			if( clampAlpha ) {
				c = vec4(min(c.r, c.a), min(c.g, c.a), min(c.b, c.a), c.a);
			}
			pixelColor = c / 255.0;
		}
	};
}

private class GlowShader extends h3d.shader.ScreenShader {
	static var SRC = {
		@param var source : Sampler2D;
		@param var plane : Sampler2D;
		@param var table : Sampler2D;
		@param var color : Vec3;
		@param var size : Vec2;
		@param var shiftInt : Vec2;
		@param var shiftFrac : Vec2;
		@const var inner : Bool;
		@const var knockout : Bool;
		@const var hideObject : Bool;
		@const var shifted : Bool;
		function idiv(a : Float, d : Float) : Float {
			var q = floor(a / d);
			if( q * d > a ) q -= 1.0;
			if( (q + 1.0) * d <= a ) q += 1.0;
			return q;
		}
		function premul(c : Float, a : Float) : Float {
			return idiv(c * a + 127.0, 255.0);
		}
		function samplePlane(px : Float, py : Float) : Float {
			var inside = px >= 0.0 && py >= 0.0 && px < size.x && py < size.y;
			var v = floor(plane.get(vec2(px + 0.5, py + 0.5) / size).r * 255.0 + 0.5);
			return inside ? v : 0.0;
		}
		function fragment() {
			var s = floor(source.get(calculatedUV) * 255.0 + vec4(0.5));
			var pv = 0.0;
			if( shifted ) {
				var p = floor(calculatedUV * size);
				var sx = p.x - shiftInt.x;
				var sy = p.y - shiftInt.y;
				var fx = shiftFrac.x;
				var fy = shiftFrac.y;
				var v = samplePlane(sx, sy) * (1.0 - fx) * (1.0 - fy)
					+ samplePlane(sx - 1.0, sy) * fx * (1.0 - fy)
					+ samplePlane(sx, sy - 1.0) * (1.0 - fx) * fy
					+ samplePlane(sx - 1.0, sy - 1.0) * fx * fy;
				pv = clamp(floor(v + 1e-5), 0.0, 255.0);
			} else {
				pv = floor(plane.get(calculatedUV).r * 255.0 + 0.5);
			}
			var ga = floor(table.get(vec2((pv + 0.5) / 256.0, 0.5)).r * 255.0 + 0.5);
			var sa = s.a;
			var oa = 0.0;
			var orr = 0.0;
			var og = 0.0;
			var ob = 0.0;
			if( inner ) {
				if( knockout ) {
					oa = idiv(ga * sa + 127.0, 255.0);
					orr = premul(color.r, oa);
					og = premul(color.g, oa);
					ob = premul(color.b, oa);
				} else {
					var inv = 255.0 - ga;
					oa = sa;
					orr = idiv(premul(color.r, sa) * ga + s.r * inv + 127.0, 255.0);
					og = idiv(premul(color.g, sa) * ga + s.g * inv + 127.0, 255.0);
					ob = idiv(premul(color.b, sa) * ga + s.b * inv + 127.0, 255.0);
				}
			} else if( knockout ) {
				var gk = idiv(ga * (255.0 - sa) + 127.0, 255.0);
				oa = gk;
				orr = premul(color.r, gk);
				og = premul(color.g, gk);
				ob = premul(color.b, gk);
			} else if( hideObject ) {
				oa = ga;
				orr = premul(color.r, ga);
				og = premul(color.g, ga);
				ob = premul(color.b, ga);
			} else {
				var inv = 256.0 - sa;
				oa = sa + floor(ga * inv / 256.0);
				orr = s.r + floor(premul(color.r, ga) * inv / 256.0);
				og = s.g + floor(premul(color.g, ga) * inv / 256.0);
				ob = s.b + floor(premul(color.b, ga) * inv / 256.0);
			}
			oa = min(oa, 255.0);
			pixelColor = vec4(min(orr, oa), min(og, oa), min(ob, oa), oa) / 255.0;
		}
	};
}

private class MatrixShader extends h3d.shader.ScreenShader {
	static var SRC = {
		@param var source : Sampler2D;
		@param var hiR : Vec4;
		@param var hiG : Vec4;
		@param var hiB : Vec4;
		@param var hiA : Vec4;
		@param var hiOff : Vec4;
		@param var loR : Vec4;
		@param var loG : Vec4;
		@param var loB : Vec4;
		@param var loA : Vec4;
		@param var loOff : Vec4;
		function idiv(a : Float, d : Float) : Float {
			var q = floor(a / d);
			if( q * d > a ) q -= 1.0;
			if( (q + 1.0) * d <= a ) q += 1.0;
			return q;
		}
		function unpremul(c : Float, a : Float) : Float {
			return a == 0.0 ? 0.0 : min(255.0, idiv(c * 255.0 + floor(a * 0.5), a));
		}
		function premul(c : Float, a : Float) : Float {
			return idiv(c * a + 127.0, 255.0);
		}
		function row(hi : Vec4, lo : Vec4, hiOff : Float, loOff : Float, c : Vec4) : Float {
			var h = hi.x * c.x + hi.y * c.y + hi.z * c.z + hi.w * c.w + hiOff;
			var l = lo.x * c.x + lo.y * c.y + lo.z * c.z + lo.w * c.w + loOff;
			var u = h + floor(l / 256.0);
			return clamp(floor(u / 256.0), 0.0, 255.0);
		}
		function fragment() {
			var s = floor(source.get(calculatedUV) * 255.0 + vec4(0.5));
			var a = s.a;
			var c = vec4(unpremul(s.r, a), unpremul(s.g, a), unpremul(s.b, a), a);
			var na = row(hiA, loA, hiOff.w, loOff.w, c);
			var nr = premul(row(hiR, loR, hiOff.x, loOff.x, c), na);
			var ng = premul(row(hiG, loG, hiOff.y, loOff.y, c), na);
			var nb = premul(row(hiB, loB, hiOff.z, loOff.z, c), na);
			pixelColor = vec4(nr, ng, nb, na) / 255.0;
		}
	};
}
