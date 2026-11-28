package bh.platform.net;

class RemoteInput {
    public static function feed(state:Dynamic, time:UInt, bits:UInt):Void {
        var history:Array<Dynamic> = state.mConfirmedInputs;
        var last:Dynamic = history.length > 0 ? history[history.length - 1] : null;
        if (last != null && port.runtime.As3.toUInt(last.mInputTime) == time) {
            last.mInputData = bits;
        } else if (last != null && port.runtime.As3.toUInt(last.mInputTime) > time) {
            state.InsertInConfirmedInOrder(new InputState(time, bits));
        } else {
            history.push(new InputState(time, bits));
        }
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
