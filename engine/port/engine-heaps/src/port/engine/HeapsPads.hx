package port.engine;

import port.runtime.input.PadHandle;

private class PadEntry {
	public var pad:hxd.Pad;
	public var handle:PadHandle;
	public var last:Array<Float>;
	public var changedAt:Float;
	public var lastConfig:hxd.Pad.PadConfig;
	public var btnIdx:Array<Int>;
	public var axisIdx:Array<Int>;

	public function new(pad:hxd.Pad, handle:PadHandle, total:Int, btnCount:Int, axisCount:Int) {
		this.pad = pad;
		this.handle = handle;
		this.last = [];
		this.last.resize(total);
		for (i in 0...total) this.last[i] = 0.0;
		this.changedAt = -1.0;
		this.lastConfig = null;
		this.btnIdx = [];
		this.btnIdx.resize(btnCount);
		this.axisIdx = [];
		this.axisIdx.resize(axisCount);
	}
}

class HeapsPads {
	static final BUTTONS = ["A", "B", "X", "Y", "LEFT_SHOULDER", "RIGHT_SHOULDER", "BACK", "START", "LEFT_STICK",
		"RIGHT_STICK", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT"];
	static final AXES = ["LEFT_X", "LEFT_Y", "RIGHT_X", "RIGHT_Y", "TRIGGER_LEFT", "TRIGGER_RIGHT"];

	static var pads:Array<PadEntry> = [];
	static var pollSnap:Array<PadEntry> = [];

	public static function start(connected:(pad:PadHandle, announce:Bool) -> Void):Void {
		var starting = true;
		flash.ui.GameInputDevice.onRead = function() {
			if (InputTiming.waitingForRead) InputTiming.gameRead(haxe.Timer.stamp());
		};
		hxd.Pad.wait(function(pad) {
			var handle = new PadHandle(pad.index, pad.name);
			var entry = new PadEntry(pad, handle, BUTTONS.length + AXES.length, BUTTONS.length, AXES.length);
			syncConfig(entry);
			pads.push(entry);
			BootLog.log("input: pad " + pad.index + " connected" + (starting ? " (at start)" : "") + ": " + pad.name);
			pad.onDisconnect = function() {
				BootLog.log("input: pad " + pad.index + " disconnected: " + pad.name);
				pads.remove(entry);
				handle.onDisconnect();
			};
			connected(handle, !starting);
		});
		@:privateAccess hxd.Pad.syncPads();
		starting = false;
	}

	static function syncConfig(entry:PadEntry):Void {
		var config = entry.pad.config;
		entry.lastConfig = config;
		if (config == null) {
			for (i in 0...BUTTONS.length) entry.btnIdx[i] = -1;
			for (j in 0...AXES.length) entry.axisIdx[j] = -1;
			return;
		}
		var b = entry.btnIdx;
		b[0] = config.A;
		b[1] = config.B;
		b[2] = config.X;
		b[3] = config.Y;
		b[4] = config.LB;
		b[5] = config.RB;
		b[6] = config.back;
		b[7] = config.start;
		b[8] = config.analogClick;
		b[9] = config.ranalogClick;
		b[10] = config.dpadUp;
		b[11] = config.dpadDown;
		b[12] = config.dpadLeft;
		b[13] = config.dpadRight;
		var a = entry.axisIdx;
		a[0] = config.analogX;
		a[1] = config.analogY;
		a[2] = config.ranalogX;
		a[3] = config.ranalogY;
		a[4] = config.LT;
		a[5] = config.RT;
	}

	static inline function side(v:Float):Int {
		return v >= 0.5 ? 1 : v <= -0.5 ? -1 : 0;
	}

	public static function poll():Void {
		// On Windows DX11 (hldx), sync XInputGetState right before Brawlhalla samples PlayerInput.
		#if hldx
		@:privateAccess hxd.Pad.syncPads();
		#end
		var count = pads.length;
		if (count == 0) return;
		pollSnap.resize(0);
		for (i in 0...count) pollSnap.push(pads[i]);
		for (pIdx in 0...count) {
			var entry = pollSnap[pIdx];
			var pad = entry.pad;
			if (entry.lastConfig != pad.config) syncConfig(entry);
			var changed = false;
			var bIdx = entry.btnIdx;
			var aIdx = entry.axisIdx;
			var last = entry.last;
			var buttons = pad.buttons;
			for (i in 0...BUTTONS.length) {
				var at = bIdx[i];
				var down = at >= 0 && buttons[at] == true ? 1.0 : 0.0;
				if (down != last[i]) {
					changed = true;
					last[i] = down;
					if (WindowInput.logInput)
						BootLog.log("input: pad " + pad.index + " " + BUTTONS[i] + (down == 1 ? " down" : " up"));
					entry.handle.onButton(BUTTONS[i], down == 1);
				}
			}
			var values = pad.values;
			var vLen = values.length;
			for (j in 0...AXES.length) {
				var at = aIdx[j];
				var value:Float = at >= 0 && at < vLen ? values[at] : 0;
				if (Math.isNaN(value)) value = 0;
				if (j == 1 || j == 3) value = -value;
				var k = BUTTONS.length + j;
				if (value != last[k]) {
					changed = true;
					var before = last[k];
					if (WindowInput.logInput && side(value) != side(before))
						BootLog.log("input: pad " + pad.index + " " + AXES[j] + " " + (Math.round(value * 100) / 100));
					last[k] = value;
					entry.handle.onAxis(AXES[j], value);
				}
			}
			if (changed) entry.changedAt = InputTiming.padChanged(entry.changedAt, pad.name, haxe.Timer.stamp());
		}
		pollSnap.resize(0);
	}
}
