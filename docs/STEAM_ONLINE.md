# Steam Online: automatic attestation in the build workflow

This document explains how the reproduced Steam `EncryptedAppTicket` path is wired into the normal build so that **`python3 dopamine.py build` (and the Studio's “Native Build” button) re-validates the game's attestation manifest automatically** on **macOS**, **Linux**, and **Windows**.

## What runs automatically

`pipeline/build_client.py::build_all()` runs a SteamAir attestation step between installation discovery and the native compile:

```
step 1/8: Discovering and validating local Brawlhalla installation
  | Found Brawlhalla 11.01.17529 (windows) at ~/.local/share/Steam/steamapps/common/Brawlhalla
  | SWF SHA-256: 39fcd81cdc85898e... (1,780,678 bytes)
  | SteamAir attestation (windows): 9 files, symbols OK        <-- automatic
step 2/8: Building patched native HashLink runtime and DopamineBH C helpers
```

The step:

1. Finds `SteamAir.framework` (macOS) or `Windows-x86-64/SteamAir.dll` (Linux/Windows Steam depot).
2. Extracts the XOR-`0x1C` attestation table and decodes the file list (7 files on macOS, 9 files on Linux/Windows).
3. Compares it with `native/common/dopamine_steam.c` (`DS_FILES` on macOS, `DS_WIN_FILES` on Linux/Windows).
4. If it differs, rewrites the array and count macro in place.
5. Verifies the local Steam client library exports (`libsteam_api.dylib` on macOS, `steamclient.so` on Linux, `steam_api64.dll` on Windows); a missing export fails the build loudly.

Platform framing in `native/common/dopamine_steam.c`:

| Host | Depot | Header | Files | Trailer | Steam IPC library | Default AppID |
|---|---|---|---|---|---|---|
| macOS | `Brawlhalla.app` | `e m` (`0x65 0x6d`) | 7 (`DS_FILES`) | `0x00` (234 B) | `libsteam_api.dylib` | `202149` (retry `291550`) |
| Linux | Windows Steam depot | `e W` (`0x65 0x57`) | 9 (`DS_WIN_FILES`) | `0x00` + `u16be` + 12-hex MAC (314 B) | `steamclient.so` | `291550` |
| Windows | Windows Steam depot | `e W` (`0x65 0x57`) | 9 (`DS_WIN_FILES`) | `0x00` + `u16be` + 12-hex MAC (314 B) | `steam_api64.dll` | `291550` |

The implementation lives in `pipeline/steam_attest.py` (`sync_install`, `extract_manifest`, `rewrite_c_manifest`, `check_symbols`).

## First-time setup on a new machine

Requirements:

- Official Brawlhalla installed through Steam (the attested files must be present and unmodified).
- Steam running and logged in for the optional ticket check (not required for the build itself).
- This repository.

```bash
cd DopamineBH
python3 dopamine.py setup        # portable toolchain
python3 dopamine.py online --ticket
python3 dopamine.py build
```

`online --ticket` is the one-shot proof that the machine can produce a valid encrypted ticket. It prints the userdata bytes, their SHA-256, the exported-symbol check, and the ticket length.

If the install is not in the default Steam library:

```bash
python3 dopamine.py online --game "/path/to/Brawlhalla" --ticket
python3 dopamine.py build  --game "/path/to/Brawlhalla"
```

or set `DOPAMINE_GAME_DIR` / `DOPAMINE_BH_OFFICIAL_DIR` (see the table below).

## Everyday build

```bash
python3 dopamine.py build
```

Nothing else. The attestation step is part of `build_all`, so the binary is always compiled against the manifest of the currently installed game.

The Studio (`launcher/`) runs `python3 dopamine.py build` from its “Native Build” button (`launcher/core/src/app.rs`), so it inherits the same step with no extra wiring.

## After a game update

```bash
python3 dopamine.py build
```

Cases:

| What changed | What the build does |
|---|---|
| File contents only (normal patch) | Digests change at runtime; the manifest list is unchanged; nothing is rewritten |
| File list / order changed | Rewrites `native/common/dopamine_steam.c` and compiles it |
| `libsteam_api.dylib` / `steamclient.so` / `steam_api64.dll` changed | Verifies exports; fails with the exact missing symbol |
| Attestation framing changed | The build still succeeds, but `online --ticket` / a live login reveals it; see Troubleshooting |

After a rewrite, commit `native/common/dopamine_steam.c` so the next machine starts from the same manifest.

## Manual commands

```bash
# full doctor: install, manifest diff, userdata, symbols, real ticket
python3 dopamine.py online --ticket

# same, and rewrite the C manifest if the install changed
python3 dopamine.py online --write --ticket

# after a rewrite, rebuild the client too
python3 dopamine.py online --write --ticket --build

# alias
python3 dopamine.py steam-doctor --ticket
```

## CI

The hook needs a real Brawlhalla install. On a runner with the Steam library cached:

```yaml
- name: Build DopamineBH
  env:
    DOPAMINE_GAME_DIR: ${{ github.workspace }}/game/Brawlhalla
  run: |
    python3 dopamine.py build
    python3 dopamine.py online --ticket   # optional: needs a Steam session
```

If the CI runner has no game install, `build_all` already fails at step 1; do not add the attestation step separately.

For release jobs, run `python3 dopamine.py online --ticket` on a machine with Steam logged in before packaging, and archive the printed `userdata_sha256` / `ticket_len` in the release notes.

## Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `DOPAMINE_GAME_DIR` | `paths.find_installs` | Extra install root to inspect |
| `DOPAMINE_BH_OFFICIAL_DIR` | `dopamine_steam.c` / `steam_attest` | `Brawlhalla.app/Contents` (macOS) or `Brawlhalla` root (Linux / Windows) |
| `DOPAMINE_BH_STEAM_DYLIB` | `dopamine_steam.c` | Override `libsteam_api.dylib` (or `steamclient.so` / `steam_api64.dll`) path |
| `DOPAMINE_BH_STEAM_SO` | `dopamine_steam.c` / `steam_attest` | Override Linux `steamclient.so` path |
| `DOPAMINE_BH_STEAM_DLL` | `dopamine_steam.c` / `steam_attest` | Override Windows `steam_api64.dll` path |
| `DOPAMINE_STEAM_APPID` | `dopamine_steam.c` | App context; default `291550` (Linux / Windows), `202149` retry `291550` (macOS) |
| `DOPAMINE_STEAM_MAC` | `dopamine_steam.c` / `steam_attest` | Override 12-hex NIC MAC on Linux / Windows (diagnostic) |
| `DOPAMINE_STEAM_CANONICAL_SHA` | `dopamine_steam.c` | `1` = skip the 4-byte word reversal (diagnostic) |
| `DOPAMINE_OFFLINE` | `NetGuard.hx` / `dopamine_steam.c` | `1` = keep offline kill switch; set automatically by `--offline` |

## Troubleshooting

**`SteamAir binary not found`**
The install is missing `META-INF/AIR/extensions/SteamAir`, or `--game` points at the wrong directory. Pass the `Brawlhalla` install root.

**`libsteam_api.dylib` / `steamclient.so` / `steam_api64.dll is missing exports: ...`**
The shipped library changed. Update `REQUIRED_SYMBOLS` / `REQUIRED_LINUX_SYMBOLS` / `REQUIRED_WINDOWS_SYMBOLS` in `pipeline/steam_attest.py` and the symbol loader in `native/common/dopamine_steam.c`.

**`manifest: MISMATCH`**
Run `python3 dopamine.py online --write --ticket --build`. The rewrite is deterministic and only touches the manifest array and count macro.

**`ticket: no ticket`**
Steam is not running, not logged in, or the app context is wrong. Run `python3 dopamine.py online --ticket` directly to see `steam: ...` diagnostics; try `DOPAMINE_STEAM_APPID=291550`.

**Login still says “Incorrect Version, Please Update”**
The manifest is current but the userdata framing is wrong. Compare the printed `userdata` with bytes 29..end of the official client's `0x0014` ticket payload. The framing is built in `ds_build_userdata()` in `native/common/dopamine_steam.c`.

## Design boundary

The build hook only synchronises the **file list** and validates the **library exports**. It does not request a ticket at build time (that needs a Steam session) and it does not know the user's account. The ticket itself is always produced at runtime by the player's own Steam client, so the same binary works for every user.
