# DopamineBH

[![Version](https://img.shields.io/github/v/release/Dopamine-Apostols/Dopamine)](https://github.com/Dopamine-Apostols/Dopamine/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/Dopamine-Apostols/Dopamine/ci.yml?branch=main)](https://github.com/Dopamine-Apostols/Dopamine/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/codecov/c/github/Dopamine-Apostols/Dopamine)](https://codecov.io/gh/Dopamine-Apostols/Dopamine)
[![License](https://img.shields.io/github/license/Dopamine-Apostols/Dopamine)](LICENSE)
[![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-blue)](#setup)
[![Downloads](https://img.shields.io/github/downloads/Dopamine-Apostols/Dopamine/total)](https://github.com/Dopamine-Apostols/Dopamine/releases)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](docs/SETUP.md)

A cross-platform native client and desktop launcher (**DopamineBH Studio**) for Brawlhalla (yes, ai was used).

It compiles your local Steam `BrawlhallaAir.swf` ahead-of-time (AS3 -> Haxe -> Heaps 2.1.0 -> HashLink/C) into a standalone native binary for **Windows (`x86_64`)**, **Linux (`x86_64`)**, and **macOS (`arm64` / `x86_64`)**, replacing Adobe AIR and Rosetta 2 overhead with native rendering, precision frame pacing, parallel GC, low-latency UDP handling, and native/bridged Wwise audio.

> **Disclaimer**: DopamineBH contains no Ubisoft/Blue Mammoth Games assets or binaries; everything builds locally from your own legal Steam installation of Brawlhalla. Using an unofficial client on official matchmaking servers may violate the Terms of Service and carries account ban risk — use `--offline` for local/isolated play.

---

## Setup

Requires a legal Steam installation of Brawlhalla.

### Option 1: One-Click Installer (Recommended)

1. Download the Setup installer for your OS from [GitHub Releases](https://github.com/Dopamine-Apostols/Dopamine/releases) (or build it from source with `python3 dopamine.py installer`):
   - **Windows (`x86_64`)**: `DopamineBH-Setup-x64.exe`
   - **Linux (`x86_64`)**: `DopamineBH-Setup-linux-x86_64` or Flatpak bundle `DopamineBH-linux-x86_64.flatpak` (ideal for SteamOS / Bazzite / immutable distros)
   - **macOS (`arm64` Apple Silicon)**: `DopamineBH-Setup-macos-arm64.dmg` (`x86_64` Intel Macs: build from source via Option 2 — GitHub retired `macos-13` Intel runners)
2. Run the installer. It installs **DopamineBH Studio**, required system dependencies, and the portable `.tools/` toolchain.
3. Open **DopamineBH Studio**, click **Build Client** to compile your local Brawlhalla binary, then click **Launch**.

### Option 2: From Source (CLI)

Prerequisites: **Python 3.11+**, **Clang/LLVM** (or GCC), and **Rust (`cargo`)** if building Studio. See [docs/SETUP.md](docs/SETUP.md) for per-OS package commands.

```bash
# 1. Bootstrap the portable toolchain (.tools/) and verify the environment
python3 dopamine.py setup
python3 dopamine.py doctor

# 2. Convert your local BrawlhallaAir.swf and compile the native binary
python3 dopamine.py build

# 3. Launch the client (or open DopamineBH Studio)
python3 dopamine.py run
python3 dopamine.py launcher
```

### Studio fonts and background art

- **Fonts.** Studio writes its titles in Bespoke Sans Extrabold and its text in Bespoke Sans Bold. The font's license (ITF Free Font License) does not allow shipping it in this repository, so `python3 dopamine.py setup` (and `launcher`) downloads it from [Fontshare](https://www.fontshare.com/fonts/bespoke-sans) into `.tools/fonts/bespoke-sans/`. Until then, Studio uses the bundled Nunito.
- **Background art.** The arena backgrounds are press-kit art, which this repository does not ship. To use them, place them in the ignored `ui-assets/` folder at the root:
  - `background.png`: without the shapes, used by Studio;
  - `background-shapes.png`: with the shapes, used by the in-game Match Stats screen.

  When a file is missing, that screen draws a gradient instead.

---

## Updating

### Inside DopamineBH Studio

Open the **Updates** tab, click **Check for Updates**, and click **Update Now**. Studio downloads and verifies the standalone updater binary, pulls the latest release changes (preserving your `build/` and `.tools/`), updates dependencies, and rebuilds the launcher (and optionally the game client).

### Standalone Updater or CLI

- **Standalone updater binary**: Run `DopamineBH-Updater-*` from inside your DopamineBH directory (or pass `--root <path>` if installed in a custom location; add `--rebuild-client` to also recompile the game binary).
- **Git checkout**:
  ```bash
  git pull
  python3 dopamine.py setup
  python3 dopamine.py build
  ```

---

## Documentation

- [Setup, CLI & Updating Guide](docs/SETUP.md) — per-OS prerequisites, manual packages, CLI commands, and updater options
- [Architecture & Internals](docs/ARCHITECTURE.md) — AOT pipeline, optimizations, repository layout, and platform isolation rules
- [Runtime Mod Support](docs/MODS.md) — non-destructive `.bmod`, `.swf`, loose asset, and audio mod loading
- [Online Training Mode (2v2 P2P)](docs/ONLINE_TRAINING.md) — serverless Steam P2P 2v2 combo training, 3-way network mode (`official` / `p2p` / `offline`), and cross-OS verification notes
- [Humanised Bot AI](docs/BOT_AI.md) — rank-scaled CPU bot humaniser, playstyle presets, and replay metrics
- [Measured Performance](docs/BENCHMARKS.md) — Windows, Linux, and macOS benchmarks
- [Steam Online Attestation](docs/STEAM_ONLINE.md) — automatic Steam `EncryptedAppTicket` attestation workflow

Licensed under the MIT License ([LICENSE](LICENSE)). See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for attributions.
