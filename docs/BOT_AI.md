# Bot AI & Humanisation Architecture

Documents the vanilla Brawlhalla CPU AI classes, why vanilla bots feel mechanical, the hook points wired via `engine/tools/nc_layer.py`, and how `BotHumaniser` and `BotHumanMetrics` operate (Issues #12, #13, #14, #17).

## 1. Vanilla AI Pipeline (Generated Tree)

Because game sources are decompiled locally from `BrawlhallaAir.swf` into gitignored `build/work/build/official-game/src/`, no game source is committed to the repo. In the generated tree (`REF_VERSION = "11.02.96325"` in `pipeline/build_client.py`):

- **`Entity.hx` (`Entity.new`)**: Spawns `m18kwNUcbJumped_protected = new Brain(owner, this, mPlayerInput, botDifficulty, ...)` and calls `Initialize()` when `(mEntFlags & Entity.BOT) != 0`.
- **`Brain.hx`**:
  - **`InitializeDifficulty()`**: Switches on `mDifficulty` (`1` Dummy, `2` Pathetic, `3` Weak, `4` Easy, `5` Medium, `6` Hard, `7` Extreme/Coward, `8` Chosen, `9` Evasive, `10..15` Trainer modes, `16..17` Tutorial/Strikeout, `99` Non-attacking). Sets capability bitmasks, `mDodgeChance`, `mDodgeInterval`, `mReleaseSmashMinTime`, `mAllowPowerMinTime`, `mCatchThrownChance`, and `mCheckItemInterval`.
  - **`Think(param1:UInt)`**: Polls every `48 ms` (`mNextThinkTime = param1 + 48`), clears `mKeyboardInput`, runs `mCurrState.TickState(param1)`, and writes directional/action commands onto `mKeyboardInput` (`KeyboardInput.Left()`, `Right()`, `method_6058()`, `ClearInput()`).
  - **AI State Classes (`Class_190.hx`, `Class_191.hx`, `Class_671.hx`)**: Directly compare `brain.mDifficulty` against `1..8` (e.g., `mDifficulty == 8` for Chosen-tier dodge/punish timings, `mDifficulty > 5` for aggressive checks).
- **`PlayerInput.hx` (`method_8330(param1:UInt)`)**:
  - Fires `Hooks.inputSampling` at entry (used by `DummyDrift` and `DummyRecovery` to override the training dummy).
  - Samples `mBotInput.mIsDownState | mBotInput.mActionThisFrame` and clears `mBotInput.mActionThisFrame = 0`, folds into `_loc7_`, commits `InputState` (`var_14154`), and fires `Hooks.inputSampled`.

### Why Vanilla Bots Play Non-Human

1. **Zero-frame reaction within polling cadence**: Once `Brain.Think()` sees a threat or opening (every 48 ms), inputs land on `mBotInput` immediately on the next `16 ms` tick without human reaction latency (`~150-300 ms`).
2. **No execution variance on active frames**: Once a difficulty tier enables a capability bit (especially `Hard`/`Extreme`/`Chosen` with `0 ms` smash/power hold floors), execution never drops fresh input edges.
3. **Hard-coded tier thresholds**: `101..104` cannot simply be left in `Brain.mDifficulty` because `InitializeDifficulty()` skips all `case` branches and state classes check `mDifficulty == 8` / `<= 4` / `> 5`.

## 2. Hook Points in `engine/tools/nc_layer.py`

All hooks use aliased names (`Brain`, `InitializeDifficulty`, `mDifficulty`, `PlayerInput`, `mBotInput`, `mIsDownState`, `mActionThisFrame`, `ScreenTrainingMenu`, `BOT_ATTACK_LABELS`) so `pipeline/symbol_bridge.py` translates across game updates cleanly:

1. **`Brain.hx` (`InitializeDifficulty`)**:
   `mDifficulty = bh.platform.BotHumaniser.bindBrain(this, mDifficulty);`
   Records any Human rank (`101..104`) per `mEntID` and returns the corresponding vanilla difficulty (`4/5/6/8`) so `Brain` and its state classes run with real AI flags and tier behaviour.
2. **`PlayerInput.hx` (`method_8330`, `mBotInput` block)**:
   Filters `mBotInput.mIsDownState | mBotInput.mActionThisFrame` through `BotHumaniser.filterSample(this, param1, _bhBotBits)` **without** mutating `mBotInput.mIsDownState` (preserving `Brain`'s `KeyboardInput.mbHoldingLeft`/`mbHoldingRight` state). Runs after `Hooks.inputSampling` (`DummyDrift`/`DummyRecovery`) and before `Hooks.inputSampled` (`GameReviewRecorder`, `InputDisplay`, `P2PSession`).
3. **`ScreenTrainingMenu.hx`**:
   Appends `[101, 102, 103, 104]` (`Human (Easy)`, `Human (Medium)`, `Human (Hard)`, `Human (Chosen)`) to `BOT_ATTACK_LABELS` and keeps `Bot_Constraint` (Attack Restrictions) enabled for `101..104`.

## 3. Runtime Modules

- **`BotHumaniser` (`engine/official/runtime/bh/platform/BotHumaniser.hx`)**:
  - Maintains per-entity rollback-safe input histories (`{srcFrame, deliverFrame, raw, bits}`) keyed by `srcFrame`, rewinding entries with `srcFrame >= frame` on P2P rollback and avoiding FIFO head-of-line blocking when per-frame reaction delays vary.
  - Injects deterministic execution errors on fresh input edges (`bits & ~prevRaw`) instead of zeroing held movement keys.
  - Seeds offline matches from `GameCore.mRandomSeed` and online training matches from `OnlineTraining.seed`.
- **`BotHumanMetrics` (`engine/official/runtime/bh/platform/BotHumanMetrics.hx`)**:
  - Consumes `GameReviewMatch` events (millisecond timestamps: `EV_POWER_USE = 5`, `EV_HIT = 6`, `EV_DODGE = 1`).
  - Computes per-entity APS, 1-second APS variance, action+dodge Shannon entropy, consecutive bigram repetition rate, whiff punish conversion rate (within `500 ms`), reaction time distribution (within `1000 ms`), and dodge direction distribution.
  - Exposed in headless replay analysis via `python3 dopamine.py replay-sim <replay> <out.jsonl>`.
