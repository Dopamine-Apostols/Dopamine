"""DopamineBH official-client patch table and log instrumentation for `pipeline/build_client.py`."""
from __future__ import annotations

import re

LOGGED_TAGS = ("ChecksumManager",)

# Owned engine hooks live directly in engine/port/ behind -D dopamine_official (no substring patches needed).
ENGINE_PATCHES: list[tuple[str, str, str]] = []

PREVIEW_START = "      public function UpdatePlayerPreviews():Void\n      {\n"
CLEAR_START = "      override public function OnClearScreen():Void\n      {\n"
DESTROY_START = "      override public function OnDestroyScreen():Void\n      {\n"

GAME_PATCHES = [
    ("HttpCall.hx",
     "var_4849(var_12511.data,var_14684);",
     "var_4849(port.runtime.AirCoerce.forCallee(var_4849, 0, var_12511.data),var_14684);"),
    ("GameApp.hx", "         port.runtime.As3.nativeWindow(_loc4_).width = param1;\n"
     "         port.runtime.As3.nativeWindow(_loc4_).height = param2;\n",
     "         port.runtime.NcWindow.resize(param1,param2);\n"),
    # Platform bootstrap & feature hooks (Bot DI/Recovery, Discord Rich Presence, Input Display)
    ("GameApp.hx",
     "      public static function main():Void\n      {\n         GameApp.startup();\n      }\n",
     "      public static function main():Void\n      {\n         bh.platform.Platform.init();\n         GameApp.startup();\n      }\n"),
    ("GameApp.hx",
     "         Lib.current.stage.addChild(GameApp.mainInstance);\n         GameApp.mainInstance.Init();\n      }\n",
     "         Lib.current.stage.addChild(GameApp.mainInstance);\n         GameApp.mainInstance.Init();\n         bh.platform.Hooks.gameCreated.fire1(GameApp.mainInstance);\n      }\n"),
    ("GameCore.hx",
     "      public function setGameState(param1:UInt):Void\n      {\n",
     "      public function setGameState(param1:UInt):Void\n      {\n         bh.platform.Hooks.gameStateChanging.fire2(gameState,param1);\n"),
    ("GameCore.hx",
     "      public function EndMatch(param1:Bool = true):Void\n      {\n",
     "      public function EndMatch(param1:Bool = true):Void\n      {\n         bh.platform.Platform.onMatchEnded();\n"),
    ("GameCore.hx",
     "      public function EndStateCouch():Void\n      {\n",
     "      public function EndStateCouch():Void\n      {\n         bh.platform.Platform.onMatchEnded();\n"),
    ("GameCore.hx",
     "         mGameStartTime = port.runtime.As3.toUInt(param1);\n",
     "         mGameStartTime = port.runtime.As3.toUInt(param1);\n         bh.platform.Platform.onMatchClockStarted(this);\n"),
    ("GameCore.hx",
     "      public function onKeyDown(param1:KeyboardEvent):Void\n      {\n",
     "      public function onKeyDown(param1:KeyboardEvent):Void\n      {\n         if(bh.platform.Hooks.keyDown.fireUntilHandled1(param1)) return;\n"),
    ("GameCore.hx",
     "      public function method_990():Bool\n      {\n",
     "      public function method_990():Bool\n      {\n         bh.platform.Hooks.simulationFrame.fire1(this);\n"),
    ("Main.hx",
     "      public function onEnterFrame(param1:Event):Void\n      {\n",
     "      public function onEnterFrame(param1:Event):Void\n      {\n         bh.platform.Hooks.frameStarting.fire0();\n"),
    ("ScreenBase.hx",
     "            OnCreateScreen();\n",
     "            OnCreateScreen();\n            bh.platform.Hooks.screenCreated.fire1(this);\n"),
    ("SavedData.hx",
     "         SavedData.store = param1;\n      }\n",
     "         SavedData.store = param1;\n         bh.platform.Hooks.settingsAttached.fire1(param1);\n      }\n"),
    ("Localization.hx",
     "               port.runtime.As3.setIndex(_loc8_.h, _loc6_, _loc7_);\n            }\n         }\n      }\n",
     "               port.runtime.As3.setIndex(_loc8_.h, _loc6_, _loc7_);\n            }\n         }\n         bh.platform.Hooks.stringsLoaded.fire1(this);\n      }\n"),
    ("PlayerInput.hx",
     "      public function method_8330(param1:UInt):Void\n      {\n",
     "      public function method_8330(param1:UInt):Void\n      {\n         if(bh.platform.Hooks.inputSampling.fireUntilHandled2(this,param1)) return;\n"),
    ("PlayerInput.hx",
     "            var_14156 = port.runtime.As3.toUInt(_loc7_);\n         }\n      }\n",
     "            var_14156 = port.runtime.As3.toUInt(_loc7_);\n         }\n         bh.platform.Hooks.inputSampled.fire3(this,param1,var_14156);\n      }\n"),
    ("PlayerInput.hx",
     "         if(mBotInput != null)\n         {\n            _loc7_ = port.runtime.As3.toUInt(_loc7_ | (mBotInput.mIsDownState | mBotInput.mActionThisFrame));\n            mBotInput.mActionThisFrame = 0;\n         }\n",
     "         if(mBotInput != null)\n         {\n            var _bhBotBits:UInt = port.runtime.As3.toUInt(mBotInput.mIsDownState | mBotInput.mActionThisFrame);\n            mBotInput.mActionThisFrame = 0;\n            _bhBotBits = bh.platform.BotHumaniser.filterSample(this,param1,_bhBotBits);\n            _loc7_ = port.runtime.As3.toUInt(_loc7_ | _bhBotBits);\n         }\n"),
    ("Brain.hx",
     "      public function InitializeDifficulty():Void\n      {\n",
     "      public function InitializeDifficulty():Void\n      {\n         if(bh.platform.BotHumaniser.onInitDifficulty(this)) return;\n"),
    ("Brain.hx",
     "      public function Think(param1:UInt):Void\n      {\n",
     "      public function Think(param1:UInt):Void\n      {\n         bh.platform.BotHumaniser.onBrainThink(this,param1);\n"),
    ("Brain.hx",
     "      public function CheckNeedToDodge(param1:UInt):UInt\n      {\n",
     "      public function CheckNeedToDodge(param1:UInt):UInt\n      {\n         if(bh.platform.BotHumaniser.shouldSuppressDodgeCheck(this,param1)) return 0;\n"),
    ("Brain.hx",
     "      public function FirePowers(param1:UInt):Void\n      {\n",
     "      public function FirePowers(param1:UInt):Void\n      {\n         if(bh.platform.BotHumaniser.shouldThrottleFirePower(this,param1)) return;\n"),
    ("Brain.hx",
     "         var _loc1_:UInt = mDifficulty;\n         switch(port.runtime.As3.toInt(_loc1_))\n",
     "         mDifficulty = bh.platform.BotHumaniser.bindBrain(this,mDifficulty);\n         var _loc1_:UInt = mDifficulty;\n         switch(port.runtime.As3.toInt(_loc1_))\n"),
    ("ScreenTrainingMenu.hx",
     "         ScreenTrainingMenu.BOT_ATTACK_LABELS = [10,11,12,13,14,9,3,4,5,6,7,8];\n",
     "         ScreenTrainingMenu.BOT_ATTACK_LABELS = [10,11,12,13,14,9,3,4,5,6,7,8,101,102,103,104];\n"),
    ("ScreenTrainingMenu.hx",
     "         port.runtime.As3.setIndex(_loc3_.h, 8, \"UI_TrainingSettings_Trainer_Chosen\");\n",
     "         port.runtime.As3.setIndex(_loc3_.h, 8, \"UI_TrainingSettings_Trainer_Chosen\");\n         port.runtime.As3.setIndex(_loc3_.h, 101, \"Human (Easy)\");\n         port.runtime.As3.setIndex(_loc3_.h, 102, \"Human (Medium)\");\n         port.runtime.As3.setIndex(_loc3_.h, 103, \"Human (Hard)\");\n         port.runtime.As3.setIndex(_loc3_.h, 104, \"Human (Chosen)\");\n"),
    ("ScreenTrainingMenu.hx",
     "               if(_loc11_ >= 2)\n               {\n                  _loc10_ = _loc11_ > 8;\n               }\n",
     "               if(_loc11_ >= 2)\n               {\n                  _loc10_ = _loc11_ > 8 && !bh.platform.BotHumaniser.isHumanRank(_loc11_);\n               }\n"),
    ("ScreenTrainingMenu.hx",
     "         if(_loc2_ < 2 || _loc2_ > 8)\n         {\n",
     "         if(_loc2_ < 2 || (_loc2_ > 8 && !bh.platform.BotHumaniser.isHumanRank(_loc2_)))\n         {\n"),
    ("ScreenTrainingMenu.hx",
     "         method_6098(Class_573.Bot_ResetMode,\"UI_TrainingSettings_Bot_Reset_Mode\",4);\n      }\n",
     "         method_6098(Class_573.Bot_ResetMode,\"UI_TrainingSettings_Bot_Reset_Mode\",4);\n         bh.platform.Hooks.trainingMenuBuilt.fire1(this);\n      }\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_7548(param1:Class_709):Void\n      {\n",
     "      override public function method_7548(param1:Class_709):Void\n      {\n         if(bh.platform.Hooks.trainingRowState.fireUntilHandled2(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function UpdateValuesFromExternalSource(param1:Class_709):Void\n      {\n",
     "      override public function UpdateValuesFromExternalSource(param1:Class_709):Void\n      {\n         if(bh.platform.Hooks.trainingRowValue.fireUntilHandled2(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_2973(param1:Class_709, param2:Int):Bool\n      {\n",
     "      override public function method_2973(param1:Class_709, param2:Int):Bool\n      {\n         if(bh.platform.Hooks.trainingRowChange.fireUntilHandled3(this,param1,param2)) return true;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_602(param1:Class_709):Void\n      {\n",
     "      override public function method_602(param1:Class_709):Void\n      {\n         if(bh.platform.net.TrainingSync.onMenuAction(this,param1)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "      override public function method_8867():Void\n      {\n",
     "      override public function method_8867():Void\n      {\n         if(bh.platform.net.TrainingSync.onMenuClose(this)) return;\n"),
    ("ScreenTrainingMenu.hx",
     "                  if(!(!port.runtime.As3.toBool(_loc15_) && _loc7_))\n",
     "                  if(!(!port.runtime.As3.toBool(_loc15_) && _loc7_ && (!bh.platform.OnlineTraining.active || bh.platform.OnlineTraining.isBot(_loc14_))))\n"),
    ("ScreenTrainingMenu.hx",
     "      public function BeginTrainingMode():Void\n      {\n",
     "      public function BeginTrainingMode():Void\n      {\n         bh.platform.Hooks.trainingStarting.fire1(this);\n"),
    ("ScreenTrainingMenu.hx",
     "         if((_loc4_))\n         {\n            method_602(param1);\n         }\n         return _loc4_;\n",
     "         if((_loc4_))\n         {\n            method_602(param1);\n            bh.platform.Hooks.trainingRowChanged.fire2(this,param1);\n         }\n         return _loc4_;\n"),
    # Ranked 1v1 & 2v2 and unranked/private 1v1 loading screens: stat panels alongside/above the legend cards (cards untouched)
    ("ScreenMatchPreviewRanked1v1.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreviewRanked1v1.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked1v1.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreviewRanked2v2.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreview.hx", PREVIEW_START,
     PREVIEW_START + "         bh.platform.Hooks.rankedPreviewShown.fire1(this);\n"),
    ("ScreenMatchPreview.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    ("ScreenMatchPreview.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.Hooks.rankedPreviewCleared.fire1(this);\n"),
    # Online Training Mode (2v2 P2P rollback, shared pause/step, deterministic seed, multi-human bot check)
    ("GameCore.hx",
     "         var_14991 = new Level(this);\n         if(param2 == null)\n         {\n",
     "         var_14991 = new Level(this);\n         if(param2 == null) { param2 = bh.platform.net.PeerTraining.takeSeed(); }\n         if(param2 == null)\n         {\n"),
    ("GameCore.hx",
     "      public function BeginStatePause():Void\n      {\n",
     "      public function BeginStatePause():Void\n      {\n         if(bh.platform.Hooks.pauseMenuPausing.fireUntilHandled1(this)) return;\n"),
    ("GameCore.hx",
     "      public function method_5075():Bool\n      {\n",
     "      public function method_5075():Bool\n      {\n         if(ScreenManager.screenTrainingMenu != null && port.runtime.As3.toBool(ScreenManager.screenTrainingMenu.isActive)) return true;\n"),
    ("GameCore.hx",
     "         _loc4_ = (_loc2_) ? mServerTimeThisTick : mTimeThisTick;\n         _loc5_ = (_loc2_) ? mServerTimeLastTick : var_1196;\n",
     "         bh.platform.Hooks.beforeSimulation.fire1(this);\n         _loc4_ = (_loc2_) ? mServerTimeThisTick : mTimeThisTick;\n         _loc5_ = (_loc2_) ? mServerTimeLastTick : var_1196;\n"),
    ("GameCore.hx",
     "                  _loc11_.mPlayerInput.method_8330(_loc7_);\n               }\n            }\n",
     "                  _loc11_.mPlayerInput.method_8330(_loc7_);\n               }\n            }\n            bh.platform.Hooks.inputsFlushed.fire1(_loc7_);\n"),
    ("GameCore.hx",
     "            SoundManager.var_15570 = _loc17_;\n",
     "            SoundManager.var_15570 = _loc17_;\n            bh.platform.net.TrainingSync.onSimStep(this,_loc17_);\n"),
    ("GameCore.hx",
     "               else if((method_3227()))\n               {\n                  return true;\n               }\n",
     "               else if(bh.platform.net.TrainingSync.pauseKey(this,\"F7\",0))\n               {\n                  return true;\n               }\n               else if((method_3227()))\n               {\n                  return true;\n               }\n"),
    ("GameCore.hx",
     "            case 37:\n               if(method_2385(GetTimeHeld(param1,param2)))\n",
     "            case 37:\n               if(bh.platform.net.TrainingSync.pauseKey(this,\"F6\",GetTimeHeld(param1,param2))) return true;\n               if(method_2385(GetTimeHeld(param1,param2)))\n"),
    ("GameCore.hx",
     "            case 38:\n               if(method_2634(GetTimeHeld(param1,param2)))\n",
     "            case 38:\n               if(bh.platform.net.TrainingSync.pauseKey(this,\"F5\",GetTimeHeld(param1,param2))) return true;\n               if(method_2634(GetTimeHeld(param1,param2)))\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            SetClientReactSettings(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            SetClientReactSettings(param1,param2);\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            return SetClientDeathSettings(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            return SetClientDeathSettings(param1,param2);\n"),
    ("TrainingManager.hx",
     "         if(param1 == owner.mClientEnt)\n         {\n            method_6085(param1,param2);\n",
     "         if(param1 == owner.mClientEnt || !bh.platform.OnlineTraining.isBot(param1))\n         {\n            method_6085(param1,param2);\n"),
    # Profile Analyzer: dropdown hooks across HubScreenLobby, HubScreenFriends, HubScreenClan, ScreenParty + UI input hook
    ("HubScreenLobby.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenLobby.hx",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n"),
    ("HubScreenFriends.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenFriends.hx",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n",
     "            UpdateHighlighter();\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n"),
    ("HubScreenClan.hx",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            mDropdownMenu.Show();\n",
     "            mUpdateDropDown = true;\n            UpdateDropdownOptions();\n            bh.platform.Hooks.dropdownBuilt.fire1(this);\n            mDropdownMenu.Show();\n"),
    ("HubScreenClan.hx",
     "         UpdateDropdownOptions();\n      }\n",
     "         UpdateDropdownOptions();\n         bh.platform.Hooks.dropdownBuilt.fire1(this);\n      }\n"),
    ("ScreenParty.hx",
     "            mPortraitTypeViewedLast = port.runtime.As3.toUInt(_loc3_);\n         }\n         return port.runtime.As3.toUInt(port.runtime.As3.toInt(mDropdownMenu.mOptionCallbacks.length)) > 0;\n",
     "            mPortraitTypeViewedLast = port.runtime.As3.toUInt(_loc3_);\n         }\n         bh.platform.Hooks.dropdownBuilt.fire1(this);\n         return port.runtime.As3.toUInt(port.runtime.As3.toInt(mDropdownMenu.mOptionCallbacks.length)) > 0;\n"),
    ("ScreenManager.hx",
     "      public static function HandleInput(param1:Int):Bool\n      {\n",
     "      public static function HandleInput(param1:Int):Bool\n      {\n         if(bh.platform.Hooks.uiInput.fireUntilHandled1(param1)) return true;\n"),
    # Crossover & Epic/Mythic Animation Toggle: revert signature anims/VFX/SFX to parent legend while keeping skin model
    ("ActivePower.hx",
     "         var _loc8_:PowerType = cast(mPowerType);\n"
     "         var _loc9_:Entity = mOwnerEnt;\n",
     "         var _loc8_:PowerType = cast(mPowerType);\n"
     "         var _loc9_:Entity = mOwnerEnt;\n"
     "         bh.platform.CrossoverToggle.beginPower(_loc9_,_loc8_);\n"),
    ("ActivePower.hx",
     "         var _loc2_:Entity = mOwnerEnt;\n",
     "         var _loc2_:Entity = mOwnerEnt;\n"
     "         bh.platform.CrossoverToggle.beginPower(_loc2_,_loc1_);\n"),
    ("ActivePower.hx",
     "               _loc11_ = port.runtime.As3.coerceString(_loc8_.soundName);\n",
     "               if(bh.platform.CrossoverToggle.shouldRevertPower(mOwnerEnt,mPowerType)) _loc10_ = null;\n"
     "               _loc11_ = port.runtime.As3.coerceString(_loc8_.soundName);\n"),
    ("PowerType.hx",
     "            if(param1 != null)\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(param1.mCostumeID);\n"
     "            }\n"
     "            if(param2 != null)\n"
     "            {\n"
     "               _loc8_ = port.runtime.As3.toUInt(param2.mSpawnBotID);\n"
     "            }\n",
     "            if(param1 != null)\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(param1.mCostumeID);\n"
     "            }\n"
     "            if(param2 != null)\n"
     "            {\n"
     "               _loc8_ = port.runtime.As3.toUInt(param2.mSpawnBotID);\n"
     "            }\n"
     "            if(bh.platform.CrossoverToggle.consumeRevert(this))\n"
     "            {\n"
     "               _loc7_ = port.runtime.As3.toUInt(bh.platform.CrossoverToggle.baseCostumeId(param1));\n"
     "               param3 = null;\n"
     "            }\n"),
    ("CombatState.hx",
     "                  _loc28_ = cast(_loc12_.",
     "                  _loc28_ = bh.platform.CrossoverToggle.shouldRevertPower(_loc12_,param2) ? null : cast(_loc12_."),
    ("Entity.hx",
     "            if(port.runtime.As3.hasKey(StringMap.reserved, _loc5_))\n"
     "            {\n"
     "               return (cast _loc6_.getReserved(_loc5_) : GfxType);\n"
     "            }\n"
     "            return (cast port.runtime.As3.index(_loc6_.h, _loc5_) : GfxType);\n"
     "         }\n"
     "         return param1;\n"
     "      }\n",
     "            if(bh.platform.CrossoverToggle.shouldRevertCostumeGfx(this)) return param1;\n"
     "            if(port.runtime.As3.hasKey(StringMap.reserved, _loc5_))\n"
     "            {\n"
     "               return (cast _loc6_.getReserved(_loc5_) : GfxType);\n"
     "            }\n"
     "            return (cast port.runtime.As3.index(_loc6_.h, _loc5_) : GfxType);\n"
     "         }\n"
     "         return param1;\n"
     "      }\n"),
    # Game Review: live match recording, rollback sync, replay sidecar save, and scoreboard/replays buttons
    ("GameCore.hx",
     "      public function InitReplayWrite(param1:UInt, param2:UInt, param3:Bool):Void\n      {\n",
     "      public function InitReplayWrite(param1:UInt, param2:UInt, param3:Bool):Void\n      {\n         bh.platform.GameReview.onNewMatch();\n"),
    ("GameCore.hx",
     "            mCombatManager.ClearHitQueue();\n",
     "            mCombatManager.ClearHitQueue();\n"
     "            bh.platform.GameReviewRecorder.onRollback(this,_loc7_);\n"
     "            bh.platform.Hooks.rollback.fire2(this,_loc7_);\n"),
    ("GameCore.hx",
     "            _loc17_ = port.runtime.As3.toUInt(port.runtime.As3.numeric('+', _loc17_, 16));\n",
     "            _loc17_ = port.runtime.As3.toUInt(port.runtime.As3.numeric('+', _loc17_, 16));\n"
     "            bh.platform.GameReviewRecorder.onSimTick(this,_loc17_);\n"),
    ("Entity.hx",
     "         mDodgeDuration = port.runtime.As3.toUInt(param2);\n",
     "         mDodgeDuration = port.runtime.As3.toUInt(param2);\n"
     "         bh.platform.GameReviewRecorder.onDodge(this,param1,param2);\n"),
    ("Entity.hx",
     "            mbCosmetic_WasHitThisFrame = true;\n",
     "            mbCosmetic_WasHitThisFrame = true;\n"
     "            bh.platform.GameReviewRecorder.onDash(this,param1);\n"),
    ("Entity.hx",
     "         var _loc7_:Float = (param2) ? 0.86 : 1.0;\n",
     "         bh.platform.GameReviewRecorder.onJump(this,param1);\n"
     "         var _loc7_:Float = (param2) ? 0.86 : 1.0;\n"),
    ("Entity.hx",
     "         var _loc6_:Moment = cast(owner.mMomentManager.LogMoment_Kill(param1,_loc4_,this));\n",
     "         bh.platform.GameReviewRecorder.onKill(this,_loc4_,param1);\n"
     "         var _loc6_:Moment = cast(owner.mMomentManager.LogMoment_Kill(param1,_loc4_,this));\n"),
    ("CombatManager.hx",
     "         var _loc5_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param2.sourceEntID)) : Entity);\n"
     "         var _loc6_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param3.sourceEntID)) : Entity);\n",
     "         var _loc5_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param2.sourceEntID)) : Entity);\n"
     "         var _loc6_:Entity = (cast port.runtime.As3.imapGet(owner.mEntitiesHash, port.runtime.As3.toInt(param3.sourceEntID)) : Entity);\n"
     "         bh.platform.GameReviewRecorder.onClash(owner,param1,_loc5_,_loc6_);\n"),
    ("CombatManager.hx",
     "mEquippedItem.mDamageTakenWhileEquipped += param4;\n"
     "         }\n"
     "      }\n",
     "mEquippedItem.mDamageTakenWhileEquipped += param4;\n"
     "         }\n"
     "         bh.platform.GameReviewRecorder.onDamage(param1,param2,param3,param4,param5,param7);\n"
     "      }\n"),
    ("CombatState.hx",
     "mActivePower != null && !port.runtime.As3.toBool(mActivePower.bBackgroundPower))\n"
     "            {\n",
     "mActivePower != null && !port.runtime.As3.toBool(mActivePower.bBackgroundPower))\n"
     "            {\n"
     "               bh.platform.GameReviewRecorder.onPowerUsed(mActivePower.mOwnerEnt,param1,_loc7_,param2);\n"),
    ("CombatState.hx",
     "            _loc13_.mThrownTimeStamp = param1;\n",
     "            _loc13_.mThrownTimeStamp = param1;\n"
     "            bh.platform.GameReviewRecorder.onThrowUsed(owner,param1,_loc13_.mThrownByEntID,_loc13_.mItemType);\n"),
    ("ReplayWrite.hx",
     "            mFileStream.open(_loc11_,FileMode.WRITE);\n"
     "            mFileStream.writeBytes(mBitStream.mByteList);\n"
     "            mFileStream.close();\n",
     "            mFileStream.open(_loc11_,FileMode.WRITE);\n"
     "            mFileStream.writeBytes(mBitStream.mByteList);\n"
     "            mFileStream.close();\n"
     "            bh.platform.GameReviewRecorder.onReplaySaved(_loc11_.nativePath);\n"),
    ("ScreenScoreboard.hx",
     "         OnInitDisplayWithParams(param1,param2,param3);\n"
     "         activate();\n",
     "         OnInitDisplayWithParams(param1,param2,param3);\n"
     "         activate();\n"
     "         bh.platform.GameReview.onScoreboardShown(this,param3);\n"),
    ("ScreenScoreboard.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.GameReview.onScoreboardCleared();\n"),
    ("ScreenScoreboard.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.GameReview.onScoreboardCleared();\n"),
    ("SubScreenReplays.hx",
     "      override public function OnInitDisplay():Void\n"
     "      {\n",
     "      override public function OnInitDisplay():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplaysOpened(this);\n"),
    ("SubScreenReplays.hx", CLEAR_START,
     CLEAR_START + "         bh.platform.GameReview.onReplaysCleared();\n"),
    ("SubScreenReplays.hx", DESTROY_START,
     DESTROY_START + "         bh.platform.GameReview.onReplaysCleared();\n"),
    ("SubScreenReplays.hx",
     "      override public function OnDropFocus():Void\n"
     "      {\n",
     "      override public function OnDropFocus():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "            PreviewFile(_loc4_.mFile.name,_loc8_);\n",
     "            PreviewFile(_loc4_.mFile.name,_loc8_);\n"
     "            bh.platform.GameReview.onReplayPreviewed(_loc4_.mFile.name, _loc4_.mFile.nativePath);\n"),
    ("SubScreenReplays.hx",
     "         RenderFolderPreview();\n",
     "         RenderFolderPreview();\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "      public function RenderEmptyPreview():Void\n"
     "      {\n",
     "      public function RenderEmptyPreview():Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    ("SubScreenReplays.hx",
     "      public function RenderPreviewError(param1:Bool):Void\n"
     "      {\n",
     "      public function RenderPreviewError(param1:Bool):Void\n"
     "      {\n"
     "         bh.platform.GameReview.onReplayPreviewed(null);\n"),
    # Startup optimizations: remove hardcoded 4s/8s loading screen timer, raise loader concurrency, native SHA-256 & fast XML parser
    ("ScreenLoading.hx",
     "      public function GetMinDur():UInt\n"
     "      {\n"
     "         if((mPhaseStatus & 1 << ScreenLoading.PHASE_CONNECTING_TO_BRAWLHALLA) != 0)\n"
     "         {\n"
     "            return port.runtime.As3.uintConst(4000);\n"
     "         }\n"
     "         return port.runtime.As3.uintConst(8000);\n"
     "      }",
     "      public function GetMinDur():UInt\n"
     "      {\n"
     "         return port.runtime.As3.uintConst(0);\n"
     "      }"),
    ("ScreenLoading.hx",
     "port.runtime.As3.toUInt(port.runtime.As3.toUInt(mDisplayTimeStamp + GetMinDur()) - 2000)",
     "port.runtime.As3.toUInt(mDisplayTimeStamp + port.runtime.As3.uintConst(6000))"),
    ("ScreenLoading.hx",
     "port.runtime.As3.toUInt(port.runtime.As3.toUInt(mDisplayTimeStamp + GetMinDur()) - 1000)",
     "mDisplayTimeStamp"),
    ("ArchiveLoader.hx",
     "public static var MAX_CONN_COUNT:UInt = 6;",
     "public static var MAX_CONN_COUNT:UInt = 16;"),
    ("ArchiveLoader.hx",
     ") <= 6)\n                  {\n",
     ") <= ArchiveLoader.MAX_CONN_COUNT)\n                  {\n"),
    ("Crypto.hx",
     "      public static function ConvertStringToWordBuffer(param1:String, param2:Bool):Array<Dynamic>\n"
     "      {\n",
     "      public static function ConvertStringToWordBuffer(param1:String, param2:Bool):Array<Dynamic>\n"
     "      {\n"
     "         if(!param2) return [port.runtime.services.NativeCrypto.sha256Latin1(param1)];\n"),
    ("Crypto.hx",
     "(param1:ByteArray, param2:Bool):Array<Dynamic>\n"
     "      {\n",
     "(param1:ByteArray, param2:Bool):Array<Dynamic>\n"
     "      {\n"
     "         if(!param2) return [port.runtime.services.NativeCrypto.sha256ByteArray(param1)];\n"),
    ("Crypto.hx",
     "      public static function SHA256_Internal(param1:Array<Dynamic>):String\n"
     "      {\n",
     "      public static function SHA256_Internal(param1:Array<Dynamic>):String\n"
     "      {\n"
     "         return port.runtime.services.NativeCrypto.sha256Words(param1);\n"),
    ("Crypto.hx",
     "      public static function SHA256(param1:String):String\n"
     "      {\n",
     "      public static function SHA256(param1:String):String\n"
     "      {\n"
     "         return port.runtime.services.NativeCrypto.sha256Latin1(param1);\n"),
    ("Crypto.hx",
     "      public static function SHA256ByteArray(param1:ByteArray):String\n"
     "      {\n",
     "      public static function SHA256ByteArray(param1:ByteArray):String\n"
     "      {\n"
     "         return port.runtime.services.NativeCrypto.sha256ByteArray(param1);\n"),
    ("haxe/xml/LegacyParser.hx",
     "      public static function doParse(param1:String, param2:Bool, param3:Int = 0, param4:LegacyXml = null):Int\n"
     "      {\n",
     "      public static function doParse(param1:String, param2:Bool, param3:Int = 0, param4:LegacyXml = null):Int\n"
     "      {\n"
     "         return port.runtime.FastXmlParser.doParse(param1, param2, param3, param4);\n"),
    ("LegacyXml.hx",
     "         nodeType = port.runtime.As3.toInt(param1);\n"
     "         children = [];\n"
     "         attributeMap = new StringMap();\n",
     "         nodeType = port.runtime.As3.toInt(param1);\n"
     "         children = (nodeType == LegacyXml.Element || nodeType == LegacyXml.Document) ? [] : null;\n"
     "         attributeMap = nodeType == LegacyXml.Element ? new StringMap() : null;\n"),
]


def log_lines(text: str) -> tuple[str, int]:
    pattern = re.compile(r'^(\s*)(_loc\d+_) = \(?port\.runtime\.As3\.coerceString\(\(?"\[(' + "|".join(LOGGED_TAGS)
                         + r')\b.*;\s*$')
    lines = text.splitlines(keepends=True)
    count = 0
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            lines[i] = line.rstrip("\r\n") + f" port.runtime.NcLog.say({match.group(2)});\n"
            count += 1
    return "".join(lines), count


def patch_csv_scanner(text: str) -> str:
    """Replace Brawlhalla's Dynamic-boxing CSV row scanner (Class_103) with FastCsvScanner without FFDec IDs."""
    if ("public var mData:String;" not in text
            or "= 34;" not in text or "= 44;" not in text or "= 10;" not in text or "= 13;" not in text):
        return text
    pos_m = re.search(r'(\w+)\s*=\s*port\.runtime\.As3\.toInt\(param2\);', text)
    len_m = re.search(r'(\w+)\s*=\s*port\.runtime\.As3\.toInt\(mData\.length\);', text)
    cols_m = re.search(r'public var (\w+):Vector<Int>;', text)
    if not (pos_m and len_m and cols_m):
        return text
    pos_f, len_f, cols_f = pos_m.group(1), len_m.group(1), cols_m.group(1)

    scan_re = re.compile(
        r'      public function (method_\d+)\(\):Bool\n'
        r'      \{\n'
        r'         var _loc3_:UInt = 0;\n'
        r'         var _loc4_:Dynamic;\n'
        r'         var _loc5_:Dynamic;\n'
        r'         var _loc1_:Bool = false;\n'
        r'.*?'
        r'         return false;\n'
        r'      \}',
        re.S,
    )
    text, n_scan = scan_re.subn(
        lambda m: (
            f"      public function {m.group(1)}():Bool\n"
            f"      {{\n"
            f"         var _np:Int = port.runtime.FastCsvScanner.scanRow(mData, {pos_f}, {len_f}, {cols_f});\n"
            f"         if(_np < 0)\n"
            f"         {{\n"
            f"            {pos_f} = {len_f};\n"
            f"            return false;\n"
            f"         }}\n"
            f"         {pos_f} = _np;\n"
            f"         return true;\n"
            f"      }}"
        ),
        text,
        count=1,
    )
    field_re = re.compile(
        r'      public function (method_\d+)\(param1:Int, param2:Int\):String\n'
        r'      \{\n'
        r'.*?'
        r'         var _loc3_:Int = port\.runtime\.As3\.toInt\(param2 - param1 - 1\);\n'
        r'.*?'
        r'         return port\.runtime\.As3\.stringSubstr\(mData, param1,_loc3_\);\n'
        r'      \}',
        re.S,
    )
    text, n_field = field_re.subn(
        lambda m: (
            f"      public function {m.group(1)}(param1:Int, param2:Int):String\n"
            f"      {{\n"
            f"         return port.runtime.FastCsvScanner.readField(mData, param1, param2);\n"
            f"      }}"
        ),
        text,
        count=1,
    )
    if n_scan == 1 and n_field == 1:
        text = text.replace("         var _loc1_:Dynamic;\n         while(" + pos_f, "         var _loc1_:Int;\n         while(" + pos_f, 1)
    return text


def patch_anm_spill(rel: str, text: str) -> str:
    """Spill uncompressed .anm ByteArray banks into SwfSpill after AnimDef indexing and restore on demand."""
    if '= "anims";' in text and "AnimDef." in text and "param2:ByteArray" in text:
        text = re.sub(
            r'(_loc4_\.(?:var_\d+)\s*=\s*param2;\n         \}\n)',
            r'\1         port.runtime.AnmSpill.spill(param2);\n',
            text,
            count=1,
        )
    elif rel == "AnimMove.hx" and "GetAnimFrame(" in text:
        text = re.sub(
            r'(_loc3_\s*=\s*)(var_\d+\.var_\d+)(;\n               _loc3_\.position\s*=\s*var_\d+;)',
            r'\1port.runtime.AnmSpill.read(\2)\3',
            text,
            count=1,
        )
    return text


def patch_sound_unload_delay(rel: str, text: str) -> str:
    """Delay match-end bulk UnloadBank by 100ms via Brawlhalla's DelayedSoundEvent queue so scoreboard/menu music
    PostEvent reaches the audio helper immediately instead of blocking behind 9 UnloadBank calls."""
    if rel != "SoundManager.hx":
        return text
    return re.sub(
        r'(SoundManager\.UnloadBank\(port\.runtime\.As3\.stringParam\(port\.runtime\.As3\.index\(SoundManager\.var_\d+, _loc\d+_\)\))\);',
        r'\1, 100);',
        text,
        count=1,
    )


def patch_match_precacher_batch(text: str) -> str:
    """Reduce MatchPrecacher's inner per-step frame batch from 20 to 2 so its 24ms frame budget works."""
    if "MatchPrecacher is now at the end of the item list of " not in text:
        return text
    return re.sub(
        r'(         var _loc1_:Int = )20;(\n         var _loc2_:Int = 0;\n'
        r'         var _loc3_:Int = _loc1_;\n'
        r'         while\(_loc2_ < _loc3_\))',
        r'\g<1>2;\2',
        text,
        count=1,
    )
