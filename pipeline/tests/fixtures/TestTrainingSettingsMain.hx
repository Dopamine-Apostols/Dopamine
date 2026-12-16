import bh.platform.DummyDrift;
import bh.platform.DummyRecovery;
import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTraining;
import bh.platform.Platform;
import bh.platform.TrainingSettings;
import bh.platform.net.P2PSession;
import bh.platform.net.TrainingSync;

class FakeScreen {
    public var var_12992:Bool = false;
    public var var_8694:Bool = false;
    public var var_15222:Bool = false;
    public var var_863:Bool = false;
    public var var_15724:Bool = false;
    public var var_904:Bool = false;
    public var var_2848:Bool = true;
    public var var_1685:UInt = 0;
    public var var_13060:UInt = 0;
    public var var_1079:UInt = 0;
    public var var_12820:UInt = 0;
    public var var_10648:UInt = 0;
    public var var_3068:Int = 0;
    public var var_2845:Bool = false;
    public var var_8162:Bool = false;
    public var var_11971:Bool = false;
    public var spawnRefreshCalls:Int = 0;
    public var owner:Dynamic;

    public function new() {
        var self = this;
        owner = {mItemManager: {method_2267: function():Void self.spawnRefreshCalls++}};
    }
    public function method_2973(_r:Dynamic, _d:Int):Bool return true;
    public function method_602(_r:Dynamic):Void {}
    public function method_7868():Void {}
    public function method_2229():Void {}
    public function method_5041():Void {}
    public function method_1050():Void {}
    public function method_3680():Void {}
    public function UpdateValuesFromExternalSource(_r:Dynamic):Void {}
    public function method_7548(_r:Dynamic):Void {}
    public function ForceUpdate():Void {}
    public function Refresh():Void {}
}

class TestTrainingSettingsMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String):Void {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function row(tag:String, index:Int):Dynamic {
        return {var_5222: {tag: tag, index: index}};
    }

    static function main():Void {
        var mode = Sys.getEnv("DOPAMINE_TEST_MODE");
        TrainingSettings.init();
        var s = new FakeScreen();

        if (mode == "missing") {
            assertEq(OnlineTraining.teamDamage, true, "default teamDamage is true when file missing");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "ShowDamage stays default");
            assertEq(s.var_2848, true, "ItemsToggle stays default");
            assertEq(s.var_1685, 0, "Bot_Difficulty stays default");
            assertEq(s.var_8162, false, "PositionReset stays false");
        } else if (mode == "write") {
            s.var_12992 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowDamage", 6));
            s.var_8694 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowImpulse", 7));
            s.var_15222 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowStun", 8));
            s.var_863 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowHitboxes", 9));
            s.var_15724 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowHurtBoxes", 10));
            s.var_904 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowSpawnPoints", 11));
            s.var_2848 = false;
            Hooks.trainingRowChanged.fire2(s, row("Player_ItemsToggle", 12));
            s.var_1685 = 7;
            s.var_13060 = 4;
            Hooks.trainingRowChanged.fire2(s, row("Bot_Difficulty", 18));
            Hooks.trainingRowChanged.fire2(s, row("Bot_Constraint", 19));
            s.var_1079 = 5;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionDodge", 20));
            s.var_12820 = 3;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionJump", 21));
            s.var_10648 = 6;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionAttack", 22));
            s.var_3068 = 140;
            Hooks.trainingRowChanged.fire2(s, row("Bot_SetDamage", 23));
            s.var_2845 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_HealthResetToggle", 24));
            s.var_11971 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ResetMode", 26));

            // Excluded rows must never be persisted
            s.var_8162 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_PositionResetToggle", 25));
            Hooks.trainingRowChanged.fire2(s, row("Bot_ControlBot", 13));
            Hooks.trainingRowChanged.fire2(s, row("Player_SpawnWeapon", 4));
            Hooks.trainingRowChanged.fire2(s, row("Player_GameModeType", 0));

            TrainingSync.setTeamDamage(false);
            DummyDrift.mode = 3;
            DummyRecovery.mode = 2;
        } else if (mode == "reload") {
            assertEq(OnlineTraining.teamDamage, false, "teamDamage persisted across restart");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, true, "Player_ShowDamage restored");
            assertEq(s.var_8694, true, "Player_ShowImpulse restored");
            assertEq(s.var_15222, true, "Player_ShowStun restored");
            assertEq(s.var_863, true, "Player_ShowHitboxes restored");
            assertEq(s.var_15724, true, "Player_ShowHurtBoxes restored");
            assertEq(s.var_904, true, "Player_ShowSpawnPoints restored");
            assertEq(s.spawnRefreshCalls, 1, "ShowSpawnPoints triggers ItemManager refresh");
            assertEq(s.var_2848, false, "Player_ItemsToggle restored");
            assertEq(s.var_1685, 7, "Bot_Difficulty restored");
            assertEq(s.var_13060, 4, "Bot_Constraint restored");
            assertEq(s.var_1079, 5, "Bot_ReactionDodge restored");
            assertEq(s.var_12820, 3, "Bot_ReactionJump restored");
            assertEq(s.var_10648, 6, "Bot_ReactionAttack restored");
            assertEq(s.var_3068, 140, "Bot_SetDamage restored");
            assertEq(s.var_2845, true, "Bot_HealthResetToggle restored");
            assertEq(s.var_11971, true, "Bot_ResetMode restored");
            assertEq(s.var_8162, false, "Bot_PositionResetToggle excluded from persistence");
            assertEq(DummyDrift.mode, 3, "DummyDrift persisted");
            assertEq(DummyRecovery.mode, 2, "DummyRecovery persisted");

            // Guest receiving Host's settings online must NOT overwrite Guest's saved file
            var guestCore:Dynamic = {mGameSettings: {mFlags: (0 : UInt)}};
            ScreenManager.owner = guestCore;
            ScreenManager.screenTrainingMenu = s;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.init();
            // Simulate Guest receiving Host CMD_TEAM_DAMAGE(1), CMD_DRIFT(6), CMD_RECOVERY(4), CMD_SETTING(Bot_SetDamage=0)
            (P2PSession.onSimCommand)(10, 0, 1, TrainingSync.CMD_TEAM_DAMAGE, 1, 0, false);
            (P2PSession.onSimCommand)(10, 0, 2, TrainingSync.CMD_DRIFT, 6, 0, false);
            (P2PSession.onSimCommand)(10, 0, 3, TrainingSync.CMD_RECOVERY, 4, 0, false);
            assertEq(OnlineTraining.teamDamage, true, "Guest live teamDamage reflects Host");
            assertEq(DummyDrift.mode, 6, "Guest live DummyDrift reflects Host");
            assertEq(DummyRecovery.mode, 4, "Guest live DummyRecovery reflects Host");
            // Local change while OnlineTraining.active (e.g. from applied sync) must not write vanilla
            s.var_3068 = 0;
            Hooks.trainingRowChanged.fire2(s, row("Bot_SetDamage", 23));
        } else if (mode == "verify_guest_untouched") {
            assertEq(OnlineTraining.teamDamage, false, "Guest teamDamage on disk stayed false");
            assertEq(DummyDrift.mode, 3, "Guest DummyDrift on disk stayed 3");
            assertEq(DummyRecovery.mode, 2, "Guest DummyRecovery on disk stayed 2");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_3068, 140, "Guest Bot_SetDamage on disk stayed 140");
        } else if (mode == "corrupt") {
            assertEq(OnlineTraining.teamDamage, true, "corrupt JSON falls back to teamDamage=true");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "corrupt JSON leaves defaults");
            var sawLog = false;
            for (l in Platform.logs) if (l.indexOf("mod settings unreadable") >= 0) sawLog = true;
            assertEq(sawLog, true, "corrupt JSON logs error");
        } else if (mode == "unknown_and_oob") {
            assertEq(OnlineTraining.teamDamage, true, "invalid teamDamage bool ignored -> true");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "out-of-range bool 99 ignored");
            assertEq(s.var_1685, 0, "negative Bot_Difficulty ignored");
            assertEq(s.var_13060, 0, "out-of-range Bot_Constraint ignored");
            assertEq(s.var_3068, 0, "out-of-range Bot_SetDamage 900 ignored");
            assertEq(s.var_12820, 0, "wrong-type Bot_ReactionJump ignored");
            assertEq(s.var_11971, true, "valid bool Bot_ResetMode=true applied");
            // Saving a change preserves unknown keys
            s.var_12992 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowDamage", 6));
            var saved:Dynamic = ModSettings.value("training");
            assertEq(Reflect.field(saved.vanilla, "Unknown_Future_Row"), 42, "unknown key preserved");
        }
    }
}
