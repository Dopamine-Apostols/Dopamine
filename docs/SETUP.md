# Setup, CLI & Updating Guide

## Prerequisites & Manual Setup

If you use the prebuilt installers from [GitHub Releases](https://github.com/Pepituwu/DopamineBH/releases), dependencies are installed automatically. For building from source or manual setups, follow the instructions for your OS below.

### Windows (`x86_64`, MSYS2 CLANG64 — No Admin Required)

1. Install Python 3.11+ (`winget install Python.Python.3.12`) and MSYS2 (`winget install MSYS2.MSYS2`).
2. Install the CLANG64 LLVM toolchain and static HashLink dependencies in an MSYS2 shell (or `C:\msys64\usr\bin\bash.exe -lc`):
   ```bash
   pacman -S --needed --noconfirm mingw-w64-clang-x86_64-clang mingw-w64-clang-x86_64-lld mingw-w64-clang-x86_64-llvm mingw-w64-clang-x86_64-libpng mingw-w64-clang-x86_64-libjpeg-turbo mingw-w64-clang-x86_64-libuv mingw-w64-clang-x86_64-zlib
   ```
3. Add `C:\msys64\clang64\bin` to your User `PATH`.
4. To build `DopamineBH Studio` from source, install Rust (`rustup`) with the matching LLVM target:
   ```bash
   rustup default stable-x86_64-pc-windows-gnullvm
   ```
5. DirectX 11 (`d3d11`, `dxgi`, `d3dcompiler`) and Windows SDK import libraries are bundled with MSYS2 CLANG64; `DopamineBH.exe` links `libpng`, `libturbojpeg`, `libuv`, `zlib`, and `libc++` statically so it runs standalone alongside `Adobe AIR.dll`.

### Linux (`x86_64`)

Install system packages for your distribution (Wine is optional and only needed for Wwise game audio):

- **Arch / CachyOS**:
  ```bash
  sudo pacman -S --needed clang gcc pkgconf python git rust sdl2 libglvnd libpng libjpeg-turbo libuv zlib libxkbcommon openssl fontconfig libxcb ttf-dejavu
  # Optional for Wwise audio:
  sudo pacman -S --needed wine
  ```
- **Debian / Ubuntu**:
  ```bash
  sudo apt-get update && sudo apt-get install -y clang gcc g++ pkg-config python3 git cargo libsdl2-dev libgl-dev libpng-dev libturbojpeg0-dev libuv1-dev zlib1g-dev libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libfontconfig1-dev fonts-dejavu-core
  # Optional for Wwise audio:
  sudo apt-get install -y wine wine64-tools
  ```
- **Fedora**:
  ```bash
  sudo dnf install -y clang gcc gcc-c++ pkgconf-pkg-config python3 git cargo SDL2-devel mesa-libGL-devel libpng-devel turbojpeg-devel libuv-devel zlib-devel libxcb-devel libxkbcommon-devel openssl-devel fontconfig-devel dejavu-sans-fonts
  # Optional for Wwise audio:
  sudo dnf install -y wine wine-devel
  ```

Native Wayland OpenGL works out of the box; if a compositor has SDL2/Wayland context issues, run with `SDL_VIDEODRIVER=x11`.

### macOS (`arm64` Apple Silicon / `x86_64` Intel — No Admin Required)

```bash
xcode-select --install
brew install python@3.12 sdl2-compat libpng jpeg-turbo libuv zlib

# Optional on Apple Silicon for the out-of-process x86_64 Wwise audio helper:
softwareupdate --install-rosetta
```

If Gatekeeper blocks an ad-hoc signed release app on macOS, right-click it -> **Open**, or run:

```bash
xattr -dr com.apple.quarantine "/Volumes/DopamineBH Studio Setup/Install DopamineBH Studio.app"
```

---

## CLI Reference (`dopamine.py`)

```bash
# Bootstrap portable Haxe 4.3.7, HashLink 1.15 source, Heaps 2.1.0, JRE 21, and FFDec into .tools/
python3 dopamine.py setup

# Inspect toolchain, Steam Brawlhalla installation, and client build status
python3 dopamine.py doctor

# Verify/update SteamAir attestation manifest and test EncryptedAppTicket generation
python3 dopamine.py online --ticket

# Convert local BrawlhallaAir.swf and compile native AOT binary into build/client/DopamineBH
python3 dopamine.py build

# Run an isolated offline smoke/benchmark run (writes build/bench/storage/dopamine-telemetry.json)
python3 dopamine.py bench --seconds 35 --fps 120

# Launch the native client (pass --offline for isolated saves & blocked network)
python3 dopamine.py run

# Build and launch the OS-specific DopamineBH Studio GUI
python3 dopamine.py launcher

# Package the self-contained OS installer into dist/
#   Linux   -> dist/DopamineBH-Setup-linux-x86_64
#   macOS   -> dist/DopamineBH-Setup-macos-arm64.dmg (or -x86_64.dmg on Intel)
#   Windows -> dist/DopamineBH-Setup-x64.exe
python3 dopamine.py installer

# Build the standalone OS updater binary into dist/
#   Linux   -> dist/DopamineBH-Updater-linux-x86_64
#   macOS   -> dist/DopamineBH-Updater-macos-<arch>
#   Windows -> dist/DopamineBH-Updater-windows-x64.exe
python3 dopamine.py updater

# Run C, Python, and Rust test suites
python3 dopamine.py test

# Remove build work/client artifacts (add --all to remove the entire build/ directory)
python3 dopamine.py clean
```

Pass `--game <path>` to `doctor`, `online`, `build`, `run`, or `bench` if Brawlhalla is installed outside your default Steam library.

---

## Headless Installer & Standalone Updater

### Installer CLI Flags

All three self-contained installers support headless installation (run with `--help` for all options):

- **Windows**: `DopamineBH-Setup-x64.exe --silent --dir <path>`
- **Linux**: `./dist/DopamineBH-Setup-linux-x86_64 --silent --dir <path>`
- **macOS**: `"/Volumes/DopamineBH Studio Setup/Install DopamineBH Studio.app/Contents/MacOS/DopamineBH-Setup-macos" --silent --dir <path>`

### Updating via Studio or Standalone Updater

When you trigger an update from the **Updates** tab in **DopamineBH Studio**, Studio downloads the matching release updater (`DopamineBH-Updater-windows-x64.exe`, `DopamineBH-Updater-linux-x86_64`, or `DopamineBH-Updater-macos-arm64`), verifies it against `SHA256SUMS.txt`, and executes it to:

1. Check and update system / Rust dependencies (unless `--skip-deps`).
2. Pull the latest source modifications via `git pull` or the GitHub release source tarball (unless `--skip-pull`).
3. Sync the portable `.tools/` toolchain (`dopamine.py setup`).
4. Rebuild and replace the `DopamineBH Studio` binary (unless `--skip-build`).
5. Optionally rebuild the native Brawlhalla client (`--rebuild-client`).

You can also invoke the updater binary directly from a terminal:

```bash
./DopamineBH-Updater-linux-x86_64 --rebuild-client --restart
```

Run `DopamineBH-Updater-* --help` to see all options (`--root`, `--tag`, `--skip-deps`, `--skip-pull`, `--skip-build`, `--rebuild-client`, `--game`, `--allow-dirty`, `--check-deps`, `--restart`).
