//! DopamineBH official runtime overlay, nc_layer engine/game patches, and macOS Metal lib overlays.

use crate::platforms;
use crate::symbol_bridge::{translate_ffdec_text, translate_ffdec_token};
use crate::toolchain;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

const ENGINE_PATCHES: &[(&str, &str, &str)] = &[
    (
        "port/engine/HeapsMain.hx",
        "\t\t\tGameApp.forceOffline = true;\n",
        "\t\t\tif (Sys.getEnv(\"BH_PORT_OFFLINE\") == \"1\") GameApp.forceOffline = true;\n\t\t\tport.runtime.services.NativeAne.log = log;\n\t\t\tport.runtime.NcLog.log = log;\n\t\t\tport.runtime.RootSwf.attach(log);\n",
    ),
    ("port/engine/HeapsMain.hx", "\t\t\tDnaTelemetry.dnaDisabled = true;\n", ""),
    (
        "port/engine/HeapsMain.hx",
        "\t\t\tBootDocument.staticInit();\n",
        "\t\t\tport.runtime.NcLog.log = log;\n\t\t\tport.runtime.NcSaves.start();\n\t\t\tBootDocument.staticInit();\n",
    ),
    (
        "port/engine/HeapsMain.hx",
        "\t\ttry new HeapsMain() catch (e:Dynamic) {\n",
        "\t\t#if dopamine_metal\n\t\thxd.Window.USE_METAL = port.engine.Display.wantsMetal(settingsPath());\n\t\t#end\n\t\ttry new HeapsMain() catch (e:Dynamic) {\n",
    ),
    (
        "port/engine/Display.hx",
        "\tpublic static var renderer(default, null):String = runningRenderer();\n",
        "\tpublic static var renderer(get, never):String;\n\tstatic function get_renderer():String return runningRenderer();\n",
    ),
    (
        "port/engine/Display.hx",
        "\t\t#elseif hlsdl\n\t\treturn \"opengl\";\n",
        "\t\t#elseif hlsdl\n\t\t#if dopamine_metal\n\t\tif (hxd.Window.USE_METAL) return \"metal\";\n\t\t#end\n\t\treturn \"opengl\";\n",
    ),
    (
        "port/engine/Display.hx",
        "\tpublic static var settings(default, null):EngineSettings = new EngineSettings();\n",
        "\tpublic static function wantsMetal(settingsPath:Null<String>):Bool {\n\t\t#if dopamine_metal\n\t\tvar envR = Sys.getEnv(\"DOPAMINE_RENDERER\");\n\t\tif (envR != null && envR != \"\") {\n\t\t\tvar r = StringTools.trim(envR).toLowerCase();\n\t\t\tif (r == \"metal\") return true;\n\t\t\tif (r == \"opengl\" || r == \"gl\") return false;\n\t\t}\n\t\tif (settingsPath != null) {\n\t\t\tvar cfg = EngineSettings.load(settingsPath);\n\t\t\tif (cfg.renderer == \"opengl\") return false;\n\t\t\tif (cfg.renderer == \"metal\") return true;\n\t\t}\n\t\treturn port.runtime.DopaminePerf.archTag() == 1;\n\t\t#else\n\t\treturn false;\n\t\t#end\n\t}\n\n\tpublic static var settings(default, null):EngineSettings = new EngineSettings();\n",
    ),
    (
        "port/engine/EngineSettings.hx",
        "\tpublic static final RENDERERS = [\"opengl\", \"dx11\", \"dx12\", \"vulkan\"];\n",
        "\tpublic static final RENDERERS = [\"metal\", \"opengl\", \"dx11\", \"dx12\", \"vulkan\"];\n",
    ),
    (
        "port/engine/EngineSettings.hx",
        "\tpublic var renderer:String = #if hlsdl \"opengl\" #else \"dx11\" #end;\n",
        "\tpublic var renderer:String = #if (hlsdl && dopamine_metal) \"metal\" #elseif hlsdl \"opengl\" #else \"dx11\" #end;\n",
    ),
    (
        "port/engine/HeapsMain.hx",
        "\t\trenderTick(e);\n",
        "\t\trenderTick(e);\n\t\tport.runtime.NcOverlay.frame(e);\n",
    ),
    (
        "port/engine/HeapsMain.hx",
        "\t\trunGameFrame();\n\t\te.popTarget();\n",
        "\t\trunGameFrame();\n\t\tif (shot != null) port.runtime.NcOverlay.draw(e, true);\n\t\te.popTarget();\n",
    ),
    (
        "port/runtime/As3.hx",
        "        return {\n            width: 0,\n            height: 0,\n            addEventListener: function(type:Dynamic, listener:Dynamic):Void {},\n            maximize: function():Void {},\n            restore: function():Void {},\n            notifyUser: function(type:Dynamic):Void {}\n        };\n",
        "        return NcWindow.get();\n",
    ),
    (
        "port/engine/WindowInput.hx",
        "\t\tflash.desktop.NativeApplication.nativeApplication.activeWindow = on ? window : null;\n",
        "\t\tflash.desktop.NativeApplication.nativeApplication.activeWindow = on ? window : null;\n\t\tport.runtime.NcWindow.focus(on);\n",
    ),
    (
        "flash/desktop/NativeApplication.hx",
        "        Sys.exit(errorCode);\n",
        "        flash.net.SharedObject.flushAll();\n        port.runtime.services.NativeAne.disposeAll();\n        Sys.exit(errorCode);\n",
    ),
    (
        "flash/net/SharedObject.hx",
        "    public function clear():Void {\n",
        "    public static function flushAll():Void {\n        for (shared in opened) try shared.flush() catch (e:Dynamic) port.runtime.NcLog.say(\"saves: \" + e);\n    }\n\n    public function clear():Void {\n",
    ),
    (
        "flash/desktop/Clipboard.hx",
        "\t\tif (system && isText(format)) return hxd.System.setClipboardText(data == null ? \"\" : Std.string(data));\n",
        "\t\tif (system && Std.isOfType(data, flash.display.BitmapData)) return port.runtime.NcWindow.clipboardBitmap(data);\n\t\tif (system && isText(format)) return hxd.System.setClipboardText(data == null ? \"\" : Std.string(data));\n",
    ),
    (
        "flash/desktop/ClipboardFormats.hx",
        "ClipboardFormats return cast -1;\n",
        "ClipboardFormats return cast \"air:bitmap\";\n",
    ),
    (
        "flash/net/Socket.hx",
        "        return Std.int(input().readUnsignedInt());\n",
        "        return input().readInt();\n",
    ),
    (
        "openfl/net/URLLoader.hx",
        "\tpublic function run():HttpResult {\n\t\tvar result = new HttpResult(url);\n",
        "\tvar redirect:Null<String> = null;\n\n\tpublic function run():HttpResult {\n\t\tvar result = attempt();\n\t\tfor (_ in 0...5) {\n\t\t\tif (result.status < 300 || result.status >= 400 || redirect == null) break;\n\t\t\turl = port.runtime.NcWindow.redirected(url, redirect);\n\t\t\tredirect = null;\n\t\t\tresult = attempt();\n\t\t}\n\t\treturn result;\n\t}\n\n\tfunction attempt():HttpResult {\n\t\tvar result = new HttpResult(url);\n",
    ),
    (
        "openfl/net/URLLoader.hx",
        "\t\t\t\tif (!failed) result.body = output.getBytes();\n\t\t\t}\n",
        "\t\t\t\tif (!failed) result.body = output.getBytes();\n\t\t\t}\n\t\t\tif (http.responseHeaders != null)\n\t\t\t\tfor (name in http.responseHeaders.keys())\n\t\t\t\t\tif (name.toLowerCase() == \"location\") redirect = http.responseHeaders.get(name);\n",
    ),
];

const GAME_PATCHES: &[(&str, &str, &str)] = &[
    (
        "HttpCall.hx",
        "var_4823(var_12447.data,var_14604);",
        "var_4823(port.runtime.AirCoerce.forCallee(var_4823, 0, var_12447.data),var_14604);",
    ),
    (
        "GameApp.hx",
        "         port.runtime.As3.nativeWindow(_loc4_).width = param1;\n         port.runtime.As3.nativeWindow(_loc4_).height = param2;\n",
        "         port.runtime.NcWindow.resize(param1,param2);\n",
    ),
];

fn patch_text(text: &str, old: &str, new: &str, where_: &str, optional: bool) -> Result<String, String> {
    let n = text.matches(old).count();
    if n == 1 {
        return Ok(text.replacen(old, new, 1));
    }
    if optional {
        println!("  | note: optional patch skipped in {where_} (matched {n} times)");
        return Ok(text.to_string());
    }
    Err(format!("anchor matched {n} times in {where_}: {}", old.trim().chars().take(80).collect::<String>()))
}

fn log_lines(text: &str) -> (String, usize) {
    let mut out = String::with_capacity(text.len());
    let mut count = 0usize;
    for line in text.split_inclusive('\n') {
        let trimmed = line.trim_start();
        if let Some(eq_pos) = trimmed.find(" = ") {
            let lhs = &trimmed[..eq_pos];
            let rhs = &trimmed[eq_pos + 3..];
            if lhs.starts_with("_loc")
                && lhs.ends_with('_')
                && lhs[4..lhs.len() - 1].bytes().all(|b| b.is_ascii_digit())
                && (rhs.starts_with("port.runtime.As3.coerceString(\"[ChecksumManager")
                    || rhs.starts_with("(port.runtime.As3.coerceString(\"[ChecksumManager")
                    || rhs.starts_with("port.runtime.As3.coerceString((\"[ChecksumManager")
                    || rhs.starts_with("(port.runtime.As3.coerceString((\"[ChecksumManager"))
                && line.trim_end().ends_with(';')
            {
                let stripped = line.trim_end_matches(['\r', '\n']);
                out.push_str(stripped);
                out.push_str(&format!(" port.runtime.NcLog.say({lhs});\n"));
                count += 1;
                continue;
            }
        }
        out.push_str(line);
    }
    (out, count)
}

fn find_http_call_fallback(text: &str) -> Option<(String, String)> {
    // Match: \b(var_\d+)\((var_\d+)\.data,(var_\d+)\);
    let bytes = text.as_bytes();
    let mut i = 0usize;
    while i + 12 < bytes.len() {
        if text[i..].starts_with("var_") && (i == 0 || !(bytes[i - 1].is_ascii_alphanumeric() || bytes[i - 1] == b'_')) {
            let mut j = i + 4;
            while j < bytes.len() && bytes[j].is_ascii_digit() { j += 1; }
            if j > i + 4 && bytes.get(j) == Some(&b'(') {
                let v1 = &text[i..j];
                let k_start = j + 1;
                if text[k_start..].starts_with("var_") {
                    let mut k = k_start + 4;
                    while k < bytes.len() && bytes[k].is_ascii_digit() { k += 1; }
                    if k > k_start + 4 && text[k..].starts_with(".data,var_") {
                        let v2 = &text[k_start..k];
                        let m_start = k + 6;
                        let mut m = m_start + 4;
                        while m < bytes.len() && bytes[m].is_ascii_digit() { m += 1; }
                        if m > m_start + 4 && text[m..].starts_with(");") {
                            let v3 = &text[m_start..m];
                            let old = text[i..m + 2].to_string();
                            let new = format!("{v1}(port.runtime.AirCoerce.forCallee({v1}, 0, {v2}.data),{v3});");
                            return Some((old, new));
                        }
                    }
                }
            }
        }
        i += 1;
    }
    None
}

fn walk_hx_files(root: &Path, out: &mut Vec<PathBuf>) {
    let Ok(rd) = fs::read_dir(root) else { return };
    let mut entries: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|e| e.path())).collect();
    entries.sort();
    for p in entries {
        if p.is_dir() {
            walk_hx_files(&p, out);
        } else if p.extension().and_then(|s| s.to_str()) == Some("hx") {
            out.push(p);
        }
    }
}

pub fn apply_metal_lib_overlays(root: &Path, overlay: &Path) -> Result<(), String> {
    let heaps_dir = toolchain::haxelib_dir(root, "heaps");
    let hlsdl_dir = toolchain::haxelib_dir(root, "hlsdl");

    // 1. h3d/Engine.hx
    let eng_src = fs::read_to_string(heaps_dir.join("h3d/Engine.hx"))
        .map_err(|e| e.to_string())?
        .replace("\r\n", "\n");
    let eng_patched = patch_text(
        &eng_src,
        "\t\t#if js\n\t\tdriver = js.Browser.supported ? new h3d.impl.GlDriver(antiAlias) : new h3d.impl.NullDriver();\n\t\t#else\n\t\tdriver = new h3d.impl.GlDriver(antiAlias);\n\t\t#end\n",
        "\t\t#if (hlsdl && dopamine_metal)\n\t\tif( hxd.Window.USE_METAL )\n\t\t\tdriver = new h3d.impl.MetalDriver(antiAlias);\n\t\telse\n\t\t#end\n\t\t#if js\n\t\tdriver = js.Browser.supported ? new h3d.impl.GlDriver(antiAlias) : new h3d.impl.NullDriver();\n\t\t#else\n\t\tdriver = new h3d.impl.GlDriver(antiAlias);\n\t\t#end\n",
        "h3d/Engine.hx",
        false,
    )?;
    fs::create_dir_all(overlay.join("h3d")).map_err(|e| e.to_string())?;
    fs::write(overlay.join("h3d/Engine.hx"), eng_patched).map_err(|e| e.to_string())?;

    // 2. hxd/Window.hl.hx
    let win_src = fs::read_to_string(heaps_dir.join("hxd/Window.hl.hx"))
        .map_err(|e| e.to_string())?
        .replace("\r\n", "\n");
    let win_patched = patch_text(
        &win_src,
        "\t#if heaps_vulkan\n\tpublic static var USE_VULKAN = false;\n\t#end\n",
        "\t#if heaps_vulkan\n\tpublic static var USE_VULKAN = false;\n\t#end\n\t#if dopamine_metal\n\tpublic static var USE_METAL = false;\n\t#end\n",
        "hxd/Window.hl.hx",
        false,
    )?;
    let win_patched = patch_text(
        &win_patched,
        "\t\t#if heaps_vulkan\n\t\tif( USE_VULKAN ) sdlFlags |= sdl.Window.SDL_WINDOW_VULKAN;\n\t\t#end\n",
        "\t\t#if heaps_vulkan\n\t\tif( USE_VULKAN ) sdlFlags |= sdl.Window.SDL_WINDOW_VULKAN;\n\t\t#end\n\t\t#if dopamine_metal\n\t\tif( USE_METAL ) sdlFlags |= sdl.Window.SDL_WINDOW_METAL;\n\t\t#end\n",
        "hxd/Window.hl.hx",
        false,
    )?;
    fs::create_dir_all(overlay.join("hxd")).map_err(|e| e.to_string())?;
    fs::write(overlay.join("hxd/Window.hl.hx"), win_patched).map_err(|e| e.to_string())?;

    // 3. sdl/Window.hx
    let sdl_src = fs::read_to_string(hlsdl_dir.join("sdl/Window.hx"))
        .map_err(|e| e.to_string())?
        .replace("\r\n", "\n");
    let sdl_patched = patch_text(
        &sdl_src,
        "\tvar win : WinPtr;\n\tvar glctx : GLContext;\n",
        "\tvar win : WinPtr;\n\tvar glctx : GLContext;\n\tvar isMetal : Bool = false;\n",
        "sdl/Window.hx",
        false,
    )?;
    let sdl_patched = patch_text(
        &sdl_patched,
        "\t\twhile( true ) {\n\t\t\twin = winCreateEx(x, y, width, height, sdlFlags);\n\t\t\tif( win == null ) throw \"Failed to create window\";\n\t\t\tglctx = winGetGLContext(win);\n\t\t\tif( glctx == null || !GL.init() || !testGL() ) {\n\t\t\t\tdestroy();\n\t\t\t\tif( Sdl.onGlContextRetry() ) continue;\n\t\t\t\tSdl.onGlContextError();\n\t\t\t}\n\t\t\tbreak;\n\t\t}\n",
        "\t\t#if dopamine_metal\n\t\tisMetal = (sdlFlags & SDL_WINDOW_METAL) != 0;\n\t\t#end\n\t\twhile( true ) {\n\t\t\twin = winCreateEx(x, y, width, height, sdlFlags);\n\t\t\tif( win == null ) throw \"Failed to create window\";\n\t\t\tif( !isMetal ) {\n\t\t\t\tglctx = winGetGLContext(win);\n\t\t\t\tif( glctx == null || !GL.init() || !testGL() ) {\n\t\t\t\t\tdestroy();\n\t\t\t\t\tif( Sdl.onGlContextRetry() ) continue;\n\t\t\t\t\tSdl.onGlContextError();\n\t\t\t\t}\n\t\t\t}\n\t\t\tbreak;\n\t\t}\n",
        "sdl/Window.hx",
        false,
    )?;
    let sdl_patched = patch_text(
        &sdl_patched,
        "\tfunction set_vsync(v) {\n\t\tif( vsync == v ) return v;\n\t\tsetVsync(v);\n\t\treturn vsync = v;\n\t}\n",
        "\tfunction set_vsync(v) {\n\t\tif( vsync == v ) return v;\n\t\t#if dopamine_metal\n\t\tif( isMetal ) h3d.impl.MetalDriver.setVsyncNative(v); else\n\t\t#end\n\t\tsetVsync(v);\n\t\treturn vsync = v;\n\t}\n",
        "sdl/Window.hx",
        false,
    )?;
    let sdl_patched = patch_text(
        &sdl_patched,
        "\tpublic function renderTo() {\n\t\twinRenderTo(win, glctx);\n\t}\n",
        "\tpublic function renderTo() {\n\t\tif( !isMetal ) winRenderTo(win, glctx);\n\t}\n",
        "sdl/Window.hx",
        false,
    )?;
    let sdl_patched = patch_text(
        &sdl_patched,
        "\t\twinSwapWindow(win);\n",
        "\t\tif( !isMetal ) winSwapWindow(win);\n",
        "sdl/Window.hx",
        false,
    )?;
    fs::create_dir_all(overlay.join("sdl")).map_err(|e| e.to_string())?;
    fs::write(overlay.join("sdl/Window.hx"), sdl_patched).map_err(|e| e.to_string())?;
    Ok(())
}

pub fn assemble_official_overlay(
    root: &Path,
    work: &Path,
    game_src: &Path,
    stubs_dir: &Path,
    runtime_dir: &Path,
    ref_to_local: &HashMap<String, String>,
) -> Result<PathBuf, String> {
    let overlay = work.join("build/dopamine-overlay");
    if overlay.exists() {
        fs::remove_dir_all(&overlay).map_err(|e| e.to_string())?;
    }
    fs::create_dir_all(&overlay).map_err(|e| e.to_string())?;

    // 1. Copy DopamineBH official runtime
    let off_runtime = root.join("engine/official/runtime");
    let mut off_files = Vec::new();
    walk_hx_files(&off_runtime, &mut off_files);
    for p in off_files {
        let rel = p.strip_prefix(&off_runtime).unwrap();
        let dst = overlay.join(rel);
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        fs::copy(&p, &dst).map_err(|e| e.to_string())?;
    }

    // 2. Apply ENGINE_PATCHES
    for &(rel, old, new) in ENGINE_PATCHES {
        let target = overlay.join(rel);
        let source = if target.exists() {
            target.clone()
        } else if stubs_dir.join(rel).exists() {
            stubs_dir.join(rel)
        } else if runtime_dir.join(rel).exists() {
            runtime_dir.join(rel)
        } else {
            return Err(format!("engine patch source missing: {rel}"));
        };
        let text = fs::read_to_string(&source).map_err(|e| e.to_string())?;
        let patched = patch_text(&text, old, new, rel, false)?;
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        fs::write(&target, patched).map_err(|e| e.to_string())?;
    }

    // 3. Apply GAME_PATCHES
    let mut game_patches: HashMap<String, Vec<(String, String)>> = HashMap::new();
    for &(rel_raw, old_raw, new_raw) in GAME_PATCHES {
        let (rel, old, new) = if !ref_to_local.is_empty() {
            let p = Path::new(rel_raw);
            let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or(rel_raw);
            let ext = p.extension().and_then(|s| s.to_str()).unwrap_or("");
            let mapped_stem = translate_ffdec_token(stem, ref_to_local);
            let mapped_rel = if ext.is_empty() {
                mapped_stem
            } else {
                format!("{mapped_stem}.{ext}")
            };
            (
                mapped_rel,
                translate_ffdec_text(old_raw, ref_to_local),
                translate_ffdec_text(new_raw, ref_to_local),
            )
        } else {
            (rel_raw.to_string(), old_raw.to_string(), new_raw.to_string())
        };
        game_patches.entry(rel).or_default().push((old, new));
    }

    let mut game_files = Vec::new();
    walk_hx_files(game_src, &mut game_files);
    let mut logged = 0usize;
    for path in game_files {
        let rel = path.strip_prefix(game_src).unwrap().to_string_lossy().replace('\\', "/");
        let text = fs::read_to_string(&path).map_err(|e| e.to_string())?;
        let mut changed = text.clone();
        if let Some(patches) = game_patches.remove(&rel) {
            for (mut old, mut new) in patches {
                if rel == "HttpCall.hx" && changed.matches(&old).count() != 1 {
                    if let Some((fo, fn_)) = find_http_call_fallback(&changed) {
                        old = fo;
                        new = fn_;
                    }
                }
                changed = patch_text(&changed, &old, &new, &format!("game {rel}"), rel.starts_with("Class_"))?;
            }
        }
        let (after_log, c) = log_lines(&changed);
        changed = after_log;
        logged += c;
        if changed != text {
            let target = overlay.join(&rel);
            if let Some(parent) = target.parent() {
                fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            fs::write(&target, changed).map_err(|e| e.to_string())?;
        }
    }

    if platforms::current().hxml_extra_defines().contains(&"dopamine_metal") {
        apply_metal_lib_overlays(root, &overlay)?;
    }

    println!("  | overlay ready at {} ({logged} checksum log hooks)", overlay.display());
    Ok(overlay)
}
