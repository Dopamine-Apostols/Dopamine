"""Privacy-preserving anonymous performance telemetry client for DopamineBH.

Collects zero-PII post-session performance metrics strictly when the user has
opted in (`telemetryOptIn: true` in build/dopamine-config.json) and transmits a
single best-effort HTTPS POST from a detached background process so gameplay
and shutdown are never delayed.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from pipeline import paths, platforms

SCHEMA_VERSION = 1
DEFAULT_TELEMETRY_URL = "https://dopamine-telemetry.oscar-labbe.fr/v1/telemetry"
MAX_PAYLOAD_BYTES = 2048
MIN_SESSION_SEC = 30.0
MIN_SESSION_FRAMES = 300
HTTP_TIMEOUT_SEC = 3.0
USER_AGENT = "DopamineBH-Telemetry/1"

ALLOWED_OS = frozenset({"linux", "macos", "windows"})
ALLOWED_ARCH = frozenset({"x86_64", "arm64"})
ALLOWED_PACKAGING = frozenset({"flatpak", "native"})
ALLOWED_GPU_VENDORS = frozenset({"AMD", "NVIDIA", "Intel", "Apple", "Other", "Unknown"})
ALLOWED_RENDERERS = frozenset({"metal", "opengl", "dx11", "dx12", "vulkan"})
ALLOWED_AUDIO_MODES = frozenset({"native", "async-helper", "muted"})
ALLOWED_DISPLAY_MODES = frozenset({"game", "borderless", "fullscreen", "windowed"})

_SAFE_STR_RE = re.compile(r"^[0-9A-Za-z._ +\-]+$")
_SAFE_VER_RE = re.compile(r"^[0-9A-Za-z._+\-]+$")

# Strict schema definition: key -> (kind, constraint)
# kind in ("int", "float", "bool", "str", "enum", "ver")
SCHEMA_SPEC: dict[str, tuple[str, Any]] = {
    "schemaVersion": ("int", (SCHEMA_VERSION, SCHEMA_VERSION)),
    "dopamineVersion": ("ver", 32),
    "brawlhallaVersion": ("ver", 32),
    "os": ("enum", ALLOWED_OS),
    "osVersion": ("ver", 32),
    "arch": ("enum", ALLOWED_ARCH),
    "packaging": ("enum", ALLOWED_PACKAGING),
    "cpuFamily": ("str", 64),
    "cpuCores": ("int", (1, 512)),
    "gpuVendor": ("enum", ALLOWED_GPU_VENDORS),
    "gpuFamily": ("str", 64),
    "renderer": ("enum", ALLOWED_RENDERERS),
    "audioMode": ("enum", ALLOWED_AUDIO_MODES),
    "displayMode": ("enum", ALLOWED_DISPLAY_MODES),
    "fpsCap": ("int", (0, 1000)),
    "vsync": ("bool", None),
    "precisionPacer": ("bool", None),
    "directPresent": ("bool", None),
    "gcDeferInMatch": ("bool", None),
    "modsActive": ("bool", None),
    "sessionSec": ("float", (MIN_SESSION_SEC, 86400.0)),
    "totalFrames": ("int", (MIN_SESSION_FRAMES, 100_000_000)),
    "fpsAvg": ("float", (0.0, 2000.0)),
    "fpsOnePercentLow": ("float", (0.0, 2000.0)),
    "frameMsP50": ("float", (0.0, 5000.0)),
    "frameMsP95": ("float", (0.0, 5000.0)),
    "frameMsP99": ("float", (0.0, 5000.0)),
    "frameMsMax": ("float", (0.0, 5000.0)),
    "hitches": ("int", (0, 10_000_000)),
    "rssMbPeak": ("float", (0.0, 131072.0)),
    "cpuPercentAvg": ("float", (-1.0, 10000.0)),
    "gpuPercentAvg": ("float", (-1.0, 100.0)),
}

ALLOWED_KEYS = frozenset(SCHEMA_SPEC.keys())


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_strict_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def validate_payload(payload: Any) -> tuple[bool, str]:
    """Validate a telemetry payload against the strict zero-PII schema."""
    if not isinstance(payload, dict):
        return False, "payload must be a JSON object"
    keys = set(payload.keys())
    if keys != ALLOWED_KEYS:
        extra = sorted(keys - ALLOWED_KEYS)
        missing = sorted(ALLOWED_KEYS - keys)
        if extra:
            return False, f"unexpected fields: {', '.join(extra[:5])}"
        return False, f"missing fields: {', '.join(missing[:5])}"

    for key, (kind, constraint) in SCHEMA_SPEC.items():
        val = payload[key]
        if kind == "bool":
            if not isinstance(val, bool):
                return False, f"{key} must be bool"
        elif kind == "int":
            lo, hi = constraint
            if not _is_strict_int(val) or val < lo or val > hi:
                return False, f"{key} out of range [{lo}, {hi}]"
        elif kind == "float":
            lo, hi = constraint
            if not _is_strict_num(val) or float(val) < lo or float(val) > hi:
                return False, f"{key} out of range [{lo}, {hi}]"
        elif kind == "enum":
            if not isinstance(val, str) or val not in constraint:
                return False, f"{key} not in allowed enum"
        elif kind == "ver":
            if not isinstance(val, str) or not (1 <= len(val) <= constraint) or not _SAFE_VER_RE.fullmatch(val):
                return False, f"{key} invalid version/token"
        elif kind == "str":
            if not isinstance(val, str) or not (1 <= len(val) <= constraint) or not _SAFE_STR_RE.fullmatch(val):
                return False, f"{key} invalid string"

    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(raw) > MAX_PAYLOAD_BYTES:
        return False, f"payload exceeds {MAX_PAYLOAD_BYTES} bytes"
    return True, "ok"


def sanitize_token(raw: str, max_len: int = 64, *, default: str = "unknown", allow_space: bool = True) -> str:
    """Strip any path/control/PII-prone characters and clamp length."""
    if not isinstance(raw, str):
        return default
    cleaned = raw.replace("/", " ").replace("\\", " ").replace(":", " ")
    allowed = r"[^0-9A-Za-z._ +\-]" if allow_space else r"[^0-9A-Za-z._+\-]"
    cleaned = re.sub(allowed, " ", cleaned)
    if allow_space:
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._-+")
    else:
        cleaned = re.sub(r"\s+", "-", cleaned).strip(" ._-+")
    if not cleaned:
        return default
    return cleaned[:max_len].strip() or default


def sanitize_cpu_family(raw: str) -> str:
    """Normalize raw CPU brand strings to a coarse model family (no clock/core noise)."""
    if not isinstance(raw, str) or not raw.strip():
        return "unknown"
    s = raw
    s = re.sub(r"\((?:R|TM|C|r|tm|c)\)", "", s)
    s = re.sub(r"@\s*\d+(?:\.\d+)?\s*[GM]Hz", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d+-Core\s+Processor\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:CPU|Processor)\b", "", s, flags=re.IGNORECASE)
    return sanitize_token(s, max_len=64, default="unknown", allow_space=True)


def sanitize_gpu_family(raw: str, vendor_hint: str | None = None) -> tuple[str, str]:
    """Extract coarse (gpuVendor, gpuFamily) from a raw GPU description."""
    text = raw if isinstance(raw, str) else ""
    lower = text.lower()
    vendor = vendor_hint if vendor_hint in ALLOWED_GPU_VENDORS else "Unknown"
    if vendor == "Unknown":
        if "nvidia" in lower or "geforce" in lower or "quadro" in lower or "rtx" in lower or "gtx" in lower:
            vendor = "NVIDIA"
        elif "amd" in lower or "ati" in lower or "radeon" in lower:
            vendor = "AMD"
        elif "intel" in lower or "uhd graphics" in lower or "iris" in lower or "arc " in lower:
            vendor = "Intel"
        elif "apple" in lower:
            vendor = "Apple"
        elif text.strip():
            vendor = "Other"

    # Strip lspci revision suffixes and prefer the marketing name in brackets when present.
    s = re.sub(r"\(rev\s+[0-9a-fA-F]+\)", "", text)
    brackets = re.findall(r"\[([^\]]+)\]", s)
    chosen = ""
    for b in brackets:
        if b.strip().upper() not in ("AMD/ATI", "AMD", "ATI", "NVIDIA", "INTEL"):
            chosen = b
            break
    if not chosen:
        chosen = re.sub(r"\[[^\]]+\]", "", s)
    chosen = re.sub(r"\((?:R|TM|C|r|tm|c)\)", "", chosen)
    family = sanitize_token(chosen, max_len=64, default="unknown", allow_space=True)
    return vendor, family


def detect_dopamine_version(root: Path, data_root: Path) -> str:
    """Read DopamineBH version from installed version stamp or launcher/Cargo.toml."""
    for base in (data_root, root):
        stamp = base / "build" / "dopamine-version.json"
        if stamp.is_file():
            try:
                data = json.loads(stamp.read_text(encoding="utf-8"))
                tag = str(data.get("tag", "")).strip().lstrip("vV")
                if tag:
                    return sanitize_token(tag, max_len=32, default="unknown", allow_space=False)
            except Exception:
                pass
    cargo_toml = root / "launcher" / "Cargo.toml"
    if cargo_toml.is_file():
        try:
            text = cargo_toml.read_text(encoding="utf-8", errors="replace")
            m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
            if m:
                return sanitize_token(m.group(1).lstrip("vV"), max_len=32, default="unknown", allow_space=False)
        except Exception:
            pass
    return "unknown"


def detect_os_version() -> str:
    """Return a coarse OS release token (distro+version, macOS major.minor, Windows release)."""
    if sys.platform.startswith("linux"):
        os_rel = Path("/etc/os-release")
        distro_id = "linux"
        ver_id = ""
        if os_rel.is_file():
            try:
                for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("ID="):
                        distro_id = line.split("=", 1)[1].strip().strip('"').lower()
                    elif line.startswith("VERSION_ID="):
                        ver_id = line.split("=", 1)[1].strip().strip('"')
            except OSError:
                pass
        raw = f"{distro_id}-{ver_id}" if ver_id else distro_id
        return sanitize_token(raw, max_len=32, default="linux", allow_space=False)

    if sys.platform == "darwin":
        try:
            ver = subprocess.check_output(
                ["sw_vers", "-productVersion"], text=True, stderr=subprocess.DEVNULL, timeout=1.5
            ).strip()
            parts = ver.split(".")
            coarse = ".".join(parts[:2]) if len(parts) >= 2 else ver
            return sanitize_token(coarse, max_len=32, default="unknown", allow_space=False)
        except Exception:
            return "unknown"

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
                build_str = str(winreg.QueryValueEx(k, "CurrentBuild")[0])
                disp_ver = ""
                try:
                    disp_ver = str(winreg.QueryValueEx(k, "DisplayVersion")[0])
                except OSError:
                    pass
                major = "11" if (build_str.isdigit() and int(build_str) >= 22000) else "10"
                raw = f"{major}-{disp_ver}" if disp_ver else major
                return sanitize_token(raw, max_len=32, default="windows", allow_space=False)
        except Exception:
            return sanitize_token(platform.release(), max_len=32, default="windows", allow_space=False)

    return "unknown"


def detect_hardware_info(cfg: dict | None = None) -> dict[str, Any]:
    """Collect coarse, sanitized OS/CPU/GPU hardware family metadata."""
    plat = platforms.current()
    arch = plat.arch_tag if plat.arch_tag in ALLOWED_ARCH else "x86_64"
    os_name = plat.name if plat.name in ALLOWED_OS else "linux"
    cpu_cores = max(1, min(512, int(os.cpu_count() or 1)))
    cpu_raw = ""
    gpu_raw = ""
    gpu_vendor_hint: str | None = None

    if sys.platform.startswith("linux"):
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.is_file():
            try:
                for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.lower().startswith("model name"):
                        cpu_raw = line.split(":", 1)[1].strip()
                        break
            except OSError:
                pass
        try:
            from pipeline.platforms import linux as linux_plat

            gpus = linux_plat.list_drm_gpus()
            prefer_dgpu = bool((cfg or {}).get("linux", {}).get("preferDedicatedGpu", True))
            chosen = (linux_plat.pick_dedicated_gpu(gpus) if prefer_dgpu else None) or (gpus[0] if gpus else None)
            if chosen is not None:
                gpu_vendor_hint = chosen.vendor_name if chosen.vendor_name in ALLOWED_GPU_VENDORS else "Other"
                lspci = shutil.which("lspci")
                if lspci:
                    try:
                        out = subprocess.check_output(
                            [lspci, "-s", chosen.slot], text=True, stderr=subprocess.DEVNULL, timeout=1.5
                        ).strip()
                        if out:
                            gpu_raw = out.split(":", 2)[-1].strip()
                    except Exception:
                        pass
                if not gpu_raw:
                    # Flatpak-safe fallback using PCI device ID + driver name (zero PII).
                    gpu_raw = f"{chosen.driver} {chosen.pci_id.replace(':', '-')}"
        except Exception:
            pass
        if not gpu_raw and shutil.which("lspci"):
            try:
                out = subprocess.check_output(["lspci"], text=True, stderr=subprocess.DEVNULL, timeout=1.5)
                for line in out.splitlines():
                    if any(k in line for k in ("VGA compatible controller", "3D controller", "Display controller")):
                        gpu_raw = line.split(":", 2)[-1].strip()
                        break
            except Exception:
                pass

    elif sys.platform == "darwin":
        try:
            cpu_raw = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, stderr=subprocess.DEVNULL, timeout=1.5
            ).strip()
            if "apple" in cpu_raw.lower():
                gpu_raw = cpu_raw
                gpu_vendor_hint = "Apple"
        except Exception:
            pass

    elif sys.platform == "win32":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                cpu_raw = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
        try:
            import ctypes

            class _DISPLAY_DEVICEW(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("DeviceName", ctypes.c_wchar * 32),
                    ("DeviceString", ctypes.c_wchar * 128),
                    ("StateFlags", ctypes.c_ulong),
                    ("DeviceID", ctypes.c_wchar * 128),
                    ("DeviceKey", ctypes.c_wchar * 128),
                ]

            dd = _DISPLAY_DEVICEW()
            dd.cb = ctypes.sizeof(dd)
            if ctypes.windll.user32.EnumDisplayDevicesW(None, 0, ctypes.byref(dd), 0):
                gpu_raw = dd.DeviceString.strip()
        except Exception:
            pass

    gpu_vendor, gpu_family = sanitize_gpu_family(gpu_raw, vendor_hint=gpu_vendor_hint)
    return {
        "os": os_name,
        "osVersion": detect_os_version(),
        "arch": arch,
        "packaging": "flatpak" if paths.is_flatpak() else "native",
        "cpuFamily": sanitize_cpu_family(cpu_raw),
        "cpuCores": cpu_cores,
        "gpuVendor": gpu_vendor,
        "gpuFamily": gpu_family,
    }


def resolve_endpoint_url() -> str | None:
    """Resolve telemetry HTTPS URL; empty or 'off'/'0' disables submission."""
    override = os.environ.get("DOPAMINE_TELEMETRY_URL")
    if override is not None:
        cleaned = override.strip()
        if not cleaned or cleaned.lower() in ("off", "0", "false", "disabled", "none"):
            return None
        return cleaned
    return DEFAULT_TELEMETRY_URL


def _clamp_float(val: Any, lo: float, hi: float, digits: int, default: float = 0.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return round(max(lo, min(hi, f)), digits)


def _clamp_int(val: Any, lo: int, hi: int, default: int = 0) -> int:
    try:
        i = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, i))


def build_payload(
    telem_json: dict[str, Any],
    cfg: dict[str, Any],
    *,
    brawlhalla_version: str,
    root: Path,
    data_root: Path,
    mods_active: bool,
    host_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and validate a strict zero-PII schemaVersion=1 telemetry payload."""
    hw = host_info if host_info is not None else detect_hardware_info(cfg)
    sess = telem_json.get("session")
    use_session = isinstance(sess, dict) and _clamp_int(sess.get("frames", 0), 0, 100_000_000) > 0

    renderer = str(telem_json.get("renderer") or cfg.get("renderer") or "").strip().lower()
    if renderer not in ALLOWED_RENDERERS:
        cfg_r = str(cfg.get("renderer", "")).strip().lower()
        renderer = cfg_r if cfg_r in ALLOWED_RENDERERS else platforms.current().default_renderer

    audio_mode = str(cfg.get("audioMode", "")).strip().lower()
    if audio_mode not in ALLOWED_AUDIO_MODES:
        audio_mode = platforms.current().default_audio_mode

    display_mode = str(cfg.get("displayMode", "game")).strip().lower()
    if display_mode not in ALLOWED_DISPLAY_MODES:
        display_mode = "game"

    session_sec = _clamp_float(telem_json.get("uptimeSec", 0.0), 0.0, 86400.0, 1)
    if use_session:
        assert isinstance(sess, dict)
        total_frames = _clamp_int(sess.get("frames", telem_json.get("totalFrames", 0)), 0, 100_000_000)
        fps_avg = _clamp_float(sess.get("fpsAvg", 0.0), 0.0, 2000.0, 1)
        fps_1p = _clamp_float(sess.get("onePercentLowFps", 0.0), 0.0, 2000.0, 1)
        p50 = _clamp_float(sess.get("p50Ms", 0.0), 0.0, 5000.0, 2)
        p95 = _clamp_float(sess.get("p95Ms", 0.0), 0.0, 5000.0, 2)
        p99 = _clamp_float(sess.get("p99Ms", 0.0), 0.0, 5000.0, 2)
        mx = _clamp_float(sess.get("maxMs", 0.0), 0.0, 5000.0, 2)
        hitches = _clamp_int(sess.get("hitches", 0), 0, 10_000_000)
        rss_peak = _clamp_float(sess.get("rssMbPeak", 0.0), 0.0, 131072.0, 1)
        cpu_avg = _clamp_float(sess.get("cpuPercentAvg", -1.0), -1.0, 10000.0, 1, default=-1.0)
        gpu_avg = _clamp_float(sess.get("gpuPercentAvg", -1.0), -1.0, 100.0, 1, default=-1.0)
    else:
        # Fallback for client binaries built before DopaminePerf session histogram support.
        total_frames = _clamp_int(telem_json.get("totalFrames", 0), 0, 100_000_000)
        fps_avg = _clamp_float(telem_json.get("fps", 0.0), 0.0, 2000.0, 1)
        fps_1p = _clamp_float(telem_json.get("onePercentLowFps", 0.0), 0.0, 2000.0, 1)
        p50 = _clamp_float(telem_json.get("p50Ms", 0.0), 0.0, 5000.0, 2)
        p95 = _clamp_float(telem_json.get("p95Ms", 0.0), 0.0, 5000.0, 2)
        p99 = _clamp_float(telem_json.get("p99Ms", 0.0), 0.0, 5000.0, 2)
        mx = _clamp_float(telem_json.get("maxMs", 0.0), 0.0, 5000.0, 2)
        hitches = _clamp_int(telem_json.get("hitches", 0), 0, 10_000_000)
        rss_raw = telem_json.get("rssMb") or telem_json.get("memoryMb") or 0.0
        rss_peak = _clamp_float(rss_raw, 0.0, 131072.0, 1)
        cpu_avg = _clamp_float(telem_json.get("cpuPercent", -1.0), -1.0, 10000.0, 1, default=-1.0)
        gpu_avg = _clamp_float(telem_json.get("gpuPercent", -1.0), -1.0, 100.0, 1, default=-1.0)

    payload: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "dopamineVersion": detect_dopamine_version(root, data_root),
        "brawlhallaVersion": sanitize_token(brawlhalla_version, max_len=32, default="unknown", allow_space=False),
        "os": hw["os"] if hw.get("os") in ALLOWED_OS else "linux",
        "osVersion": sanitize_token(str(hw.get("osVersion", "unknown")), max_len=32, default="unknown", allow_space=False),
        "arch": hw["arch"] if hw.get("arch") in ALLOWED_ARCH else "x86_64",
        "packaging": hw["packaging"] if hw.get("packaging") in ALLOWED_PACKAGING else "native",
        "cpuFamily": sanitize_cpu_family(str(hw.get("cpuFamily", "unknown"))),
        "cpuCores": _clamp_int(hw.get("cpuCores", 1), 1, 512, default=1),
        "gpuVendor": hw["gpuVendor"] if hw.get("gpuVendor") in ALLOWED_GPU_VENDORS else "Unknown",
        "gpuFamily": sanitize_token(str(hw.get("gpuFamily", "unknown")), max_len=64, default="unknown", allow_space=True),
        "renderer": renderer,
        "audioMode": audio_mode,
        "displayMode": display_mode,
        "fpsCap": _clamp_int(cfg.get("fpsCap", 120), 0, 1000, default=120),
        "vsync": bool(cfg.get("vsync", False)),
        "precisionPacer": bool(cfg.get("precisionPacer", True)),
        "directPresent": bool(cfg.get("directPresent", True)),
        "gcDeferInMatch": bool(cfg.get("gcDeferInMatch", True)),
        "modsActive": bool(mods_active),
        "sessionSec": session_sec,
        "totalFrames": total_frames,
        "fpsAvg": fps_avg,
        "fpsOnePercentLow": fps_1p,
        "frameMsP50": p50,
        "frameMsP95": p95,
        "frameMsP99": p99,
        "frameMsMax": mx,
        "hitches": hitches,
        "rssMbPeak": rss_peak,
        "cpuPercentAvg": cpu_avg,
        "gpuPercentAvg": gpu_avg,
    }
    return payload


def _find_curl() -> str | None:
    if platform.system() == "Windows":
        sys_curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
        if sys_curl.is_file():
            return str(sys_curl)
        return shutil.which("curl.exe") or shutil.which("curl")
    return shutil.which("curl")


def _urlopen_certifi(req: urllib.request.Request, timeout: float):
    try:
        import certifi  # type: ignore
    except ImportError:
        return None
    ctx = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def send_payload(
    payload: dict[str, Any],
    *,
    url: str | None = None,
    timeout: float = HTTP_TIMEOUT_SEC,
    allow_http: bool = False,
) -> bool:
    """Best-effort, silent HTTPS POST of a validated telemetry payload."""
    target = url if url is not None else resolve_endpoint_url()
    if not target:
        return False
    if not target.startswith("https://") and not (allow_http and target.startswith("http://")):
        return False
    ok, _reason = validate_payload(payload)
    if not ok:
        return False

    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    req = urllib.request.Request(
        target,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLCertVerificationError):
            try:
                resp = _urlopen_certifi(req, timeout)
                if resp is not None:
                    with resp:
                        return 200 <= getattr(resp, "status", 200) < 300
            except Exception:
                pass
            curl = _find_curl()
            if curl:
                try:
                    res = subprocess.run(
                        [
                            curl,
                            "-fsS",
                            "--connect-timeout",
                            str(min(2.0, timeout)),
                            "--max-time",
                            str(timeout),
                            "-X",
                            "POST",
                            "-H",
                            "Content-Type: application/json",
                            "-A",
                            USER_AGENT,
                            "--data-binary",
                            "@-",
                            target,
                        ],
                        input=body,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=timeout + 1.0,
                    )
                    return res.returncode == 0
                except Exception:
                    return False
        return False
    except Exception:
        return False


def should_submit(
    cfg: dict[str, Any],
    *,
    online_mode: str,
    seconds_arg: float | None,
    telem_path: Path,
    pre_launch_mtime_ns: int | None,
    url: str | None = None,
) -> bool:
    """Gate telemetry submission on opt-in, online mode, non-smoke run, and fresh output."""
    if cfg.get("telemetryOptIn") is not True:
        return False
    if online_mode == "offline":
        return False
    if seconds_arg is not None and seconds_arg > 0:
        return False
    target = url if url is not None else resolve_endpoint_url()
    if not target:
        return False
    if not telem_path.is_file():
        return False
    if pre_launch_mtime_ns is not None:
        try:
            if telem_path.stat().st_mtime_ns <= pre_launch_mtime_ns:
                return False
        except OSError:
            return False
    return True


def _has_active_mods(data_root: Path) -> bool:
    mods_dir = data_root / "build" / "mods-active"
    if not mods_dir.is_dir():
        return False
    try:
        return any(not p.name.startswith(".") for p in mods_dir.iterdir())
    except OSError:
        return False


def spawn_detached_sender(payload: dict[str, Any], *, root: Path, url: str | None = None) -> bool:
    """Spawn a completely detached child process that posts the payload and deletes its temp file."""
    ok, _reason = validate_payload(payload)
    if not ok:
        return False
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix="dopamine-telem-",
            suffix=".json",
            delete=False,
        ) as f:
            json.dump(payload, f, separators=(",", ":"), ensure_ascii=True)
            tmp_path = f.name

        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if url is not None:
            env["DOPAMINE_TELEMETRY_URL"] = url

        kwargs: dict[str, Any] = {
            "cwd": str(root),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if sys.platform == "win32":
            flags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
            kwargs["creationflags"] = flags
        else:
            kwargs["start_new_session"] = True

        subprocess.Popen(
            [sys.executable, "-m", "pipeline.telemetry", "--send-file", tmp_path],
            **kwargs,
        )
        return True
    except Exception:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False


def maybe_submit_session(
    *,
    telem_path: Path,
    cfg: dict[str, Any],
    online_mode: str,
    seconds_arg: float | None,
    pre_launch_mtime_ns: int | None,
    brawlhalla_version: str,
    root: Path,
    data_root: Path,
    disable_mods: bool = False,
) -> bool:
    """Best-effort post-session entrypoint called by dopamine.py after client exit."""
    try:
        url = resolve_endpoint_url()
        if not should_submit(
            cfg,
            online_mode=online_mode,
            seconds_arg=seconds_arg,
            telem_path=telem_path,
            pre_launch_mtime_ns=pre_launch_mtime_ns,
            url=url,
        ):
            return False
        raw = json.loads(telem_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return False
        mods_active = False if disable_mods else _has_active_mods(data_root)
        payload = build_payload(
            raw,
            cfg,
            brawlhalla_version=brawlhalla_version,
            root=root,
            data_root=data_root,
            mods_active=mods_active,
        )
        ok, _reason = validate_payload(payload)
        if not ok:
            return False
        return spawn_detached_sender(payload, root=root, url=url)
    except Exception:
        return False


def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pipeline.telemetry", description="DopamineBH anonymous telemetry sender")
    ap.add_argument("--send-file", type=Path, required=True, help="Temporary JSON payload file to POST and unlink")
    args = ap.parse_args(argv)
    path: Path = args.send_file
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        send_payload(data)
    except Exception:
        pass
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
