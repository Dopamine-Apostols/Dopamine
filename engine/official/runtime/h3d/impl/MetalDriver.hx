package h3d.impl;

#if (hlsdl && dopamine_metal)

import h3d.impl.Driver;
import h3d.mat.Data;
import h3d.mat.Pass;
import h3d.mat.Stencil;

private class MetalAttrib {
	public var index:Int;
	public var size:Int;
	public var isBytes:Bool;
	public var divisor:Int;
	public function new() {}
}

private class MetalShaderStage {
	public var shader:hxsl.RuntimeShader.RuntimeShaderData;
	public var hasGlobals:Bool;
	public var hasParams:Bool;
	public var texTypes:Array<hxsl.Ast.Type>;
	public var bufferCount:Int;
	public function new(shader:hxsl.RuntimeShader.RuntimeShaderData) {
		this.shader = shader;
		this.texTypes = [];
	}
}

private class MetalProgram {
	public var id:Int;
	public var vertex:MetalShaderStage;
	public var fragment:MetalShaderStage;
	public var format:hxd.BufferFormat;
	public var attribs:Array<MetalAttrib>;
	public function new() {}
}

@:hlNative("dopamine_metal", "mtl_")
private class MetalNative {
	public static function init(win:sdl.Window.WinPtr, width:Int, height:Int, vsync:Bool):Bool return false;
	public static function dispose():Void {}
	public static function is_disposed():Bool return true;
	public static function device_name():hl.Bytes return null;
	public static function last_error():hl.Bytes return null;
	public static function set_vsync(vsync:Bool):Void {}
	public static function resize(width:Int, height:Int):Void {}
	public static function begin_frame():Void {}
	public static function end_frame():Void {}
	public static function present():Void {}
	public static function alloc_buffer(size:Int, flags:Int):Int return 0;
	public static function dispose_buffer(id:Int):Void {}
	public static function upload_buffer(id:Int, offset:Int, data:hl.Bytes, dataOff:Int, len:Int):Void {}
	public static function read_buffer(id:Int, offset:Int, dst:hl.Bytes, dstOff:Int, len:Int):Void {}
	public static function alloc_texture(w:Int, h:Int, layers:Int, mips:Int, fmtId:Int, texFlags:Int):Int return 0;
	public static function dispose_texture(id:Int):Void {}
	public static function upload_texture(id:Int, mip:Int, slice:Int, w:Int, h:Int, pixels:hl.Bytes, off:Int, bpr:Int, total:Int):Void {}
	public static function generate_mipmaps(id:Int):Void {}
	public static function copy_texture(fromId:Int, toId:Int):Bool return false;
	public static function capture_pixels(id:Int, layer:Int, mip:Int, x:Int, y:Int, w:Int, h:Int, dst:hl.Bytes, dstOff:Int, bpr:Int):Bool return false;
	public static function compile_shader(vertUtf8:hl.Bytes, fragUtf8:hl.Bytes):Int return 0;
	public static function select_shader(shaderId:Int):Void {}
	public static function set_material(
		blendBits:Int, colorMask:Int, cullMode:Int, wireframe:Int, rightHanded:Int,
		depthWrite:Int, depthCmp:Int,
		stencilEn:Int, stencilOpBits:Int, stencilReadMask:Int, stencilWriteMask:Int, stencilRef:Int
	):Void {}
	public static function set_depth_bias(bias:Float, slopeBias:Float, clamp:Bool):Void {}
	public static function set_render_target(texId:Int, layer:Int, mip:Int, depthId:Int, depthBinding:Int):Void {}
	public static function set_render_targets(tids:hl.Bytes, count:Int, depthId:Int, depthBinding:Int):Void {}
	public static function set_depth_only(depthId:Int):Void {}
	public static function clear(mask:Int, r:Float, g:Float, b:Float, a:Float, depth:Float, stencil:Int):Void {}
	public static function set_scissor(enabled:Bool, x:Int, y:Int, w:Int, h:Int):Void {}
	public static function set_uniforms(isFrag:Int, isParams:Int, data:hl.Bytes, len:Int):Void {}
	public static function set_texture(isFrag:Int, slot:Int, texId:Int, samplerKey:Int):Void {}
	public static function set_ubo(isFrag:Int, slot:Int, bufId:Int):Void {}
	public static function set_vertex_layout(packed:hl.Bytes):Void {}
	public static function draw_indexed(ibufId:Int, is32:Bool, startIndex:Int, numTriangles:Int, instances:Int):Void {}
	public static function set_cache_path(pathUtf8:hl.Bytes):Void {}
	public static function flush_cache():Void {}
	public static function cache_hits():Int return 0;
	public static function cache_compiled():Int return 0;
}

/**
 * Native Apple Metal h3d.impl.Driver implementation for macOS / Apple Silicon.
 * Uses opaque 1-based Int handles inside Driver.Texture.t / Driver.GPUBuffer
 * so MetalDriver and GlDriver coexist cleanly in the same macOS binary.
 */
class MetalDriver extends Driver {

	static var BLACK = new h3d.Vector4(0, 0, 0, 0);

	var programs:Map<Int, MetalProgram> = new Map();
	var curShader:MetalProgram = null;
	var curBuffer:h3d.Buffer = null;
	var curTarget:h3d.mat.Texture = null;
	var defaultDepth:h3d.mat.Texture = null;
	var frame:Int = 0;
	var bufferWidth:Int = 800;
	var bufferHeight:Int = 600;
	var rightHanded:Bool = false;
	var layoutScratch:hl.Bytes = new hl.Bytes(4 * (2 + 16 * 5 + 8 * 3));
	var targetsScratch:hl.Bytes = new hl.Bytes(4 * 8);

	public static function setVsyncNative(vsync:Bool):Void {
		MetalNative.set_vsync(vsync);
	}

	public function new(antiAlias:Int = 0) {
		var win = @:privateAccess hxd.Window.getInstance().window;
		var w = win.width;
		var h = win.height;
		bufferWidth = w > 0 ? w : 800;
		bufferHeight = h > 0 ? h : 600;
		if (!MetalNative.init(@:privateAccess win.win, bufferWidth, bufferHeight, win.vsync)) {
			var err = @:privateAccess String.fromUTF8(MetalNative.last_error());
			throw "Failed to initialize Apple Metal driver: " + err;
		}
		frame = hxd.Timer.frameCount;
	}

	static inline function texHandle(t:h3d.mat.Texture):Int {
		return (t == null || t.t == null) ? 0 : (cast t.t.t : Int);
	}

	static inline function bufHandle(b:h3d.Buffer):Int {
		return (b == null || b.vbuf == null) ? 0 : (cast b.vbuf : Int);
	}

	static inline function toFmtId(fmt:TextureFormat):Int {
		return switch (fmt) {
			case RGBA: 0;
			case BGRA: 1;
			case SRGB_ALPHA: 2;
			case R8: 3;
			case RG8: 4;
			case R16F: 5;
			case RG16F: 6;
			case RGBA16F: 7;
			case R32F: 8;
			case RG32F: 9;
			case RGBA32F: 10;
			case R16U: 11;
			case RG16U: 12;
			case RGBA16U: 13;
			case RGB10A2: 14;
			case RG11B10UF: 15;
			case S3TC(n):
				switch (n) {
					case 1: 16;
					case 2: 17;
					case 3: 18;
					case 4: 19;
					case 5: 20;
					case 6: 21;
					case 7: 22;
					default: throw "MetalDriver: unsupported compressed format S3TC(" + n + ")";
				}
			case Depth16: 30;
			case Depth24, Depth32: 31;
			case Depth24Stencil8: 32;
			default: throw "MetalDriver: unsupported texture format " + fmt;
		};
	}

	static inline function vertexFmtCode(size:Int, isBytes:Bool, prec:hxd.BufferFormat.Precision):Int {
		return switch (prec) {
			case F32:
				if (isBytes) 8 else size; // 1..4 -> Float..Float4
			case F16:
				switch (size) {
					case 1: 9;
					case 2: 5;
					case 3: 16;
					default: 6;
				}
			case U8:
				switch (size) {
					case 1: 10;
					case 2: 11;
					case 3: 12;
					default: 7;
				}
			case S8:
				switch (size) {
					case 1: 13;
					case 2: 14;
					case 3: 15;
					default: 8;
				}
		};
	}

	override public function hasFeature(f:Feature):Bool {
		return switch (f) {
			case Queries, BottomLeftCoords: false;
			default: true;
		};
	}

	override public function setRenderFlag(r:RenderFlag, value:Int):Void {
		switch (r) {
			case CameraHandness: rightHanded = value > 0;
			default:
		}
	}

	override public function isSupportedFormat(fmt:TextureFormat):Bool {
		return switch (fmt) {
			case RGB8, RGB16F, RGB32F, RGB16U, SRGB, ARGB: false;
			case S3TC(n): n >= 1 && n <= 7;
			default: true;
		};
	}

	override public function isDisposed():Bool {
		return MetalNative.is_disposed();
	}

	override public function dispose():Void {
		MetalNative.dispose();
	}

	override public function getDriverName(details:Bool):String {
		var name = @:privateAccess String.fromUTF8(MetalNative.device_name());
		return details ? ("Metal (" + name + ")") : ("Metal " + name);
	}

	override public function init(onCreate:Bool -> Void, forceSoftware:Bool = false):Void {
		haxe.Timer.delay(onCreate.bind(false), 1);
	}

	override public function resize(width:Int, height:Int):Void {
		bufferWidth = width < 32 ? 32 : width;
		bufferHeight = height < 32 ? 32 : height;
		MetalNative.resize(bufferWidth, bufferHeight);
		@:privateAccess if (defaultDepth != null) {
			disposeDepthBuffer(defaultDepth);
			defaultDepth.width = bufferWidth;
			defaultDepth.height = bufferHeight;
			defaultDepth.t = allocDepthBuffer(defaultDepth);
		}
	}

	override public function begin(frame:Int):Void {
		this.frame = frame;
		curShader = null;
		curBuffer = null;
		curTarget = null;
		MetalNative.begin_frame();
		MetalNative.set_render_target(0, 0, 0, 0, 0);
	}

	override public function end():Void {
		MetalNative.end_frame();
	}

	override public function present():Void {
		MetalNative.present();
	}

	override public function getNativeShaderCode(shader:hxsl.RuntimeShader):String {
		var varyings = new Map<String, Int>();
		var vo = new hxsl.MslOut(varyings);
		var vc = vo.run(shader.vertex.data);
		var fc = shader.fragment != null ? new hxsl.MslOut(varyings).run(shader.fragment.data) : "";
		return "// MSL vertex:\n" + vc + "\n// MSL fragment:\n" + fc;
	}

	function initStage(st:MetalShaderStage, msl:hxsl.MslOut):Void {
		st.hasGlobals = msl.hasGlobals;
		st.hasParams = msl.hasParams;
		st.bufferCount = st.shader.bufferCount;
		var t = st.shader.textures;
		while (t != null) {
			var tt = t.type;
			var count = 1;
			switch (tt) {
				case TChannel(_): tt = TSampler(T2D, false);
				case TArray(inner, SConst(n)): tt = inner; count = n;
				default:
			}
			for (_ in 0...count) st.texTypes.push(tt);
			t = t.next;
		}
	}

	override public function selectShader(shader:hxsl.RuntimeShader):Bool {
		var p = programs.get(shader.id);
		if (p == null) {
			var varyings = new Map<String, Int>();
			var vout = new hxsl.MslOut(varyings);
			var vcode = vout.run(shader.vertex.data);
			shader.vertex.code = vcode;
			var fcode = "";
			var fout:hxsl.MslOut = null;
			if (shader.fragment != null) {
				fout = new hxsl.MslOut(varyings);
				fcode = fout.run(shader.fragment.data);
				shader.fragment.code = fcode;
			}
			var sid = MetalNative.compile_shader(@:privateAccess vcode.toUtf8(), @:privateAccess fcode.toUtf8());
			if (sid <= 0) {
				var err = @:privateAccess String.fromUTF8(MetalNative.last_error());
				throw "Metal MSL compilation failed: " + err + "\n--- VERTEX ---\n" + vcode + "\n--- FRAGMENT ---\n" + fcode;
			}

			p = new MetalProgram();
			p.id = sid;
			p.vertex = new MetalShaderStage(shader.vertex);
			initStage(p.vertex, vout);
			if (shader.fragment != null) {
				p.fragment = new MetalShaderStage(shader.fragment);
				initStage(p.fragment, fout);
			}
			p.attribs = [];
			var fmtInputs:Array<hxd.BufferFormat.BufferInput> = [];
			for (inp in vout.inputs) {
				var t = hxd.BufferFormat.InputFormat.fromHXSL(inp.type);
				var a = new MetalAttrib();
				a.index = inp.index;
				a.size = t.getSize();
				a.isBytes = switch (inp.type) { case TBytes(_): true; default: false; };
				a.divisor = inp.divisor;
				p.attribs.push(a);
				fmtInputs.push({ name: inp.name, type: t });
			}
			p.format = hxd.BufferFormat.make(fmtInputs);
			programs.set(shader.id, p);
		}
		if (curShader == p) return false;
		curShader = p;
		curBuffer = null;
		MetalNative.select_shader(p.id);
		return true;
	}

	override public function selectMaterial(pass:Pass):Void {
		var bits = @:privateAccess pass.bits;
		var csrc = Pass.getBlendSrc(bits);
		var cdst = Pass.getBlendDst(bits);
		var asrc = Pass.getBlendAlphaSrc(bits);
		var adst = Pass.getBlendAlphaDst(bits);
		var cop  = Pass.getBlendOp(bits);
		var aop  = Pass.getBlendAlphaOp(bits);
		var blendBits = csrc | (cdst << 4) | (asrc << 8) | (adst << 12) | (cop << 16) | (aop << 19);
		var cull = Pass.getCulling(bits);
		var wire = (bits & Pass.wireframe_mask) != 0 ? 1 : 0;
		var dwrite = Pass.getDepthWrite(bits);
		var dcmp = Pass.getDepthTest(bits);

		var st = pass.stencil;
		var stEn = st != null ? 1 : 0;
		var stOp = st != null ? @:privateAccess st.opBits : 0;
		var stRead = st != null ? st.readMask : 0xFF;
		var stWrite = st != null ? st.writeMask : 0xFF;
		var stRef = st != null ? st.reference : 0;

		MetalNative.set_material(
			blendBits, pass.colorMask, cull, wire, rightHanded ? 1 : 0,
			dwrite, dcmp,
			stEn, stOp, stRead, stWrite, stRef
		);
	}

	function uploadStage(buffer:h3d.shader.Buffers, st:MetalShaderStage, sbuf:h3d.shader.Buffers.ShaderBuffers, isFrag:Int, which:h3d.shader.Buffers.BufferKind):Void {
		switch (which) {
			case Globals:
				if (st.hasGlobals && st.shader.globalsSize > 0) {
					MetalNative.set_uniforms(isFrag, 0, hl.Bytes.getArray(sbuf.globals.toData()), st.shader.globalsSize * 16);
				}
			case Params:
				if (st.hasParams && st.shader.paramsSize > 0) {
					MetalNative.set_uniforms(isFrag, 1, hl.Bytes.getArray(sbuf.params.toData()), st.shader.paramsSize * 16);
				}
			case Buffers:
				if (st.bufferCount > 0) {
					for (i in 0...st.bufferCount) {
						MetalNative.set_ubo(isFrag, i, bufHandle(sbuf.buffers[i]));
					}
				}
			case Textures:
				var count = st.texTypes.length;
				for (i in 0...count) {
					var t = sbuf.tex[i];
					var tt = st.texTypes[i];
					if (t == null || t.isDisposed()) {
						switch (tt) {
							case TSampler(TCube, false):
								t = h3d.mat.Texture.defaultCubeTexture();
							default:
								var color = h3d.mat.Defaults.loadingTextureColor;
								t = h3d.mat.Texture.fromColor(color, (color >>> 24) / 255);
						}
					}
					if (t != null && t.t == null && t.realloc != null) {
						var prev = curShader;
						t.alloc();
						t.realloc();
						if (curShader != prev) {
							curShader = prev;
							curBuffer = null;
							MetalNative.select_shader(prev.id);
							uploadShaderBuffers(buffer, Globals);
							uploadShaderBuffers(buffer, Params);
							uploadShaderBuffers(buffer, Textures);
							return;
						}
					}
					t.lastFrame = frame;
					var mip = Type.enumIndex(t.mipMap);
					var flt = Type.enumIndex(t.filter);
					var wrp = Type.enumIndex(t.wrap);
					var sampKey = mip + flt * 3 + wrp * 6;
					MetalNative.set_texture(isFrag, i, texHandle(t), sampKey);
				}
		}
	}

	override public function uploadShaderBuffers(buffers:h3d.shader.Buffers, which:h3d.shader.Buffers.BufferKind):Void {
		if (curShader == null) return;
		uploadStage(buffers, curShader.vertex, buffers.vertex, 0, which);
		if (curShader.fragment != null) {
			uploadStage(buffers, curShader.fragment, buffers.fragment, 1, which);
		}
	}

	override public function selectBuffer(b:h3d.Buffer):Void {
		if (b == curBuffer) return;
		if (curShader == null) throw "MetalDriver: no shader selected";
		curBuffer = b;

		var attribs = curShader.attribs;
		var map = b.format.resolveMapping(curShader.format);
		var p:hl.BytesAccess<Int> = layoutScratch;
		p[0] = attribs.length;
		p[1] = 1;
		var k = 2;
		var bufStep = 0;
		for (i => a in attribs) {
			var inf = map[i];
			p[k++] = a.index;
			p[k++] = 0;
			p[k++] = vertexFmtCode(a.size, a.isBytes, inf.precision);
			p[k++] = inf.offset;
			p[k++] = a.divisor;
			if (a.divisor > 0) bufStep = a.divisor;
		}
		p[k++] = bufHandle(b);
		p[k++] = b.format.strideBytes;
		p[k++] = bufStep;
		MetalNative.set_vertex_layout(layoutScratch);
	}

	override public function selectMultiBuffers(format:hxd.BufferFormat.MultiFormat, buffers:Array<h3d.Buffer>):Void {
		if (curShader == null) throw "MetalDriver: no shader selected";
		curBuffer = null;

		var attribs = curShader.attribs;
		var map = format.resolveMapping(curShader.format);
		var nb = buffers.length;
		if (nb > 8) nb = 8;
		var bufSteps = [for (_ in 0...nb) 0];
		var p:hl.BytesAccess<Int> = layoutScratch;
		p[0] = attribs.length;
		p[1] = nb;
		var k = 2;
		for (i => a in attribs) {
			var inf = map[i];
			p[k++] = a.index;
			p[k++] = inf.bufferIndex;
			p[k++] = vertexFmtCode(a.size, a.isBytes, inf.precision);
			p[k++] = inf.offset;
			p[k++] = a.divisor;
			if (inf.bufferIndex < nb && a.divisor > 0) bufSteps[inf.bufferIndex] = a.divisor;
		}
		for (b in 0...nb) {
			p[k++] = bufHandle(buffers[b]);
			p[k++] = buffers[b].format.strideBytes;
			p[k++] = bufSteps[b];
		}
		MetalNative.set_vertex_layout(layoutScratch);
	}

	override public function draw(ibuf:h3d.Buffer, startIndex:Int, ntriangles:Int):Void {
		if (ntriangles <= 0) return;
		MetalNative.draw_indexed(bufHandle(ibuf), ibuf.format.strideBytes == 4, startIndex, ntriangles, 1);
	}

	override public function allocInstanceBuffer(b:InstanceBuffer, bytes:haxe.io.Bytes):Void {
		var data = [];
		for (i in 0...b.commandCount) {
			var p = i * 20;
			var indexCount = bytes.getInt32(p);
			var instanceCount = bytes.getInt32(p + 4);
			var offIndex = bytes.getInt32(p + 8);
			data.push(indexCount);
			data.push(offIndex);
			data.push(instanceCount);
		}
		b.data = data;
	}

	override public function disposeInstanceBuffer(b:InstanceBuffer):Void {
		b.data = null;
	}

	override public function drawInstanced(ibuf:h3d.Buffer, commands:InstanceBuffer):Void {
		var is32 = ibuf.format.strideBytes == 4;
		var ibId = bufHandle(ibuf);
		var args:Array<Int> = commands.data;
		if (args != null) {
			var p = 0;
			while (p + 2 < args.length) {
				var ic = args[p++];
				var off = args[p++];
				var inst = args[p++];
				MetalNative.draw_indexed(ibId, is32, off, Std.int(ic / 3), inst);
			}
		} else {
			MetalNative.draw_indexed(ibId, is32, commands.startIndex, Std.int(commands.indexCount / 3), commands.commandCount);
		}
	}

	override public function allocBuffer(b:h3d.Buffer):GPUBuffer {
		var sz = b.getMemSize();
		if (sz <= 0) throw "MetalDriver: zero-size buffer";
		var fl = (b.flags.has(Dynamic) ? 1 : 0) | (b.flags.has(IndexBuffer) ? 2 : 0);
		var hid = MetalNative.alloc_buffer(sz, fl);
		if (hid <= 0) return null;
		return cast hid;
	}

	override public function disposeBuffer(b:h3d.Buffer):Void {
		var hid = bufHandle(b);
		if (hid > 0) MetalNative.dispose_buffer(hid);
		if (curBuffer == b) curBuffer = null;
	}

	override public function uploadIndexData(i:h3d.Buffer, startIndice:Int, indiceCount:Int, buf:hxd.IndexBuffer, bufPos:Int):Void {
		var shift = i.format.strideBytes >> 1;
		var data = hl.Bytes.getArray(buf.getNative());
		MetalNative.upload_buffer(bufHandle(i), startIndice << shift, data, bufPos << shift, indiceCount << shift);
	}

	override public function uploadBufferData(b:h3d.Buffer, startVertex:Int, vertexCount:Int, buf:hxd.FloatBuffer, bufPos:Int):Void {
		var stride = b.format.strideBytes;
		var data = hl.Bytes.getArray(buf.getNative());
		MetalNative.upload_buffer(bufHandle(b), startVertex * stride, data, bufPos * 4, vertexCount * stride);
	}

	override public function uploadBufferBytes(b:h3d.Buffer, startVertex:Int, vertexCount:Int, buf:haxe.io.Bytes, bufPos:Int):Void {
		var stride = b.format.strideBytes;
		MetalNative.upload_buffer(bufHandle(b), startVertex * stride, buf.getData(), bufPos, vertexCount * stride);
	}

	override public function readBufferBytes(b:h3d.Buffer, startVertex:Int, vertexCount:Int, buf:haxe.io.Bytes, bufPos:Int):Void {
		var stride = b.format.strideBytes;
		MetalNative.read_buffer(bufHandle(b), startVertex * stride, buf.getData(), bufPos, vertexCount * stride);
	}

	override public function allocTexture(t:h3d.mat.Texture):Texture {
		var fmtId = (t.portPacked4444 && t.format == RGBA) ? 26 : toFmtId(t.format);
		var fl = (t.flags.has(Cube) ? 1 : 0)
			| (t.flags.has(IsArray) ? 2 : 0)
			| (t.flags.has(Is3D) ? 4 : 0)
			| (t.flags.has(Target) ? 8 : 0);
		var hid = MetalNative.alloc_texture(t.width, t.height, t.layerCount, t.mipLevels, fmtId, fl);
		if (hid <= 0) return null;
		t.lastFrame = frame;
		t.flags.unset(WasCleared);
		return { t: cast hid, width: t.width, height: t.height, internalFmt: fmtId, pixelFmt: 0, bits: -1, bind: fl, bias: 0, startMip: t.startingMip };
	}

	override public function allocDepthBuffer(t:h3d.mat.Texture):Texture {
		var fmtId = toFmtId(t.format);
		var hid = MetalNative.alloc_texture(t.width, t.height, 1, 1, fmtId, 0);
		if (hid <= 0) return null;
		t.lastFrame = frame;
		t.flags.unset(WasCleared);
		return { t: cast hid, width: t.width, height: t.height, internalFmt: fmtId, pixelFmt: 0, bits: -1, bind: 0, bias: 0, startMip: 0 };
	}

	override public function disposeTexture(t:h3d.mat.Texture):Void {
		if (t.t == null) return;
		var hid = texHandle(t);
		t.t = null;
		if (hid > 0) MetalNative.dispose_texture(hid);
	}

	override public function disposeDepthBuffer(b:h3d.mat.Texture):Void {
		@:privateAccess if (b.t != null) {
			var hid = texHandle(b);
			b.t = null;
			if (hid > 0) MetalNative.dispose_texture(hid);
		}
	}

	override public function getDefaultDepthBuffer():h3d.mat.Texture {
		if (defaultDepth != null) return defaultDepth;
		defaultDepth = new h3d.mat.Texture(0, 0, Depth24Stencil8);
		defaultDepth.name = "metalDefaultDepth";
		@:privateAccess {
			defaultDepth.width = bufferWidth;
			defaultDepth.height = bufferHeight;
			defaultDepth.t = allocDepthBuffer(defaultDepth);
		}
		return defaultDepth;
	}

	override public function generateMipMaps(t:h3d.mat.Texture):Void {
		MetalNative.generate_mipmaps(texHandle(t));
	}

	override public function uploadTextureBitmap(t:h3d.mat.Texture, bmp:hxd.BitmapData, mipLevel:Int, side:Int):Void {
		var pixels = bmp.getPixels();
		uploadTexturePixels(t, pixels, mipLevel, side);
		pixels.dispose();
	}

	override public function uploadTexturePixels(t:h3d.mat.Texture, pixels:hxd.Pixels, mipLevel:Int, side:Int):Void {
		pixels.convert(t.format);
		var bpr = @:privateAccess pixels.stride;
		switch (t.format) {
			case S3TC(n):
				var blocksX = (pixels.width + 3) >> 2;
				if (blocksX < 1) blocksX = 1;
				bpr = blocksX * ((n == 1 || n == 4) ? 8 : 16);
			default:
		}
		MetalNative.upload_texture(
			texHandle(t), mipLevel, side, pixels.width, pixels.height,
			pixels.bytes.getData(), pixels.offset, bpr, pixels.dataSize
		);
		t.flags.set(WasCleared);
	}

	override public function copyTexture(from:h3d.mat.Texture, to:h3d.mat.Texture):Bool {
		if (from == null || to == null || from.t == null || from.format != to.format || from.width != to.width || from.height != to.height || from.layerCount != to.layerCount)
			return false;
		if (to.t == null) {
			to.alloc();
			if (to.t == null) return false;
		}
		var ok = MetalNative.copy_texture(texHandle(from), texHandle(to));
		if (ok) to.flags.set(WasCleared);
		return ok;
	}

	override public function captureRenderBuffer(pixels:hxd.Pixels):Void {
		if (curTarget == null) throw "MetalDriver: cannot capture swapchain backbuffer directly";
		var bpr = hxd.Pixels.calcStride(pixels.width, curTarget.format);
		MetalNative.capture_pixels(texHandle(curTarget), 0, 0, 0, 0, pixels.width, pixels.height, @:privateAccess pixels.bytes.b, pixels.offset, bpr);
		@:privateAccess pixels.innerFormat = curTarget.format;
	}

	override public function capturePixels(tex:h3d.mat.Texture, layer:Int, mipLevel:Int, ?region:h2d.col.IBounds):hxd.Pixels {
		var x = 0, y = 0, w = tex.width, h = tex.height;
		if (region != null) {
			if (region.xMax > tex.width) region.xMax = tex.width;
			if (region.yMax > tex.height) region.yMax = tex.height;
			if (region.xMin < 0) region.xMin = 0;
			if (region.yMin < 0) region.yMin = 0;
			x = region.xMin;
			y = region.yMin;
			w = region.width;
			h = region.height;
		}
		w >>= mipLevel;
		h >>= mipLevel;
		if (w < 1) w = 1;
		if (h < 1) h = 1;
		var pixels = hxd.Pixels.alloc(w, h, tex.format);
		var bpr = hxd.Pixels.calcStride(w, tex.format);
		if (!MetalNative.capture_pixels(texHandle(tex), layer, mipLevel, x, y, w, h, @:privateAccess pixels.bytes.b, pixels.offset, bpr)) {
			throw "MetalDriver: capturePixels failed";
		}
		return pixels;
	}

	override public function setRenderZone(x:Int, y:Int, width:Int, height:Int):Void {
		if (x == 0 && y == 0 && width < 0 && height < 0) {
			MetalNative.set_scissor(false, 0, 0, 0, 0);
		} else {
			MetalNative.set_scissor(true, x, y, width, height);
		}
	}

	override public function clear(?color:h3d.Vector4, ?depth:Float, ?stencil:Int):Void {
		var mask = 0;
		var r = 0.0, g = 0.0, b = 0.0, a = 0.0;
		if (color != null) {
			mask |= 1;
			r = color.r; g = color.g; b = color.b; a = color.a;
		}
		var d = 1.0;
		if (depth != null) {
			mask |= 2;
			d = depth;
		}
		var s = 0;
		if (stencil != null) {
			mask |= 4;
			s = stencil;
		}
		if (mask != 0) MetalNative.clear(mask, r, g, b, a, d, s);
		if (curTarget != null) curTarget.flags.set(WasCleared);
	}

	override public function setRenderTarget(tex:Null<h3d.mat.Texture>, layer:Int = 0, mipLevel:Int = 0, depthBinding:h3d.Engine.DepthBinding = ReadWrite):Void {
		curTarget = tex;
		var db = Type.enumIndex(depthBinding);
		if (tex == null) {
			MetalNative.set_depth_bias(0, 0, false);
			MetalNative.set_render_target(0, 0, 0, 0, db);
			return;
		}
		if (tex.depthBuffer != null && (tex.depthBuffer.width != tex.width || tex.depthBuffer.height != tex.height))
			throw "MetalDriver: depth buffer size mismatch";
		if (tex.t == null) tex.alloc();
		tex.lastFrame = frame;
		var did = 0;
		if (tex.depthBuffer != null && depthBinding != NotBound) {
			if (tex.depthBuffer.t == null) tex.depthBuffer.alloc();
			did = texHandle(tex.depthBuffer);
			MetalNative.set_depth_bias(tex.depthBuffer.depthBias, tex.depthBuffer.slopeScaledBias, tex.depthBuffer.depthClamp);
		} else {
			MetalNative.set_depth_bias(0, 0, false);
		}
		MetalNative.set_render_target(texHandle(tex), layer, mipLevel, did, db);
		if (!tex.flags.has(WasCleared)) {
			tex.flags.set(WasCleared);
			clear(BLACK);
		}
	}

	override public function setRenderTargets(textures:Array<h3d.mat.Texture>, depthBinding:h3d.Engine.DepthBinding = ReadWrite):Void {
		if (textures.length == 0) {
			setRenderTarget(null, 0, 0, depthBinding);
			return;
		}
		if (textures.length == 1) {
			setRenderTarget(textures[0], 0, 0, depthBinding);
			return;
		}
		curTarget = textures[0];
		var count = textures.length > 8 ? 8 : textures.length;
		var p:hl.BytesAccess<Int> = targetsScratch;
		var needClear = false;
		for (i in 0...count) {
			var tex = textures[i];
			if (tex.t == null) tex.alloc();
			tex.lastFrame = frame;
			p[i] = texHandle(tex);
			if (!tex.flags.has(WasCleared)) {
				tex.flags.set(WasCleared);
				needClear = true;
			}
		}
		var first = textures[0];
		var did = 0;
		if (first.depthBuffer != null && depthBinding != NotBound) {
			if (first.depthBuffer.t == null) first.depthBuffer.alloc();
			did = texHandle(first.depthBuffer);
			MetalNative.set_depth_bias(first.depthBuffer.depthBias, first.depthBuffer.slopeScaledBias, first.depthBuffer.depthClamp);
		} else {
			MetalNative.set_depth_bias(0, 0, false);
		}
		MetalNative.set_render_targets(targetsScratch, count, did, Type.enumIndex(depthBinding));
		if (needClear) clear(BLACK);
	}

	override public function setDepth(depthBuffer:h3d.mat.Texture):Void {
		curTarget = depthBuffer;
		if (depthBuffer == null) {
			MetalNative.set_render_target(0, 0, 0, 0, 0);
			return;
		}
		if (depthBuffer.t == null) depthBuffer.alloc();
		depthBuffer.lastFrame = frame;
		MetalNative.set_depth_bias(depthBuffer.depthBias, depthBuffer.slopeScaledBias, depthBuffer.depthClamp);
		MetalNative.set_depth_only(texHandle(depthBuffer));
	}

	override public function onTextureBiasChanged(t:h3d.mat.Texture):Void {
		if (t != null) MetalNative.set_depth_bias(t.depthBias, t.slopeScaledBias, t.depthClamp);
	}

	public static function setCachePath(path:String):Void {
		if (path == null || path == "") return;
		var b = haxe.io.Bytes.ofString(path + "\x00");
		MetalNative.set_cache_path(b.getData());
	}

	public static function flushCache():Void {
		MetalNative.flush_cache();
	}

	public static function cacheHits():Int return MetalNative.cache_hits();
	public static function cacheCompiled():Int return MetalNative.cache_compiled();
}

#end
