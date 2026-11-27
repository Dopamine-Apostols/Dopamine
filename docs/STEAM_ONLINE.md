# Steam Online: automatic attestation in the build workflow

This document explains how the reproduced Steam `EncryptedAppTicket` path is wired into the normal build so that **`python3 dopamine.py build` (and the Studio's “Native Build” button) re-validates the game's attestation manifest automatically**.

## What runs automatically

`pipeline/build_client.py::build_all()` now runs a SteamAir attestation step between installation discovery and the native compile:

```
step 1/8: Discovering and validating local Brawlhalla installation
  | Found Brawlhalla 11.01.17529 (macos-app) at .../Brawlhalla.app/Contents/Resources
  | SWF SHA-256: 9b92f5b6eed846f6... (1,779,915 bytes)
  | SteamAir attestation: 7 files, symbols OK        <-- automatic
step 2/8: Building patched native HashLink runtime and DopamineBH C helpers
```

The step:

1. Finds `SteamAir.framework` in the installed `Brawlhalla.app/Contents/Resources`.
2. Extracts the 235-byte XOR table and decodes the 7 file paths.
3. Compares them with `native/common/dopamine_steam.c` (`DS_FILES`).
4. If they differ, rewrites `DS_FILES`, `DS_FILE_COUNT`, and `DS_UD_LEN` in place.
5. Verifies that the installed `libsteam_api.dylib` exports every symbol the client resolves; a missing export fails the build loudly.

It runs only on macOS and only when `info.has_steam_air` is true, so Linux/Windows builds are unchanged.

The implementation lives in `pipeline/steam_attest.py` (`sync_install`, `extract_manifest`, `rewrite_c_manifest`, `check_symbols`).

## First-time setup on a new machine

Requirements:

- Official Brawlhalla installed through Steam (the 7 files must be present and unmodified).
- Steam running and logged in for the optional ticket check (not required for the build itself).
- This repository.

```bash
cd DopamineBH
python3 dopamine.py setup        # portable toolchain
python3 dopamine.py online --ticket
python3 dopamine.py build
```

`online --ticket` is the one-shot proof that the machine can produce a valid 385-byte ticket. It prints the 234-byte userdata, its SHA-256, the exported-symbol check, and the ticket length.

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

The Studio (`app/`) runs `python3 dopamine.py build` from its “Native Build” button (`app/src/main.rs:317`), so it inherits the same step with no extra wiring.

## After a game update

```bash
python3 dopamine.py build
```

Cases:

| What changed | What the build does |
|---|---|
| File contents only (normal patch) | Digests change at runtime; the manifest list is unchanged; nothing is rewritten |
| File list / order changed | Rewrites `native/common/dopamine_steam.c` and compiles it |
| `libsteam_api.dylib` changed | Verifies exports; fails with the exact missing symbol |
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

The hook needs a real Brawlhalla install. On a macOS runner with the Steam library cached:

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
| `DOPAMINE_BH_OFFICIAL_DIR` | `dopamine_steam.c` / `steam_attest` | `Brawlhalla.app/Contents` (or its parent) |
| `DOPAMINE_BH_STEAM_DYLIB` | `dopamine_steam.c` | Override `libsteam_api.dylib` path |
| `DOPAMINE_STEAM_APPID` | `dopamine_steam.c` | App context; default `202149`, loud retry to `291550` |
| `DOPAMINE_STEAM_CANONICAL_SHA` | `dopamine_steam.c` | `1` = skip the 4-byte word reversal (diagnostic) |
| `DOPAMINE_OFFLINE` | `NetGuard.hx` | `1` = keep the offline kill switch; default online |

## Troubleshooting

**`SteamAir.framework not found`**
The install is not the Steam/macOS build, or `--game` points at the wrong directory. Pass the `Brawlhalla` install root (the directory containing `Brawlhalla.app`).

**`libsteam_api.dylib is missing exports: ...`**
The shipped library changed. Add the new versioned interface name to `REQUIRED_SYMBOLS` in `pipeline/steam_attest.py` and to the `DS_SYM(...)` list in `native/common/dopamine_steam.c`.

**`manifest: MISMATCH`**
Run `python3 dopamine.py online --write --ticket --build`. The rewrite is deterministic and only touches the three lines/blocks listed above.

**`ticket: no ticket`**
Steam is not running, not logged in, or the app context is wrong. Run `python3 dopamine.py online --ticket` directly to see `steam: ...` diagnostics; try `DOPAMINE_STEAM_APPID=291550`.

**Login still says “Incorrect Version, Please Update”**
The manifest is current but the 234-byte framing is wrong. Compare the printed `userdata` with bytes 29..262 of the official client's `0x0014`. The framing is built in `ds_build_userdata()` in `native/common/dopamine_steam.c`.

## Design boundary

The build hook only synchronises the **file list** and validates the **library exports**. It does not request a ticket at build time (that needs a Steam session) and it does not know the user's account. The ticket itself is always produced at runtime by the player's own Steam client, so the same binary works for every user.
