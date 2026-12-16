package bh.platform;

private typedef RowDef = {
    name:String,
    label:String,
    values:Array<String>,
    get:Void->Int,
    set:Int->Void,
    index:Int,
    enumValue:Dynamic
};

class TrainingMenu {
    public static inline var FIRST:Int = 100;

    static var rows:Null<Array<RowDef>> = null;

    public static function init():Void {
        Hooks.stringsLoaded.add(function(_:Dynamic):Void registerNames());
        Hooks.trainingMenuBuilt.add(build);
        Hooks.trainingRowState.add(state);
        Hooks.trainingRowValue.add(value);
        Hooks.trainingRowChange.add(change);
    }

    static function defs():Array<RowDef> {
        if (rows != null) return rows;
        rows = [
            {
                name: "Player_BhInputDisplay",
                label: "Input Display",
                values: InputDisplay.POSITIONS,
                get: function():Int return InputDisplay.position,
                set: function(i:Int):Void InputDisplay.position = i,
                index: 0,
                enumValue: null
            },
            {
                name: "Player_BhInputDisplaySize",
                label: "Input Display Size",
                values: [for (s in InputDisplay.SIZES) s + "%"],
                get: function():Int {
                    var idx = InputDisplay.SIZES.indexOf(InputDisplay.size);
                    return idx >= 0 ? idx : 1;
                },
                set: function(i:Int):Void {
                    var sizes = InputDisplay.SIZES;
                    InputDisplay.size = sizes[(i + sizes.length) % sizes.length];
                },
                index: 0,
                enumValue: null
            },
            {
                name: "Player_BhInputDisplayOthers",
                label: "Other Players' Inputs",
                values: InputDisplay.OTHERS,
                get: function():Int return InputDisplay.others,
                set: function(i:Int):Void InputDisplay.others = i,
                index: 0,
                enumValue: null
            },
            {
                name: "Bot_BhDrift",
                label: "Bot DI and Drift (Ctrl+F4)",
                values: DummyDrift.NAMES,
                get: function():Int return bh.platform.net.TrainingSync.displayDrift(),
                set: function(i:Int):Void {
                    if (bh.platform.net.TrainingSync.usable) bh.platform.net.TrainingSync.setDrift(i);
                    else DummyDrift.mode = cast i;
                },
                index: 0,
                enumValue: null
            },
            {
                name: "Bot_BhRecovery",
                label: "Bot Recovery (Shift+F4)",
                values: DummyRecovery.NAMES,
                get: function():Int return bh.platform.net.TrainingSync.displayRecovery(),
                set: function(i:Int):Void {
                    if (bh.platform.net.TrainingSync.usable) bh.platform.net.TrainingSync.setRecovery(i);
                    else DummyRecovery.mode = cast i;
                },
                index: 0,
                enumValue: null
            },
            {
                name: "Bot_BhHumaniser",
                label: "Bot Humanisation",
                values: BotHumaniser.NAMES,
                get: function():Int return bh.platform.net.TrainingSync.displayHumaniser(),
                set: function(i:Int):Void {
                    if (bh.platform.net.TrainingSync.usable) bh.platform.net.TrainingSync.setHumaniser(i);
                    else BotHumaniser.mode = cast i;
                },
                index: 0,
                enumValue: null
            },
            {
                name: "Bot_BhPlaystyle",
                label: "Bot Playstyle",
                values: BotHumaniser.PLAYSTYLES,
                get: function():Int return bh.platform.net.TrainingSync.displayPlaystyle(),
                set: function(i:Int):Void {
                    if (bh.platform.net.TrainingSync.usable) bh.platform.net.TrainingSync.setPlaystyle(i);
                    else BotHumaniser.playstyle = cast i;
                },
                index: 0,
                enumValue: null
            },
            {
                name: "Online_BhTraining",
                label: "Online Training 2v2 (F8)",
                values: ["Open Panel"],
                get: function():Int return 0,
                set: function(_:Int):Void OnlineTrainingPanel.open(),
                index: 0,
                enumValue: null
            },
            {
                name: "Online_BhTeamDamage",
                label: "2v2 Team Damage",
                values: ["Off", "On"],
                get: function():Int return bh.platform.net.TrainingSync.displayTeamDamage() ? 1 : 0,
                set: function(i:Int):Void bh.platform.net.TrainingSync.setTeamDamage(i != 0),
                index: 0,
                enumValue: null
            }
        ];
        for (i in 0...rows.length) {
            rows[i].index = FIRST + i;
        }
        return rows;
    }

    static function labelKey(d:RowDef):String return "BH_TrainingSettings_" + d.name;
    static function valueKey(d:RowDef, i:Int):String return "BH_TrainingSettings_" + d.name + "_" + i;

    static function registerNames():Void {
        try {
            var loc:Dynamic = Class_262.var_6082;
            if (loc == null || loc.var_15426 == null) return;
            var table:haxe.ds.StringMap<Dynamic> = cast loc.var_15426;
            for (d in defs()) {
                table.set(labelKey(d), d.label);
                for (i in 0...d.values.length) {
                    table.set(valueKey(d, i), d.values[i]);
                }
            }
        } catch (e:Dynamic) {
            Platform.log("training menu (names): " + Std.string(e));
        }
    }

    static function find(row:Dynamic):Null<RowDef> {
        var e:Dynamic = row != null ? row.var_5222 : null;
        if (e == null) return null;
        var idx = port.runtime.As3.toInt(e.index);
        if (idx < FIRST) return null;
        for (d in defs()) {
            if (d.index == idx) return d;
        }
        return null;
    }

    static function build(screenObj:Dynamic):Void {
        try {
            var screen:ScreenTrainingMenu = cast screenObj;
            registerNames();
            for (d in defs()) {
                if (d.enumValue == null) {
                    d.enumValue = new Class_573(d.name, d.index, null);
                }
                screen.method_6098(d.enumValue, labelKey(d), 4);
                var list:Array<Dynamic> = screen.var_15372;
                if (list != null && list.indexOf(d.enumValue) < 0) {
                    list.push(d.enumValue);
                }
            }
        } catch (e:Dynamic) {
            Platform.log("training menu: " + Std.string(e));
        }
    }

    static function state(screen:Dynamic, rowObj:Dynamic):Bool {
        if (find(rowObj) == null) return false;
        var row:Class_709 = cast rowObj;
        row.method_5182(true, false, false);
        return true;
    }

    static function value(screen:Dynamic, rowObj:Dynamic):Bool {
        var d = find(rowObj);
        if (d == null) return false;
        var i = d.get();
        if (i < 0 || i >= d.values.length) i = 0;
        var row:Class_709 = cast rowObj;
        row.method_840(valueKey(d, i), null, null);
        return true;
    }

    static function change(screen:Dynamic, row:Dynamic, dir:Int):Bool {
        var d = find(row);
        if (d == null) return false;
        var n = d.values.length;
        var i = (d.get() + (dir < 0 ? -1 : 1) + n) % n;
        d.set(i);
        Platform.log("training menu: " + d.name + " = " + d.values[i]);
        return true;
    }
}
