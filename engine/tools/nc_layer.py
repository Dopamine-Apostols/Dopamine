"""new-client's layer over an engine export: the official game's build files, with no change to the engine.

    python nc_layer.py --engine DIR --game-src DIR [--out official]

writes into the engine folder:

- ``official/overlay/``: new-client's ``runtime/`` and the patched copies of the few engine and game files it changes,
  last on the class path so they win;
- ``build-official-<renderer>.hxml``: the engine's ``build-<renderer>.hxml`` with the raw game as the game, no
  ``-D bifrost``, the overlay last, and ``official/game-<renderer>.hl`` as the output.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

LAYER = Path(__file__).resolve().parents[1]
RUNTIME = LAYER / "runtime"
BIFROST = (LAYER / "bifrost-gen", LAYER / "bifrost-stubs")
RENDERERS = ("dx11", "dx12")
LOGGED_TAGS = ("ChecksumManager",)

ENGINE_PATCHES = [
    ("port/engine/HeapsMain.hx",
     "\t\tport.runtime.DopaminePerf.init(port.runtime.services.Launch.storageDirectory());\n",
     "\t\tport.runtime.DopaminePerf.init(port.runtime.services.Launch.storageDirectory());\n"
     "\t\tport.runtime.ModManager.init(port.runtime.services.Launch.applicationDirectory(), port.runtime.services.Launch.storageDirectory(), log);\n"),
    ("port/runtime/services/Files.hx",
     "    public static function exists(path:String):Bool {\n        #if sys\n        return path != \"\" && sys.FileSystem.exists(path);\n",
     "    public static function exists(path:String):Bool {\n        #if sys\n        if (path == \"\") return false;\n        if (port.runtime.ModManager.existsOverride(path)) return true;\n        return sys.FileSystem.exists(path);\n"),
    ("port/runtime/services/Files.hx",
     "    public static function isDirectory(path:String):Bool {\n        #if sys\n        return exists(path) && sys.FileSystem.isDirectory(path);\n",
     "    public static function isDirectory(path:String):Bool {\n        #if sys\n        if (port.runtime.ModManager.existsOverride(path)) return false;\n        return exists(path) && sys.FileSystem.isDirectory(path);\n"),
    ("port/runtime/services/Files.hx",
     "    public static function size(path:String):Float {\n        #if sys\n        return exists(path) && !isDirectory(path) ? sys.FileSystem.stat(path).size : 0;\n",
     "    public static function size(path:String):Float {\n        #if sys\n        var modSize = port.runtime.ModManager.sizeOverride(path);\n        if (modSize >= 0) return modSize;\n        return exists(path) && !isDirectory(path) ? sys.FileSystem.stat(path).size : 0;\n"),
    ("port/runtime/services/Files.hx",
     "    public static function readBytes(path:String):Bytes {\n        #if sys\n        if (!exists(path) || isDirectory(path)) throw new ServiceError(3003, \"File does not exist: \" + path);\n        return sys.io.File.getBytes(path);\n",
     "    public static function readBytes(path:String):Bytes {\n        #if sys\n        var modBytes = port.runtime.ModManager.readBytesOverride(path);\n        if (modBytes != null) return modBytes;\n        if (!exists(path) || isDirectory(path)) throw new ServiceError(3003, \"File does not exist: \" + path);\n        return sys.io.File.getBytes(path);\n"),
    ("flash/filesystem/FileStream.hx",
     "    var buffer:Null<FileBuffer> = null;\n",
     "    var buffer:Null<FileBuffer> = null;\n    var openedPath:Null<String> = null;\n"),
    ("flash/filesystem/FileStream.hx",
     "        var opened = new FileBuffer(file.nativePath, fileMode);\n        opened.bigEndian = !littleEndian;\n        buffer = opened;\n",
     "        var opened = new FileBuffer(file.nativePath, fileMode);\n        opened.bigEndian = !littleEndian;\n        buffer = opened;\n        openedPath = fileMode == FileMode.READ ? file.nativePath : null;\n"),
    ("flash/filesystem/FileStream.hx",
     "    public function readBytes(bytes:ByteArray, offset:UInt = 0, length:UInt = 0):Void {\n        ByteArrayBridge.readInto(stream(), bytes, offset, length);\n    }\n",
     "    public function readBytes(bytes:ByteArray, offset:UInt = 0, length:UInt = 0):Void {\n        ByteArrayBridge.readInto(stream(), bytes, offset, length);\n        if (openedPath != null) port.runtime.ModManager.noteRead(openedPath, bytes);\n    }\n"),
    ("flash/display/Loader.hx",
     "\t\tif (isSwf(buffer)) {\n"
     "\t\t\tinfo.contentType = \"application/x-shockwave-flash\";\n"
     "\t\t\tvar domain = context != null && context.applicationDomain != null ? context.applicationDomain\n"
     "\t\t\t\t: new flash.system.ApplicationDomain(flash.system.ApplicationDomain.currentDomain);\n"
     "\t\t\tinfo.applicationDomain = domain;\n"
     "\t\t\tvar source:haxe.io.Bytes = buffer;\n"
     "\t\t\tvar job = port.runtime.swf.SwfInflate.start(source, buffer.length);\n"
     "\t\t\tif (job != null) {\n"
     "\t\t\t\tinfo.bytesLoaded = buffer.length;\n"
     "\t\t\t\tinfo.bytesTotal = buffer.length;\n"
     "\t\t\t\tcomplete(job.wait, function() {\n"
     "\t\t\t\t\treturn swfLoaded(new port.runtime.swf.SwfLibrary(job.source, job.length, null, job.body), domain, job.length);\n"
     "\t\t\t\t});\n"
     "\t\t\t\treturn;\n"
     "\t\t\t}\n"
     "\t\t\tloaded = swfLoaded(new port.runtime.swf.SwfLibrary(buffer, buffer.length), domain, buffer.length);\n",
     "\t\tif (isSwf(buffer)) {\n"
     "\t\t\tvar swfSourcePath = port.runtime.ModManager.takeLoadedPath(buffer);\n"
     "\t\t\tinfo.contentType = \"application/x-shockwave-flash\";\n"
     "\t\t\tvar domain = context != null && context.applicationDomain != null ? context.applicationDomain\n"
     "\t\t\t\t: new flash.system.ApplicationDomain(flash.system.ApplicationDomain.currentDomain);\n"
     "\t\t\tinfo.applicationDomain = domain;\n"
     "\t\t\tvar source:haxe.io.Bytes = buffer;\n"
     "\t\t\tvar job = port.runtime.swf.SwfInflate.start(source, buffer.length);\n"
     "\t\t\tif (job != null) {\n"
     "\t\t\t\tinfo.bytesLoaded = buffer.length;\n"
     "\t\t\t\tinfo.bytesTotal = buffer.length;\n"
     "\t\t\t\tcomplete(job.wait, function() {\n"
     "\t\t\t\t\treturn swfLoaded(new port.runtime.swf.SwfLibrary(job.source, job.length, null, job.body), domain, job.length, swfSourcePath);\n"
     "\t\t\t\t});\n"
     "\t\t\t\treturn;\n"
     "\t\t\t}\n"
     "\t\t\tloaded = swfLoaded(new port.runtime.swf.SwfLibrary(buffer, buffer.length), domain, buffer.length, swfSourcePath);\n"),
    ("flash/display/Loader.hx",
     "\tfunction swfLoaded(library:port.runtime.swf.SwfLibrary, domain:flash.system.ApplicationDomain, length:Int):flash.display.DisplayObject {\n"
     "\t\tport.runtime.swf.SwfSymbols.register(domain, library);\n",
     "\tfunction swfLoaded(library:port.runtime.swf.SwfLibrary, domain:flash.system.ApplicationDomain, length:Int, ?sourcePath:String):flash.display.DisplayObject {\n"
     "\t\tport.runtime.swf.SwfSymbols.register(domain, library);\n"
     "\t\tport.runtime.ModManager.applySwfOverlays(sourcePath, domain, library);\n"),
    ("flash/media/Sound.hx",
     "\t\t\tvar bytes = sys.io.File.getBytes(pathOf(url));\n",
     "\t\t\tvar p = pathOf(url);\n\t\t\tvar modBytes = port.runtime.ModManager.readBytesOverride(p);\n\t\t\tvar bytes = modBytes != null ? modBytes : sys.io.File.getBytes(p);\n"),
    ("port/engine/HeapsMain.hx",
     "\t\t\tGameApp.forceOffline = true;\n",
     "\t\t\tif (Sys.getEnv(\"BH_PORT_OFFLINE\") == \"1\") GameApp.forceOffline = true;\n"
     "\t\t\tport.runtime.services.NativeAne.log = log;\n\t\t\tport.runtime.NcLog.log = log;\n"
     "\t\t\tport.runtime.RootSwf.attach(log);\n"),
    ("port/engine/HeapsMain.hx", "\t\t\tDnaTelemetry.dnaDisabled = true;\n", ""),
    ("port/engine/HeapsMain.hx",
     "\t\t\tBootDocument.staticInit();\n",
     "\t\t\tport.runtime.NcLog.log = log;\n\t\t\tport.runtime.NcSaves.start();\n\t\t\tBootDocument.staticInit();\n"),
    ("port/engine/HeapsMain.hx",
     "\t\ttry new HeapsMain() catch (e:Dynamic) {\n",
     "\t\t#if dopamine_metal\n"
     "\t\thxd.Window.USE_METAL = port.engine.Display.wantsMetal(settingsPath());\n"
     "\t\t#end\n"
     "\t\ttry new HeapsMain() catch (e:Dynamic) {\n"),
    ("port/engine/Display.hx",
     "\tpublic static var renderer(default, null):String = runningRenderer();\n",
     "\tpublic static var renderer(get, never):String;\n\tstatic function get_renderer():String return runningRenderer();\n"),
    ("port/engine/Display.hx",
     "\t\t#elseif hlsdl\n\t\treturn \"opengl\";\n",
     "\t\t#elseif hlsdl\n"
     "\t\t#if dopamine_metal\n\t\tif (hxd.Window.USE_METAL) return \"metal\";\n\t\t#end\n"
     "\t\treturn \"opengl\";\n"),
    ("port/engine/Display.hx",
     "\tpublic static var settings(default, null):EngineSettings = new EngineSettings();\n",
     "\tpublic static function wantsMetal(settingsPath:Null<String>):Bool {\n"
     "\t\t#if dopamine_metal\n"
     "\t\tvar envR = Sys.getEnv(\"DOPAMINE_RENDERER\");\n"
     "\t\tif (envR != null && envR != \"\") {\n"
     "\t\t\tvar r = StringTools.trim(envR).toLowerCase();\n"
     "\t\t\tif (r == \"metal\") return true;\n"
     "\t\t\tif (r == \"opengl\" || r == \"gl\") return false;\n"
     "\t\t}\n"
     "\t\tif (settingsPath != null) {\n"
     "\t\t\tvar cfg = EngineSettings.load(settingsPath);\n"
     "\t\t\tif (cfg.renderer == \"opengl\") return false;\n"
     "\t\t\tif (cfg.renderer == \"metal\") return true;\n"
     "\t\t}\n"
     "\t\treturn port.runtime.DopaminePerf.archTag() == 1;\n"
     "\t\t#else\n"
     "\t\treturn false;\n"
     "\t\t#end\n"
     "\t}\n\n"
     "\tpublic static var settings(default, null):EngineSettings = new EngineSettings();\n"),
    ("port/engine/EngineSettings.hx",
     "\tpublic static final RENDERERS = [\"opengl\", \"dx11\", \"dx12\", \"vulkan\"];\n",
     "\tpublic static final RENDERERS = [\"metal\", \"opengl\", \"dx11\", \"dx12\", \"vulkan\"];\n"),
    ("port/engine/EngineSettings.hx",
     "\tpublic var renderer:String = #if hlsdl \"opengl\" #else \"dx11\" #end;\n",
     "\tpublic var renderer:String = #if (hlsdl && dopamine_metal) \"metal\" #elseif hlsdl \"opengl\" #else \"dx11\" #end;\n"),
    ("port/engine/HeapsMain.hx",
     "\t\trenderTick(e);\n",
     "\t\trenderTick(e);\n\t\tport.runtime.NcOverlay.frame(e);\n"),
    ("port/engine/HeapsMain.hx",
     "\t\trunGameFrame();\n\t\te.popTarget();\n",
     "\t\trunGameFrame();\n\t\tif (shot != null) port.runtime.NcOverlay.draw(e, true);\n\t\te.popTarget();\n"),
    ("port/runtime/As3.hx",
     "        return {\n            width: 0,\n            height: 0,\n"
     "            addEventListener: function(type:Dynamic, listener:Dynamic):Void {},\n"
     "            maximize: function():Void {},\n            restore: function():Void {},\n"
     "            notifyUser: function(type:Dynamic):Void {}\n        };\n",
     "        return NcWindow.get();\n"),
    ("port/engine/WindowInput.hx",
     "\t\tflash.desktop.NativeApplication.nativeApplication.activeWindow = on ? window : null;\n",
     "\t\tflash.desktop.NativeApplication.nativeApplication.activeWindow = on ? window : null;\n"
     "\t\tport.runtime.NcWindow.focus(on);\n"),
    ("flash/desktop/NativeApplication.hx", "        Sys.exit(errorCode);\n",
     "        port.runtime.NcPresence.shutdown();\n        flash.net.SharedObject.flushAll();\n        port.runtime.services.NativeAne.disposeAll();\n        Sys.exit(errorCode);\n"),
    ("flash/net/SharedObject.hx", "    public function clear():Void {\n",
     "    public static function flushAll():Void {\n"
     "        for (shared in opened) try shared.flush() catch (e:Dynamic) port.runtime.NcLog.say(\"saves: \" + e);\n"
     "    }\n\n    public function clear():Void {\n"),
    ("flash/desktop/Clipboard.hx",
     "\t\tif (system && isText(format)) return hxd.System.setClipboardText(data == null ? \"\" : Std.string(data));\n",
     "\t\tif (system && Std.isOfType(data, flash.display.BitmapData)) return port.runtime.NcWindow.clipboardBitmap(data);\n"
     "\t\tif (system && isText(format)) return hxd.System.setClipboardText(data == null ? \"\" : Std.string(data));\n"),
    ("flash/desktop/ClipboardFormats.hx", "ClipboardFormats return cast -1;\n", "ClipboardFormats return cast \"air:bitmap\";\n"),
    ("flash/net/Socket.hx", "        return Std.int(input().readUnsignedInt());\n", "        return input().readInt();\n"),
    ("openfl/net/URLLoader.hx", "\tpublic function run():HttpResult {\n\t\tvar result = new HttpResult(url);\n",
     "\tvar redirect:Null<String> = null;\n\n\tpublic function run():HttpResult {\n\t\tvar result = attempt();\n"
     "\t\tfor (_ in 0...5) {\n\t\t\tif (result.status < 300 || result.status >= 400 || redirect == null) break;\n"
     "\t\t\turl = port.runtime.NcWindow.redirected(url, redirect);\n\t\t\tredirect = null;\n\t\t\tresult = attempt();\n\t\t}\n"
     "\t\treturn result;\n\t}\n\n\tfunction attempt():HttpResult {\n\t\tvar result = new HttpResult(url);\n"),
    ("openfl/net/URLLoader.hx", "\t\t\t\tif (!failed) result.body = output.getBytes();\n\t\t\t}\n",
     "\t\t\t\tif (!failed) result.body = output.getBytes();\n\t\t\t}\n"
     "\t\t\tif (http.responseHeaders != null)\n\t\t\t\tfor (name in http.responseHeaders.keys())\n"
     "\t\t\t\t\tif (name.toLowerCase() == \"location\") redirect = http.responseHeaders.get(name);\n"),
]

PREVIEW_START = "      public function UpdatePlayerPreviews():Void\n      {\n"
CLEAR_START = "      override public function OnClearScreen():Void\n      {\n"
DESTROY_START = "      override public function OnDestroyScreen():Void\n      {\n"
STATS_WRITE = ("      public function method_6586(param1:Dynamic, param2:String, param3:String = null, param4:Bool = false):Void\n"
               "      {\n")

GAME_PATCHES = [
    ("HttpCall.hx",
     "var_4823(var_12447.data,var_14604);",
     "var_4823(port.runtime.AirCoerce.forCallee(var_4823, 0, var_12447.data),var_14604);"),
    ("GameApp.hx", "         port.runtime.As3.nativeWindow(_loc4_).width = param1;\n"
     "         port.runtime.As3.nativeWindow(_loc4_).height = param2;\n",
     "         port.runtime.NcWindow.resize(param1,param2);\n"),
    # Platform bootstrap & feature hooks (Bot DI/Recovery, Discord Rich Presence, Input Display)
    ("GameApp.hx",
     "      public static function main():Void\n      {\n         GameApp.startup();\n      }\n",
     "      public static function main():Void\n      {\n         bh.platform.Platform.init();\n         GameApp.startup();\n      }\n"),
    ("GameApp.hx",
     "         Lib.current.stage.addChild(GameApp.mainInstance);\n         GameApp.mainInstance.Init();\n      }\n",
     "         Lib.current.stage.addChild(GameApp.mainInstance);\n         GameApp.mainInstance.Init();\n         bh.platform.Hooks.gameCreated.fire1(GameApp.mainInstance);\n      }\n"),
    ("GameCore.hx",
     "      public function setGameState(param1:UInt):Void\n      {\n",
     "      public function setGameState(param1:UInt):Void\n      {\n         bh.platform.Hooks.gameStateChanging.fire2(gameState,param1);\n"),
    ("GameCore.hx",
     "      public function onKeyDown(param1:KeyboardEvent):Void\n      {\n",
     "      public function onKeyDown(param1:KeyboardEvent):Void\n      {\n         if(bh.platform.Hooks.keyDown.fireUntilHandled1(param1)) return;\n"),
    ("GameCore.hx",
     "      public function method_984():Bool\n      {\n",
     "      public function method_984():Bool\n      {\n         bh.platform.Hooks.simulationFrame.fire1(this);\n"),
    ("Main.hx",
     "      public function onEnterFrame(param1:Event):Void\n      {\n",
     "      public function onEnterFrame(param1:Event):Void\n      {\n         bh.platform.Hooks.frameStarting.fire0();\n"),
    ("ScreenBase.hx",
     "            OnCreateScreen();\n",
     "            OnCreateScreen();\n            bh.platform.Hooks.screenCreated.fire1(this);\n"),
    ("SavedData.hx",
     "         SavedData.store = param1;\n      }\n",
     "         SavedData.store = param1;\n         bh.platform.Hooks.settingsAttached.fire1(param1);\n      }\n"),
    ("Localization.hx",
     "               port.runtime.As3.setIndex(_loc8_.h, _loc6_, _loc7_);\n            }\n         }\n      }\n",
     "               port.runtime.As3.setIndex(_loc8_.h, _loc6_, _loc7_);\n            }\n         }\n         bh.platform.Hooks.stringsLoaded.fire1(this);\n      }\n"),
    ("PlayerInput.hx",
     "      public function method_8299(param1:UInt):Void\n      {\n",
     "      public function method_8299(param1:UInt):Void\n      {\n         if(bh.platform.Hooks.inputSampling.fireUntilHandled2(this,param1)) return;\n"),
    ("PlayerInput.hx",
     "            var_14079 = port.runtime.As3.toUInt(_loc7_);\n         }\n      }\n",
     "            var_14079 = port.runtime.As3.toUInt(_loc7_);\n         }\n         bh.platform.Hooks.inputSampled.fire3(this,param1,var_14079);\n      }\n"),
    ("ScreenTrainingMenu.hx",
     "         method_6074(Class_571.Bot_ResetMode,\"UI_TrainingSettings_Bot_Reset_Mode\",4);\n      }\n",
     "         method_6074(Class_571.Bot_ResetMode,\"UI_TrainingSettings_Bot_Reset_Mode\",4);\n         bh.platform.Hooks.trainingMenuBuilt.fire1(this);\n      }\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_7520(param1:Class_704):Void\n      {\n",
     "      override public function method_7520(param1:Class_704):Void\n      {\n         if(bh.platform.Hooks.trainingRowState.fireUntilHandled2(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function UpdateValuesFromExternalSource(param1:Class_704):Void\n      {\n",
     "      override public function UpdateValuesFromExternalSource(param1:Class_704):Void\n      {\n         if(bh.platform.Hooks.trainingRowValue.fireUntilHandled2(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_2960(param1:Class_704, param2:Int):Bool\n      {\n",
     "      override public function method_2960(param1:Class_704, param2:Int):Bool\n      {\n         if(bh.platform.Hooks.trainingRowChange.fireUntilHandled3(this,param1,param2)) return true;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_599(param1:Class_704):Void\n      {\n",
     "      override public function method_599(param1:Class_704):Void\n      {\n         if(bh.platform.net.TrainingSync.onMenuAction(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_8833():Void\n      {\n",
     "      override public function method_8833():Void\n      {\n         if(bh.platform.net.TrainingSync.onMenuClose(this)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "                  if(!(!port.runtime.As3.toBool(_loc15_) && _loc7_))\n",
     "                  if(!(!port.runtime.As3.toBool(_loc15_) && _loc7_ && (!bh.platform.OnlineTraining.active || bh.platform.OnlineTraining.isBot(_loc14_))))\n"),
    # Ranked 1v1 & 2v2 and unranked/private 1v1 loading screens: stat panels alongside/above the legend cards (cards untouched)
    ("ScreenMatchPreviewRanked1v1.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreviewRanked1v1.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked1v1.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreview.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreview.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreview.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    # Online Training Mode (2v2 P2P rollback, shared pause/step, deterministic seed, multi-human bot check)
    ("GameCore.hx",
     "         var_14909 = new Level(this);\n         if(param2 == null)\n         {\n",
     "         var_14909 = new Level(this);\n         if(param2 == null) { param2 = bh.platform.net.PeerTraining.takeSeed(); }\n         if(param2 == null)\n         {\n"),
    ("GameCore.hx",
     "      public function BeginStatePause():Void\n      {\n",
     "      public function BeginStatePause():Void\n      {\n         if(bh.platform.Hooks.pauseMenuPausing.fireUntilHandled1(this)) return;\n"),
    ("GameCore.hx",
     "      public function method_5055():Bool\n      {\n",
     "      public function method_5055():Bool\n      {\n         if(ScreenManager.screenTrainingMenu != null && port.runtime.As3.toBool(ScreenManager.screenTrainingMenu.isActive)) return true;\n"),
    ("GameCore.hx",
     "         _loc4_ = (_loc2_) ? mServerTimeThisTick : mTimeThisTick;\n         _loc5_ = (_loc2_) ? mServerTimeLastTick : var_1192;\n",
     "         bh.platform.Hooks.beforeSimulation.fire1(this);\n         _loc4_ = (_loc2_) ? mServerTimeThisTick : mTimeThisTick;\n         _loc5_ = (_loc2_) ? mServerTimeLastTick : var_1192;\n"),
    ("GameCore.hx",
     "                  _loc11_.mPlayerInput.method_8299(_loc7_);\n               }\n            }\n",
     "                  _loc11_.mPlayerInput.method_8299(_loc7_);\n               }\n            }\n            bh.platform.Hooks.inputsFlushed.fire1(_loc7_);\n"),
    ("GameCore.hx",
     "            SoundManager.var_15487 = _loc17_;\n",
     "            SoundManager.var_15487 = _loc17_;\n            bh.platform.net.TrainingSync.onSimStep(this,_loc17_);\n"),
    ("GameCore.hx",
     "               else if((method_3212()))\n               {\n                  return true;\n               }\n",
     "               else if(bh.platform.net.TrainingSync.pauseKey(this,\"F7\",0))\n               {\n                  return true;\n               }\n               else if((method_3212()))\n               {\n                  return true;\n               }\n"),
    ("GameCore.hx",
     "            case 37:\n               if(method_2376(GetTimeHeld(param1,param2)))\n",
     "            case 37:\n               if(bh.platform.net.TrainingSync.pauseKey(this,\"F6\",GetTimeHeld(param1,param2))) return true;\n               if(method_2376(GetTimeHeld(param1,param2)))\n"),
    ("GameCore.hx",
     "            case 38:\n               if(method_2623(GetTimeHeld(param1,param2)))\n",
     "            case 38:\n               if(bh.platform.net.TrainingSync.pauseKey(this,\"F5\",GetTimeHeld(param1,param2))) return true;\n               if(method_2623(GetTimeHeld(param1,param2)))\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            SetClientReactSettings(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            SetClientReactSettings(param1,param2);\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            return SetClientDeathSettings(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            return SetClientDeathSettings(param1,param2);\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            method_6061(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            method_6061(param1,param2);\n"),
    # Profile Analyzer: dropdown hooks across HubScreenLobby, HubScreenFriends, HubScreenClan, ScreenParty + UI input hook
    ("HubScreenLobby.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenLobby.hx",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n"),
    ("HubScreenFriends.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenFriends.hx",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n"),
    ("HubScreenClan.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenClan.hx",
     "         UpdateDropdownOptions();\n      }\n",
     "         UpdateDropdownOptions();\n         bh.platform.Hooks.dropdownBuilt.fire1(this);\n      }\n"),
    ("ScreenParty.hx",
     "            mPortraitTypeViewedLast = port.runtime.As3.toUInt(_loc3_);\n         }\n         return port.runtime.As3.toUInt(port.runtime.As3.toInt(mDropdownMenu.mOptionCallbacks.length)) > 0;\n",
     "            mPortraitTypeViewedLast = port.runtime.As3.toUInt(_loc3_);\n         }\n         bh.platform.Hooks.dropdownBuilt.fire1(this);\n         return port.runtime.As3.toUInt(port.runtime.As3.toInt(mDropdownMenu.mOptionCallbacks.length)) > 0;\n"),
    ("ScreenManager.hx",
     "      public static function HandleInput(param1:Int):Bool\n      {\n",
     "      public static function HandleInput(param1:Int):Bool\n      {\n         if(bh.platform.Hooks.uiInput.fireUntilHandled1(param1)) return true;\n"),
    # Crossover & Epic/Mythic Animation Toggle: revert signature anims/VFX/SFX to parent legend while keeping skin model
    ("ActivePower.hx",
     "         var _loc8_:PowerType = cast(mPowerType);\n"
     "         var _loc9_:Entity = mOwnerEnt;\n",
     "         var _loc8_:PowerType = cast(mPowerType);\n"
     "         var _loc9_:Entity = mOwnerEnt;\n"
     "         bh.platform.CrossoverToggle.beginPower(_loc9_,_loc8_);\n"),
    ("ActivePower.hx",
     "         var _loc2_:Entity = mOwnerEnt;\n",
     "         var _loc2_:Entity = mOwnerEnt;\n"
     "         bh.platform.CrossoverToggle.beginPower(_loc2_,_loc1_);\n"),
    ("ActivePower.hx",
     "               _loc10_ = mOwnerEnt.mCosmetic_RotationOffsetY;\n"
     "               _loc11_ = port.runtime.As3.coerceString(_loc8_.soundName);\n",
     "               _loc10_ = bh.platform.CrossoverToggle.shouldRevertPower(mOwnerEnt,mPowerType) ? null : mOwnerEnt.mCosmetic_RotationOffsetY;\n"
     "               _loc11_ = port.runtime.As3.coerceString(_loc8_.soundName);\n"),
    ("PowerType.hx",
     "            if(param1 != null)\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(param1.mCostumeID);\n"
     "            }\n"
     "            if(param2 != null)\n"
     "            {\n"
     "               _loc8_ = port.runtime.As3.toUInt(param2.mSpawnBotID);\n"
     "            }\n",
     "            if(param1 != null)\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(param1.mCostumeID);\n"
     "            }\n"
     "            if(param2 != null)\n"
     "            {\n"
     "               _loc8_ = port.runtime.As3.toUInt(param2.mSpawnBotID);\n"
     "            }\n"
     "            if(bh.platform.CrossoverToggle.consumeRevert(this))\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(bh.platform.CrossoverToggle.baseCostumeId(param1));\n"
     "               param3 = null;\n"
     "            }\n"),
    ("CombatState.hx",
     "                  _loc24_ = cast(_loc10_.mCosmetic_RotationOffsetY);\n",
     "                  _loc24_ = bh.platform.CrossoverToggle.shouldRevertPower(_loc10_,param2) ? null : cast(_loc10_.mCosmetic_RotationOffsetY);\n"),
    ("Entity.hx",
     "            if(port.runtime.As3.hasKey(StringMap.reserved, _loc5_))\n"
     "            {\n"
     "               return (cast _loc6_.getReserved(_loc5_) : GfxType);\n"
     "            }\n"
     "            return (cast port.runtime.As3.index(_loc6_.h, _loc5_) : GfxType);\n"
     "         }\n"
     "         return param1;\n"
     "      }\n",
     "            if(bh.platform.CrossoverToggle.shouldRevertCostumeGfx(this)) return param1;\n"
     "            if(port.runtime.As3.hasKey(StringMap.reserved, _loc5_))\n"
     "            {\n"
     "               return (cast _loc6_.getReserved(_loc5_) : GfxType);\n"
     "            }\n"
     "            return (cast port.runtime.As3.index(_loc6_.h, _loc5_) : GfxType);\n"
     "         }\n"
     "         return param1;\n"
     "      }\n"),
    # Game Review: live match recording, rollback sync, replay sidecar save, and scoreboard/replays buttons
    ("GameCore.hx",
     "            mCombatManager.ClearHitQueue();\n",
     "            mCombatManager.ClearHitQueue();\n"
     "            bh.platform.GameReviewRecorder.onRollback(this,_loc7_);\n"),
    ("GameCore.hx",
     "            _loc17_ = port.runtime.As3.toUInt(port.runtime.As3.numeric('+', _loc17_, 16));\n",
     "            _loc17_ = port.runtime.As3.toUInt(port.runtime.As3.numeric('+', _loc17_, 16));\n"
     "            bh.platform.GameReviewRecorder.onSimTick(this,_loc17_);\n"),
    ("Entity.hx",
     "         mDodgeDuration = port.runtime.As3.toUInt(_loc16_.mDodgeID);\n",
     "         mDodgeDuration = port.runtime.As3.toUInt(_loc16_.mDodgeID);\n"
     "         bh.platform.GameReviewRecorder.onDodge(this,param1,param2);\n"),
    ("Entity.hx",
     "            mbCosmetic_WasHitThisFrame = true;\n",
     "            mbCosmetic_WasHitThisFrame = true;\n"
     "            bh.platform.GameReviewRecorder.onDash(this,param1);\n"),
    ("Entity.hx",
     "         mLastTimeDroppedThrough = port.runtime.As3.toUInt(0);\n"
     "         var _loc7_:Float = (param2) ? 0.86 : 1.0;\n",
     "         mLastTimeDroppedThrough = port.runtime.As3.toUInt(0);\n"
     "         bh.platform.GameReviewRecorder.onJump(this,param1);\n"
     "         var _loc7_:Float = (param2) ? 0.86 : 1.0;\n"),
    ("Entity.hx",
     "         var _loc6_:Moment = cast(owner.mMomentManager.LogMoment_Kill(param1,_loc4_,this));\n",
     "         bh.platform.GameReviewRecorder.onKill(this,_loc4_,param1);\n"
     "         var _loc6_:Moment = cast(owner.mMomentManager.LogMoment_Kill(param1,_loc4_,this));\n"),
    ("CombatManager.hx",
     "         var _loc5_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param2.sourceEntID)) : Entity);\n"
     "         var _loc6_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param3.sourceEntID)) : Entity);\n",
     "         var _loc5_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param2.sourceEntID)) : Entity);\n"
     "         var _loc6_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param3.sourceEntID)) : Entity);\n"
     "         bh.platform.GameReviewRecorder.onClash(owner,param1,_loc5_,_loc6_);\n"),
    ("CombatManager.hx",
     "         if(param3.mCombatBroadcast.mEquippedItem != null)\n"
     "         {\n"
     "            param3.mCombatBroadcast.mEquippedItem.mDamageTakenWhileEquipped += param4;\n"
     "         }\n"
     "      }\n",
     "         if(param3.mCombatBroadcast.mEquippedItem != null)\n"
     "         {\n"
     "            param3.mCombatBroadcast.mEquippedItem.mDamageTakenWhileEquipped += param4;\n"
     "         }\n"
     "         bh.platform.GameReviewRecorder.onDamage(param1,param2,param3,param4,param5,param7);\n"
     "      }\n"),
    ("CombatState.hx",
     "            if(!port.runtime.As3.toBool(_loc7_.mbIsTaunt) && !port.runtime.As3.toBool(_loc7_.mbIsThrow) && mActivePower != null && !port.runtime.As3.toBool(mActivePower.bBackgroundPower))\n"
     "            {\n",
     "            if(!port.runtime.As3.toBool(_loc7_.mbIsTaunt) && !port.runtime.As3.toBool(_loc7_.mbIsThrow) && mActivePower != null && !port.runtime.As3.toBool(mActivePower.bBackgroundPower))\n"
     "            {\n"
     "               bh.platform.GameReviewRecorder.onPowerUsed(mActivePower.mOwnerEnt,param1,_loc7_,param2);\n"),
    ("CombatState.hx",
     "            _loc13_.mThrownTimeStamp = param1;\n",
     "            _loc13_.mThrownTimeStamp = param1;\n"
     "            bh.platform.GameReviewRecorder.onThrowUsed(owner,param1,_loc13_.mThrownByEntID,_loc13_.mItemType);\n"),
    ("ReplayWrite.hx",
     "            mFileStream.open(_loc11_,FileMode.WRITE);\n"
     "            mFileStream.writeBytes(mBitStream.mByteList);\n"
     "            mFileStream.close();\n",
     "            mFileStream.open(_loc11_,FileMode.WRITE);\n"
     "            mFileStream.writeBytes(mBitStream.mByteList);\n"
     "            mFileStream.close();\n"
     "            bh.platform.GameReviewRecorder.onReplaySaved(_loc11_.nativePath);\n"),
    ("ScreenScoreboard.hx",
     "         OnInitDisplayWithParams(param1,param2,param3);\n"
     "         activate();\n",
     "         OnInitDisplayWithParams(param1,param2,param3);\n"
     "         activate();\n"
     "         bh.platform.GameReview.onScoreboardShown(this,param3);\n"),
    ("ScreenScoreboard.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.GameReview.onScoreboardCleared();\n"),
    ("ScreenScoreboard.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.GameReview.onScoreboardCleared();\n"),
    ("SubScreenReplays.hx",
     "      override public function OnInitDisplay():Void\n"
     "      {\n",
     "      override public function OnInitDisplay():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplaysOpened(this);\n"),
    ("SubScreenReplays.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.GameReview.onReplaysCleared();\n"),
    ("SubScreenReplays.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.GameReview.onReplaysCleared();\n"),
    ("SubScreenReplays.hx",
     "      override public function OnDropFocus():Void\n"
     "      {\n",
     "      override public function OnDropFocus():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "            PreviewFile(_loc4_.mFile.name,_loc8_);\n",
     "            PreviewFile(_loc4_.mFile.name,_loc8_);\n"
     "            bh.platform.GameReview.onReplayPreviewed(_loc4_.mFile.name);\n"),
    ("SubScreenReplays.hx",
     "         RenderFolderPreview();\n",
     "         RenderFolderPreview();\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "      public function RenderEmptyPreview():Void\n"
     "      {\n",
     "      public function RenderEmptyPreview():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "      public function RenderPreviewError(param1:Bool):Void\n"
     "      {\n",
     "      public function RenderPreviewError(param1:Bool):Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
]


class LayerError(Exception):
    pass


def patched(text: str, old: str, new: str, where: str) -> str:
    if text.count(old) != 1:
        raise LayerError(f"anchor not found once in {where}: {old.strip()[:80]}")
    return text.replace(old, new)


def log_lines(text: str) -> tuple[str, int]:
    pattern = re.compile(r'^(\s*)(_loc\d+_) = \(?port\.runtime\.As3\.coerceString\(\(?"\[(' + "|".join(LOGGED_TAGS)
                         + r')\b.*;\s*$')
    lines = text.splitlines(keepends=True)
    count = 0
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            lines[i] = line.rstrip("\r\n") + f" port.runtime.NcLog.say({match.group(2)});\n"
            count += 1
    return "".join(lines), count


def bifrost_hooks() -> list[tuple[str, str, str]]:
    path = BIFROST[0] / "hooks.json"
    if not path.exists():
        return []
    import json
    return [(h["file"], h["anchor"] + h.get("replaces", ""), h["anchor"] + h["insert"])
            for h in json.loads(path.read_text(encoding="utf-8"))]


def write_overlay(engine: Path, game_src: Path, overlay: Path) -> int:
    shutil.rmtree(overlay, ignore_errors=True)
    for base in (RUNTIME, *BIFROST):
        for path in sorted(base.rglob("*.hx")) if base.exists() else []:
            target = overlay / path.relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    for rel, old, new in ENGINE_PATCHES:
        target = overlay / rel
        source = target if target.exists() else engine / "src" / rel
        if not source.exists():
            source = engine / "runtime" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(patched(source.read_text(encoding="utf-8"), old, new, f"engine src/{rel}"), encoding="utf-8")
    game: dict[str, list[tuple[str, str]]] = {}
    for rel, old, new in GAME_PATCHES + bifrost_hooks():
        game.setdefault(rel, []).append((old, new))
    logged = 0
    for path in sorted(game_src.rglob("*.hx")):
        rel = path.relative_to(game_src).as_posix()
        text = path.read_text(encoding="utf-8")
        changed = text
        for old, new in game.pop(rel, []):
            changed = patched(changed, old, new, f"game {rel}")
        changed, count = log_lines(changed)
        logged += count
        if changed != text:
            target = overlay / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(changed, encoding="utf-8")
    if game:
        raise LayerError(f"game files to patch not found: {', '.join(game)}")
    return logged


def official_hxml(template: str, game_src: Path, overlay: Path, renderer: str, out: str) -> str:
    lines = template.splitlines()
    game_line = next((i for i, line in enumerate(lines) if line.startswith("--class-path ")), None)
    if game_line is None:
        raise LayerError("the engine's hxml names no class path")
    old_game = lines[game_line].removeprefix("--class-path ").strip()
    result = []
    for i, line in enumerate(lines):
        if i == game_line:
            line = f"--class-path {game_src.as_posix()}"
        elif line.startswith("--macro include("):
            line = line.replace(f"['{old_game}']", f"['{game_src.as_posix()}']")
        elif line.strip() == "-D bifrost":
            continue
        elif line.startswith("--hl "):
            line = f"--hl {out}/game-{renderer}.hl"
        elif line.startswith("#"):
            line = f"# the official game on the Heaps engine, {renderer} (new-client's nc_layer.py)"
        result.append(line)
    result.append(f"--class-path {overlay.as_posix()}")
    return "\n".join(result) + "\n"


def make(engine: Path, game_src: Path, out: str = "official") -> str:
    engine, game_src = engine.resolve(), game_src.resolve()
    folder = engine / out
    folder.mkdir(parents=True, exist_ok=True)
    overlay = folder / "overlay"
    logged = write_overlay(engine, game_src, overlay)
    for renderer in RENDERERS:
        template = (engine / f"build-{renderer}.hxml").read_text(encoding="utf-8")
        (engine / f"build-{out}-{renderer}.hxml").write_text(
            official_hxml(template, game_src, overlay, renderer, out), encoding="utf-8")
    return f"official layer: overlay {overlay} ({logged} game messages logged), build-{out}-<renderer>.hxml"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--game-src", type=Path, required=True)
    p.add_argument("--out", default="official")
    a = p.parse_args(argv)
    try:
        print(make(a.engine, a.game_src, a.out))
        return 0
    except (LayerError, OSError) as e:
        print(f"nc_layer: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
