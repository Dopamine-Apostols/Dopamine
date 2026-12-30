package port.engine;

class ReplaySimMain {
	static inline var STEP:Int = 16;
	static inline var MENU_FRAMES:Int = 30;
	static inline var BOOT_SECONDS:Int = 180;
	static inline var IDLE_LIMIT:Int = 900;
	static inline var BOOT_FRAME_MS:Int = 20;
	static var bootClock:Int = 0;
	static var lastFocused:String = "";

	static function main():Void {
		var args = Sys.args();
		#if (hldx && !replay_sim)
		if (args.length > 0 && args[0] == "--view") {
			ReplayViewApp.start(args.slice(1));
			return;
		}
		#end
		try {
			run();
		} catch (e:Dynamic) {
			Sys.println("replay-sim: stopped by an error: " + e + "\n" + haxe.CallStack.toString(haxe.CallStack.exceptionStack()));
			exit(3);
		}
	}

	static function exit(code:Int):Void {
		try port.runtime.swf.SwfSpill.shutdown() catch (_:Dynamic) {}
		Sys.exit(code);
	}

	static function run():Void {
		var args = Sys.args();
		if (args.length < 2) {
			Sys.println("usage: replay-sim <replay file> <output .json|.jsonl>");
			exit(2);
		}
		var replayPath = args[0];
		var outPath = args[1];
		var name = haxe.io.Path.withoutDirectory(replayPath);

		port.runtime.services.Launch.setArguments([]);
		BootLog.path = Sys.getEnv("BH_PORT_LOG");
		if (BootLog.path == null || BootLog.path == "") BootLog.path = "replay-sim-boot.txt";
		var appDir = Sys.getEnv("BH_PORT_APP_DIR");
		if (appDir != null && appDir != "") port.runtime.services.Launch.configure("application", appDir);
		var storageDir = Sys.getEnv("BH_PORT_STORAGE_DIR");
		if (storageDir != null && storageDir != "") port.runtime.services.Launch.configure("storage", storageDir);
		Sys.putEnv("BH_PORT_NO_SOUND", "1");

		var bytes:haxe.io.Bytes = null;
		try {
			bytes = sys.io.File.getBytes(replayPath);
		} catch (e:Dynamic) {
			fail(outPath, name, "the replay can't be read: " + e);
		}

		var began = haxe.Timer.stamp();
		var stage = new flash.display.Stage(null, 0);
		Display.start(HeapsMain.settingsPath());
		var root = new flash.display.MovieClip();
		stage.addChild(root);
		flash.Lib.current = root;
		FrameLoop.root = stage;
		stage.resized(1920, 1080);
		HeapsMain.stage = stage;
		HeapsMain.boot();

		var frame = 0;
		var menuFrames = 0;
		var phase = 0;
		var virtualMs = 0.0;
		var lastTime = -1;
		var idle = 0;
		var bootMs = 0.0;
		var simStart = 0.0;

		while (true) {
			if (phase == 2) {
				virtualMs += STEP;
				#if replay_sim
				port.runtime.As3.fixedTimer = Std.int(virtualMs);
				#else
				@:privateAccess port.runtime.As3.timerBase = haxe.Timer.stamp() - virtualMs / 1000;
				#end
			}
			#if replay_sim
			else {
				bootClock = Std.int(Math.max(bootClock + BOOT_FRAME_MS, (haxe.Timer.stamp() - began) * 1000));
				port.runtime.As3.fixedTimer = bootClock;
			}
			#end

			HeapsMain.gameFrame(frame++);
			var core:Dynamic = ScreenManager.owner;

			if (phase == 0) {
				menuFrames = core != null && Std.isOfType(HeapsMain.gameFocusedScreen(), ScreenMainMenu) ? menuFrames + 1 : 0;
				if (menuFrames >= MENU_FRAMES) {
					bootMs = (haxe.Timer.stamp() - began) * 1000;
					var data = new flash.utils.ByteArray();
					for (i in 0...bytes.length) data.writeByte(bytes.get(i));
					try {
						if (name.indexOf("[sdr]") < 0) {
							data.uncompress();
							ReplayWrite.EncryptDecryptReplay(data);
						}
						data.position = 0;
						bh.platform.GameReviewRecorder.allowReplayRecording = true;
						bh.platform.GameReviewRecorder.onMatchStart();
						core.ReplaySelected(name, new BitStream(data, 0));
					} catch (e:Dynamic) {
						fail(outPath, name, "the game's reader refused the replay: " + e);
					}
					phase = 1;
				} else if (haxe.Timer.stamp() - began > BOOT_SECONDS) {
					fail(outPath, name, "the game's start-up didn't reach the main menu (focused: " + focused() + ")");
				} else {
					var now = focused();
					if (now != lastFocused) {
						lastFocused = now;
						Sys.println("replay-sim: start-up frame " + frame + ", " + Std.int((haxe.Timer.stamp() - began) * 1000) + " ms, focused " + now);
					}
				}
				continue;
			}

			if (phase == 1) {
				virtualMs = port.runtime.As3.getTimer();
				simStart = haxe.Timer.stamp();
				phase = 2;
				continue;
			}

			var time:Int = core != null ? port.runtime.As3.toInt(core.mTimeThisTick) : 0;
			if (time != lastTime) {
				lastTime = time;
				idle = 0;
			} else if (++idle > IDLE_LIMIT) {
				break;
			}
			if (core != null && (Std.int(core.mGameState) & 2048) != 0) break;
		}

		var match = bh.platform.GameReviewRecorder.finalize(ScreenManager.owner, null);
		if (match == null) {
			fail(outPath, name, "replay produced no review data (no entities or unsupported replay version)");
		}
		match.replayFile = name;
		var moments = bh.platform.GameReviewMoments.fromMatch(match);
		var humanMetrics = bh.platform.BotHumanMetrics.compute(match);

		if (StringTools.endsWith(outPath.toLowerCase(), ".jsonl")) {
			var lines:Array<String> = [];
			lines.push(haxe.Json.stringify({
				format: "dopamine-replay-sim",
				version: match.version,
				replay: name,
				durationMs: match.durationMs,
				players: match.players.length,
				events: match.events.length,
				moments: moments.length,
				humanMetrics: humanMetrics
			}));
			for (ev in match.events) lines.push(haxe.Json.stringify(ev));
			lines.push(haxe.Json.stringify({moments: moments}));
			write(outPath, lines.join("\n") + "\n");
		} else {
			write(outPath, bh.platform.GameReviewData.toJson(match) + "\n");
		}

		var simMs = Std.int((haxe.Timer.stamp() - simStart) * 1000);
		Sys.println("replay-sim: " + name + ": " + match.events.length + " events, " + moments.length
			+ " moments, boot " + Std.int(bootMs) + " ms, sim " + simMs + " ms -> " + outPath);
		exit(0);
	}

	static function focused():String {
		var s:Dynamic = HeapsMain.gameFocusedScreen();
		if (s == null) return "nothing";
		var c = Type.getClass(s);
		return c == null ? "?" : Type.getClassName(c);
	}

	static function write(path:String, text:String):Void {
		var dir = haxe.io.Path.directory(path);
		if (dir != "" && !sys.FileSystem.exists(dir)) sys.FileSystem.createDirectory(dir);
		sys.io.File.saveContent(path + ".tmp", text);
		if (sys.FileSystem.exists(path)) sys.FileSystem.deleteFile(path);
		sys.FileSystem.rename(path + ".tmp", path);
	}

	static function fail(outPath:String, name:String, why:String):Void {
		Sys.println("replay-sim: " + name + ": " + why);
		try {
			write(outPath, haxe.Json.stringify({format: "dopamine-replay-sim", replay: name, error: why}) + "\n");
		} catch (_:Dynamic) {}
		exit(1);
	}
}
