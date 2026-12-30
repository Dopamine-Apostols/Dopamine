package bh.platform;

import bh.platform.GameReviewRecorder;

/**
 * Weapon/power label resolution and runtime PowerType/ItemType indexing for Game Review.
 * Pure `resolveLabel` / `weaponDisplay` run under `--interp`; runtime reflection is `#if !eval`.
 */
class GameReviewPowerLabels {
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

    #if !eval
    public static var costumeToHero:Null<Map<Int, Dynamic>> = null;
    static var powerIndex:Null<Map<String, {weaponKey:String, slotName:String}>> = null;
    static var powerNameField:Null<String> = null;
    static var powerNameFieldChecked:Bool = false;
    static var sampleUnarmedPower:Null<String> = null;
    static var powerParentItemField:Null<String> = null;
    static var powerParentItemChecked:Bool = false;
    static var powerTargetMethodField:Null<String> = null;
    static var powerTargetMethodChecked:Bool = false;
    #end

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

    public static function normalizeWeaponKey(raw:String):String {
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
    public static function ensurePowerIndex():Void {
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

    public static function readPowerName(power:Dynamic):String {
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

    static var throwCache:haxe.ds.ObjectMap<Dynamic, Bool> = new haxe.ds.ObjectMap();
    static var tauntCache:haxe.ds.ObjectMap<Dynamic, Bool> = new haxe.ds.ObjectMap();
    static var labelCache0:haxe.ds.ObjectMap<Dynamic, PowerLabel> = new haxe.ds.ObjectMap();
    static var labelCacheSlot:haxe.ds.ObjectMap<Dynamic, Map<Int, PowerLabel>> = new haxe.ds.ObjectMap();
    static final UNKNOWN_LABEL:PowerLabel = {key: "Unknown", name: "Attack", weaponKey: ""};

    public static function isThrowPower(power:Dynamic, root:Dynamic):Bool {
        if (power == null) return false;
        if (root == null && throwCache.exists(power)) return throwCache.get(power);
        detectPowerExtraFields();
        var result = false;
        if (powerTargetMethodField != null) {
            try {
                if (port.runtime.As3.toInt(Reflect.field(power, powerTargetMethodField)) == 11) result = true;
                else if (root != null && port.runtime.As3.toInt(Reflect.field(root, powerTargetMethodField)) == 11) result = true;
            } catch (_:Dynamic) {}
        }
        if (!result && port.runtime.As3.toInt(power.targetMethod) == 11) result = true;
        if (!result && root != null && port.runtime.As3.toInt(root.targetMethod) == 11) result = true;
        if (!result) {
            var pn = readPowerName(root != null ? root : power);
            if (StringTools.startsWith(pn, "Thrown")) result = true;
        }
        if (!result) {
            result = port.runtime.As3.toBool(power.mbOriginatesFromThrownItem)
                || (root != null && port.runtime.As3.toBool(root.mbOriginatesFromThrownItem));
        }
        if (root == null) throwCache.set(power, result);
        return result;
    }

    public static function isTauntPower(power:Dynamic):Bool {
        if (power == null) return false;
        if (tauntCache.exists(power)) return tauntCache.get(power);
        detectPowerExtraFields();
        var result = false;
        if (powerTargetMethodField != null) {
            try {
                if (port.runtime.As3.toInt(Reflect.field(power, powerTargetMethodField)) == 12) result = true;
            } catch (_:Dynamic) {}
        }
        if (!result) {
            var pn = readPowerName(power);
            if (StringTools.startsWith(pn, "Taunt")) result = true;
        }
        if (!result) result = port.runtime.As3.toBool(power.mbIsTaunt);
        tauntCache.set(power, result);
        return result;
    }

    public static function resolvePowerType(power:Dynamic, slotIdx:Int = 0):PowerLabel {
        if (power == null) return UNKNOWN_LABEL;
        if (slotIdx == 0) {
            var cached = labelCache0.get(power);
            if (cached != null) return cached;
        } else {
            var bySlot = labelCacheSlot.get(power);
            if (bySlot != null) {
                var cached = bySlot.get(slotIdx);
                if (cached != null) return cached;
            }
        }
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

        var resolved:PowerLabel = null;
        if (!isThrow && powerIndex != null && pName != "") {
            var hit = powerIndex.get(pName);
            if (hit == null) {
                var directName = readPowerName(power);
                if (directName != "") hit = powerIndex.get(directName);
            }
            if (hit != null) {
                var disp = weaponDisplay(hit.weaponKey);
                var wkOut = hit.weaponKey == "Unarmed" ? "" : hit.weaponKey;
                resolved = {
                    key: hit.weaponKey + "_" + hit.slotName,
                    name: disp + " " + hit.slotName,
                    weaponKey: wkOut
                };
            }
        }
        if (resolved == null) {
            resolved = resolveLabel(pName, parentItem, slotIdx, isThrow, isAir);
        }
        if (slotIdx == 0) {
            labelCache0.set(power, resolved);
        } else {
            var bySlot = labelCacheSlot.get(power);
            if (bySlot == null) {
                bySlot = new Map();
                labelCacheSlot.set(power, bySlot);
            }
            bySlot.set(slotIdx, resolved);
        }
        return resolved;
    }
    #end
}
