"""Linux platform backend (x86_64 & ARM64, OpenGL + Winelib Wine64 Wwise audio helper)."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pipeline import paths

from .base import LaunchBlocked, PlatformBackend, RunCmdFn

FLATPAK_PREBUILT_WINE_AUDIO_DIR = Path("/app/lib/dopaminebh/wine-audio")
WINE_AUDIO_PE_FILES = ("Adobe AIR.dll", "DopamineBH-Audio.exe")


def _install_wine_audio_wrapper(out_dir: Path) -> Path:
    """Write the executable headless Wine/Proton audio helper wrapper into `out_dir`."""
    helper_wrapper = out_dir / "dopamine-audio-helper"
    helper_wrapper.write_text(WINE_HELPER_WRAPPER, encoding="utf-8")
    helper_wrapper.chmod(0o755)
    return helper_wrapper


def _remove_stale_winelib_audio(wine_dir: Path) -> None:
    for stale in (
        wine_dir / "DopamineBH-Audio.exe.so",
        wine_dir / "dopamine_air.dll.so",
        wine_dir / "x86_64-unix" / "dopamine_air.dll.so",
    ):
        stale.unlink(missing_ok=True)


def compile_mingw_wine_audio(
    mingw_gcc: str,
    native_dir: Path,
    wine_dir: Path,
    run_cmd: RunCmdFn,
    cwd: Path,
    *,
    cmd_prefix: Sequence[str] = (),
) -> tuple[Path, Path]:
    """Cross-compile standalone Windows x86_64 PE audio helper + Adobe AIR.dll via mingw-w64."""
    common_dir = native_dir / "common"
    linux_dir = native_dir / "linux"
    wine_dir.mkdir(parents=True, exist_ok=True)
    _remove_stale_winelib_audio(wine_dir)
    air_pe = wine_dir / "Adobe AIR.dll"
    helper_exe = wine_dir / "DopamineBH-Audio.exe"
    run_cmd(
        [
            *cmd_prefix,
            mingw_gcc, "-O2", "-shared", "-static-libgcc",
            f"-I{common_dir}",
            str(common_dir / "dopamine_fre.c"),
            "-o", str(air_pe),
        ],
        cwd=cwd,
    )
    run_cmd(
        [
            *cmd_prefix,
            mingw_gcc, "-O2", "-mwindows", "-static-libgcc",
            f"-I{common_dir}",
            str(linux_dir / "audio_helper_linux_wine.c"),
            "-lole32", "-lws2_32",
            "-o", str(helper_exe),
        ],
        cwd=cwd,
    )
    return air_pe, helper_exe


def _install_prebuilt_flatpak_wine_audio(out_dir: Path, prebuilt_dir: Path | None = None) -> Path | None:
    src_dir = FLATPAK_PREBUILT_WINE_AUDIO_DIR if prebuilt_dir is None else prebuilt_dir
    if not all((src_dir / name).is_file() for name in WINE_AUDIO_PE_FILES):
        return None
    wine_dir = out_dir / "wine-audio"
    wine_dir.mkdir(parents=True, exist_ok=True)
    _remove_stale_winelib_audio(wine_dir)
    for name in WINE_AUDIO_PE_FILES:
        shutil.copy2(src_dir / name, wine_dir / name)
    return _install_wine_audio_wrapper(out_dir)


WINE_HELPER_WRAPPER = """#!/bin/sh
set -eu
if [ -f /.flatpak-info ] && command -v flatpak-spawn >/dev/null 2>&1; then
    exec flatpak-spawn --host --watch-bus \\
        ${DOPAMINE_WINE:+"--env=DOPAMINE_WINE=$DOPAMINE_WINE"} \\
        ${DOPAMINE_WINEPREFIX:+"--env=DOPAMINE_WINEPREFIX=$DOPAMINE_WINEPREFIX"} \\
        ${WINEARCH:+"--env=WINEARCH=$WINEARCH"} \\
        ${WINEDEBUG:+"--env=WINEDEBUG=$WINEDEBUG"} \\
        ${WINEDLLOVERRIDES:+"--env=WINEDLLOVERRIDES=$WINEDLLOVERRIDES"} \\
        "$0" "$@"
fi
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
WINE_DIR="$SCRIPT_DIR/wine-audio"

WINE_BIN="${DOPAMINE_WINE:-}"
if [ -z "$WINE_BIN" ]; then
    if command -v wine >/dev/null 2>&1; then
        WINE_BIN="$(command -v wine)"
    elif command -v wine64 >/dev/null 2>&1; then
        WINE_BIN="$(command -v wine64)"
    else
        for cand in \\
            "$HOME/.local/share/Steam/compatibilitytools.d"/*/files/bin/wine \\
            "$HOME/.steam/steam/compatibilitytools.d"/*/files/bin/wine \\
            "$HOME/.var/app/com.valvesoftware.Steam/.local/share/Steam/compatibilitytools.d"/*/files/bin/wine \\
            "/usr/share/steam/compatibilitytools.d"/*/files/bin/wine \\
            "$HOME/.local/share/Steam/steamapps/common"/Proton*/files/bin/wine \\
            "$HOME/.local/share/Steam/steamapps/common"/Proton*/dist/bin/wine \\
            "$HOME/.steam/steam/steamapps/common"/Proton*/files/bin/wine \\
            "$HOME/.steam/steam/steamapps/common"/Proton*/dist/bin/wine \\
            "$HOME/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common"/Proton*/files/bin/wine \\
            "$HOME/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common"/Proton*/dist/bin/wine; do
            if [ -x "$cand" ]; then
                WINE_BIN="$cand"
                break
            fi
        done
    fi
fi

if [ -z "$WINE_BIN" ] || [ ! -x "$WINE_BIN" ]; then
    echo "dopamine-audio-helper: wine binary not found" >&2
    exit 127
fi

# When using Steam Proton's wine standalone, add its bundled lib dirs if present.
WINE_BIN_DIR="$(dirname "$WINE_BIN")"
WINE_ROOT_DIR="$(dirname "$WINE_BIN_DIR")"
for libdir in "$WINE_ROOT_DIR/lib64" "$WINE_ROOT_DIR/lib"; do
    if [ -d "$libdir" ]; then
        LD_LIBRARY_PATH="$libdir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    fi
done
if [ -n "${LD_LIBRARY_PATH:-}" ]; then
    export LD_LIBRARY_PATH
fi

WINEPREFIX="${DOPAMINE_WINEPREFIX:-${XDG_CACHE_HOME:-$HOME/.cache}/dopaminebh/wineprefix}"
mkdir -p "$(dirname "$WINEPREFIX")"

# Trim non-audio Windows services in DopamineBH's private prefix so Wine does not spawn
# PlugPlay/Eventlog/HID/USB/Bluetooth/Spooler daemons (keeping RpcSs, audio & nsiproxy intact).
trim_private_prefix_services() {
    if [ -n "${DOPAMINE_WINEPREFIX:-}" ]; then return 0; fi
    REG="$WINEPREFIX/system.reg"
    STAMP="$WINEPREFIX/.dopamine-services-trimmed-v2"
    if [ ! -f "$REG" ] || [ -f "$STAMP" ]; then return 0; fi
    if command -v awk >/dev/null 2>&1; then
        TMP="$REG.dopamine.tmp.$$"
        if awk '
            BEGIN { disable = 0; changed = 0 }
            /^\\[/ {
                low = tolower($0)
                disable = (low ~ /^\\[system\\\\\\\\(currentcontrolset|controlset[0-9]+)\\\\\\\\services\\\\\\\\(eventlog|plugplay|lanmanserver|lanmanworkstation|spooler|winebus|winehid|winebth|wineusb|mountmgr|ndis|termservice|fontcache|w32time|themes)\\]/)
            }
            disable && /^"Start"=dword:[0-9a-fA-F]+/ {
                print "\\"Start\\"=dword:00000004"
                changed = 1
                next
            }
            { print }
            END { if (!changed) exit 2 }
        ' "$REG" > "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
            mv -f "$TMP" "$REG" && : > "$STAMP"
        else
            rm -f "$TMP"
        fi
    fi
}

export WINEPREFIX
export WINEARCH="${WINEARCH:-win64}"
export WINEDLLPATH="$WINE_DIR${WINEDLLPATH:+:$WINEDLLPATH}"
export WINEDEBUG="${WINEDEBUG:--all}"
export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:-mscoree,mshtml,winemenubuilder.exe,winebrowser.exe,winebus.sys,winehid.sys,winebth.sys,wineusb.sys,ndis.sys,spoolsv.exe,wined3d,d3d9,d3d11,dxgi=}"
# Keep Wine 100% headless so no X11/Wayland dialogs or focus steals ever occur; PipeWire/PulseAudio uses XDG_RUNTIME_DIR.
unset DISPLAY
unset WAYLAND_DISPLAY

if [ "${1:-}" = "--shutdown-server" ]; then
    if [ -z "${DOPAMINE_WINEPREFIX:-}" ]; then
        WS="$WINE_BIN_DIR/wineserver"
        if [ ! -x "$WS" ] && command -v wineserver >/dev/null 2>&1; then
            WS="$(command -v wineserver)"
        fi
        if [ -x "${WS:-}" ]; then
            "$WS" -k >/dev/null 2>&1 || true
            "$WS" -w >/dev/null 2>&1 || true
        fi
        # Trim only AFTER wineserver exits so wineserver does not overwrite system.reg on flush.
        trim_private_prefix_services || true
    fi
    exit 0
fi

trim_private_prefix_services || true

if [ -f "$WINE_DIR/DopamineBH-Audio.exe.so" ]; then
    exec "$WINE_BIN" "$WINE_DIR/DopamineBH-Audio.exe.so" "$@"
elif [ -f "$WINE_DIR/DopamineBH-Audio.exe" ]; then
    exec "$WINE_BIN" "$WINE_DIR/DopamineBH-Audio.exe" "$@"
else
    echo "dopamine-audio-helper: audio helper binary missing in $WINE_DIR" >&2
    exit 127
fi
"""

_SYSTEM_LIB_DIRS = (
    Path("/usr/lib64"),
    Path("/usr/lib/x86_64-linux-gnu"),
    Path("/usr/lib/aarch64-linux-gnu"),
    Path("/usr/lib"),
    Path("/lib64"),
    Path("/lib"),
)


def _system_lib_dirs() -> tuple[Path, ...]:
    if paths.is_flatpak():
        return (Path("/app/lib"), *_SYSTEM_LIB_DIRS)
    return _SYSTEM_LIB_DIRS

_BREW_LINK_PKGS = ("libpng", "jpeg-turbo", "libuv", "zlib", "zlib-ng-compat", "sdl2-compat", "sdl2")


def _linuxbrew_root() -> Path | None:
    candidates: list[Path] = []
    env_prefix = os.environ.get("HOMEBREW_PREFIX", "").strip()
    if env_prefix:
        candidates.append(Path(env_prefix))
    candidates.extend([
        Path("/home/linuxbrew/.linuxbrew"),
        Path.home() / ".linuxbrew",
    ])
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def _linuxbrew_opt(pkg: str) -> Path | None:
    brew = _linuxbrew_root()
    if brew is None:
        return None
    p = brew / "opt" / pkg
    return p if p.is_dir() else None


def _linuxbrew_pkgconfig_env() -> dict[str, str]:
    env = dict(os.environ)
    extra: list[str] = []
    if paths.is_flatpak():
        for flatpak_pc in (Path("/app/lib/pkgconfig"), Path("/app/share/pkgconfig")):
            if flatpak_pc.is_dir():
                extra.append(str(flatpak_pc))
    brew = _linuxbrew_root()
    if brew is not None:
        for d in (brew / "lib" / "pkgconfig", brew / "share" / "pkgconfig"):
            if d.is_dir():
                extra.append(str(d))
        for pkg in _BREW_LINK_PKGS:
            p = brew / "opt" / pkg / "lib" / "pkgconfig"
            if p.is_dir():
                extra.append(str(p))
    if extra:
        cur = env.get("PKG_CONFIG_PATH", "")
        parts = ([cur] if cur else []) + [d for d in extra if d not in cur.split(os.pathsep)]
        env["PKG_CONFIG_PATH"] = os.pathsep.join(parts)
    return env


def _system_linkable_lib(name: str) -> bool:
    for d in _system_lib_dirs():
        if (d / f"lib{name}.so").exists() or (d / f"lib{name}.a").exists():
            return True
    return False


def _find_system_versioned_so(soname: str) -> Path | None:
    for d in _system_lib_dirs():
        cand = d / soname
        if cand.exists():
            return cand
    return None


def _find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    brew = _linuxbrew_root()
    if brew is not None:
        cand = brew / "bin" / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _gl_fallback_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "native" / "linux" / "gl_fallback"


# ------------------------------------------------------------------ Flatpak Steam guard
#
# The native Steam bridge (ds_find_lib in native/common/dopamine_steam.c) dlopens a
# steamclient.so and talks to the running Steam client over its IPC pipe, which identifies
# the game by getpid(). Flatpak Steam runs in its own PID namespace and cannot find our
# host PID. It drops the game at once ("ThreadGetProcessExitCode: no such process") and
# closes the pipe, and about 5 s later steamclient.so aborts us
# ("pipes.cpp (903) : Fatal assert", exit code 1).

FLATPAK_STEAM_APP_ID = "com.valvesoftware.Steam"
FLATPAK_INFO_PATH = Path("/.flatpak-info")

FlatpakSteamAction = Literal["proceed", "warn", "offline", "abort"]


@dataclass(frozen=True)
class SteamClientProbe:
    """The Steam client the native bridge would reach if this launch goes online."""

    lib: Path | None
    """steamclient.so that ds_find_lib will dlopen (None: it falls back to the loader search path)."""
    lib_is_flatpak: bool
    """That library lives in the Flatpak Steam data dir (~/.var/app/com.valvesoftware.Steam)."""
    flatpak_steam_running: bool
    """A live com.valvesoftware.Steam sandbox exists for this user."""
    flatpak_pid_isolated: bool
    """That sandbox has a different PID namespace than ours, which is what triggers the crash.
    False when we run inside Steam's namespace, e.g. launched from Steam itself."""
    self_flatpak_app_id: str | None = None
    """Flatpak app ID when DopamineBH itself runs inside a Flatpak sandbox."""
    self_pid_isolated: bool = False
    """True when DopamineBH itself runs inside its own Flatpak sandbox (distinct from
    com.valvesoftware.Steam), so its PID namespace is isolated from both native and Flatpak Steam."""
    host_steam_helper: Path | None = None
    """Executable dopamine-steam-helper path when flatpak-spawn can bridge Steam IPC on the host."""


def _current_flatpak_app_id(
    env: Mapping[str, str],
    *,
    flatpak_info: Path | None = None,
) -> str | None:
    """Return this process's Flatpak app ID when running inside a Flatpak sandbox, else None."""
    env_id = (env.get("FLATPAK_ID") or "").strip()
    if env_id:
        return env_id
    info_path = FLATPAK_INFO_PATH if flatpak_info is None else flatpak_info
    if not info_path.is_file():
        return None
    try:
        in_app_section = False
        for raw in info_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                in_app_section = line == "[Application]"
                continue
            if in_app_section and line.startswith("name="):
                app_id = line.split("=", 1)[1].strip()
                if app_id:
                    return app_id
    except OSError:
        pass
    return "flatpak"


def _steam_client_candidates(home: Path) -> list[Path]:
    # Same order as ds_find_lib() in native/common/dopamine_steam.c (checked by a test).
    return [
        home / ".local/share/Steam/linux64/steamclient.so",
        home / ".steam/sdk64/steamclient.so",
        home / ".steam/steam/linux64/steamclient.so",
        home / ".var/app" / FLATPAK_STEAM_APP_ID / ".local/share/Steam/linux64/steamclient.so",
    ]


def _resolve_steam_client_lib(env: Mapping[str, str], home: Path | None) -> Path | None:
    override = env.get("DOPAMINE_BH_STEAM_SO") or env.get("DOPAMINE_BH_STEAM_DYLIB")
    if override:
        return Path(override)
    if home is None:
        return None
    for cand in _steam_client_candidates(home):
        if os.access(cand, os.R_OK):
            return cand
    return None


def _pid_namespace_of(pid: int | str) -> int | None:
    """Inode of /proc/<pid>/ns/pid, or None when the process is gone or unreadable."""
    try:
        return os.stat(f"/proc/{pid}/ns/pid").st_ino
    except OSError:
        return None


def _flatpak_steam_pid_namespaces(runtime_dir: Path) -> list[int]:
    """PID namespaces of live Flatpak Steam sandboxes, from $XDG_RUNTIME_DIR/.flatpak/<instance>/."""
    found: list[int] = []
    try:
        instances = list((runtime_dir / ".flatpak").iterdir())
    except OSError:
        return found
    for inst in instances:
        try:
            info = (inst / "info").read_text(encoding="utf-8", errors="replace")
            bwrap = json.loads((inst / "bwrapinfo.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if f"name={FLATPAK_STEAM_APP_ID}" not in (line.strip() for line in info.splitlines()):
            continue
        ns = bwrap.get("pid-namespace")
        child = bwrap.get("child-pid")
        # A crashed sandbox can leave its instance dir behind, so trust only an instance
        # whose child process is still alive in that namespace.
        if isinstance(ns, int) and isinstance(child, int) and _pid_namespace_of(child) == ns:
            found.append(ns)
    return found


def _resolve_host_steam_helper(env: Mapping[str, str], client_dir: Path | None) -> Path | None:
    override = (env.get("DOPAMINE_STEAM_HELPER") or "").strip()
    cand: Path | None = Path(override) if override else (
        (client_dir / "dopamine-steam-helper") if client_dir is not None else None
    )
    if cand is None or not (cand.is_file() and os.access(cand, os.X_OK)):
        return None
    if env.get("DOPAMINE_STEAM_HELPER_DIRECT") == "1" or shutil.which("flatpak-spawn"):
        return cand
    return None


def probe_steam_client(env: Mapping[str, str], *, client_dir: Path | None = None) -> SteamClientProbe:
    home_s = env.get("HOME")
    home = Path(home_s) if home_s else None
    lib = _resolve_steam_client_lib(env, home)
    lib_is_flatpak = False
    if lib is not None and home is not None:
        flatpak_root = (home / ".var/app" / FLATPAK_STEAM_APP_ID).resolve()
        lib_is_flatpak = lib.resolve().is_relative_to(flatpak_root)
    self_app_id = _current_flatpak_app_id(env)
    in_steam_sandbox = self_app_id == FLATPAK_STEAM_APP_ID
    self_pid_isolated = bool(self_app_id) and not in_steam_sandbox
    host_steam_helper = _resolve_host_steam_helper(env, client_dir) if self_pid_isolated else None
    runtime_dir = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    namespaces = _flatpak_steam_pid_namespaces(runtime_dir)
    own_ns = _pid_namespace_of("self")
    flatpak_steam_running = bool(namespaces) or in_steam_sandbox
    flatpak_pid_isolated = (not in_steam_sandbox) and any(ns != own_ns for ns in namespaces)
    return SteamClientProbe(
        lib=lib,
        lib_is_flatpak=lib_is_flatpak,
        flatpak_steam_running=flatpak_steam_running,
        flatpak_pid_isolated=flatpak_pid_isolated,
        self_flatpak_app_id=self_app_id,
        self_pid_isolated=self_pid_isolated,
        host_steam_helper=host_steam_helper,
    )


def flatpak_steam_policy(probe: SteamClientProbe, mode: str) -> FlatpakSteamAction:
    """Decide how an online launch reacts to the detected Steam setup.

    `mode` is "official" (Steam login + ranked servers) or "p2p" (Steam networking only).
    Offline launches never reach this function.

    Return one of:
      "proceed"  launch unchanged (behaviour before this guard)
      "warn"     launch unchanged, but print the Flatpak explanation first
      "offline"  print the explanation, then launch in offline mode instead
      "abort"    print the explanation and refuse to launch (exit code 2)

    The known crash happens whenever the game and Steam run in different PID namespaces:
    either `probe.flatpak_pid_isolated` (host DopamineBH talking to Flatpak Steam) or
    `probe.self_pid_isolated` without a host Steam helper (`dopamine-steam-helper` +
    `flatpak-spawn`) talking directly to `steamclient.so`.
    """
    if probe.flatpak_pid_isolated:
        # Certain crash, even with a native steamclient.so: Steam's IPC goes through shared memory
        # that Flatpak shares with the host (share=ipc), so a live Flatpak Steam can take the
        # connection (seen with a leftover instance next to native Steam).
        # Official play still works offline (and the game shows it is offline); p2p only exists to
        # reach friends through Steam, so a silent offline launch would mislead.
        return "abort" if mode == "p2p" else "offline"
    if probe.self_pid_isolated:
        if probe.host_steam_helper is not None:
            if probe.lib_is_flatpak and not probe.flatpak_steam_running:
                return "warn"
            # Host-side dopamine-steam-helper runs in the host PID namespace via flatpak-spawn --host.
            return "proceed"
        if probe.lib is not None:
            # DopamineBH itself is inside a separate Flatpak PID namespace without the host helper:
            # loading steamclient.so in-process triggers the ~7 s fatal assert.
            return "abort" if mode == "p2p" else "offline"
        # No steamclient.so is accessible in the sandbox: no crash, but explain why Steam is unreachable.
        return "warn"
    if probe.lib_is_flatpak and not probe.flatpak_steam_running:
        # No crash: the connection just fails. Say why, since starting Flatpak Steam won't fix it.
        return "warn"
    return "proceed"  # Native Steam, or same PID namespace as Flatpak Steam (launched from Steam).


def _flatpak_steam_message(probe: SteamClientProbe) -> str:
    lib = probe.lib or "steamclient.so"
    if probe.self_pid_isolated:
        app_id = probe.self_flatpak_app_id or "Flatpak"
        if probe.lib is not None:
            lines = [
                f"DopamineBH is running inside its own Flatpak sandbox ({app_id}) with an isolated PID namespace,",
                "and the host Steam helper (dopamine-steam-helper + flatpak-spawn) is not available.",
                f"Loading {lib} directly inside the sandbox causes Steam to drop the IPC pipe and abort the game after ~7 s.",
                "Fix: rebuild the client (Build Client) to compile dopamine-steam-helper, ensure --talk-name=org.freedesktop.Flatpak is granted, or pick offline mode.",
            ]
        else:
            lines = [
                f"DopamineBH is running inside its own Flatpak sandbox ({app_id}) with no accessible steamclient.so.",
                "Because Flatpak runs in an isolated PID namespace, Steam online and P2P modes cannot attach",
                "to a host or Flatpak Steam client from inside this sandbox.",
                "Fix: pick offline mode inside Flatpak, or use the native Linux build for Steam online/P2P play.",
            ]
    elif probe.flatpak_steam_running:
        lines = [
            f"A Flatpak Steam client ({FLATPAK_STEAM_APP_ID}) is running in its own PID namespace.",
            "The game's steamclient.so can connect to it even when native Steam runs too.",
            "That client cannot see the game's process: it drops the connection, and steamclient.so",
            "aborts the game about 7 s after launch.",
            f"Fix: quit it ('flatpak kill {FLATPAK_STEAM_APP_ID}', or log out of your session)",
            "and use native Steam, or pick offline mode.",
        ]
    else:
        lines = [
            f"steamclient.so comes from Flatpak Steam ({lib}), which is not running: this launch has",
            "no Steam connection. Starting Flatpak Steam would not help: it runs in its own PID namespace",
            "and steamclient.so would abort the game about 7 s after launch.",
            "Fix: install the native Steam package and log in there, or pick offline mode.",
        ]
    return "\n".join(f"steam guard: {line}" for line in lines)


def _apply_flatpak_steam_action(action: str, probe: SteamClientProbe, env: dict[str, str]) -> None:
    if action == "proceed":
        return
    msg = _flatpak_steam_message(probe)
    if action == "warn":
        print(msg, file=sys.stderr, flush=True)
        return
    if action == "offline":
        print(msg + "\nsteam guard: falling back to offline mode for this launch.", file=sys.stderr, flush=True)
        env["DOPAMINE_ONLINE_MODE"] = "offline"
        env["BH_PORT_OFFLINE"] = "1"
        env["DOPAMINE_OFFLINE"] = "1"
        env["DOPAMINE_STEAM_P2P"] = "0"
        return
    if action == "abort":
        raise LaunchBlocked(msg + "\nsteam guard: launch cancelled.")
    raise ValueError(f"flatpak_steam_policy returned unknown action {action!r}")


# ------------------------------------------------------------------ Hybrid GPU (PRIME render offload)
#
# On a hybrid laptop (an integrated GPU drives the desktop, a dedicated one sits next to it,
# e.g. Intel + NVIDIA Optimus), GLX and EGL both hand an OpenGL app the compositor's GPU: the
# client renders on the iGPU and the dedicated GPU idles. PRIME render offload moves our
# rendering to the dedicated GPU, and the compositor still shows the frames.
# NVIDIA's proprietary driver needs its own variables (the ones prime-run sets). Mesa drivers
# take DRI_PRIME. Setting DRI_PRIME for the proprietary driver gets zink (GL over Vulkan) instead
# of NVIDIA's native GL.

SYSFS_ROOT = Path("/sys")
UDEV_RUN_DIR = Path("/run/udev")
SWITCHEROO_DISCRETE_TAG = "switcheroo-discrete-gpu"
"""udev tag that switcheroo-control's 30-discrete-gpu.rules puts on dedicated GPUs (GNOME/KDE use it)."""
INTEL_IGPU_SLOT = "0000:00:02.0"
"""Intel integrated graphics always sit at bus 0, device 2."""
PRIME_ENV_KEYS = ("DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD", "__GLX_VENDOR_LIBRARY_NAME")
"""Any of these in the environment means the user (prime-run, switcherooctl, GNOME) already chose a GPU."""
_GPU_VENDOR_NAMES = {"10DE": "NVIDIA", "1002": "AMD", "8086": "Intel"}


@dataclass(frozen=True)
class DrmGpu:
    """A PCI GPU with a DRM node, as /sys/class/drm/cardN/device/uevent describes it."""

    card: str
    """DRM node, e.g. "card0"."""
    slot: str
    """PCI address, e.g. "0000:01:00.0"."""
    pci_id: str
    """VENDOR:DEVICE in hex, e.g. "10DE:28A0"."""
    driver: str
    """Kernel driver: nvidia, amdgpu, i915, xe, nouveau..."""
    discrete: bool
    """A dedicated GPU (see _is_discrete_gpu)."""

    @property
    def vendor_name(self) -> str:
        vendor = self.pci_id.split(":", 1)[0].upper()
        return _GPU_VENDOR_NAMES.get(vendor, f"PCI {vendor}")


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _parse_uevent(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def _switcheroo_discrete_devnums(udev_run_dir: Path) -> set[str]:
    """Device numbers ("226:0") that switcheroo-control's udev rules tagged as dedicated GPUs."""
    try:
        entries = list((udev_run_dir / "tags" / SWITCHEROO_DISCRETE_TAG).iterdir())
    except OSError:
        return set()
    # Char devices are listed as "c<major>:<minor>"; connectors ("+drm:card0-DP-3") are skipped.
    return {e.name[1:] for e in entries if re.fullmatch(r"c\d+:\d+", e.name)}


def _is_discrete_gpu(driver: str, slot: str, devnum: str, tagged: set[str]) -> bool:
    """Only claim "dedicated" when sure: a wrong guess could move the game onto an iGPU."""
    if devnum and devnum in tagged:
        # switcheroo-control asked the driver itself (it tells an AMD APU from a Radeon dGPU).
        return True
    if driver == "nvidia":
        return True
    if driver in ("i915", "xe"):
        return slot != INTEL_IGPU_SLOT  # Intel Arc
    # amdgpu, radeon, nouveau: an APU or an unreclocked card is no win. Without
    # switcheroo-control's verdict, leave the system's choice alone.
    return False


def list_drm_gpus(sysfs: Path = SYSFS_ROOT, udev_run_dir: Path = UDEV_RUN_DIR) -> list[DrmGpu]:
    """The PCI GPUs that have a DRM driver bound, in card order."""
    try:
        cards = sorted(
            (p for p in (sysfs / "class" / "drm").iterdir() if re.fullmatch(r"card\d+", p.name)),
            key=lambda p: int(p.name[4:]),
        )
    except OSError:
        return []
    tagged = _switcheroo_discrete_devnums(udev_run_dir)
    gpus: list[DrmGpu] = []
    seen: set[str] = set()
    for card in cards:
        uevent = _parse_uevent(_read_text(card / "device" / "uevent") or "")
        slot = uevent.get("PCI_SLOT_NAME", "")
        driver = uevent.get("DRIVER", "")
        try:
            pci_class = int(uevent.get("PCI_CLASS", ""), 16)
        except ValueError:
            pci_class = 0
        # simpledrm/efifb and other non-PCI nodes have no slot. Base class 0x03 is a display
        # controller: VGA (0x0300), or "3D controller" (0x0302) for many Optimus dGPUs.
        if not slot or not driver or pci_class >> 16 != 0x03 or slot in seen:
            continue
        seen.add(slot)
        devnum = (_read_text(card / "dev") or "").strip()
        gpus.append(DrmGpu(
            card=card.name,
            slot=slot,
            pci_id=uevent.get("PCI_ID", ""),
            driver=driver,
            discrete=_is_discrete_gpu(driver, slot, devnum, tagged),
        ))
    return gpus


def pick_dedicated_gpu(gpus: Sequence[DrmGpu]) -> DrmGpu | None:
    """The GPU to offload rendering to, or None to keep the system's choice.

    Offload only on a hybrid machine: at least one integrated GPU (which the desktop may run on)
    next to at least one dedicated GPU. A desktop with only dedicated GPUs, or a laptop with only
    an iGPU, already renders where it should.
    """
    dedicated = [g for g in gpus if g.discrete]
    if not dedicated or len(dedicated) == len(gpus):
        return None
    return min(dedicated, key=lambda g: g.slot)


def prime_offload_env(gpu: DrmGpu) -> dict[str, str]:
    """The variables that send GL (GLX and EGL) and Vulkan rendering to `gpu`."""
    if gpu.driver == "nvidia":
        return {
            "__NV_PRIME_RENDER_OFFLOAD": "1",          # EGL (Wayland) and GLX accept the offload
            "__GLX_VENDOR_LIBRARY_NAME": "nvidia",     # glvnd: load NVIDIA's GLX, not Mesa's
            "__VK_LAYER_NV_optimus": "NVIDIA_only",    # Vulkan: list only the NVIDIA device
        }
    # Mesa's GL loader and its Vulkan device-select layer both take the "pci-SSSS_BB_DD_F" tag.
    return {"DRI_PRIME": "pci-" + re.sub(r"[:.]", "_", gpu.slot)}


def _apply_gpu_offload(env: dict[str, str], prefer_dedicated: bool) -> None:
    if not prefer_dedicated:
        return
    preset = [k for k in PRIME_ENV_KEYS if k in env]
    if preset:
        print(f"gpu: keeping the GPU the environment picked ({', '.join(preset)}).", flush=True)
        return
    gpu = pick_dedicated_gpu(list_drm_gpus())
    if gpu is None:
        return
    env.update(prime_offload_env(gpu))
    print(
        f"gpu: hybrid graphics: rendering on the dedicated {gpu.vendor_name} GPU "
        f"({gpu.pci_id} at {gpu.slot}, {gpu.driver}) via PRIME render offload.",
        flush=True,
    )


class LinuxPlatform(PlatformBackend):
    name = "linux"
    system = "Linux"
    exe_suffix = ""
    default_renderer = "opengl"
    heaps_driver = "sdl"
    adoptium_os = "linux"

    @property
    def default_audio_mode(self) -> str:
        return "async-helper"

    def c_compiler(self) -> str:
        return os.environ.get("CC") or (
            "clang" if shutil.which("clang") else (_find_tool("cc") or _find_tool("gcc") or "cc")
        )

    def cxx_compiler(self) -> str:
        return os.environ.get("CXX") or (
            "clang++" if shutil.which("clang++") else (_find_tool("c++") or _find_tool("g++") or "c++")
        )

    def steam_roots(self) -> list[Path]:
        home = Path.home()
        return [
            home / ".steam" / "steam",
            home / ".steam" / "root",
            home / ".local" / "share" / "Steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
        ]

    def default_data_dir(self) -> Path:
        return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "DopamineBH"

    def haxe_archive_name(self, version: str) -> str:
        return f"haxe-{version}-linux64.tar.gz"

    def jre_bin_rel(self) -> Path:
        return Path("bin") / "java"

    def hashlink_base_flags(self, staged: Path, arch: str) -> list[str]:
        del arch
        flags = [
            "-O3", "-DNDEBUG", "-std=c11", "-fPIC", "-ftls-model=initial-exec", "-fno-strict-aliasing",
            "-fvisibility=hidden", "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC", "-DHL_STATIC",
            "-D_GNU_SOURCE",
            f"-I{staged / 'src'}", f"-I{staged / 'include'}",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and not paths.is_flatpak():
            flags.append("-march=native")
        if paths.is_flatpak() and Path("/app/include").is_dir():
            flags.append("-I/app/include")
        brew = _linuxbrew_root()
        if brew is not None:
            inc = brew / "include"
            if inc.is_dir():
                flags += ["-idirafter", str(inc)]
            for pkg in _BREW_LINK_PKGS:
                opt = _linuxbrew_opt(pkg)
                if opt and (opt / "include").is_dir():
                    flags += ["-idirafter", str(opt / "include")]
        return flags

    def sdl2_cflags(self) -> list[str]:
        flags: list[str] = []
        pkg_cfg = _find_tool("pkg-config") or _find_tool("pkgconf")
        if pkg_cfg:
            try:
                out = subprocess.check_output(
                    [pkg_cfg, "--cflags", "sdl2"],
                    env=_linuxbrew_pkgconfig_env(),
                    stderr=subprocess.DEVNULL,
                    text=True,
                ).strip()
                if out:
                    flags.extend(shlex.split(out))
            except Exception:
                pass
        if not flags:
            brew = _linuxbrew_root()
            candidates: list[Path] = []
            if paths.is_flatpak():
                candidates.append(Path("/app/include/SDL2"))
            candidates.append(Path("/usr/include/SDL2"))
            if brew is not None:
                candidates.append(brew / "include" / "SDL2")
            for opt_name in ("sdl2-compat", "sdl2"):
                opt = _linuxbrew_opt(opt_name)
                if opt is not None:
                    candidates.append(opt / "include" / "SDL2")
            for cand in candidates:
                if cand.is_dir():
                    flags.append(f"-I{cand}")
                    if cand.parent.is_dir() and cand.parent != Path("/usr/include"):
                        flags.append(f"-I{cand.parent}")
                    break
        if not flags:
            flags.append("-I/usr/include/SDL2")
        # Ensure parent of SDL2/ is searchable for `#include <SDL2/SDL.h>` when SDL2 lives in Linuxbrew.
        for f in list(flags):
            if f.startswith("-I") and f.endswith("/SDL2"):
                parent = Path(f[2:]).parent
                if parent != Path("/usr/include") and f"-I{parent}" not in flags:
                    flags.append(f"-I{parent}")
        gl_fb = _gl_fallback_dir()
        if gl_fb.is_dir():
            flags += ["-idirafter", str(gl_fb)]
        if "clang" not in Path(self.c_compiler()).name.lower():
            flags += ["-Wno-int-conversion"]
        return flags

    def native_compile_flags(self, hl_src_patched: Path, native_dir: Path) -> list[str]:
        flags = [
            "-O3", "-DNDEBUG", "-fPIC", "-fno-strict-aliasing",
            "-fvisibility=hidden", "-ffunction-sections", "-fdata-sections",
            "-DLIBHL_STATIC", "-D_GNU_SOURCE",
            f"-I{hl_src_patched / 'src'}",
            f"-I{native_dir / 'common'}",
            f"-I{native_dir}",
            "-DDOPAMINE_HL_NATIVE",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and not paths.is_flatpak():
            flags.append("-march=native")
        if paths.is_flatpak() and Path("/app/include").is_dir():
            flags.append("-I/app/include")
        brew = _linuxbrew_root()
        if brew is not None and (brew / "include").is_dir():
            flags += ["-idirafter", str(brew / "include")]
        return flags

    def hlc_compile_flags(self, hlc_dir: Path, hl_src_patched: Path, cc: str) -> list[str]:
        is_clang = "clang" in Path(cc).name.lower()
        warn_flags = ["-Wno-everything"] if is_clang else ["-w", "-Wno-int-conversion", "-Wno-incompatible-pointer-types"]
        flags = [
            "-O3",
            "-DNDEBUG",
            "-fno-strict-aliasing",
            "-fvisibility=hidden",
            "-ffunction-sections",
            "-fdata-sections",
            *warn_flags,
            "-DHL_THREADS",
            "-DLIBHL_STATIC",
            f"-I{hlc_dir}",
            f"-I{hl_src_patched / 'src'}",
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and not paths.is_flatpak():
            flags.append("-march=native")
        return flags

    def _build_wine_audio_helper(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> Path | None:
        if paths.is_flatpak():
            prebuilt = _install_prebuilt_flatpak_wine_audio(out_dir)
            if prebuilt is not None:
                return prebuilt

        winegcc = _find_tool("winegcc")
        winebuild = _find_tool("winebuild")
        mingw_gcc = _find_tool("x86_64-w64-mingw32-gcc")

        common_dir = native_dir / "common"
        linux_dir = native_dir / "linux"
        wine_dir = out_dir / "wine-audio"
        cmd_prefix: list[str] = []
        staged_src: Path | None = None

        # Inside Flatpak, org.freedesktop.Sdk has no winegcc/mingw-w64; bridge to the host's
        # compiler via flatpak-spawn --host using a host-visible copy of the tiny C/spec sources.
        if not (winegcc and winebuild) and not mingw_gcc and paths.is_flatpak():
            flatpak_spawn = shutil.which("flatpak-spawn")
            if flatpak_spawn:
                probe = subprocess.run(
                    [
                        flatpak_spawn, "--host", "sh", "-c",
                        'printf "%s\\n%s\\n%s\\n" "$(command -v winegcc 2>/dev/null || true)" '
                        '"$(command -v winebuild 2>/dev/null || true)" '
                        '"$(command -v x86_64-w64-mingw32-gcc 2>/dev/null || true)"',
                    ],
                    capture_output=True,
                    text=True,
                )
                if probe.returncode == 0:
                    lines = probe.stdout.splitlines()
                    h_winegcc = lines[0].strip() if len(lines) > 0 and lines[0].strip() else None
                    h_winebuild = lines[1].strip() if len(lines) > 1 and lines[1].strip() else None
                    h_mingw = lines[2].strip() if len(lines) > 2 and lines[2].strip() else None
                    if (h_winegcc and h_winebuild) or h_mingw:
                        winegcc, winebuild, mingw_gcc = h_winegcc, h_winebuild, h_mingw
                        cmd_prefix = [flatpak_spawn, "--host"]
                        staged_src = wine_dir / "_src"
                        if staged_src.exists():
                            shutil.rmtree(staged_src)
                        (staged_src / "common").mkdir(parents=True, exist_ok=True)
                        (staged_src / "linux").mkdir(parents=True, exist_ok=True)
                        for rel in ("bhfre.h", "dopamine_ipc.h", "dopamine_fre.c"):
                            shutil.copy2(common_dir / rel, staged_src / "common" / rel)
                        for rel in ("audio_helper_linux_wine.c", "dopamine_air.spec"):
                            shutil.copy2(linux_dir / rel, staged_src / "linux" / rel)
                        common_dir = staged_src / "common"
                        linux_dir = staged_src / "linux"
                        cwd = wine_dir

        try:
            if winegcc and winebuild:
                unix_dir = wine_dir / "x86_64-unix"
                wine_dir.mkdir(parents=True, exist_ok=True)
                unix_dir.mkdir(parents=True, exist_ok=True)

                spec_file = linux_dir / "dopamine_air.spec"
                air_dll_target = wine_dir / "dopamine_air.dll"
                air_so = wine_dir / "dopamine_air.dll.so"
                air_fake_pe = wine_dir / "Adobe AIR.dll"
                helper_exe_target = wine_dir / "DopamineBH-Audio.exe"

                # 1. MS-ABI Winelib FRE shim (no spaces in output name to avoid winegcc nm quoting bug)
                run_cmd(
                    [
                        *cmd_prefix,
                        winegcc, "-m64", "-O2", "-shared",
                        str(spec_file),
                        f"-I{common_dir}",
                        str(common_dir / "dopamine_fre.c"),
                        "-o", str(air_dll_target),
                    ],
                    cwd=cwd,
                )
                shutil.copy2(air_so, unix_dir / "dopamine_air.dll.so")

                # 2. Fake PE module named "Adobe AIR.dll" pointing to builtin dopamine_air.dll.so
                run_cmd(
                    [
                        *cmd_prefix,
                        winebuild, "--dll", "--fake-module", "-m64",
                        "-E", str(spec_file),
                        "-o", str(air_fake_pe),
                    ],
                    cwd=cwd,
                )

                # 3. Winelib audio helper (loopback TCP IPC + COM/WASAPI + POSIX->Wine path translation)
                # -mwindows selects the GUI subsystem so Wine does not spawn a headless conhost.exe.
                run_cmd(
                    [
                        *cmd_prefix,
                        winegcc, "-m64", "-mwindows", "-O2",
                        f"-I{common_dir}",
                        str(linux_dir / "audio_helper_linux_wine.c"),
                        "-lole32", "-lws2_32",
                        "-o", str(helper_exe_target),
                    ],
                    cwd=cwd,
                )
            elif mingw_gcc:
                # Cross-compile standalone Windows x86_64 PE helper + Adobe AIR.dll for Proton/Wine
                # on immutable distros (e.g. Bazzite) where wine-devel/winegcc is not layered.
                compile_mingw_wine_audio(
                    mingw_gcc,
                    staged_src if staged_src is not None else native_dir,
                    wine_dir,
                    run_cmd,
                    cwd,
                    cmd_prefix=cmd_prefix,
                )
            else:
                print(
                    "  | note: winegcc/winebuild and x86_64-w64-mingw32-gcc not found; skipping Linux Wwise audio helper "
                    "(install wine or `brew install mingw-w64` for game audio)",
                    flush=True,
                )
                return None
        finally:
            if staged_src is not None and staged_src.exists():
                shutil.rmtree(staged_src, ignore_errors=True)

        # Headless launcher wrapper invoked by native/linux/ane_linux.c
        return _install_wine_audio_wrapper(out_dir)

    def build_native_helpers(self, out_dir: Path, native_dir: Path, run_cmd: RunCmdFn, cwd: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        results: dict[str, Path] = {}
        cc = self.c_compiler()
        common_dir = native_dir / "common"

        fre_so = out_dir / "libAdobeAIR.so"
        run_cmd(
            [
                cc, "-O3", "-shared", "-fPIC",
                "-Wl,-soname,libAdobeAIR.so",
                f"-I{common_dir}",
                str(common_dir / "dopamine_fre.c"),
                "-o", str(fre_so),
            ],
            cwd=cwd,
        )
        results["fre_shim"] = fre_so

        # Host-side Steam IPC helper (used inside Flatpak via `flatpak-spawn --host` so
        # steamclient.so runs in the host PID namespace alongside native Steam).
        # Compiled with -std=c11 -D_POSIX_C_SOURCE=200809L (no _GNU_SOURCE) so glibc 2.38+
        # in the Flatpak SDK does not emit __isoc23_* symbols that fail on older host glibc.
        gen_steam_c = out_dir / "generated" / "dopamine_steam.c"
        steam_c = gen_steam_c if gen_steam_c.is_file() else (common_dir / "dopamine_steam.c")
        steam_helper = out_dir / "dopamine-steam-helper"
        run_cmd(
            [
                cc, "-O2", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-DDOPAMINE_STEAM_HELPER_MAIN",
                f"-I{common_dir}",
                str(steam_c),
                str(native_dir / "linux" / "steam_helper_linux.c"),
                "-o", str(steam_helper),
                "-ldl", "-lpthread",
            ],
            cwd=cwd,
        )
        results["steam_helper"] = steam_helper

        audio_helper = self._build_wine_audio_helper(out_dir, native_dir, run_cmd, cwd)
        if audio_helper is not None:
            results["audio_helper"] = audio_helper
        return results

    def link_prefix_flags(self) -> list[str]:
        return []

    def _ensure_host_so_shims(self, out_dir: Path) -> Path | None:
        """Create link-time unversioned symlinks (e.g. libGL.so -> /usr/lib64/libGL.so.1)
        on immutable hosts that ship runtime GPU/SDL2 .so files without -devel symlinks."""
        if not out_dir.is_dir():
            return None
        needed: list[tuple[str, str]] = []
        for lib_name, soname in (("GL", "libGL.so.1"), ("SDL2", "libSDL2-2.0.so.0")):
            if not _system_linkable_lib(lib_name):
                target = _find_system_versioned_so(soname)
                if target is not None:
                    needed.append((f"lib{lib_name}.so", str(target)))
        if not needed:
            return None
        shim_dir = out_dir / ".sys-libs"
        shim_dir.mkdir(parents=True, exist_ok=True)
        for link_name, target in needed:
            link_path = shim_dir / link_name
            if link_path.is_symlink() or link_path.exists():
                link_path.unlink()
            link_path.symlink_to(target)
        return shim_dir

    def link_flags(self, out_dir: Path) -> list[str]:
        flags: list[str] = []
        fre_so = out_dir / "libAdobeAIR.so"
        if fre_so.exists():
            flags += [str(fre_so), "-Wl,-rpath,$ORIGIN"]

        # Inside Flatpak, bundled libraries (e.g. libuv) live under /app/lib.
        if paths.is_flatpak() and Path("/app/lib").is_dir():
            flags += ["-L/app/lib", "-Wl,-rpath,/app/lib"]

        # Prefer host libGL.so.1 / libSDL2-2.0.so.0 shims (no rpath -> resolves host GPU & SDL2 at runtime).
        shim_dir = self._ensure_host_so_shims(out_dir)
        if shim_dir is not None:
            flags.append(f"-L{shim_dir}")

        # Add Linuxbrew library search paths (+ rpath) ONLY for libraries missing unversioned system .so/.a.
        brew_lib_dirs: list[Path] = []
        for lib_name, brew_pkgs in (
            ("SDL2", ("sdl2-compat", "sdl2")),
            ("png", ("libpng",)),
            ("jpeg", ("jpeg-turbo",)),
            ("turbojpeg", ("jpeg-turbo",)),
            ("uv", ("libuv",)),
            ("z", ("zlib", "zlib-ng-compat")),
        ):
            if _system_linkable_lib(lib_name):
                continue
            if lib_name == "SDL2" and shim_dir is not None and (shim_dir / "libSDL2.so").is_symlink():
                continue
            for pkg in brew_pkgs:
                opt = _linuxbrew_opt(pkg)
                if opt and (opt / "lib").is_dir():
                    lib_dir = opt / "lib"
                    if lib_dir not in brew_lib_dirs:
                        brew_lib_dirs.append(lib_dir)
                    break
        for lib_dir in brew_lib_dirs:
            flags += [f"-L{lib_dir}", f"-Wl,-rpath,{lib_dir}"]

        flags += [
            "-Wl,--gc-sections",
            *([] if os.environ.get("DOPAMINE_KEEP_SYMBOLS") == "1" else ["-Wl,--strip-all"]),
        ]
        if os.environ.get("DOPAMINE_PORTABLE_BUILD") != "1" and self._linker_supports_pack_relr():
            flags.append("-Wl,-z,pack-relative-relocs")
        flags += [
            "-lSDL2", "-lGL", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl",
        ]
        return flags

    def _linker_supports_pack_relr(self) -> bool:
        try:
            res = subprocess.run(
                [self.c_compiler(), "-x", "c", "-", "-Wl,-z,pack-relative-relocs", "-o", "/dev/null"],
                input="int main(void){return 0;}\n",
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            return res.returncode == 0
        except OSError:
            return False

    def test_native_flags(self, native_dir: Path) -> list[str]:
        return [
            "-O2", "-std=c11", "-D_GNU_SOURCE",
            f"-I{native_dir / 'common'}",
            "-lm", "-lpthread", "-ldl",
        ]

    def launch_env_extras(
        self,
        resources_dir: Path,
        client_dir: Path,
        env: dict[str, str],
        *,
        offline: bool,
        cfg: dict | None = None,
    ) -> None:
        del resources_dir
        if not offline:
            probe = probe_steam_client(env, client_dir=client_dir)
            mode = env.get("DOPAMINE_ONLINE_MODE", "official")
            _apply_flatpak_steam_action(flatpak_steam_policy(probe, mode), probe, env)
            offline = env.get("DOPAMINE_ONLINE_MODE") == "offline"
            if not offline and probe.self_pid_isolated and probe.host_steam_helper is not None:
                env.setdefault("DOPAMINE_STEAM_HELPER", str(probe.host_steam_helper))
        if not offline:
            env.setdefault("SteamAppId", "291550")
            env.setdefault("SteamGameId", "291550")
        lcfg = (cfg or {}).get("linux") or {}
        sdl_driver = str(lcfg.get("sdlVideoDriver", "auto")).strip().lower()
        if sdl_driver in ("wayland", "x11"):
            env["SDL_VIDEODRIVER"] = sdl_driver
        _apply_gpu_offload(env, lcfg.get("preferDedicatedGpu", True) is not False)
        wine_bin = str(lcfg.get("wineBinary", "")).strip()
        if wine_bin:
            env["DOPAMINE_WINE"] = wine_bin
        wine_pfx = str(lcfg.get("winePrefix", "")).strip()
        if wine_pfx:
            env["DOPAMINE_WINEPREFIX"] = wine_pfx

    def wrap_launch_cmd(self, cmd: list[str], cfg: dict | None = None) -> list[str]:
        lcfg = (cfg or {}).get("linux") or {}
        if lcfg.get("gamemode"):
            gm = shutil.which("gamemoderun")
            if gm:
                return [gm, *cmd]
        return cmd
