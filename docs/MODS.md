# Runtime Mod Support

DopamineBH loads community Brawlhalla mods at runtime without modifying your Steam installation. Enabled mods live in `build/mods-active/` (symlinked/junctioned from `build/mods/`), which `dopamine.py` exports to the native client via `DOPAMINE_MODS_DIR`.

## Supported Mod Formats

| Format | Placement | How it loads |
| --- | --- | --- |
| **Loose asset overrides** (`.jpg`, `.png`, `.swz`, `.xml`, `.anm`, `.bin`, `.mp3`, etc.) | `build/mods/<ModName>/...` mirroring game-relative paths (e.g. `mapArt/Backgrounds/BG_DemonIsland.jpg`, `mapArt/DemonIsland/Platform_Demon8.png`, `images/thumbnails/demonisland.jpg`), or flat/subfolder-only map art (e.g. `Backgrounds/BG_DemonIsland.jpg` or `BG_DemonIsland.jpg`) | Intercepted case-insensitively on read-only file access (`Files` / `FileBuffer` / `Sound`), with automatic fallback matching for loose `mapArt/` and `images/` files placed outside a `mapArt/` wrapper folder. Writes and saves are never redirected. |
| **Loose `.swf` overrides** (e.g. `SFX_1.swf`, `bones/Bones_Roboengineer.swf`) | `build/mods/<ModName>/<Name>.swf` or `build/mods/<ModName>/<subdir>/<Name>.swf` | Loaded as a symbol-level overlay on top of the base game SWF so unmodded or newly added base symbols remain intact and multiple mods compose cleanly. |
| **`.bmod` packages** (BrawlhallaModLoader SWF `FWS`/`CWS` format v1/v2, or ZIP `.bmod`) | Directly in `build/mods/<Mod>.bmod` or inside `build/mods/<ModName>/` | Tag 77 JSON metadata (`swfs`, `files`) is parsed at boot. Targeted `sprites` override only those symbols in their target SWF's `ApplicationDomain` and internal `SwfTimeline` placements; embedded `files` (`DefineBinaryData` tag 87) override matching game assets in memory. |
| **Wwise audio banks** (`.bnk`, `.wem`) | Loose under `build/mods/<ModName>/audio/...` or embedded in `.bmod` `files` | Materialized into `<storage>/mod-audio/` on demand; `ModAudioProxy` switches `SoundEngineExtension` `SetBasePath` around matching `LoadBank` calls. |

## Installing & Enabling Mods

1. Open **DopamineBH Studio** -> **Mods** tab:
   - Click **Add Mod** to pick a `.zip` or `.rar` (automatically extracted into the right `build/mods/` layout with path-traversal checks), `.bmod`, or `.swf` file via your OS file dialog, **or**
   - Click **Open Mod Folder** to open `build/mods/` in your file manager and place mod folders (`build/mods/<ModName>/`) or `.bmod` files directly there.
2. Toggle each mod on or off in the **Mods** tab (click **Refresh List** if you added files manually). Studio displays `.bmod` metadata/file summaries and manages symlinks/junctions into `build/mods-active/` without touching source mod files or Steam files.
3. For CLI launches (`python3 dopamine.py run`), `dopamine.py` automatically exports `DOPAMINE_MODS_DIR=build/mods-active` whenever `build/mods-active/` exists.

## Load Order, Conflicts & Diagnostics

- Active entries in `DOPAMINE_MODS_DIR` are scanned in deterministic alphabetical order (case-insensitive primary, exact name tie-breaker). Later mods override earlier mods.
- Startup summary, applied file/SWF/audio overrides, parse errors, and file/symbol conflicts are logged with the `mods:` prefix in `build/storage/boot.txt`.
- When `DOPAMINE_MODS_DIR` is unset or empty, `ModManager` stays inactive with zero runtime I/O overhead.

## Limitations & Online Safety

- **AS3 script mods**: `.bmod` entries containing `scripts` (ActionScript 3 patches) are logged and skipped because DopamineBH compiles `BrawlhallaAir.swf` ahead-of-time to native code (`BrawlhallaAir.swf` overrides are likewise ignored).
- **Online checksums**: Visual/map/SWF asset mods do not modify Steam files on disk, while `.swz` overrides change in-memory `[ChecksumManager]` hashes. Use `--offline` when testing or running data/SWZ mods.
- **Launcher metadata preview**: Studio parses uncompressed `FWS` `.bmod` metadata directly; `CWS`-compressed or ZIP `.bmod` packages show a generic container badge in Studio while the native client parses all three formats at runtime.
