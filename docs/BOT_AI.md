# Vanilla Bot AI & DopamineBH Humanisation Architecture

Reference documentation for Epic `#17` (`#12` Bot AI audit, `#13` human-likeness metrics & baseline, `#14` deterministic reaction/error humaniser, `#15` decoupled playstyles & difficulty profiles).

> Note: Vanilla AS3-to-Haxe game sources are decompiled locally into gitignored `build/work/build/official-game/src/`. All DopamineBH `BotHumaniser` and `BotHumanMetrics` hooks in `engine/tools/nc_layer.py` use un-obfuscated public method anchors or structural runtime reflection (zero `var_*` / `method_*` identifiers in owned runtime modules).

---

## 1. Vanilla Bot Execution Loop (`#12`)

During each 16 ms simulation tick in `GameCore`, for every local bot entity:

1. `GameCore` ticks `Brain.Think(timeMs)`.
2. `GameCore` calls `PlayerInput.method_8330(timeMs)` (the input sampling step), which reads `mBotInput` (`Brain.mKeyboardInput.mIsDownState | mActionThisFrame`), emits `InputState` into `mConfirmedInputs` / `mPendingInputs`, clears `mActionThisFrame`, and fires `Hooks.inputSampled`.

### `Brain.Think(timeMs)` Cadence

- **Decision interval**: Full state-machine evaluation is throttled to **48 ms** (3 ticks at 60 Hz). On intermediate ticks, `Think()` returns early without clearing `mKeyboardInput.mIsDownState`.
- **Active power / dodge hold loop**: While `mPowerAction != 0`, `Think()` runs every tick to release charged heavies (`mReleaseSmashTime`) or cancel on stun.
- **State transitions**: `Think()` ticks `mCurrState.TickState(timeMs)` (`HardPursuit`, `HardRecovery`, `TrainerState`, etc.).

### Difficulty Tiers (`Brain.InitializeDifficulty`)

| `mDifficulty` | Vanilla Label | Key Behavior |
|---|---|---|
| `1` | Dummy / Stand | Clears input, returns immediately in `Think()` |
| `2` | Pathetic | Slow smash release (`500..1500 ms`), dodges disabled |
| `3` | Weak | Light+down+neutral subset, dodges disabled |
| `4` | Easy | Basic attacks, dodges disabled, `mCatchThrownChance = 0` |
| `5` | Medium (`DEFAULT_DIFFICULTY`) | Dodging enabled (`mDodgeChance = 0.15`, `mDodgeInterval = 25`), `mReleaseSmashMinTime = 200` |
| `6` | Hard | `mDodgeChance = 0.9`, `mDodgeInterval = 16`, `mCatchThrownChance = 1`, instant smash release (`0`) |
| `7` | Extreme | Higher aggression, `mDodgeChance = 1.0`, fast item checks (`75 ms`) |
| `8` | Chosen | Full tech bitmask (including aerial/chase/dash options), `mFleeUntilTime = 0` |
| `9` | Evasive | Training evasive profile |
| `10..15` | Training Drills | `mbUseTrainerState = true` (`TrainerState`) |
| `16..17` | Sparring / Tutorial | Low-tier tutorial AI (`mbDisableDodge = true`) |
| `99` | Non-attacking | `mbDisableAttack = true`, `mbDisableDodge = true`, `mbDisableAllPickup = true` |

---

## 2. Why Vanilla AI Feels Non-Human

1. **Clairvoyant Hitbox Prediction (`Brain.CheckNeedToDodge`)**: Calls `PredictWillHit(param1, mOwnerEnt)` on the opponent's active power, thrown items, and proximity mines, initiating dodges with exact frame-level hit geometry (`16 ms` reaction in simulation) instead of human visual reaction latency (`120–300+ ms`).
2. **Fixed 48 ms Polling & Modulo Attack Gates (`Brain.FirePowers`)**: `FirePowers` suppresses attacks on rigid modulo timers (`% 5600 < 48` Weak, `% 4900 < 48` Easy, `% 4100 < 48` Medium) combined with uniform RNG, creating mechanical rhythm.
3. **Zero Execution Errors**: Never drops tight button presses, mis-inputs a direction, or holds a charge slightly late.
4. **No Playstyle Variance**: All bots at a given `mDifficulty` share identical decision biases (no aggressive vs defensive vs edge-guarder vs sig-heavy profiles).

---

## 3. Hook Points, Scope & Rollback Determinism (`#14`, `#15`, `#17`)

All patches live in `engine/tools/nc_layer.py` and `engine/official/runtime/bh/platform/`:

| Hook / Module | Purpose |
|---|---|
| `PlayerInput.hx` (`BotHumaniser.filterSample`) | Filters `mBotInput` bits in `PlayerInput` without mutating `Brain.mKeyboardInput.mIsDownState`, so `Brain` never re-reads its own delayed bits. Active in both Training Mode and local/custom CPU matches (`mGameState` replay flags `1024 \| 2048 \| 8192` excluded). |
| `Brain.InitializeDifficulty()` (`onInitDifficulty`, `bindBrain`) | Maps Training Menu `Human (Easy..Chosen)` ranks (`101..104`) to vanilla difficulties (`4, 5, 6, 8`), captures base `Brain` parameters, and applies difficulty override + playstyle modifiers. |
| `Brain.Think(param1)` (`onBrainThink`) | Refreshes `Brain` playstyle/mode parameters live when toggled mid-match, skipping trainer drills (`1`, `10..15`, `99`). |
| `Brain.CheckNeedToDodge(param1)` (`shouldSuppressDodgeCheck`) | Probabilistically suppresses frame-1 clairvoyant `PredictWillHit` dodges per difficulty and playstyle. |
| `Brain.FirePowers(param1)` (`shouldThrottleFirePower`) | Shapes attack pacing per difficulty and playstyle (`Aggressive` lowers throttle, `Defensive` raises throttle, `Edge-Guarder` unthrottled on airborne targets). |
| `GameCore.hx` (`Hooks.rollback` -> `BotHumaniser.onRollbackFrame`) | Snapshots per-entity `BotState` (`MAX_SNAPSHOTS = 64`) each frame and rewinds queues/reaction/error timers on P2P rollback (plus automatic per-entity rewind on re-evaluated frames). |
| `TrainingMenu.hx` & `TrainingSync.hx` | Exposes `Bot Humanisation` (`Off`, `Auto (Difficulty)`, `Pushover`, `Medium`, `Hard`, `Godlike`) and `Bot Playstyle` (`Balanced`, `Aggressive`, `Defensive`, `Edge-Guarder`, `Sig-Heavy`), persisted via `ModSettings` (`botHumaniser`, `botPlaystyle`) and synced over P2P via `CMD_HUMANISER = 10` and `CMD_PLAYSTYLE = 11`. |
| `ScreenTrainingMenu.hx` | Adds `Human (Easy)` (`101`), `Human (Medium)` (`102`), `Human (Hard)` (`103`), and `Human (Chosen)` (`104`) to `BOT_ATTACK_LABELS`. |
| `Hooks.dropdownBuilt` (`ScreenParty.hx`) | Adds `Bot Human: ...` and `Bot Style: ...` selector rows to bot portraits (`player.IsABot()`) in local/custom lobbies. |
| `OnlineTraining.entityBrain(ent)` | Resolves an entity's `Brain` via structural reflection (`Std.isOfType(..., Brain)`) instead of hardcoded FFDec field names. |

### Difficulty Modes & Playstyles (`#15`)

- **Difficulty Modes (`BotHumaniser.NAMES`)**:
  - `Off` (`0`): Leaves vanilla bot behavior untouched (unless a per-bot `Human (Easy..Chosen)` rank `101..104` is selected).
  - `Auto (Difficulty)` (`1`): Humanises at the bot's vanilla difficulty (`Pathetic..Chosen`).
  - `Pushover` (`2`), `Medium` (`3`), `Hard` (`4`), `Godlike` (`5`): Overrides reaction delay window (`14..24`, `7..14`, `5..10`, `3..7` frames), execution error rate (`18%`, `5%`, `2%`, `1%`), dodge suppression (`45%`, `20%`, `10%`, `5%`), attack throttle (`20%`, `6%`, `2%`, `0%`), and `Brain` parameters.
- **Playstyles (`BotHumaniser.PLAYSTYLES`)**:
  - `Balanced` (`0`): Unbiased humanised baseline.
  - `Aggressive` (`1`): `-1` frame min/max reaction, half attack throttle, `+6%` dodge suppression, lower flee/min-range spacing.
  - `Defensive` (`2`): `+18%` attack throttle, `-8%` dodge suppression, higher flee/dodge chance and shorter dodge interval.
  - `Edge-Guarder` (`3`): Zero flee time, `0%` attack throttle against airborne targets, higher item-catch chance.
  - `Sig-Heavy` (`4`): `35%` grounded Light-to-Heavy substitution (`sigBiasPct`), longer smash hold window and range.
- **Safety & Determinism**:
  - Uses deterministic hash PRNG (`BotHumaniser.detRand`) seeded from `OnlineTraining.seed` or `GameCore.mRandomSeed`.
  - Enforces monotonic delivery timestamps so variable reaction delays never cause Head-of-Line out-of-order bursts.
  - Suppresses execution errors when `offStage == true` (`HardRecovery`) to prevent artificial self-SDs.
  - Host-only bot filtering in Online Training (`OnlineTraining.localSlot == 0`).

---

## 4. Baseline Metrics (`#13`)

`BotHumanMetrics.compute(match)` computes per-entity metrics from `GameReviewMatch` events (`ReplaySimMain.hx` also emits `humanMetrics` in `.jsonl` output):

- `reactionTime`: `samples`, `minMs`, `maxMs`, `meanMs`, `p50Ms`, `p90Ms`, `subHumanRate` (share `< 130 ms`).
- `aps`, `apsVariance`, `inputApsAvg`, `inputApsMedian`.
- `inputEntropy` (Shannon bits across action/power symbols) & `repeatedPatternRate` (4-symbol repeated bigrams).
- `punishConversionRate`, `offstageAttackRate`, `sigRate`, `dodgeEntropy`, `dodgeDistribution`, `diDistribution` (captured from victim `FindInputStateForTime` on `EV_HIT` in `GameReviewRecorder.onDamage`).

Measured via deterministic 48-second (3,000-frame @ 60 Hz, 75-frame encounter spacing, `seed = 9001`) Haxe `--interp` simulation (`pipeline/tests/fixtures/TestBotHumaniserMain.hx` driving `BotHumaniser` + `FakeBrain(mDifficulty=5)` + `BotHumanMetrics`):

| Profile | Reaction min / p50 / p90 / mean (ms) | `subHumanRate` (`<130ms`) | `aps` | `punishConv` | `offstageAtk` | `sigRate` | `dodgeEntropy` |
|---|---|---|---|---|---|---|---|
| Vanilla (`Off`) | `16 / 16 / 16 / 16.0` | `1.000` | `0.8` | `0.487` | `0.000` | `0.000` | `1.883` |
| `Pushover` | `256 / 336 / 384 / 329.8` | `0.000` | `0.3` | `0.154` | `0.000` | `0.000` | `0.811` |
| `Auto + Balanced` (Medium) | `144 / 208 / 224 / 196.4` | `0.000` | `0.4` | `0.154` | `0.000` | `0.000` | `1.891` |
| `Hard` | `96 / 144 / 176 / 138.1` | `0.421` | `0.4` | `0.205` | `0.000` | `0.000` | `1.891` |
| `Godlike` | `64 / 96 / 112 / 94.3` | `1.000` | `0.4` | `0.256` | `0.000` | `0.000` | `1.392` |
| `Auto + Aggressive` | `128 / 176 / 208 / 179.4` | `0.105` | `0.4` | `0.179` | `0.000` | `0.000` | `1.811` |
| `Auto + Defensive` | `128 / 208 / 224 / 190.9` | `0.067` | `0.3` | `0.103` | `0.000` | `0.000` | `1.971` |
| `Auto + Edge-Guarder` | `144 / 192 / 224 / 197.1` | `0.000` | `0.4` | `0.179` | `0.400` | `0.000` | `1.891` |
| `Auto + Sig-Heavy` | `144 / 208 / 224 / 196.4` | `0.000` | `0.4` | `0.154` | `0.000` | `0.556` | `1.891` |
