package port.runtime.services;

class Pump {
    static var tasks:Array<() -> Bool> = [];
    static var keep:Array<() -> Bool> = [];
    static var pending:Array<() -> Bool> = [];
    static var ticking:Bool = false;

    public static function add(task:() -> Bool):Void {
        if (ticking) pending.push(task) else tasks.push(task);
    }

    public static function tick():Void {
        if (tasks.length == 0) return;
        ticking = true;
        var current = tasks;
        var next = keep;
        next.resize(0);
        var failure:Null<haxe.Exception> = null;
        for (i in 0...current.length) {
            var task = current[i];
            try {
                if (task()) next.push(task);
            } catch (e:haxe.Exception) {
                next.push(task);
                if (failure == null) failure = e;
            }
        }
        current.resize(0);
        ticking = false;
        if (pending.length > 0) {
            for (i in 0...pending.length) next.push(pending[i]);
            pending.resize(0);
        }
        tasks = next;
        keep = current;
        if (failure != null) throw failure;
    }

    public static var size(get, never):Int;

    static function get_size():Int return tasks.length;
}
