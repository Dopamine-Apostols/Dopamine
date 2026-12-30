package port.runtime;

import haxe.io.Bytes;
import port.runtime.services.Paths;
import port.runtime.swf.SwfLibrary;
import port.runtime.swf.SwfReader;
import port.runtime.swf.SwfSymbols;

enum FileOverride {
    Disk(path:String, modName:String);
    Memory(bytes:Bytes, modName:String);
}

private class LazySwf {
    public var diskPath:Null<String>;
    public var rawBytes:Null<Bytes>;
    public var inflatedBody:Null<Bytes>;
    public var label:String;
    var parsed:SwfLibrary = null;
    var failed:Bool = false;

    public function new(label:String, ?diskPath:String, ?rawBytes:Bytes, ?inflatedBody:Bytes) {
        this.label = label;
        this.diskPath = diskPath;
        this.rawBytes = rawBytes;
        this.inflatedBody = inflatedBody;
    }

    public function get():SwfLibrary {
        if (parsed != null || failed) return parsed;
        try {
            var bytes = rawBytes != null ? rawBytes : sys.io.File.getBytes(diskPath);
            parsed = new SwfLibrary(bytes, bytes.length, label, inflatedBody);
            rawBytes = null;
            inflatedBody = null;
            return parsed;
        } catch (e:Dynamic) {
            failed = true;
            rawBytes = null;
            inflatedBody = null;
            ModManager.say("mods: failed to parse SWF " + label + ": " + Std.string(e));
            return null;
        }
    }
}

private typedef SwfOverlayEntry = {
    modName:String,
    targetSwf:String,
    swf:LazySwf,
    allowedSymbols:Null<Map<String, Bool>>,
};

class ModManager {
    public static var active(default, null):Bool = false;
    public static var loadedMods(default, null):Array<String> = [];
    public static var log:String->Void = null;

    static var appDirNorm:String = "";
    static var appDirLower:String = "";
    static var storageDirNorm:String = "";

    static var fileByRel:Map<String, FileOverride> = new Map();
    static var fileByBasename:Map<String, FileOverride> = new Map();
    static var looseArtByBasename:Map<String, FileOverride> = new Map();
    static var fallbackSwfByRel:Map<String, FileOverride> = new Map();
    static var swfOverlays:Map<String, Array<SwfOverlayEntry>> = new Map();
    static var audioByBasename:Map<String, {name:String, ov:FileOverride}> = new Map();

    static var loggedFiles:Map<String, Bool> = new Map();
    static var lastReadPath:Null<String> = null;
    static var lastReadBuffer:Dynamic = null;
    static var materializedAudioDir:Null<String> = null;

    static final IGNORED_ROOT_FILES = [
        "readme.txt", "readme.md", "license.txt", "license", "thumbs.db", "desktop.ini", ".ds_store"
    ];

    public static function say(msg:String):Void {
        if (log != null) log(msg);
    }

    public static function init(appDir:String, storageDir:String, ?logger:String->Void):Void {
        if (logger != null) log = logger;
        reset();
        appDirNorm = normSlash(appDir);
        while (appDirNorm.length > 1 && StringTools.endsWith(appDirNorm, "/"))
            appDirNorm = appDirNorm.substr(0, appDirNorm.length - 1);
        appDirLower = appDirNorm.toLowerCase();
        storageDirNorm = normSlash(storageDir);

        #if sys
        var modsDir = Sys.getEnv("DOPAMINE_MODS_DIR");
        if (modsDir == null || modsDir == "" || !sys.FileSystem.exists(modsDir) || !sys.FileSystem.isDirectory(modsDir)) {
            return;
        }
        var entries = sys.FileSystem.readDirectory(modsDir);
        entries.sort(compareNames);
        var fileCount = 0;
        var swfOverlayCount = 0;
        var audioCount = 0;
        for (name in entries) {
            if (name == "" || StringTools.startsWith(name, ".")) continue;
            var full = haxe.io.Path.join([modsDir, name]);
            if (!sys.FileSystem.exists(full)) continue;
            if (sys.FileSystem.isDirectory(full)) {
                loadedMods.push(name);
                scanModFolder(name, full, "");
            } else if (StringTools.endsWith(name.toLowerCase(), ".bmod")) {
                loadedMods.push(name);
                loadBmod(name, full);
            }
        }
        for (_ in fileByRel) fileCount++;
        for (_ in fileByBasename) fileCount++;
        for (list in swfOverlays) swfOverlayCount += list.length;
        for (_ in audioByBasename) audioCount++;
        active = fileCount > 0 || swfOverlayCount > 0 || audioCount > 0 || fallbackSwfByRel.iterator().hasNext();
        if (loadedMods.length > 0) {
            say("mods: scanned " + loadedMods.length + " active mod(s) from " + modsDir + " [" + loadedMods.join(", ")
                + "] -> " + fileCount + " file override(s), " + swfOverlayCount + " SWF overlay(s), " + audioCount + " audio override(s)");
        }
        #end
    }

    public static function reset():Void {
        active = false;
        loadedMods = [];
        fileByRel = new Map();
        fileByBasename = new Map();
        looseArtByBasename = new Map();
        fallbackSwfByRel = new Map();
        swfOverlays = new Map();
        audioByBasename = new Map();
        loggedFiles = new Map();
        lastReadPath = null;
        lastReadBuffer = null;
        materializedAudioDir = null;
    }

    static function compareNames(a:String, b:String):Int {
        var la = a.toLowerCase();
        var lb = b.toLowerCase();
        if (la < lb) return -1;
        if (la > lb) return 1;
        return a < b ? -1 : (a > b ? 1 : 0);
    }

    static function normSlash(p:String):String {
        if (p == null) return "";
        return StringTools.replace(Paths.normalize(p), "\\", "/");
    }

    static function basename(rel:String):String {
        var i = rel.lastIndexOf("/");
        return i >= 0 ? rel.substr(i + 1) : rel;
    }

    static function relativeToApp(absPath:String):Null<String> {
        if (absPath == null || absPath == "" || appDirLower == "") return null;
        var norm = normSlash(absPath);
        var lower = norm.toLowerCase();
        if (lower.length <= appDirLower.length + 1) return null;
        if (!StringTools.startsWith(lower, appDirLower)) return null;
        if (lower.charAt(appDirLower.length) != "/") return null;
        return norm.substr(appDirLower.length + 1);
    }

    #if sys
    static function scanModFolder(modName:String, dirPath:String, relPrefix:String):Void {
        var items:Array<String>;
        try items = sys.FileSystem.readDirectory(dirPath) catch (e:Dynamic) {
            say("mods: failed to list " + dirPath + ": " + Std.string(e));
            return;
        }
        items.sort(compareNames);
        for (item in items) {
            if (item == "" || StringTools.startsWith(item, ".")) continue;
            var full = haxe.io.Path.join([dirPath, item]);
            var rel = relPrefix == "" ? item : relPrefix + "/" + item;
            if (!sys.FileSystem.exists(full)) continue;
            if (sys.FileSystem.isDirectory(full)) {
                scanModFolder(modName, full, rel);
            } else {
                var relLower = rel.toLowerCase();
                var baseLower = item.toLowerCase();
                if (relPrefix == "" && IGNORED_ROOT_FILES.indexOf(baseLower) >= 0) continue;
                if (StringTools.endsWith(baseLower, ".bmod")) {
                    loadBmod(modName + "/" + item, full);
                } else if (StringTools.endsWith(baseLower, ".swf")) {
                    if (baseLower == "brawlhallaair.swf") {
                        say("mods: skipping " + modName + "/" + rel + " (root BrawlhallaAir.swf is compiled AOT)");
                        continue;
                    }
                    var lazy = new LazySwf(modName + ":" + rel, full, null);
                    addSwfOverlay(baseLower, {
                        modName: modName,
                        targetSwf: baseLower,
                        swf: lazy,
                        allowedSymbols: null,
                    });
                    fallbackSwfByRel.set(relLower, Disk(full, modName));
                } else {
                    var ov = Disk(full, modName);
                    registerFileByRel(relLower, ov);
                    if (isImageExt(baseLower) && !StringTools.startsWith(relLower, "mapart/") && !StringTools.startsWith(relLower, "images/")) {
                        registerLooseArt(baseLower, ov);
                    }
                    if (StringTools.endsWith(baseLower, ".bnk") || StringTools.endsWith(baseLower, ".wem")) {
                        registerAudio(item, ov);
                    }
                }
            }
        }
    }

    static function loadBmod(modLabel:String, filePath:String):Void {
        var bytes:Bytes;
        try bytes = sys.io.File.getBytes(filePath) catch (e:Dynamic) {
            say("mods: failed to read .bmod " + filePath + ": " + Std.string(e));
            return;
        }
        if (bytes.length < 8) {
            say("mods: invalid .bmod (too short): " + filePath);
            return;
        }
        var b0 = bytes.get(0), b1 = bytes.get(1), b2 = bytes.get(2), b3 = bytes.get(3);
        if (b0 == "P".code && b1 == "K".code && b2 == 3 && b3 == 4) {
            loadZipBmod(modLabel, bytes);
            return;
        }
        if ((b0 == "F".code || b0 == "C".code) && b1 == "W".code && b2 == "S".code) {
            loadSwfBmod(modLabel, filePath, bytes);
            return;
        }
        say("mods: unrecognized .bmod container format in " + filePath);
    }

    static function loadSwfBmod(modLabel:String, filePath:String, bytes:Bytes):Void {
        try {
            var sig = bytes.getString(0, 3);
            var body = sig == "CWS"
                ? {
                    var inf = port.runtime.swf.SwfInflate.now(bytes, bytes.length);
                    inf != null ? inf : haxe.zip.Uncompress.run(bytes.sub(8, bytes.length - 8), bytes.getInt32(4));
                }
                : bytes.sub(8, bytes.length - 8);
            var r = new SwfReader(body, 0, body.length);
            r.rect();
            r.u16(); // frameRate
            r.u16(); // frameCount

            var metaRaw:Null<String> = null;
            var binaryTags = new Map<Int, {pos:Int, len:Int}>();
            while (r.pos < r.end) {
                var tag = r.tagHeader();
                var at = r.pos;
                if (tag.code == 0) break;
                if (tag.code == 77) {
                    var strLen = tag.length;
                    while (strLen > 0 && body.get(at + strLen - 1) == 0) strLen--;
                    metaRaw = body.getString(at, strLen, UTF8);
                } else if (tag.code == 87 && tag.length >= 6) {
                    var charId = body.getUInt16(at);
                    binaryTags.set(charId, {pos: at + 6, len: tag.length - 6});
                }
                r.pos = at + tag.length;
            }

            if (metaRaw == null || metaRaw == "") {
                say("mods: .bmod " + modLabel + " has no Metadata tag; skipping");
                return;
            }
            var meta:Dynamic = haxe.Json.parse(metaRaw);
            var displayName:String = meta.name != null && Std.string(meta.name) != "" ? Std.string(meta.name) : modLabel;
            var author:String = meta.author != null ? Std.string(meta.author) : "";
            var version:String = meta.version != null ? Std.string(meta.version) : "";
            var fmtVer:String = meta.formatVersion != null ? Std.string(meta.formatVersion) : "?";

            var swfTargets = 0;
            var symbolTargets = 0;
            var fileTargets = 0;

            var swfsObj:Dynamic = meta.swfs;
            if (swfsObj != null) {
                var warmKey = port.runtime.swf.SwfSpill.keyForSource(bytes, bytes.length);
                var keepInflated = !(warmKey != "" && port.runtime.swf.SwfSpill.hasMeta(warmKey));
                var lazy = new LazySwf(modLabel, filePath, bytes, keepInflated ? body : null);
                for (targetSwf in Reflect.fields(swfsObj)) {
                    var entry:Dynamic = Reflect.field(swfsObj, targetSwf);
                    if (entry == null) continue;
                    var scriptsObj:Dynamic = entry.scripts;
                    if (scriptsObj != null && Reflect.fields(scriptsObj).length > 0) {
                        say("mods: warning: .bmod '" + displayName + "' has AS3 scripts for " + targetSwf
                            + " (skipped in native AOT build)");
                    }
                    var spritesArr:Array<Dynamic> = Std.isOfType(entry.sprites, Array) ? entry.sprites : null;
                    if (spritesArr != null && spritesArr.length > 0) {
                        var allowed = new Map<String, Bool>();
                        for (s in spritesArr) {
                            if (s != null) {
                                allowed.set(Std.string(s), true);
                                symbolTargets++;
                            }
                        }
                        addSwfOverlay(targetSwf.toLowerCase(), {
                            modName: displayName,
                            targetSwf: targetSwf.toLowerCase(),
                            swf: lazy,
                            allowedSymbols: allowed,
                        });
                        swfTargets++;
                    }
                }
            }

            var filesObj:Dynamic = meta.files;
            if (filesObj != null) {
                for (idStr in Reflect.fields(filesObj)) {
                    var charId = Std.parseInt(idStr);
                    var targetFile = Std.string(Reflect.field(filesObj, idStr));
                    if (charId == null || targetFile == null || targetFile == "") continue;
                    var ref = binaryTags.get(charId);
                    if (ref == null) {
                        say("mods: warning: .bmod '" + displayName + "' missing DefineBinaryData #" + charId + " for " + targetFile);
                        continue;
                    }
                    var payload = body.sub(ref.pos, ref.len);
                    var origBase = basename(StringTools.replace(targetFile, "\\", "/"));
                    var baseLower = origBase.toLowerCase();
                    registerFileByBasename(baseLower, Memory(payload, displayName));
                    if (StringTools.endsWith(baseLower, ".bnk") || StringTools.endsWith(baseLower, ".wem")) {
                        registerAudio(origBase, Memory(payload, displayName));
                    }
                    fileTargets++;
                }
            }

            var details = "v" + (version != "" ? version : "?") + (author != "" ? " by " + author : "") + ", format v" + fmtVer;
            say("mods: loaded .bmod '" + displayName + "' (" + details + "): " + swfTargets + " SWF target(s) ("
                + symbolTargets + " symbol(s)), " + fileTargets + " embedded file(s)");
        } catch (e:Dynamic) {
            say("mods: failed to parse .bmod " + modLabel + ": " + Std.string(e));
        }
    }

    static function loadZipBmod(modLabel:String, bytes:Bytes):Void {
        try {
            var entries = haxe.zip.Reader.readZip(new haxe.io.BytesInput(bytes));
            var count = 0;
            for (entry in entries) {
                var rel = StringTools.replace(entry.fileName, "\\", "/");
                if (rel == "" || StringTools.endsWith(rel, "/")) continue;
                while (StringTools.startsWith(rel, "./")) rel = rel.substr(2);
                var relLower = rel.toLowerCase();
                var baseLower = basename(relLower);
                if (baseLower == "mod.json" || IGNORED_ROOT_FILES.indexOf(baseLower) >= 0) continue;
                var data = haxe.zip.Reader.unzip(entry);
                if (StringTools.endsWith(baseLower, ".swf")) {
                    if (baseLower == "brawlhallaair.swf") continue;
                    var lazy = new LazySwf(modLabel + ":" + rel, null, data);
                    addSwfOverlay(baseLower, {
                        modName: modLabel,
                        targetSwf: baseLower,
                        swf: lazy,
                        allowedSymbols: null,
                    });
                    fallbackSwfByRel.set(relLower, Memory(data, modLabel));
                } else {
                    var ov = Memory(data, modLabel);
                    registerFileByRel(relLower, ov);
                    if (isImageExt(baseLower) && !StringTools.startsWith(relLower, "mapart/") && !StringTools.startsWith(relLower, "images/")) {
                        registerLooseArt(baseLower, ov);
                    }
                    if (StringTools.endsWith(baseLower, ".bnk") || StringTools.endsWith(baseLower, ".wem")) {
                        registerAudio(basename(rel), ov);
                    }
                }
                count++;
            }
            say("mods: loaded ZIP .bmod '" + modLabel + "' (" + count + " entries)");
        } catch (e:Dynamic) {
            say("mods: failed to parse ZIP .bmod " + modLabel + ": " + Std.string(e));
        }
    }
    #end

    static function overrideModName(ov:FileOverride):String {
        return switch (ov) {
            case Disk(_, m): m;
            case Memory(_, m): m;
        };
    }

    static function registerFileByRel(relLower:String, ov:FileOverride):Void {
        var prev = fileByRel.get(relLower);
        if (prev != null) {
            say("mods: file conflict on " + relLower + " (" + overrideModName(prev) + " overridden by " + overrideModName(ov) + ")");
        }
        fileByRel.set(relLower, ov);
    }

    static function isImageExt(lower:String):Bool {
        return StringTools.endsWith(lower, ".png") || StringTools.endsWith(lower, ".jpg") || StringTools.endsWith(lower, ".jpeg");
    }

    static function registerLooseArt(baseLower:String, ov:FileOverride):Void {
        var prev = looseArtByBasename.get(baseLower);
        if (prev != null && overrideModName(prev) != overrideModName(ov)) {
            say("mods: loose art conflict on " + baseLower + " (" + overrideModName(prev) + " overridden by " + overrideModName(ov) + ")");
        }
        looseArtByBasename.set(baseLower, ov);
    }

    static function registerFileByBasename(baseLower:String, ov:FileOverride):Void {
        var prev = fileByBasename.get(baseLower);
        if (prev != null) {
            say("mods: file conflict on " + baseLower + " (" + overrideModName(prev) + " overridden by " + overrideModName(ov) + ")");
        }
        fileByBasename.set(baseLower, ov);
    }

    static function registerAudio(origName:String, ov:FileOverride):Void {
        var baseLower = origName.toLowerCase();
        var prev = audioByBasename.get(baseLower);
        if (prev != null) {
            say("mods: audio conflict on " + origName + " (" + overrideModName(prev.ov) + " overridden by " + overrideModName(ov) + ")");
        }
        audioByBasename.set(baseLower, {name: origName, ov: ov});
    }

    static function addSwfOverlay(targetLower:String, entry:SwfOverlayEntry):Void {
        var list = swfOverlays.get(targetLower);
        if (list == null) {
            list = [];
            swfOverlays.set(targetLower, list);
        }
        list.push(entry);
    }

    public static function resolveFile(absPath:String):Null<FileOverride> {
        if (!active) return null;
        var rel = relativeToApp(absPath);
        if (rel == null) return null;
        var relLower = rel.toLowerCase();
        if (relLower == "brawlhallaair.swf") return null;
        var hit = fileByRel.get(relLower);
        var isArtPath = StringTools.startsWith(relLower, "mapart/") || StringTools.startsWith(relLower, "images/");
        if (hit == null && isArtPath) {
            hit = fileByRel.get(relLower.substr(7));
        }
        if (hit == null) {
            var baseLower = basename(relLower);
            hit = fileByBasename.get(baseLower);
            if (hit == null && isArtPath) {
                hit = looseArtByBasename.get(baseLower);
            }
        }
        if (hit == null && StringTools.endsWith(relLower, ".swf")) {
            #if sys
            if (!sys.FileSystem.exists(absPath)) hit = fallbackSwfByRel.get(relLower);
            #end
        }
        if (hit != null && !loggedFiles.exists(relLower)) {
            loggedFiles.set(relLower, true);
            say("mods: file override " + rel + " <- " + overrideModName(hit));
        }
        return hit;
    }

    public static function existsOverride(absPath:String):Bool {
        return resolveFile(absPath) != null;
    }

    public static function sizeOverride(absPath:String):Float {
        var ov = resolveFile(absPath);
        if (ov == null) return -1;
        return switch (ov) {
            case Disk(path, _):
                #if sys
                sys.FileSystem.exists(path) && !sys.FileSystem.isDirectory(path) ? sys.FileSystem.stat(path).size : -1;
                #else
                -1;
                #end
            case Memory(bytes, _): bytes.length;
        };
    }

    public static function readBytesOverride(absPath:String):Null<Bytes> {
        var ov = resolveFile(absPath);
        if (ov == null) return null;
        return switch (ov) {
            case Disk(path, _):
                #if sys
                sys.io.File.getBytes(path);
                #else
                null;
                #end
            case Memory(bytes, _): bytes;
        };
    }

    public static function noteRead(absPath:String, buffer:Dynamic):Void {
        if (!active) return;
        lastReadPath = absPath;
        lastReadBuffer = buffer;
    }

    public static function takeLoadedPath(buffer:Dynamic):Null<String> {
        if (!active || lastReadBuffer == null) return null;
        if (buffer == lastReadBuffer) {
            var p = lastReadPath;
            lastReadPath = null;
            lastReadBuffer = null;
            return p;
        }
        return null;
    }

    public static function applySwfOverlays(absPath:Null<String>, domain:flash.system.ApplicationDomain, baseLib:SwfLibrary):Void {
        if (!active || absPath == null || baseLib == null) return;
        var rel = relativeToApp(absPath);
        if (rel == null) return;
        var baseLower = basename(rel).toLowerCase();
        var list = swfOverlays.get(baseLower);
        if (list == null || list.length == 0) return;

        var symbolOwner = new Map<String, String>();
        for (entry in list) {
            var modLib = entry.swf.get();
            if (modLib == null) continue;
            var applied = SwfSymbols.registerOverlay(domain, baseLib, modLib, entry.allowedSymbols);
            var conflicts = 0;
            for (sym in applied) {
                var prev = symbolOwner.get(sym);
                if (prev != null && prev != entry.modName) {
                    conflicts++;
                    if (conflicts <= 5) {
                        say("mods: symbol conflict in " + rel + "::" + sym + " (" + prev + " overridden by " + entry.modName + ")");
                    }
                }
                symbolOwner.set(sym, entry.modName);
            }
            if (conflicts > 5) {
                say("mods: ... and " + (conflicts - 5) + " more symbol conflicts in " + rel);
            }
            var expected = entry.allowedSymbols != null ? countMap(entry.allowedSymbols) : -1;
            var detail = expected >= 0 ? (applied.length + "/" + expected + " symbols") : (applied.length + " symbols");
            say("mods: overlaid '" + entry.modName + "' onto " + rel + " (" + detail + ")");
        }
    }

    static function countMap<T>(m:Map<String, T>):Int {
        var n = 0;
        for (_ in m) n++;
        return n;
    }

    public static function hasAudioOverride(bankName:String):Bool {
        if (!active || bankName == null) return false;
        var baseLower = basename(StringTools.replace(bankName, "\\", "/")).toLowerCase();
        return audioByBasename.exists(baseLower);
    }

    public static function materializeAudioDir():Null<String> {
        #if sys
        if (!active) return null;
        if (materializedAudioDir != null) return materializedAudioDir;
        var hasAny = false;
        for (_ in audioByBasename) { hasAny = true; break; }
        if (!hasAny || storageDirNorm == "") return null;
        var root = haxe.io.Path.join([storageDirNorm, "mod-audio"]);
        var sub = Sys.systemName() == "Mac" ? "mac" : "pc";
        var subDir = haxe.io.Path.join([root, sub]);
        try {
            if (!sys.FileSystem.exists(subDir)) sys.FileSystem.createDirectory(subDir);
            for (entry in audioByBasename) {
                var dst = haxe.io.Path.join([subDir, entry.name]);
                switch (entry.ov) {
                    case Disk(src, _):
                        sys.io.File.copy(src, dst);
                    case Memory(bytes, _):
                        sys.io.File.saveBytes(dst, bytes);
                }
            }
            materializedAudioDir = root + "/";
            say("mods: materialized audio overrides in " + materializedAudioDir);
            return materializedAudioDir;
        } catch (e:Dynamic) {
            say("mods: failed to materialize audio overrides: " + Std.string(e));
            return null;
        }
        #else
        return null;
        #end
    }
}
