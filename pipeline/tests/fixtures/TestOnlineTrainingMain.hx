import bh.platform.OnlineTraining;
import bh.platform.Platform;
import bh.platform.net.P2PSession;
import bh.platform.net.RemoteInput;
import bh.platform.net.TrainingSync;
import flash.utils.ByteArray;
import haxe.ds.IntMap;

typedef PacketRecord = {
    sentFrame:Int,
    data:ByteArray
};

typedef SnapState = {
    itemCounter:UInt,
    entPosX:Array<Float>,
    entPosY:Array<Float>,
    entDmg:Array<Int>,
    entEquipped:Array<Dynamic>,
    entEquippedId:Array<UInt>,
    entPickupTime:Array<UInt>,
    entTransform:Array<UInt>
};

class HeroData {
    public var var_12111:Int;
    public var mCostumeID:Int = 0;
    public var mRuneIndex:UInt = 0;
    public var mWeaponSkinValues:UInt = 0;
    public function new(id:Int) { var_12111 = id; }
}

class CombatState {
    public var mEquippedItem:Dynamic = null;
    public var var_10873:UInt = 0;
    public function new() {}
}

class SimEntity1102 {
    public var mEliminationTimestamp:UInt;
    public var mAvatar:UInt = 0;
    public var mCurrLives:UInt; // XOR-masked with local-only random in 11.02
    public var mCurrHeroDataIdx:Float = 0.0; // real HP/damage in 11.02
    public var mTimeStampExitedStun:UInt = 0;
    public var mCombatBroadcast:Dynamic = null; // Companion in 11.02 (not CombatState)
    public var mColorScheme:CombatState; // real CombatState in 11.02
    public var mLastPhysPosX_index:Array<HeroData>; // real Vector<HeroData> in 11.02
    public var posX:Float = 100.0;
    public var posY:Float = 200.0;
    public var velX:Float = 0.0;
    public var velY:Float = 0.0;

    public function new(randomXorMask:UInt, heroId:Int) {
        mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        mCurrLives = randomXorMask;
        mColorScheme = new CombatState();
        mLastPhysPosX_index = [new HeroData(heroId)];
    }
    public function get_mPhysPosX():Float return posX;
    public function get_mPhysPosY():Float return posY;
    public function get_mVelocityX():Float return velX;
    public function get_mVelocityY():Float return velY;
}

class SimEntity {
    public var var_7882:UInt;
    public var mEliminationTimestamp:UInt;
    public var mAvatar:UInt = 0;
    public var mEntFlags:UInt;
    public var var_13101:Dynamic; // HeroType
    public var mRuneIndex:UInt = 0;
    public var mAnimSpeed:Float = 1.0;
    public var mCosmetic_RotationOffsetY:Dynamic;
    public var var_6711:Dynamic;
    public var var_14766:Dynamic;
    public var mWeaponSkin1:Dynamic;
    public var mWeaponSkin2:Dynamic;
    public var mAirFriction:Dynamic;
    public var mHeroDataList:Array<Dynamic>;
    public var mCombatBroadcast:Dynamic;
    public var mPlayerInput:Dynamic;
    public var mGfx:Dynamic;
    public var posX:Float = 0.0;
    public var posY:Float = 100.0;
    public var velX:Float = 0.0;
    public var velY:Float = 0.0;
    public var mCurrHP:Int = 0;
    public var var_2947:Int = 0;
    public var mCurrLives:Int = 3;
    public var mStunTimeStamp:Int = 0;
    public var speed:Float = 5.0;

    public function new(entId:UInt, isBot:Bool, hero:Dynamic, startX:Float) {
        mEntFlags = entId;
        var_7882 = entId;
        mEliminationTimestamp = isBot ? (Entity.PLAYER | Entity.BOT | Entity.LOCAL) : (Entity.PLAYER | Entity.LOCAL);
        mAvatar = 0;
        posX = startX;
        mGfx = {mSeq: {mEnvironmentalRunScale: 1.0}};
        mCombatBroadcast = {
            mEquippedItem: null,
            mPickedUpItemTimestamp: (0 : UInt),
            var_10873: (0 : UInt),
            EquipItem: function(t:UInt, item:ItemData):Void {
                mCombatBroadcast.mEquippedItem = item;
                mCombatBroadcast.mPickedUpItemTimestamp = t;
            }
        };
        mPlayerInput = {
            mConfirmedInputs: ([new InputState(0, 0)] : Array<Dynamic>),
            var_14156: (0 : UInt),
            mPlayerEnt: this,
            owner: null
        };
        mHeroDataList = [{var_12111: hero.var_12455, mCostumeID: 0, mRuneIndex: (0 : UInt), mWeaponSkinValues: (0 : UInt)}];
        LoadHeroType(hero, 0);
        mCosmetic_RotationOffsetY = hero.mCostumes[0];
        var_6711 = mCosmetic_RotationOffsetY;
        var_14766 = ColorSchemeType.gColorSchemeById[0];
    }

    public function get_mPhysPosX():Float return posX;
    public function get_mPhysPosY():Float return posY;
    public function get_mVelocityX():Float return velX;
    public function get_mVelocityY():Float return velY;

    public function LoadHeroType(h:Dynamic, rune:UInt):Void {
        var_13101 = h;
        mRuneIndex = rune;
        speed = h.speed + rune * 0.5;
        mAnimSpeed = 1.0 + rune * 0.1;
    }
    public function ResetGfxType():Void {
        mGfx.mSeq.mEnvironmentalRunScale = mAnimSpeed;
    }
    public function method_4764(_:Bool = false):Void {}
    public function method_5727(_t:UInt):Void {}
}

class SimCore {
    public var mEntities:Array<SimEntity> = [];
    public var mClientEnt:SimEntity = null;
    public var mbHasReceivedGameTime:Bool = true;
    public var mbGameSteppingPaused:Bool = false;
    public var mbGameIsStepping:Bool = false;
    public var mbDoRollback:Bool = false;
    public var mServerTimeThisTick:UInt = 0;
    public var mServerTimeLastTick:UInt = 0;
    public var mServerTimeRollback:UInt = 0;
    public var mGameStartTime:UInt = 16;
    public var mInputDelay:UInt = 0;
    public var var_888:Int = 0;
    public var var_11291:Int = 0;
    public var mGameSettings:Dynamic = {mFlags: (3 : UInt), mScoringType: 1};
    public var mTrainingManager:Dynamic = {
        var_15339: (0 : UInt),
        mbTrainingBotShouldJump: false,
        mbTrainingBotShouldDodge: false,
        mbTrainingBotShouldAttack: false
    };
    public var mProfileManager:Dynamic;
    public var var_14991:Dynamic = {mLevelType: {mLevelName: "SmallBrawlhaven"}};
    public var snapshots:IntMap<SnapState> = new IntMap();
    public var peerRunePref:Int;

    public function new(runePref:Int) {
        peerRunePref = runePref;
        mProfileManager = {
            GetProfileNameByInputIndex: function(_:Int):String return "p",
            GetRuneIndexForHeroAndScoringType: function(_i:Dynamic, _s:Dynamic, _p:Dynamic):Int return peerRunePref
        };
        var h0 = HeroType.var_10900[0];
        mEntities = [
            new SimEntity(1, false, h0, 100.0),
            new SimEntity(2, false, h0, 200.0),
            new SimEntity(3, true, h0, 300.0)
        ];
        for (e in mEntities) e.mPlayerInput.owner = this;
        mClientEnt = mEntities[0];
    }

    public function method_6352(p:Bool):Void { mbGameSteppingPaused = p; }

    public function CheckShouldRollback(t:UInt, force:Bool = false):Void {
        var f = Std.int(t) >> 4;
        if (f <= 0) return;
        var base = f - 1;
        base -= base % 5;
        var rbTime:UInt = cast (base << 4);
        if (!mbDoRollback || force || rbTime < mServerTimeRollback) {
            mServerTimeRollback = rbTime;
        }
        mbDoRollback = true;
    }

    function saveSnap(frame:Int):Void {
        snapshots.set(frame, {
            itemCounter: ItemData.sItemIdCounter,
            entPosX: [for (e in mEntities) e.posX],
            entPosY: [for (e in mEntities) e.posY],
            entDmg: [for (e in mEntities) e.var_2947],
            entEquipped: [for (e in mEntities) e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.mItemType : null],
            entEquippedId: [for (e in mEntities) e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.var_12167 : (0 : UInt)],
            entPickupTime: [for (e in mEntities) e.mCombatBroadcast.mPickedUpItemTimestamp],
            entTransform: [for (e in mEntities) e.mCombatBroadcast.var_10873]
        });
    }

    // Faithfully mirrors SavedEntityState.ReadState: calls ent.LoadHeroType(ent.var_13101, ent.mRuneIndex)
    // WITHOUT saving HeroType in the snapshot, and restores ItemData.sItemIdCounter + mEquippedItem.
    function loadSnap(frame:Int):Void {
        var s = snapshots.get(frame);
        if (s == null) return;
        ItemData.sItemIdCounter = s.itemCounter;
        for (i in 0...mEntities.length) {
            var e = mEntities[i];
            e.LoadHeroType(e.var_13101, e.mRuneIndex);
            e.posX = s.entPosX[i];
            e.posY = s.entPosY[i];
            e.var_2947 = s.entDmg[i];
            e.mCombatBroadcast.mPickedUpItemTimestamp = s.entPickupTime[i];
            e.mCombatBroadcast.var_10873 = s.entTransform[i];
            if (s.entEquipped[i] != null) {
                e.mCombatBroadcast.mEquippedItem = new ItemData(s.entEquipped[i], 0, s.entEquippedId[i], e.mEntFlags);
            } else {
                e.mCombatBroadcast.mEquippedItem = null;
            }
        }
    }

    public function stepTick(localSlot:Int, localBits:UInt):Void {
        mServerTimeLastTick = mServerTimeThisTick;
        if (!mbGameSteppingPaused) {
            mServerTimeThisTick = cast (Std.int(mServerTimeThisTick) + 16);
        }
        P2PSession.beforeSimulation(this);

        var curTime:UInt = cast (Std.int(mServerTimeThisTick) - (Std.int(mServerTimeThisTick) % 16));
        var lastTime:UInt = cast (Std.int(mServerTimeLastTick) - (Std.int(mServerTimeLastTick) % 16));

        if (curTime != lastTime) {
            var sampleTime:UInt = cast (Std.int(curTime) + Std.int(mInputDelay));
            var localEnt = mEntities[localSlot];
            RemoteInput.feed(localEnt.mPlayerInput, sampleTime, localBits);
            localEnt.mPlayerInput.var_14156 = localBits;
            bh.platform.Hooks.inputSampled.fire3(localEnt.mPlayerInput, sampleTime, localBits);
            if (localSlot == 0) {
                var botEnt = mEntities[2];
                RemoteInput.feed(botEnt.mPlayerInput, sampleTime, 0);
                botEnt.mPlayerInput.var_14156 = 0;
                bh.platform.Hooks.inputSampled.fire3(botEnt.mPlayerInput, sampleTime, 0);
            }
            P2PSession.onInputsFlushed(sampleTime);
        }

        if (mbDoRollback) {
            var snapTime:UInt = cast (Std.int(mServerTimeRollback) + 16);
            loadSnap(Std.int(snapTime) >> 4);
            lastTime = mServerTimeRollback;
        }

        var steps = curTime > lastTime ? ((Std.int(curTime) - Std.int(lastTime)) >> 4) : 0;
        var simTime = lastTime;
        for (i in 0...steps) {
            simTime = cast (Std.int(simTime) + 16);
            TrainingSync.onSimStep(this, simTime);
            var stepFrame = Std.int(simTime) >> 4;
            if (!(mbDoRollback && i == 0) && (stepFrame % 5) == 1) {
                saveSnap(stepFrame);
            }
            // Simulate entity movement depending on hero speed, weapon, and input bits
            for (e in mEntities) {
                var bits = RemoteInput.bitsAt(e.mPlayerInput, simTime);
                var bonus = e.mCombatBroadcast.mEquippedItem != null ? 2.0 : 0.0;
                var dir = ((bits & 1) != 0 ? 1.0 : 0.0) - ((bits & 2) != 0 ? 1.0 : 0.0);
                e.velX = dir * (e.speed + bonus);
                e.posX += e.velX;
            }
        }
        mbDoRollback = false;
    }
}

class FakeTrainingMenu {
    public var owner:SimCore;
    public var isActive:Bool = false;
    public var mPrevLevelName:String = "SmallBrawlhaven";
    public var var_15372:Array<Dynamic> = [];
    public var var_3110:haxe.ds.IntMap<Dynamic> = null;
    public var var_2352:Array<Dynamic> = [];
    public var var_14330:Int = 0; public var var_2440:Int = 0;
    public var var_2984:Int = 0; public var var_1603:Int = 0;
    public var var_1121:Int = 0; public var var_3030:Int = 0; public var var_15268:Int = 0;
    public var var_4198:Int = 0; public var var_6914:Int = 0; public var var_9191:Int = 0;
    public var var_15031:Int = 0; public var var_3737:Int = 0;
    public var var_7895:Int = 0; public var var_15474:Int = 0;
    public var mPlayerWeaponSetting:UInt = 0;
    public var mEquipItemPlayerIdx:UInt = 0;
    public var var_10869:UInt = 0;
    public var mEquipItemBotIdx:UInt = 0;
    public var var_3068:Int = 0;
    public var var_2848:Bool = false;
    public var var_2845:Bool = false;
    public var var_8162:Bool = false;
    public var var_11971:Bool = false;
    public var var_1685:UInt = 0;
    public var var_13060:UInt = 0;
    public var var_1079:UInt = 0;
    public var var_12820:UInt = 0;
    public var var_10648:UInt = 0;
    public var fullSwapCalls:Int = 0;

    public function new(c:SimCore) {
        owner = c;
        for (i in 0...27) {
            var e = {index: i};
            var_15372.push(e);
            var row = new Class_709();
            row.var_5222 = e;
            var_2352.push(row);
        }
    }

    public var lastRenderedValue:haxe.ds.IntMap<String> = new haxe.ds.IntMap();
    public var lastRowEnabled:haxe.ds.IntMap<Bool> = new haxe.ds.IntMap();

    public function ForceUpdate():Void {
        for (r in var_2352) {
            UpdateValuesFromExternalSource(r);
            method_7548(r);
        }
    }
    public function Refresh():Void {}
    public function UpdateValuesFromExternalSource(row:Class_709):Void {
        if (bh.platform.Hooks.trainingRowValue.fireUntilHandled2(this, row)) return;
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 24: lastRenderedValue.set(24, var_2845 ? "UI_On" : "UI_Off");
            case 25: lastRenderedValue.set(25, var_8162 ? "UI_On" : "UI_Off");
            case 26: lastRenderedValue.set(26, var_11971 ? "Grounded" : "Timed");
            default:
        }
    }
    public function method_7548(row:Class_709):Void {
        if (bh.platform.Hooks.trainingRowState.fireUntilHandled2(this, row)) return;
        var idx:Int = row.var_5222.index;
        if (idx == 26) lastRowEnabled.set(26, var_2845 || var_8162);
    }
    public function method_7868():Void {}
    public function method_2229():Void {}
    public function method_5041():Void {}
    public function method_1050():Void {}
    public function method_3680():Void {}

    public function method_2973(row:Class_709, dir:Int):Bool {
        if (TrainingSync.onMenuChange(this, row, dir)) {
            UpdateValuesFromExternalSource(row);
            return true;
        }
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 4:
                mPlayerWeaponSetting = (mPlayerWeaponSetting == 0) ? 1 : 0;
                method_602(row);
            case 16:
                var_10869 = (var_10869 == 0) ? 1 : 0;
                method_602(row);
            case 23:
                var_3068 = (var_3068 + dir * 10);
                if (var_3068 < 0) var_3068 = 0;
                method_602(row);
            case 24:
                var_2845 = !var_2845;
                ForceUpdate();
            default:
        }
        UpdateValuesFromExternalSource(row);
        return true;
    }

    public function method_602(row:Class_709):Void {
        if (TrainingSync.onMenuAction(this, row)) return;
        var t = owner.mServerTimeThisTick;
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 4:
                var ent = owner.mClientEnt;
                var wName = mPlayerWeaponSetting == 0 ? ent.var_13101.mBaseWeapon1 : ent.var_13101.mBaseWeapon2;
                var item = new ItemData({mItemName: wName}, 0, 0, ent.mEntFlags);
                ent.mCombatBroadcast.EquipItem(t, item);
                ent.method_5727(t);
            case 16:
                var bot = owner.mEntities[2];
                var wName = var_10869 == 0 ? bot.var_13101.mBaseWeapon1 : bot.var_13101.mBaseWeapon2;
                var item = new ItemData({mItemName: wName}, 0, 0, bot.mEntFlags);
                bot.mCombatBroadcast.EquipItem(t, item);
                bot.method_5727(t);
            case 23:
                owner.mEntities[2].var_2947 = var_3068;
            default:
        }
    }

    public function method_8867():Void {
        if (TrainingSync.onMenuClose(this)) return;
        var pChanged = var_1121 != var_4198 || var_3030 != var_6914 || var_15268 != var_9191;
        var bChanged = var_15031 != var_7895 || var_3737 != var_15474;
        if (!pChanged && !bChanged) return;
        fullSwapCalls++;
        if (pChanged) {
            var ent = owner.mClientEnt;
            var ht = HeroType.var_10900[var_1121];
            if (ent.mCombatBroadcast.mEquippedItem != null && ent.var_13101 != ht) {
                ent.mCombatBroadcast.mEquippedItem = null;
            }
            var localRune = owner.mProfileManager.GetRuneIndexForHeroAndScoringType(null, 1, "p");
            ent.LoadHeroType(ht, localRune);
            if (ht.var_7475 != null) ent.mCombatBroadcast.var_10873 = 1;
            ent.ResetGfxType();
            ent.mHeroDataList[0].var_12111 = ht.var_12455;
            ent.mHeroDataList[0].mRuneIndex = localRune;
        }
        if (bChanged) {
            var bot = owner.mEntities[2];
            var ht = HeroType.var_10900[var_15031];
            if (bot.mCombatBroadcast.mEquippedItem != null && bot.var_13101 != ht) {
                bot.mCombatBroadcast.mEquippedItem = null;
            }
            bot.LoadHeroType(ht, 0);
            if (ht.var_7475 != null) bot.mCombatBroadcast.var_10873 = 1;
            bot.ResetGfxType();
            bot.mHeroDataList[0].var_12111 = ht.var_12455;
        }
    }
}

class TestOnlineTrainingMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String):Void {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function initHeroes():Void {
        HeroType.var_10900 = [
            {var_12455: 1, mBaseWeapon1: "Sword", mBaseWeapon2: "Hammer", speed: 5.0, var_7475: null, mCostumes: [{mCostumeID: 10}]},
            {var_12455: 2, mBaseWeapon1: "Scythe", mBaseWeapon2: "Gauntlets", speed: 9.0, var_7475: [1, 2], mCostumes: [{mCostumeID: 20}]},
            {var_12455: 3, mBaseWeapon1: "Spear", mBaseWeapon2: "Katars", speed: 3.0, var_7475: null, mCostumes: [{mCostumeID: 30}]}
        ];
        HeroType.gHeroTypesByID = [null, HeroType.var_10900[0], HeroType.var_10900[1], HeroType.var_10900[2]];
    }

    static function stateSummary(c:SimCore):String {
        var parts = [for (e in c.mEntities)
            Std.string(e.posX) + ":" + e.var_13101.var_12455 + ":" + e.mRuneIndex
            + ":" + (e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.mItemType.mItemName : "none")
            + ":" + e.mCombatBroadcast.mPickedUpItemTimestamp
            + ":" + e.mCombatBroadcast.var_10873
            + ":" + e.var_2947
        ];
        return parts.join("|") + "#ic=" + ItemData.sItemIdCounter;
    }

    static function main():Void {
        initHeroes();

        // Build deterministic input patterns for Host (slot 0) and Guest (slot 1).
        // Guest presses movement right around frame 38..46 to trigger rollbacks across the hero swap!
        function hostInput(f:Int):UInt return (f % 7 < 4) ? 1 : 2;
        function guestInput(f:Int):UInt return (f >= 38 && f <= 46) ? 2 : ((f % 5 < 3) ? 1 : 0);

        // --- PASS 1: Run Host (slot 0, local rune preference = 2) and record packets ---
        var hostToGuest:Array<PacketRecord> = [];
        ItemData.sItemIdCounter = 0;
        var hostCore = new SimCore(2);
        var hostMenu = new FakeTrainingMenu(hostCore);
        ScreenManager.owner = hostCore;
        ScreenManager.screenTrainingMenu = hostMenu;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "sim",
            send: function(_:Dynamic, b:ByteArray):Void {
                hostToGuest.push({sentFrame: P2PSession.currentFrame(hostCore), data: b.clone()});
            }
        };
        P2PSession.start(42, 0);
        // Mark peer ready immediately
        var rdy = new ByteArray(); rdy.writeByte(1); rdy.writeInt(42); rdy.writeByte(1);
        P2PSession.pipeReceived(rdy);

        var hostFrames = new IntMap<String>();
        var hostTicks = 0;
        var didWeaponMenu = false;
        var didHeroMenu = false;
        var unpauseAtTick = -1;

        while (P2PSession.currentFrame(hostCore) < 100 && hostTicks < 260) {
            hostTicks++;
            var curF = P2PSession.currentFrame(hostCore);
            // Feed Guest's inputs with a 4-frame lag so Host experiences real rollbacks (including across swaps!)
            if (curF >= 4) {
                var gf = curF - 4;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(42); pkt.writeByte(1); pkt.writeInt(curF); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }

            // Scenario 1: Open menu at frame 18, pause, switch player weapon TWICE + bot weapon via confirm + bot dmg, then close
            if (!didWeaponMenu && curF == 18) {
                didWeaponMenu = true;
                TrainingSync.pauseKey(hostCore, "F7", 0);
            }
            if (TrainingSync.paused && curF == 21 && unpauseAtTick < 0) {
                // Click Give Weapon twice (Sword -> Hammer -> Sword), Bot Give Weapon via direct confirm (method_602), and Bot Damage
                hostMenu.method_2973(hostMenu.var_2352[4], 1);
                hostMenu.method_2973(hostMenu.var_2352[4], 1);
                hostMenu.var_10869 = 1;
                hostMenu.method_602(hostMenu.var_2352[16]); // direct confirm press!
                hostMenu.var_3068 = 70;
                hostMenu.method_602(hostMenu.var_2352[23]); // direct confirm press!
                // Toggle Damage Reset (idx 24) while paused: UI must reflect UI_On and enable Reset Mode (idx 26)
                // immediately while live var_2845 stays false until P + 1!
                hostMenu.method_2973(hostMenu.var_2352[24], 1);
                assertEq(hostMenu.lastRenderedValue.get(24), "UI_On", "Damage Reset displays UI_On immediately while paused");
                assertEq(hostMenu.lastRowEnabled.get(26), true, "Reset Mode enables immediately while paused");
                assertEq(hostMenu.var_2845, false, "live var_2845 stays untouched until P + 1");
                TrainingSync.setDrift(2);
                assertEq(TrainingSync.displayDrift(), 2, "drift preview updates immediately while paused");
                assertEq(bh.platform.DummyDrift.mode, 0, "live drift stays untouched until P + 1");
                unpauseAtTick = hostTicks + 2;
            }

            // Scenario 2: Open menu at frame 40, pause at 43 (NOT a snapshot frame!), swap Player Hero (0->1, transforming!) & Bot Hero (0->2), close menu!
            if (!didHeroMenu && curF == 40) {
                didHeroMenu = true;
                TrainingSync.pauseKey(hostCore, "F7", 0);
            }
            if (TrainingSync.paused && curF == 43 && unpauseAtTick < 0) {
                hostMenu.var_1121 = 1; // Scythe/Gauntlets, speed 9, transforming hero!
                hostMenu.var_15031 = 2; // Spear/Katars, speed 3!
                hostMenu.method_8867(); // closes menu -> schedules CMD_SWAP_HERO
                unpauseAtTick = hostTicks + 1;
            }

            if (unpauseAtTick == hostTicks) {
                TrainingSync.pauseKey(hostCore, "F7", 0); // unpause
                unpauseAtTick = -1;
            }

            hostCore.stepTick(0, hostInput(curF));
            var afterF = P2PSession.currentFrame(hostCore);
            if (!TrainingSync.paused) {
                hostFrames.set(afterF, stateSummary(hostCore));
            }
        }
        // Feed final remaining guest inputs so Host reaches confirmed state at frame 100
        for (gf in 90...101) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(42); pkt.writeByte(1); pkt.writeInt(100); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hostCore.stepTick(0, hostInput(100));
        var hostFinal = stateSummary(hostCore);
        var hostFullSwaps = hostMenu.fullSwapCalls;
        assertEq(hostCore.mEntities[0].var_13101.var_12455, 2, "host swapped P0 hero");
        assertEq(hostCore.mEntities[0].mRuneIndex, 2, "host P0 rune");
        assertEq(hostCore.mEntities[0].mCombatBroadcast.mEquippedItem, null, "host P0 weapon cleared on hero swap");
        assertEq(hostCore.mEntities[0].mCombatBroadcast.var_10873, 1, "host P0 transform state");
        assertEq(hostCore.mEntities[2].var_13101.var_12455, 3, "host swapped Bot hero");
        assertEq(hostCore.mEntities[2].var_2947, 70, "host bot damage");
        assertEq(P2PSession.rollbackCount > 0, true, "host experienced rollbacks");

        // --- PASS 2: Run Guest (slot 1, DIFFERENT local rune preference = 0!) ---
        // Deliver Host's packets with +5 frame latency (forcing pause rewind!) AND deliberately
        // deliver CMD_PAUSE(0) BEFORE CMD_SWAP_HERO (testing strict seq reorder buffer!).
        ItemData.sItemIdCounter = 0;
        var guestCore = new SimCore(0);
        var guestMenu = new FakeTrainingMenu(guestCore);
        ScreenManager.owner = guestCore;
        ScreenManager.screenTrainingMenu = guestMenu;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "sim", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(42, 1);
        var rdy0 = new ByteArray(); rdy0.writeByte(1); rdy0.writeInt(42); rdy0.writeByte(0);
        P2PSession.pipeReceived(rdy0);

        // Reorder adjacent CMD packets sent around frame 43 so CMD_PAUSE(0) arrives before CMD_SWAP_HERO!
        var delivered = [for (_ in hostToGuest) false];
        var guestTicks = 0;
        while (P2PSession.currentFrame(guestCore) < 101 && guestTicks < 320) {
            guestTicks++;
            var curF = P2PSession.currentFrame(guestCore);
            // Deliver packets with +5 frame lag (and reverse order within the same sentFrame to simulate UDP reordering!)
            var i = hostToGuest.length - 1;
            while (i >= 0) {
                if (!delivered[i] && hostToGuest[i].sentFrame + 5 <= curF + (TrainingSync.paused ? 10 : 0)) {
                    delivered[i] = true;
                    P2PSession.pipeReceived(hostToGuest[i].data.clone());
                }
                i--;
            }
            guestCore.stepTick(1, guestInput(guestCore.mbGameSteppingPaused ? curF : curF + 1));
        }
        // Drain any remaining packets from Host and run a rollback tick if any late inputs arrived for <= 101
        for (i in 0...hostToGuest.length) {
            if (!delivered[i]) {
                delivered[i] = true;
                P2PSession.pipeReceived(hostToGuest[i].data.clone());
            }
        }
        // Freeze clock at frame 101 so Guest applies any final rollback for frames 97..101 without advancing to 102
        guestCore.mbGameSteppingPaused = true;
        guestCore.stepTick(1, guestInput(101));
        var guestFinal = stateSummary(guestCore);

        assertEq(P2PSession.desyncCount, 0, "zero desyncs between Host and Guest");
        assertEq(guestFinal, hostFinal, "bit-for-bit identical final state across Host and Guest");
        assertEq(guestMenu.var_2845, true, "guest applied synced Damage Reset at P + 1");
        assertEq(bh.platform.DummyDrift.mode, 2, "guest applied synced drift at P + 1");
        assertEq(guestMenu.fullSwapCalls, 2, "guest ran full hero swap once per swap (replays skipped sound reload)");
        assertEq(hostFullSwaps, 2, "host ran full hero swap once per swap");

        // --- PASS 3: High-ping (inputDelay = 2) + snapshot-boundary (frame % 5 == 1) weapon & hero swap ---
        // Host pauses at frame 20 (so weapon equip lands on frame 21, a snapshot frame: 21 % 5 == 1!),
        // then pauses at frame 45 (so hero swap lands on frame 46, a snapshot frame: 46 % 5 == 1!).
        // Guest receives packets with +6 frame lag (forcing rewindToPauseFrame with inputDelay = 2!).
        var hostToGuest2:Array<PacketRecord> = [];
        ItemData.sItemIdCounter = 0;
        var hCore2 = new SimCore(1);
        var hMenu2 = new FakeTrainingMenu(hCore2);
        ScreenManager.owner = hCore2;
        ScreenManager.screenTrainingMenu = hMenu2;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "sim2",
            send: function(_:Dynamic, b:ByteArray):Void {
                hostToGuest2.push({sentFrame: P2PSession.currentFrame(hCore2), data: b.clone()});
            }
        };
        P2PSession.start(99, 0);
        P2PSession.inputDelay = 2;
        var rdyA = new ByteArray(); rdyA.writeByte(1); rdyA.writeInt(99); rdyA.writeByte(1);
        P2PSession.pipeReceived(rdyA);

        var t2 = 0;
        var didW2 = false;
        var didH2 = false;
        var unpause2 = -1;
        while (P2PSession.currentFrame(hCore2) < 80 && t2 < 260) {
            t2++;
            var cf = P2PSession.currentFrame(hCore2);
            if (cf >= 4) {
                var gf = cf - 4;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(99); pkt.writeByte(1); pkt.writeInt(cf); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }
            // inputDelay=2 -> pause lead = 2 + 3 = 5, so scheduling pause at cf=15 pauses at frame 20 -> equip at 21 (21%5==1)!
            if (!didW2 && cf == 15) {
                didW2 = true;
                TrainingSync.pauseKey(hCore2, "F7", 0);
            }
            if (TrainingSync.paused && cf == 20 && unpause2 < 0) {
                hMenu2.method_2973(hMenu2.var_2352[4], 1); // Sword -> Hammer on frame 21!
                unpause2 = t2 + 1;
            }
            // Scheduling pause at cf=40 pauses at frame 45 -> hero swap at 46 (46%5==1)!
            if (!didH2 && cf == 40) {
                didH2 = true;
                TrainingSync.pauseKey(hCore2, "F7", 0);
            }
            if (TrainingSync.paused && cf == 45 && unpause2 < 0) {
                hMenu2.var_1121 = 1;
                hMenu2.method_8867();
                unpause2 = t2 + 1;
            }
            if (unpause2 == t2) {
                TrainingSync.pauseKey(hCore2, "F7", 0);
                unpause2 = -1;
            }
            hCore2.stepTick(0, hostInput(cf));
        }
        for (gf in 70...82) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(99); pkt.writeByte(1); pkt.writeInt(81); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hCore2.mbGameSteppingPaused = true;
        hCore2.stepTick(0, hostInput(80));
        var hFinal2 = stateSummary(hCore2);

        // Guest with inputDelay = 2 and +6 frame lag (forces rewindToPauseFrame with inputDelay = 2!)
        ItemData.sItemIdCounter = 0;
        var gCore2 = new SimCore(3);
        var gMenu2 = new FakeTrainingMenu(gCore2);
        ScreenManager.owner = gCore2;
        ScreenManager.screenTrainingMenu = gMenu2;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "sim2", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(99, 1);
        P2PSession.inputDelay = 2;
        var rdyB = new ByteArray(); rdyB.writeByte(1); rdyB.writeInt(99); rdyB.writeByte(0);
        P2PSession.pipeReceived(rdyB);

        var del2 = [for (_ in hostToGuest2) false];
        var gt2 = 0;
        while (P2PSession.currentFrame(gCore2) < 80 && gt2 < 320) {
            gt2++;
            var cf = P2PSession.currentFrame(gCore2);
            var i = hostToGuest2.length - 1;
            while (i >= 0) {
                if (!del2[i] && hostToGuest2[i].sentFrame + 6 <= cf + (TrainingSync.paused ? 10 : 0)) {
                    del2[i] = true;
                    P2PSession.pipeReceived(hostToGuest2[i].data.clone());
                }
                i--;
            }
            gCore2.stepTick(1, guestInput(cf));
        }
        for (i in 0...hostToGuest2.length) {
            if (!del2[i]) {
                del2[i] = true;
                P2PSession.pipeReceived(hostToGuest2[i].data.clone());
            }
        }
        gCore2.mbGameSteppingPaused = true;
        gCore2.stepTick(1, guestInput(80));
        var gFinal2 = stateSummary(gCore2);

        assertEq(P2PSession.desyncCount, 0, "zero desyncs at delay=2 with snapshot-boundary swaps");
        assertEq(gFinal2, hFinal2, "bit-for-bit identical final state at delay=2 with snapshot-boundary swaps");

        // --- PASS 4A: Heavy packet loss (25% random drops + 22-frame burst blackout > REDUNDANCY=12
        // + startup drops + out-of-order delivery) with non-zero Host, Guest, and Dummy bot inputs! ---
        function hostInput4(f:Int):UInt return (f % 3 == 0) ? 1 : ((f % 5 == 0) ? 2 : 0);
        function guestInput4(f:Int):UInt return (f % 4 == 1) ? 2 : ((f % 6 == 0) ? 1 : 0);
        function botInput4(f:Int):UInt return (f % 7 < 2) ? 1 : ((f % 11 == 0) ? 2 : 0);

        var hToG4:Array<PacketRecord> = [];
        var maxPktFramesSeen = 0;
        ItemData.sItemIdCounter = 0;
        var hCore4 = new SimCore(0);
        var hMenu4 = new FakeTrainingMenu(hCore4);
        ScreenManager.owner = hCore4;
        ScreenManager.screenTrainingMenu = hMenu4;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "lossy",
            send: function(_:Dynamic, b:ByteArray):Void {
                var c = b.clone();
                if (c.length >= 11 && c.bytes[0] == 2) {
                    var cnt = c.bytes[10] & 0xff;
                    if (cnt > maxPktFramesSeen) maxPktFramesSeen = cnt;
                    assertEq(cnt <= 64, true, "PKT_INPUT chunk size stays within safe MTU cap");
                }
                hToG4.push({sentFrame: P2PSession.currentFrame(hCore4), data: c});
            }
        };
        P2PSession.start(77, 0);
        var rdy4A = new ByteArray(); rdy4A.writeByte(1); rdy4A.writeInt(77); rdy4A.writeByte(1);
        P2PSession.pipeReceived(rdy4A);

        // Run Host for 120 frames. During frames 31..52 (22 frames > REDUNDANCY=12!), all Host->Guest
        // packets are dropped, so Guest's ack stays stuck at 30 until recovery packets arrive around frame 57!
        var t4 = 0;
        while (P2PSession.currentFrame(hCore4) < 120 && t4 < 300) {
            t4++;
            var cf = P2PSession.currentFrame(hCore4);
            // Feed Guest's inputs (lagged by 2f, with ack frozen at 30 across the blackout + RTT!)
            if (cf >= 2) {
                var gf = cf - 2;
                var ackVal = (cf >= 31 && cf <= 56) ? 30 : cf;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(77); pkt.writeByte(1); pkt.writeInt(ackVal); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput4(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }
            // Step Host with non-zero bot inputs too
            hCore4.mServerTimeLastTick = hCore4.mServerTimeThisTick;
            hCore4.mServerTimeThisTick = cast (Std.int(hCore4.mServerTimeThisTick) + 16);
            P2PSession.beforeSimulation(hCore4);
            var curT4:UInt = cast (Std.int(hCore4.mServerTimeThisTick) - (Std.int(hCore4.mServerTimeThisTick) % 16));
            var lastT4:UInt = cast (Std.int(hCore4.mServerTimeLastTick) - (Std.int(hCore4.mServerTimeLastTick) % 16));
            if (curT4 != lastT4) {
                var fSample = Std.int(curT4) >> 4;
                var hBits = hostInput4(fSample);
                var bBits = botInput4(fSample);
                RemoteInput.feed(hCore4.mEntities[0].mPlayerInput, curT4, hBits);
                hCore4.mEntities[0].mPlayerInput.var_14156 = hBits;
                bh.platform.Hooks.inputSampled.fire3(hCore4.mEntities[0].mPlayerInput, curT4, hBits);
                RemoteInput.feed(hCore4.mEntities[2].mPlayerInput, curT4, bBits);
                hCore4.mEntities[2].mPlayerInput.var_14156 = bBits;
                bh.platform.Hooks.inputSampled.fire3(hCore4.mEntities[2].mPlayerInput, curT4, bBits);
                P2PSession.onInputsFlushed(curT4);
            }
            if (hCore4.mbDoRollback) {
                var snapT:UInt = cast (Std.int(hCore4.mServerTimeRollback) + 16);
                @:privateAccess hCore4.loadSnap(Std.int(snapT) >> 4);
                lastT4 = hCore4.mServerTimeRollback;
            }
            var steps4 = curT4 > lastT4 ? ((Std.int(curT4) - Std.int(lastT4)) >> 4) : 0;
            var simT4 = lastT4;
            for (si in 0...steps4) {
                simT4 = cast (Std.int(simT4) + 16);
                TrainingSync.onSimStep(hCore4, simT4);
                var sf4 = Std.int(simT4) >> 4;
                if (!(hCore4.mbDoRollback && si == 0) && (sf4 % 5) == 1) {
                    @:privateAccess hCore4.saveSnap(sf4);
                }
                for (e in hCore4.mEntities) {
                    var bits = RemoteInput.bitsAt(e.mPlayerInput, simT4);
                    var dir = ((bits & 1) != 0 ? 1.0 : 0.0) - ((bits & 2) != 0 ? 1.0 : 0.0);
                    e.velX = dir * e.speed;
                    e.posX += e.velX;
                }
            }
            hCore4.mbDoRollback = false;
        }
        // Feed remaining final guest inputs to Host
        for (gf in 115...121) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(77); pkt.writeByte(1); pkt.writeInt(120); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput4(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hCore4.mbGameSteppingPaused = true;
        hCore4.stepTick(0, hostInput4(120));
        var hFinal4 = stateSummary(hCore4);
        assertEq(maxPktFramesSeen > 12, true, "ack-driven retransmission expanded past REDUNDANCY=12 during blackout");

        // Now replay Host's packets to Guest through a brutal lossy + out-of-order channel:
        // - Drop startup packets (sentFrame <= 2)
        // - Drop EVERY packet during the 22-frame blackout (sentFrame 31..52)
        // - Drop ~25% of all other packets (sentFrame % 4 == 1)
        // - Deliver surviving packets out of order (reverse order + 2-frame jitter)
        ItemData.sItemIdCounter = 0;
        var gCore4 = new SimCore(0);
        var gMenu4 = new FakeTrainingMenu(gCore4);
        ScreenManager.owner = gCore4;
        ScreenManager.screenTrainingMenu = gMenu4;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "lossy", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(77, 1);
        var rdy4B = new ByteArray(); rdy4B.writeByte(1); rdy4B.writeInt(77); rdy4B.writeByte(0);
        P2PSession.pipeReceived(rdy4B);

        var kept4:Array<PacketRecord> = [];
        for (rec in hToG4) {
            var sf = rec.sentFrame;
            if (sf <= 2) continue; // startup drop
            if (sf >= 31 && sf <= 52) continue; // 22-frame consecutive blackout (> REDUNDANCY=12!)
            if (sf < 118 && (sf % 4) == 1) continue; // 25% random drop throughout match
            kept4.push(rec);
        }
        var del4 = [for (_ in kept4) false];
        var gt4 = 0;
        var wallTick4 = 0;
        while (P2PSession.currentFrame(gCore4) < 120 && gt4 < 400) {
            gt4++;
            wallTick4++;
            // Deliver packets based on wall-clock ticks (even while Guest is stalled at MAX_PREDICTION!)
            // in reverse order to simulate UDP reordering!
            var i = kept4.length - 1;
            while (i >= 0) {
                var jitter = (i % 3);
                if (!del4[i] && kept4[i].sentFrame + 2 + jitter <= wallTick4) {
                    del4[i] = true;
                    P2PSession.pipeReceived(kept4[i].data.clone());
                }
                i--;
            }
            var cf = P2PSession.currentFrame(gCore4);
            // Note: SimCore.stepTick samples guestInput4 at curFrame+1 (the tick's curTime)
            gCore4.stepTick(1, guestInput4(cf + 1));
        }
        for (i in 0...kept4.length) {
            if (!del4[i]) {
                del4[i] = true;
                P2PSession.pipeReceived(kept4[i].data.clone());
            }
        }
        gCore4.mbGameSteppingPaused = true;
        gCore4.stepTick(1, guestInput4(120));
        var gFinal4 = stateSummary(gCore4);

        assertEq(P2PSession.currentFrame(gCore4), 120, "Guest recovered from 22-frame blackout and reached frame 120");
        assertEq(P2PSession.desyncCount, 0, "zero desyncs across 25% loss + 22-frame burst blackout + reordering");
        assertEq(P2PSession.waitCount > 0, true, "Guest stalled at MAX_PREDICTION during blackout instead of fabricating inputs");
        assertEq(gFinal4, hFinal4, "bit-for-bit identical final state across Host and Guest after heavy packet loss");

        // --- PASS 4B: Out-of-order single-frame gap (frame 3 arrives before frame 2) ---
        // Verifies: (1) remoteConfirmedFrame does NOT skip over missing frame 2,
        // (2) buffered frame 3 is NOT overwritten by frame 1's hold during prediction/rollback,
        // (3) once frame 2 arrives late, rollback converges bit-for-bit with zero-loss reference.
        function runSingleGapScenario(outOfOrder:Bool):String {
            ItemData.sItemIdCounter = 0;
            var c = new SimCore(0);
            var m = new FakeTrainingMenu(c);
            ScreenManager.owner = c;
            ScreenManager.screenTrainingMenu = m;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.reset();
            TrainingSync.init();
            P2PSession.pipe = { name: "ooo", send: function(_:Dynamic, _b:ByteArray):Void {} };
            P2PSession.start(88, 1);
            var r = new ByteArray(); r.writeByte(1); r.writeInt(88); r.writeByte(0);
            P2PSession.pipeReceived(r);

            function sendSingle(f:Int, bits:Int, botBits:Int):Void {
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(88); p.writeByte(0); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(bits); p.writeShort(botBits);
                P2PSession.pipeReceived(p);
            }

            sendSingle(0, 0, 0);
            sendSingle(1, 0, 0);
            if (!outOfOrder) {
                sendSingle(2, 1, 2);
                sendSingle(3, 2, 1);
                sendSingle(4, 1, 0);
                sendSingle(5, 0, 1);
            } else {
                // Deliver frame 3 BEFORE frame 2!
                sendSingle(3, 2, 1);
            }
            for (step in 1...6) {
                if (outOfOrder && step == 4) {
                    // Verify remoteConfirmedFrame stayed at 1 while frame 2 is missing!
                    assertEq(@:privateAccess P2PSession.remoteConfirmedFrame, 1, "remoteConfirmedFrame stays contiguous at 1 before frame 2 arrives");
                    // Now deliver missing frame 2 and future frames 4, 5
                    sendSingle(2, 1, 2);
                    assertEq(@:privateAccess P2PSession.remoteConfirmedFrame, 3, "remoteConfirmedFrame jumps contiguously 1->3 once frame 2 arrives");
                    sendSingle(4, 1, 0);
                    sendSingle(5, 0, 1);
                }
                c.stepTick(1, 0);
            }
            c.mbGameSteppingPaused = true;
            c.stepTick(1, 0);
            return stateSummary(c);
        }
        var refGap = runSingleGapScenario(false);
        var oooGap = runSingleGapScenario(true);
        assertEq(oooGap, refGap, "out-of-order gap converges bit-for-bit with zero-loss reference");

        // --- PASS 4C: Single-tick 18-frame hitch (> REDUNDANCY=12) transmits ALL 18 frames ---
        ItemData.sItemIdCounter = 0;
        var hitchCore = new SimCore(0);
        ScreenManager.owner = hitchCore;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        var hitchFramesSent = new IntMap<Bool>();
        P2PSession.pipe = {
            name: "hitch",
            send: function(_:Dynamic, b:ByteArray):Void {
                var c = b.clone();
                if (c.length >= 11 && c.bytes[0] == 2) {
                    c.position = 10;
                    var cnt = c.readUnsignedByte();
                    for (_ in 0...cnt) {
                        var ff = c.readInt();
                        c.readUnsignedShort();
                        c.readUnsignedShort();
                        hitchFramesSent.set(ff, true);
                    }
                }
            }
        };
        P2PSession.start(91, 0);
        var rH = new ByteArray(); rH.writeByte(1); rH.writeInt(91); rH.writeByte(1);
        P2PSession.pipeReceived(rH);
        hitchCore.stepTick(0, 1); // ready = true, localLatestFrame = 1
        // Peer acks frame 1, then local PC hitches 18 frames in one tick (frame 1 -> frame 19)!
        var ackH = new ByteArray();
        ackH.writeByte(2); ackH.writeInt(91); ackH.writeByte(1); ackH.writeInt(1); ackH.writeByte(1);
        ackH.writeInt(1); ackH.writeShort(0); ackH.writeShort(0);
        P2PSession.pipeReceived(ackH);
        hitchFramesSent = new IntMap<Bool>();
        P2PSession.onInputsFlushed(cast (19 << 4));
        for (f in 2...20) {
            assertEq(hitchFramesSent.exists(f), true, "18-frame hitch transmitted frame " + f + " (no frames dropped past REDUNDANCY=12)");
        }

        // --- PASS 5: TrainingManager bot reset timer (var_15339) & reaction flags survive rollback ---
        // Reproduces the exact bug where one peer predicts across a bot reset (clearing var_15339 = 0)
        // or predicts a late hit (pushing var_15339 forward), then rolls back: without TrainingManager
        // snapshotting in TrainingSync, the bot resets on different frames on Host vs Guest.
        function runBotResetRollbackSim(withLagAndRollback:Bool):String {
            ItemData.sItemIdCounter = 0;
            var c = new SimCore(0);
            var m = new FakeTrainingMenu(c);
            ScreenManager.owner = c;
            ScreenManager.screenTrainingMenu = m;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.reset();
            TrainingSync.init();
            P2PSession.pipe = { name: "tm", send: function(_:Dynamic, _b:ByteArray):Void {} };
            P2PSession.start(95, 1);
            var r = new ByteArray(); r.writeByte(1); r.writeInt(95); r.writeByte(0);
            P2PSession.pipeReceived(r);

            // Host hits the bot on frame 10 (bits=1 -> sets reset deadline to frame 20 = 320ms),
            // then stays neutral on frames 11..17, then hits AGAIN on frame 18 (bits=1 -> pushes deadline to frame 28 = 448ms)!
            function hostBits(f:Int):Int return (f == 10 || f == 18) ? 1 : 0;
            function feedFrame(f:Int):Void {
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(95); p.writeByte(0); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(hostBits(f)); p.writeShort(0);
                P2PSession.pipeReceived(p);
            }

            // Step 35 frames: with lag=4f, Guest predicts frames 18..21 as bits=0, so at frame 20
            // Guest's bot RESETS (clearing var_15339=0 and resetting posX=300, dmg=0)! Then at tick 22
            // Host's frame 18 (bits=1) arrives, rolling Guest back to snap frame 16: TrainingSync MUST
            // restore var_15339=320 so frame 18's hit re-pushes var_15339=448 and resets at frame 28!
            for (tick in 0...36) {
                if (!withLagAndRollback) {
                    feedFrame(tick);
                } else if (tick >= 4) {
                    feedFrame(tick - 4);
                }
                c.mServerTimeLastTick = c.mServerTimeThisTick;
                c.mServerTimeThisTick = cast (Std.int(c.mServerTimeThisTick) + 16);
                P2PSession.beforeSimulation(c);
                var curT:UInt = cast (Std.int(c.mServerTimeThisTick) - (Std.int(c.mServerTimeThisTick) % 16));
                var lastT:UInt = cast (Std.int(c.mServerTimeLastTick) - (Std.int(c.mServerTimeLastTick) % 16));
                if (c.mbDoRollback) {
                    var snapT:UInt = cast (Std.int(c.mServerTimeRollback) + 16);
                    @:privateAccess c.loadSnap(Std.int(snapT) >> 4);
                    lastT = c.mServerTimeRollback;
                }
                var steps = curT > lastT ? ((Std.int(curT) - Std.int(lastT)) >> 4) : 0;
                var simT = lastT;
                for (si in 0...steps) {
                    simT = cast (Std.int(simT) + 16);
                    TrainingSync.onSimStep(c, simT);
                    var sf = Std.int(simT) >> 4;
                    if (!(c.mbDoRollback && si == 0) && (sf % 5) == 1) {
                        @:privateAccess c.saveSnap(sf);
                    }
                    var bot = c.mEntities[2];
                    var hBits = RemoteInput.bitsAt(c.mEntities[0].mPlayerInput, simT);
                    var tm = c.mTrainingManager;
                    if (hBits == 1) {
                        // Simulate a hit on the dummy: knocks it back, adds damage, sets reset timer +160ms
                        bot.posX += 40.0;
                        bot.var_2947 += 25;
                        tm.var_15339 = cast (Std.int(simT) + 160);
                        tm.mbTrainingBotShouldDodge = true;
                    } else if (tm.var_15339 != 0 && simT >= tm.var_15339) {
                        // Simulate TrainingManager.method_2085 bot damage & position reset
                        bot.posX = 300.0;
                        bot.var_2947 = 0;
                        tm.var_15339 = 0;
                        tm.mbTrainingBotShouldDodge = false;
                    }
                }
                c.mbDoRollback = false;
            }
            if (withLagAndRollback) {
                for (f in 32...37) feedFrame(f);
                c.mbGameSteppingPaused = true;
                c.stepTick(1, 0);
            }
            return stateSummary(c) + "|tm=" + c.mTrainingManager.var_15339 + ":" + c.mTrainingManager.mbTrainingBotShouldDodge;
        }
        var tmRef = runBotResetRollbackSim(false);
        var tmRollback = runBotResetRollbackSim(true);
        assertEq(tmRollback, tmRef, "TrainingManager reset timer and reaction flags converge identically across rollbacks");

        // --- PASS 6: 11.02 Entity layout (masked mCurrLives, mCurrHeroDataIdx HP, mColorScheme CombatState) ---
        // Also verify asymmetric per-peer Entity.LOCAL bits (Host=9/1/41 vs Guest=1/9/33) produce identical hashes
        var entP1 = new SimEntity1102(0x12345678, 4);
        var entP1Remote = new SimEntity1102(0x11111111, 5);
        entP1.mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        entP1Remote.mEliminationTimestamp = Entity.PLAYER;
        var entP2Remote = new SimEntity1102(0x9abcdef0, 4);
        var entP2 = new SimEntity1102(0x22222222, 5);
        entP2Remote.mEliminationTimestamp = Entity.PLAYER;
        entP2.mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        entP1.mColorScheme.mEquippedItem = new ItemData({mItemName: "Pistol"}, 0, 10, 1);
        entP2Remote.mColorScheme.mEquippedItem = new ItemData({mItemName: "Pistol"}, 0, 10, 1);
        assertEq(OnlineTraining.combatState(entP1), entP1.mColorScheme, "combatState resolves mColorScheme over Companion");
        assertEq(OnlineTraining.heroDataList(entP1), entP1.mLastPhysPosX_index, "heroDataList resolves mLastPhysPosX_index");
        var h1 = @:privateAccess P2PSession.computeStateHash({mEntities: [entP1, entP1Remote]});
        var h2 = @:privateAccess P2PSession.computeStateHash({mEntities: [entP2Remote, entP2]});
        assertEq(h1, h2, "computeStateHash ignores XOR-masked mCurrLives and per-peer Entity.LOCAL bits");
        entP2Remote.mCurrHeroDataIdx = 35.0;
        var hDmg = @:privateAccess P2PSession.computeStateHash({mEntities: [entP2Remote, entP2]});
        assertEq(h1 != hDmg, true, "computeStateHash detects mCurrHeroDataIdx damage divergence");

        // delay=0f trailing confirmation never skips HASH_INTERVAL boundaries (30, 60)
        var coreLead = new SimCore(0);
        coreLead.mEntities = [cast entP1];
        ScreenManager.owner = coreLead;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        var hashesSent:Array<Int> = [];
        P2PSession.pipe = {
            name: "hashlead",
            send: function(_:Dynamic, b:flash.utils.ByteArray):Void {
                var c = b.clone();
                c.position = 0;
                if (c.readUnsignedByte() == 5) { // PKT_HASH
                    c.readInt(); // room
                    hashesSent.push(c.readInt());
                }
            }
        };
        P2PSession.start(77, 0);
        var rdyLead = new ByteArray(); rdyLead.writeByte(1); rdyLead.writeInt(77); rdyLead.writeByte(1);
        P2PSession.pipeReceived(rdyLead);
        for (tick in 0...64) {
            if (tick >= 2) {
                var f = tick - 2; // remoteConfirmedFrame lags 2 frames behind curFrame (like delay=0f)
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(77); p.writeByte(1); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(0); p.writeShort(0);
                P2PSession.pipeReceived(p);
            }
            coreLead.mServerTimeLastTick = coreLead.mServerTimeThisTick;
            coreLead.mServerTimeThisTick = cast (Std.int(coreLead.mServerTimeThisTick) + 16);
            P2PSession.beforeSimulation(coreLead);
            P2PSession.onSimStep(coreLead, coreLead.mServerTimeThisTick);
        }
        assertEq(hashesSent.indexOf(30) >= 0 && hashesSent.indexOf(60) >= 0, true, "delay=0f trailing confirmation flushes both frame 30 and 60 hashes");
        assertEq(P2PSession.desyncCount, 0, "zero false-positive desyncs across delayed hash flushing");
    }
}
