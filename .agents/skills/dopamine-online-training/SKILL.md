---
name: dopamine-online-training
description: >-
  Use this skill when maintaining, debugging, or extending DopamineBH's 2v2 P2P
  Online Training mode (P2PSession, TrainingSync, PeerTraining, DummyDrift,
  DummyRecovery, ScreenTrainingMenu, NcTrainLink), investigating online desyncs,
  or adding FFDec symbol references under engine/official/runtime/bh/.
---

# DopamineBH Online Training Maintenance & Desync Debugging

## 1. Triage Desyncs From `build/storage/boot.txt` First

Before theorizing, extract the playtest timeline:

```bash
grep -n "bh:\|online training:" build/storage/boot.txt
```

Read the session summary line (`rollbacks=..., deepest=..., waits=..., desyncs=..., ping=..., delay=...`):
- `waits == 0` with `DESYNC`: **Not** a packet-drop stall — suspect non-snapshotted rollback state, `Hooks.inputSampling` skipping `inputSampled`, asymmetric `mClientEnt` logic, or preview-hitch clock drift (`delay=2f` at low ping).
- `waits > 0` with `DESYNC`: Suspect `P2PSession` input window, `remoteConfirmedFrame` continuity, out-of-order prediction overwrite, or pause/rewind trimming.
- Check `bh: dummy drift ...` / `bh: dummy recovery ...` and menu open/close timestamps immediately preceding the first `DESYNC at frame N`.

## 2. Rollback & Determinism Checklist

Vanilla Brawlhalla Training Mode is offline-only, so several systems are **omitted** from `SavedGameState` / `SavedEntityState`:
- **Never mutate simulation state outside `GameCore`'s sim loop:** Gameplay commands (`CMD_SETTING`, `CMD_PLAYER_EQUIP`, `CMD_SWAP_HERO`, `CMD_TEAM_DAMAGE`, `CMD_DRIFT`, `CMD_RECOVERY`) must execute inside `P2PSession.onSimStep` / `TrainingSync.onSimStep` in canonical `(senderSlot, seq)` order.
- **Snapshot non-serialized state on `(stepFrame % 5) == 1`:** Anything mutated during simulation that `SavedGameState` / `SavedEntityState` does not save (`TrainingManager.var_15255` reset deadline, `mbTrainingBotShouldJump/Dodge/Attack`, `HeroType` swaps, `ScreenTrainingMenu` toggles) must be captured in `TrainingSync.onSimStep` and restored in `TrainingSync.beforeRollback`.
- **Reset managers on match launch:** `GameCore` reuses `mTrainingManager` across matches; clear its timer and reaction flags in `PeerTraining.resetTrainingDefaults`.
- **Menu UX while paused:** Queue mutations for `P + 1` and surface pending values in `ScreenTrainingMenu` via `Hooks.trainingRowValue` / `Hooks.trainingRowState` (`TrainingSync.onMenuRowValue` / `onMenuRowState`) so UI updates immediately without mutating live simulation state mid-pause.
- **`Hooks.inputSampling` early-return rule:** `PlayerInput.method_8299` returns immediately when a `Hooks.inputSampling` listener returns `true`. Any listener that handles a sample (e.g., `DummyDrift`, `DummyRecovery`) **must** set `state.var_14079 = bits` and call `Hooks.inputSampled.fire3(state, time, bits)` before returning `true`, or Host will drop those dummy inputs on Guest.

## 3. P2P Netcode Invariants (`P2PSession.hx`)

- **Contiguous confirmation only:** Never fabricate `hold` inputs across gaps or advance `remoteConfirmedFrame` past missing frames; buffer out-of-order frames in `remoteInputs` / `remoteBotInputs` and advance `remoteConfirmedFrame` strictly via `while (remoteInputs.exists(remoteConfirmedFrame + 1) ...)`.
- **Ack-driven retransmission:** Keep `sendLocalInputs` driven by `min(upToFrame - REDUNDANCY + 1, peerAckFrame + 1)` chunked to `MAX_FRAMES_PER_PKT = 64` (safe under MTU), and never prune `localInputs` before `peerAckFrame - REDUNDANCY`.
- **Out-of-order prediction safety:** Prediction fill and rollback refresh loops must preserve already-received `remoteInputs` / `remoteBotInputs` entries instead of overwriting them with an older `hold`.
- **Protocol compatibility:** `PKT_INPUT` already carries `remoteConfirmedFrame` as an `int` ack and a `byte` count; preserve `NcTrainLink.PROTOCOL` unless wire layout changes.

## 4. FFDec Symbol Bridge & Overlay Audit

Files under `engine/official/runtime/bh/` use **11.01.36 canonical FFDec IDs**, translated into `build/work/build/dopamine-overlay/` for the local Brawlhalla version (`11.01.17529`).

1. Prefer aliased/unobfuscated APIs (`Entity.LoadHeroType`, `HeroType.gHeroTypesByID`, `mbTrainingBotShouldJump`).
2. When an obfuscated `var_XXXX` / `method_XXXX` is unavoidable, look up its canonical 11.01.36 ID in `engine/symbols/11.01.36.json` and `engine/symbols/11.01.36.aliases.json` (never copy an ID blindly from `build/work/build/official-game/src/`).
3. After `python3 dopamine.py build`, always audit the translated overlay file against the local decompiled class:
   ```bash
   grep -n "var_\|method_" build/work/build/dopamine-overlay/bh/platform/net/TrainingSync.hx
   ```
   Confirm every translated ID matches its declaration in `build/work/build/official-game/src/<Class>.hx`.

## 5. Verification Loop

1. Add or update 2-peer deterministic Haxe `--interp` tests in `TestOnlineTrainingSync` (`pipeline/tests/test_pipeline.py`).
2. Run the full unit test suite (~9s):
   ```bash
   python3 -m unittest discover -s pipeline/tests -v
   ```
3. Build the native client and audit overlay symbols:
   ```bash
   python3 dopamine.py build
   ```
