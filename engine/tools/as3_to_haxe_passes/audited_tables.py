from __future__ import annotations

from . import state


AUDITED_PSEUDO_TYPED_VECTOR_LOCALS = {
    ("class_637", "method_6511", "_loc3_", "Vector.<String>"),
}

AUDITED_PSEUDO_TYPED_REFERENCE_LOCALS: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {
    ("CompanionType", "method_8827"): (("_loc6_", "Xml"),),
    ("LevelType", "method_8827"): (("_loc3_", "Xml"),),
    ("ScoringType", "method_8827"): (("_loc6_", "Xml"),),
    ("StoreEventType", "method_8827"): (("_loc6_", "Xml"),),
    ("class_116", "method_8827"): (("_loc3_", "Xml"),),
    ("class_118", "method_8827"): (("_loc6_", "Xml"),),
    ("class_119", "method_8827"): (("_loc6_", "Xml"),),
    ("class_12", "method_8827"): (("_loc3_", "Xml"),),
    ("class_120", "method_7242"): (("_loc3_", "class_95"),),
    ("class_266", "method_684"): (("_loc8_", "GfxType"),),
    ("CTFState", "method_4418"): (("_loc2_", "class_123"),),
    ("CTFState", "method_8808"): (("_loc2_", "class_123"), ("_loc3_", "class_123"),),
    ("EntitlementType", "method_7995"): (("_loc2_", "class_574"), ("_loc7_", "HeroType"), ("_loc10_", "class_725"),),
    ("GameCore", "method_390"): (("_loc10_", "class_5"),),
    ("GameCore", "method_5765"): (("_loc4_", "ByteArray"),),
    ("GameCore", "method_6021"): (("_loc3_", "class_87"), ("_loc4_", "class_314"),),
    ("GameCore", "method_7922"): (("_loc12_", "class_634"),),
    ("LinkUpdater", "method_2602"): (("_loc13_", "class_123"), ("_loc14_", "class_295"),),
    ("LinkUpdater", "method_289"): (("_loc12_", "class_123"), ("_loc13_", "class_368"),),
    ("LinkUpdater", "method_2976"): (("_loc13_", "class_123"), ("_loc14_", "class_295"),),
    ("LinkUpdater", "method_4130"): (("_loc15_", "class_107"),),
    ("LinkUpdater", "method_4221"): (("_loc6_", "class_189"), ("_loc7_", "class_189"),),
    ("LinkUpdater", "method_4479"): (("_loc7_", "HeroType"),),
    ("LinkUpdater", "method_6328"): (("_loc13_", "class_123"), ("_loc14_", "class_295"),),
    ("ScreenBase", "method_1280"): (("_loc13_", "class_669"),),
    ("ScreenBase", "method_1792"): (("_loc5_", "class_87"), ("_loc7_", "class_314"), ("_loc8_", "class_230"),),
    ("ScreenBase", "method_900"): (("_loc2_", "PaperDoll"),),
    ("ScreenMatchPreviewRanked1v1", "method_3237"): (("_loc8_", "class_564"),),
    ("ScreenPopUpLegal", "method_3913"): (("_loc5_", "TextFormat"),),
    ("StoreType", "method_6727"): (("_loc6_", "class_95"),),
    ("class_104", "method_2344"): (("_loc15_", "CostumeType"), ("_loc16_", "class_76"),),
    ("class_104", "method_3772"): (("_loc8_", "CostumeType"),),
    ("class_104", "method_5629"): (("_loc11_", "CostumeType"), ("_loc12_", "HeroType"), ("_loc18_", "CostumeType"),),
    ("class_104", "method_7007"): (("_loc11_", "HeroType"),),
    ("class_114", "method_7698"): (("_loc12_", "class_650"), ("_loc14_", "class_574"), ("_loc15_", "class_629"),),
    ("class_123", "method_736"): (("_loc5_", "PowerType"),),
    ("class_169", "method_6047"): (("_loc8_", "class_725"),),
    ("class_182", "method_677"): (("_loc8_", "class_182"),),
    ("class_235", "method_4275"): (("_loc7_", "PowerType"),),
    ("class_25", "method_6308"): (("_loc1_", "class_629"),),
    ("class_266", "method_8605"): (("_loc7_", "class_650"),),
    ("class_268", "method_1321"): (("_loc5_", "class_16"),),
    ("class_278", "method_8450"): (("_loc10_", "class_123"), ("_loc11_", "class_123"),),
    ("class_295", "method_5584"): (("_loc7_", "class_224"),),
    ("class_304", "method_4446"): (("_loc2_", "GfxType"), ("_loc5_", "GfxType"),),
    ("class_310", "method_3817"): (("_loc4_", "class_87"),),
    ("class_313", "method_4603"): (("_loc4_", "class_123"),),
    ("class_317", "method_49"): (("_loc5_", "class_37"),),
    ("class_320", "method_3543"): (("_loc3_", "class_294"),),
    ("class_328", "method_6308"): (("_loc1_", "class_629"),),
    ("class_344", "method_8301"): (("_loc6_", "class_123"),),
    ("class_345", "method_2896"): (("_loc5_", "Hazard"), ("_loc6_", "LevelSound"), ("_loc7_", "class_246"),),
    ("class_349", "method_4185"): (("_loc9_", "class_123"),),
    ("class_349", "method_448"): (("_loc5_", "class_123"), ("_loc6_", "class_123"), ("_loc9_", "Volume"),),
    ("class_363", "method_865"): (("_loc7_", "Point"),),
    ("class_367", "method_685"): (("_loc6_", "Matrix"), ("_loc7_", "ColorTransform"),),
    ("class_382", "method_7607"): (("_loc7_", "CostumeType"), ("_loc9_", "class_302"),),
    ("class_39", "method_7901"): (("_loc17_", "PowerType"),),
    ("class_402", "method_4508"): (("_loc4_", "class_403"),),
    ("class_404", "UpdateHighlighter"): (("_loc1_", "DisplayObject"),),
    ("class_405", "method_2827"): (("_loc9_", "StoreType"),),
    ("class_409", "UpdateHighlighter"): (("_loc1_", "MovieClip"),),
    ("class_40", "method_1360"): (("_loc5_", "PowerType"), ("_loc6_", "PowerType"),),
    ("class_40", "method_7574"): (("_loc10_", "SpawnBot"),),
    ("class_410", "OnDestroyScreen"): (("_loc3_", "class_668"),),
    ("class_410", "method_224"): (("_loc2_", "class_314"),),
    ("class_410", "method_6178"): (("_loc2_", "class_314"), ("_loc3_", "class_87"),),
    ("class_410", "method_7585"): (("_loc5_", "class_314"),),
    ("class_411", "OnDestroyScreen"): (("_loc3_", "class_668"),),
    ("class_444", "method_4050"): (("_loc4_", "class_445"),),
    ("class_448", "method_102"): (("_loc12_", "HeroType"), ("_loc13_", "CostumeType"),),
    ("class_451", "method_1178"): (("_loc3_", "class_190"), ("_loc4_", "class_190"),),
    ("class_454", "method_2060"): (("_loc4_", "ItemType"),),
    ("class_462", "method_501"): (("_loc3_", "StoreType"), ("_loc8_", "EntitlementType"),),
    ("class_480", "method_8839"): (("_loc4_", "EntitlementType"),),
    ("class_51", "method_3645"): (("_loc13_", "SpawnBot"),),
    ("class_525", "method_6844"): (("_loc6_", "class_368"),),
    ("class_526", "method_2913"): (("_loc5_", "CostumeType"),),
    ("class_526", "method_5381"): (("_loc36_", "CostumeType"),),
    ("class_526", "method_7275"): (("_loc4_", "class_107"),),
    ("class_528", "method_6520"): (("_loc4_", "class_567"),),
    ("class_535", "OnRefreshScreen"): (("_loc8_", "class_536"),),
    ("class_535", "method_4508"): (("_loc4_", "class_536"),),
    ("class_538", "method_1159"): (("_loc3_", "StoreType"),),
    ("class_544", "OnRefreshScreen"): (("_loc5_", "class_109"), ("_loc9_", "HeroType"), ("_loc10_", "CostumeType"), ("_loc13_", "class_76"),),
    ("class_545", "method_819"): (("_loc5_", "class_676"),),
    ("class_590", "method_4018"): (("_loc10_", "CompanionType"), ("_loc13_", "class_120"), ("_loc14_", "class_650"), ("_loc20_", "class_574"), ("_loc21_", "class_629"),),
    ("class_590", "method_8056"): (("_loc10_", "class_574"),),
    ("class_594", "method_4013"): (("_loc6_", "class_316"),),
    ("class_595", "method_1899"): (("_loc5_", "class_120"),),
    ("class_598", "OnRefreshScreen"): (("_loc6_", "class_62"),),
    ("class_5", "method_5925"): (("_loc5_", "GfxType"),),
    ("class_5", "method_6391"): (("_loc2_", "PowerType"),),
    ("class_601", "method_2650"): (("_loc10_", "MovieClip"), ("_loc12_", "CostumeType"),),
    ("class_618", "method_2267"): (("_loc13_", "class_629"),),
    ("class_618", "method_3062"): (("_loc2_", "class_629"),),
    ("class_618", "method_3373"): (("_loc11_", "class_650"),),
    ("class_618", "method_5002"): (("_loc6_", "class_120"),),
    ("class_618", "method_5301"): (("_loc11_", "class_559"),),
    ("class_618", "method_5566"): (("_loc12_", "class_302"),),
    ("class_618", "method_7628"): (("_loc11_", "class_120"),),
    ("class_618", "method_778"): (("_loc11_", "class_297"),),
    ("class_618", "method_8980"): (("_loc7_", "class_629"),),
    ("class_622", "UpdateHighlighter"): (("_loc2_", "MovieClip"),),
    ("class_626", "ShowAndHideAsymBones3D"): (("_loc26_", "class_36"),),
    ("class_627", "method_5518"): (("_loc5_", "Sprite"),),
    ("class_628", "method_7010"): (("_loc20_", "Point"), ("_loc21_", "Point"),),
    ("class_660", "method_7317"): (("_loc5_", "class_424"),),
    ("class_660", "method_8081"): (("_loc5_", "class_424"),),
    ("class_666", "method_2811"): (("_loc6_", "class_725"),),
    ("class_666", "method_408"): (("_loc2_", "class_725"),),
    ("class_670", "method_4011"): (("_loc2_", "DragEvent"),),
    ("class_670", "method_6938"): (("_loc3_", "DragEvent"),),
    ("class_672", "UpdateHighlighter"): (("_loc2_", "MovieClip"),),
    ("class_687", "method_1024"): (("_loc3_", "class_95"), ("_loc6_", "class_92"),),
    ("class_707", "method_2565"): (("_loc2_", "MovieClip"),),
    ("class_719", "method_1730"): (("_loc5_", "class_302"),),
    ("class_719", "method_6840"): (("_loc2_", "StoreType"), ("_loc3_", "EntitlementType"),),
    ("class_719", "method_7099"): (("_loc5_", "class_57"),),
    ("class_719", "method_7353"): (("_loc4_", "class_192"),),
    ("class_719", "method_8017"): (("_loc4_", "StoreType"), ("_loc5_", "class_56"),),
    ("class_719", "method_851"): (("_loc4_", "class_57"),),
    ("class_726", "method_4771"): (("_loc6_", "class_123"),),
    ("class_726", "method_6268"): (("_loc3_", "class_123"),),
    ("class_726", "method_6277"): (("_loc5_", "class_123"),),
    ("class_73", "method_7818"): (("_loc6_", "class_72"),),
    ("class_76", "method_6314"): (("_loc9_", "class_76"),),
    ("class_81", "method_2253"): (("_loc10_", "class_629"), ("_loc12_", "class_629"),),
    ("class_81", "method_5849"): (("_loc4_", "ItemType"),),
    ("class_83", "method_6208"): (("_loc2_", "SpawnBot"),),
    ("class_85", "method_4191"): (("_loc3_", "class_95"),),
    ("class_121", "method_7242"): (("_loc6_", "class_95"),),
    ("class_163", "method_8827"): (("_loc3_", "Xml"),),
    ("class_16", "method_7242"): (("_loc3_", "class_95"),),
    ("class_181", "method_8827"): (("_loc3_", "Xml"),),
    ("class_182", "method_8827"): (("_loc3_", "Xml"),),
    ("class_186", "method_8827"): (("_loc6_", "Xml"),),
    ("class_210", "method_7242"): (("_loc6_", "class_95"),),
    ("class_245", "method_1926"): (("_loc8_", "Volume"),),
    ("class_245", "method_4562"): (("_loc7_", "Volume"),),
    ("class_228", "method_8827"): (("_loc6_", "Xml"),),
    ("class_234", "method_8827"): (("_loc3_", "Xml"),),
    ("class_243", "method_8827"): (("_loc6_", "Xml"),),
    ("class_248", "method_8827"): (("_loc6_", "Xml"),),
    ("class_27", "method_8827"): (("_loc6_", "Xml"),),
    ("class_279", "method_7242"): (("_loc3_", "class_95"),),
    ("class_306", "method_8827"): (("_loc6_", "Xml"),),
    ("class_356", "method_8827"): (("_loc3_", "Xml"),),
    ("class_38", "method_8827"): (("_loc3_", "Xml"),),
    ("class_564", "method_8827"): (("_loc3_", "Xml"),),
    ("class_567", "method_8827"): (("_loc3_", "Xml"),),
    ("class_568", "method_8827"): (("_loc6_", "Xml"),),
    ("class_574", "method_8827"): (("_loc6_", "Xml"),),
    ("class_581", "method_7242"): (("_loc6_", "class_95"),),
    ("class_585", "method_8827"): (("_loc3_", "Xml"),),
    ("class_629", "method_8827"): (("_loc6_", "Xml"),),
    ("class_639", "method_8827"): (("_loc6_", "Xml"),),
    ("class_640", "method_8827"): (("_loc3_", "Xml"),),
    ("class_650", "method_8827"): (("_loc6_", "Xml"),),
    ("class_717", "method_8827"): (("_loc3_", "Xml"),),
    ("ItemType", "method_7242"): (("_loc6_", "class_95"),),
    ("class_193", "method_47"): (("_loc4_", "Array"),),
    ("class_193", "method_2567"): (("_loc4_", "Array"),),
    ("PowerType", "method_5429"): (("_loc1_", "PowerType"), ("_loc2_", "PowerType")),
    ("class_182", "method_1998"): (("_loc5_", "Vector.<class_182>"),),
    ("class_511", "method_6981"): (("_loc6_", "Point"),),
    ("class_321", "method_237"): (("_loc4_", "class_301"),),
    ("class_310", "method_8008"): (("_loc2_", "class_309"),),
    ("class_104", "method_6585"): (("_loc6_", "class_333"),),
    ("class_683", "Tick"): (("_loc9_", "class_224"),),
    ("ItemType", "method_7970"): (("_loc4_", "CustomArt"),),
    ("class_116", "method_3340"): (("_loc5_", "class_116"),),
    ("class_123", "method_5297"): (("_loc1_", "class_116"),),
    ("class_123", "method_4398"): (("_loc3_", "RollbackEvent"),),
    ("LinkUpdater", "method_2780"): (("_loc2_", "class_365"),),
    ("class_112", "method_5916"): (("_loc6_", "class_223"),),
    ("class_112", "method_2454"): (("_loc6_", "class_223"),),
    ("class_579", "method_1024"): (
        ("_loc3_", "class_95"),
        ("_loc6_", "SpriteData"),
        ("_loc8_", "class_92"),
    ),
    ("class_193", "method_7204"): (
        ("_loc5_", "class_136"),
        ("_loc7_", "Array"),
    ),
    ("class_618", "method_7115"): (("_loc11_", "class_574"),),
    ("class_719", "method_5901"): (("_loc7_", "class_107"),),
    ("class_719", "method_7286"): (("_loc9_", "Vector.<class_107>"),),
    ("VolleyBattleState", "method_7677"): (("_loc2_", "Volume"),),
    ("VolleyBattleState", "method_8433"): (("_loc2_", "Volume"),),
    ("CTFState", "method_1945"): (("_loc2_", "Volume"),),
    ("CTFState", "method_3593"): (("_loc2_", "Volume"),),
    ("class_313", "method_1612"): (("_loc5_", "Volume"),),
    ("class_313", "method_335"): (("_loc4_", "Volume"),),
    ("class_313", "method_3593"): (("_loc5_", "Volume"),),
    ("class_157", "method_4457"): (("_loc9_", "class_245"),),
    ("SubScreenEventTimedEvent", "GetAvailableFocuses"): (("_loc5_", "class_596"),),
    ("class_325", "method_7088"): (
        ("_loc7_", "class_148"),
        ("_loc8_", "class_123"),
    ),
    ("class_344", "method_6903"): (("_loc7_", "Volume"),),
    ("class_146", "method_6509"): (("_loc5_", "class_123"),),
    ("class_344", "method_5727"): (("_loc5_", "class_123"),),
    ("class_394", "Tick"): (("_loc5_", "class_395"),),
    ("class_457", "method_5937"): (("_loc4_", "String"),),
    ("class_418", "method_2099"): (("_loc2_", "String"),),
    ("class_604", "method_5669"): (("_loc4_", "String"),),
    ("class_200", "method_5325"): (("_loc3_", "class_142"),),
    ("class_200", "method_5327"): (("_loc3_", "class_142"),),
    ("class_200", "OnRefreshScreen"): (("_loc3_", "class_142"),),
    ("class_479", "OnTickScreen"): (("_loc9_", "class_480"),),
    ("class_479", "OnClearScreen"): (("_loc5_", "class_480"),),
    ("class_479", "method_4748"): (("_loc2_", "class_480"),),
    ("class_479", "method_4927"): (("_loc2_", "class_480"),),
    ("UdpConnection", "method_4048"): (("_loc5_", "NetPacket"),),
    ("UdpConnection", "method_5534"): (("_loc5_", "NetPacket"),),
    ("UdpConnection", "method_4146"): (("_loc4_", "NetPacket"),),
    ("UdpConnection", "method_514"): (("_loc6_", "NetPacket"),),
    ("class_622", "OnDestroyScreen"): (("_loc3_", "class_138"),),
    ("class_250", "method_1442"): (
        ("_loc13_", "Vector.<class_280>"),
        ("_loc15_", "Xml"),
    ),
    ("class_281", "method_4374"): (("_loc10_", "NavNode"),),
    ("class_579", "GetSwappedBone2D"): (("_loc6_", "Bitmap"),),
    ("class_579", "method_4088"): (
        ("_loc3_", "Bitmap"),
        ("_loc4_", "Bitmap"),
        ("_loc8_", "Vector.<Bitmap>"),
    ),
    ("class_579", "method_5587"): (("_loc4_", "Vector.<Bitmap>"),),
    ("class_579", "method_4716"): (
        ("_loc9_", "CustomArt"),
        ("_loc10_", "String"),
        ("_loc11_", "SpriteData"),
    ),
    ("class_579", "method_2002"): (("_loc5_", "String"),),
    ("class_579", "Reset"): (
        ("_loc3_", "String"),
        ("_loc5_", "SpriteData"),
    ),
    ("UiClip", "method_1864"): (
        ("_loc2_", "String"),
        ("_loc3_", "FrameLabel"),
    ),
    ("UiClip", "method_3716"): (("_loc2_", "DisplayObject"),),
    ("ControllerMappingType", "method_6672"): (
        ("_loc8_", "Array"),
        ("_loc9_", "Array"),
    ),
    ("ControllerMappingType", "method_8682"): (
        ("_loc8_", "Array"),
        ("_loc9_", "Array"),
    ),
    ("ControllerMappingType", "method_5498"): (("_loc5_", "Array"),),
    ("ScreenLevelSelect", "method_3752"): (("_loc4_", "Vector.<class_107>"),),
    ("class_243", "method_4478"): (("_loc5_", "Vector.<class_243>"),),
    ("class_493", "method_7984"): (("_loc7_", "class_107"),),
    ("class_493", "method_1197"): (("_loc2_", "class_107"),),
    ("class_73", "method_5030"): (("_loc4_", "Vector.<class_72>"),),
    ("class_73", "method_6884"): (("_loc4_", "Vector.<class_72>"),),
    ("class_554", "method_8432"): (("_loc3_", "ScreenBase"),),
    ("class_45", "Destroy"): (("_loc2_", "class_46"),),
    ("StoreType", "method_620"): (("_loc3_", "HeroType"),),
    ("class_444", "method_4864"): (("_loc5_", "Vector.<uint>"),),
    ("class_501", "method_6381"): (("_loc1_", "MovieClip"),),
    ("class_510", "method_6381"): (("_loc1_", "MovieClip"),),
    ("class_538", "method_543"): (("_loc1_", "StoreType"),),
    ("class_222", "method_1994"): (("_loc2_", "class_217"),),
    ("class_112", "method_3249"): (("_loc6_", "class_223"),),
    ("class_355", "method_5605"): (("_loc6_", "class_123"),),
    ("class_339", "method_7207"): (("_loc2_", "class_123"),),
    ("class_278", "method_3682"): (("_loc5_", "class_123"),),
    ("class_719", "method_8460"): (("_loc4_", "class_56"),),
    ("class_458", "method_3828"): (("_loc5_", "GlowFilter"),),
    ("class_666", "method_490"): (("_loc3_", "class_526"),),
    ("class_698", "method_1813"): (("_loc3_", "class_525"),),
    ("class_719", "method_2876"): (("_loc2_", "NetPacket"),),
    ("class_415", "method_8430"): (
        ("_loc4_", "MovieClip"),
        ("_loc7_", "String"),
    ),
    ("class_317", "method_4029"): (
        ("_loc2_", "class_172"),
        ("_loc4_", "class_84"),
        ("_loc5_", "class_84"),
    ),
    ("class_375", "HandleInput"): (("_loc3_", "class_376"),),
    ("class_601", "Reset"): (("_loc4_", "MovieClip"),),
    ("GameCore", "method_6207"): (("_loc2_", "class_298"),),
    ("class_44", "method_7010"): (("_loc15_", "class_123"),),
    ("class_199", "method_619"): (("_loc4_", "DisplayObject"),),
    ("class_200", "UpdateHighlighter"): (("_loc1_", "DisplayObject"),),
    ("class_201", "UpdateHighlighter"): (("_loc1_", "DisplayObject"),),
    ("class_687", "method_4088"): (("_loc4_", "Bitmap"),),
    ("class_50", "method_2212"): (("_loc3_", "FrameLabel"),),
    ("class_64", "method_4152"): (("_loc7_", "class_66"),),
    ("LinkUpdater", "method_2593"): (("_loc18_", "class_293"),),
    ("StoreType", "method_7558"): (("_loc3_", "class_588"),),
    ("StoreType", "method_2100"): (
        ("_loc22_", "CostumeType"),
        ("_loc23_", "HeroType"),
        ("_loc27_", "Vector.<uint>"),
    ),
    ("WorldHotkey", "Destroy"): (("_loc4_", "MovieClip"),),
    ("SubScreenEventTimedEvent", "GetDefaultFocus"): (("_loc4_", "class_596"),),
    ("class_281", "method_8787"): (("_loc3_", "NavNode"),),
    ("ScreenBase", "method_8649"): (("_loc3_", "ScreenBase"),),
    ("class_245", "method_2305"): (("_loc3_", "class_246"),),
    ("class_358", "method_8869"): (("_loc3_", "class_19"),),
    ("ClientManager", "method_1939"): (("_loc3_", "class_639"),),
    ("LinkUpdater", "method_5121"): (("_loc3_", "class_576"),),
    ("class_330", "method_8856"): (("_loc8_", "class_21"),),
    ("PaperDoll", "method_7915"): (("_loc5_", "GfxType"),),
    ("class_697", "method_2222"): (("_loc3_", "MovieClip"),),
    ("class_388", "method_8145"): (("_loc3_", "MovieClip"),),
    ("class_423", "method_8162"): (("_loc3_", "SubScreenStaticEvent"),),
    ("class_345", "method_9057"): (("_loc4_", "Hazard"),),
    ("class_406", "method_2623"): (("_loc3_", "String"),),
    ("class_634", "method_2944"): (
        ("_loc1_", "DisplayObject"),
        ("_loc2_", "Bitmap"),
    ),
    ("class_259", "method_5156"): (
        ("_loc3_", "MovieClip"),
        ("_loc4_", "MovieClip"),
        ("_loc5_", "MovieClip"),
    ),
    ("class_74", "method_5356"): (("_loc9_", "DisplayObject"),),
    ("CostumeType", "method_7242"): (
        ("_loc3_", "Vector.<CostumeType>"),
        ("_loc4_", "CostumeType"),
        ("_loc6_", "class_95"),
        ("_loc9_", "CostumeType"),
        ("_loc10_", "CostumeType"),
    ),
}

MINED_PSEUDO_TYPED_SKIPS: set[tuple[str, str, str]] = {
    ("GameCore", "method_7719", "_loc13_"),
    ("GameCore", "method_7719", "_loc14_"),
    ("class_180", "method_7635", "_loc7_"),
    ("class_638", "method_8827", "_loc5_"),
    ("class_725", "method_8668", "_loc19_"),
    ("class_725", "method_8668", "_loc21_"),
    ("CostumeType", "method_5047", "_loc19_"),
    ("CostumeType", "method_5047", "_loc21_"),
    ("class_104", "method_4034", "_loc9_"),
    ("class_529", "OnInitDisplay", "_loc4_"),
    ("class_529", "OnInitDisplay", "_loc5_"),
    ("class_512", "method_4679", "_loc14_"),
    ("class_512", "method_4679", "_loc15_"),
    ("class_389", "method_8799", "_loc8_"),
    ("class_74", "method_8965", "_loc15_"),
    ("class_668", "class_668", "_loc8_"),
}

AUDITED_RELATIONAL_BRANCH_REWRITES: dict[
    tuple[str, str], tuple[tuple[str, str, int], ...]
] = {
    ("class_235", "method_7552"): ((
        "if(var_4583[_loc2_] <= param1)",
        "if(!(var_4583[_loc2_] > param1))",
        1,
    ),),
    ("class_189", "method_5563"): ((
        "if(param1 < class_189.var_2469[_loc4_])",
        "if(!(param1 >= class_189.var_2469[_loc4_]))",
        1,
    ),),
    ("class_81", "method_3163"): ((
        "if(_loc3_.method_6881(var_13518,_loc4_.var_14247.var_3888) <= 12100)",
        "if(!(_loc3_.method_6881(var_13518,_loc4_.var_14247.var_3888) > 12100))",
        1,
    ),),
    ("class_5", "method_4521"): ((
        "if(_loc6_.method_6881(var_13518) <= 22500)",
        "if(!(_loc6_.method_6881(var_13518) > 22500))",
        1,
    ),),
    ("class_651", "method_7010"): ((
        "if(_loc4_.var_10228.method_113(_loc4_.var_13590) <= 50 + var_790.var_11702.var_14639)",
        "if(!(_loc4_.var_10228.method_113(_loc4_.var_13590) > 50 + var_790.var_11702.var_14639))",
        1,
    ),),
    ("MovingPlatform", "method_641"): ((
        "if(_loc8_ >= param1.var_1211)",
        "if(!(_loc8_ < param1.var_1211))",
        1,
    ),),
    ("class_41", "method_7010"): ((
        "if(_loc13_.var_10228.method_113(_loc13_.var_13590) <= var_790.var_11702.var_14639 + 300)",
        "if(!(_loc13_.var_10228.method_113(_loc13_.var_13590) > var_790.var_11702.var_14639 + 300))",
        1,
    ),),
    ("class_555", "method_8269"): ((
        "if(class_555.var_12013[param1] < 0)",
        "if(!(class_555.var_12013[param1] >= 0))",
        1,
    ),),
    ("Companion", "method_7770"): ((
        "if(_loc6_ <= Math.abs(_loc7_))",
        "if(!(_loc6_ > Math.abs(_loc7_)))",
        1,
    ),),
    ("class_71", "method_833"): ((
        "if(_loc8_.var_10228.method_113(_loc8_.var_4461) < 0)",
        "if(!(_loc8_.var_10228.method_113(_loc8_.var_4461) >= 0))",
        2,
    ),),
}

AUDITED_MATH_FLOOR_NUMBER_USES: dict[
    tuple[str, str], tuple[tuple[str, str], ...]
] = {
    ("class_50", "method_2015"): (
        (
            "var _loc10_:Float = param1 / 60 - Math.floor(param1 / 60);",
            "var _loc10_:Float = param1 / 60 - Math.ffloor(param1 / 60);",
        ),
    ),
    ("class_706", "method_6386"): (
        (
            "var _loc4_:Float = var_12422 + (var_8279.var_13462 + var_8279.var_5525) * "
            "Math.floor(_loc2_ / var_8279.var_9733);",
            "var _loc4_:Float = var_12422 + (var_8279.var_13462 + var_8279.var_5525) * "
            "Math.ffloor(_loc2_ / var_8279.var_9733);",
        ),
    ),
    ("class_706", "method_6799"): (
        (
            "var _loc5_:Float = var_12422 + (var_8279.var_13462 + var_8279.var_5525) * "
            "Math.floor(_loc3_ / var_8279.var_9733);",
            "var _loc5_:Float = var_12422 + (var_8279.var_13462 + var_8279.var_5525) * "
            "Math.ffloor(_loc3_ / var_8279.var_9733);",
        ),
    ),
    ("class_706", "method_5337"): (
        (
            "(var_8279.var_13462 + var_8279.var_5525) * "
            "Math.floor(_loc7_ / var_8279.var_9733)",
            "(var_8279.var_13462 + var_8279.var_5525) * "
            "Math.ffloor(_loc7_ / var_8279.var_9733)",
        ),
    ),
}

AUDITED_EXPRESSION_REWRITES: dict[
    tuple[str, str], tuple[tuple[str, str, int], ...]
] = {
    ("SoccerState", "method_7010"): (
        ("_loc14_ = _loc19_ <= _loc20_.var_10228.method_113(_loc20_.var_10836) + _loc12_;",
         "_loc14_ = !(_loc19_ > _loc20_.var_10228.method_113(_loc20_.var_10836) + _loc12_);", 1),
    ),
    ("VolleyBattleState", "method_7010"): (
        ("_loc14_ = _loc20_ <= _loc21_.var_10228.method_113(_loc21_.var_10836) + _loc12_;",
         "_loc14_ = !(_loc20_ > _loc21_.var_10228.method_113(_loc21_.var_10836) + _loc12_);", 1),
    ),
    ("VolleyballState", "method_7010"): (
        ("_loc13_ = _loc17_ <= _loc10_.var_10228.method_113(_loc10_.var_10836) + 160;",
         "_loc13_ = !(_loc17_ > _loc10_.var_10228.method_113(_loc10_.var_10836) + 160);", 1),
    ),
    ("class_454", "method_4451"): (
        (
            "method_610(var_3041.method_4935(Class_453.ColorType));",
            ("method_610((cast var_3041.method_4935("
             "Class_453.ColorType) : Class_674));"),
            1,
        ),
    ),
    ("class_454", "method_4503"): (
        (
            "method_610(var_3041.method_4935(Class_453.Bot));",
            ("method_610((cast var_3041.method_4935("
             "Class_453.Bot) : Class_674));"),
            1,
        ),
    ),
    ("class_454", "method_5497"): (
        (
            "method_610(var_3041.method_4935(Class_453.Taunt));",
            ("method_610((cast var_3041.method_4935("
             "Class_453.Taunt) : Class_674));"),
            1,
        ),
    ),
    ("class_454", "method_6018"): (
        (
            "method_610(var_3041.method_4935(Class_453.Legend));",
            ("method_610((cast var_3041.method_4935("
             "Class_453.Legend) : Class_674));"),
            1,
        ),
    ),
    ("class_434", "method_6746"): (
        (
            ("var_3041.method_4935(Class_431.Game_Variation)."
             "method_1352(_loc3_,_loc4_,true);"),
            ("(cast var_3041.method_4935(Class_431.Game_Variation) : Class_674)."
             "method_1352(_loc3_,_loc4_,true);"),
            1,
        ),
    ),
    ("class_434", "method_3453"): (
        (
            ("var_3041.method_4935(Class_431.Game_ScoringType)."
             "method_1352(_loc4_,_loc5_);"),
            ("(cast var_3041.method_4935(Class_431.Game_ScoringType) : Class_674)."
             "method_1352(_loc4_,_loc5_);"),
            1,
        ),
    ),
    ("class_666", "method_1576"): (
        (
            (f"PaperDoll.method_180(var_1313,{state.AS3_HELPER}.index("
             "Class_120.var_14403, param1),false);"),
            (f"PaperDoll.method_180(var_1313,(cast {state.AS3_HELPER}.index("
             "Class_120.var_14403, param1) : Class_120),false);"),
            1,
        ),
    ),
    ("class_554", "OnInitDisplay"): (
        (
            f"{state.AS3_HELPER}.index(var_4328, var_3450).Display();",
            (f"(cast {state.AS3_HELPER}.index(var_4328, var_3450) : "
             "ScreenBase).Display();"),
            1,
        ),
        (
            'Std.string("Header" + Class_49.method_5298(var_3450))',
            '"Header" + Class_49.method_5298(var_3450)',
            1,
        ),
    ),
    ("class_625", "OnRefreshScreen"): (
        (
            "Std.string(owner.var_10500)",
            f"{state.AS3_HELPER}.coerceUIntString(owner.var_10500)",
            1,
        ),
        (
            ("Std.string(Class_50.method_4979(port.runtime.As3.toInt("
             "port.runtime.As3.toUInt(owner.var_13846 - owner.var_5583)),"
             "false,10) + \" / \" + Class_50.method_4979("
             "port.runtime.As3.toInt(port.runtime.As3.toUInt("
             "owner.var_7677 - owner.var_5583)),false,10) + \" XP\")"),
            ("Class_50.method_4979(port.runtime.As3.toInt("
             "port.runtime.As3.toUInt(owner.var_13846 - owner.var_5583)),"
             "false,10) + \" / \" + Class_50.method_4979("
             "port.runtime.As3.toInt(port.runtime.As3.toUInt("
             "owner.var_7677 - owner.var_5583)),false,10) + \" XP\""),
            1,
        ),
    ),
    ("GameCore", "method_8678"): (
        (
            "Std.string(Context3DTextureFormat.BGRA_PACKED)",
            "(cast Context3DTextureFormat.BGRA_PACKED : String)",
            1,
        ),
    ),
    ("class_194", "method_4689"): (
        (
            f"if(({state.AS3_HELPER}.isType(param1, Class_123)))",
            "if(Std.isOfType(param1, Class_123))",
            1,
        ),
        (
            f"return {state.AS3_HELPER}.asType(param1, Class_123);",
            "return cast param1;",
            1,
        ),
    ),
    ("class_370", "method_6732"): (
        (
            f"return {state.AS3_HELPER}.stringSubstr(_loc3_, 0,_loc3_.length - 2);",
            "return _loc3_.substr(0,_loc3_.length - 2);",
            1,
        ),
    ),
    ("class_21", "method_4533"): (
        (
            f"{state.AS3_HELPER}.valueIndexOf(GameApp.var_7247, var_6800)",
            "GameApp.var_7247.indexOf(var_6800)",
            1,
        ),
    ),
    ("class_375", "method_4093"): (
        (
            (f"var_10593 = {state.AS3_HELPER}.logicalOr({state.AS3_HELPER}.logicalOr(var_12421 == 0, "
             "var_6921), Class_687.var_11971 == 0);"),
            ("var_10593 = var_12421 == 0 || var_6921 || "
             "Class_687.var_11971 == 0;"),
            1,
        ),
    ),
    ("ScreenManager", "method_2726"): (
        (
            ("ScreenManager.var_3184.var_3507 = "
             f"{state.AS3_HELPER}.logicalOr(ScreenManager.var_3184.var_3507, param1);"),
            ("ScreenManager.var_3184.var_3507 = "
             "ScreenManager.var_3184.var_3507 || param1;"),
            1,
        ),
    ),
    ("class_377", "method_3476"): (
        (
            'return " " + ("" + param1.var_5566);',
            'return " " + param1.var_5566;',
            1,
        ),
    ),
    ("class_415", "method_8430"): (
        (
            f"_loc4_ = {state.AS3_HELPER}.index(var_1366, _loc3_).var_219.parent;",
            (f"_loc4_ = cast({state.AS3_HELPER}.index(var_1366, "
             "_loc3_).var_219.parent);"),
            1,
        ),
        (
            f'{state.AS3_HELPER}.valueIndexOf(_loc7_, "a_Eyes")',
            '_loc7_.indexOf("a_Eyes")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.valueIndexOf(_loc7_, "a_Mouth")',
            '_loc7_.indexOf("a_Mouth")',
            1,
        ),
        (
            (f"{state.AS3_HELPER}.index(var_1366, _loc3_).var_12837."
             "var_6514.remove(_loc7_);"),
            (f"(cast {state.AS3_HELPER}.index(var_1366, _loc3_).var_12837."
             "var_6514 : StringMap<Dynamic>).remove(_loc7_);"),
            1,
        ),
    ),
    ("class_317", "method_4029"): (
        (
            (f"_loc2_.var_11420 = {state.AS3_HELPER}.numeric('-', "
             "_loc2_.var_11420, _loc5_.GetSize());"),
            "_loc2_.var_11420 -= _loc5_.GetSize();",
            1,
        ),
    ),
    ("class_458", "method_3828"): (
        (
            f"{state.AS3_HELPER}.isType(_loc4_, GlowFilter)",
            "Std.isOfType(_loc4_, GlowFilter)",
            1,
        ),
        (
            "_loc5_ = _loc4_;",
            "_loc5_ = cast(_loc4_);",
            1,
        ),
    ),
    ("class_666", "method_490"): (
        (
            f"{state.AS3_HELPER}.isType(var_6263, class_526)",
            "Std.isOfType(var_6263, class_526)",
            1,
        ),
    ),
    ("class_698", "method_1813"): (
        (
            f"{state.AS3_HELPER}.isType(var_6263, class_525)",
            "Std.isOfType(var_6263, class_525)",
            1,
        ),
    ),
    ("class_278", "method_3682"): (
        (
            f'{state.AS3_HELPER}.compare(param2, "!=", 0)',
            "param2 != 0",
            1,
        ),
    ),
    ("class_726", "method_5695"): (
        (
            f"{state.AS3_HELPER}.isType(param2, class_123)",
            "Std.isOfType(param2, class_123)",
            1,
        ),
    ),
    ("class_353", "method_46"): (
        (
            f"{state.AS3_HELPER}.isType(param3, class_123)",
            "Std.isOfType(param3, class_123)",
            1,
        ),
    ),
    ("class_155", "method_4030"): (
        (
            f"{state.AS3_HELPER}.isType(param1, class_123)",
            "Std.isOfType(param1, class_123)",
            1,
        ),
    ),
    ("class_697", "method_1305"): (
        (
            f"{state.AS3_HELPER}.isType(param2, class_526)",
            "Std.isOfType(param2, class_526)",
            1,
        ),
    ),
    ("class_457", "OnClearScreen"): (
        (
            f"{state.AS3_HELPER}.isType(var_12672, TextField)",
            "Std.isOfType(var_12672, TextField)",
            1,
        ),
    ),
    ("ArchiveFile", "method_6183"): (
        (
            f"{state.AS3_HELPER}.isType(_loc1_, Bitmap)",
            "Std.isOfType(_loc1_, Bitmap)",
            1,
        ),
    ),
    ("class_634", "method_2944"): (
        (
            f"{state.AS3_HELPER}.isType(_loc1_, Bitmap)",
            "Std.isOfType(_loc1_, Bitmap)",
            1,
        ),
    ),
    ("class_259", "method_5156"): (
        (
            f"{state.AS3_HELPER}.isType(param1, MovieClip)",
            "Std.isOfType(param1, MovieClip)",
            1,
        ),
    ),
    ("class_74", "method_5356"): (
        (
            f"{state.AS3_HELPER}.isType(_loc9_, Shape)",
            "Std.isOfType(_loc9_, Shape)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.isType(_loc9_, Sprite)",
            "Std.isOfType(_loc9_, Sprite)",
            1,
        ),
        (
            "Class_74.method_8965(_loc9_,param1,param2,param3,param4);",
            "Class_74.method_8965(cast _loc9_,param1,param2,param3,param4);",
            1,
        ),
        (
            "Class_74.method_5356(_loc9_,param2,param3,param4);",
            "Class_74.method_5356(cast _loc9_,param2,param3,param4);",
            1,
        ),
    ),
    ("class_112", "method_3249"): (
        (
            f"{state.AS3_HELPER}.isType(param1, ControllerEvent)",
            "Std.isOfType(param1, ControllerEvent)",
            1,
        ),
    ),
    ("class_417", "method_7408"): (
        (
            'method_1467(Std.string("Lose"),8)',
            'method_1467("Lose",8)',
            1,
        ),
        (
            ("var_3685.method_1467(Std.string(\"Notch\" + "
             "Class_49.method_5298(port.runtime.As3.toUInt(param1 - 1))))"),
            ("var_3685.method_1467(\"Notch\" + "
             "Class_49.method_5298(port.runtime.As3.toUInt(param1 - 1)))"),
            1,
        ),
    ),
    ("class_708", "method_1722"): (
        ("var_14255.method_1467(Std.string(param1))", "var_14255.method_1467(param1)", 1),
    ),
    ("class_455", "method_1728"): (
        ("var_5923.method_4016(Std.string(param1))", "var_5923.method_4016(param1)", 1),
    ),
    ("class_418", "method_3968"): (
        ("var_2112.method_4016(Std.string(param1))", "var_2112.method_4016(param1)", 1),
    ),
    ("class_690", "method_650"): (
        ("var_279.method_6032(Std.string(param1))", "var_279.method_6032(param1)", 1),
    ),
    ("class_329", "method_4765"): (
        ("Std.string(param1)", "param1", 1),
        ("Std.string(param2)", "param2", 1),
        ("Std.string(param3)", "param3", 1),
    ),
    ("class_706", "method_8028"): (
        ("Std.string(param1)", "param1", 1),
        ("Std.string(param2)", "param2", 1),
        ("Std.string(param3)", "param3", 1),
    ),
    ("class_329", "method_2746"): (
        ("Std.string(param1)", "param1", 2),
        ("Std.string(param2)", "param2", 2),
        ("Std.string(param3)", "param3", 2),
    ),
    ("class_329", "method_2238"): (
        ("Std.string(param1)", "param1", 1),
        ("Std.string(param2)", "param2", 1),
    ),
    ("class_527", "method_2827"): (
        ("Std.string(param1)", "param1", 2),
    ),
    ("class_690", "method_2565"): (
        ("var_6308.method_1467(Std.string(param1))", "var_6308.method_1467(param1)", 1),
    ),
    ("class_690", "method_3882"): (
        ("var_14490.method_4016(Std.string(param1))", "var_14490.method_4016(param1)", 1),
    ),
    ("class_664", "method_7868"): (
        ("Std.string(param1.mBaseWeapon1)", "param1.mBaseWeapon1", 1),
        ("Std.string(param1.mBaseWeapon2)", "param1.mBaseWeapon2", 1),
    ),
    ("class_199", "method_7694"): (
        ("Std.string(owner.var_12909.mName)", "owner.var_12909.mName", 1),
    ),
    ("class_460", "method_2827"): (
        ("Std.string(param1)", "param1", 1),
        ("Std.string(param4)", "param4", 1),
        ("Std.string(param5)", "param5", 1),
    ),
    ("class_329", "method_5372"): (
        ("Std.string(param2)", "param2", 2),
    ),
    ("class_533", "method_6366"): (
        ("var_2986.method_1467(Std.string(param1),8)", "var_2986.method_1467(param1,8)", 1),
    ),
    ("class_60", "method_3580"): (
        ("var_5408.method_6032(Std.string(param2))", "var_5408.method_6032(param2)", 1),
    ),
    ("class_700", "method_1703"): (
        ("var_3563.method_6032(Std.string(_loc2_))", "var_3563.method_6032(_loc2_)", 1),
    ),
    ("class_390", "UpdateHighlighter"): (
        ("Std.string(_loc3_.mType.var_9717)", "_loc3_.mType.var_9717", 1),
    ),
    ("class_385", "method_6386"): (
        ("_loc1_.method_1467(Std.string(method_7316()))", "_loc1_.method_1467(method_7316())", 1),
    ),
    ("class_674", "method_5114"): (
        ("var_3046.method_4016(Std.string(var_1544))", "var_3046.method_4016(var_1544)", 1),
    ),
    ("class_480", "method_7328"): (
        ("Std.string(var_4464.var_6638)", "var_4464.var_6638", 1),
    ),
    ("class_515", "method_5683"): (
        (
            "var_7965.method_4016(Std.string(var_3899.var_6925))",
            f"var_7965.method_4016({state.AS3_HELPER}.coerceUIntString(var_3899.var_6925))",
            1,
        ),
    ),
    ("SubScreenEventTimedEvent", "RefreshColorProgress"): (
        (
            'mColorSchemeCounter.method_4016(Std.string("" + _loc2_ + " / " + "45"))',
            'mColorSchemeCounter.method_4016("" + _loc2_ + " / " + "45")',
            1,
        ),
    ),
    ("class_329", "method_4067"): (
        ("var_541.method_1467(Std.string(var_3479),8)", "var_541.method_1467(var_3479,8)", 1),
    ),
    ("class_524", "method_8312"): (
        (
            'Class_714.method_8170(var_10540,Std.string("" + param1),Localization.var_12101)',
            'Class_714.method_8170(var_10540,"" + param1,Localization.var_12101)',
            1,
        ),
    ),
    ("class_439", "method_68"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc2_, param1," <font color=\\"#397FC7\\"><u><a href=\\"$1\\">$1</a></u></font> ")',
            '_loc2_.replace(param1," <font color=\\"#397FC7\\"><u><a href=\\"$1\\">$1</a></u></font> ")',
            1,
        ),
    ),
    ("class_482", "method_68"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc2_, param1," <font color=\\"#397FC7\\"><u><a href=\\"$1\\">$1</a></u></font> ")',
            '_loc2_.replace(param1," <font color=\\"#397FC7\\"><u><a href=\\"$1\\">$1</a></u></font> ")',
            1,
        ),
    ),
    ("ScreenPopUpLegal", "method_68"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc2_, param1," <u><a href=\\"$1\\">$1</a></u> ")',
            '_loc2_.replace(param1," <u><a href=\\"$1\\">$1</a></u> ")',
            1,
        ),
    ),
    ("class_593", "method_8983"): (
        (
            f"{state.AS3_HELPER}.stringReplace(class_593.var_15390, param1,param2)",
            "class_593.var_15390.replace(param1,param2)",
            1,
        ),
    ),
    ("class_457", "method_5958"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc7_, _loc4_,"")',
            '_loc7_.replace(_loc4_,"")',
            1,
        ),
    ),
    ("class_406", "method_5255"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc2_, param1,"$1")',
            '_loc2_.replace(param1,"$1")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.stringReplace(_loc2_, param1,"$1$1")',
            '_loc2_.replace(param1,"$1$1")',
            1,
        ),
    ),
    ("class_418", "method_2099"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc5_, _loc2_," ")',
            '_loc5_.replace(_loc2_," ")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.stringReplace(_loc6_, _loc2_,"")',
            '_loc6_.replace(_loc2_,"")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.valueIndexOf(_loc2_, " ")',
            '_loc2_.indexOf(" ")',
            1,
        ),
        (
            f"{state.AS3_HELPER}.stringSubstr(_loc2_, 1)",
            "_loc2_.substr(1)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.stringSubstr(_loc2_, 0,_loc2_.length - 1)",
            "_loc2_.substr(0,_loc2_.length - 1)",
            1,
        ),
    ),
    ("class_604", "method_5669"): (
        (
            f'{state.AS3_HELPER}.stringReplace(_loc7_, _loc4_," ")',
            '_loc7_.replace(_loc4_," ")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.stringReplace(_loc8_, _loc4_,"")',
            '_loc8_.replace(_loc4_,"")',
            1,
        ),
        (
            f'{state.AS3_HELPER}.valueIndexOf(_loc4_, " ")',
            '_loc4_.indexOf(" ")',
            1,
        ),
        (
            f"{state.AS3_HELPER}.stringSubstr(_loc4_, 1)",
            "_loc4_.substr(1)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.stringSubstr(_loc4_, 0,_loc4_.length - 1)",
            "_loc4_.substr(0,_loc4_.length - 1)",
            1,
        ),
    ),
    ("class_592", "method_2169"): (
        (
            f"{state.AS3_HELPER}.stringSubstr(param1, 0,_loc2_ - _loc3_)",
            "param1.substr(0,_loc2_ - _loc3_)",
            1,
        ),
    ),
    ("class_700", "method_5033"): (
        (
            'param2.method_4016(Std.string("" + param1))',
            'param2.method_4016("" + param1)',
            1,
        ),
    ),
    ("class_403", "method_2003"): (
        (
            "Class_714.method_8170(var_5918,Std.string(Class_50.method_4979(param2,false,10)),Localization.FONT_16_SLIMBOLD)",
            "Class_714.method_8170(var_5918,Class_50.method_4979(param2,false,10),Localization.FONT_16_SLIMBOLD)",
            1,
        ),
    ),
    ("SubScreenEventTimedEvent", "OnRefreshScreen"): (
        (
            "mOwnedTickets.method_4016(Std.string(Class_50.method_4979(owner.method_3669(),false,10)))",
            "mOwnedTickets.method_4016(Class_50.method_4979(owner.method_3669(),false,10))",
            1,
        ),
    ),
    ("ScreenBase", "method_1053"): (
        ("var_2459.method_1467(Std.string(param1))", "var_2459.method_1467(param1)", 1),
    ),
    ("PaperDoll", "method_1467"): (
        (
            "var_5070.method_1467(Std.string(param1),param2,param3,param4)",
            "var_5070.method_1467(param1,param2,param3,param4)",
            1,
        ),
    ),
    ("class_479", "method_968"): (
        (
            "param1.method_1467(Std.string(param2.var_12788),8)",
            "param1.method_1467(param2.var_12788,8)",
            1,
        ),
    ),
    ("class_663", "method_6445"): (
        (
            "var_5653.method_1467(Std.string(var_235))",
            f"var_5653.method_1467({state.AS3_HELPER}.coerceUIntString(var_235))",
            1,
        ),
    ),
    ("class_618", "method_2311"): (
        (
            "var_338.method_1467(Std.string(var_13270))",
            f"var_338.method_1467({state.AS3_HELPER}.coerceUIntString(var_13270))",
            1,
        ),
    ),
    ("class_672", "method_7982"): (
        ("var_10940.method_6032(Std.string(param1))", "var_10940.method_6032(param1)", 1),
    ),
    ("ScreenLevelSelect", "method_1941"): (
        ("_loc2_.method_1467(Std.string(_loc4_))", "_loc2_.method_1467(_loc4_)", 1),
    ),
    ("class_376", "method_8135"): (
        ("var_12712.method_6032(Std.string(param2))", "var_12712.method_6032(param2)", 1),
    ),
    ("class_416", "method_2827"): (
        (
            ('Class_714.method_9120(Class_51.method_2013(panelClip,"am_DialogText"),'
             'Std.string(param1))'),
            'Class_714.method_9120(Class_51.method_2013(panelClip,"am_DialogText"),param1)',
            1,
        ),
    ),
    ("class_440", "method_6837"): (
        ("var_10490.method_4016(Std.string(param2))", "var_10490.method_4016(param2)", 1),
    ),
    ("class_458", "method_8115"): (
        ("Class_714.method_9120(var_4747,Std.string(param1))", "Class_714.method_9120(var_4747,param1)", 1),
    ),
    ("class_532", "method_8120"): (
        ("Class_714.method_9120(var_7892,Std.string(param1))", "Class_714.method_9120(var_7892,param1)", 1),
    ),
    ("class_534", "method_4299"): (
        ("var_13426.method_1467(Std.string(_loc2_),true,true)", "var_13426.method_1467(_loc2_,true,true)", 1),
    ),
    ("class_552", "method_4052"): (
        ("_loc9_.method_1467(Std.string(param4))", "_loc9_.method_1467(param4)", 1),
    ),
    ("class_552", "method_430"): (
        ("_loc8_.method_1467(Std.string(param3))", "_loc8_.method_1467(param3)", 1),
    ),
    ("class_557", "method_1588"): (
        (
            ('Class_714.method_9120(Class_51.method_2013(var_9360.clip,"am_Header"),'
             'Std.string(param1))'),
            'Class_714.method_9120(Class_51.method_2013(var_9360.clip,"am_Header"),param1)',
            1,
        ),
    ),
    ("class_624", "method_4491"): (
        ("var_4961.method_1467(Std.string(param1))", "var_4961.method_1467(param1)", 1),
    ),
    ("class_624", "method_9064"): (
        ("var_541.method_1467(Std.string(_loc2_),8)", "var_541.method_1467(_loc2_,8)", 1),
    ),
    ("class_663", "method_6272"): (
        (f"param1.x = {state.AS3_HELPER}.numeric('-', param1.x, param1.width / 2)",
         "param1.x -= param1.width / 2", 1),
        (f"param1.y = {state.AS3_HELPER}.numeric('-', param1.y, param1.height / 2)",
         "param1.y -= param1.height / 2", 1),
    ),
    ("class_689", "method_2847"): (
        (f"_loc5_.x = {state.AS3_HELPER}.numeric('-', _loc5_.x, param2.width * _loc5_.scaleX * 0.5)",
         "_loc5_.x -= param2.width * _loc5_.scaleX * 0.5", 1),
        (f"_loc5_.y = {state.AS3_HELPER}.numeric('-', _loc5_.y, param2.height * _loc5_.scaleY * 0.5)",
         "_loc5_.y -= param2.height * _loc5_.scaleY * 0.5", 1),
    ),
    ("class_689", "method_7916"): (
        (f"_loc6_.x = {state.AS3_HELPER}.numeric('-', _loc6_.x, _loc6_.bitmapData.width * _loc6_.scaleX * 0.5)",
         "_loc6_.x -= _loc6_.bitmapData.width * _loc6_.scaleX * 0.5", 1),
        (f"_loc6_.y = {state.AS3_HELPER}.numeric('-', _loc6_.y, _loc6_.bitmapData.height * _loc6_.scaleY * 0.5)",
         "_loc6_.y -= _loc6_.bitmapData.height * _loc6_.scaleY * 0.5", 1),
    ),
    ("class_703", "method_1354"): (
        (f"var_1002 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', var_1002, _loc1_))",
         "var_1002 -= _loc1_", 1),
        (f"var_2492 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', var_2492, _loc1_))",
         "var_2492 -= _loc1_", 1),
    ),
    ("class_697", "method_4875"): (
        ("Class_714.method_9120(_loc5_,Std.string(param2))", "Class_714.method_9120(_loc5_,param2)", 1),
    ),
    ("class_714", "method_7662"): (
        (
            "Class_714.method_9120(param1,Std.string(param2),false,param5)",
            "Class_714.method_9120(param1,param2,false,param5)",
            1,
        ),
    ),
    ("class_714", "method_8993"): (
        (
            "Class_714.method_8170(param1,Std.string(param2),param3)",
            "Class_714.method_8170(param1,param2,param3)",
            1,
        ),
    ),
    ("class_139", "method_2160"): (
        (
            f"_loc2_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc2_, _loc3_.scaleX));",
            "_loc2_ *= _loc3_.scaleX;",
            1,
        ),
    ),
    ("class_139", "method_7294"): (
        (
            f"_loc2_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc2_, _loc3_.scaleY));",
            "_loc2_ *= _loc3_.scaleY;",
            1,
        ),
    ),
    ("class_171", "method_5535"): (
        (
            f"var_11420 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('-', var_11420, "
            f"{state.AS3_HELPER}.toInt(_loc2_.GetSize())));",
            f"var_11420 -= {state.AS3_HELPER}.toInt(_loc2_.GetSize());",
            1,
        ),
    ),
    ("class_171", "method_2704"): (
        (
            f"var_11420 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('-', var_11420, "
            f"{state.AS3_HELPER}.toInt(_loc4_.GetSize())));",
            f"var_11420 -= {state.AS3_HELPER}.toInt(_loc4_.GetSize());",
            1,
        ),
    ),
    ("class_731", "method_1789"): (
        (
            f"var _loc2_:String = {state.AS3_HELPER}.coerceString(method_1824(param1));",
            "var _loc2_:String = method_1824(param1);",
            1,
        ),
    ),
    ("class_96", "method_1789"): (
        (
            f"var _loc2_:String = {state.AS3_HELPER}.coerceString(method_1824(param1));",
            "var _loc2_:String = method_1824(param1);",
            1,
        ),
    ),
    ("class_457", "method_7324"): (
        (
            f"var _loc3_:String = {state.AS3_HELPER}.coerceString(Class_51.method_298());",
            "var _loc3_:String = Class_51.method_298();",
            1,
        ),
    ),
    ("ControllerMappingType", "method_7203"): (
        (
            f"{state.AS3_HELPER}.setIndex(var_2970.h, param2, param3);",
            f"{state.AS3_HELPER}.setIndex((cast var_2970 : IntMap<Dynamic>).h, param2, param3);",
            1,
        ),
        (
            f"{state.AS3_HELPER}.setIndex(var_8548.h, param2, param3);",
            f"{state.AS3_HELPER}.setIndex((cast var_8548 : IntMap<Dynamic>).h, param2, param3);",
            1,
        ),
    ),
    ("ControllerMappingType", "method_5841"): (
        (
            f"return {state.AS3_HELPER}.index(var_2970.h, param2);",
            (f"return (cast {state.AS3_HELPER}.index((cast var_2970 : "
             "IntMap<Dynamic>).h, param2) : Array<Dynamic>);"),
            1,
        ),
        (
            f"return {state.AS3_HELPER}.index(var_8548.h, param2);",
            (f"return (cast {state.AS3_HELPER}.index((cast var_8548 : "
             "IntMap<Dynamic>).h, param2) : Array<Dynamic>);"),
            1,
        ),
    ),
    ("ControllerMappingType", "method_6672"): (
        (
            f"_loc8_ = {state.AS3_HELPER}.index(param1.h, _loc7_);",
            (f"_loc8_ = (cast {state.AS3_HELPER}.index("
             "param1.h, _loc7_) : Array<Dynamic>);"),
            1,
        ),
    ),
    ("ControllerMappingType", "method_8682"): (
        (
            f"_loc8_ = {state.AS3_HELPER}.index(param1.var_8548.h, _loc7_);",
            (f"_loc8_ = (cast {state.AS3_HELPER}.index((cast param1.var_8548 : "
             "IntMap<Dynamic>).h, _loc7_) : Array<Dynamic>);"),
            1,
        ),
        (
            f"_loc9_ = {state.AS3_HELPER}.index(param2.var_8548.h, _loc7_);",
            (f"_loc9_ = (cast {state.AS3_HELPER}.index((cast param2.var_8548 : "
             "IntMap<Dynamic>).h, _loc7_) : Array<Dynamic>);"),
            1,
        ),
    ),
    ("ControllerMappingType", "method_4012"): (
        (
            f"if({state.AS3_HELPER}.index(_loc3_.h, _loc8_) != null)",
            f"if((cast {state.AS3_HELPER}.index(_loc3_.h, _loc8_) : Array<Dynamic>) != null)",
            1,
        ),
        (
            (f"_loc9_ = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             f"{state.AS3_HELPER}.index(_loc3_.h, _loc8_), param2));"),
            (f"_loc9_ = {state.AS3_HELPER}.toInt((cast {state.AS3_HELPER}.index("
             "_loc3_.h, _loc8_) : Array<Dynamic>).indexOf(param2));"),
            1,
        ),
        (
            (f"_loc9_ < {state.AS3_HELPER}.toInt({state.AS3_HELPER}.index("
             "_loc3_.h, _loc8_).length)"),
            (f"_loc9_ < {state.AS3_HELPER}.toInt((cast {state.AS3_HELPER}.index("
             "_loc3_.h, _loc8_) : Array<Dynamic>).length)"),
            1,
        ),
        (
            (f"{state.AS3_HELPER}.arraySplice({state.AS3_HELPER}.index("
             "_loc3_.h, _loc8_), _loc9_,1);"),
            (f"(cast {state.AS3_HELPER}.index(_loc3_.h, _loc8_) : "
             "Array<Dynamic>).splice(_loc9_,1);"),
            1,
        ),
    ),
    ("ControllerMappingType", "method_5498"): (
        (
            f"if({state.AS3_HELPER}.index(_loc4_.h, param2) == null)",
            f"if((cast {state.AS3_HELPER}.index(_loc4_.h, param2) : Array<Dynamic>) == null)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.index(_loc4_.h, param2).push(param3);",
            (f"(cast {state.AS3_HELPER}.index(_loc4_.h, param2) : "
             "Array<Dynamic>).push(param3);"),
            1,
        ),
    ),
    ("class_417", "method_4234"): (
        (
            f"var_1144 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_1144, "
            "owner.var_2172 * 1000 / 24 / 600));",
            "var_1144 += owner.var_2172 * 1000 / 24 / 600;",
            1,
        ),
    ),
    ("ItemSpawn", "method_3131"): (
        (
            f"_loc2_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', _loc2_, _loc3_));",
            "_loc2_ += _loc3_;",
            1,
        ),
        (
            (f"param1 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', param1, "
             "_loc2_ * Class_51.var_12355));"),
            "param1 -= _loc2_ * Class_51.var_12355;",
            1,
        ),
    ),
    ("SubScreenEventTimedEvent", "GetEventDailyMissionAtIndex"): (
        (
            (f"param1 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('+', param1, "
             f"{state.AS3_HELPER}.toUInt(mEventDailiesPageIndex * 4)));"),
            f"param1 += {state.AS3_HELPER}.toUInt(mEventDailiesPageIndex * 4);",
            1,
        ),
    ),
    ("StoreType", "method_2100"): (
        (
            (f"var_575 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_575, "
             "((_loc10_) ? 1 : 0) * Class_50.method_9093(10000,0,param6)));"),
            "var_575 += ((_loc10_) ? 1 : 0) * Class_50.method_9093(10000,0,param6);",
            1,
        ),
        (
            (f"var_575 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_575, "
             "_loc11_ * Class_50.method_9093(1000,0,param6)));"),
            "var_575 += _loc11_ * Class_50.method_9093(1000,0,param6);",
            1,
        ),
        (
            (f"var_575 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_575, "
             "((_loc12_) ? 1 : 0) * Class_50.method_9093(10000,100,param6)));"),
            "var_575 += ((_loc12_) ? 1 : 0) * Class_50.method_9093(10000,100,param6);",
            1,
        ),
        *tuple(
            (
                f"var_575 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_575, {rhs}));",
                f"var_575 += {rhs};",
                1,
            )
            for rhs in (
                "20 * var_12418",
                "(var_11307) ? 350 : 0",
                "(_loc13_) ? 0 : 0",
                "285 * _loc15_",
                "(_loc14_) ? 0 : 0",
                "280 * _loc17_",
                "285 * _loc16_",
                "(_loc18_) ? 0 : 0",
                "_loc7_",
            )
        ),
    ),
    ("class_577", "method_8895"): (
        (
            f"var_10616 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('+', var_10616, param1));",
            "var_10616 += param1;",
            1,
        ),
    ),
    ("GameCore", "method_3044"): (
        (
            f"var_7121 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('%', var_7121, 4));",
            "var_7121 %= 4;",
            1,
        ),
    ),
    ("GameCore", "method_1170"): (
        (
            f"_loc3_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', _loc3_, param2.y));",
            "_loc3_ -= param2.y;",
            1,
        ),
    ),
    ("GameCore", "method_1454"): (
        (
            f"_loc3_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', _loc3_, param2.x));",
            "_loc3_ -= param2.x;",
            1,
        ),
    ),
    ("class_609", "method_5303"): (
        (
            f"var_8917 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('%', var_8917, 12));",
            "var_8917 %= 12;",
            1,
        ),
    ),
    ("class_614", "method_5303"): (
        (
            f"var_8917 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('%', var_8917, 4));",
            "var_8917 %= 4;",
            1,
        ),
    ),
    ("class_555", "method_8665"): (
        (
            f"var_13036 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('+', var_13036, param1));",
            "var_13036 += param1;",
            1,
        ),
    ),
    ("MovingPlatform", "method_814"): (
        (
            f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.toInt((Math.floor(_loc2_ + 1e-7))) % "
            f"{state.AS3_HELPER}.toInt(var_13334.length))",
            f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.toInt((Math.floor(_loc2_ + 1e-7)))) % "
            f"{state.AS3_HELPER}.toInt(var_13334.length)",
            1,
        ),
    ),
    ("class_394", "Tick"): (
        (
            f"_loc5_.alpha = {state.AS3_HELPER}.numeric('-', _loc5_.alpha, _loc5_.var_4538 * _loc1_);",
            "_loc5_.alpha -= _loc5_.var_4538 * _loc1_;",
            1,
        ),
    ),
    ("class_49", "parseFloat"): (
        (
            "return parseFloat(param1);",
            'return untyped __global__["parseFloat"](param1);',
            1,
        ),
    ),
    ("class_411", "method_3730"): (
        ("param1 * 31", "param1 * 31.0", 1),
    ),
    ("class_406", "method_4835"): (
        ("Std.string(param1)", "param1", 1),
    ),
    ("class_406", "method_5061"): (
        ('Std.string(param1 + "<br/>")', 'param1 + "<br/>"', 1),
    ),
    ("class_406", "method_8544"): (
        ('Std.string(param1 + "<br/>")', 'param1 + "<br/>"', 1),
    ),
    ("class_406", "method_7032"): (
        (
            'Std.string("<font color=\\\'#" + "DDDDDD" + "\\\'>")',
            '"<font color=\\\'#" + "DDDDDD" + "\\\'>"',
            1,
        ),
        (
            ("Std.string(Class_50.method_765(port.runtime.As3.index("
             'var_14473, 0)) + " is typing...")'),
            ("Class_50.method_765(port.runtime.As3.index("
             'var_14473, 0)) + " is typing..."'),
            1,
        ),
        (
            'Std.string("" + _loc2_ + " people typing...")',
            '"" + _loc2_ + " people typing..."',
            1,
        ),
        (
            'Std.string("</font>" + "<br/>")',
            '"</font>" + "<br/>"',
            1,
        ),
    ),
    ("class_451", "method_5877"): (
        ("Std.string(var_484.mBaseWeapon1)", "var_484.mBaseWeapon1", 1),
        ("Std.string(var_484.mBaseWeapon2)", "var_484.mBaseWeapon2", 1),
        (
            'Std.string("" + _loc4_.var_1076)',
            '"" + _loc4_.var_1076',
            2,
        ),
    ),
    ("class_507", "method_1319"): (
        ("Std.string(var_13881.var_4421)", "var_13881.var_4421", 1),
    ),
    ("class_507", "method_5984"): (
        ("Std.string(var_13881.mBaseWeapon1)", "var_13881.mBaseWeapon1", 1),
        ("Std.string(var_13881.mBaseWeapon2)", "var_13881.mBaseWeapon2", 1),
    ),
    ("class_434", "HandleInput"): (
        (
            f"{state.AS3_HELPER}.toBool(super.HandleInput(param1))",
            "super.HandleInput(param1)",
            1,
        ),
    ),
    ("class_479", "method_5588"): (
        (
            f"{state.AS3_HELPER}.toBool(super.method_5588())",
            "super.method_5588()",
            1,
        ),
    ),
    ("class_622", "PageRight"): (
        (
            f"{state.AS3_HELPER}.toBool(super.PageRight(param1,param2))",
            "super.PageRight(param1,param2)",
            1,
        ),
    ),
    ("class_622", "PageLeft"): (
        (
            f"{state.AS3_HELPER}.toBool(super.PageLeft(param1,param2))",
            "super.PageLeft(param1,param2)",
            1,
        ),
    ),
    ("class_511", "method_4279"): (
        (
            "Std.string(Class_511.method_2784(param2,false))",
            "Class_511.method_2784(param2,false)",
            1,
        ),
    ),
    ("class_533", "method_4819"): (
        (
            'Std.string(" " + Class_49.method_5298(owner.var_10500))',
            '" " + Class_49.method_5298(owner.var_10500)',
            1,
        ),
    ),
    ("class_393", "method_421"): (
        (
            'Std.string(" " + Class_49.method_5298(owner.var_12029.var_14921))',
            '" " + Class_49.method_5298(owner.var_12029.var_14921)',
            1,
        ),
    ),
    ("class_393", "method_7394"): (
        (
            ("var _loc1_:DisplayObjectContainer = cast((ScreenManager.var_8129.panelClip != null ? "
             "ScreenManager.var_8129.var_12792 : null));"),
            ("var _loc1_:DisplayObjectContainer = ScreenManager.var_8129.panelClip != null ? "
             "(cast ScreenManager.var_8129.var_12792 : DisplayObjectContainer) : "
             "(cast null : DisplayObjectContainer);"),
            1,
        ),
    ),
    ("class_393", "method_7459"): (
        (
            ("var _loc1_:DisplayObjectContainer = cast((ScreenManager.var_4095.panelClip != null ? "
             "ScreenManager.var_4095.var_12792 : null));"),
            ("var _loc1_:DisplayObjectContainer = ScreenManager.var_4095.panelClip != null ? "
             "(cast ScreenManager.var_4095.var_12792 : DisplayObjectContainer) : "
             "(cast null : DisplayObjectContainer);"),
            1,
        ),
    ),
    ("class_434", "method_1382"): (
        ('Std.string(" " + "15")', '" " + "15"', 1),
    ),
    ("class_386", "method_6139"): (
        ('Std.string("" + param2)', '"" + param2', 1),
    ),
    ("class_25", "method_8445"): (
        ('"color":16750876', f'"color":{state.AS3_HELPER}.toUInt(16750876)', 1),
    ),
    ("class_598", "method_6775"): (
        (
            f"{state.AS3_HELPER}.toInt(param1 % 2 == 0 ? 349 : {state.AS3_HELPER}.toInt(827))",
            f"{state.AS3_HELPER}.toInt(param1 % 2 == 0 ? 349.0 : {state.AS3_HELPER}.toInt(827.0))",
            1,
        ),
    ),
    ("class_320", "method_4885"): (
        (
            (f"if({state.AS3_HELPER}.index(var_13290, param1) != null && "
             f"{state.AS3_HELPER}.index(var_13290, param1) != \"\")"),
            (f"if((cast {state.AS3_HELPER}.index(var_13290, param1) : String) != null && "
             f"(cast {state.AS3_HELPER}.index(var_13290, param1) : String) != \"\")"),
            1,
        ),
    ),
    ("class_680", "method_1055"): (
        (
            (f"return method_8905(param1.var_13723.method_4935(param2),param1.clipLibrary,"
             f"{state.AS3_HELPER}.toFloat(param1.var_11561 != null && "
             f"{state.AS3_HELPER}.toBool(param1.var_11561.exists(param2)) ? "
             "param1.var_11561.method_4935(param2):0),null);"),
            (f"return method_8905((cast param1.var_13723.method_4935(param2) : String),"
             f"param1.clipLibrary,{state.AS3_HELPER}.toFloat(param1.var_11561 != null && "
             f"{state.AS3_HELPER}.toBool(param1.var_11561.exists(param2)) ? "
             "param1.var_11561.method_4935(param2):0.0),null);"),
            1,
        ),
    ),
    ("class_582", "method_8238"): (
        (
            "Std.string(Context3DTextureFormat.BGRA_PACKED)",
            "(cast Context3DTextureFormat.BGRA_PACKED : String)",
            1,
        ),
    ),
    ("class_579", "method_4088"): (
        (
            "Std.string(Context3DTextureFormat.BGRA_PACKED)",
            "(cast Context3DTextureFormat.BGRA_PACKED : String)",
            1,
        ),
    ),
    ("class_579", "method_4736"): (
        (
            "Std.string(Context3DTextureFormat.BGRA_PACKED)",
            "(cast Context3DTextureFormat.BGRA_PACKED : String)",
            1,
        ),
    ),
    ("UiClip", "method_1467"): (
        (
            f"{state.AS3_HELPER}.toFloat(param2 & 2) != 0",
            "(param2 & 2) != 0",
            1,
        ),
    ),
    ("UiClip", "method_3716"): (
        (
            f"_loc1_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc1_, "
            "Class_687.var_15040));",
            "_loc1_ *= Class_687.var_15040;",
            1,
        ),
        (
            f"_loc1_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc1_, "
            "_loc2_.scaleX));",
            "_loc1_ *= _loc2_.scaleX;",
            1,
        ),
    ),
    ("UiClip", "method_6266"): (
        (
            f"var_5718 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', var_5718, "
            "Class_687.var_1459));",
            "var_5718 -= Class_687.var_1459;",
            1,
        ),
        (
            f"var_5718 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_5718, "
            "Class_687.var_1459));",
            "var_5718 += Class_687.var_1459;",
            1,
        ),
    ),
    ("UiClip", "method_6891"): (
        (
            f"var_6327 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', var_6327, "
            "Class_687.var_1459 * var_13195));",
            "var_6327 -= Class_687.var_1459 * var_13195;",
            1,
        ),
        (
            f"var_6327 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_6327, "
            "Class_687.var_1459 * var_13195));",
            "var_6327 += Class_687.var_1459 * var_13195;",
            1,
        ),
    ),
    ("class_664", "method_7191"): (
        (
            "Std.string(Class_49.method_5298(var_6716))",
            "Class_49.method_5298(var_6716)",
            1,
        ),
    ),
    ("class_718", "method_7966"): (
        (
            f"{state.AS3_HELPER}.valueToString(var_8024)",
            "var_8024.toString()",
            1,
        ),
    ),
    ("class_672", "method_7011"): (
        (
            ("_loc3_.drawRect(11.5,2.5,var_7160 - 5,"
             "port.runtime.As3.toUInt(port.runtime.As3.toUInt(_loc2_ * 20) + 50) - 5);"),
            ("_loc3_.drawRect(11.5,2.5,var_7160 - 5,"
             "port.runtime.As3.toUInt(port.runtime.As3.toUInt(_loc2_ * 20) + 50) - 5.0);"),
            1,
        ),
    ),
    ("class_219", "method_4302"): (
        (
            ("var_11751 = (var_12647 - 1) / var_12647 * "
             "var_11751 + param1 * 1 / var_12647;"),
            ("var_11751 = (var_12647 - 1.0) / var_12647 * "
             "var_11751 + param1 * 1.0 / var_12647;"),
            1,
        ),
    ),
    ("StoreType", "method_4675"): (
        (
            f"{state.AS3_HELPER}.toUInt(100000 + param1)",
            "100000 + param1",
            1,
        ),
    ),
    ("class_454", "method_3940"): (
        (
            ("Std.string(\" \" + class_256.method_1351("
             f"{state.AS3_HELPER}.index(class_454.var_7633.h, var_5078)))"),
            ("\" \" + class_256.method_1351((cast "
             f"{state.AS3_HELPER}.index((cast class_454.var_7633 : "
             "IntMap<Dynamic>).h, var_5078) : String))"),
            1,
        ),
    ),
    ("class_479", "method_4097"): (
        (
            ("Type.createEnumIndex(untyped class_477,port.runtime.As3.toInt("
             "port.runtime.As3.index(var_5056, var_1253)),null)"),
            ("(cast Type.createEnumIndex(untyped class_477,port.runtime.As3.toInt("
             "port.runtime.As3.index(var_5056, var_1253)),null) : class_477)"),
            1,
        ),
    ),
    ("class_174", "method_2999"): (
        (
            "new GlowFilter(0,1,4,4,10)",
            "new GlowFilter(0,1.0,4,4,10)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.setIndex(class_174.var_11873, 0, 0)",
            f"{state.AS3_HELPER}.setIndex(class_174.var_11873, 0, 0.0)",
            1,
        ),
    ),
    ("class_622", "method_1668"): (
        (
            "Std.string(param1.method_4885(param3))",
            "param1.method_4885(param3)",
            1,
        ),
    ),
    ("class_622", "method_4634"): (
        (
            "Std.string(param1.method_4885(param3))",
            "param1.method_4885(param3)",
            1,
        ),
    ),
    ("LinkUpdater", "method_643"): (
        (
            ("var _loc7_:Class_189 = cast(((_loc6_) ? "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc3_,_loc4_,_loc2_)):"
             "owner.var_11393.method_4935(\"e\" + (\"\" + _loc2_) + "
             "(\"u\" + (\"\" + _loc3_)))));"),
            ("var _loc7_:Class_189 = ((_loc6_) ? (cast "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc3_,_loc4_,_loc2_)) "
             ": Class_189) : (cast owner.var_11393.method_4935(\"e\" + "
             "(\"\" + _loc2_) + (\"u\" + (\"\" + _loc3_))) : Class_189));"),
            1,
        ),
        (
            ("var _loc7_:Class_189 = cast(((_loc6_) ? "
             "(cast owner.var_10088.method_4935(Class_189.method_5098(_loc3_,_loc4_,_loc2_)) : Class_189):"
             "owner.var_11393.method_4935(\"e\" + (\"\" + _loc2_) + "
             "(\"u\" + (\"\" + _loc3_)))));"),
            ("var _loc7_:Class_189 = ((_loc6_) ? (cast "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc3_,_loc4_,_loc2_)) "
             ": Class_189) : (cast owner.var_11393.method_4935(\"e\" + "
             "(\"\" + _loc2_) + (\"u\" + (\"\" + _loc3_))) : Class_189));"),
            1,
        ),
    ),
    ("LinkUpdater", "method_1306"): (
        (
            ("var _loc8_:Class_189 = cast(((_loc5_) ? "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc2_,_loc6_,_loc3_)):"
             "owner.var_11393.method_4935(\"e\" + (\"\" + _loc3_) + "
             "(\"u\" + (\"\" + _loc2_)))));"),
            ("var _loc8_:Class_189 = ((_loc5_) ? (cast "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc2_,_loc6_,_loc3_)) "
             ": Class_189) : (cast owner.var_11393.method_4935(\"e\" + "
             "(\"\" + _loc3_) + (\"u\" + (\"\" + _loc2_))) : Class_189));"),
            1,
        ),
        (
            ("var _loc8_:Class_189 = cast(((_loc5_) ? "
             "(cast owner.var_10088.method_4935(Class_189.method_5098(_loc2_,_loc6_,_loc3_)) : Class_189):"
             "owner.var_11393.method_4935(\"e\" + (\"\" + _loc3_) + "
             "(\"u\" + (\"\" + _loc2_)))));"),
            ("var _loc8_:Class_189 = ((_loc5_) ? (cast "
             "owner.var_10088.method_4935(Class_189.method_5098(_loc2_,_loc6_,_loc3_)) "
             ": Class_189) : (cast owner.var_11393.method_4935(\"e\" + "
             "(\"\" + _loc3_) + (\"u\" + (\"\" + _loc2_))) : Class_189));"),
            1,
        ),
    ),
    ("GameStats", "method_2798"): (
        (
            f"var_14337 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_14337, param1));",
            "var_14337 += param1;",
            1,
        ),
    ),
    ("GameStats", "method_1021"): (
        (
            f"var_7376 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_7376, param1));",
            "var_7376 += param1;",
            1,
        ),
    ),
    ("GameStats", "method_7271"): (
        (
            f"var_10481 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_10481, param1));",
            "var_10481 += param1;",
            1,
        ),
    ),
    ("GameStats", "method_974"): (
        (
            f"var_409 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('+', var_409, param1));",
            "var_409 += param1;",
            1,
        ),
    ),
    ("class_114", "method_2162"): (
        (
            "Std.string(Class_49.method_5298(var_8329.method_1392(_loc3_)))",
            "Class_49.method_5298(var_8329.method_1392(_loc3_))",
            1,
        ),
    ),
    ("class_135", "method_8373"): (
        (
            'Std.string(Class_135.method_4976(_loc4_) + "\\n")',
            'Class_135.method_4976(_loc4_) + "\\n"',
            1,
        ),
    ),
    ("class_29", "method_54"): (
        (
            (f"Std.string(param1 + Class_592.method_190({state.AS3_HELPER}.toUInt("
             f"{state.AS3_HELPER}.index(var_3813, _loc6_))))"),
            (f"param1 + Class_592.method_190({state.AS3_HELPER}.toUInt("
             f"{state.AS3_HELPER}.index(var_3813, _loc6_)))"),
            1,
        ),
    ),
    ("class_544", "OnInitDisplay"): (
        (
            "var_12580.method_4016(Std.string(Class_50.method_4979(_loc5_,false,10)))",
            "var_12580.method_4016(Class_50.method_4979(_loc5_,false,10))",
            1,
        ),
    ),
    ("class_682", "method_5712"): (
        (
            "var_11533.method_1467(Std.string(var_6263.owner.var_5488.var_1140.var_4015))",
            "var_11533.method_1467(var_6263.owner.var_5488.var_1140.var_4015)",
            1,
        ),
    ),
    ("class_700", "method_3260"): (
        (
            ('param2.method_1467(Std.string("Notch" + '
             'Class_49.method_5298(Class_189.method_1542(param1))),8)'),
            ('param2.method_1467("Notch" + '
             'Class_49.method_5298(Class_189.method_1542(param1)),8)'),
            1,
        ),
    ),
    ("class_429", "method_8874"): (
        (
            f"param1 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('-', param1, Class_429.var_1687));",
            "param1 -= Class_429.var_1687;",
            1,
        ),
    ),
    ("class_51", "method_4694"): (
        (
            f"param1 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('-', param1, 100));",
            "param1 -= 100;",
            1,
        ),
    ),
    ("class_703", "method_6016"): (
        (
            f"var_1002 = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('-', var_1002, method_1838()));",
            "var_1002 -= method_1838();",
            1,
        ),
    ),
    ("class_626", "IsNodeMirrored2D"): (
        (
            (f"_loc2_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc2_, "
             "param1.scaleX * param1.scaleY));"),
            "_loc2_ *= param1.scaleX * param1.scaleY;",
            1,
        ),
    ),
    ("class_626", "IsNodeMirrored3D"): (
        (
            (f"_loc2_ = {state.AS3_HELPER}.toFloat({state.AS3_HELPER}.numeric('*', _loc2_, "
             "param1.scaleX * param1.scaleY));"),
            "_loc2_ *= param1.scaleX * param1.scaleY;",
            1,
        ),
    ),
    ("class_15", "method_6616"): (
        (
            (f"var_1374 = {state.AS3_HELPER}.toUInt({state.AS3_HELPER}.numeric('-', var_1374, "
             f"{state.AS3_HELPER}.toInt(500)));"),
            "var_1374 -= 500;",
            1,
        ),
    ),
    ("class_50", "method_1503"): (
        (
            (f"param1 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('-', param1, "
             "param1 >> 1 & 0x55555555));"),
            "param1 -= param1 >> 1 & 0x55555555;",
            1,
        ),
    ),
    ("class_172", "method_5535"): (
        (
            (f"var_11420 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('-', var_11420, "
             "_loc2_.GetSize()));"),
            "var_11420 -= _loc2_.GetSize();",
            1,
        ),
    ),
    ("class_173", "method_5535"): (
        (
            (f"var_11420 = {state.AS3_HELPER}.toInt({state.AS3_HELPER}.numeric('-', var_11420, "
             "_loc2_.GetSize()));"),
            "var_11420 -= _loc2_.GetSize();",
            1,
        ),
    ),
    ("class_114", "method_644"): (
        (
            (f"param1.SessionBoxesOpened = var_7372 = "
             f"{state.AS3_HELPER}.toUInt(var_7372 + 1);"),
            "param1.SessionBoxesOpened = ++var_7372;",
            1,
        ),
    ),
}

AUDITED_REMOVE_CHILDREN_RECEIVERS: dict[tuple[str, str], tuple[str, ...]] = {
    ("class_680", "new"): ("mContainer",),
    ("class_680", "method_5324"): ("mContainer",),
    ("class_669", "method_2444"): ("mContainer",),
    ("class_664", "Shutdown"): ('class_51.method_3081(var_2089.clip,"am_Holder")',),
    ("class_597", "method_5342"): ("mIconHolder.clip",),
    ("class_556", "method_4399"): ("var_8042",),
    ("class_556", "Clear"): ("var_8042",),
    ("class_526", "method_2555"): ("var_12893",),
    ("class_329", "Clear"): ("var_4349.clip", "var_954.clip", "var_14255.clip"),
    ("PaperDoll", "method_7511"): ("var_219",),
    ("class_669", "new"): ("mContainer",),
    ("class_680", "method_8905"): ("mContainer",),
    ("class_660", "method_3789"): ("var_12966",),
    ("class_597", "method_3789"): ("mIconHolder.clip",),
    ("class_329", "method_366"): ("var_14255.clip",),
    ("class_665", "method_817"): ("port.runtime.As3.index(var_2542, _loc25_).clip",
                                  "port.runtime.As3.index(var_820, _loc25_).clip"),
}

AUDITED_TYPED_ARRAY_READS: dict[tuple[str, str], dict[tuple[str, str], str]] = {
    ("class_317", "method_4029"): {
        ("_loc2_.mCache", "_loc3_"): "class_84",
    },
    ("LinkUpdater", "method_1881"): {
        ("var_6983", "_loc2_"): "class_365",
    },
    ("LinkUpdater", "method_2780"): {
        ("var_6983", "0"): "class_365",
    },
    ("LinkUpdater", "method_2869"): {
        ("var_6983", "_loc4_"): "class_365",
    },
    ("LinkUpdater", "method_7072"): {
        ("var_6983", "_loc4_"): "class_365",
    },
    ("HeroType", "method_2069"): {
        ("HeroType.var_1273", "param1"): "HeroType",
        ("CostumeType.var_12721", "param2"): "CostumeType",
    },
    ("HeroType", "method_7706"): {
        ("HeroType.var_1273", "param1"): "HeroType",
        ("CostumeType.var_12721", "param2"): "CostumeType",
    },
    ("CostumeType", "method_8621"): {
        ("CostumeType.var_12721", "param1"): "CostumeType",
        ("CostumeType.var_12721", "param2"): "CostumeType",
    },
    ("ScreenMatchPreviewRanked1v1", "method_2827"): {
        ("LevelType.var_3683", "param1.var_11528"): "LevelType",
    },
    ("ScreenMatchPreviewRanked2v2", "method_2827"): {
        ("LevelType.var_3683", "param1.var_11528"): "LevelType",
    },
    ("class_682", "method_210"): {
        ("var_8042.clip.currentLabels", "param1"): "FrameLabel",
    },
    ("class_356", "method_4434"): {
        ("HeroType.var_1273", "param1"): "HeroType",
    },
    ("class_356", "method_3826"): {
        ("HeroType.var_1273", "param2"): "HeroType",
    },
    ("class_451", "method_5877"): {
        ("HeroType.var_1273", "var_484.var_12172"): "HeroType",
    },
    ("class_507", "method_4848"): {
        ("HeroType.var_1273", "var_13881.var_12172"): "HeroType",
    },
    ("class_120", "method_389"): {
        ("class_120.var_14403", "param1"): "class_120",
    },
    ("class_16", "method_5269"): {
        ("class_16.var_3275", "param2"): "class_16",
    },
    ("class_624", "method_3204"): {
        ("class_16.var_3275", "_loc2_.var_9656"): "class_16",
    },
    ("class_123", "method_4398"): {
        ("var_6578", "_loc2_"): "RollbackEvent",
    },
    ("class_622", "method_1724"): {
        ("var_3676", "var_4505"): "class_138",
    },
    ("class_635", "method_2"): {
        ("var_14954", "_loc3_"): "class_636",
    },
    ("class_719", "method_1125"): {
        ("class_629.var_6772", "param1"): "class_629",
    },
    ("class_719", "method_1526"): {
        ("class_650.var_7660", "param1"): "class_650",
    },
    ("class_719", "method_3911"): {
        ("class_297.var_11158", "param1"): "class_297",
    },
    ("class_719", "method_7374"): {
        ("class_574.var_14155", "param1"): "class_574",
    },
    ("class_719", "method_7941"): {
        ("class_574.var_14155", "param1.var_7685"): "class_574",
    },
    ("class_574", "method_858"): {
        ("class_574.var_14155", "_loc4_"): "class_574",
    },
    ("class_719", "method_9002"): {
        ("class_629.var_6772", "param1"): "class_629",
    },
    ("class_554", "method_29"): {
        ("var_4328", "param1"): "ScreenBase",
    },
    ("class_393", "HandleInput"): {
        ("var_7705", "var_3094"): "ScreenBase",
    },
    ("ControllerMappingType", "method_6672"): {
        ("_loc8_", "_loc12_"): "String",
    },
    ("ControllerMappingType", "method_8682"): {
        ("_loc8_", "_loc15_"): "String",
        ("_loc9_", "_loc15_"): "String",
    },
    ("class_112", "method_3249"): {
        ("class_112.var_5048", "_loc5_"): "class_223",
    },
    ("class_411", "method_5720"): {
        ("var_13829", "var_7405"): "class_668",
    },
    ("StoreType", "method_5060"): {
        ("var_15347", "0"): "class_588",
        ("var_15347", "1"): "class_588",
    },
    ("StoreType", "method_662"): {
        ("var_15347", "0"): "class_588",
        ("var_15347", "1"): "class_588",
    },
    ("class_112", "method_3435"): {
        ("class_112.var_5048", "_loc6_"): "class_223",
    },
    ("class_112", "method_6107"): {
        ("class_112.var_5048", "_loc7_"): "class_223",
    },
    ("class_112", "method_3287"): {
        ("class_112.var_3036", "_loc6_"): "class_223",
    },
    ("class_112", "method_2430"): {
        ("class_112.var_5048", "param1"): "class_223",
        ("class_112.var_5048", "param2"): "class_223",
    },
    ("class_112", "method_1883"): {
        ("class_112.var_5048", "_loc4_"): "class_223",
    },
    ("class_112", "method_8647"): {
        ("class_112.var_5048", "_loc2_"): "class_223",
    },
    ("class_112", "method_3868"): {
        ("class_112.var_5048", "_loc2_"): "class_223",
    },
    ("class_112", "method_5780"): {
        ("class_112.var_5048", "_loc4_"): "class_223",
    },
    ("class_112", "method_5916"): {
        ("class_112.var_5048", "_loc5_"): "class_223",
    },
    ("class_112", "method_2454"): {
        ("class_112.var_5048", "_loc5_"): "class_223",
    },
    ("class_112", "method_3935"): {
        ("class_112.var_15307", "0"): "class_314",
    },
    ("class_112", "method_5667"): {
        ("class_112.var_9206", "0"): "class_87",
    },
    ("class_123", "method_2937"): {
        ("class_116.var_14634", "var_3997"): "class_116",
    },
    ("class_123", "method_3463"): {
        ("class_116.var_14634", "var_3997"): "class_116",
    },
    ("class_123", "method_8497"): {
        ("class_116.var_14634", "var_3997"): "class_116",
    },
    ("class_423", "method_8113"): {
        ("var_14542", "param2"): "class_427",
    },
    ("class_441", "method_8113"): {
        ("var_14542", "param2"): "class_443",
    },
    ("class_230", "method_5452"): {
        ("var_5449", "param2"): "class_229",
    },
    ("class_230", "method_6698"): {
        ("var_5449", "param1"): "class_229",
    },
    ("class_230", "method_6967"): {
        ("var_5449", "param2"): "class_229",
    },
    ("class_230", "method_9020"): {
        ("var_5449", "_loc3_"): "class_229",
    },
    ("ScreenBase", "method_4900"): {
        ("var_7705", "param1"): "ScreenBase",
    },
    ("ScreenBase", "method_2920"): {
        ("var_7705", "param1"): "ScreenBase",
    },
    ("ScreenBase", "method_6363"): {
        ("var_7705", "param1"): "ScreenBase",
    },
    ("class_301", "method_1549"): {
        ("class_301.var_11302", "param1"): "class_301",
    },
    ("class_321", "method_237"): {
        ("class_301.var_11302", "param2"): "class_301",
    },
    ("class_525", "method_3948"): {
        ("class_76.var_12696", "_loc2_"): "class_76",
    },
    ("class_448", "method_1828"): {
        ("var_13244", "param1.var_11355"): "UiClip",
    },
    ("class_58", "RemoveUser"): {
        ("var_5950", "param1"): "class_570",
    },
    ("class_666", "method_8212"): {
        ("HeroType.var_1273", "_loc2_.var_13881.var_12172"): "HeroType",
    },
    ("class_666", "method_7820"): {
        ("HeroType.var_1273", "_loc3_.var_12172"): "HeroType",
    },
    ("class_667", "method_1576"): {
        ("class_120.var_14403", "param1"): "class_120",
    },
    ("class_664", "method_1258"): {
        ("HeroType.var_1273", "param1.var_12172"): "HeroType",
    },
    ("class_719", "method_7366"): {
        ("class_302.var_2300", "_loc1_"): "class_302",
    },
    ("class_624", "method_9064"): {
        ("param1.var_15347", "0"): "class_588",
        ("param1.var_15347", "1"): "class_588",
    },
    ("class_199", "method_5175"): {
        ("class_64.var_1636", "0"): "String",
        ("class_64.var_1636", "1"): "String",
        ("class_64.var_1636", "2"): "String",
        ("class_64.var_1636", "3"): "String",
        ("class_64.var_1636", "4"): "String",
    },
    ("class_609", "method_5175"): {
        ("class_64.var_1636", "0"): "String",
        ("class_64.var_1636", "1"): "String",
        ("class_64.var_1636", "2"): "String",
        ("class_64.var_1636", "3"): "String",
        ("class_64.var_1636", "4"): "String",
    },
    ("class_118", "method_858"): {
        ("class_118.var_13975", "_loc4_"): "class_118",
    },
    ("class_123", "method_9070"): {
        ("var_6578", "_loc5_"): "RollbackEvent",
    },
    ("class_123", "method_7315"): {
        ("var_12027", "_loc4_"): "GfxType",
    },
    ("class_123", "method_8551"): {
        ("HeroType.var_1273", "param1"): "HeroType",
    },
    ("class_123", "method_5880"): {
        ("var_6578", "_loc4_"): "RollbackEvent",
    },
    ("class_123", "method_8710"): {
        ("HeroType.var_1273", "_loc5_.var_11835 & 0xFFFF"): "HeroType",
    },
    ("class_123", "method_5879"): {
        ("CostumeType.var_12721", "_loc5_.var_14823"): "CostumeType",
    },
    ("class_123", "method_4649"): {
        ("HeroType.var_1273", "_loc5_.var_11835 & 0xFFFF"): "HeroType",
        ("class_725.var_4514", "class_725.method_6605(_loc5_.var_15258,true)"): "class_725",
        ("class_725.var_4514", "class_725.method_6605(_loc5_.var_15258,false)"): "class_725",
        ("CostumeType.var_12721", "_loc5_.var_14823"): "CostumeType",
    },
    ("class_295", "method_6960"): {
        ("var_11813", "_loc2_"): "class_224",
        ("var_11813", "_loc3_"): "class_224",
    },
    ("class_104", "method_6585"): {
        ("HeroType.var_1273", "_loc11_"): "HeroType",
    },
    ("class_410", "method_6914"): {
        ("class_112.var_15307", "param1"): "class_314",
    },
    ("class_58", "method_5246"): {
        ("var_5950", "_loc3_"): "class_570",
    },
    ("class_719", "method_6606"): {
        ("HeroType.var_1273", "_loc2_"): "HeroType",
    },
    ("class_719", "method_5901"): {
        ("class_16.var_3275", "param1"): "class_16",
    },
    ("class_719", "method_7286"): {
        ("class_302.var_2300", "param1"): "class_302",
    },
    ("class_193", "method_7204"): {
        (f"{state.AS3_HELPER}.index(var_13287, param1)", "param2"): "class_136",
        ("_loc6_", "param2"): "class_136",
        ("_loc7_", "param2"): "class_136",
    },
}

AUDITED_ARRAY_BOUNDARY_READS: dict[
    tuple[str, str], tuple[tuple[str, str, int], ...]
] = {
    ("GameCore", "method_8653"): (
        (f"{state.AS3_HELPER}.index(var_106, param2)", "var_106[param2]", 2),
    ),
    ("GameCore", "method_2035"): (
        (f"{state.AS3_HELPER}.index(var_12482, param2)", "var_12482[param2]", 2),
    ),
    ("GameCore", "method_4789"): (
        (f"{state.AS3_HELPER}.index(var_12482, param2)", "var_12482[param2]", 4),
    ),
    ("class_193", "method_47"): (
        (f"{state.AS3_HELPER}.index(var_13287, _loc2_)", "var_13287[_loc2_]", 2),
    ),
    ("class_193", "method_2567"): (
        (f"{state.AS3_HELPER}.index(var_11061, _loc2_)", "var_11061[_loc2_]", 2),
    ),
    ("class_61", "method_1643"): (
        ("param1.files", "param1.files", 2),
    ),
    ("GameCore", "method_4708"): (
        (f"{state.AS3_HELPER}.index(var_9966, param1)", "var_9966[param1]", 6),
        (f"{state.AS3_HELPER}.index(var_106, param1)", "var_106[param1]", 6),
    ),
    ("class_193", "method_7204"): (
        (f"{state.AS3_HELPER}.index(var_13287, param1)", "var_13287[param1]", 6),
    ),
    ("class_583", "method_5948"): (
        (
            f"{state.AS3_HELPER}.index(class_583.var_9177, param1)",
            (f"(cast {state.AS3_HELPER}.index(class_583.var_9177, param1) : "
             "Array<Dynamic>)"),
            1,
        ),
    ),
}

AUDITED_TYPED_MAP_READS: dict[tuple[str, str], dict[str, str]] = {
    ("CostumeType", "method_5801"): {
        "_loc13_.getReserved(_loc11_)": "String",
        f"{state.AS3_HELPER}.index(_loc13_.h, _loc11_)": "String",
    },
    ("class_600", "method_7276"): {
        f"{state.AS3_HELPER}.index(var_9667, _loc2_).name": "String",
    },
    ("class_605", "method_7276"): {
        f"{state.AS3_HELPER}.index(var_9667, _loc2_).name": "String",
    },
    ("class_226", "method_8370"): {
        "class_228.var_4959.method_4935(_loc1_.var_10956)": "class_228",
    },
    ("class_226", "method_5471"): {
        "class_228.var_4959.method_4935(_loc2_.var_10956)": "class_228",
    },
    ("class_353", "method_4921"): {
        ("_loc2_.owner.var_10736.method_4935("
         f"{state.AS3_HELPER}.toInt(_loc2_.owner.var_2208.var_1712.var_7634.var_3239))"): "class_123",
    },
    ("class_568", "method_3720"): {
        "class_564.var_15330.method_4935(param1)": "class_564",
    },
    ("class_624", "method_1056"): {
        "class_574.var_95.method_4935(param1.var_13076)": "class_574",
    },
    ("class_624", "method_6540"): {
        "CompanionType.var_7648.method_4935(param1.var_13076)": "CompanionType",
    },
    ("class_278", "method_4886"): {
        "owner.var_10736.method_4935(param3)": "class_123",
    },
    ("class_242", "method_2224"): {
        f"{state.AS3_HELPER}.index(class_242.var_4368.h, param1)": "class_241",
    },
    ("class_358", "method_8158"): {
        f"{state.AS3_HELPER}.index(var_3103.h, _loc2_)": "class_19",
    },
    ("CompanionType", "method_858"): {
        f"{state.AS3_HELPER}.index(CompanionType.var_9851.h, _loc4_)": "CompanionType",
    },
    ("class_202", "method_5926"): {
        f"{state.AS3_HELPER}.index(class_202.var_1371.h, param1)": "String",
    },
    ("class_310", "method_8008"): {
        f"{state.AS3_HELPER}.index(var_14320.h, param1)": "class_309",
    },
    ("class_551", "method_6563"): {
        'StoreType.var_765.method_4935("Costume" + "|" + param1.mCostumeName)': "StoreType",
        'StoreType.var_2774.method_4935("Costume" + "|" + param1.mCostumeName)': "StoreType",
    },
    ("class_104", "method_6585"): {
        ("HeroType.var_2158.method_4935(HeroType.method_5610("
         f"{state.AS3_HELPER}.index(HeroType.var_1273, _loc11_),_loc10_ == 0 ? null : "
         f"{state.AS3_HELPER}.index(CostumeType.var_12721, _loc10_)))"): "class_333",
    },
    ("class_104", "method_6856"): {
        f"{state.AS3_HELPER}.index(var_10855.h, param1)": "Array<Dynamic>",
    },
    ("class_358", "method_3722"): {
        f"{state.AS3_HELPER}.index(var_3103.h, _loc4_)": "class_19",
    },
    ("class_467", "method_6837"): {
        "CutsceneType.var_1735.method_4935(param1.var_3322)": "CutsceneType",
    },
    ("class_168", "method_7130"): {
        "class_316.var_2189.method_4935(_loc4_)": "class_316",
    },
    ("class_168", "method_3751"): {
        "class_316.var_2189.method_4935(_loc4_)": "class_316",
    },
    ("class_250", "method_1524"): {
        f"{state.AS3_HELPER}.index(var_14194, _loc6_)": "Sprite3D",
    },
    ("class_479", "OnTickScreen"): {
        f"{state.AS3_HELPER}.index(var_2212, _loc7_)": "class_480",
    },
    ("class_579", "method_4736"): {
        f"{state.AS3_HELPER}.index(class_579.var_9685, _loc5_)": "class_32",
    },
    ("class_579", "GetSwappedBone2D"): {
        f"{state.AS3_HELPER}.index(class_579.sCreatedBmps2D, _loc5_)": "Bitmap",
    },
    ("class_579", "Reset"): {
        f"{state.AS3_HELPER}.index(class_579.var_9685, _loc5_)": "class_32",
    },
}

AUDITED_TYPED_MAP_REWRITES: dict[tuple[str, str], dict[str, str]] = {
    ("Controller", "method_8392"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : GameInputControl)",
        f"{state.AS3_HELPER}.index(_loc2_.h, param1)":
            f"(cast {state.AS3_HELPER}.index(_loc2_.h, param1) : GameInputControl)",
    },
    ("class_120", "method_1140"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : class_120)",
        f"{state.AS3_HELPER}.index(_loc2_.h, param1)":
            f"(cast {state.AS3_HELPER}.index(_loc2_.h, param1) : class_120)",
    },
    ("StoreType", "method_2667"): {
        "_loc6_.getReserved(_loc4_)":
            "(cast _loc6_.getReserved(_loc4_) : StoreType)",
        f"{state.AS3_HELPER}.index(_loc6_.h, _loc4_)":
            f"(cast {state.AS3_HELPER}.index(_loc6_.h, _loc4_) : StoreType)",
    },
    ("class_4", "method_2755"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : class_276)",
    },
    ("class_578", "method_309"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : class_578)",
    },
    ("class_8", "method_9003"): {
        "_loc3_.getReserved(param1)":
            "(cast _loc3_.getReserved(param1) : class_11)",
    },
    ("class_719", "method_2876"): {
        f"{state.AS3_HELPER}.index(class_279.var_369.h, param1)":
            (f"(cast {state.AS3_HELPER}.index((cast class_279.var_369 : "
             "IntMap<Dynamic>).h, param1) : class_279)"),
    },
    ("class_250", "method_8661"): {
        "_loc3_.getReserved(_loc2_)":
            "(cast _loc3_.getReserved(_loc2_) : Xml)",
        f"{state.AS3_HELPER}.index(_loc3_.h, _loc2_)":
            f"(cast {state.AS3_HELPER}.index(_loc3_.h, _loc2_) : Xml)",
    },
    ("LinkUpdater", "method_1881"): {
        "var_6983.pop()": "(cast var_6983.pop() : class_365)",
    },
    ("class_11", "method_454"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : class_36)",
    },
    ("class_11", "method_4759"): {
        "_loc2_.getReserved(param1)":
            "(cast _loc2_.getReserved(param1) : class_36)",
    },
    ("class_27", "method_2715"): {
        f"{state.AS3_HELPER}.index(var_8939.h, param1)":
            f"{state.AS3_HELPER}.index((cast var_8939 : IntMap<Dynamic>).h, param1)",
    },
    ("class_165", "method_1982"): {
        f"{state.AS3_HELPER}.index(owner.var_14641.var_3698, _loc3_)":
            (f"(cast {state.AS3_HELPER}.index((cast owner.var_14641.var_3698 : ObjectMap<Dynamic, Dynamic>), _loc3_)"
             " : Hazard)"),
    },
    ("class_433", "method_4612"): {
        "var_3041.method_4935(param1)":
            "(cast (cast var_3041 : EnumValueMap<Dynamic, Dynamic>).method_4935(param1) : class_674)",
    },
    ("class_433", "method_5993"): {
        "var_3041.method_4935(param1)":
            "(cast (cast var_3041 : EnumValueMap<Dynamic, Dynamic>).method_4935(param1) : class_674)",
    },
    ("class_525", "method_162"): {
        f"{state.AS3_HELPER}.index(var_2896.h, param1)":
            f"{state.AS3_HELPER}.index((cast var_2896 : IntMap<Dynamic>).h, param1)",
    },
    ("class_434", "method_2988"): {
        "var_3041.method_4935(class_431.Lobby_Description)":
            ("(cast (cast var_3041 : EnumValueMap<Dynamic, Dynamic>).method_4935("
             "class_431.Lobby_Description) : class_674)"),
    },
    ("class_719", "method_1392"): {
        f"{state.AS3_HELPER}.index(class_120.var_488.h, param1)":
            (f"(cast {state.AS3_HELPER}.index((cast class_120.var_488 : IntMap<Dynamic>).h, param1)"
             " : class_120)"),
    },
    ("class_123", "method_1030"): {
        "cast((param2 != 0 ? owner.var_10736.method_4935(param2):null))":
            "(param2 != 0 ? (cast owner.var_10736.method_4935(param2) : class_123) : null)",
    },
    ("class_148", "method_3827"): {
        (f"cast((var_12199 != null ? owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1)))):null))"):
            (f"(var_12199 != null ? (cast owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1)))) : class_123) : null)"),
    },
    ("class_148", "method_7703"): {
        (f"cast((var_12199 != null ? owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1.var_11355)))):null))"):
            (f"(var_12199 != null ? (cast owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1.var_11355)))) : class_123) : null)"),
    },
    ("class_148", "method_4525"): {
        (f"cast((var_12199 != null ? owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1.var_11355)))):null))"):
            (f"(var_12199 != null ? (cast owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param1.var_11355)))) : class_123) : null)"),
    },
    ("class_148", "method_2545"): {
        (f"cast((var_12199 != null ? owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param2.var_11355)))):null))"):
            (f"(var_12199 != null ? (cast owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(var_12199, param2.var_11355)))) : class_123) : null)"),
    },
    ("LinkUpdater", "method_5910"): {
        (f"cast((_loc2_ != 0 ? {state.AS3_HELPER}.index(class_301.var_11302, _loc2_) : null))"):
            (f"(_loc2_ != 0 ? (cast {state.AS3_HELPER}.index(class_301.var_11302, _loc2_) : "
             "class_301) : null)"),
        (f"cast((_loc3_ != 0 ? {state.AS3_HELPER}.index(class_108.var_9591, _loc3_) : null))"):
            (f"(_loc3_ != 0 ? (cast {state.AS3_HELPER}.index(class_108.var_9591, _loc3_) : "
             "class_108) : null)"),
    },
    ("class_338", "method_4252"): {
        (f"cast((_loc2_.var_12199 != null ? _loc2_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc2_.var_12199, param1.var_11355)))):null))"):
            (f"(_loc2_.var_12199 != null ? (cast _loc2_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc2_.var_12199, param1.var_11355)))) : class_123) : null)"),
    },
    ("class_325", "method_7088"): {
        (f"cast((_loc5_.var_12199 != null ? _loc5_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc5_.var_12199, param1.var_11355)))):null))"):
            (f"(_loc5_.var_12199 != null ? (cast _loc5_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc5_.var_12199, param1.var_11355)))) : class_123) : null)"),
        (f"cast(_loc7_.var_12199 != null ? _loc7_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
         f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc7_.var_12199, param2.var_11355)))):null)"):
            (f"(_loc7_.var_12199 != null ? (cast _loc7_.owner.var_10736.method_4935({state.AS3_HELPER}.toInt("
             f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc7_.var_12199, param2.var_11355)))) : class_123) : null)"),
    },
    ("class_433", "method_5279"): {
        "cast((var_12939 & 2) != 0 ? var_15131.method_4935(param1):null)":
            ("((var_12939 & 2) != 0 ? (cast (cast var_15131 : "
             "EnumValueMap<Dynamic, Dynamic>).method_4935(param1) : class_674) : null)"),
        "var_12155.method_4935(param1)":
            ("(cast (cast var_12155 : EnumValueMap<Dynamic, Dynamic>).method_4935(param1) : "
             "Vector<class_674>)"),
        (f"{state.AS3_HELPER}.index((cast (cast var_12155 : EnumValueMap<Dynamic, Dynamic>).method_4935("
         "param1) : Vector<class_674>), _loc4_)"):
            ("(cast (cast var_12155 : EnumValueMap<Dynamic, Dynamic>).method_4935(param1) : "
             "Vector<class_674>)[_loc4_]"),
    },
    ("ScreenBase", "method_1806"): {
        f"{state.AS3_HELPER}.valueIndexOf(var_14539, {state.AS3_HELPER}.index(var_8754, param1))":
            (f"{state.AS3_HELPER}.valueIndexOf(var_14539, "
             f"(cast {state.AS3_HELPER}.index(var_8754, param1) : UiClip))"),
    },
    ("UiClip", "method_1467"): {
        (f"cast(({state.AS3_HELPER}.hasKey(StringMap.reserved, param1) ? "
         f"_loc3_.getReserved(param1):{state.AS3_HELPER}.index(_loc3_.h, param1)))"):
            (f"({state.AS3_HELPER}.hasKey(StringMap.reserved, param1) ? "
             f"(cast _loc3_.getReserved(param1) : class_696):"
             f"(cast {state.AS3_HELPER}.index(_loc3_.h, param1) : class_696))"),
    },
    ("UiClip", "method_6101"): {
        (f"cast(({state.AS3_HELPER}.hasKey(StringMap.reserved, param1) ? "
         f"_loc4_.getReserved(param1):{state.AS3_HELPER}.index(_loc4_.h, param1)))"):
            (f"({state.AS3_HELPER}.hasKey(StringMap.reserved, param1) ? "
             f"(cast _loc4_.getReserved(param1) : class_696):"
             f"(cast {state.AS3_HELPER}.index(_loc4_.h, param1) : class_696))"),
    },
    ("class_579", "method_5587"): {
        f"{state.AS3_HELPER}.index(class_579.var_5450, param1)":
            (f"(cast {state.AS3_HELPER}.index((cast class_579.var_5450 : "
             "ObjectMap<Dynamic, Dynamic>), param1) : Vector<Bitmap>)"),
        f"{state.AS3_HELPER}.setIndex(_loc3_, param1, _loc4_)":
            (f"{state.AS3_HELPER}.setIndex((cast _loc3_ : "
             "ObjectMap<Dynamic, Dynamic>), param1, _loc4_)"),
    },
    ("class_579", "method_4716"): {
        "_loc4_.getReserved(param1)":
            "(cast _loc4_.getReserved(param1) : StringMap<Dynamic>)",
        f"{state.AS3_HELPER}.index(_loc4_.h, param1)":
            f"(cast {state.AS3_HELPER}.index(_loc4_.h, param1) : StringMap<Dynamic>)",
        "_loc5_.getReserved(_loc10_)":
            "(cast _loc5_.getReserved(_loc10_) : SpriteData)",
        f"{state.AS3_HELPER}.index(_loc5_.h, _loc10_)":
            f"(cast {state.AS3_HELPER}.index(_loc5_.h, _loc10_) : SpriteData)",
        '_loc5_.getReserved("")':
            '(cast _loc5_.getReserved("") : SpriteData)',
        f'{state.AS3_HELPER}.index(_loc5_.h, "")':
             f'(cast {state.AS3_HELPER}.index(_loc5_.h, "") : SpriteData)',
    },
    ("class_579", "method_2002"): {
        "var _loc7_:IMap = null;":
            "var _loc7_:StringMap<Dynamic> = null;",
        "var _loc8_:IMap = null;":
            "var _loc8_:StringMap<Dynamic> = null;",
        "_loc6_.getReserved(param2)":
            "(cast _loc6_.getReserved(param2) : StringMap<Dynamic>)",
        f"{state.AS3_HELPER}.index(_loc6_.h, param2)":
            f"(cast {state.AS3_HELPER}.index(_loc6_.h, param2) : StringMap<Dynamic>)",
        "_loc9_.getReserved(param2)":
            "(cast _loc9_.getReserved(param2) : StringMap<Dynamic>)",
        f"{state.AS3_HELPER}.index(_loc9_.h, param2)":
            f"(cast {state.AS3_HELPER}.index(_loc9_.h, param2) : StringMap<Dynamic>)",
    },
    ("class_579", "Reset"): {
        "_loc7_.getReserved(_loc3_)":
            "(cast _loc7_.getReserved(_loc3_) : class_84)",
        f"{state.AS3_HELPER}.index(_loc7_.h, _loc3_)":
            f"(cast {state.AS3_HELPER}.index(_loc7_.h, _loc3_) : class_84)",
    },
    ("class_200", "method_619"): {
        **{
            f"{state.AS3_HELPER}.index(class_200.var_1636.h, {key})":
                (f"(cast {state.AS3_HELPER}.index((cast class_200.var_1636 : "
                 f"IntMap<Dynamic>).h, {key}) : String)")
            for key in (0, 1, 2, 3, 4)
        },
    },
    ("class_199", "method_5175"): {
        f"{state.AS3_HELPER}.index(owner.var_13870.h, _loc4_)":
            f"(cast {state.AS3_HELPER}.index(owner.var_13870.h, _loc4_) : class_142)",
    },
    ("class_609", "method_5175"): {
        f"{state.AS3_HELPER}.index(owner.var_13870.h, _loc4_)":
            f"(cast {state.AS3_HELPER}.index(owner.var_13870.h, _loc4_) : class_142)",
    },
}

AUDITED_EXACT_VECTOR_READS: dict[tuple[str, str], set[tuple[str, str]]] = {
    ("class_6", "method_2183"): {
        ("param1.var_982", "_loc4_"),
        ("param1.var_14733", "_loc4_"),
    },
    ("itemtype", "method_6546"): {("param1.var_13621", "1")},
    ("class_266", "method_3047"): {("_loc5_", "_loc7_")},
    ("class_486", "method_184"): {("buttons", "_loc3_")},
    ("class_487", "method_184"): {("buttons", "_loc3_")},
    ("class_490", "method_184"): {("buttons", "_loc3_")},
    ("class_725", "method_8811"): {("_loc3_", "_loc4_")},
    ("class_719", "method_8460"): {("_loc3_", "_loc2_")},
    ("class_313", "method_5084"): {("var_2757.var_11782", "var_14014")},
    ("class_313", "method_2407"): {("var_2757.var_11782", "var_14014")},
    ("class_444", "method_2363"): {
        ("var_13237", "var_9670"),
        (f"{state.AS3_HELPER}.index(var_13237, var_9670).var_1147", "var_3843"),
    },
    ("subscreeneventtimedevent", "GetNextFocus"): {
        ("_loc2_", f"{state.AS3_HELPER}.toBool(param1) ? _loc3_ - 1 : _loc3_ + 1"),
    },
    ("traileffect", "method_274"): {
        ("_loc3_", "_loc7_"),
    },
    ("class_493", "method_8951"): {
        ("owner.var_6244.var_1751", "_loc2_"),
    },
    ("class_637", "method_6511"): {
        ("_loc2_.var_13621", "1"),
    },
    ("class_385", "method_6377"): {
        ("var_12427", "var_7257"),
    },
    ("class_355", "method_5605"): {
        ("_loc5_", "_loc4_"),
    },
    ("class_319", "method_5305"): {
        ("var_1931", f"var_3426 = {state.AS3_HELPER}.toInt(var_3426 - 1)"),
    },
    ("class_513", "method_6749"): {
        ("var_4818.var_15010", "param1"),
    },
    ("class_513", "method_6916"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_1359"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_639"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_2615"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_3123"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_4721"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_6204"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_5292"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_4436"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_7335"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_513", "method_7877"): {
        ("var_4818.var_15010", "param2"),
    },
    ("class_622", "method_1668"): {
        ("var_4178", "param2"),
    },
    ("class_622", "method_4634"): {
        ("var_11692", "param2"),
        ("var_4178", "param2"),
    },
    ("class_467", "method_6837"): {
        ("param1.var_9485", "0"),
    },
    ("class_672", "method_6271"): {
        ("var_11444", "param1"),
    },
    ("class_548", "method_4093"): {
        ("var_40", "_loc3_"),
    },
    ("class_579", "method_4716"): {
        ("param2", f"{state.AS3_HELPER}.toInt(param2.length) - _loc8_ - 1"),
    },
    ("class_579", "Reset"): {
        ("_loc2_", "_loc1_"),
    },
}

AUDITED_NATIVE_VECTOR_SPLICES: dict[tuple[str, str], tuple[tuple[str, str, int], ...]] = {
    ("class_259", "method_7513"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_2531, _loc3_,1)",
            "var_2531.splice(_loc3_,1)",
            1,
        ),
    ),
    ("class_238", "method_3565"): (
        (
            (f"{state.AS3_HELPER}.arraySplice(var_15057, "
             f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf(var_15057, param1)),1)"),
            f"var_15057.splice({state.AS3_HELPER}.toInt(var_15057.indexOf(param1)),1)",
            1,
        ),
    ),
    ("class_238", "method_3569"): (
        (
            (f"{state.AS3_HELPER}.arraySplice(var_10394, "
             f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf(var_10394, param1)),1)"),
            f"var_10394.splice({state.AS3_HELPER}.toInt(var_10394.indexOf(param1)),1)",
            1,
        ),
    ),
    ("ScreenManager", "removeActiveScreen"): (
        (
            f"{state.AS3_HELPER}.arraySplice(ScreenManager.activeScreens, _loc2_,1)",
            "ScreenManager.activeScreens.splice(_loc2_,1)",
            1,
        ),
    ),
    ("class_512", "method_1483"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_11295, 0,{state.AS3_HELPER}.toInt(var_11295.length))",
            f"var_11295.splice(0,{state.AS3_HELPER}.toInt(var_11295.length))",
            1,
        ),
    ),
    ("class_680", "Destroy"): (
        (
            f"{state.AS3_HELPER}.arraySplice(class_680.var_3778, _loc1_,1)",
            "class_680.var_3778.splice(_loc1_,1)",
            1,
        ),
    ),
    ("class_691", "method_2408"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_15010, param1,1)",
            "var_15010.splice(param1,1)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.arraySplice(var_13892, param1,1)",
            "var_13892.splice(param1,1)",
            1,
        ),
    ),
    ("class_703", "method_5849"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_7957, _loc2_,1)",
            "var_7957.splice(_loc2_,1)",
            1,
        ),
    ),
    ("class_250", "method_1524"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_7391, _loc5_,1)",
            "var_7391.splice(_loc5_,1)",
            1,
        ),
    ),
    ("class_15", "method_3570"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_10704, 0,{state.AS3_HELPER}.toInt(var_10704.length))",
            f"var_10704.splice(0,{state.AS3_HELPER}.toInt(var_10704.length))",
            1,
        ),
        (
            f"{state.AS3_HELPER}.arraySplice(var_12195, 0,{state.AS3_HELPER}.toInt(var_12195.length))",
            f"var_12195.splice(0,{state.AS3_HELPER}.toInt(var_12195.length))",
            1,
        ),
        (
            f"{state.AS3_HELPER}.arraySplice(var_6549, 0,{state.AS3_HELPER}.toInt(var_6549.length))",
            f"var_6549.splice(0,{state.AS3_HELPER}.toInt(var_6549.length))",
            1,
        ),
        (
            f"{state.AS3_HELPER}.arraySplice(var_3086, 0,{state.AS3_HELPER}.toInt(var_3086.length))",
            f"var_3086.splice(0,{state.AS3_HELPER}.toInt(var_3086.length))",
            1,
        ),
    ),
}

AUDITED_NATIVE_ARRAY_SPLICES: dict[tuple[str, str], tuple[tuple[str, str, int], ...]] = {
    ("class_112", "method_5096"): (
        (
            f"{state.AS3_HELPER}.arraySplice(class_112.var_3036, _loc6_,1)",
            "class_112.var_3036.splice(_loc6_,1)",
            1,
        ),
    ),
    ("class_29", "Clear"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_3813, 0,_loc1_)",
            "var_3813.splice(0,_loc1_)",
            1,
        ),
    ),
    ("class_123", "method_4398"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_6578, _loc2_,1)",
            "var_6578.splice(_loc2_,1)",
            1,
        ),
    ),
    ("class_622", "method_1724"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_3676, var_4505,1)",
            "var_3676.splice(var_4505,1)",
            1,
        ),
    ),
    ("class_112", "method_5916"): (
        (
            (f"{state.AS3_HELPER}.arraySplice(class_112.var_9206, "
             f"{state.AS3_HELPER}.valueIndexOf(class_112.var_9206, param1),1)"),
            "class_112.var_9206.splice(class_112.var_9206.indexOf(param1),1)",
            1,
        ),
    ),
    ("class_112", "method_2454"): (
        (
            (f"{state.AS3_HELPER}.arraySplice(class_112.var_15307, "
             f"{state.AS3_HELPER}.valueIndexOf(class_112.var_15307, param1),1)"),
            "class_112.var_15307.splice(class_112.var_15307.indexOf(param1),1)",
            1,
        ),
    ),
    ("class_422", "method_3045"): (
        (
            f"{state.AS3_HELPER}.arraySplice(var_7705, 0,{state.AS3_HELPER}.toInt(var_7705.length))",
            f"var_7705.splice(0,{state.AS3_HELPER}.toInt(var_7705.length))",
            1,
        ),
    ),
}

AUDITED_NATIVE_CONTAINER_CALLS: dict[tuple[str, str], tuple[tuple[str, str, int], ...]] = {
    ("CostumeType", "method_5801"): (
        (
            f"{state.AS3_HELPER}.arrayConcat(_loc5_.var_11472, param2.var_11472)",
            "_loc5_.var_11472.concat(param2.var_11472)",
            1,
        ),
        (
            f"{state.AS3_HELPER}.arrayConcat(_loc5_.var_2277, param2.var_2277)",
            "_loc5_.var_2277.concat(param2.var_2277)",
            1,
        ),
    ),
    ("StoreType", "method_4171"): (
        (
            f"{state.AS3_HELPER}.arraySort(StoreType.var_7848, function",
            "StoreType.var_7848.sort(function",
            1,
        ),
    ),
    ("class_112", "method_8030"): (
        (
            f"{state.AS3_HELPER}.arraySort(class_112.var_3036, class_112.method_3791)",
            "class_112.var_3036.sort(class_112.method_3791)",
            1,
        ),
    ),
    ("class_347", "method_2569"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "var_12157.var_8288, param1.var_11891))"),
            "var_12157.var_8288.indexOf(param1.var_11891)",
            1,
        ),
    ),
    ("class_7", "method_6908"): (
        (
            f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf(var_982, _loc2_))",
            "var_982.indexOf(_loc2_)",
            1,
        ),
    ),
    ("class_347", "method_3"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "var_12157.var_8288, param2.var_4472.var_11891))"),
            "var_12157.var_8288.indexOf(param2.var_4472.var_11891)",
            1,
        ),
    ),
    ("ScoringType", "method_2727"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "param1.var_10958, param2))"),
            "param1.var_10958.indexOf(param2)",
            1,
        ),
    ),
    ("class_114", "method_644"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "param2.var_5802, param3.mCostumeName))"),
            "param2.var_5802.indexOf(param3.mCostumeName)",
            1,
        ),
    ),
    ("CostumeType", "method_4330"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "var_7289.var_10527.var_6349, param1))"),
            "var_7289.var_10527.var_6349.indexOf(param1)",
            1,
        ),
    ),
    ("class_444", "method_4864"): (
        (
            f"{state.AS3_HELPER}.toUInt({state.AS3_HELPER}.index(_loc5_, _loc4_))",
            "_loc5_[_loc4_]",
            1,
        ),
    ),
    ("class_719", "method_8460"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "_loc4_.var_5802, param1.var_14499))"),
            "_loc4_.var_5802.indexOf(param1.var_14499)",
            1,
        ),
    ),
    ("StoreType", "method_7201"): (
        (
            (f"{state.AS3_HELPER}.toInt({state.AS3_HELPER}.valueIndexOf("
             "HeroType.var_1558, HeroType.method_6400(var_14499)))"),
            "HeroType.var_1558.indexOf(HeroType.method_6400(var_14499))",
            1,
        ),
    ),
}

AUDITED_NATIVE_VECTOR_SLICES: dict[tuple[str, str], tuple[tuple[str, str, int], ...]] = {
    ("class_281", "method_4374"): (
        (
            f"{state.AS3_HELPER}.stringSlice(param3)",
            "param3.slice()",
            1,
        ),
    ),
    ("class_448", "OnTickScreen"): (
        (
            f"{state.AS3_HELPER}.stringSlice(owner.var_2208.var_11949)",
            "owner.var_2208.var_11949.slice()",
            1,
        ),
    ),
    ("GfxType", "method_8144"): (
        (
            f"{state.AS3_HELPER}.stringSlice(var_2277)",
            "var_2277.slice()",
            1,
        ),
        (
            f"{state.AS3_HELPER}.stringSlice(var_11472)",
            "var_11472.slice()",
            1,
        ),
    ),
    ("PaperDoll", "method_7826"): (
        (
            f"{state.AS3_HELPER}.stringSlice(var_12837.var_2277)",
            "var_12837.var_2277.slice()",
            1,
        ),
    ),
}
