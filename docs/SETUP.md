# Setup, CLI & Updating Guide

## Prerequisites

- A legal Steam installation of Brawlhalla (tested with `11.01.17529` on Windows, Linux, and macOS Steam).
- Python 3.11+, Clang/LLVM (or GCC) C & C++ toolchain, and Rust (`cargo`) to build `DopamineBH Studio`.

---

## Per-OS Installation

### Windows (`x86_64`, MSYS2 CLANG64 — no admin required)

- **One-Click Installer**: Build or run `dist/DopamineBH-Setup-x64.exe` (`python dopamine.py installer`). The self-contained Setup wizard installs **DopamineBH Studio** into `%LOCALAPPDATA%\DopamineBH`, automatically installs Python 3.12 (user scope) and MSYS2 CLANG64 + static HashLink libraries if missing, bootstraps the portable `.tools/` toolchain (`dopamine.py setup`), creates Start Menu & Desktop shortcuts, and registers a per-user uninstaller — with zero administrator privileges required. Supports headless CLI flags (`DopamineBH-Setup-x64.exe --silent --dir <path>`).
- **Manual Setup**:
  1. Install Python 3.11+ (`winget install Python.Python.3.12`) and MSYS2 (`winget install MSYS2.MSYS2`).
  2. Install the CLANG64 LLVM toolchain and static HashLink dependencies in an MSYS2 shell (or `C:\msys64\usr\bin\bash.exe -lc`):
     ```bash
     pacman -S --needed --noconfirm mingw-w64-clang-x86_64-clang mingw-w64-clang-x86_64-lld mingw-w64-clang-x86_64-llvm mingw-w64-clang-x86_64-libpng mingw-w64-clang-x86_64-libjpeg-turbo mingw-w64-clang-x86_64-libuv mingw-w64-clang-x86_64-zlib
     ```
  3. Add `C:\msys64\clang64\bin` to your User `PATH`.
  4. For building `DopamineBH Studio` from source, install Rust (`rustup`) with the matching LLVM target: `rustup default stable-x86_64-pc-windows-gnullvm`.
  5. DirectX 11 (`d3d11`, `dxgi`, `d3dcompiler`) and Windows SDK import libraries are bundled with MSYS2 CLANG64; `DopamineBH.exe` links `libpng`, `libturbojpeg`, `libuv`, `zlib`, and `libc++` statically so it runs standalone alongside `Adobe AIR.dll`.

### Linux (`x86_64`)

- **Flatpak Bundle (Recommended for SteamOS / Steam Deck, Bazzite, Fedora Silverblue/Kinoite, and immutable desktops)**:
  - Download `DopamineBH-linux-x86_64.flatpak` from GitHub Releases (or build it from source on Linux via `python3 dopamine.py installer --format flatpak`) and install per-user with zero host `-dev`/`-devel` packages:
    ```bash
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user DopamineBH-linux-x86_64.flatpak
    flatpak run io.github.dopamine_apostols.DopamineBH
    ```
  - **CLI access inside Flatpak**: `flatpak run --command=dopamine io.github.dopamine_apostols.DopamineBH doctor` (or `setup`, `build`, `run --offline`).
  - **Immutable `/app` vs writable data**: App code lives read-only in `/app/share/dopaminebh`, while `.tools/` (downloaded on first Setup), `build/` (`build/client/`, `build/storage/`, `build/mods/`, `build/dopamine-config.json`), and optional `ui-assets/` are stored in `$XDG_DATA_HOME/DopamineBH` (`~/.var/app/io.github.dopamine_apostols.DopamineBH/data/DopamineBH`) and preserved across Flatpak updates.
  - **Custom Steam library paths**: Standard Steam roots (`~/.steam`, `~/.local/share/Steam`, `~/.var/app/com.valvesoftware.Steam`) and `/run/media` (Steam Deck / Bazzite SD cards) are granted read-only by default. If your Brawlhalla library is on another mount (e.g. `/mnt/games`), grant read-only access with:
    ```bash
    flatpak override --user --filesystem=/mnt/games:ro io.github.dopamine_apostols.DopamineBH
    ```
  - **Steam Online & P2P inside Flatpak**: Flatpak runs each app in its own PID namespace, which normally causes `steamclient.so` to abort after ~7 s when talking to host Steam. DopamineBH solves this by compiling a small host-side `dopamine-steam-helper` binary and spawning it in the host PID namespace via `flatpak-spawn --host` (`--talk-name=org.freedesktop.Flatpak`), so **Official** online play and **Steam P2P** work out of the box with a **native** Steam client (including SteamOS / Steam Deck and Bazzite). Flatpak Steam (`com.valvesoftware.Steam`) still runs in its own separate PID namespace and is not reachable from outside its sandbox.
  - **Audio inside Flatpak**: Official Flatpak bundles pre-compile and include the open-source PE Wwise audio helper (`DopamineBH-Audio.exe` + `Adobe AIR.dll` under `/app/lib/dopaminebh/wine-audio/`), so `dopamine-audio-helper` works out of the box with host `wine` or Steam Proton via `flatpak-spawn --host` (no host `winegcc`/`wine64-tools`/`mingw-w64` required). If a local Flatpak bundle is built without `mingw-w64`, it falls back to compiling on the host via `flatpak-spawn --host` when host `winegcc`/`winebuild` or `x86_64-w64-mingw32-gcc` is installed. PipeWire / PulseAudio sockets and Discord Rich Presence IPC (`xdg-run/app/com.discordapp.Discord` and `xdg-run/discord-ipc-0`) are enabled by default.
  - **Updating Flatpak**: Studio's built-in self-updater is automatically disabled inside Flatpak (since `/app` is read-only). Download the newer `.flatpak` bundle and run `flatpak install --user DopamineBH-linux-x86_64.flatpak` (or `flatpak update io.github.dopamine_apostols.DopamineBH` when installed from a remote).
- **One-Click Native Installer**: Build or run `dist/DopamineBH-Setup-linux-x86_64` (`python3 dopamine.py installer`). The self-contained Setup wizard installs **DopamineBH Studio** into `$XDG_DATA_HOME/DopamineBH` (default `~/.local/share/DopamineBH`), detects your distro (`pacman` / `apt-get` / `dnf`, or user-local `brew` on **Bazzite / Fedora Atomic** with zero admin privileges or reboot) and installs missing C/C++/SDL2/HashLink packages (plus optional Wine or MinGW-w64 + Steam Proton for Wwise game audio; automatically rebuilds the audio helper via `dopamine.py build --helpers-only` if an existing client lacks it), bootstraps the portable `.tools/` toolchain (`dopamine.py setup`), installs `~/.local/bin/dopamine-studio`, Application Menu & Desktop `.desktop` entries, and writes `<install_dir>/uninstall-dopaminebh.sh`. Supports headless CLI flags (`./dist/DopamineBH-Setup-linux-x86_64 --silent --dir <path>`).
- **Manual System Packages**:
  - **Arch / CachyOS**: `clang gcc pkgconf python git rust sdl2 libglvnd libpng libjpeg-turbo libuv zlib libxkbcommon openssl fontconfig libxcb ttf-dejavu` (+ optional `wine` for Wwise game audio)
  - **Debian / Ubuntu**: `clang gcc g++ pkg-config python3 git cargo libsdl2-dev libgl-dev libpng-dev libturbojpeg0-dev libuv1-dev zlib1g-dev libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libfontconfig1-dev fonts-dejavu-core` (+ optional `wine wine64-tools` for Wwise game audio)
  - **Fedora**: `clang gcc gcc-c++ pkgconf-pkg-config python3 git cargo SDL2-devel mesa-libGL-devel libpng-devel turbojpeg-devel libuv-devel zlib-devel libxcb-devel libxkbcommon-devel openssl-devel fontconfig-devel dejavu-sans-fonts` (+ optional `wine wine-devel` for Wwise game audio)
  - **Bazzite / Fedora Atomic (Homebrew — no root or reboot required)**: `brew install sdl2-compat libpng jpeg-turbo libuv` (+ optional `brew install mingw-w64` to build the Wwise audio helper using Steam's built-in Proton runtime; links directly against host `/usr/lib64/libGL.so.1` and `/usr/lib64/libSDL2-2.0.so.0`)
  - Note: Native Wayland OpenGL works out of the box; if a compositor has SDL2/Wayland context issues, run with `SDL_VIDEODRIVER=x11`.

### macOS (`arm64` Apple Silicon / `x86_64` Intel — no admin required)

- **CI & Prebuilt Releases**: GitHub Actions CI and prebuilt GitHub Releases cover **macOS (`arm64` Apple Silicon)** (`macos-15`) only; GitHub retired `macos-13` Intel runners in December 2025. **macOS (`x86_64` Intel)** is supported via **source build only** (use Manual Setup + `python3 dopamine.py setup && python3 dopamine.py build` / `launcher` / `installer` locally).
- **One-Click Installer (`arm64`)**: Build or open `dist/DopamineBH-Setup-macos-arm64.dmg` (`python3 dopamine.py installer`) and run `Install DopamineBH Studio.app`. The self-contained Setup wizard installs **DopamineBH Studio.app** into `~/Applications/DopamineBH Studio.app` (or `/Applications`), ad-hoc signs the bundle, verifies Xcode CLT / Homebrew / Python 3.11+ / native HashLink libraries (`sdl2-compat`, `libpng`, `jpeg-turbo`, `libuv`, `zlib`) and optional Rosetta 2 (for the out-of-process `x86_64` Wwise audio helper), and bootstraps the portable `.tools/` toolchain (`dopamine.py setup`). Supports headless CLI flags (`DopamineBH-Setup-macos --silent --dir <path>`).
- **Manual Setup (Homebrew)**:
  ```bash
  brew install python@3.12 sdl2-compat libpng jpeg-turbo libuv zlib
  ```
  Plus Xcode Command Line Tools (`xcode-select --install`) and optional Rosetta 2 (`softwareupdate --install-rosetta`) on Apple Silicon for Wwise audio.

---

## CLI Reference (`dopamine.py`)

```bash
# 1. Bootstrap portable Haxe 4.3.7, HashLink 1.15 source, Heaps 2.1.0, JRE 21, and FFDec into .tools/
python3 dopamine.py setup
python3 dopamine.py doctor

# 2. Convert your local BrawlhallaAir.swf and compile the native AOT binary into build/client/DopamineBH
python3 dopamine.py build
#    (If you installed Wine after building, rebuild just the native helpers in ~1s:)
python3 dopamine.py build --helpers-only

# 3. Run an isolated offline smoke/benchmark run (writes telemetry to build/bench/storage/dopamine-telemetry.json)
python3 dopamine.py bench --seconds 35 --fps 120

# 4. Launch the client normally (or pass --offline for isolated saves & blocked network;
#    auto-loads enabled mods from build/mods-active/ via DOPAMINE_MODS_DIR — see docs/MODS.md)
python3 dopamine.py run

# 5. Build and launch the OS-specific DopamineBH Studio GUI
python3 dopamine.py launcher

# 6. Verify/test Steam Online attestation ticket generation
python3 dopamine.py online --ticket

# 7. Package the self-contained OS installer, Linux Flatpak bundle, or standalone updater into dist/
#    Linux   -> dist/DopamineBH-Setup-linux-x86_64       / dist/DopamineBH-Updater-linux-x86_64
#               (--format flatpak -> dist/DopamineBH-linux-x86_64.flatpak)
#    macOS   -> dist/DopamineBH-Setup-macos-<arch>.dmg   / dist/DopamineBH-Updater-macos-<arch>  (Releases ship arm64 only; x86_64 is source-build only)
#    Windows -> dist/DopamineBH-Setup-x64.exe            / dist/DopamineBH-Updater-windows-x64.exe
python3 dopamine.py installer
python3 dopamine.py installer --format flatpak
python3 dopamine.py updater

# 8. Run C, Python, and Rust test suites (use --coverage or DOPAMINE_COVERAGE=1 to write C/Python/Rust reports to build/coverage/;
#    --coverage requires `pip install coverage`, `cargo install cargo-llvm-cov`, `rustup component add llvm-tools-preview`, and `llvm-cov`)
python3 dopamine.py test
python3 dopamine.py test --coverage

# 9. Simulate a saved .replay headlessly and export Game Review v2 JSON (or .jsonl)
python3 dopamine.py replay-sim path/to/match.replay out.json
```

---

## Ranked Loading Stats (1v1, 2v2, Unranked & Private 1v1)

When a Ranked 1v1, Ranked 2v2, unranked 1v1, or private/custom online 1v1 match loads, DopamineBH shows ranked stats without touching the vanilla legend cards (vertical player + legend panels beside the cards in 1v1; compact team bars above each team's pair of cards in 2v2): tier, current and peak Elo, wins, losses, win rate, games, rank, and the Elo won or lost (shown in Ranked matches only). Toggle it in **Options → Preferences → Ranked Loading Stats**.

- Local player/team records come directly from the game's ranked info; opponent records are fetched from the keyless official Brawlhalla v1 API (`/v1/player/stats?mode=ranked_1v1` and `/v1/player/teams`) with an in-memory client cache — no API key or backend required.
- In unranked/private matches, panels only appear for 2-player human online matches (automatically skipped for bots, Training, tutorials, offline/couch, and 3+ player lobbies).
- The Elo at stake follows Brawlhalla's Elo update: K = 32 up to 2400 Elo, 10 above, ×3 during placement matches, rounded, never below 200.

---

## Game Review & Offline Replay Analysis

Press **G** (or click **GAME REVIEW**) on the post-game scoreboard or in **Replays** to open the Match Stats modal (`SUMMARY`, `DAMAGE`, `ATTACKS`):

- **Interactive Match Timeline (`DAMAGE` tab)**: Overlays key moments (`KO`, `EARLY KO`, `TRUE COMBO`, `DMG SWING`, `MISSED KO`) onto the damage curves. Click any marker/pill or use **Left/Right** (keyboard or D-Pad) to inspect each moment's timestamp, involved players (`actor -> target`), and explanation.
- **v2 Sidecars (`game-reviews/`)**: Live matches save per-event timelines (`VERSION = 2`) alongside aggregated stats, damage curves, and per-attack breakdowns while still loading legacy v1 sidecars (using `damageCurve` KOs as fallback moments).
- **Offline Replay Simulation**: Run `python3 dopamine.py replay-sim <replay.replay> <out.json>` (or `.jsonl`) after `build` to simulate a saved replay headlessly through the same `GameReviewRecorder` and `GameReviewMoments` pipeline.

---

## Updating

### Via DopamineBH Studio

Open **Updates** in the sidebar -> **Check for Updates** -> **Update Now**. Studio downloads the platform's `DopamineBH-Updater-*` asset (verifying `SHA256SUMS.txt` when present), checks system/Rust dependencies, pulls the latest release sources while preserving `build/` and `.tools/`, syncs `.tools/`, and rebuilds the Studio binary (plus the native client if **Also rebuild native client** is checked).

### Via Standalone Updater CLI

When running `DopamineBH-Updater-*` directly from a terminal:

```text
--root <path>         DopamineBH workspace/install directory (auto-detected if inside repo/default install dir)
--launcher-bin <path> Active DopamineBH Studio binary to replace after rebuilding
--tag <tag>           Target GitHub release tag (defaults to latest release)
--repo <owner/repo>   GitHub repository (default: Dopamine-Apostols/Dopamine)
--skip-deps           Skip checking/installing system, Rust, and .tools/ dependencies
--skip-pull           Skip pulling git/release source modifications
--skip-build          Skip rebuilding DopamineBH Studio launcher
--rebuild-client      Also rebuild native Brawlhalla client (`dopamine.py build`)
--game <path>         Steam Brawlhalla path (used with --rebuild-client)
--allow-dirty         Allow updating when git tree has uncommitted local changes (skips git pull)
--restart             Relaunch DopamineBH Studio after a successful update
--check-deps          Inspect required dependencies and print JSON summary
```

---

## CI & Release Policy

- **Supported CI & Prebuilt Release Targets**: `Windows x86_64` (`windows-latest`), `Linux x86_64` (`ubuntu-24.04`), and `macOS arm64` (`macos-15`). `macOS x86_64` (Intel) is source-build only since GitHub retired `macos-13` runners.
- **Release Gating**: `release.yml` runs a `verify-ci` job requiring `ci.yml` to succeed on the tagged commit before building or publishing assets. Repository admins should also configure GitHub Rulesets to require `ci.yml` status checks on `main` and restrict `v*` tag pushes to maintainers.
