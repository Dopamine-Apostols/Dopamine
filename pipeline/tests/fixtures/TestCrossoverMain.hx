import bh.platform.CrossoverToggle;
import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTraining;

class TestCrossoverMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function main() {
        CrossoverToggle.init();
        CrossoverToggle.resetCache();

        // 1. Settings & parsing
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "default mode is Original");
        CrossoverToggle.mode = CrossoverToggle.MODE_OPPONENTS;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_OPPONENTS, "Opponents Only persisted");
        CrossoverToggle.mode = CrossoverToggle.MODE_ALL;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "All Players persisted");
        CrossoverToggle.mode = 99;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "out-of-range clamps to Original");

        ModSettings.setValue(CrossoverToggle.SETTING, true);
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "legacy bool true -> All Players");
        ModSettings.setValue(CrossoverToggle.SETTING, false);
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "legacy bool false -> Original");
        ModSettings.setValue(CrossoverToggle.SETTING, "opponents only");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_OPPONENTS, "string opponents -> Opponents Only");
        ModSettings.setValue(CrossoverToggle.SETTING, "all");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "string all -> All Players");
        ModSettings.setValue(CrossoverToggle.SETTING, "bogus");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "unknown string -> Original");

        // 2. Entity & team & mode matrix
        var core1v1:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 0}};
        var self1v1:Dynamic = {owner: core1v1, mTeam: 0, mCombatBroadcast: {mActivePower: null}};
        var opp1v1:Dynamic = {owner: core1v1, mTeam: 0, mCombatBroadcast: {mActivePower: null}};
        core1v1.mClientEnt = self1v1;

        var core2v2:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 1}};
        var self2v2:Dynamic = {owner: core2v2, mTeam: 1, mCombatBroadcast: {mActivePower: null}};
        var mate2v2:Dynamic = {owner: core2v2, mTeam: 1, mCombatBroadcast: {mActivePower: null}};
        var foe2v2:Dynamic = {owner: core2v2, mTeam: 2, mCombatBroadcast: {mActivePower: null}};
        core2v2.mClientEnt = self2v2;

        var coreReplay:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 0}};
        var repEnt:Dynamic = {owner: coreReplay, mTeam: 0, mCombatBroadcast: {mActivePower: null}};

        var sigPower:Dynamic = {mbIsTaunt: false};
        var tauntPower:Dynamic = {mbIsTaunt: true};

        // MODE_ORIGINAL: never revert
        CrossoverToggle.mode = CrossoverToggle.MODE_ORIGINAL;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), false, "Original: self");
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), false, "Original: opp");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), false, "Original: 2v2 foe");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), false, "Original: replay");

        // MODE_OPPONENTS: only non-teammate enemies when local player exists
        CrossoverToggle.mode = CrossoverToggle.MODE_OPPONENTS;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), false, "Opponents: self kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), true, "Opponents: 1v1 opp reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(self2v2), false, "Opponents: 2v2 self kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(mate2v2), false, "Opponents: 2v2 teammate kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), true, "Opponents: 2v2 enemy reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), false, "Opponents: replay/spectate kept original");

        // Online Training guest perspective uses OnlineTraining.findLocalHuman
        OnlineTraining.active = true;
        OnlineTraining.localEnt = opp1v1;
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), false, "OnlineTraining guest: local human kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), true, "OnlineTraining guest: other player reverted");
        OnlineTraining.active = false;
        OnlineTraining.localEnt = null;

        // MODE_ALL: everyone including self, teammate, replay
        CrossoverToggle.mode = CrossoverToggle.MODE_ALL;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), true, "All: self reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(mate2v2), true, "All: teammate reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), true, "All: foe reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), true, "All: replay reverted");

        // 3. Taunts never revert even in All Players mode
        assertEq(CrossoverToggle.shouldRevertPower(self1v1, tauntPower), false, "taunt power never reverted");
        assertEq(CrossoverToggle.shouldRevertPower(opp1v1, sigPower), true, "sig power reverted");
        self1v1.mCombatBroadcast.mActivePower = {mPowerType: tauntPower};
        assertEq(CrossoverToggle.shouldRevertCostumeGfx(self1v1), false, "taunt active power skips CostumeGfx revert");
        self1v1.mCombatBroadcast.mActivePower = {mPowerType: sigPower};
        assertEq(CrossoverToggle.shouldRevertCostumeGfx(self1v1), true, "sig active power reverts CostumeGfx");

        // 4. beginPower / consumeRevert handoff never leaks across different PowerTypes
        CrossoverToggle.beginPower(opp1v1, sigPower);
        assertEq(CrossoverToggle.consumeRevert(tauntPower), false, "mismatched power does not consume revert");
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "failed match cleared pending state");

        CrossoverToggle.beginPower(opp1v1, sigPower);
        assertEq(CrossoverToggle.consumeRevert(sigPower), true, "matching power consumes revert once");
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "second consume returns false");

        CrossoverToggle.beginPower(opp1v1, sigPower);
        Hooks.matchEnded.fire1(1);
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "matchEnded clears pending power");

        // 5. baseCostumeId mapping (including empty-before-init safety & AltSigModeCostume preservation)
        assertEq(CrossoverToggle.baseCostumeId(null), 0, "null costume -> 0");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 42}), 42, "before HeroType init returns original ID");

        CostumeType.byName.set("BaseVal", {mCostumeID: 10});
        CostumeType.byName.set("BaseSeven", {mCostumeID: 20});
        HeroType.gHeroTypesList = [
            {
                mCostumeName: "BaseVal",
                mCostumes: [{mCostumeID: 10}, {mCostumeID: 110}, {mCostumeID: 210}, {mCostumeID: 310}]
            },
            {
                mCostumeName: "BaseSeven",
                mCostumes: [{mCostumeID: 20}, {mCostumeID: 220}]
            }
        ];
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 10}), 10, "base costume maps to itself");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 110}), 10, "epic skin maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 210}), 10, "crossover maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 310}), 10, "sub-crossover maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 220}), 20, "second hero crossover maps to its parent");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 999}), 999, "AltSigModeCostume not in mCostumes preserved");
    }
}
