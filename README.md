# DopamineBH

A cross-platform native client and desktop launcher for Brawlhalla. DopamineBH compiles your local Steam installation's `BrawlhallaAir.swf` ahead-of-time (AS3 -> Haxe -> Heaps -> HashLink/C -> native machine code) to remove Adobe AIR / Rosetta 2 overhead, frame-pacing jitter, GC stop-the-world stalls, and network packet-drain delays.

It ships with **DopamineBH Studio**, a native Rust desktop launcher for building, configuring, launching, modding, and updating the client on **Windows (`x86_64`)**, **Linux (`x86_64`)**, and **macOS (`arm64` / `x86_64`)**.

## Requirements

- A legal Steam installation of **Brawlhalla** on your machine (this repository contains zero game code or assets; conversion runs strictly locally into gitignored `build/`).
- For building from source: **Python 3.11+**, a **Clang/LLVM** (or GCC) C/C++ toolchain, and **Rust** (`cargo`) if building DopamineBH Studio.

## Setup

### Option 1: Prebuilt Installer (Recommended)

Download the installer for your OS from [GitHub Releases](https://github.com/Pepituwu/DopamineBH/releases):

- **Windows (`x86_64`)**: Run `DopamineBH-Setup-x64.exe` (no admin required; installs into `%LOCALAPPDATA%\DopamineBH`, installs Python 3.12 and MSYS2 CLANG64 if missing, and bootstraps `.tools/`).
- **Linux (`x86_64`)**: Run `chmod +x DopamineBH-Setup-linux-x86_64 && ./DopamineBH-Setup-linux-x86_64` (installs into `~/.local/share/DopamineBH`, installs missing system packages, and bootstraps `.tools/`).
- **macOS (`arm64`)**: Open `DopamineBH-Setup-macos-arm64.dmg` and run `Install DopamineBH Studio.app` (installs `~/Applications/DopamineBH Studio.app`, checks Homebrew libraries / optional Rosetta 2, and bootstraps `.tools/`).

Once installed, open **DopamineBH Studio**, click **Build**, and then **Play**.

### Option 2: From Source

```bash
git clone https://github.com/Pepituwu/DopamineBH.git
cd DopamineBH

# 1. Download portable Haxe, HashLink source, Heaps, JRE, and FFDec into .tools/
python3 dopamine.py setup
python3 dopamine.py doctor

# 2. Convert your local BrawlhallaAir.swf and compile the native client
python3 dopamine.py build

# 3. Launch the client (or pass --offline for isolated saves and blocked network)
python3 dopamine.py run

# Optional: build and launch the DopamineBH Studio GUI
python3 dopamine.py launcher
```

See [docs/SETUP.md](docs/SETUP.md) for OS-specific manual dependencies, headless installer flags, and full CLI usage.

## Updating

### Updating DopamineBH

- **From DopamineBH Studio**: Open the **Updates** tab and click **Check for Updates** -> **Update**. Studio downloads the release updater (`DopamineBH-Updater-*`), verifies SHA-256 checksums, updates dependencies and source files, and rebuilds Studio (plus optionally the native client).
- **From a git checkout**:
  ```bash
  git pull
  python3 dopamine.py setup
  python3 dopamine.py build
  python3 dopamine.py launcher --rebuild   # if using Studio from source
  ```

### After a Brawlhalla Steam Update

Whenever Steam updates Brawlhalla, rebuild the native client against the new game files:

```bash
python3 dopamine.py build
```

(Or click **Build** in DopamineBH Studio.) Steam online attestation is re-synchronized automatically during the build; see [docs/STEAM_ONLINE.md](docs/STEAM_ONLINE.md) if online login fails after a patch.

## Documentation

- [docs/SETUP.md](docs/SETUP.md) — OS prerequisites, manual setup, headless installer/updater options, and CLI commands
- [docs/STEAM_ONLINE.md](docs/STEAM_ONLINE.md) — Steam `EncryptedAppTicket` attestation workflow and troubleshooting
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Runtime optimizations, audio backends, repository layout, and platform isolation rules
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — Measured performance on Windows, Linux, and macOS

## Disclaimer

DopamineBH replaces the Adobe AIR runtime with a locally compiled native client. Using an unofficial client on official Ubisoft / Blue Mammoth Games matchmaking servers may violate the Brawlhalla Terms of Service / Code of Conduct and carries account ban risk. Use `--offline` for isolated offline play, training, and local benchmarks.

## Credits & License

Licensed under the MIT License ([LICENSE](LICENSE)). Inspired by and built on top of MIT-licensed tooling from [Saorax/bifrost](https://github.com/Saorax/bifrost), [Saorax/bh-client](https://github.com/Saorax/bh-client), and [Saorax/bifrost-app](https://github.com/Saorax/bifrost-app). See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for full attributions.
