package port.engine;

import flash.display3D.Context3D;
import flash.display3D.Context3DBlendFactor;
import flash.display3D.Context3DTriangleFace;
import flash.display3D.IndexBuffer3D;
import flash.display3D.VertexBuffer3D;
import port.engine.agal.AgalHxsl;
import port.engine.agal.AgalProgram;

class GpuStage3D implements Stage3DBackend {
	public var draws(default, null) = 0;
	public var skipped(default, null) = 0;
	public var lastSkip(default, null):String = null;
	public var clearedBackbuffer(default, null) = false;
	static var trace = Sys.getEnv("BH_PORT_GPU_TRACE") == "1";
	public static var residentUploads(default, null) = 0;

	var engine:h3d.Engine;
	var output = new h3d.pass.OutputShader();
	var context = @:privateAccess new h3d.impl.RenderContext();
	var pass = new h3d.mat.Pass("stage3d");
	var programs = new Map<flash.display3D.Program3D, ProgramCache>();
	var vertexBuffers = new Map<VertexBuffer3D, Map<String, GpuBuffer>>();
	var indexBuffers = new Map<IndexBuffer3D, {indexes:h3d.Indexes, version:Int}>();
	var textures = new Map<flash.display3D.textures.TextureBase, {texture:h3d.mat.Texture, version:Int}>();
	var vertexUpload = new hxd.FloatBuffer();
	var indexUpload = new hxd.IndexBuffer();
	var lastIndexSource:IndexBuffer3D = null;
	var lastIndexEntry:{indexes:h3d.Indexes, version:Int} = null;
	var lastProgramSource:flash.display3D.Program3D = null;
	var lastProgramCache:ProgramCache = null;

	public function beginFrame():Void {
		clearedBackbuffer = false;
	}

	static inline function usePacked4444(format:String):Bool {
		#if hlsdl
		return format == "bgraPacked4444";
		#else
		return false;
		#end
	}

	static var current:GpuStage3D;

	public static function census():String {
		var g = current;
		if (g == null) return "stage3d off";
		var count = (m:Iterator<Dynamic>) -> {
			var n = 0;
			for (_ in m) n++;
			n;
		};
		return "stage3d textures " + count(g.textures.keys()) + ", free targets " + g.freeTargets.count + ", vertex buffers "
			+ count(g.vertexBuffers.keys()) + ", index buffers " + count(g.indexBuffers.keys());
	}

	public function new(engine:h3d.Engine) {
		this.engine = engine;
		current = this;
		flash.display3D.textures.RectangleTexture.gpuUpload = uploadResident;
		flash.display3D.textures.TextureBase.onDispose = released;
		VertexBuffer3D.onDispose = vertexReleased;
		IndexBuffer3D.onDispose = indexReleased;
		pass.culling = None;
		pass.depth(false, Always);
	}

	public function clear(c:Context3D, red:Float, green:Float, blue:Float, alpha:Float, depth:Float, stencil:Int):Void {
		if (trace && draws < 40) HeapsMain.log("stage3d: clear");
		inline function byte(v:Float):Int return Std.int(Math.max(0, Math.min(1, v)) * 255 + 0.5);
		var curTarget = engine.getCurrentTarget();
		if (curTarget == null) clearedBackbuffer = true;
		engine.clear((byte(alpha) << 24) | (byte(red) << 16) | (byte(green) << 8) | byte(blue), curTarget != null ? depth : null, curTarget != null ? stencil : null);
	}

	public function present(c:Context3D):Void {
		if (trace && draws < 40) HeapsMain.log("stage3d: present");
	}

	public function capture(c:Context3D, destination:flash.display.BitmapData):Void {
		var target = engine.getCurrentTarget();
		if (target == null) {
			HeapsMain.log("stage3d: drawToBitmapData outside a render target: nothing copied");
			return;
		}
		var pixels = target.capturePixels();
		pixels.convert(BGRA);
		copyInto(pixels.bytes, pixels.width, pixels.height, destination);
	}

	public static function copyInto(src:haxe.io.Bytes, width:Int, height:Int, dest:flash.display.BitmapData):Void {
		var w = Std.int(Math.min(width, dest.width)), h = Std.int(Math.min(height, dest.height));
		if (w <= 0 || h <= 0) return;
		var out = dest.pixels;
		for (y in 0...h) out.blit(y * dest.width * 4, src, y * width * 4, w * 4);
		if (!dest.transparent)
			for (y in 0...h) for (x in 0...w) {
				var at = (y * dest.width + x) * 4;
				out.set(at + 3, 0xFF);
			}
	}

	function skip(why:String):Void {
		skipped++;
		if (lastSkip != why) {
			lastSkip = why;
			HeapsMain.log("stage3d: draw skipped: " + why);
		}
	}

	public function drawTriangles(c:Context3D, indexBuffer:IndexBuffer3D, firstIndex:Int, numTriangles:Int):Void {
		var program = c.program;
		if (program == null || program.vertexAgal == null) return skip("no program");
		var cache = program == lastProgramSource ? lastProgramCache : programs.get(program);
		if (cache == null) {
			try {
				cache = new ProgramCache(new AgalProgram(program.vertexAgal), new AgalProgram(program.fragmentAgal));
			} catch (e:Dynamic) {
				return skip("AGAL " + Std.string(e));
			}
			programs.set(program, cache);
		}
		lastProgramSource = program;
		lastProgramCache = cache;
		var attributes = cache.attributes;
		var buffer:VertexBuffer3D = null;
		var same = cache.lastKey != null && cache.lastFormats.length == attributes;
		for (i in 0...attributes) {
			var s = c.streams[i];
			if (s == null) return skip("attribute va" + i + " not bound");
			if (buffer == null) buffer = s.buffer else if (buffer != s.buffer) return skip("streams from several buffers");
			if (same && ((s.format : String) != cache.lastFormats[i] || s.offset != cache.lastOffsets[i])) same = false;
		}
		if (buffer == null || buffer.data == null) return skip("no vertex buffer");
		if (!same) {
			var formats:Array<String> = [];
			var offsets:Array<Int> = [];
			for (i in 0...attributes) {
				var s = c.streams[i];
				formats.push((s.format : String));
				offsets.push(s.offset);
			}
			cache.lastFormats = formats;
			cache.lastOffsets = offsets;
			cache.lastKey = formats.join(",") + "@" + offsets.join(",");
			cache.lastShader = cache.shaders.get(cache.lastKey);
			cache.lastList = cache.lists.get(cache.lastKey);
			cache.lastListKey = cache.lastKey;
			cache.lastGpuVertexSource = null;
			cache.lastGpuBuffer = null;
		}
		var formats = cache.lastFormats, offsets = cache.lastOffsets;
		var key = cache.lastKey;
		var shader = cache.lastShader;
		if (shader == null) {
			try {
				shader = new hxsl.DynamicShader(AgalHxsl.build(cache.vertex, cache.fragment, formats));
			} catch (e:Dynamic) {
				return skip("translation: " + Std.string(e));
			}
			cache.shaders.set(key, shader);
			var newList = new hxsl.ShaderList(shader);
			cache.lists.set(key, newList);
			cache.lastShader = shader;
			cache.lastList = newList;
			cache.lastListKey = key;
		}
		var flip = engine.driver.hasFeature(BottomLeftCoords) && engine.getCurrentTarget() != null ? -1.0 : 1.0;
		shader.setVariable("flipY", flip);
		shader.setVariable("vc", constants(c.vertexConstants, cache.vcCount, cache.vc));
		shader.setVariable("fc", constants(c.fragmentConstants, cache.fcCount, cache.fc));
		for (s in cache.samplers) {
			var source = c.textures[s.index];
			if (source == null) return skip("fs" + s.index + " not bound");
			var texture = texture(source);
			texture.filter = s.filter == 1 ? Linear : Nearest;
			texture.wrap = s.wrap == 1 ? Repeat : Clamp;
			texture.mipMap = None;
			shader.setVariable(s.name, texture);
		}
		if (trace && draws < 40) HeapsMain.log("stage3d: draw " + draws + ": layout " + key + " of " + buffer.data32PerVertex
			+ " floats x " + buffer.numVertices + " vertices, indexes " + indexBuffer.numIndices + " from " + firstIndex
			+ " triangles " + numTriangles + ", textures " + [for (t in c.textures) if (t != null) t.width + "x" + t.height]);
		if (trace && draws < 2) HeapsMain.log("stage3d: vc " + [for (i in 0...20) Math.round(c.vertexConstants[i] * 1000) / 1000]
			+ " fc " + [for (i in 0...16) Math.round(c.fragmentConstants[i] * 1000) / 1000] + " vertices "
			+ [for (i in 0...buffer.data.length) Math.round(buffer.data[i] * 1000) / 1000] + " indexes "
			+ [for (i in 0...indexBuffer.numIndices) indexBuffer.data[i]] + "
" + cache.vertex + "
" + cache.fragment);
		var gpu = vertexBuffer(cache, buffer, key, formats, offsets);
		var indexes = indexBuffer3D(indexBuffer);
		pass.blend(blend(c.blend.source), blend(c.blend.destination));
		pass.culling = switch (c.culling) {
			case Context3DTriangleFace.BACK: flip < 0 ? Front : Back;
			case Context3DTriangleFace.FRONT: flip < 0 ? Back : Front;
			case Context3DTriangleFace.FRONT_AND_BACK: Both;
			default: None;
		};
		var list = cache.lastList;
		if (list == null || cache.lastListKey != key) {
			list = cache.lastList = cache.lists.get(key);
			cache.lastListKey = key;
		}
		var rt = cache.lastRtKey == key ? cache.lastRt : cache.runtimeShaders.get(key);
		if (rt == null) {
			rt = output.compileShaders(context.globals, list);
			cache.runtimeShaders.set(key, rt);
			cache.lastRtKey = key;
			cache.lastRt = rt;
		}
		if (trace && draws == 0) {
			HeapsMain.log("stage3d: AGAL vertex " + program.vertexAgal.toHex() + " fragment " + program.fragmentAgal.toHex());
			#if hldx
			HeapsMain.log("stage3d: HLSL\n" + new hxsl.HlslOut().run(rt.vertex.data) + "\n" + new hxsl.HlslOut().run(rt.fragment.data));
			#end
		}
		engine.selectMaterial(pass);
		engine.selectShader(rt);
		var buffers = context.shaderBuffers;
		buffers.grow(rt);
		context.fillParams(buffers, rt, list);
		engine.uploadShaderBuffers(buffers, Params);
		engine.uploadShaderBuffers(buffers, Textures);
		if (firstIndex % 3 == 0) {
			engine.renderIndexed(gpu, indexes, Std.int(firstIndex / 3), numTriangles);
		} else {
			if (@:privateAccess engine.selectBuffer(gpu)) engine.driver.draw(indexes, firstIndex, numTriangles);
		}
		if (trace && draws < 4) HeapsMain.log("stage3d: draw " + draws + " made");
		draws++;
	}

	static function constants(source:haxe.ds.Vector<Float>, count:Int, into:Array<h3d.Vector4>):Array<h3d.Vector4> {
		while (into.length < count) into.push(new h3d.Vector4());
		for (i in 0...count) into[i].set(source[i * 4], source[i * 4 + 1], source[i * 4 + 2], source[i * 4 + 3]);
		return into;
	}

	static function blend(f:Context3DBlendFactor):h3d.mat.Data.Blend {
		return switch (f) {
			case Context3DBlendFactor.ZERO: Zero;
			case Context3DBlendFactor.ONE: One;
			case Context3DBlendFactor.SOURCE_ALPHA: SrcAlpha;
			case Context3DBlendFactor.SOURCE_COLOR: SrcColor;
			case Context3DBlendFactor.DESTINATION_ALPHA: DstAlpha;
			case Context3DBlendFactor.DESTINATION_COLOR: DstColor;
			case Context3DBlendFactor.ONE_MINUS_SOURCE_ALPHA: OneMinusSrcAlpha;
			case Context3DBlendFactor.ONE_MINUS_SOURCE_COLOR: OneMinusSrcColor;
			case Context3DBlendFactor.ONE_MINUS_DESTINATION_ALPHA: OneMinusDstAlpha;
			case Context3DBlendFactor.ONE_MINUS_DESTINATION_COLOR: OneMinusDstColor;
			default: One;
		}
	}

	function vertexBuffer(cache:ProgramCache, buffer:VertexBuffer3D, key:String, formats:Array<String>, offsets:Array<Int>):h3d.Buffer {
		var gpu:GpuBuffer = null;
		if (cache.lastGpuVertexSource == buffer && cache.lastGpuBuffer != null) {
			gpu = cache.lastGpuBuffer;
		} else {
			var layouts = vertexBuffers.get(buffer);
			if (layouts == null) vertexBuffers.set(buffer, layouts = new Map());
			gpu = layouts.get(key);
			if (gpu == null) {
				var fmtKey = key + ":" + buffer.data32PerVertex;
				var bufFormat = cache.bufferFormats.get(fmtKey);
				if (bufFormat == null) {
					var order = [for (i in 0...formats.length) i];
					order.sort((a, b) -> offsets[a] - offsets[b]);
					var inputs:Array<hxd.BufferFormat.BufferInput> = [];
					var at = 0, pad = 0;
					function padding(n:Int) {
						while (n > 0) {
							var take = n >= 4 ? 4 : n;
							inputs.push(new hxd.BufferFormat.BufferInput("pad" + pad++, size(take)));
							n -= take;
						}
					}
					for (i in order) {
						if (offsets[i] < at) throw "stage3d: overlapping attributes";
						padding(offsets[i] - at);
						var floats = Std.parseInt(formats[i].substr(5));
						inputs.push(new hxd.BufferFormat.BufferInput("va" + i, size(floats)));
						at = offsets[i] + floats;
					}
					padding(buffer.data32PerVertex - at);
					bufFormat = hxd.BufferFormat.make(inputs);
					cache.bufferFormats.set(fmtKey, bufFormat);
				}
				gpu = new GpuBuffer(new h3d.Buffer(buffer.numVertices, bufFormat, [Dynamic]));
				layouts.set(key, gpu);
			}
			cache.lastGpuVertexSource = buffer;
			cache.lastGpuBuffer = gpu;
		}
		if (gpu.version != buffer.version) {
			var n = buffer.data.length;
			if (vertexUpload.length < n) vertexUpload.grow(n);
			for (i in 0...n) vertexUpload[i] = buffer.data[i];
			UploadStats.add("stage3d vertices", n * 4.0);
			gpu.buffer.uploadFloats(vertexUpload, 0, buffer.numVertices);
			gpu.version = buffer.version;
		}
		return gpu.buffer;
	}

	static function size(floats:Int):hxd.BufferFormat.InputFormat {
		return switch (floats) {
			case 1: DFloat;
			case 2: DVec2;
			case 3: DVec3;
			default: DVec4;
		}
	}

	function indexBuffer3D(buffer:IndexBuffer3D):h3d.Indexes {
		var entry = buffer == lastIndexSource ? lastIndexEntry : indexBuffers.get(buffer);
		if (entry == null) {
			entry = {indexes: new h3d.Indexes(buffer.numIndices), version: -1};
			indexBuffers.set(buffer, entry);
		}
		lastIndexSource = buffer;
		lastIndexEntry = entry;
		if (entry.version != buffer.version) {
			var n = buffer.numIndices;
			if (indexUpload.length < n) indexUpload.grow(n);
			for (i in 0...n) indexUpload[i] = buffer.data[i];
			UploadStats.add("stage3d indexes", n * 2.0);
			entry.indexes.uploadIndexes(indexUpload, 0, n);
			entry.version = buffer.version;
		}
		return entry.indexes;
	}

	var freeTargets = new port.engine.art.TexturePool(64, 64);
	var freePackedTargets = new port.engine.art.TexturePool(64, 64);
	public static var targetsReused(default, null) = 0;

	function targetTexture(w:Int, h:Int, packed:Bool = false):h3d.mat.Texture {
		var pool = packed ? freePackedTargets : freeTargets;
		var kept = pool.take(w, h);
		if (kept != null) {
			targetsReused++;
			return kept;
		}
		if (packed) {
			var t = new h3d.mat.Texture(w, h, [Target, NoAlloc], RGBA);
			t.portPacked4444 = true;
			t.alloc();
			return t;
		}
		return new h3d.mat.Texture(w, h, [Target], RGBA);
	}

	function recycle(t:h3d.mat.Texture):Void {
		if (!t.flags.has(Target) || t.format != RGBA || t.isDisposed()) {
			t.dispose();
			return;
		}
		if (t.portPacked4444) freePackedTargets.put(t) else freeTargets.put(t);
	}

	function vertexReleased(buffer:VertexBuffer3D):Void {
		if (lastProgramCache != null && lastProgramCache.lastGpuVertexSource == buffer) {
			lastProgramCache.lastGpuVertexSource = null;
			lastProgramCache.lastGpuBuffer = null;
		}
		for (c in programs) if (c.lastGpuVertexSource == buffer) {
			c.lastGpuVertexSource = null;
			c.lastGpuBuffer = null;
		}
		var layouts = vertexBuffers.get(buffer);
		if (layouts == null) return;
		for (gpu in layouts) gpu.buffer.dispose();
		vertexBuffers.remove(buffer);
	}

	function indexReleased(buffer:IndexBuffer3D):Void {
		if (lastIndexSource == buffer) {
			lastIndexSource = null;
			lastIndexEntry = null;
		}
		var entry = indexBuffers.get(buffer);
		if (entry == null) return;
		entry.indexes.dispose();
		indexBuffers.remove(buffer);
	}

	function released(source:flash.display3D.textures.TextureBase):Void {
		var entry = textures.get(source);
		if (entry != null) {
			recycle(entry.texture);
			textures.remove(source);
		}
		if (Std.isOfType(source, flash.display3D.textures.RectangleTexture)) {
			var snapshot = (cast source : flash.display3D.textures.RectangleTexture).source;
			if (snapshot != null) snapshot.dispose();
		}
	}

	function uploadResident(r:flash.display3D.textures.RectangleTexture, bitmap:flash.display.BitmapData):Bool {
		if (!port.engine.art.GpuBitmaps.ready()) return false;
		var packed = usePacked4444(r.format);
		var entry = textures.get(r);
		if (entry == null || entry.texture.width != r.width || entry.texture.height != r.height
			|| entry.texture.portPacked4444 != packed) {
			if (entry != null) recycle(entry.texture);
			entry = {texture: targetTexture(r.width, r.height, packed), version: -1};
			textures.set(r, entry);
		}
		return copyResident(r, bitmap, entry);
	}

	function copyResident(source:flash.display3D.textures.TextureBase, bitmap:flash.display.BitmapData,
			entry:{texture:h3d.mat.Texture, version:Int}):Bool {
		if (bitmap.width < source.width || bitmap.height < source.height) return false;
		if (!entry.texture.flags.has(Target)) {
			entry.texture.dispose();
			entry.texture = targetTexture(source.width, source.height, usePacked4444(source.format));
		}
		port.engine.art.GpuBitmaps.region(bitmap.__gpu, entry.texture, source.width / bitmap.width,
			source.height / bitmap.height);
		entry.version = source.version;
		residentUploads++;
		return true;
	}

	function texture(source:flash.display3D.textures.TextureBase):h3d.mat.Texture {
		var packed = usePacked4444(source.format);
		var entry = textures.get(source);
		if (entry == null || entry.texture.width != source.width || entry.texture.height != source.height) {
			if (entry != null) entry.texture.dispose();
			var tex:h3d.mat.Texture;
			if (packed) {
				tex = new h3d.mat.Texture(source.width, source.height, [NoAlloc], RGBA);
				tex.portPacked4444 = true;
				tex.alloc();
			} else {
				tex = new h3d.mat.Texture(source.width, source.height, null, RGBA);
			}
			entry = {texture: tex, version: -1};
			textures.set(source, entry);
		}
		var isRect = Std.isOfType(source, flash.display3D.textures.RectangleTexture);
		var rectTex:flash.display3D.textures.RectangleTexture = isRect ? cast source : null;
		var resident = rectTex != null ? rectTex.source : null;
		if (entry.version != source.version && resident != null && resident.__gpu != null
			&& copyResident(source, resident, entry)) {
			rectTex.clearCpuData();
		}
		if (entry.version != source.version) {
			var w = source.width, h = source.height;
			var bytes = haxe.io.Bytes.alloc(w * h * 4);
			var fromBitmap = false;
			if (rectTex != null) {
				if (rectTex.source != null) {
					fromBitmap = true;
					var src = rectTex.source, pixels = rectTex.source.__pixelsReadOnly();
					var cw = src.width < w ? src.width : w, ch = src.height < h ? src.height : h;
					if (pixels != null) {
						for (y in 0...ch) bytes.blit(y * w * 4, pixels, y * src.width * 4, cw * 4);
					} else {
						var c = @:privateAccess src.fill;
						for (y in 0...ch) for (x in 0...cw) bytes.setInt32((y * w + x) * 4, c);
					}
				} else if (rectTex.bytes != null) {
					bytes.blit(0, rectTex.bytes, 0, Std.int(Math.min(rectTex.bytes.length, bytes.length)));
				}
			}
			premultiply(bytes);
			UploadStats.add("stage3d texture " + (fromBitmap ? "from bitmap" : "from bytes"), w * h * 4.0);
			entry.texture.uploadPixels(new hxd.Pixels(w, h, bytes, BGRA));
			entry.version = source.version;
			if (rectTex != null) rectTex.clearCpuData();
		}
		return entry.texture;
	}

	static var premultiplied:haxe.io.Bytes;

	static function premultiply(b:haxe.io.Bytes):Void {
		var table = premultiplied;
		if (table == null) {
			table = haxe.io.Bytes.alloc(65536);
			for (a in 0...256) for (c in 0...256) table.set(a << 8 | c, Std.int(c * a / 255 + 0.5));
			premultiplied = table;
		}
		var i = 0, n = b.length & ~3;
		while (i < n) {
			var p = b.getInt32(i);
			var a = p >>> 24;
			if (a < 255) {
				var row = a << 8;
				b.setInt32(i, (a << 24) | (table.get(row | ((p >> 16) & 255)) << 16)
					| (table.get(row | ((p >> 8) & 255)) << 8) | table.get(row | (p & 255)));
			}
			i += 4;
		}
	}
}

private class SamplerBinding {
	public var index:Int;
	public var filter:Int;
	public var wrap:Int;
	public var name:String;

	public function new(index:Int, filter:Int, wrap:Int) {
		this.index = index;
		this.filter = filter;
		this.wrap = wrap;
		this.name = "fs" + index;
	}
}

private class ProgramCache {
	public var vertex:AgalProgram;
	public var fragment:AgalProgram;
	public var shaders = new Map<String, hxsl.DynamicShader>();
	public var lists = new Map<String, hxsl.ShaderList>();
	public var runtimeShaders = new Map<String, hxsl.RuntimeShader>();
	public var bufferFormats = new Map<String, hxd.BufferFormat>();
	public var samplers:Array<SamplerBinding> = [];
	public var vc:Array<h3d.Vector4> = [];
	public var fc:Array<h3d.Vector4> = [];
	public var lastFormats:Array<String> = [];
	public var lastOffsets:Array<Int> = [];
	public var lastKey:String = null;
	public var lastShader:hxsl.DynamicShader = null;
	public var lastList:hxsl.ShaderList = null;
	public var lastListKey:String = null;
	public var lastRt:hxsl.RuntimeShader = null;
	public var lastRtKey:String = null;
	public var lastGpuVertexSource:VertexBuffer3D = null;
	public var lastGpuBuffer:GpuBuffer = null;
	public var attributes:Int;
	public var vcCount:Int;
	public var fcCount:Int;

	public function new(vertex:AgalProgram, fragment:AgalProgram) {
		this.vertex = vertex;
		this.fragment = fragment;
		attributes = vertex.used.exists(RegisterType.Attribute) ? vertex.used.get(RegisterType.Attribute) : 0;
		vcCount = AgalHxsl.constantCount(vertex);
		fcCount = AgalHxsl.constantCount(fragment);
		var seen = new Map<Int, Bool>();
		for (ins in fragment.instructions) if (ins.sampler != null) {
			var s = ins.sampler;
			if (!seen.exists(s.index)) {
				seen.set(s.index, true);
				samplers.push(new SamplerBinding(s.index, s.filter, s.wrap));
			}
		}
	}
}

private class GpuBuffer {
	public var buffer:h3d.Buffer;
	public var version = -1;

	public function new(buffer:h3d.Buffer) {
		this.buffer = buffer;
	}
}
