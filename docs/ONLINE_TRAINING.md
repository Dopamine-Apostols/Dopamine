# Online Training Mode (2v2 P2P)

DopamineBH includes a serverless **Online Training Mode** built for **2v2 team combo practice** between two Steam friends (Host + Guest on Team 1 vs. Training Dummy on Team 2, with **2v2 Team Damage ON** by default and toggleable live).

It runs peer-to-peer over Steam's `ISteamNetworkingMessages` (no external game server, zero extra packets sent to Ubisoft/Blue Mammoth Games), with rollback netcode, desync checking, synced training settings, shared pause/frame-stepping, and mid-session map switching.

---

## Network Modes (3-Way Mode)

Online Training **does not** replace official servers. You can choose how DopamineBH connects in **DopamineBH Studio** (`Settings -> Online Mode`) or via CLI:

| Mode | Studio Label | CLI Flag | Official BMG Servers | Steam P2P Online Training |
|---|---|---|---|---|
| `official` (default) | **Official + P2P** | `python3 dopamine.py run` | Enabled (`EncryptedAppTicket`) | Enabled |
| `p2p` | **P2P Only (No BMG)** | `python3 dopamine.py run --mode p2p` (or `--p2p`) | **Blocked** (`-forceoffline` + `NetGuard`) | Enabled |
| `offline` | **Offline (Isolated)** | `python3 dopamine.py run --offline` | **Blocked** | **Disabled** |

Use **P2P Only** when you want to practice 2v2 combos with a Steam friend without connecting to official Ubisoft/BMG servers (for zero official-server ban risk or while testing `.swz` data mods).

---

## How to Use

1. Both players launch DopamineBH (in **Official + P2P** or **P2P Only** mode) with Steam running and logged in.
   - Or click **2v2 Online Training** directly on the **DopamineBH Studio** Dashboard (automatically uses **P2P Only** if Studio was set to Offline, and opens the panel on the Main Menu; CLI: `python3 dopamine.py run --mode p2p --online-training`).
2. Open the **2v2 Online Training** panel from any of:
   - The **2V2 ONLINE TRAINING** button on the Main Menu (or **`Y` / Triangle** on controller)
   - Right-clicking a friend in **Social Hub -> Friends** (**2v2 Online Training**)
   - Pressing **`F8`** anywhere (rebindable via **Keys** inside the panel), or **Training Settings -> Online Training 2v2 (F8)**
3. Friends running the same DopamineBH version are probed automatically and sorted first with a **`[DopamineBH]`** badge. Pick a starting map if desired, search/scroll the friend list (mouse, keyboard, or controller D-Pad), and click **Invite**.
   - Inviting a friend who does not run DopamineBH fails within **4 seconds** with a clear message instead of waiting 30 seconds.
   - Your friend receives a persistent **2v2 Training Invite** notification with the map name, a **30s countdown**, and **Accept / Decline** buttons.
4. Both clients leave any current local match and launch into the selected map with a shared deterministic RNG seed:
   - **Team 1**: Host + Guest (human players)
   - **Team 2**: Training Dummy Bot
   - **2v2 Team Damage**: ON by default (toggleable in the panel or Training Settings, synced live to both peers).
5. Shared controls during a session (rebindable in the panel's **Keys** view):
   - **`F7`** (default): Shared pause / unpause (also pauses both peers automatically when either opens the Pause or Training menu).
   - **`F6` / `F5`** (default): Shared frame-step forward / backward.
   - **Training Settings** (bot AI, reactions, damage, reset damage/position, item spawns, Bot DI/Recovery): Broadcast and applied on the exact same simulation frame on both PCs.
   - **Switch Map** (in the panel): Either player can switch maps mid-session; both peers relaunch cleanly on the new map.

---

## Architecture Overview

| Layer | Files | Responsibility |
|---|---|---|
| **3-Way Network Mode** | `dopamine.py`, `launcher/core/src/config.rs`, `launcher/core/src/app.rs` | `onlineMode` (`official` / `p2p` / `offline`) with backward compatibility for legacy `offlineMode` configs; sets `DOPAMINE_ONLINE_MODE` and `DOPAMINE_STEAM_P2P`. |
| **Native Steam P2P** | `native/common/dopamine_steam.h`, `native/common/dopamine_steam.c`, `native/common/dopamine_ane.c` | Cross-platform `ISteamNetworkingMessages002` + `ISteamFriends017` + `ISteamUtils010` bindings reusing the existing Steam session (or opening a P2P-only Steam session without file attestation in `p2p` mode). |
| **Control & Handshake** | `engine/official/runtime/port/runtime/NcSteam.hx`, `NcTrainLink.hx` | Steam friend filtering, reliable JSON control channel (`0`: `invite`, `accept`, `decline`, `cancel`, `start`, `map`, `bye`), unreliable game channel (`1`), and local UDP loopback test transport. |
| **P2P Rollback Engine** | `engine/official/runtime/bh/platform/net/P2PSession.hx`, `RemoteInput.hx` | Redundant 10-frame input window, adaptive input delay from RTT, bounded prediction lead (`MAX_PREDICTION = 8`), native `GameCore.CheckShouldRollback` rewinding, frame-scheduled reliable commands, and 30-frame FNV-1a desync detection. |
| **2v2 Match Setup & Sync** | `engine/official/runtime/bh/platform/OnlineTraining.hx`, `net/PeerTraining.hx`, `net/TrainingSync.hx` | `[Host, Guest, Dummy]` record merge, `Team 1 / Team 2` + `mFlags` Team Damage setup, deterministic seed hook (`GameCore.method_2923`), `TrainingManager` multi-human bot check, deterministic `DummyDrift`/`DummyRecovery`, and menu/pause/step sync. |
| **In-Game UI** | `engine/official/runtime/bh/platform/OnlineTrainingPanel.hx`, `TrainingMenu.hx` | `F8` `UiKit` overlay for invites, friends list, live P2P telemetry (ping, delay, rollbacks, desyncs), 2v2 Team Damage toggle, and mid-session map picker. |

---

## Local 2-Instance Loopback Testing (No Second Steam Account Needed)

You can test the full handshake, 2v2 spawn, rollback netcode, desync check, and training sync locally on one machine using `DOPAMINE_TRAIN_UDP` (`<local_port>:<peer_port>:<host|guest>`) and `DOPAMINE_TRAIN_AUTO=1`:

```bash
# Terminal 1 (Host)
DOPAMINE_TRAIN_UDP=27901:27902:host DOPAMINE_TRAIN_AUTO=1 \
  python3 dopamine.py run --offline --storage build/storage-host

# Terminal 2 (Guest)
DOPAMINE_TRAIN_UDP=27902:27901:guest DOPAMINE_TRAIN_AUTO=1 \
  python3 dopamine.py run --offline --storage build/storage-guest
```

Both instances automatically invite/accept over `127.0.0.1` UDP and spawn together into 2v2 training. Check `build/storage-host/boot.txt` and `build/storage-guest/boot.txt` for `online training:` and `p2p:` logs.

---

## Cross-OS Verification Matrix & Notes for Testers

All three OS backends are implemented in `native/common/dopamine_steam.c` (reusing the active Steam handle so Steam is never double-initialized):

| OS | Steam Library | Dispatch / Binding | Verification Notes |
|---|---|---|---|
| **Linux (`x86_64`)** | `steamclient.so` (native Linux Steam client) | `ISteamClient` vtable (`[9]` `GetISteamUtils`, `[12]` `GetISteamGenericInterface`) -> `ISteamNetworkingMessages002`, `ISteamNetworkingUtils004`, `ISteamNetworkingSockets012`, `ISteamFriends017`, `ISteamUtils010`. Incoming session requests are captured both via `SetConfigValue(204, ...)` and callback `1251` in `Steam_BGetCallback`. | Verify with a live Steam session (`python3 dopamine.py run --mode p2p`, press `F8`, confirm Steam shows `READY` and friends list populates). If a future Steam client shifts a `steamclient.so` vtable slot, check stderr for `steam p2p (linux):`. |
| **Windows (`x86_64`)** | `steam_api64.dll` (Brawlhalla Steam depot) | Flat C exports (`SteamAPI_SteamNetworkingMessages_SteamAPI_v002`, etc.). Incoming session requests are captured both via `SetGlobalCallback_MessagesSessionRequest` and callback `1251` in `SteamAPI_ManualDispatch_GetNextCallback`. | Build with `python3 dopamine.py build` on Windows, launch in `p2p` or `official` mode, press `F8`, confirm Steam shows `READY` and test invite/accept with a Steam friend. |
| **macOS (`arm64` / `x86_64`)** | `libsteam_api.dylib` (`SteamAir.framework`) | Flat C exports (`dlsym`) with fallbacks (`SteamNetworkingUtils` `v004`/`v003`, `SteamNetworkingSockets` `v012`/`v009`, `SteamUtils` `v010`/`v009`). | **Needs macOS host verification**: Brawlhalla's macOS bundle ships an older `libsteam_api.dylib` (`SteamUser_v021`). If `SteamNetworkingMessages_SteamAPI_v002` is absent in the bundled dylib, `steam p2p (macos): missing ...` will log to stderr and `NcSteam.open()` will return `-2` cleanly without crashing (use `DOPAMINE_BH_STEAM_DYLIB` to point at a newer `libsteam_api.dylib` if needed). |
