package hxsl;

import hxsl.Ast;

/**
 * HXSL -> Metal Shading Language (MSL 2.4+) compiler for Apple Silicon.
 *
 * Compiles Heaps' flattened hxsl.Ast.ShaderData directly into native MSL
 * without intermediate GLSL/SPIR-V translation.
 *
 * Resource slot conventions (matching native/macos/metal_driver.m):
 *   buffer(0..7)   : vertex attribute streams ([[stage_in]])
 *   buffer(8)      : vertexGlobals / fragmentGlobals (constant float4 *)
 *   buffer(9)      : vertexParams  / fragmentParams  (constant float4 *)
 *   buffer(10..17) : UBO / SSBO shader buffers
 *   texture(0..31) : packed texture arrays (matching RuntimeShaderData.textures)
 *   sampler(0..31) : paired samplers at identical indices
 */
class MslOut {

	static var KWD_LIST = "
		device constant thread threadgroup threadgroup_imageblock
		kernel vertex fragment
		sampler texture
		half half2 half3 half4 half2x2 half3x3 half4x4
		float float2 float3 float4 float2x2 float3x3 float4x4 float3x4 float4x3
		int int2 int3 int4 uint uint2 uint3 uint4
		short short2 short3 short4 ushort ushort2 ushort3 ushort4
		char char2 char3 char4 uchar uchar2 uchar3 uchar4
		bool bool2 bool3 bool4 double long signed unsigned void auto
		metal array vec
		sample read write get_width get_height get_depth get_array_size
		buffer index color position main size
		class struct union enum typedef template typename operator
		namespace using new delete this true false nullptr
		inline static const volatile extern mutable virtual explicit friend
		private protected public register
		switch case default break continue goto return do while for if else
		discard discard_fragment
		min max abs clamp floor ceil round fract mix step smoothstep
		dot cross normalize length distance reflect refract pow exp exp2
		log log2 sqrt rsqrt sin cos tan asin acos atan atan2
		dfdx dfdy fwidth saturate select sign mod fmod
		as_type
	";

	static var KWDS = [for (k in ~/[ \t\r\n]+/g.split(StringTools.trim(KWD_LIST))) if (k != "") k => true];

	static var GLOBALS = {
		var m = new Array<String>();
		inline function set(g:hxsl.Ast.TGlobal, str:String) m[g.getIndex()] = str;
		for (g in hxsl.Ast.TGlobal.createAll()) {
			var n = "" + g;
			n = n.charAt(0).toLowerCase() + n.substr(1);
			set(g, n);
		}
		set(ToInt, "int");
		set(ToFloat, "float");
		set(ToBool, "bool");
		set(Vec2, "float2");
		set(Vec3, "float3");
		set(Vec4, "float4");
		set(IVec2, "int2");
		set(IVec3, "int3");
		set(IVec4, "int4");
		set(BVec2, "bool2");
		set(BVec3, "bool3");
		set(BVec4, "bool4");
		set(Mat2, "float2x2");
		set(Mat3, "float3x3");
		set(Mat4, "float4x4");
		set(Mat3x4, "_make_mat3x4");
		set(Inversesqrt, "rsqrt");
		set(LReflect, "reflect");
		set(DFdx, "dfdx");
		set(DFdy, "dfdy");
		set(Fwidth, "fwidth");
		set(Mod, "_hmod");
		set(VertexID, "int(_vid)");
		set(InstanceID, "int(_iid)");
		set(FragCoord, "_in._pos");
		set(FrontFacing, "_frontFacing");
		set(FloatBitsToInt, "_floatBitsToInt");
		set(FloatBitsToUint, "_floatBitsToUint");
		set(IntBitsToFloat, "_intBitsToFloat");
		set(UintBitsToFloat, "_uintBitsToFloat");
		set(RoundEven, "rint");
		m;
	};

	static inline var MAT34_DECL =
		"struct _mat3x4 { float4 a; float4 b; float4 c; };\n"
		+ "inline _mat3x4 _make_mat3x4(float4 a, float4 b, float4 c) { return _mat3x4{a, b, c}; }\n"
		+ "inline _mat3x4 _make_mat3x4(float4x4 m) { return _mat3x4{m[0], m[1], m[2]}; }";

	var buf:StringBuf;
	var decls:Array<String>;
	var locals:Map<Int, TVar>;
	var isVertex:Bool;
	var allNames:Map<String, Int>;
	var varAccess:Map<Int, String>;
	var varyingSlots:Map<String, Int>;
	var nextVaryingSlot:Int;
	var exprIds:Int = 0;
	var exprValues:Array<String>;
	var helperParamDecl:String;
	var helperArgPass:String;
	var foundGlobals:Map<hxsl.Ast.TGlobal, Bool>;
	var hasStageIn:Bool;
	var hasStageOut:Bool;

	public var varNames:Map<Int, String>;
	public var inputs:Array<{ name:String, index:Int, type:Type, divisor:Int }>;
	public var hasGlobals:Bool;
	public var hasParams:Bool;

	public function new(?sharedVaryings:Map<String, Int>) {
		varNames = new Map();
		allNames = new Map();
		varyingSlots = sharedVaryings != null ? sharedVaryings : new Map();
		nextVaryingSlot = 0;
		for (_ => slot in varyingSlots) {
			if (slot + 1 > nextVaryingSlot) nextVaryingSlot = slot + 1;
		}
	}

	inline function add(v:Dynamic):Void buf.add(v);
	inline function ident(v:TVar):Void add(varName(v));

	function decl(s:String):Void {
		for (d in decls) if (d == s) return;
		decls.push(s);
	}

	function varyingSlot(name:String):Int {
		var s = varyingSlots.get(name);
		if (s == null) {
			s = nextVaryingSlot++;
			varyingSlots.set(name, s);
		}
		return s;
	}

	function varName(v:TVar):String {
		if (v.kind == Output && isVertex) return "_pos";
		var n = varNames.get(v.id);
		if (n != null) return n;
		n = v.name;
		if (v.kind == Var) n += "_v";
		if (KWDS.exists(n)) n = "_" + n;
		if (allNames.exists(n)) {
			var k = 2;
			n += "_";
			while (allNames.exists(n + k)) k++;
			n += k;
		}
		varNames.set(v.id, n);
		allNames.set(n, v.id);
		return n;
	}

	function texTypeName(dim:TexDimension, arr:Bool):String {
		return switch ([dim, arr]) {
			case [T1D, false]: "texture1d<float>";
			case [T1D, true]:  "texture1d_array<float>";
			case [T2D, false]: "texture2d<float>";
			case [T2D, true]:  "texture2d_array<float>";
			case [T3D, false]: "texture3d<float>";
			case [TCube, false]: "texturecube<float>";
			case [TCube, true]:  "texturecube_array<float>";
			default: "texture2d<float>";
		};
	}

	function addType(t:Type):Void {
		switch (t) {
			case TVoid: add("void");
			case TInt: add("int");
			case TBool: add("bool");
			case TFloat: add("float");
			case TBytes(n): add("float" + n);
			case TVec(size, k):
				switch (k) {
					case VFloat: add("float");
					case VInt: add("int");
					case VBool: add("bool");
				}
				add(size);
			case TMat2: add("float2x2");
			case TMat3: add("float3x3");
			case TMat4: add("float4x4");
			case TMat3x4:
				decl(MAT34_DECL);
				add("_mat3x4");
			case TSampler(dim, arr):
				add(texTypeName(dim, arr));
			case TChannel(_):
				add("texture2d<float>");
			case TArray(inner, SConst(n)):
				add("array<");
				addType(inner);
				add(", " + n + ">");
			case TStruct(vl):
				add("struct { ");
				for (v in vl) { addVar(v); add("; "); }
				add("}");
			default:
				add("float4");
		}
	}

	function addVar(v:TVar):Void {
		addType(v.type);
		add(" ");
		ident(v);
	}

	function declMod():Void {
		decl("inline float _hmod(float x, float y) { return x - y * floor(x / y); }");
		decl("inline float2 _hmod(float2 x, float2 y) { return x - y * floor(x / y); }");
		decl("inline float3 _hmod(float3 x, float3 y) { return x - y * floor(x / y); }");
		decl("inline float4 _hmod(float4 x, float4 y) { return x - y * floor(x / y); }");
	}

	function getFunName(g:hxsl.Ast.TGlobal, args:Array<TExpr>):String {
		switch (g) {
			case Mat3x4:
				decl(MAT34_DECL);
			case Mat3 if (args.length == 1 && args[0].t == TMat3x4):
				decl(MAT34_DECL);
				decl("inline float3x3 _mat3(_mat3x4 v) { return float3x3(v.a.xyz, v.b.xyz, v.c.xyz); }");
				return "_mat3";
			case Mat3 if (args.length == 1 && args[0].t == TMat4):
				decl("inline float3x3 _mat3_4(float4x4 m) { return float3x3(m[0].xyz, m[1].xyz, m[2].xyz); }");
				return "_mat3_4";
			case Mat2 if (args.length == 1 && (args[0].t == TMat4 || args[0].t == TMat3 || args[0].t == TMat3x4)):
				decl("inline float2x2 _mat2_4(float4x4 m) { return float2x2(m[0].xy, m[1].xy); }");
				decl("inline float2x2 _mat2_3(float3x3 m) { return float2x2(m[0].xy, m[1].xy); }");
				return args[0].t == TMat4 ? "_mat2_4" : "_mat2_3";
			case Atan:
				return args.length == 2 ? "atan2" : "atan";
			case Mod:
				declMod();
			case Pack:
				decl("inline float4 pack(float v) { float4 c = fract(v * float4(1.0f, 255.0f, 255.0f*255.0f, 255.0f*255.0f*255.0f)); return c - c.yzww * float4(1.0f/255.0f, 1.0f/255.0f, 1.0f/255.0f, 0.0f); }");
			case Unpack:
				decl("inline float unpack(float4 c) { return dot(c, float4(1.0f, 1.0f/255.0f, 1.0f/(255.0f*255.0f), 1.0f/(255.0f*255.0f*255.0f))); }");
			case PackNormal:
				decl("inline float4 packNormal(float3 v) { return float4((v + float3(1.0f)) * float3(0.5f), 1.0f); }");
			case UnpackNormal:
				decl("inline float3 unpackNormal(float4 v) { return normalize((v.xyz - float3(0.5f)) * float3(2.0f)); }");
			case ScreenToUv:
				decl("inline float2 screenToUv(float2 v) { return v * float2(0.5f, -0.5f) + float2(0.5f, 0.5f); }");
			case UvToScreen:
				decl("inline float2 uvToScreen(float2 v) { return v * float2(2.0f, -2.0f) + float2(-1.0f, 1.0f); }");
			case InvLerp:
				decl("inline float invLerp(float v, float a, float b) { return clamp((v - a) / (b - a), 0.0f, 1.0f); }");
			case FloatBitsToInt:
				decl("inline int _floatBitsToInt(float v) { return as_type<int>(v); }");
				decl("inline int2 _floatBitsToInt(float2 v) { return as_type<int2>(v); }");
				decl("inline int3 _floatBitsToInt(float3 v) { return as_type<int3>(v); }");
				decl("inline int4 _floatBitsToInt(float4 v) { return as_type<int4>(v); }");
			case FloatBitsToUint:
				decl("inline int _floatBitsToUint(float v) { return int(as_type<uint>(v)); }");
				decl("inline int2 _floatBitsToUint(float2 v) { return int2(as_type<uint2>(v)); }");
				decl("inline int3 _floatBitsToUint(float3 v) { return int3(as_type<uint3>(v)); }");
				decl("inline int4 _floatBitsToUint(float4 v) { return int4(as_type<uint4>(v)); }");
			case IntBitsToFloat:
				decl("inline float _intBitsToFloat(int v) { return as_type<float>(v); }");
				decl("inline float2 _intBitsToFloat(int2 v) { return as_type<float2>(v); }");
				decl("inline float3 _intBitsToFloat(int3 v) { return as_type<float3>(v); }");
				decl("inline float4 _intBitsToFloat(int4 v) { return as_type<float4>(v); }");
			case UintBitsToFloat:
				decl("inline float _uintBitsToFloat(int v) { return as_type<float>(uint(v)); }");
				decl("inline float2 _uintBitsToFloat(int2 v) { return as_type<float2>(uint2(v)); }");
				decl("inline float3 _uintBitsToFloat(int3 v) { return as_type<float3>(uint3(v)); }");
				decl("inline float4 _uintBitsToFloat(int4 v) { return as_type<float4>(uint4(v)); }");
			case UnpackSnorm4x8:
				decl("inline float4 unpackSnorm4x8(int v) { uint u = uint(v); return clamp(float4(int((u>>24)&0xFF), int((u>>16)&0xFF), int((u>>8)&0xFF), int(u&0xFF)) / 127.0f, -1.0f, 1.0f); }");
			case UnpackUnorm4x8:
				decl("inline float4 unpackUnorm4x8(int v) { uint u = uint(v); return float4((u>>24)&0xFF, (u>>16)&0xFF, (u>>8)&0xFF, u&0xFF) / 255.0f; }");
			default:
		}
		return GLOBALS[g.getIndex()];
	}

	function addSamplerExpr(texExpr:TExpr, tabs:String):Void {
		switch (texExpr.e) {
			case TArray({ e: TVar(v) }, idx):
				add("_samp_");
				ident(v);
				add("[");
				addValue(idx, tabs);
				add("]");
			case TVar(v):
				add("_samp_");
				ident(v);
			default:
				throw "MslOut: unsupported texture expression";
		}
	}

	function addValue(e:TExpr, tabs:String):Void {
		switch (e.e) {
			case TBlock(el):
				var name = "_val" + (exprIds++);
				var tmp = buf;
				buf = new StringBuf();
				add("static ");
				addType(e.t);
				add(" ");
				add(name);
				add("(" + helperParamDecl + ") ");
				var el2 = el.copy();
				var last = el2[el2.length - 1];
				el2[el2.length - 1] = { e: TReturn(last), t: e.t, p: last.p };
				var e2 = { t: TVoid, e: TBlock(el2), p: e.p };
				addExpr(e2, "");
				exprValues.push(buf.toString());
				buf = tmp;
				add(name + "(" + helperArgPass + ")");
			case TIf(econd, eif, eelse):
				add("((");
				addValue(econd, tabs);
				add(") ? (");
				addValue(eif, tabs);
				add(") : (");
				addValue(eelse, tabs);
				add("))");
			case TMeta(_, _, e):
				addValue(e, tabs);
			default:
				addExpr(e, tabs);
		}
	}

	function addBlock(e:TExpr, tabs:String):Void {
		addExpr(e, tabs);
	}

	function addFloatLit(f:Float):Void {
		var str = "" + f;
		if (str.indexOf(".") == -1 && str.indexOf("e") == -1 && str.indexOf("E") == -1) {
			add(str + ".0f");
		} else {
			add(str + "f");
		}
	}

	function addExpr(e:TExpr, tabs:String):Void {
		switch (e.e) {
			case TConst(c):
				switch (c) {
					case CInt(v): add(v);
					case CFloat(f): addFloatLit(f);
					case CString(v): add('"' + v + '"');
					case CNull: add("0");
					case CBool(b): add(b ? "true" : "false");
				}
			case TVar(v):
				var acc = varAccess.get(v.id);
				if (acc == null && v.kind == Local) {
					locals.set(v.id, v);
					acc = "_l.";
					varAccess.set(v.id, acc);
				}
				if (acc != null) add(acc);
				ident(v);
			case TGlobal(g):
				add(GLOBALS[g.getIndex()]);
			case TParenthesis(e):
				add("(");
				addValue(e, tabs);
				add(")");
			case TBlock(el):
				add("{\n");
				var t2 = tabs + "\t";
				for (sub in el) {
					add(t2);
					addExpr(sub, t2);
					newLine(sub);
				}
				add(tabs);
				add("}");
			case TBinop(op, e1, e2):
				switch ([op, e1.t, e2.t]) {
					case [OpAssignOp(OpMult) | OpMult, TVec(3, VFloat), TMat3x4]:
						decl(MAT34_DECL);
						decl("inline float3 m3x4mult(float3 v, _mat3x4 m) { float4 ve = float4(v, 1.0f); return float3(dot(m.a, ve), dot(m.b, ve), dot(m.c, ve)); }");
						if (op.match(OpAssignOp(_))) {
							addValue(e1, tabs);
							add(" = ");
						}
						add("m3x4mult(");
						addValue(e1, tabs);
						add(", ");
						addValue(e2, tabs);
						add(")");
					case [OpAssignOp(OpMod) | OpMod, _, _] if (e.t != TInt):
						declMod();
						if (op.match(OpAssignOp(_))) {
							addValue(e1, tabs);
							add(" = ");
						}
						add("_hmod(");
						addValue(e1, tabs);
						add(", ");
						addValue(e2, tabs);
						add(")");
					case [OpUShr, _, _]:
						decl("inline int _ushr(int i, int j) { return int(uint(i) >> uint(j)); }");
						add("_ushr(");
						addValue(e1, tabs);
						add(", ");
						addValue(e2, tabs);
						add(")");
					case [OpEq | OpNotEq | OpLt | OpGt | OpLte | OpGte, TVec(n, _), TVec(_)]:
						var wrapFloat = switch (e.t) { case TVec(_, VFloat): true; default: false; };
						if (wrapFloat) add("float" + n + "(");
						add("(");
						addValue(e1, tabs);
						add(" ");
						add(Printer.opStr(op));
						add(" ");
						addValue(e2, tabs);
						add(")");
						if (wrapFloat) add(")");
					default:
						addValue(e1, tabs);
						add(" ");
						add(Printer.opStr(op));
						add(" ");
						addValue(e2, tabs);
				}
			case TUnop(op, e1):
				add(switch (op) {
					case OpNot: "!";
					case OpNeg: "-";
					case OpIncrement: "++";
					case OpDecrement: "--";
					case OpNegBits: "~";
					default: throw "MslOut: unsupported unop " + op;
				});
				addValue(e1, tabs);
			case TVarDecl(v, init):
				locals.set(v.id, v);
				varAccess.set(v.id, "_l.");
				if (init != null) {
					add("_l.");
					ident(v);
					add(" = ");
					addValue(init, tabs);
				} else {
					add("/*var*/");
				}
			case TCall({ e: TGlobal(SetLayout) }, _):
				// ignore
			case TCall({ e: TGlobal(g = (Texture | TextureLod)) }, args):
				var isArr2D = switch (args[0].t) { case TSampler(T2D, true): true; default: false; };
				if (isArr2D) {
					if (g == TextureLod) {
						decl("inline float4 _tex2DArrayLod(texture2d_array<float> t, sampler s, float3 uv, float lod) { return t.sample(s, uv.xy, uint(round(uv.z)), level(lod)); }");
						add("_tex2DArrayLod(");
						addValue(args[0], tabs);
						add(", ");
						addSamplerExpr(args[0], tabs);
						add(", ");
						addValue(args[1], tabs);
						add(", ");
						addValue(args[2], tabs);
						add(")");
					} else if (isVertex) {
						decl("inline float4 _tex2DArrayLod(texture2d_array<float> t, sampler s, float3 uv, float lod) { return t.sample(s, uv.xy, uint(round(uv.z)), level(lod)); }");
						add("_tex2DArrayLod(");
						addValue(args[0], tabs);
						add(", ");
						addSamplerExpr(args[0], tabs);
						add(", ");
						addValue(args[1], tabs);
						add(", 0.0f)");
					} else {
						decl("inline float4 _tex2DArray(texture2d_array<float> t, sampler s, float3 uv) { return t.sample(s, uv.xy, uint(round(uv.z))); }");
						add("_tex2DArray(");
						addValue(args[0], tabs);
						add(", ");
						addSamplerExpr(args[0], tabs);
						add(", ");
						addValue(args[1], tabs);
						add(")");
					}
				} else {
					addValue(args[0], tabs);
					add(".sample(");
					addSamplerExpr(args[0], tabs);
					add(", ");
					addValue(args[1], tabs);
					if (g == TextureLod) {
						add(", level(");
						addValue(args[2], tabs);
						add(")");
					} else if (isVertex) {
						add(", level(0.0f)");
					}
					add(")");
				}
			case TCall({ e: TGlobal(Texel) }, args):
				switch (args[0].t) {
					case TSampler(T2D, true):
						decl("inline float4 _texel2DArray(texture2d_array<float> t, int3 p, int lod) { return t.read(uint2(p.xy), uint(p.z), uint(lod)); }");
						add("_texel2DArray(");
						addValue(args[0], tabs);
						add(", ");
						addValue(args[1], tabs);
						add(", ");
						if (args.length > 2) addValue(args[2], tabs) else add("0");
						add(")");
					case TSampler(T3D, false):
						addValue(args[0], tabs);
						add(".read(uint3(");
						addValue(args[1], tabs);
						add("), uint(");
						if (args.length > 2) addValue(args[2], tabs) else add("0");
						add("))");
					default:
						addValue(args[0], tabs);
						add(".read(uint2(");
						addValue(args[1], tabs);
						add("), uint(");
						if (args.length > 2) addValue(args[2], tabs) else add("0");
						add("))");
				}
			case TCall({ e: TGlobal(TextureSize) }, args):
				switch (args[0].t) {
					case TSampler(T2D, true):
						decl("inline float3 _texSize2DArr(texture2d_array<float> t, int lod) { return float3(t.get_width(uint(lod)), t.get_height(uint(lod)), t.get_array_size()); }");
						add("_texSize2DArr(");
					case TSampler(T3D, false):
						decl("inline float3 _texSize3D(texture3d<float> t, int lod) { return float3(t.get_width(uint(lod)), t.get_height(uint(lod)), t.get_depth(uint(lod))); }");
						add("_texSize3D(");
					case TSampler(TCube, false):
						decl("inline float2 _texSizeCube(texturecube<float> t, int lod) { return float2(t.get_width(uint(lod)), t.get_height(uint(lod))); }");
						add("_texSizeCube(");
					default:
						decl("inline float2 _texSize2D(texture2d<float> t, int lod) { return float2(t.get_width(uint(lod)), t.get_height(uint(lod))); }");
						add("_texSize2D(");
				}
				addValue(args[0], tabs);
				add(", ");
				if (args.length > 1) addValue(args[1], tabs) else add("0");
				add(")");
			case TCall(v, args):
				switch (v.e) {
					case TGlobal(g):
						add(getFunName(g, args));
					default:
						addValue(v, tabs);
				}
				add("(");
				var first = true;
				for (a in args) {
					if (first) first = false else add(", ");
					addValue(a, tabs);
				}
				add(")");
			case TSwiz(sub, regs):
				switch (sub.t) {
					case TFloat:
						if (regs.length == 1) {
							addValue(sub, tabs);
						} else {
							add("float" + regs.length + "(");
							addValue(sub, tabs);
							add(")");
						}
					default:
						addValue(sub, tabs);
						add(".");
						for (r in regs) {
							add(switch (r) {
								case X: "x";
								case Y: "y";
								case Z: "z";
								case W: "w";
							});
						}
				}
			case TIf(econd, eif, eelse):
				add("if (");
				addValue(econd, tabs);
				add(") ");
				addExpr(eif, tabs);
				if (eelse != null) {
					if (!isBlock(eif)) add(";");
					add(" else ");
					addExpr(eelse, tabs);
				}
			case TDiscard:
				add("discard_fragment()");
			case TReturn(sub):
				if (sub == null) add(hasStageOut ? "return _out" : "return")
				else {
					add("return ");
					addValue(sub, tabs);
				}
			case TFor(v, it, loop):
				locals.set(v.id, v);
				varAccess.set(v.id, "_l.");
				switch (it.e) {
					case TBinop(OpInterval, e1, e2):
						var vn = "_l." + varName(v);
						add("for (" + vn + " = ");
						addValue(e1, tabs);
						add("; " + vn + " < ");
						addValue(e2, tabs);
						add("; " + vn + "++) ");
						addBlock(loop, tabs);
					default:
						throw "MslOut: unsupported for iterator";
				}
			case TWhile(cond, loop, false):
				add("do ");
				addBlock(loop, tabs + "\t");
				add(" while (");
				addValue(cond, tabs);
				add(")");
			case TWhile(cond, loop, _):
				add("while (");
				addValue(cond, tabs);
				add(") ");
				addBlock(loop, tabs);
			case TContinue:
				add("continue");
			case TBreak:
				add("break");
			case TArray(arr, index):
				addValue(arr, tabs);
				add("[");
				addValue(index, tabs);
				add("]");
			case TArrayDecl(el):
				addType(e.t);
				add("{");
				var first = true;
				for (item in el) {
					if (first) first = false else add(", ");
					addValue(item, tabs);
				}
				add("}");
			case TMeta(_, _, sub):
				addExpr(sub, tabs);
			case TField(val, name):
				addExpr(val, tabs);
				add(".");
				add(name);
			case TSyntax("code" | "msl", code, args):
				var pos = 0;
				var argRegex = ~/{(\d+)}/g;
				while (argRegex.matchSub(code, pos)) {
					var mp = argRegex.matchedPos();
					add(code.substring(pos, mp.pos));
					var idx = Std.parseInt(argRegex.matched(1));
					if (idx != null && idx < args.length) addValue(args[idx].e, tabs);
					pos = mp.pos + mp.len;
				}
				add(code.substr(pos));
			case TSyntax(_, _, _):
				// Ignore backend-specific syntax for other languages
			case TSwitch(_):
				add("/* switch */");
		}
	}

	function newLine(e:TExpr):Void {
		if (isBlock(e)) add("\n") else add(";\n");
	}

	function isBlock(e:TExpr):Bool {
		return switch (e.e) {
			case TFor(_, _, loop), TWhile(_, loop, true): isBlock(loop);
			case TBlock(_): true;
			default: false;
		};
	}

	function collectGlobals(m:Map<hxsl.Ast.TGlobal, Bool>, e:TExpr):Void {
		switch (e.e) {
			case TGlobal(g): m.set(g, true);
			default: Tools.iter(e, collectGlobals.bind(m));
		}
	}

	public function run(s:ShaderData):String {
		if (s.funs.length != 1) throw "MslOut: expected single flattened function";
		var f = s.funs[0];
		isVertex = f.kind == Vertex;

		locals = new Map();
		decls = ["#include <metal_stdlib>", "using namespace metal;"];
		buf = new StringBuf();
		exprValues = [];
		varAccess = new Map();
		inputs = [];
		hasGlobals = false;
		hasParams = false;
		foundGlobals = new Map();
		collectGlobals(foundGlobals, f.expr);

		var inVars:Array<TVar> = [];
		var outVars:Array<TVar> = [];
		var varVars:Array<TVar> = [];
		var uniformParams:Array<String> = [];
		var helperParams:Array<String> = [];
		var helperArgs:Array<String> = [];

		for (v in s.vars) {
			switch (v.kind) {
				case Input:
					inVars.push(v);
				case Output:
					outVars.push(v);
				case Var:
					varVars.push(v);
				case Local:
					locals.set(v.id, v);
					varAccess.set(v.id, "_l.");
				default:
			}
		}

		/* Build stage_in struct */
		hasStageIn = isVertex ? (inVars.length > 0) : true;
		if (hasStageIn) {
			add("struct s_in {\n");
			if (isVertex) {
				var attrIdx = 0;
				for (v in inVars) {
					var div = 0;
					if (v.qualifiers != null) {
						for (q in v.qualifiers) switch (q) {
							case PerInstance(n): div = n;
							default:
						}
					}
					add("\t");
					addVar(v);
					add(' [[attribute($attrIdx)]];\n');
					varAccess.set(v.id, "_in.");
					inputs.push({ name: v.name, index: attrIdx, type: v.type, divisor: div });
					attrIdx++;
				}
			} else {
				add("\tfloat4 _pos [[position]];\n");
				for (v in varVars) {
					var slot = varyingSlot(v.name);
					add("\t");
					addVar(v);
					if (Tools.hasQualifier(v, Flat)) add(" [[flat]]");
					add(' [[user(loc$slot)]];\n');
					varAccess.set(v.id, "_in.");
				}
			}
			add("};\n\n");
		}

		/* Build stage_out struct */
		hasStageOut = isVertex || outVars.length > 0;
		if (hasStageOut) {
			add("struct s_out {\n");
			if (isVertex) {
				add("\tfloat4 _pos [[position]];\n");
				for (v in outVars) varAccess.set(v.id, "_out.");
				for (v in varVars) {
					var slot = varyingSlot(v.name);
					add("\t");
					addVar(v);
					if (Tools.hasQualifier(v, Flat)) add(" [[flat]]");
					add(' [[user(loc$slot)]];\n');
					varAccess.set(v.id, "_out.");
				}
			} else {
				var colIdx = 0;
				for (v in outVars) {
					add("\t");
					addVar(v);
					add(' [[color(${colIdx++})]];\n');
					varAccess.set(v.id, "_out.");
				}
			}
			add("};\n\n");
		}

		/* Collect stage function parameters (globals, params, buffers, textures+samplers) */
		var texSlot = 0;
		var uboSlot = 10;
		if (hasStageIn) {
			uniformParams.push("s_in _in [[stage_in]]");
			helperParams.push("thread s_in &_in");
			helperArgs.push("_in");
		}
		if (hasStageOut) {
			helperParams.push("thread s_out &_out");
			helperArgs.push("_out");
		}
		if (isVertex) {
			if (foundGlobals.exists(VertexID)) {
				uniformParams.push("uint _vid [[vertex_id]]");
				helperParams.push("uint _vid");
				helperArgs.push("_vid");
			}
			if (foundGlobals.exists(InstanceID)) {
				uniformParams.push("uint _iid [[instance_id]]");
				helperParams.push("uint _iid");
				helperArgs.push("_iid");
			}
		} else {
			if (foundGlobals.exists(FrontFacing)) {
				uniformParams.push("bool _frontFacing [[front_facing]]");
				helperParams.push("bool _frontFacing");
				helperArgs.push("_frontFacing");
			}
		}

		for (v in s.vars) {
			if (v.kind != Global && v.kind != Param) continue;
			var vn = varName(v);
			switch (v.type) {
				case TArray(TVec(4, VFloat), SConst(sz)) if (v.kind == Global):
					if (sz > 0) {
						hasGlobals = true;
						uniformParams.push('constant float4 *$vn [[buffer(8)]]');
						helperParams.push('constant float4 *$vn');
						helperArgs.push(vn);
					}
				case TArray(TVec(4, VFloat), SConst(sz)) if (v.kind == Param):
					if (sz > 0) {
						hasParams = true;
						uniformParams.push('constant float4 *$vn [[buffer(9)]]');
						helperParams.push('constant float4 *$vn');
						helperArgs.push(vn);
					}
				case TArray(TSampler(dim, arr), SConst(count)):
					if (count > 0) {
						var tt = texTypeName(dim, arr);
						uniformParams.push('array<$tt, $count> $vn [[texture($texSlot)]]');
						uniformParams.push('array<sampler, $count> _samp_$vn [[sampler($texSlot)]]');
						helperParams.push('thread array<$tt, $count> &$vn');
						helperParams.push('thread array<sampler, $count> &_samp_$vn');
						helperArgs.push(vn);
						helperArgs.push('_samp_$vn');
						texSlot += count;
					}
				case TArray(TChannel(_), SConst(count)):
					if (count > 0) {
						uniformParams.push('array<texture2d<float>, $count> $vn [[texture($texSlot)]]');
						uniformParams.push('array<sampler, $count> _samp_$vn [[sampler($texSlot)]]');
						helperParams.push('thread array<texture2d<float>, $count> &$vn');
						helperParams.push('thread array<sampler, $count> &_samp_$vn');
						helperArgs.push(vn);
						helperArgs.push('_samp_$vn');
						texSlot += count;
					}
				case TSampler(dim, arr):
					var tt = texTypeName(dim, arr);
					uniformParams.push('$tt $vn [[texture($texSlot)]]');
					uniformParams.push('sampler _samp_$vn [[sampler($texSlot)]]');
					helperParams.push('$tt $vn');
					helperParams.push('sampler _samp_$vn');
					helperArgs.push(vn);
					helperArgs.push('_samp_$vn');
					texSlot++;
				case TChannel(_):
					uniformParams.push('texture2d<float> $vn [[texture($texSlot)]]');
					uniformParams.push('sampler _samp_$vn [[sampler($texSlot)]]');
					helperParams.push('texture2d<float> $vn');
					helperParams.push('sampler _samp_$vn');
					helperArgs.push(vn);
					helperArgs.push('_samp_$vn');
					texSlot++;
				case TBuffer(bt, _, kind):
					var addrSpace = (kind == RW || kind == RWPartial) ? "device" : "constant";
					var btypeBuf = new StringBuf();
					var saved = buf;
					buf = btypeBuf;
					addType(bt);
					buf = saved;
					var bts = btypeBuf.toString();
					uniformParams.push('$addrSpace $bts *$vn [[buffer(${uboSlot++})]]');
					helperParams.push('$addrSpace $bts *$vn');
					helperArgs.push(vn);
				default:
			}
		}

		helperParams.push("thread _Locals &_l");
		helperArgs.push("_l");
		helperParamDecl = helperParams.join(", ");
		helperArgPass = helperArgs.join(", ");

		/* Emit function body into temporary buffer so we discover all locals and helper decls first */
		var bodyBuf = new StringBuf();
		var headerBuf = buf;
		buf = bodyBuf;
		switch (f.expr.e) {
			case TBlock(el):
				for (sub in el) {
					add("\t");
					addExpr(sub, "\t");
					newLine(sub);
				}
			default:
				add("\t");
				addExpr(f.expr, "\t");
				newLine(f.expr);
		}
		buf = headerBuf;

		/* Emit shared locals struct so hoisted _valN helpers can read/write shader locals */
		var localList = Lambda.array(locals);
		localList.sort((a, b) -> Reflect.compare(a.name, b.name));
		var hasLocals = localList.length > 0 || exprValues.length > 0;
		if (hasLocals) {
			add("struct _Locals {\n");
			if (localList.length == 0) {
				add("\tint _pad;\n");
			} else {
				for (lv in localList) {
					add("\t");
					addVar(lv);
					add(";\n");
				}
			}
			add("};\n\n");
		}

		/* Emit helper functions generated by TBlock-in-value expressions */
		for (ev in exprValues) {
			add(ev);
			add("\n\n");
		}

		/* Emit entry point */
		var stageKw = isVertex ? "vertex" : "fragment";
		var retType = hasStageOut ? "s_out" : "void";
		var fnName = isVertex ? "vertex_main" : "fragment_main";
		add('$stageKw $retType $fnName(\n\t');
		add(uniformParams.join(",\n\t"));
		add("\n) {\n");
		if (hasStageOut) add("\ts_out _out = {};\n");
		if (hasLocals) add("\t_Locals _l = {};\n");
		add(bodyBuf.toString());
		if (hasStageOut) add("\treturn _out;\n");
		add("}\n");

		decls.push(buf.toString());
		buf = null;
		return decls.join("\n");
	}
}
