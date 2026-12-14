from __future__ import annotations


AUDITED_TYPED_NUMERIC_LITERAL_BOUNDARIES = {
    "class_17/i/method method_9014": (
        ("findpropstrict pkg:::var_6725",), ("setproperty pkg:::var_6725",),
    ),
    "class_269/i/method method_228": (
        ("findpropstrict pkg:::var_2789",), ("setproperty pkg:::var_2789",),
    ),
    "class_40/i/method method_2365": ((), ("convert_u", "setlocal 17")),
    "class_448/i/method method_3853": (
        ("getproperty pkg:::var_2587",), ("setproperty pkg:::x",),
    ),
    "class_511/i/method method_6250": (
        ("getproperty pkg:::var_2587",), ("setproperty pkg:::alpha",),
    ),
    "class_522/i/method OnCreateScreen": (("getlocal 1",), ("setproperty pkg:::x",)),
    "class_624/i/method method_174": (
        ("getproperty pkg:::var_2587",), ("setproperty pkg:::x",),
    ),
    "class_680/i/method method_1725": (
        (), ("convert_d", "pushnull", "callproperty pkg:::method_8905 4"),
    ),
    "class_717/s/method method_2005": (("getlocal 5",), ("setproperty pkg:::y",)),
    "class_717/s/method method_3146": (("getlocal 5",), ("setproperty pkg:::x",)),
    "class_17/i/method method_6798": (
        ("findpropstrict pkg:::var_6725",), ("setproperty pkg:::var_6725",),
    ),
    "class_289/i/method method_3834": (
        ("getlex pkg:::Math",),
        (
            "getlocal 1", "getlex pkg:::mTimeStamp", "subtract_i", "convert_u",
            "getlex pkg:::var_13885", "getlex pkg:::mTimeStamp", "subtract_i",
            "convert_u", "divide", "callproperty pkg:::min 2",
        ),
    ),
    "class_398/s/method method_5192": (
        ("getproperty {pkg:}::[]",), ("setproperty pkg:::var_6725",),
    ),
    "class_411/i/method method_1595": (
        ("getproperty pkg:::mContainer",), ("setproperty pkg:::alpha",),
    ),
    "class_462/i/method method_4579": (
        ("getproperty pkg:::var_2544",), ("setproperty pkg:::alpha",),
    ),
    "class_462/i/method method_5351": (
        ("getproperty pkg:::var_2544",), ("setproperty pkg:::alpha",),
    ),
    "class_511/i/method method_4690": (
        ("getproperty pkg:::var_2587",), ("setproperty pkg:::alpha",),
    ),
    "class_662/i/method method_2509": (
        ("iffalse L",), ("jump L", "pushdouble 0.1", "setproperty pkg:::alpha"),
    ),
    "PowerType/i/method method_8240": (
        ("returnvalue",),
        ("getlex pkg:::var_2194", "getlocal 1", "getproperty {pkg:}::[]", "bitand", "returnvalue"),
    ),
    "class_40/i/method method_4821": (("jump L",), ("convert_u", "setlocal 5")),
    "class_117/i/method method_7516": (
        ("getproperty pkg:::var_2460",), ("setproperty pkg:::y",),
    ),
    "class_612/iinit": (
        ("getproperty pkg:::var_2587",), ("setproperty pkg:::x",),
    ),
    "class_398/s/method method_6763": (
        ("convert_d",), ("callproperty pkg:::pow 2", "convert_d"),
    ),
    "class_393/i/method method_4723": (
        ("subtract",),
        ("getlocal 2", "add", "convert_d", "callpropvoid pkg:::SetPosition 2"),
    ),
    "class_598/i/method method_5744": (
        ("getlex pkg:::var_12457",),
        ("getlocal 3", "getproperty pkg:::x", "add", "convert_d"),
    ),
    "class_600/i/method method_2941": (
        ("getlex pkg:::var_12457",),
        ("getlocal 3", "getproperty pkg:::x", "add", "convert_d"),
    ),
    "class_607/i/method method_3933": (
        ("getlex pkg:::var_12457",),
        ("getlocal 3", "getproperty pkg:::x", "add", "convert_d"),
    ),
    "class_614/i/method method_4822": (
        ("getlex pkg:::var_12457",),
        ("getlocal 4", "getproperty pkg:::x", "add", "convert_d"),
    ),
    "class_61/s/method method_7049": (
        ("getstatic pkg:::var_10320",),
        ("callpropvoid ns:http://adobe.com/AS3/2006/builtin::push 1",),
    ),
    "class_61/s/method method_2074": (
        ("getstatic pkg:::var_10320",),
        ("callpropvoid ns:http://adobe.com/AS3/2006/builtin::push 1",),
    ),
    "class_61/s/method method_3492": (
        ("getstatic pkg:::var_10320",),
        ("callpropvoid ns:http://adobe.com/AS3/2006/builtin::push 1",),
    ),
}

AUDITED_MULTI_TYPED_NUMERIC_LITERALS = {
    "MessageTrigger/i/method method_1128": (
        (4, "pushdouble 240.0", "pushint 240", 4, "setproperty pkg:::var_7160"),
        (11, "pushdouble 240.0", "pushint 240", 4, "setproperty pkg:::var_2831"),
    ),
    "SpawnBot/i/method method_4910": (
        (31, "pushdouble 1000.0", "pushint 1000", 2,
         "constructprop pkg:flash.geom::Rectangle 4"),
        (32, "pushdouble 1000.0", "pushint 1000", 1,
         "constructprop pkg:flash.geom::Rectangle 4"),
    ),
    "WaveData/s/method method_6986": (
        (0, "pushuint 1023", "pushint 1023", 2, "ifeq L"),
        (11, "pushuint 1023", "pushint 1023", 1, "convert_u"),
        (14, "pushuint 1023", "pushint 1023", 2, "ifeq L"),
        (25, "pushuint 1023", "pushint 1023", 1, "convert_u"),
        (28, "pushuint 1023", "pushint 1023", 2, "ifeq L"),
        (39, "pushuint 1023", "pushint 1023", 1, "convert_u"),
    ),
    "class_117/i/method method_7898": (
        (20, "pushdouble 2.0", "pushbyte 2", 1, "callproperty pkg:::max 2"),
        (30, "pushdouble 2.0", "pushbyte 2", 1, "callproperty pkg:::max 2"),
    ),
    "class_124/i/method method_1584": (
        (50, "pushdouble 45.0", "pushbyte 45", 1, "setproperty pkg:::x"),
        (54, "pushdouble 90.0", "pushbyte 90", 4, "setproperty pkg:::y"),
    ),
}

AUDITED_MULTI_TYPED_NUMERIC_LITERALS_FOLLOWUP = {
    "class_159/i/method method_1216": (
        (39, "pushuint 1000", "pushint 1000", 3, "convert_u"),
        (41, "pushuint 250", "pushint 250", 1, "convert_u"),
    ),
    "class_250/i/method method_9030": (
        (115, "pushbyte 0", "pushdouble 0.0", 1, "convert_d"),
        (133, "pushbyte 0", "pushdouble 0.0", 1, "convert_d"),
    ),
    "class_261/i/method method_4324": (
        (19, "pushdouble 576.0", "pushint 576", 1, "setproperty pkg:::x"),
        (23, "pushdouble 384.0", "pushint 384", 1, "setproperty pkg:::y"),
    ),
    "class_280/s/method method_5357": (
        (16, "pushbyte 0", "pushdouble 0.0", 185, "constructprop pkg:::class_280 11"),
        (32, "pushbyte 0", "pushdouble 0.0", 169, "constructprop pkg:::class_280 11"),
        (67, "pushbyte 0", "pushdouble 0.0", 134, "constructprop pkg:::class_280 11"),
    ),
    "class_349/i/method method_5034": (
        (25, "pushuint 300", "pushint 300", 3, "convert_u"),
        (27, "pushuint 140", "pushint 140", 1, "convert_u"),
    ),
    "class_381/i/method method_6992": (
        (79, "pushdouble 10.0", "pushbyte 10", 1, "setproperty pkg:::x"),
        (82, "pushdouble -15.0", "pushbyte -15", 1, "setproperty pkg:::y"),
    ),
    "class_390/i/method HandleHeldInput": (
        (37, "pushdouble 3.0", "pushbyte 3", 1, "callproperty pkg:::pow 2"),
        (42, "pushdouble 4.0", "pushbyte 4", 1, "callproperty pkg:::pow 2"),
    ),
    "class_395/iinit": (
        (29, "pushdouble 1.0", "pushbyte 1", 1, "callpropvoid pkg:::beginFill 2"),
        (32, "pushdouble 0.0", "pushbyte 0", 3, "callpropvoid pkg:::drawCircle 3"),
        (33, "pushdouble 0.0", "pushbyte 0", 2, "callpropvoid pkg:::drawCircle 3"),
    ),
    "class_402/i/method method_1758": (
        (51, "pushdouble -139.0", "pushint -139", 4, "add"),
    ),
    "class_429/i/method method_8933": (
        (11, "pushdouble 120.0", "pushbyte 120", 1, "setproperty pkg:::y"),
        (24, "pushdouble 20.0", "pushbyte 20", 1, "setproperty pkg:::y"),
    ),
    "class_448/s/method method_3550": (
        (20, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::redOffset"),
        (23, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::greenOffset"),
        (26, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::blueOffset"),
        (29, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::redMultiplier"),
        (32, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::greenMultiplier"),
        (35, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::blueMultiplier"),
        (65, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::alphaOffset"),
        (77, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::alphaMultiplier"),
    ),
    "class_448/i/method method_7898": (
        (20, "pushdouble 2.0", "pushbyte 2", 1, "callproperty pkg:::max 2"),
        (30, "pushdouble 2.0", "pushbyte 2", 1, "callproperty pkg:::max 2"),
    ),
    "class_464/i/method OnTickScreen": (
        (34, "pushuint 280", "pushint 280", 3, "ifne L"),
    ),
    "class_484/i/method OnRefreshScreen": (
        (69, "pushuint 863044", "pushint 863044", 3, "callpropvoid pkg:::method_939 1"),
        (71, "pushuint 16777215", "pushint 16777215", 1, "callpropvoid pkg:::method_939 1"),
    ),
    "class_520/i/method method_6594": (
        (26, "pushbyte 0", "pushdouble 0.0", 1, "callpropvoid pkg:::method_7486 4"),
        (42, "pushbyte 0", "pushdouble 0.0", 1, "callpropvoid pkg:::method_7486 4"),
        (58, "pushbyte 0", "pushdouble 0.0", 1, "callpropvoid pkg:::method_7486 4"),
        (88, "pushbyte 0", "pushdouble 0.0", 1, "callpropvoid pkg:::method_7486 4"),
        (104, "pushbyte 0", "pushdouble 0.0", 1, "callpropvoid pkg:::method_7486 4"),
    ),
    "class_555/i/method method_2738": (
        (18, "pushuint 3000", "pushint 3000", 2, "add"),
    ),
    "class_663/i/method method_7073": (
        (18, "pushuint 16729156", "pushint 16729156", 3, "callpropvoid pkg:::method_939 1"),
        (20, "pushuint 7391699", "pushint 7391699", 1, "callpropvoid pkg:::method_939 1"),
    ),
    "class_674/i/method method_7975": (
        (4, "pushuint 3207645", "pushint 3207645", 3, "convert_u"),
        (6, "pushuint 16777215", "pushint 16777215", 1, "convert_u"),
    ),
    "class_687/s/method method_5917": (
        (17, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::alphaMultiplier"),
        (41, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::alphaOffset"),
    ),
    "class_694/i/method method_1999": (
        (26, "pushdouble 1.0", "pushbyte 1", 1, "setproperty pkg:::alpha"),
        (31, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::alpha"),
    ),
    "class_722/s/method method_1180": (
        (46, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::x"),
        (49, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::y"),
        (70, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::x"),
        (100, "pushdouble 0.0", "pushbyte 0", 1, "setproperty pkg:::y"),
        (114, "pushdouble 1.0", "pushbyte 1", 1, "callpropvoid pkg:::beginFill 2"),
        (118, "pushdouble 0.0", "pushbyte 0", 4, "callpropvoid pkg:::drawRect 4"),
        (119, "pushdouble 0.0", "pushbyte 0", 3, "callpropvoid pkg:::drawRect 4"),
        (120, "pushdouble 1920.0", "pushint 1920", 2, "callpropvoid pkg:::drawRect 4"),
        (121, "pushdouble 1080.0", "pushint 1080", 1, "callpropvoid pkg:::drawRect 4"),
        (187, "pushdouble 50.0", "pushbyte 50", 1, "setproperty pkg:::x"),
        (190, "pushdouble 15.0", "pushbyte 15", 1, "setproperty pkg:::y"),
    ),
    "class_722/s/method method_7776": (
        (27, "pushdouble 50.0", "pushbyte 50", 1, "setproperty pkg:::x"),
        (30, "pushdouble 15.0", "pushbyte 15", 1, "setproperty pkg:::y"),
    ),
}

AUDITED_UINT_OBJECT_LITERAL = "class_25/i/method method_8445"

AUDITED_TERMINAL_BOOLEAN_LAYOUTS = {
    "SubScreenEventTimedEvent/i/method HandleHotkey",
    "SubScreenEventTimedEvent/i/method HandleInputForChaseReward",
    "class_528/i/method HandleHotkey",
    "class_529/i/method HandleHotkey",
}

AUDITED_SDK_CONSTANT_FOLDS = {
    "class_50/s/method method_8141": (
        ("pkg:flash.filesystem::FileMode", "pkg:::WRITE", "pushstring 'write'"),
    ),
    "class_50/s/method method_8027": (
        ("pkg:flash.filesystem::FileMode", "pkg:::APPEND", "pushstring 'append'"),
    ),
    "class_622/i/method method_7735": (
        ("pkg:flash.events::Event", "pkg:::SELECT", "pushstring 'select'"),
    ),
    "class_622/i/method method_7089": (
        ("pkg:flash.events::Event", "pkg:::SELECT", "pushstring 'select'"),
        ("pkg:flash.events::Event", "pkg:::COMPLETE", "pushstring 'complete'"),
    ),
    "flash.Boot/i/method doInitDelay": (
        ("pkg:flash.events::Event", "pkg:::ADDED_TO_STAGE", "pushstring 'addedToStage'"),
    ),
}

AUDITED_STORETYPE_METHOD_2100_CFG = "StoreType/i/method method_2100"

AUDITED_COSTUMETYPE_METHOD_7242_CFG = "CostumeType/s/method method_7242"

AUDITED_INTEGER_LOCAL_LITERAL = "class_605/i/method method_301"

AUDITED_INTEGER_LOCAL_LITERALS = {
    AUDITED_INTEGER_LOCAL_LITERAL: ("pushdouble 20.0", "convert_i", "pushbyte 20"),
    "BombsketballState/i/method method_7010": (
        "pushuint 150", "convert_u", "pushint 150",
    ),
}

AUDITED_ZERO_NUMBER_CALL_BOUNDARIES = {
    "class_727/s/method method_1968": ("'Volume_Sound'", "pkg:::var_7091"),
    "class_727/s/method method_6088": ("'Volume_Music'", "pkg:::var_13292"),
}

AUDITED_ENUM_CLASS_ARGUMENTS = {
    "LinkUpdater/i/method method_5910": (("pkg:::class_102", "createEnumIndex"),),
    "SubScreenEventTimedEvent/i/method GetAvailableFocuses": (
        ("pkg:::class_596", "createEnumIndex"),
    ),
    "class_479/i/method method_4097": (("pkg:::class_477", "createEnumIndex"),),
    "class_479/i/method method_4553": (("pkg:::class_475", "createEnumIndex"),),
    "class_479/i/method method_4370": (("pkg:::class_475", "createEnumIndex"),),
    "class_479/i/method method_8078": (("pkg:::class_475", "allEnums"),),
    "class_479/i/method method_8190": (("pkg:::class_475", "createEnumIndex"),),
    "class_479/i/method method_3117": (("pkg:::class_475", "createEnumIndex"),),
    "class_479/i/method method_3926": (("pkg:::class_475", "createEnumIndex"),),
    "class_479/i/method method_8045": (
        ("pkg:::class_476", "allEnums"),
        ("pkg:::class_476", "createEnumIndex"),
    ),
}

AUDITED_CONTROLLER_MAP_BOUNDARIES = {
    "Controller/i/method method_4587": 2,
    "Controller/i/method method_5041": 1,
    "Controller/i/method method_5649": 2,
    "Controller/i/method method_5923": 1,
    "Controller/i/method method_6423": 1,
    "Controller/i/method method_8127": 1,
}

AUDITED_CLOSED_MAP_LOCAL_STORES = {
    "class_104/i/method method_1516": ("pkg:::var_14524", 1, 0, 0),
    "class_104/i/method method_5985": ("pkg:::var_14524", 1, 1, 1),
    "class_81/i/method method_2948": ("pkg:::var_4713", 1, 1, 0),
}

AUDITED_CLOSED_STRING_MAP_INTERFACE_BOUNDARIES = {
    "class_25/s/method method_3356": "pkg:::var_8698",
}

AUDITED_MAP_BACKING_HAS_KEY = {
    "GameStats/i/method method_636",
    "HotkeyType/i/method method_2273",
    "HotkeyType/i/method method_9071",
    "ItemType/s/method method_6094",
    "LinkUpdater/i/method method_3452",
    "StoreType/s/method method_1971",
    "StoreType/s/method method_7721",
    "StoreType/s/method method_4295",
    "WorldHotkey/i/method method_2495",
    "class_104/i/method method_5095",
    "class_11/s/method method_1479",
    "class_11/s/method method_2993",
    "class_11/s/method method_3188",
    "class_11/s/method method_4103",
    "class_11/s/method method_5238",
    "class_11/s/method method_7395",
    "class_11/s/method method_8179",
    "class_11/s/method method_8203",
    "class_11/s/method method_1418",
    "class_123/i/method method_6611",
    "class_143/i/method method_3669",
    "class_166/s/method method_6643",
    "class_233/i/method method_1482",
    "class_233/s/method method_8741",
    "class_25/s/method method_1504",
    "class_25/s/method method_3875",
    "class_21/i/method method_3341",
    "class_21/i/method method_707",
    "class_21/i/method method_892",
    "class_275/iinit",
    "class_296/i/method method_4261",
    "class_296/i/method method_7306",
    "class_322/i/method method_7953",
    "class_328/i/method method_3614",
    "class_328/i/method method_4542",
    "class_35/i/method method_2649",
    "class_40/s/method method_6059",
    "class_444/i/method method_3258",
    "class_458/i/method method_2898",
    "class_479/s/method method_1006",
    "class_479/i/method method_3464",
    "class_479/i/method method_4454",
    "class_604/i/method method_3968",
    "class_618/s/method method_1693",
    "class_618/s/method method_6638",
    "class_665/i/method method_8679",
    "class_669/i/method Update",
    "class_669/i/method method_7147",
    "class_670/s/method method_2959",
    "class_68/i/method method_4353",
    "class_680/s/method method_7221",
    "class_719/i/method method_3625",
    "class_76/s/method method_1421",
}

AUDITED_MAP_BACKING_HAS_KEY_COUNTS = {
    "HotkeyType/i/method method_2273": 2,
    "class_123/i/method method_6611": 2,
    "class_35/i/method method_2649": 2,
    "class_719/i/method method_3625": 2,
}

AUDITED_CLOSED_IMAP_LOCAL_STORES = {
    "class_104/i/method method_6856": "pkg:::var_10882",
}

AUDITED_CLASS25_NESTED_MAP_BOUNDARY = "class_25/s/method method_7496"

AUDITED_CONTROLLER_MAPPING_IMAP_JOINS = {
    "class_88/i/method method_4012",
    "class_88/i/method method_5498",
}

AUDITED_EXTENSION_CONTEXT_FACTORY_STORES = {
    "ANE_DnaManager/s/method Init": ("private::sExtensionContext", "DnaManager", "static"),
    "ANE_DnaManager/s/method WakeUp": ("private::sExtensionContext", "DnaManager", "static"),
    "ANE_EpicAir/s/method Init": ("private::sExtensionContext", "EpicAir", "static"),
    "ANE_RawData/s/method Init": ("private::sExtensionContext", "RawData", "static"),
    "DesktopExtension/i/method Init": ("pkg:::mExtensionContext", "DesktopExtension", "instance"),
    "SoundEngineExtension/s/method Init": ("private::var_1", "SoundEngineExtension", "static"),
}

AUDITED_CAST_CONVERSION_BOUNDARIES = {
    "ANE_MultiKeyboard/s/method ActivateRawKeyboard": (
        ("astype pkg:::uint", "convert_u", "setlocal 1"),
        ("astype pkg:::uint", "coerce pkg:::Object", "convert_u", "setlocal 1"),
        "compiled",
        1,
    ),
    "class_30/i/method method_1469": (
        (
            "callproperty pkg:::charCodeAt 1",
            "callpropvoid pkg:::method_4026 2",
        ),
        (
            "callproperty pkg:::charCodeAt 1", "coerce pkg:::Object",
            "callpropvoid pkg:::method_4026 2",
        ),
        "compiled",
        1,
    ),
    "class_51/s/method method_298": (
        (
            "callproperty pkg:::getData 1",
            "callproperty pkg:::method_5298 1",
        ),
        (
            "callproperty pkg:::getData 1", "coerce pkg:::Object",
            "callproperty pkg:::method_5298 1",
        ),
        "compiled",
        1,
    ),
    "class_592/s/method method_5069": (
        (
            "callproperty pkg:::charCodeAt 1", "setlocal 3",
        ),
        (
            "callproperty pkg:::charCodeAt 1", "coerce pkg:::Object",
            "setlocal 3",
        ),
        "compiled",
        1,
    ),
    "class_143/i/method method_992": (
        ("getlocal 2", "pushint 1", "bitand", "pushdouble 0.0"),
        ("getlocal 2", "pushint 1", "bitand", "convert_u", "pushdouble 0.0"),
        "compiled",
        3,
    ),
    "class_672/i/method method_5423": (
        ("add_i", "convert_u", "setproperty pkg:::var_10792"),
        ("add_i", "convert_u", "convert_i", "setproperty pkg:::var_10792"),
        "compiled",
        2,
    ),
    "class_697/i/method method_5423": (
        ("add_i", "convert_u", "setproperty pkg:::var_10792"),
        ("add_i", "convert_u", "convert_i", "setproperty pkg:::var_10792"),
        "compiled",
        2,
    ),
    "class_698/i/method method_5423": (
        ("add_i", "convert_u", "setproperty pkg:::var_10792"),
        ("add_i", "convert_u", "convert_i", "setproperty pkg:::var_10792"),
        "compiled",
        2,
    ),
    "class_199/i/method UpdateHighlighter": (
        (
            "getproperty pkg:::var_2587", "coerce pkg:flash.display::MovieClip",
            "setlocal 1",
        ),
        (
            "getproperty pkg:::var_2587", "coerce pkg:flash.display::MovieClip",
            "coerce pkg:flash.display::MovieClip", "setlocal 1",
        ),
        "compiled",
        1,
    ),
    "class_479/i/method method_7540": (
        ("getlex pkg:::Type", "getlex pkg:::class_475", "getlex pkg:::var_1253"),
        (
            "getlex pkg:::Type", "getlex pkg:::class_475", "coerce pkg:::Class",
            "getlex pkg:::var_1253",
        ),
        "compiled",
        2,
    ),
    "class_343/i/method method_6050": (
        (
            "pushint -1", "getlocal 2", "getproperty pkg:::var_8693",
            "callproperty pkg:::method_207 0", "pushdouble 60.0", "modulo",
            "convert_d", "multiply_i", "convert_i", "setlocal 7",
        ),
        (
            "pushint -1", "getlocal 2", "getproperty pkg:::var_8693",
            "callproperty pkg:::method_207 0", "pushdouble 60.0", "modulo",
            "multiply_i", "convert_i", "setlocal 7",
        ),
        "original",
        6,
    ),
    "class_335/i/method method_3286": (
        (
            "getproperty pkg:::x", "pushdouble 100.0", "add",
            "convert_d", "ifnle L14", "pushuint 1", "returnvalue",
        ),
        (
            "getproperty pkg:::x", "pushdouble 100.0", "add",
            "ifnle L13", "pushuint 1", "returnvalue",
        ),
        "original",
        3,
    ),
    "SteamAir/i/method Init": (
        (
            "getlex pkg:::mExtensionContext", "pushstring 'status'",
            "getlex pkg:::HandleStatusEvent",
            "callpropvoid pkg:::addEventListener 2",
            "getlex pkg:::mExtensionContext",
        ),
        (
            "getlex pkg:::mExtensionContext", "pushstring 'status'",
            "getlex pkg:::HandleStatusEvent", "coerce pkg:::Function",
            "callpropvoid pkg:::addEventListener 2",
            "getlex pkg:::mExtensionContext",
        ),
        "compiled",
        3,
    ),
    "class_274/i/method method_8705": (
        (
            "getlex pkg:::var_11045", "getlocal 1", "iffalse L33",
            "getlex pkg:::method_918", "coerce pkg:::Function", "jump L35",
            "getlex pkg:::method_5494", "coerce pkg:::Function",
            "callpropvoid ns:http://adobe.com/AS3/2006/builtin::sort 1",
            "findpropstrict pkg:::var_15178",
        ),
        (
            "getlex pkg:::var_11045", "getlocal 1", "iffalse L33",
            "getlex pkg:::method_918", "coerce pkg:::Function", "jump L35",
            "getlex pkg:::method_5494", "coerce pkg:::Function",
            "coerce pkg:::Function",
            "callpropvoid ns:http://adobe.com/AS3/2006/builtin::sort 1",
            "findpropstrict pkg:::var_15178",
        ),
        "compiled",
        8,
    ),
}

AUDITED_OBJECT_LOCAL_STORE_COERCIONS = {
    "class_137/s/method method_5842": 2,
    "class_171/i/method method_2704": 2,
    "class_171/i/method method_5535": 1,
    "class_171/i/method method_7100": 1,
    "class_433/i/method method_5549": 1,
}

AUDITED_UINT_INCREMENT_METHODS: dict[str, tuple[str, ...]] = {
    "class_104/i/method NumBots": ("4",),
    "class_104/i/method method_1872": ("4",),
    "class_104/i/method method_2491": ("5", "4"),
    "class_104/i/method method_4668": ("3", "4"),
    "class_104/i/method method_7023": ("5",),
    "class_104/i/method method_7629": ("5",),
    "class_104/i/method method_7910": ("5",),
}

AUDITED_BOOLEAN_DOUBLE_NOT_RETURN = (
    (
        "original",
        (
            "bitand", "pushdouble 0.0", "equals",
            "not", "not", "returnvalue",
        ),
        ((3, None), (4, None)),
    ),
)

AUDITED_CLOSED_REFERENCE_SCALAR_BOUNDARIES = {
    "class_143/i/method method_5839": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_166/i/method method_7917": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_376/i/method method_4494": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_400/i/method method_3042": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_467/i/method method_3737": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_494/i/method method_2951": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
    "class_319/i/method method_5305": (
        (
            "compiled",
            (
                "getlex pkg:::var_3426", "pushint 1", "subtract_i",
                "convert_i", "setlocal 1", "getlocal 1",
                "setproperty pkg:::var_3426",
            ),
            ((1, "decrement_i"), (2, None)),
        ),
    ),
    "class_375/i/method HandleInput": (
        (
            "compiled",
            (
                "getlocal 4", "pushint 1", "subtract_i",
                "convert_u", "setlocal 4",
            ),
            ((1, "decrement"), (2, None)),
        ),
    ),
    "class_370/i/method method_6732": (
        (
            "original",
            (
                "getlocal 3", "pushbyte 0", "getlocal 3",
                "getproperty pkg:::length", "pushint 2", "subtract_i",
                "callproperty ns:http://adobe.com/AS3/2006/builtin::substr 2",
                "returnvalue",
            ),
            ((6, "callproperty pkg:::substr 2"),),
        ),
    ),
    "class_112/s/method method_6506": (
        (
            "original",
            (
                "getstatic pkg:::var_5048", "getlocal 2",
                "getproperty {pkg:}::[]", "coerce pkg:::class_223",
                "setlocal 3",
            ),
            ((3, None),),
        ),
        (
            "compiled",
            (
                "getlocal 4", "pushint 1", "add_i", "convert_u",
                "setlocal 4",
            ),
            ((1, "increment"), (2, None)),
        ),
    ),
    "class_529/i/method OnInitDisplay": (
        (
            "original",
            (
                "getlex pkg:::var_3519", "pushbyte 2",
                "getproperty {pkg:}::[]", "coerce pkg:::class_695",
                "setlocal 2",
            ),
            ((3, None),),
        ),
        (
            "compiled",
            (
                "getlocal 3", "pushint 1", "add_i", "convert_u",
                "setlocal 3",
            ),
            ((1, "increment"), (2, None)),
        ),
    ),
    "class_618/i/method method_7593": (
        (
            "original",
            (
                "getlex pkg:::class_279", "getproperty pkg:::var_369",
                "getlocal 2", "callproperty pkg:::method_4935 1",
                "coerce pkg:::class_279", "setlocal 3",
            ),
            ((4, None),),
        ),
        (
            "compiled",
            (
                "getlocal 3", "getproperty pkg:::var_8381", "coerce_s",
                "jump L67",
            ),
            ((2, None),),
        ),
    ),
    "class_525/i/method method_4838": (
        (
            "original",
            (
                "getlocal 6", "getlocal 5", "getproperty {pkg:}::[]",
                "coerce pkg:::class_695", "setlocal 1",
            ),
            ((3, None),),
        ),
        (
            "original",
            (
                "getlex pkg:::var_5829", "getlocal 2",
                "getproperty {pkg:}::[]", "coerce pkg:::class_695",
                "setlocal 1",
            ),
            ((3, None),),
        ),
        (
            "compiled",
            (
                "getlocal 4", "pushint 1", "add_i", "convert_u",
                "setlocal 4",
            ),
            ((1, "increment"), (2, None)),
        ),
        (
            "compiled",
            (
                "getlocal 7", "pushint 1", "add_i", "convert_u",
                "setlocal 7",
            ),
            ((1, "increment"), (2, None)),
        ),
    ),
    "class_278/i/method method_4083": (
        (
            "original",
            (
                "getlex pkg:::var_1906", "getproperty pkg:::var_10736",
                "getlocal 4", "getproperty pkg:::var_13666", "convert_i",
                "callproperty pkg:::method_4935 1", "coerce pkg:::class_123",
                "setlocal 5",
            ),
            ((6, None),),
        ),
        (
            "compiled",
            (
                "getlocal 4", "getproperty pkg:::mTimeStamp",
                "pushdouble 8000.0", "add", "convert_u",
                "getlocal 1",
            ),
            ((2, "pushint 8000"), (3, "add_i")),
        ),
    ),
    "class_579/s/method method_5587": (
        (
            "original",
            (
                "getlex pkg:::class_579", "getproperty pkg:::var_5450",
                "coerce pkg:haxe::IMap", "setlocal 3",
            ),
            ((2, None),),
        ),
    ),
    "class_579/s/method method_4716": (
        (
            "original",
            (
                "getlocal 1", "getlex pkg:haxe.ds::StringMap",
                "getproperty pkg:::reserved", "in", "iffalse L27",
                "getlocal 8", "getlocal 1", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe::IMap", "jump L31", "getlocal 8",
                "getproperty pkg:::h", "getlocal 1", "getproperty {pkg:}::[]",
                "coerce pkg:haxe::IMap", "setlocal 9",
            ),
            ((8, None), (14, None)),
        ),
        (
            "compiled",
            (
                "getlocal 1", "getlex pkg:haxe.ds::StringMap",
                "getproperty pkg:::reserved", "in", "iffalse L27",
                "getlocal 8", "getlocal 1", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe.ds::StringMap", "jump L32", "getlocal 8",
                "getproperty pkg:::h", "getlocal 1", "getproperty {pkg:}::[]",
                "coerce pkg:haxe.ds::StringMap", "setlocal 9",
            ),
            ((8, None), (14, None)),
        ),
    ),
    "class_579/s/method method_2002": (
        (
            "original",
            (
                "getlocal 8", "getlocal 2", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe::IMap", "jump L97", "getlocal 8",
                "getproperty pkg:::h", "getlocal 2", "getproperty {pkg:}::[]",
                "coerce pkg:haxe::IMap", "coerce pkg:haxe.ds::StringMap",
                "setlocal 10",
            ),
            ((3, None), (9, None), (10, None)),
        ),
        (
            "compiled",
            (
                "getlocal 8", "getlocal 2", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe.ds::StringMap", "jump L95", "getlocal 8",
                "getproperty pkg:::h", "getlocal 2", "getproperty {pkg:}::[]",
                "coerce pkg:haxe.ds::StringMap", "setlocal 10",
            ),
            ((3, None), (9, None)),
        ),
        (
            "original",
            (
                "getlocal 6", "coerce pkg:haxe.ds::StringMap", "setlocal 8",
            ),
            ((1, None),),
        ),
        (
            "original",
            (
                "getlocal 9", "getlocal 2", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe::IMap", "jump L55", "getlocal 9",
                "getproperty pkg:::h", "getlocal 2", "getproperty {pkg:}::[]",
                "coerce pkg:haxe::IMap",
            ),
            ((3, None), (9, None)),
        ),
        (
            "compiled",
            (
                "getlocal 9", "getlocal 2", "callproperty pkg:::getReserved 1",
                "coerce pkg:haxe.ds::StringMap", "jump L55", "getlocal 9",
                "getproperty pkg:::h", "getlocal 2", "getproperty {pkg:}::[]",
                "coerce pkg:haxe.ds::StringMap",
            ),
            ((3, None), (9, None)),
        ),
    ),
    "class_672/i/method method_6271": AUDITED_BOOLEAN_DOUBLE_NOT_RETURN,
}

def _duplicate_empty_string_concat(register: int):
    return (
        "compiled",
        (
            "pushstring ''", "pushstring ''", f"getlocal {register}",
            "add", "coerce_s", "add", "coerce_s",
        ),
        ((0, None), (5, None), (6, None)),
    )

AUDITED_DUPLICATE_EMPTY_STRING_CONCATS = {
    "class_406/i/method method_7032": (
        _duplicate_empty_string_concat(2),
    ),
    "StoreType/s/method method_4085": (
        _duplicate_empty_string_concat(1),
        _duplicate_empty_string_concat(2),
    ),
    "class_189/s/method method_3021": (
        _duplicate_empty_string_concat(1),
        _duplicate_empty_string_concat(2),
    ),
    "class_189/s/method method_5488": (
        _duplicate_empty_string_concat(2),
    ),
    "class_21/i/method method_4684": (
        _duplicate_empty_string_concat(1),
    ),
    "class_21/i/method method_8419": (
        _duplicate_empty_string_concat(1),
    ),
    "class_143/i/method method_8760": (
        _duplicate_empty_string_concat(2),
    ),
    "class_143/i/method method_2751": (
        _duplicate_empty_string_concat(1),
    ),
    "class_50/s/method method_6265": (
        _duplicate_empty_string_concat(1),
    ),
    "class_279/s/method method_1344": (
        _duplicate_empty_string_concat(1),
    ),
    "class_279/s/method method_3991": (
        _duplicate_empty_string_concat(1),
    ),
    "class_386/s/method method_6139": (
        _duplicate_empty_string_concat(2),
    ),
    "class_523/i/method method_889": (
        _duplicate_empty_string_concat(3),
    ),
    "class_524/i/method method_8312": (
        (
            "compiled",
            (
                "pushstring ''", "pushstring ''", "getlocal 1",
                "add", "coerce_s", "add",
            ),
            ((0, None), (4, None), (5, None)),
        ),
    ),
    "class_700/s/method method_5033": (
        _duplicate_empty_string_concat(1),
    ),
}

AUDITED_SCALAR_EXPRESSION_BOUNDARIES = {
    "class_143/i/method method_7143": (
        (
            "compiled",
            ("getlocal 3", "getlocal 5", "pushint 1", "bitor", "bitand"),
            ((1, "pushint 1"), (2, "getlocal 5")),
        ),
    ),
    "class_493/i/method method_3812": (
        (
            "compiled",
            ("pushint 300", "getlocal 3", "pushint 10", "multiply_i", "convert_u"),
            ((1, "pushint 10"), (2, "getlocal 3")),
        ),
    ),
    "class_493/i/method method_8103": (
        (
            "compiled",
            ("pushint 300", "getlocal 3", "pushint 10", "multiply_i", "convert_u"),
            ((1, "pushint 10"), (2, "getlocal 3")),
        ),
    ),
    "SpawnBot/i/method method_6307": (
        (
            "compiled",
            (
                "getlex pkg:::class_123", "getproperty pkg:::var_11606",
                "getlocal 6", "getproperty pkg:::var_1249", "bitand",
            ),
            (
                (0, "getlocal 6"), (1, "getproperty pkg:::var_1249"),
                (2, "getlex pkg:::class_123"), (3, "getproperty pkg:::var_11606"),
            ),
        ),
        (
            "compiled",
            (
                "getlex pkg:::class_123", "getproperty pkg:::var_3544",
                "getlocal 6", "getproperty pkg:::var_1249", "bitand",
            ),
            (
                (0, "getlocal 6"), (1, "getproperty pkg:::var_1249"),
                (2, "getlex pkg:::class_123"), (3, "getproperty pkg:::var_3544"),
            ),
        ),
    ),
    "class_608/iinit": (
        (
            "compiled",
            (
                "getlocal 2", "pushint 45", "multiply_i", "convert_u",
                "pushint 230", "add_i", "convert_u",
            ),
            (
                (0, "pushint 230"), (1, "getlocal 2"),
                (2, "pushint 45"), (3, "multiply_i"),
                (4, "add_i"), (5, "convert_u"), (6, None),
            ),
        ),
    ),
    "class_600/i/method OpenBattleLogOptions2": (
        (
            "original",
            ("pushint 700", "pushint 20", "subtract_i", "convert_u"),
            ((0, "pushint 680"), (1, None), (2, None), (3, None)),
        ),
        (
            "original",
            (
                "pushint 20", "getlex pkg:::var_12457",
                "callproperty pkg:::method_1833 0", "multiply_i",
            ),
            (
                (0, "getlex pkg:::var_12457"),
                (1, "callproperty pkg:::method_1833 0"),
                (2, "pushint 20"), (3, "multiply_i"),
            ),
        ),
    ),
    "class_611/s/method method_6775": (
        (
            "compiled",
            (
                "getlocal 2", "pushint 225", "multiply_i", "convert_u",
                "pushint 334", "add_i", "convert_u",
            ),
            (
                (0, "pushint 334"), (1, "pushint 225"),
                (2, "getlocal 2"), (3, "multiply_i"),
                (4, "add_i"), (5, "convert_u"), (6, None),
            ),
        ),
        (
            "compiled",
            (
                "pushint 275", "getlex pkg:::Math", "getlocal 1",
                "pushdouble 4.0", "divide", "callproperty pkg:::floor 1",
                "multiply_i", "convert_u", "pushint 250", "add_i",
                "convert_u",
            ),
            (
                (0, "pushint 250"), (1, "pushint 275"),
                (2, "getlex pkg:::Math"), (3, "getlocal 1"),
                (4, "pushdouble 4.0"), (5, "divide"),
                (6, "callproperty pkg:::floor 1"), (7, "multiply_i"),
                (8, "add_i"), (9, "convert_u"), (10, None),
            ),
        ),
    ),
    "class_697/i/method method_6097": (
        (
            "compiled",
            ("getlocal 1", "pushint 5", "multiply_i", "convert_u"),
            ((0, "pushint 5"), (1, "getlocal 1")),
        ),
        (
            "compiled",
            (
                "pushint 3684158", "pushbyte 1",
                "callpropvoid pkg:::beginFill 2",
            ),
            ((1, "pushdouble 1.0"),),
        ),
        (
            "compiled",
            (
                "pushbyte 0", "pushbyte 0", "pushint 180", "getlocal 4",
                "pushbyte 8", "pushbyte 8",
                "callpropvoid pkg:::drawRoundRect 6",
            ),
            (
                (0, "pushdouble 0.0"), (1, "pushdouble 0.0"),
                (2, "pushdouble 180.0"), (4, "pushdouble 8.0"),
                (5, "pushdouble 8.0"),
            ),
        ),
    ),
    "PowerType/i/method method_1416": (
        (
            "compiled",
            (
                "getlex pkg:::var_12468", "getlocal 1",
                "getproperty {pkg:}::[]", "convert_u", "pushint 65535",
                "bitand", "returnvalue",
            ),
            (
                (0, "pushuint 65535"), (1, "getlex pkg:::var_12468"),
                (2, "getlocal 1"), (3, "getproperty {pkg:}::[]"),
                (4, None),
            ),
        ),
    ),
    "PowerType/i/method method_6801": (
        (
            "compiled",
            (
                "getlex pkg:::var_12468", "getlocal 1",
                "getproperty {pkg:}::[]", "convert_u", "pushint -65536",
                "bitand", "pushint 16", "urshift", "returnvalue",
            ),
            (
                (0, "pushuint 4294901760"),
                (1, "getlex pkg:::var_12468"), (2, "getlocal 1"),
                (3, "getproperty {pkg:}::[]"), (4, None),
            ),
        ),
    ),
    "class_410/i/method method_3730": (
        (
            "compiled",
            (
                "getlocal 1", "pushint 1", "bitand", "pushint 340",
                "multiply_i", "convert_u", "getlocal 1", "pushint 1",
                "urshift", "convert_u", "pushint 60", "multiply_i",
                "convert_u",
            ),
            (
                (0, "pushint 340"), (1, "getlocal 1"),
                (2, "pushint 1"), (3, "bitand"),
                (6, "pushint 60"), (7, "getlocal 1"),
                (8, "pushint 1"), (9, None), (10, "urshift"),
            ),
        ),
    ),
    "class_451/i/method method_4403": (
        (
            "compiled",
            (
                "findpropstrict pkg:::method_1544",
                "getlex pkg:::var_871", "pushint 36", "multiply_i",
                "convert_u", "getlocal 2", "add_i", "convert_u",
                "callpropvoid pkg:::method_1544 1",
            ),
            ((1, "pushint 36"), (2, "getlex pkg:::var_871")),
        ),
    ),
    "class_451/i/method method_4828": (
        (
            "compiled",
            ("getlocal 3", "pushint 36", "multiply_i"),
            ((0, "pushint 36"), (1, "getlocal 3")),
        ),
    ),
    "StoreType/s/method method_4675": (
        (
            "original",
            (
                "pushint 100000", "getlocal 1", "add_i",
                "setstatic pkg:::var_6176",
            ),
            ((0, "getlocal 1"), (1, "pushint 100000")),
        ),
    ),
    "class_451/i/method method_5877": (
        (
            "compiled",
            (
                "pushstring ''", "getlocal 1", "getproperty pkg:::var_692",
                "add", "coerce_s",
            ),
            ((0, None), (3, None)),
        ),
        (
            "compiled",
            (
                "pushstring ''", "getlocal 1", "getproperty pkg:::var_202",
                "add", "coerce_s",
            ),
            ((0, None), (3, None)),
        ),
        (
            "compiled",
            (
                "pushstring ''", "getlocal 1", "getproperty pkg:::var_3217",
                "add", "coerce_s",
            ),
            ((0, None), (3, None)),
        ),
        (
            "compiled",
            (
                "pushstring ''", "getlocal 1", "getproperty pkg:::var_6905",
                "add", "coerce_s",
            ),
            ((0, None), (3, None)),
        ),
        (
            "compiled",
            (
                "getlex pkg:::var_8737", "pushstring ''", "pushstring ''",
                "getlocal 4", "getproperty pkg:::var_1076", "add",
                "coerce_s", "add", "coerce_s",
                "callpropvoid pkg:::method_4016 1",
            ),
            ((1, None), (7, None), (8, None)),
        ),
        (
            "compiled",
            (
                "getlex pkg:::var_4407", "pushstring ''", "pushstring ''",
                "getlocal 4", "getproperty pkg:::var_1076", "add",
                "coerce_s", "add", "coerce_s",
                "callpropvoid pkg:::method_4016 1",
            ),
            ((1, None), (7, None), (8, None)),
        ),
    ),
    "class_479/i/method method_6946": (
        (
            "original",
            (
                "pushint 197", "multiply_i", "pushint 1", "multiply_i",
                "pushint 13", "subtract_i",
            ),
            ((2, None), (3, None)),
        ),
    ),
    "class_313/i/method method_2119": (
        (
            "original",
            (
                "getproperty pkg:::var_11782", "getlex pkg:::var_14014",
                "getproperty {pkg:}::[]", "convert_u", "pushint 16777215",
                "bitand",
            ),
            ((3, None),),
        ),
        (
            "compiled",
            (
                "pushint 16777215", "bitand", "pushint 0", "urshift",
                "convert_i", "convert_u", "setlocal 12",
            ),
            ((4, None),),
        ),
    ),
    "class_313/i/method method_7267": (
        (
            "original",
            (
                "getproperty pkg:::var_11782", "getlex pkg:::var_14014",
                "getproperty {pkg:}::[]", "convert_u", "pushint 251658240",
                "bitand", "pushint 24", "urshift", "convert_u", "setlocal 2",
            ),
            ((3, None),),
        ),
        (
            "compiled",
            (
                "getproperty pkg:::var_11782", "getlex pkg:::var_14014",
                "getproperty {pkg:}::[]", "pushint 251658240", "bitand",
                "pushint 24", "urshift", "convert_i", "convert_u", "setlocal 2",
            ),
            ((7, None),),
        ),
    ),
    "class_40/i/method method_3327": (
        (
            "original",
            (
                "getproperty pkg:::var_12058", "add", "convert_d",
                "getlocal 3",
            ),
            ((2, None),),
        ),
        (
            "original",
            (
                "getproperty pkg:::var_13187", "add", "convert_d",
                "callpropvoid pkg:::method_6277 2",
            ),
            ((2, None),),
        ),
    ),
    "class_394/i/method Tick": (
        (
            "original",
            (
                "getlocal 2", "getproperty pkg:::x", "getlocal 2",
                "getproperty pkg:::var_10641", "getlocal 3", "multiply",
                "add", "convert_d", "setproperty pkg:::x",
            ),
            ((7, None),),
        ),
        (
            "original",
            (
                "getlocal 2", "getproperty pkg:::y", "getlocal 2",
                "getproperty pkg:::var_9512", "getlocal 3", "multiply",
                "add", "convert_d", "setproperty pkg:::y",
            ),
            ((7, None),),
        ),
    ),
    "class_104/i/method method_2156": (
        (
            "compiled",
            (
                "getlocal 3", "getproperty pkg:::var_6607",
                "pushdouble 1.0", "add", "convert_u", "setlocal 4",
            ),
            ((2, "pushint 1"), (3, "add_i")),
        ),
    ),
    "class_278/i/method method_1917": (
        (
            "compiled",
            (
                "getlocal 4", "getproperty pkg:::mTimeStamp",
                "pushdouble 60000.0", "add", "convert_u", "getlocal 1",
            ),
            ((2, "pushint 60000"), (3, "add_i")),
        ),
    ),
    "class_278/i/method method_2854": (
        (
            "compiled",
            (
                "getlocal 3", "getproperty pkg:::mTimeStamp",
                "pushdouble 4000.0", "subtract", "convert_u", "setlocal 7",
            ),
            ((2, "pushint 4000"), (3, "subtract_i")),
        ),
    ),
    "class_278/i/method method_6429": (
        (
            "compiled",
            (
                "getlocal 4", "getproperty pkg:::mTimeStamp",
                "pushdouble 14000.0", "add", "convert_u", "lessequals",
            ),
            ((2, "pushint 14000"), (3, "add_i")),
        ),
    ),
    "class_600/i/method method_7794": (
        (
            "compiled",
            (
                "getproperty {pkg:}::[]", "getproperty pkg:::timestamp",
                "pushdouble 1814400.0", "add", "convert_u",
                "getlex pkg:::var_1906",
            ),
            ((2, "pushint 1814400"), (3, "add_i")),
        ),
    ),
    "class_274/i/method method_1741": (
        (
            "original",
            (
                "getlex pkg:::class_276", "getproperty pkg:::var_230",
                "getproperty pkg:::h", "pushuint 2147483644",
                "getlocal 1", "setproperty {pkg:}::[]",
            ),
            ((3, "pushint 2147483644"),),
        ),
    ),
    "class_274/i/method method_3566": (
        (
            "original",
            (
                "getlex pkg:::class_276", "getproperty pkg:::var_230",
                "getproperty pkg:::h", "pushuint 2147483644",
                "pushnull", "setproperty {pkg:}::[]",
            ),
            ((3, "pushint 2147483644"),),
        ),
    ),
    "TrailEffect/i/method Start": (
        (
            "original",
            (
                "getlex pkg:::var_13546", "getlocal 2",
                "getproperty {pkg:}::[]", "pushuint 4294967295",
                "convert_u", "callpropvoid pkg:::method_8361 1",
            ),
            ((3, "pushbyte -1"),),
        ),
    ),
}

def _hide_function_coerce(register: int):
    return (
        "original",
        (
            f"getlocal {register}", "getproperty pkg:::var_2793",
            "getproperty pkg:::Hide", "coerce pkg:::Function",
            "callpropvoid pkg:::method_4056 5",
        ),
        ((3, None),),
    )

AUDITED_FUNCTION_COERCE_BOUNDARIES = {
    "class_666/i/method method_5378": (_hide_function_coerce(1),),
    "class_666/i/method method_8134": (_hide_function_coerce(2),),
    "class_667/i/method method_5378": (_hide_function_coerce(1),),
    "class_667/i/method method_7273": (_hide_function_coerce(1),),
    "class_667/i/method method_8134": (_hide_function_coerce(2),),
    "class_423/i/method method_859": (
        (
            "original",
            (
                "getlocal 3", "getlocal 3",
                "getproperty pkg:::GetAccentColor", "coerce pkg:::Function",
                "getlocal 1", "pushnull", "constructprop pkg:::class_427 4",
            ),
            ((3, None),),
        ),
        (
            "original",
            (
                "getlocal 7", "getlocal 4",
                "getproperty pkg:::GetAccentColor", "coerce pkg:::Function",
                "getlocal 4", "getproperty pkg:::method_3614",
                "coerce pkg:::Function", "getlocal 4",
                "getproperty pkg:::GetTabKey", "coerce pkg:::Function",
                "getlocal 4", "constructprop pkg:::class_427 5",
            ),
            ((3, None), (6, None), (9, None)),
        ),
    ),
}

AUDITED_DUPLICATE_STATIC_RECEIVERS = {
    "class_323/s/method method_1111": (
        "pkg:::var_14809", "getlocal 3", "pkg:::var_11598", "add_i",
    ),
    "class_670/s/method method_760": (
        "pkg:::var_14877", "getlocal 0", "pkg:::var_14877", "multiply",
    ),
}

AUDITED_DUPLICATE_RMW_RECEIVERS = {
    "class_377/i/method method_8592": ((
        ("getlex pkg:::class_377",), "pkg:::var_11721",
        ("pushint 1", "getlocal 1", "lshift"), "bitor",
    ),),
    "class_574/i/method method_1013": ((
        ("getlex pkg:::var_12837",), "pkg:::var_1250",
        ("getlex pkg:::class_574", "getproperty pkg:::var_12627"), "bitor",
    ),),
    "class_81/i/method method_686": ((
        ("getlex pkg:::var_9222",), "pkg:::var_9826", ("getlocal 3",), "add_i",
    ),),
    "class_143/i/method method_8917": ((
        ("getlex pkg:::var_8999",), "pkg:::var_2458", ("pushint 64",), "bitxor",
    ),),
    "class_340/i/method method_556": ((
        ("getlex pkg:::var_1906", "getproperty pkg:::var_8999"),
        "pkg:::var_2458", ("pushint 4",), "bitor",
    ),),
    "class_512/i/method OnInitDisplay": ((
        ("getlex pkg:::var_1906", "getproperty pkg:::var_8999"),
        "pkg:::var_2458", ("pushint 4",), "bitor",
    ),),
    "class_283/i/method method_4241": ((
        ("getlex pkg:::var_1906", "getproperty pkg:::var_6237"),
        "pkg:::var_15194", ("getlocal 1",), "add_i",
    ),),
    "LinkUpdater/i/method method_3194": ((
        ("getlex pkg:::var_1906", "getproperty pkg:::var_6237"),
        "pkg:::var_5215", ("getlocal 2",), "add_i",
    ),),
    "class_295/i/method method_8123": ((
        ("getlex pkg:::var_594",), "pkg:::var_1249",
        (
            "getlex pkg:::class_123", "getproperty pkg:::var_11250",
            "getlex pkg:::class_123", "getproperty pkg:::var_3544",
            "bitor", "bitnot",
        ),
        "bitand",
    ),),
    "class_298/i/method method_6524": (
        (
            ("getlex pkg:::var_1827",), "pkg:::var_1278",
            ("getlocal 3",), "add_i",
        ),
        (
            ("getlex pkg:::var_1827",), "pkg:::var_2198",
            ("getlocal 3",), "add_i",
        ),
    ),
    'LinkUpdater/i/method method_1506': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_5215', ('getlocal 2',), 'add_i'),),
    'LinkUpdater/i/method method_331': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_2506', ('getlex pkg:::var_1906', 'getproperty pkg:::var_2703', 'getlocal 5', 'subtract_i'), 'add_i'),),
    'LinkUpdater/i/method method_537': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_2506', ('getlex pkg:::var_1906', 'getproperty pkg:::var_2703', 'getlocal 5', 'subtract_i'), 'add_i'), (('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_3624', ('getlex pkg:::var_1906', 'getproperty pkg:::var_138', 'getlocal 5', 'subtract_i'), 'add_i'), (('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_4778', ('getlex pkg:::var_1906', 'getproperty pkg:::var_13314', 'getlocal 5', 'subtract_i'), 'add_i')),
    'LinkUpdater/i/method method_7460': ((('getlex pkg:::var_1906',), 'pkg:::var_13969', ('getlex pkg:::class_51', 'getproperty pkg:::var_36'), 'subtract_i'),),
    'LinkUpdater/i/method method_8842': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_12494'), 'pkg:::var_12839', ('pushint 16',), 'bitor'), (('getlex pkg:::var_1906', 'getproperty pkg:::var_12494'), 'pkg:::var_12839', ('pushint -17',), 'bitand')),
    'LinkUpdater/i/method method_913': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_12317', ('getlocal 3', 'getproperty pkg:::var_10618'), 'add_i'),),
    'class_255/i/method method_3606': ((('getlex pkg:::class_323',), 'pkg:::var_10470', ('getlex pkg:::var_3636',), 'subtract_i'), (('getlex pkg:::class_323',), 'pkg:::var_14809', ('getlex pkg:::var_11598',), 'subtract_i'), (('getlex pkg:::class_323',), 'pkg:::var_10470', ('getlex pkg:::var_3636',), 'add_i'), (('getlex pkg:::class_323',), 'pkg:::var_14809', ('getlex pkg:::var_11598',), 'add_i')),
    'class_274/i/method method_7616': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_6237'), 'pkg:::var_15102', ('getlocal 55',), 'add_i'),),
    'class_298/i/method method_960': ((('getlex pkg:::var_1827',), 'pkg:::var_1278', ('getlocal 1', 'getproperty pkg:::var_6840'), 'add_i'), (('getlex pkg:::var_1827',), 'pkg:::var_2198', ('getlocal 1', 'getproperty pkg:::var_6840'), 'add_i')),
    'class_344/i/method method_5774': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_2208'), 'pkg:::var_10783', ('pushint 1000',), 'add_i'),),
    'class_344/i/method method_594': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_2208'), 'pkg:::var_10783', ('getlocal 14', 'pushint 100', 'multiply_i'), 'add_i'),),
    'class_511/i/method method_7193': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_8999'), 'pkg:::var_2458', ('pushint 4',), 'bitxor'),),
    'class_512/i/method OnClearScreen': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_8999'), 'pkg:::var_2458', ('pushint -5',), 'bitand'), (('getlex pkg:::var_1906', 'getproperty pkg:::var_8999'), 'pkg:::var_2458', ('pushint 4',), 'bitor')),
    'class_52/i/method method_5992': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_8999'), 'pkg:::var_2458', ('pushint 4',), 'bitor'),),
    'class_52/i/method method_6324': ((('getlex pkg:::var_1906', 'getproperty pkg:::var_8999'), 'pkg:::var_2458', ('pushint 4',), 'bitxor'),),
}

AUDITED_CLASS136_INCREMENT_TEMPS = "class_193/i/method method_7204"

AUDITED_MODULAR_UINT_ARITHMETIC = {
    "class_14/i/method PostRollback": (
        (("getlocal 2", "getproperty pkg:::mTimeStamp"),
         "subtract_i", "subtract",
         ("convert_u", "pushdouble 41.666666666666664")),
    ),
    "class_235/i/method method_7060": (
        (("subtract_i", "getproperty {pkg:}::[]"),
         "add_i", "add", ("returnvalue",)),
    ),
    "class_271/i/method method_2831": (
        (("pushbyte 0", "getproperty {pkg:}::[]"),
         "add_i", "add",
         ("setproperty pkg:::var_678", "findpropstrict pkg:::var_1269")),
    ),
    "class_281/i/method method_6522": (
        (("getlocal 6", "getproperty pkg:::var_11488"),
         "add_i", "add", ("convert_u", "getlocal 7")),
        (("getlocal 6", "getproperty pkg:::var_11488"),
         "add_i", "add", ("convert_u", "setlocal 7")),
    ),
    "class_370/i/method method_3889": (
        (("pushbyte 1", "getproperty {pkg:}::[]"),
         "add_i", "add", ("convert_u", "getlex pkg:::var_4790")),
        (("pushbyte 2", "getproperty {pkg:}::[]"),
         "add_i", "add", ("convert_u", "convert_i")),
    ),
    "class_385/i/method method_5676": (
        (("getlex pkg:::var_7257", "getproperty {pkg:}::[]"),
         "subtract_i", "subtract",
         ("setproperty pkg:::var_11462", "getlex pkg:::var_11462")),
    ),
    "class_713/i/method method_9118": (
        (("getlocal 4", "getproperty pkg:::var_692"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
        (("getlocal 4", "getproperty pkg:::var_202"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
        (("getlocal 4", "getproperty pkg:::var_3217"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
        (("getlocal 4", "getproperty pkg:::var_6905"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
    ),
    "class_81/i/method PostRollback": (
        (("getproperty pkg:::var_14247", "getproperty pkg:::var_2572"),
         "add_i", "add", ("convert_u", "getlocal 2")),
        (("getlocal 2", "getproperty pkg:::var_13001"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
        (("getproperty pkg:::var_14247", "getproperty pkg:::var_2572"),
         "add_i", "add", ("convert_u", "getlocal 2")),
        (("getlocal 2", "getproperty pkg:::var_13001"),
         "subtract_i", "subtract", ("convert_u", "convert_i")),
    ),
    "class_82/i/method method_4637": (
        (("getlocal 3", "getproperty {pkg:}::[]"),
         "add_i", "add", ("convert_u", "getlex pkg:::var_1590")),
    ),
}
