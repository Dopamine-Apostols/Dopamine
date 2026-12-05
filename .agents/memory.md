# Project Memory — DopamineBH

## Architecture & Key Paths
- `engine/official/runtime/bh/platform/`: Custom Haxe runtime hooks, UI panels, dummy DI/recovery (`OnlineTraining.hx`, `DummyDrift.hx`, `DummyRecovery.hx`, `TrainingMenu.hx`, `OnlineTrainingPanel.hx`).
- `engine/official/runtime/bh/platform/net/`: 2v2 P2P rollback engine and deterministic training sync (`P2PSession.hx`, `RemoteInput.hx`, `TrainingSync.hx`, `PeerTraining.hx`).
- `engine/official/runtime/port/runtime/NcTrainLink.hx`: Steam P2P handshake, reliable control channel (`0`), unreliable game channel (`1`), and `DOPAMINE_TRAIN_UDP` loopback transport.
- `engine/tools/nc_layer.py`: Source-level patches applied to decompiled game classes (e.g., `GameCore.hx`, `TrainingManager.hx`, `ScreenTrainingMenu.hx`, `PlayerInput.hx`).
- `native/common/dopamine_steam.c`: Cross-platform Steam P2P (`ISteamNetworkingMessages002`) + attestation; `GAME` channel uses `DS_P2P_SEND_UNRELIABLE_NO_DELAY`.
- `engine/symbols/11.01.36.json` & `11.01.36.aliases.json`: Canonical 11.01.36 symbol tables used to bridge `bh/` runtime code onto local game versions.
- `build/work/build/official-game/src/`: Local decompiled game source (`11.01.17529`); `build/work/build/dopamine-overlay/`: symbol-bridged runtime overlay actually compiled into the client.
- `build/storage/boot.txt`: Latest client playtest log (`bh:`, `online training:`, `p2p:`, `dopamine perf:`).

## Verified Commands
- Unit & Haxe `--interp` 2-peer sync tests (~9s): `python3 -m unittest discover -s pipeline/tests -v`
- Full native client build (~8 min, outputs `build/client/DopamineBH`): `python3 dopamine.py build`

## Conventions & Decisions
- All runtime files under `engine/official/runtime/bh/` and `nc_layer.py` patches use **11.01.36 canonical symbol IDs**; always verify bridged IDs in `build/work/build/dopamine-overlay/` after building.
- Prefer unobfuscated/aliased game APIs over raw `var_XXXX` / `method_XXXX` IDs whenever available.
- Keep `TestOnlineTrainingSync` in `pipeline/tests/test_pipeline.py` covering every rollback, menu-sync, and packet-loss regression.

## Gotchas & Pitfalls
- **Symbol bridge non-1:1 mappings:** Never copy `var_XXXX` IDs directly from `build/work/build/official-game/src/` into `engine/official/runtime/bh/` without checking `11.01.36.json` (e.g., `TrainingManager.var_15255` -> `var_15256`, `GameCore.var_883` -> `var_880`, `Entity.var_14131` did not bridge 1:1).
- **Non-snapshotted training state:** `SavedGameState` does not save `TrainingManager` (bot reset timer + reaction flags), `HeroType` swaps, or `ScreenTrainingMenu` settings; `TrainingSync` snapshots/restores them on `(stepFrame % 5) == 1` / `beforeRollback`.
- **`Hooks.inputSampling` early return:** Listeners returning `true` skip `PlayerInput.method_8299`'s `var_14079` update and `Hooks.inputSampled` fire — listeners must emit both explicitly.
- **Git sandbox quirk:** Writing `.git/index.lock` (`git add`/`git commit`) fails inside the sandbox with `Read-only file system` and needs `BypassSandbox: true`.
