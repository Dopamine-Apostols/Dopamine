package bh.platform.net;

class RemoteInput {
    // Always maintains mConfirmedInputs sorted by mInputTime with AT MOST ONE entry per timestamp.
    // Overwriting an existing timestamp in-place is required for rollback: inserting a duplicate
    // causes PlayerInput.FindInputStateForTime to read the stale predicted InputState.
    public static function feed(state:Dynamic, time:UInt, bits:UInt):Void {
        var history:Array<Dynamic> = state.mConfirmedInputs;
        var i = history.length - 1;
        while (i >= 0) {
            var cur = history[i];
            var t = port.runtime.As3.toUInt(cur.mInputTime);
            if (t == time) {
                cur.mInputData = bits;
                return;
            }
            if (t < time) {
                if (i == history.length - 1) {
                    history.push(new InputState(time, bits));
                } else {
                    history.insert(i + 1, new InputState(time, bits));
                }
                return;
            }
            i--;
        }
        history.insert(0, new InputState(time, bits));
    }

    public static function bitsAt(state:Dynamic, time:UInt):UInt {
        var history:Array<Dynamic> = state.mConfirmedInputs;
        var i = history.length - 1;
        while (i >= 0) {
            if (port.runtime.As3.toUInt(history[i].mInputTime) <= time) {
                return port.runtime.As3.toUInt(history[i].mInputData);
            }
            i--;
        }
        return 0;
    }
}
