package bh.platform;

import bh.platform.GameReviewData;

typedef PowerLabel = {
    key:String,
    name:String,
    weaponKey:String
};

/**
 * Live match recorder for Game Review.
 * Relies exclusively on stable/aliased fields and structural reflection (no obfuscated FFDec IDs).
 */
class GameReviewRecorder {
    static inline var INPUT_PRESS_MASK:Int = 0x3FDF;

    public static var lastMatchReview:Null<GameReviewMatch> = null;
    public static var lastReplayPath:Null<String> = null;
    public static var allowReplayRecording:Bool = false;

    static var fold:GameReviewFold = new GameReviewFold();
    static var roster:Array<GameReviewRosterEntry> = [];
    static var rosterByEnt:Map<Int, GameReviewRosterEntry> = new Map();
    static var attackSeqByEnt:Map<Int, Int> = new Map();
    static var throwSeqByEnt:Map<Int, Int> = new Map();

    static var recording:Bool = false;
    static var startTick:Int = -1;
    static var matchMode:String = "STOCK";
    static var matchMap:String = "";
    static var matchIsTeams:Bool = false;
    static var finalized:Null<GameReviewMatch> = null;
    static var savedReplayPath:Null<String> = null;
    static var stageMinX:Float = 0.0;
    static var stageMaxX:Float = 0.0;
    static var stageMaxY:Float = 0.0;
    static var stageBoundsInit:Bool = false;
    static var entStates:Map<Int, {x:Float, y:Float, air:Bool, wall:Bool, swinging:Bool, team:Int}> = new Map();
    static var apiEloByUserId:Map<Int, {elo:Int, peak:Int, tier:String}> = new Map();
    static var apiEloPending:Map<Int, Bool> = new Map();
    static var apiFetchEpoch:Int = 0;

    static var powerIndex:Null<Map<String, {weaponKey:String, slotName:String}>> = null;
    static var powerNameField:Null<String> = null;
    static var powerNameFieldChecked:Bool = false;
    static var sampleUnarmedPower:Null<String> = null;
    static var powerParentItemField:Null<String> = null;
    static var powerParentItemChecked:Bool = false;
    static var powerTargetMethodField:Null<String> = null;
    static var powerTargetMethodChecked:Bool = false;
    static var entIdField:Null<String> = null;
    static var gameStatsField:Null<String> = null;
    static var gameStatsChecked:Bool = false;
    static var combatStateField:Null<String> = null;
    static var combatStateChecked:Bool = false;
    static var costumeToHero:Null<Map<Int, Dynamic>> = null;
    static var heroPortraitSwfField:Null<String> = null;
    static var heroPortraitSwfChecked:Bool = false;

    static final WEAPON_DISPLAY:Map<String, String> = [
        "RocketLance" => "Rocket Lance",
        "Pistol" => "Blasters",
        "Fists" => "Gauntlets",
        "Boots" => "Battle Boots",
        "Hammer" => "Hammer",
        "Sword" => "Sword",
        "Spear" => "Spear",
        "Katar" => "Katar",
        "Axe" => "Axe",
        "Bow" => "Bow",
        "Scythe" => "Scythe",
        "Cannon" => "Cannon",
        "Orb" => "Orb",
        "Greatsword" => "Greatsword",
        "Chakram" => "Chakram",
        "Unarmed" => "Unarmed"
    ];

    static final SLOT_NAMES:Map<Int, String> = [
        1 => "Neutral Light",
        2 => "Side Light",
        3 => "Down Light",
        4 => "Neutral Air",
        5 => "Side Air",
        6 => "Down Air",
        7 => "Side Heavy",
        8 => "Down Heavy",
        9 => "Recovery",
        10 => "Ground Pound",
        11 => "Neutral Heavy"
    ];

    static final GADGET_NAMES:Map<String, String> = [
        "BouncyBomb" => "Bomb",
        "ProximityMine" => "Mine",
        "SpikeBall" => "Spikeball",
        "SidekickSummoner" => "Horn",
        "BubbleBomb" => "Bubble Bomb"
    ];

    /** Pure power-name resolver (testable in Haxe `--interp` without game classes). */
    public static function resolveLabel(
        powerName:String,
        parentItem:String,
        slotIdx:Int,
        isThrow:Bool,
        isAir:Bool
    ):PowerLabel {
        var wk = normalizeWeaponKey(parentItem);
        if (isThrow) {
            if (wk != "" && WEAPON_DISPLAY.exists(wk)) {
                var disp = WEAPON_DISPLAY.get(wk);
                var name = wk == "Unarmed" ? "Item Throw" : (disp + " Throw");
                return {key: wk + "_Throw", name: name, weaponKey: wk == "Unarmed" ? "" : wk};
            }
            if (parentItem != null && GADGET_NAMES.exists(parentItem)) {
                var gName = GADGET_NAMES.get(parentItem) + " Throw";
                return {key: parentItem + "_Throw", name: gName, weaponKey: ""};
            }
            return {key: "Throw", name: "Item Throw", weaponKey: ""};
        }

        if (slotIdx > 0 && SLOT_NAMES.exists(slotIdx)) {
            var sName = SLOT_NAMES.get(slotIdx);
            var disp = weaponDisplay(wk);
            if (disp != "") {
                return {key: wk + "_" + sName, name: disp + " " + sName, weaponKey: wk == "Unarmed" ? "" : wk};
            }
        }

        if (parentItem != null && GADGET_NAMES.exists(parentItem)) {
            var gLabel = GADGET_NAMES.get(parentItem);
            return {key: "Gadget_" + parentItem, name: gLabel, weaponKey: ""};
        }

        var pn = powerName != null ? StringTools.trim(powerName) : "";
        if (pn == "") {
            var disp = weaponDisplay(wk);
            if (disp != "") return {key: wk + "_Attack", name: disp + " Attack", weaponKey: wk == "Unarmed" ? "" : wk};
            return {key: "Unknown", name: "Attack", weaponKey: ""};
        }

        if (pn.indexOf("Clash") == 0) {
            var disp = weaponDisplay(wk);
            if (disp != "") return {key: wk + "_Clash", name: disp + " Clash", weaponKey: wk == "Unarmed" ? "" : wk};
            return {key: "Clash", name: "Clash", weaponKey: ""};
        }

        // Heuristic parsing of standard Brawlhalla power names (e.g. HammerNair, RocketLanceSsig, SwordDlight)
        var lower = pn.toLowerCase();
        var suffixes:Array<{suf:String, label:String}> = [
            {suf: "nlight", label: "Neutral Light"},
            {suf: "slight", label: "Side Light"},
            {suf: "dlight", label: "Down Light"},
            {suf: "nair", label: "Neutral Air"},
            {suf: "sair", label: "Side Air"},
            {suf: "dair", label: "Down Air"},
            {suf: "nsig", label: "Neutral Heavy"},
            {suf: "ssig", label: "Side Heavy"},
            {suf: "dsig", label: "Down Heavy"},
            {suf: "nheavy", label: "Neutral Heavy"},
            {suf: "sheavy", label: "Side Heavy"},
            {suf: "dheavy", label: "Down Heavy"},
            {suf: "recovery", label: "Recovery"},
            {suf: "groundpound", label: "Ground Pound"},
            {suf: "gp", label: "Ground Pound"}
        ];
        for (item in suffixes) {
            if (StringTools.endsWith(lower, item.suf) && lower.length > item.suf.length) {
                var prefix = pn.substr(0, pn.length - item.suf.length);
                var pwk = normalizeWeaponKey(prefix);
                if (pwk == "" && wk != "") pwk = wk;
                var disp = weaponDisplay(pwk);
                if (disp != "") {
                    return {key: pwk + "_" + item.label, name: disp + " " + item.label, weaponKey: pwk == "Unarmed" ? "" : pwk};
                }
            }
        }

        var fallbackDisp = weaponDisplay(wk);
        if (fallbackDisp != "") {
            var moveGuess = isAir ? "Air Attack" : "Attack";
            return {key: wk + "_" + pn, name: fallbackDisp + " " + moveGuess, weaponKey: wk == "Unarmed" ? "" : wk};
        }
        return {key: pn, name: pn, weaponKey: ""};
    }

    public static function weaponDisplay(weaponKey:String):String {
        if (weaponKey == null || weaponKey == "") return "";
        if (WEAPON_DISPLAY.exists(weaponKey)) return WEAPON_DISPLAY.get(weaponKey);
        return weaponKey;
    }

    static function normalizeWeaponKey(raw:String):String {
        if (raw == null || raw == "") return "";
        var s = StringTools.trim(raw);
        if (WEAPON_DISPLAY.exists(s)) return s;
        var low = s.toLowerCase();
        for (k in WEAPON_DISPLAY.keys()) {
            if (k.toLowerCase() == low) return k;
        }
        if (low == "lance") return "RocketLance";
        if (low == "blasters") return "Pistol";
        if (low == "gauntlets") return "Fists";
        if (low == "boots" || low == "battleboots") return "Boots";
        if (low == "katars") return "Katar";
        return "";
    }

    #if !eval
    static function ensurePowerIndex():Void {
        if (powerIndex != null) return;
        var idx = new Map<String, {weaponKey:String, slotName:String}>();
        try {
            var items:Dynamic = ItemType.gItemTypesByID;
            if (items != null) {
                var len = port.runtime.As3.toInt(items.length);
                for (i in 0...len) {
                    var it:Dynamic = port.runtime.As3.index(items, i);
                    if (it == null) continue;
                    var isWeapon = port.runtime.As3.toBool(it.mbWeapon);
                    var isUnarmed = (it == ItemType.UNARMED_STANCE) || Std.string(it.mItemName) == "Unarmed";
                    if (!isWeapon && !isUnarmed) continue;
                    var baseW = isUnarmed ? "Unarmed" : Std.string(it.mBaseWeapon != null && it.mBaseWeapon != "" ? it.mBaseWeapon : it.mItemName);
                    var wk = normalizeWeaponKey(baseW);
                    if (wk == "") wk = baseW;
                    var plist:Dynamic = it.mPowerList;
                    if (plist == null) continue;
                    var plen = port.runtime.As3.toInt(plist.length);
                    for (slot in 1...12) {
                        if (slot >= plen) break;
                        var pName:Dynamic = port.runtime.As3.index(plist, slot);
                        if (pName == null) continue;
                        var ps = StringTools.trim(Std.string(pName));
                        if (ps == "" || !SLOT_NAMES.exists(slot)) continue;
                        idx.set(ps, {weaponKey: wk, slotName: SLOT_NAMES.get(slot)});
                        detectPowerNameField(ps);
                        if (isUnarmed && sampleUnarmedPower == null) sampleUnarmedPower = ps;
                    }
                }
            }
        } catch (_:Dynamic) {}

        var cMap = new Map<Int, Dynamic>();
        try {
            var heroes:Dynamic = HeroType.gHeroTypesList;
            if (heroes != null) {
                var hlen = port.runtime.As3.toInt(heroes.length);
                for (i in 0...hlen) {
                    var h:Dynamic = port.runtime.As3.index(heroes, i);
                    if (h == null) continue;
                    var w1 = normalizeWeaponKey(Std.string(h.mBaseWeapon1));
                    var w2 = normalizeWeaponKey(Std.string(h.mBaseWeapon2));
                    registerSig(idx, h.mSpecialPower1, w1, "Neutral Heavy");
                    registerSig(idx, h.mSpecialPower1_Forward, w1, "Side Heavy");
                    registerSig(idx, h.mSpecialPower1_Down, w1, "Down Heavy");
                    registerSig(idx, h.mSpecialPower2, w2, "Neutral Heavy");
                    registerSig(idx, h.mSpecialPower2_Forward, w2, "Side Heavy");
                    registerSig(idx, h.mSpecialPower2_Down, w2, "Down Heavy");

                    var costumes:Dynamic = h.mCostumes;
                    if (costumes != null) {
                        var clen = port.runtime.As3.toInt(costumes.length);
                        for (j in 0...clen) {
                            var c:Dynamic = port.runtime.As3.index(costumes, j);
                            if (c != null) {
                                var cid = port.runtime.As3.toInt(c.mCostumeID);
                                if (cid > 0) cMap.set(cid, h);
                            }
                        }
                    }
                }
            }
        } catch (_:Dynamic) {}

        if (idx.iterator().hasNext()) powerIndex = idx;
        if (cMap.iterator().hasNext()) costumeToHero = cMap;
    }

    static function registerSig(
        idx:Map<String, {weaponKey:String, slotName:String}>,
        pName:Dynamic,
        wk:String,
        slotName:String
    ):Void {
        if (pName == null || wk == "") return;
        var s = StringTools.trim(Std.string(pName));
        if (s != "") idx.set(s, {weaponKey: wk, slotName: slotName});
    }

    static function detectPowerNameField(sampleName:String):Void {
        if (powerNameFieldChecked || sampleName == null || sampleName == "") return;
        try {
            var pt:Dynamic = PowerType.GetPowerByName(sampleName);
            if (pt == null) return;
            powerNameFieldChecked = true;
            var cls = Type.getClass(pt);
            var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(pt);
            for (f in fields) {
                var val:Dynamic = Reflect.field(pt, f);
                if (Std.isOfType(val, String) && (val : String) == sampleName) {
                    powerNameField = f;
                    return;
                }
            }
        } catch (_:Dynamic) {}
    }

    static function readPowerName(power:Dynamic):String {
        if (power == null) return "";
        if (powerNameField != null) {
            try {
                var val:Dynamic = Reflect.field(power, powerNameField);
                if (Std.isOfType(val, String)) return (val : String);
            } catch (_:Dynamic) {}
        }
        return power.powerName != null && Std.isOfType(power.powerName, String) ? Std.string(power.powerName) : "";
    }

    static function rootOriginPower(power:Dynamic):Dynamic {
        var cur = power;
        for (_ in 0...4) {
            if (cur == null) break;
            var orig:Dynamic = cur.mOriginPower;
            if (orig == null) break;
            var os = StringTools.trim(Std.string(orig));
            if (os == "" || os == "VARIABLE") break;
            try {
                var next:Dynamic = PowerType.GetPowerByName(os);
                if (next == null || next == cur) break;
                cur = next;
            } catch (_:Dynamic) {
                break;
            }
        }
        return cur;
    }

    static function detectPowerExtraFields():Void {
        if (powerTargetMethodChecked && powerParentItemChecked) return;
        if (!powerTargetMethodChecked) {
            powerTargetMethodChecked = true;
            try {
                // In PowerType XML parsing, Taunt/TauntRelease always sets TargetMethod = 12.
                var pt:Dynamic = PowerType.GetPowerByName("TauntThumbsUp");
                if (pt == null) pt = PowerType.GetPowerByName("TauntFacepalm");
                var base:Dynamic = sampleUnarmedPower != null
                    ? PowerType.GetPowerByName(sampleUnarmedPower)
                    : PowerType.GetPowerByName("BaseLight");
                if (pt != null) {
                    var cls = Type.getClass(pt);
                    var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(pt);
                    for (f in fields) {
                        var v:Dynamic = Reflect.field(pt, f);
                        if (Std.isOfType(v, Int) && port.runtime.As3.toInt(v) == 12) {
                            var bv:Dynamic = base != null ? Reflect.field(base, f) : null;
                            if (bv == null || port.runtime.As3.toInt(bv) != 12) {
                                powerTargetMethodField = f;
                                break;
                            }
                        }
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (!powerParentItemChecked) {
            powerParentItemChecked = true;
            try {
                var pt2:Dynamic = sampleUnarmedPower != null
                    ? PowerType.GetPowerByName(sampleUnarmedPower)
                    : PowerType.GetPowerByName("SwordNeutralLight");
                if (pt2 != null) {
                    var cls = Type.getClass(pt2);
                    var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(pt2);
                    for (f in fields) {
                        var v:Dynamic = Reflect.field(pt2, f);
                        if (Std.isOfType(v, String) && ((v : String) == "Unarmed" || (v : String) == "Sword")) {
                            powerParentItemField = f;
                            break;
                        }
                    }
                }
            } catch (_:Dynamic) {}
        }
    }

    static function isThrowPower(power:Dynamic, root:Dynamic):Bool {
        if (power == null) return false;
        detectPowerExtraFields();
        if (powerTargetMethodField != null) {
            try {
                if (port.runtime.As3.toInt(Reflect.field(power, powerTargetMethodField)) == 11) return true;
                if (root != null && port.runtime.As3.toInt(Reflect.field(root, powerTargetMethodField)) == 11) return true;
            } catch (_:Dynamic) {}
        }
        if (port.runtime.As3.toInt(power.targetMethod) == 11) return true;
        if (root != null && port.runtime.As3.toInt(root.targetMethod) == 11) return true;
        var pn = readPowerName(root != null ? root : power);
        if (StringTools.startsWith(pn, "Thrown")) return true;
        return port.runtime.As3.toBool(power.mbOriginatesFromThrownItem)
            || (root != null && port.runtime.As3.toBool(root.mbOriginatesFromThrownItem));
    }

    static function isTauntPower(power:Dynamic):Bool {
        if (power == null) return false;
        detectPowerExtraFields();
        if (powerTargetMethodField != null) {
            try {
                if (port.runtime.As3.toInt(Reflect.field(power, powerTargetMethodField)) == 12) return true;
            } catch (_:Dynamic) {}
        }
        var pn = readPowerName(power);
        if (StringTools.startsWith(pn, "Taunt")) return true;
        return port.runtime.As3.toBool(power.mbIsTaunt);
    }

    static function resolvePowerType(power:Dynamic, slotIdx:Int = 0):PowerLabel {
        if (power == null) return {key: "Unknown", name: "Attack", weaponKey: ""};
        ensurePowerIndex();
        detectPowerExtraFields();
        var root = rootOriginPower(power);
        var pName = readPowerName(root);
        if (pName == "") pName = readPowerName(power);
        var parentItem = "";
        if (powerParentItemField != null) {
            try {
                var pv:Dynamic = Reflect.field(root, powerParentItemField);
                if (Std.isOfType(pv, String)) parentItem = (pv : String);
            } catch (_:Dynamic) {}
        }
        if (parentItem == "" && root.parentItem != null && Std.isOfType(root.parentItem, String)) {
            parentItem = Std.string(root.parentItem);
        }
        var isThrow = isThrowPower(power, root);
        var isAir = port.runtime.As3.toBool(root.mbAirPower);

        if (!isThrow && powerIndex != null && pName != "") {
            var hit = powerIndex.get(pName);
            if (hit == null) {
                var directName = readPowerName(power);
                if (directName != "") hit = powerIndex.get(directName);
            }
            if (hit != null) {
                var disp = weaponDisplay(hit.weaponKey);
                var wkOut = hit.weaponKey == "Unarmed" ? "" : hit.weaponKey;
                return {
                    key: hit.weaponKey + "_" + hit.slotName,
                    name: disp + " " + hit.slotName,
                    weaponKey: wkOut
                };
            }
        }
        return resolveLabel(pName, parentItem, slotIdx, isThrow, isAir);
    }

    public static function isRecordableCore(core:Dynamic):Bool {
        if (core == null) return false;
        if (OnlineTraining.active) return false;
        var state = port.runtime.As3.toUInt(core.mGameState);
        if (allowReplayRecording) return (state & 32768) == 0;
        // 32768 = Training, 1024|2048|8192 = Replay playback
        if ((state & (32768 | 1024 | 2048 | 8192)) != 0) return false;
        return true;
    }

    public static function onMatchStart():Void {
        fold.reset();
        roster = [];
        rosterByEnt = new Map();
        attackSeqByEnt = new Map();
        throwSeqByEnt = new Map();
        recording = false;
        startTick = -1;
        matchMode = "STOCK";
        matchMap = "";
        matchIsTeams = false;
        finalized = null;
        savedReplayPath = null;
        stageBoundsInit = false;
        stageMinX = 0.0;
        stageMaxX = 0.0;
        stageMaxY = 0.0;
        entStates = new Map();
        apiEloByUserId = new Map();
        apiEloPending = new Map();
        apiFetchEpoch++;
    }

    static function readEntityPos(ent:Dynamic):{x:Float, y:Float} {
        var px = 0.0;
        var py = 0.0;
        try px = port.runtime.As3.toFloat(ent.get_mPhysPosX()) catch (_:Dynamic) {}
        try py = port.runtime.As3.toFloat(ent.get_mPhysPosY()) catch (_:Dynamic) {}
        return {x: px, y: py};
    }

    static function isOffStagePos(px:Float, py:Float, air:Bool, wall:Bool):Bool {
        if (wall) return true;
        if (!air || !stageBoundsInit) return false;
        return px < stageMinX - 80.0 || px > stageMaxX + 80.0 || py > stageMaxY + 60.0;
    }

    static function hasNearbyThreat(entId:Int, px:Float, py:Float):Bool {
        var me = rosterByEnt.get(entId);
        var myTeam = me != null ? me.team : 0;
        for (oid => st in entStates) {
            if (oid == entId) continue;
            if (matchIsTeams && myTeam != 0 && st.team == myTeam) continue;
            var dx = st.x - px;
            var dy = st.y - py;
            var d2 = dx * dx + dy * dy;
            if (d2 <= 300.0 * 300.0 || (st.swinging && d2 <= 580.0 * 580.0)) return true;
        }
        return false;
    }

    static function resolveEntId(core:Dynamic, ent:Dynamic):Int {
        if (ent == null) return 0;
        try {
            if (Std.isOfType(ent.mEntID, Int)) {
                var direct = port.runtime.As3.toInt(ent.mEntID);
                if (direct > 0) return direct;
            }
        } catch (_:Dynamic) {}
        if (entIdField != null) {
            try {
                var v:Dynamic = Reflect.field(ent, entIdField);
                if (Std.isOfType(v, Int)) {
                    var id = port.runtime.As3.toInt(v);
                    if (id > 0) return id;
                }
            } catch (_:Dynamic) {}
        }
        try {
            var c:Dynamic = core != null ? core : ent.owner;
            if (c != null && c.mEntitiesHash != null) {
                var imap:haxe.ds.IntMap<Dynamic> = cast c.mEntitiesHash;
                for (k in imap.keys()) {
                    if (imap.get(k) == ent && k > 0) {
                        if (entIdField == null) {
                            var cls = Type.getClass(ent);
                            var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                            for (f in fields) {
                                var fv:Dynamic = Reflect.field(ent, f);
                                if (Std.isOfType(fv, Int) && port.runtime.As3.toInt(fv) == k) {
                                    entIdField = f;
                                    break;
                                }
                            }
                        }
                        return k;
                    }
                }
            }
        } catch (_:Dynamic) {}
        return 0;
    }

    static function hasGameStats(ent:Dynamic):Bool {
        if (ent == null) return false;
        try {
            if (ent.mGameStats != null) return true;
        } catch (_:Dynamic) {}
        if (!gameStatsChecked) {
            gameStatsChecked = true;
            try {
                var cls = Type.getClass(ent);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                for (f in fields) {
                    var v:Dynamic = Reflect.field(ent, f);
                    if (v != null && Std.isOfType(v, GameStats)) {
                        gameStatsField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (gameStatsField != null) {
            try {
                if (Reflect.field(ent, gameStatsField) != null) return true;
            } catch (_:Dynamic) {}
        }
        return ent.mPlayerInput != null;
    }

    static function isSwinging(ent:Dynamic):Bool {
        if (ent == null) return false;
        if (!combatStateChecked) {
            combatStateChecked = true;
            try {
                var cls = Type.getClass(ent);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
                for (f in fields) {
                    var v:Dynamic = Reflect.field(ent, f);
                    if (v != null && Std.isOfType(v, CombatState)) {
                        combatStateField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (combatStateField != null) {
            try {
                var cs:Dynamic = Reflect.field(ent, combatStateField);
                return cs != null && cs.mActivePower != null;
            } catch (_:Dynamic) {}
        }
        try {
            return ent.mCombatState != null && ent.mCombatState.mActivePower != null;
        } catch (_:Dynamic) {}
        return false;
    }

    static function isActiveEntity(ent:Dynamic):Bool {
        if (ent == null) return false;
        try {
            var nf = port.runtime.As3.toUInt(ent.mEntState);
            if (nf <= 10) return nf == 0 || nf == 5 || nf == 6;
        } catch (_:Dynamic) {}
        return true;
    }

    public static function onSimTick(core:Dynamic, tickTime:UInt):Void {
        if (!isRecordableCore(core)) return;
        var t = port.runtime.As3.toInt(tickTime);
        if (!recording) {
            recording = true;
            startTick = t;
            captureMatchMeta(core);
        }

        var ents:Dynamic = core.mEntities;
        if (ents == null) return;
        var len = port.runtime.As3.toInt(ents.length);
        var activeMask = 0;
        var airMask = 0;
        var wallMask = 0;

        for (i in 0...len) {
            var ent:Dynamic = port.runtime.As3.index(ents, i);
            if (!hasGameStats(ent)) continue;
            var entId = resolveEntId(core, ent);
            if (entId <= 0) continue;

            if (!rosterByEnt.exists(entId)) {
                addRosterEntity(core, ent, entId);
            }
            var slot = fold.slotFor(entId);
            if (slot < 0) continue;
            var bit = 1 << slot;
            if (isActiveEntity(ent)) {
                activeMask |= bit;
                var air = port.runtime.As3.toBool(ent.mbAirborne());
                var wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0;
                if (air) airMask |= bit;
                if (wall) wallMask |= bit;

                var pos = readEntityPos(ent);
                if (!air && !wall && (pos.x != 0.0 || pos.y != 0.0)) {
                    if (!stageBoundsInit) {
                        stageBoundsInit = true;
                        stageMinX = pos.x;
                        stageMaxX = pos.x;
                        stageMaxY = pos.y;
                    } else {
                        if (pos.x < stageMinX) stageMinX = pos.x;
                        if (pos.x > stageMaxX) stageMaxX = pos.x;
                        if (pos.y > stageMaxY) stageMaxY = pos.y;
                    }
                }
                var swinging = isSwinging(ent);
                var rEntry = rosterByEnt.get(entId);
                entStates.set(entId, {
                    x: pos.x,
                    y: pos.y,
                    air: air,
                    wall: wall,
                    swinging: swinging,
                    team: rEntry != null ? rEntry.team : 0
                });
            } else {
                entStates.remove(entId);
            }

            try {
                if (ent.mPlayerInput != null) {
                    var prevMask = t >= 16
                        ? (port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(port.runtime.As3.toUInt(t - 16))) & INPUT_PRESS_MASK)
                        : 0;
                    var curMask = port.runtime.As3.toInt(ent.mPlayerInput.FindInputStateForTime(tickTime)) & INPUT_PRESS_MASK;
                    var cnt = GameReviewData.popcount(curMask & (~prevMask));
                    if (cnt > 0) fold.recordInputPresses(t, entId, cnt);
                }
            } catch (_:Dynamic) {}
        }
        fold.recordTick(t, activeMask, airMask, wallMask);
    }

    static function captureMatchMeta(core:Dynamic):Void {
        try {
            var gs:Dynamic = core.mGameSettings;
            if (gs != null) {
                if (gs.mScoringType != null && gs.mScoringType.mScoringName != null) {
                    matchMode = StringTools.trim(Std.string(gs.mScoringType.mScoringName)).toUpperCase();
                }
                matchIsTeams = (port.runtime.As3.toUInt(gs.mFlags) & 1) != 0;
            }
        } catch (_:Dynamic) {}
        try {
            var lid = port.runtime.As3.toInt(core.mLevelID);
            if (LevelType.gLevelById != null && lid > 0) {
                var lvl:Dynamic = port.runtime.As3.index(LevelType.gLevelById, lid);
                if (lvl != null) {
                    var nm = lvl.mShortenedDisplayName != null ? Std.string(lvl.mShortenedDisplayName) : "";
                    if (nm == "" && lvl.mDisplayName != null) nm = Std.string(lvl.mDisplayName);
                    matchMap = nm;
                }
            }
        } catch (_:Dynamic) {}
    }

    static function addRosterEntity(core:Dynamic, ent:Dynamic, entId:Int):Void {
        ensurePowerIndex();
        var userId = port.runtime.As3.toInt(ent.mUncappedVelocityY);
        var team = port.runtime.As3.toInt(ent.mTeam);
        var isLocal = (ent == core.mClientEnt) || (entId > 0 && core.mClientEnt != null && ent == core.mClientEnt);
        var name = extractCharName(ent);
        if (name == "") {
            try {
                if (ent.mBotDisplayName != null && Std.string(ent.mBotDisplayName) != "") {
                    name = Std.string(ent.mBotDisplayName);
                }
            } catch (_:Dynamic) {}
        }
        if (name == "") name = "Player " + entId;

        var hero:Dynamic = resolveHeroForEntity(ent);
        var legendId = 0;
        var legendName = "";
        var portrait = "";
        var portraitFile = "";
        if (hero != null) {
            try legendName = hero.mDisplayName != null ? Std.string(hero.mDisplayName) : "" catch (_:Dynamic) {}
            try portrait = hero.mPortrait != null ? Std.string(hero.mPortrait) : "" catch (_:Dynamic) {}
            portraitFile = findSwfField(hero);
            legendId = findHeroId(hero);
        }

        var entry:GameReviewRosterEntry = {
            entId: entId,
            userId: userId,
            name: name,
            team: team,
            isLocal: isLocal,
            legendId: legendId,
            legendName: legendName,
            portrait: portrait,
            portraitFile: portraitFile
        };
        roster.push(entry);
        rosterByEnt.set(entId, entry);
        fold.slotFor(entId);
        if (userId > 0) fetchPlayerApiElo(userId);
    }

    static function resolveHeroForEntity(ent:Dynamic):Dynamic {
        try {
            var costume:Dynamic = ent.mCosmetic_RotationOffsetY;
            if (costume != null && costumeToHero != null) {
                var cid = port.runtime.As3.toInt(costume.mCostumeID);
                if (costumeToHero.exists(cid)) return costumeToHero.get(cid);
            }
        } catch (_:Dynamic) {}
        // Structural reflection fallback: look for an instance field with mDisplayName and mPortrait
        try {
            var cls = Type.getClass(ent);
            var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(ent);
            for (f in fields) {
                var v:Dynamic = Reflect.field(ent, f);
                if (v == null || Reflect.isFunction(v)) continue;
                if (Reflect.field(v, "mDisplayName") != null && Reflect.field(v, "mPortrait") != null) {
                    return v;
                }
            }
        } catch (_:Dynamic) {}
        return null;
    }

    static function findHeroId(hero:Dynamic):Int {
        try {
            var arr:Dynamic = HeroType.gHeroTypesByID;
            if (arr != null) {
                var len = port.runtime.As3.toInt(arr.length);
                for (i in 0...len) {
                    if (port.runtime.As3.index(arr, i) == hero) return i;
                }
            }
        } catch (_:Dynamic) {}
        return 0;
    }

    static function findSwfField(hero:Dynamic):String {
        if (hero == null) return "";
        if (!heroPortraitSwfChecked) {
            heroPortraitSwfChecked = true;
            try {
                var cls = Type.getClass(hero);
                var fields = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(hero);
                for (f in fields) {
                    var val:Dynamic = Reflect.field(hero, f);
                    if (Std.isOfType(val, String) && StringTools.endsWith((val : String).toLowerCase(), ".swf")) {
                        heroPortraitSwfField = f;
                        break;
                    }
                }
            } catch (_:Dynamic) {}
        }
        if (heroPortraitSwfField != null) {
            var v:Dynamic = Reflect.field(hero, heroPortraitSwfField);
            if (v != null) return Std.string(v);
        }
        return "";
    }

    static function extractCharName(obj:Dynamic):String {
        if (obj == null) return "";
        try {
            var cls = Type.getClass(obj);
            var names = cls != null ? Type.getInstanceFields(cls) : Reflect.fields(obj);
            for (name in names) {
                if (name == "clanName") continue;
                var val:Dynamic = Reflect.field(obj, name);
                if (val == null || Reflect.isFunction(val)) continue;
                var raw:Dynamic = Reflect.field(val, "mCharName");
                if (raw != null) {
                    var s = StringTools.trim(Std.string(raw));
                    if (s != "") return s;
                }
            }
        } catch (_:Dynamic) {}
        return "";
    }

    public static function onRollback(core:Dynamic, rollbackTick:UInt):Void {
        if (!recording || !isRecordableCore(core)) return;
        fold.rollback(port.runtime.As3.toInt(rollbackTick));
    }

    public static function onDodge(ent:Dynamic, tickTime:UInt, dirMask:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        var air = false;
        try air = port.runtime.As3.toBool(ent.mbAirborne()) catch (_:Dynamic) {}
        var wall = false;
        try wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0 catch (_:Dynamic) {}
        var pos = readEntityPos(ent);
        var off = isOffStagePos(pos.x, pos.y, air, wall);
        var thr = hasNearbyThreat(entId, pos.x, pos.y);
        fold.recordDodge(
            port.runtime.As3.toInt(tickTime),
            entId,
            port.runtime.As3.toInt(dirMask),
            air,
            Math.round(pos.x),
            Math.round(pos.y),
            off,
            thr
        );
    }

    public static function onDash(ent:Dynamic, tickTime:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        fold.recordDash(port.runtime.As3.toInt(tickTime), entId);
    }

    public static function onJump(ent:Dynamic, tickTime:UInt):Void {
        if (!recording || ent == null || !isRecordableCore(ent.owner)) return;
        var entId = resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;
        fold.recordJump(port.runtime.As3.toInt(tickTime), entId);
    }

    public static function onClash(core:Dynamic, tickTime:UInt, entA:Dynamic, entB:Dynamic):Void {
        if (!recording || !isRecordableCore(core) || entA == null || entB == null) return;
        var idA = resolveEntId(core, entA);
        var idB = resolveEntId(core, entB);
        if (!rosterByEnt.exists(idA) || !rosterByEnt.exists(idB) || idA == idB) return;
        fold.recordClash(port.runtime.As3.toInt(tickTime), idA, idB);
    }

    public static function onPowerUsed(ent:Dynamic, tickTime:UInt, powerType:Dynamic, slotIdx:UInt = 0):Void {
        if (!recording || ent == null || powerType == null || !isRecordableCore(ent.owner)) return;
        if (isTauntPower(powerType) || isThrowPower(powerType, null)) return;
        var entId = resolveEntId(ent.owner, ent);
        if (!rosterByEnt.exists(entId)) return;

        var seq = (attackSeqByEnt.exists(entId) ? attackSeqByEnt.get(entId) : 0) + 1;
        attackSeqByEnt.set(entId, seq);

        var info = resolvePowerType(powerType, port.runtime.As3.toInt(slotIdx));
        var air = false;
        try air = port.runtime.As3.toBool(ent.mbAirborne()) catch (_:Dynamic) {}
        var wall = false;
        try wall = port.runtime.As3.toUInt(ent.mWallSliding) != 0 catch (_:Dynamic) {}
        var pos = readEntityPos(ent);
        var off = isOffStagePos(pos.x, pos.y, air, wall);
        var thr = hasNearbyThreat(entId, pos.x, pos.y);
        fold.recordPowerUse(
            port.runtime.As3.toInt(tickTime), entId, info.key, info.name, info.weaponKey, seq, false,
            Math.round(pos.x), Math.round(pos.y), off, thr
        );
    }

    public static function onThrowUsed(core:Dynamic, tickTime:UInt, entIdRaw:UInt, itemType:Dynamic):Void {
        if (!recording || !isRecordableCore(core)) return;
        var entId = port.runtime.As3.toInt(entIdRaw);
        if (!rosterByEnt.exists(entId)) return;

        var seq = (throwSeqByEnt.exists(entId) ? throwSeqByEnt.get(entId) : 0) + 1;
        throwSeqByEnt.set(entId, seq);

        var parentItem = "";
        if (itemType != null) {
            try {
                if (itemType.mBaseWeapon != null && Std.string(itemType.mBaseWeapon) != "") {
                    parentItem = Std.string(itemType.mBaseWeapon);
                } else if (itemType.mItemName != null) {
                    parentItem = Std.string(itemType.mItemName);
                }
            } catch (_:Dynamic) {}
        }
        var info = resolveLabel("", parentItem, 0, true, false);
        var st = entStates.get(entId);
        var px = st != null ? st.x : 0.0;
        var py = st != null ? st.y : 0.0;
        var off = st != null ? isOffStagePos(px, py, st.air, st.wall) : false;
        var thr = st != null ? hasNearbyThreat(entId, px, py) : false;
        fold.recordPowerUse(
            port.runtime.As3.toInt(tickTime), entId, info.key, info.name, info.weaponKey, seq, true,
            Math.round(px), Math.round(py), off, thr
        );
    }

    public static function onDamage(
        tickTime:UInt,
        attacker:Dynamic,
        victim:Dynamic,
        damage:Float,
        powerType:Dynamic,
        originPower:Dynamic = null
    ):Void {
        if (!recording || attacker == null || victim == null || damage <= 0) return;
        if (!isRecordableCore(attacker.owner)) return;

        var atkId = resolveEntId(attacker.owner, attacker);
        var vicId = resolveEntId(victim.owner, victim);
        if (!rosterByEnt.exists(atkId) || !rosterByEnt.exists(vicId)) return;

        var wasStunned = false;
        try wasStunned = port.runtime.As3.toBool(victim.mbStunned()) catch (_:Dynamic) {}

        var effPower = powerType;
        if (originPower != null && effPower != null) {
            var pName = readPowerName(effPower);
            if (pName.indexOf("Clash") == 0) {
                effPower = originPower;
            }
        }
        var info = resolvePowerType(effPower, 0);
        var isThrow = isThrowPower(effPower, null);
        var seq = isThrow
            ? (throwSeqByEnt.exists(atkId) ? throwSeqByEnt.get(atkId) : 0)
            : (attackSeqByEnt.exists(atkId) ? attackSeqByEnt.get(atkId) : 0);

        var vAir = false;
        try vAir = port.runtime.As3.toBool(victim.mbAirborne()) catch (_:Dynamic) {}
        var vWall = false;
        try vWall = port.runtime.As3.toUInt(victim.mWallSliding) != 0 catch (_:Dynamic) {}
        var vPos = readEntityPos(victim);
        var vOff = isOffStagePos(vPos.x, vPos.y, vAir, vWall);

        fold.recordHit(
            port.runtime.As3.toInt(tickTime),
            atkId,
            vicId,
            damage,
            wasStunned,
            info.key,
            info.name,
            info.weaponKey,
            seq,
            isThrow,
            Math.round(vPos.x),
            Math.round(vPos.y),
            vOff
        );
    }

    public static function onKill(victim:Dynamic, killer:Dynamic, tickTime:UInt):Void {
        if (!recording || victim == null || !isRecordableCore(victim.owner)) return;
        var vicId = resolveEntId(victim.owner, victim);
        if (!rosterByEnt.exists(vicId)) return;
        var killerId = killer != null ? resolveEntId(killer.owner, killer) : 0;
        var vPos = readEntityPos(victim);
        fold.recordKill(port.runtime.As3.toInt(tickTime), vicId, killerId, Math.round(vPos.x), Math.round(vPos.y), true);
    }

    static function findRosterForScorecard(sc:Dynamic, idx:Int, totalCards:Int):Null<GameReviewRosterEntry> {
        try {
            if (Std.isOfType(sc.mEntID, Int)) {
                var eid = port.runtime.As3.toInt(sc.mEntID);
                if (eid > 0 && rosterByEnt.exists(eid)) return rosterByEnt.get(eid);
            }
        } catch (_:Dynamic) {}
        var uid = 0;
        try uid = port.runtime.As3.toInt(sc.mUncappedVelocityY) catch (_:Dynamic) {}
        if (uid > 0) {
            for (r in roster) if (r.userId == uid) return r;
        }
        var nm = extractCharName(sc);
        if (nm != "") {
            for (r in roster) if (r.name == nm) return r;
        }
        if (totalCards == roster.length && idx >= 0 && idx < roster.length) return roster[idx];
        return null;
    }

    static function fetchPlayerApiElo(userId:Int):Void {
        if (userId <= 0 || apiEloByUserId.exists(userId) || apiEloPending.exists(userId)) return;
        apiEloPending.set(userId, true);
        var epoch = apiFetchEpoch;
        var line = new RankedLine();
        line.userId = userId;
        RankedStats.fetch(line, function():Void {
            if (epoch != apiFetchEpoch) return;
            apiEloPending.remove(userId);
            if (line.elo <= 0 && line.peak <= 0) return;
            var tier = line.tierStar() > 0 ? RankedStats.tierLabel(line.tierStar()) : "";
            apiEloByUserId.set(userId, {elo: line.elo, peak: line.peak, tier: tier});
            if (finalized != null && applyApiElos(finalized) && savedReplayPath != null && savedReplayPath != "") {
                GameReviewStore.save(savedReplayPath, finalized);
            }
        });
    }

    static function applyApiElos(m:Null<GameReviewMatch>):Bool {
        if (m == null) return false;
        var changed = false;
        for (p in m.players) {
            var info = apiEloByUserId.get(p.userId);
            if (info == null) continue;
            if (p.apiElo != info.elo || p.apiPeakElo != info.peak || p.apiTier != info.tier) {
                p.apiElo = info.elo;
                p.apiPeakElo = info.peak;
                p.apiTier = info.tier;
                changed = true;
            }
        }
        return changed;
    }

    public static function finalize(core:Dynamic = null, scorecards:Dynamic = null):Null<GameReviewMatch> {
        if (finalized != null) return finalized;
        if (!recording || roster.length < 2) {
            Platform.log("game review finalize skipped (recording=" + recording + ", roster=" + roster.length + ")");
            return null;
        }

        if (scorecards != null) {
            try {
                var len = port.runtime.As3.toInt(scorecards.length);
                for (i in 0...len) {
                    var sc:Dynamic = port.runtime.As3.index(scorecards, i);
                    if (sc == null) continue;
                    var entry = findRosterForScorecard(sc, i, len);
                    if (entry == null) continue;
                    var uid = port.runtime.As3.toInt(sc.mUncappedVelocityY);
                    if (uid > 0 && entry.userId <= 0) entry.userId = uid;
                    var nm = extractCharName(sc);
                    if (nm != "") entry.name = nm;
                    if (core != null && port.runtime.As3.toInt(core.mUncappedVelocityY) > 0
                        && entry.userId == port.runtime.As3.toInt(core.mUncappedVelocityY)) {
                        entry.isLocal = true;
                    }
                }
            } catch (_:Dynamic) {}
        }

        for (e in roster) {
            if (e.userId > 0) fetchPlayerApiElo(e.userId);
        }

        finalized = fold.build(matchMode, matchMap, matchIsTeams, roster, startTick);
        applyApiElos(finalized);
        lastMatchReview = finalized;
        Platform.log("game review finalized (" + roster.length + " players, " + finalized.events.length + " events)");
        if (savedReplayPath != null && savedReplayPath != "") {
            finalized.replayFile = haxe.io.Path.withoutDirectory(savedReplayPath);
            var ok = GameReviewStore.save(savedReplayPath, finalized);
            Platform.log("game review sidecar save (" + (ok ? "ok" : "FAILED") + "): " + finalized.replayFile);
        }
        return finalized;
    }

    public static function onReplaySaved(replayPath:String):Void {
        if (replayPath == null || replayPath == "") return;
        savedReplayPath = replayPath;
        lastReplayPath = replayPath;
        if (finalized == null) finalize();
        if (finalized != null) {
            finalized.replayFile = haxe.io.Path.withoutDirectory(replayPath);
            var ok = GameReviewStore.save(replayPath, finalized);
            Platform.log("game review sidecar save on replay (" + (ok ? "ok" : "FAILED") + "): " + finalized.replayFile);
        }
    }
    #end
}
