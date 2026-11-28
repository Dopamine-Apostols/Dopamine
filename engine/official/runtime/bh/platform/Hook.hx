package bh.platform;

class Hook {
    public var name:String;
    var handlers:Array<Dynamic> = [];

    public function new(name:String) {
        this.name = name;
    }

    public function add(handler:Dynamic):Void {
        if (handler == null || handlers.indexOf(handler) >= 0) return;
        var next = handlers.copy();
        next.push(handler);
        handlers = next;
    }

    public function remove(handler:Dynamic):Void {
        var i = handlers.indexOf(handler);
        if (i < 0) return;
        var next = handlers.copy();
        next.splice(i, 1);
        handlers = next;
    }

    public function fire0():Void {
        run(0, null, null, null, false);
    }

    public function fire1(a:Dynamic):Void {
        run(1, a, null, null, false);
    }

    public function fire2(a:Dynamic, b:Dynamic):Void {
        run(2, a, b, null, false);
    }

    public function fire3(a:Dynamic, b:Dynamic, c:Dynamic):Void {
        run(3, a, b, c, false);
    }

    public function fireUntilHandled1(a:Dynamic):Bool {
        return run(1, a, null, null, true);
    }

    public function fireUntilHandled2(a:Dynamic, b:Dynamic):Bool {
        return run(2, a, b, null, true);
    }

    public function fireUntilHandled3(a:Dynamic, b:Dynamic, c:Dynamic):Bool {
        return run(3, a, b, c, true);
    }

    function run(n:Int, a:Dynamic, b:Dynamic, c:Dynamic, until:Bool):Bool {
        var list = handlers;
        for (i in 0...list.length) {
            var fn:Dynamic = list[i];
            try {
                var res:Dynamic = switch (n) {
                    case 0: fn();
                    case 1: fn(a);
                    case 2: fn(a, b);
                    default: fn(a, b, c);
                };
                if (until && res == true) return true;
            } catch (e:Dynamic) {
                Platform.log("hook " + name + " handler failed: " + Std.string(e));
            }
        }
        return false;
    }
}
