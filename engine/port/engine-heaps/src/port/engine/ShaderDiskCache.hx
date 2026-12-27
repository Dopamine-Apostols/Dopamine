package port.engine;

class ShaderDiskCache extends h3d.impl.ShaderCache {
	static var instance:ShaderDiskCache = null;

	static var _hits = 0;
	static var _compiled = 0;
	public static var hits(get, null):Int;
	public static var compiled(get, null):Int;

	static function get_hits():Int {
		#if (hlsdl && dopamine_metal)
		if (hxd.Window.USE_METAL) return h3d.impl.MetalDriver.cacheHits();
		#end
		return _hits;
	}

	static function get_compiled():Int {
		#if (hlsdl && dopamine_metal)
		if (hxd.Window.USE_METAL) return h3d.impl.MetalDriver.cacheCompiled();
		#end
		return _compiled;
	}

	var dirty = false;

	public static function install(storageDirectory:String):Void {
		if (Sys.getEnv("BH_PORT_SHADER_CACHE") == "0") return;
		var dir = Sys.getEnv("BH_PORT_CACHE_DIR");
		if (dir == null || dir == "") dir = haxe.io.Path.join([storageDirectory, "BhPort", "Cache"]);
		try sys.FileSystem.createDirectory(dir) catch (e:Dynamic) return;
		#if hldx
		instance = new ShaderDiskCache(haxe.io.Path.join([dir, "shaders-" + #if dx12 "dx12" #else "dx11" #end + ".cache"]));
		h3d.impl.Driver.setShaderCache(instance);
		#elseif (hlsdl && dopamine_metal)
		if (hxd.Window.USE_METAL) {
			h3d.impl.MetalDriver.setCachePath(haxe.io.Path.join([dir, "shaders-metal.binarchive"]));
			return;
		}
		instance = new ShaderDiskCache(haxe.io.Path.join([dir, "shaders-gl.cache"]));
		h3d.impl.Driver.setShaderCache(instance);
		#elseif hlsdl
		instance = new ShaderDiskCache(haxe.io.Path.join([dir, "shaders-gl.cache"]));
		h3d.impl.Driver.setShaderCache(instance);
		#end
	}

	override public function resolveShaderBinary(source:String, ?configurationKey = "") {
		var key = configurationKey == null ? "" : configurationKey;
		var bytes = super.resolveShaderBinary(source, key);
		if (bytes != null) _hits++;
		return bytes;
	}

	override public function saveCompiledShader(source:String, bytes:haxe.io.Bytes, ?configurationKey = "", ?saveToFile = true) {
		var key = configurationKey == null ? "" : configurationKey;
		if (data != null && data.get(key + haxe.crypto.Md5.encode(source)) == bytes) return;
		_compiled++;
		super.saveCompiledShader(source, bytes, key, false);
		dirty = true;
	}

	#if hlsdl
	public static function tryLoadGlProgram(program:sdl.GL.Program, source:String, configKey:String):Bool {
		if (instance == null || program == null) return false;
		var bytes = instance.resolveShaderBinary(source, configKey);
		if (bytes == null || bytes.length <= 4) return false;
		var ok = GlBinaryNative.load_program_binary(program, bytes.getData(), bytes.length);
		if (!ok) {
			_hits--;
		}
		return ok;
	}

	public static function prepareGlProgram(program:sdl.GL.Program):Void {
		if (instance == null || program == null) return;
		GlBinaryNative.program_binary_retrievable(program);
	}

	public static function saveGlProgram(program:sdl.GL.Program, source:String, configKey:String):Void {
		if (instance == null || program == null) return;
		var len = 0;
		var raw = GlBinaryNative.get_program_binary(program, len);
		if (raw != null && len > 4) {
			var bytes = raw.toBytes(len);
			instance.saveCompiledShader(source, bytes, configKey, false);
		}
	}
	#end

	public static function flush():Void {
		#if (hlsdl && dopamine_metal)
		if (hxd.Window.USE_METAL) {
			h3d.impl.MetalDriver.flushCache();
			return;
		}
		#end
		if (instance == null || !instance.dirty) return;
		instance.dirty = false;
		instance.save();
	}
}

#if hlsdl
@:hlNative("sdl", "gl_")
private extern class GlBinaryNative {
	static function program_binary_retrievable(p:sdl.GL.Program):Void;
	static function get_program_binary(p:sdl.GL.Program, outLen:hl.Ref<Int>):hl.Bytes;
	static function load_program_binary(p:sdl.GL.Program, data:hl.Bytes, len:Int):Bool;
}
#end
