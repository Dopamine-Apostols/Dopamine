#!/usr/bin/env python3
"""Minimal zero-PII HTTPS telemetry collector for DopamineBH.

Designed to sit behind a TLS-terminating reverse proxy (Traefik / Cloudflare Tunnel).
Zero third-party dependencies: Python 3.12 stdlib HTTP server + SQLite (WAL mode).
Never stores or logs client IP addresses, user agents, or sub-day timestamps.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import queue
import re
import secrets
import signal
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MAX_PAYLOAD_BYTES = 2048
MIN_SESSION_SEC = 30.0
MIN_SESSION_FRAMES = 300

ALLOWED_OS = frozenset({"linux", "macos", "windows"})
ALLOWED_ARCH = frozenset({"x86_64", "arm64"})
ALLOWED_PACKAGING = frozenset({"flatpak", "native"})
ALLOWED_GPU_VENDORS = frozenset({"AMD", "NVIDIA", "Intel", "Apple", "Other", "Unknown"})
ALLOWED_RENDERERS = frozenset({"metal", "opengl", "dx11", "dx12", "vulkan"})
ALLOWED_AUDIO_MODES = frozenset({"native", "async-helper", "muted"})
ALLOWED_DISPLAY_MODES = frozenset({"game", "borderless", "fullscreen", "windowed"})

_SAFE_STR_RE = re.compile(r"^[0-9A-Za-z._ +\-]+$")
_SAFE_VER_RE = re.compile(r"^[0-9A-Za-z._+\-]+$")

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

DB_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_day TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    dopamine_version TEXT NOT NULL,
    brawlhalla_version TEXT NOT NULL,
    os TEXT NOT NULL,
    os_version TEXT NOT NULL,
    arch TEXT NOT NULL,
    packaging TEXT NOT NULL,
    cpu_family TEXT NOT NULL,
    cpu_cores INTEGER NOT NULL,
    gpu_vendor TEXT NOT NULL,
    gpu_family TEXT NOT NULL,
    renderer TEXT NOT NULL,
    audio_mode TEXT NOT NULL,
    display_mode TEXT NOT NULL,
    fps_cap INTEGER NOT NULL,
    vsync INTEGER NOT NULL,
    precision_pacer INTEGER NOT NULL,
    direct_present INTEGER NOT NULL,
    gc_defer_in_match INTEGER NOT NULL,
    mods_active INTEGER NOT NULL,
    session_sec REAL NOT NULL,
    total_frames INTEGER NOT NULL,
    fps_avg REAL NOT NULL,
    fps_one_percent_low REAL NOT NULL,
    frame_ms_p50 REAL NOT NULL,
    frame_ms_p95 REAL NOT NULL,
    frame_ms_p99 REAL NOT NULL,
    frame_ms_max REAL NOT NULL,
    hitches INTEGER NOT NULL,
    rss_mb_peak REAL NOT NULL,
    cpu_percent_avg REAL NOT NULL,
    gpu_percent_avg REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(received_day);
CREATE INDEX IF NOT EXISTS idx_sessions_env ON sessions(os, renderer, dopamine_version);
CREATE INDEX IF NOT EXISTS idx_sessions_gpu ON sessions(gpu_vendor, gpu_family);
"""


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_strict_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def validate_payload(payload: Any) -> tuple[bool, str]:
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

    return True, "ok"


class EphemeralRateLimiter:
    """In-memory sliding-window rate limiter using a daily-rotated HMAC salt (zero IP persistence)."""

    def __init__(self, max_requests: int = 20, window_sec: float = 3600.0, max_keys: int = 50_000) -> None:
        self.max_requests = max(1, max_requests)
        self.window_sec = max(1.0, window_sec)
        self.max_keys = max(100, max_keys)
        self._lock = threading.Lock()
        self._salt = secrets.token_bytes(32)
        self._salt_born = time.monotonic()
        self._buckets: dict[bytes, deque[float]] = {}

    def _rotate_if_needed(self, now: float) -> None:
        if now - self._salt_born >= 86400.0:
            self._salt = secrets.token_bytes(32)
            self._salt_born = now
            self._buckets.clear()

    def allow(self, raw_client_key: str, *, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        with self._lock:
            self._rotate_if_needed(ts)
            digest = hmac.new(self._salt, raw_client_key.encode("utf-8", errors="replace"), hashlib.sha256).digest()[:16]
            cutoff = ts - self.window_sec

            if len(self._buckets) >= self.max_keys and digest not in self._buckets:
                # Evict stale buckets before enforcing hard memory cap.
                stale = [k for k, q in self._buckets.items() if not q or q[-1] <= cutoff]
                for k in stale:
                    del self._buckets[k]
                if len(self._buckets) >= self.max_keys:
                    oldest = min(self._buckets.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)[0]
                    del self._buckets[oldest]

            q = self._buckets.get(digest)
            if q is None:
                q = deque()
                self._buckets[digest] = q
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(math.ceil(q[0] + self.window_sec - ts)))
                return False, retry_after
            q.append(ts)
            return True, 0


class TelemetryStore:
    """Thread-safe SQLite WAL store for anonymous performance sessions."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute("PRAGMA busy_timeout=5000;")
        self._conn.executescript(DB_SCHEMA_SQL)
        self._conn.commit()

    def insert(self, payload: dict[str, Any]) -> None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        row = (
            day,
            int(payload["schemaVersion"]),
            payload["dopamineVersion"],
            payload["brawlhallaVersion"],
            payload["os"],
            payload["osVersion"],
            payload["arch"],
            payload["packaging"],
            payload["cpuFamily"],
            int(payload["cpuCores"]),
            payload["gpuVendor"],
            payload["gpuFamily"],
            payload["renderer"],
            payload["audioMode"],
            payload["displayMode"],
            int(payload["fpsCap"]),
            1 if payload["vsync"] else 0,
            1 if payload["precisionPacer"] else 0,
            1 if payload["directPresent"] else 0,
            1 if payload["gcDeferInMatch"] else 0,
            1 if payload["modsActive"] else 0,
            float(payload["sessionSec"]),
            int(payload["totalFrames"]),
            float(payload["fpsAvg"]),
            float(payload["fpsOnePercentLow"]),
            float(payload["frameMsP50"]),
            float(payload["frameMsP95"]),
            float(payload["frameMsP99"]),
            float(payload["frameMsMax"]),
            int(payload["hitches"]),
            float(payload["rssMbPeak"]),
            float(payload["cpuPercentAvg"]),
            float(payload["gpuPercentAvg"]),
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (
                    received_day, schema_version, dopamine_version, brawlhalla_version,
                    os, os_version, arch, packaging, cpu_family, cpu_cores,
                    gpu_vendor, gpu_family, renderer, audio_mode, display_mode,
                    fps_cap, vsync, precision_pacer, direct_present, gc_defer_in_match,
                    mods_active, session_sec, total_frames, fps_avg, fps_one_percent_low,
                    frame_ms_p50, frame_ms_p95, frame_ms_p99, frame_ms_max,
                    hitches, rss_mb_peak, cpu_percent_avg, gpu_percent_avg
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?
                )
                """,
                row,
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _fmt_pct(val: float) -> str:
    return f"{val:.1f}%" if val >= 0.0 else "n/a"


def build_discord_webhook_body(payload: dict[str, Any]) -> dict[str, Any]:
    """Format an anonymous telemetry payload as a compact Discord webhook embed."""
    os_label = {"linux": "Linux", "macos": "macOS", "windows": "Windows"}.get(
        payload["os"], payload["os"]
    )
    fps_cap = int(payload["fpsCap"])
    cap_str = f"{fps_cap} cap" if fps_cap > 0 else "uncapped"
    session_min = float(payload["sessionSec"]) / 60.0
    hitches = int(payload["hitches"])
    healthy = hitches == 0 and (fps_cap == 0 or float(payload["fpsOnePercentLow"]) >= fps_cap * 0.85)
    color = 0x22C55E if healthy else 0xF59E0B

    flags = [
        f"VSync={'on' if payload['vsync'] else 'off'}",
        f"Pacer={'on' if payload['precisionPacer'] else 'off'}",
        f"DirectPresent={'on' if payload['directPresent'] else 'off'}",
        f"GCDefer={'on' if payload['gcDeferInMatch'] else 'off'}",
        f"Mods={'on' if payload['modsActive'] else 'off'}",
    ]
    return {
        "username": "DopamineBH Telemetry",
        "embeds": [
            {
                "title": (
                    f"DopamineBH v{payload['dopamineVersion']} · {os_label} ({payload['arch']})"
                ),
                "color": color,
                "fields": [
                    {
                        "name": "Performance",
                        "value": (
                            f"**{payload['fpsAvg']} FPS** avg · **{payload['fpsOnePercentLow']} FPS** 1% low "
                            f"({cap_str})"
                        ),
                        "inline": False,
                    },
                    {
                        "name": "Frame Times",
                        "value": (
                            f"p50 `{payload['frameMsP50']} ms` · p95 `{payload['frameMsP95']} ms` · "
                            f"p99 `{payload['frameMsP99']} ms` · max `{payload['frameMsMax']} ms`"
                        ),
                        "inline": False,
                    },
                    {
                        "name": "Session",
                        "value": f"{session_min:.1f} min · {payload['totalFrames']:,} frames · {hitches} hitches",
                        "inline": True,
                    },
                    {
                        "name": "Resources",
                        "value": (
                            f"RSS `{payload['rssMbPeak']} MiB` · CPU `{_fmt_pct(float(payload['cpuPercentAvg']))}` · "
                            f"GPU `{_fmt_pct(float(payload['gpuPercentAvg']))}`"
                        ),
                        "inline": True,
                    },
                    {
                        "name": "Hardware",
                        "value": (
                            f"{payload['cpuFamily']} ({payload['cpuCores']}c)\n"
                            f"{payload['gpuVendor']} · {payload['gpuFamily']}"
                        ),
                        "inline": False,
                    },
                    {
                        "name": "Runtime",
                        "value": (
                            f"{os_label} `{payload['osVersion']}` ({payload['packaging']}) · "
                            f"`{payload['renderer']}` · `{payload['audioMode']}` · `{payload['displayMode']}`\n"
                            f"Brawlhalla `{payload['brawlhallaVersion']}` · " + " · ".join(flags)
                        ),
                        "inline": False,
                    },
                ],
                "footer": {
                    "text": f"Anonymous opt-in telemetry · schema v{payload['schemaVersion']}"
                },
            }
        ],
    }


class DiscordNotifier:
    """Bounded async background worker that forwards accepted sessions to a Discord webhook."""

    def __init__(
        self,
        webhook_url: str,
        *,
        timeout: float = 4.0,
        max_queue: int = 100,
        min_interval_sec: float = 0.5,
        allow_http: bool = False,
    ) -> None:
        cleaned = webhook_url.strip()
        valid_scheme = cleaned.startswith("https://") or (allow_http and cleaned.startswith("http://"))
        self.webhook_url = cleaned if valid_scheme else ""
        self.timeout = timeout
        self.min_interval_sec = max(0.0, min_interval_sec)
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=max(1, max_queue))
        self._thread: threading.Thread | None = None
        if self.webhook_url:
            self._thread = threading.Thread(target=self._run, name="discord-notifier", daemon=True)
            self._thread.start()

    @property
    def enabled(self) -> bool:
        return bool(self.webhook_url)

    def enqueue(self, payload: dict[str, Any]) -> bool:
        if not self.webhook_url:
            return False
        try:
            self._queue.put_nowait(dict(payload))
            return True
        except queue.Full:
            return False

    def _post_once(self, body: bytes) -> None:
        req = urllib.request.Request(
            self.webhook_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "DopamineBH-Telemetry-Collector/1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout):
                pass
        except urllib.error.HTTPError as e:
            retry_after = e.headers.get("Retry-After") if e.headers else None
            code = e.code
            e.close()
            if code == 429 and retry_after:
                try:
                    wait = min(5.0, max(0.5, float(retry_after)))
                    time.sleep(wait)
                    with urllib.request.urlopen(req, timeout=self.timeout):
                        pass
                except Exception:
                    pass
        except Exception:
            pass

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                break
            try:
                body = json.dumps(build_discord_webhook_body(item), separators=(",", ":")).encode("utf-8")
                self._post_once(body)
            except Exception:
                pass
            finally:
                self._queue.task_done()
            if self.min_interval_sec > 0.0:
                time.sleep(self.min_interval_sec)

    def close(self, timeout: float = 2.0) -> None:
        if self._thread is None:
            return
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=timeout)


class TelemetryHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: TelemetryStore,
        limiter: EphemeralRateLimiter,
        *,
        trust_proxy_headers: bool = True,
        notifier: DiscordNotifier | None = None,
    ) -> None:
        self.store = store
        self.limiter = limiter
        self.trust_proxy_headers = trust_proxy_headers
        self.notifier = notifier
        super().__init__(server_address, TelemetryHandler)


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"disallowed JSON constant: {token}")


class TelemetryHandler(BaseHTTPRequestHandler):
    server: TelemetryHTTPServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Never log client IP addresses or request metadata.
        del format, args

    def _send_json(self, status: int, body: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _client_rate_key(self) -> str:
        if self.server.trust_proxy_headers:
            cf_ip = self.headers.get("CF-Connecting-IP", "").strip()
            if cf_ip:
                return cf_ip
            xff = self.headers.get("X-Forwarded-For", "").strip()
            if xff:
                return xff.split(",", 1)[0].strip()
        return self.client_address[0]

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/v1/telemetry":
            self._send_json(404, {"error": "not found"})
            return

        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            self._send_json(415, {"error": "Content-Type must be application/json"})
            return

        cl_header = self.headers.get("Content-Length")
        if cl_header is None:
            self._send_json(411, {"error": "Content-Length required"})
            return
        try:
            length = int(cl_header)
        except ValueError:
            self._send_json(400, {"error": "invalid Content-Length"})
            return
        if length <= 0 or length > MAX_PAYLOAD_BYTES:
            self._send_json(413, {"error": f"payload must be 1..{MAX_PAYLOAD_BYTES} bytes"})
            return

        allowed, retry_after = self.server.limiter.allow(self._client_rate_key())
        if not allowed:
            self._send_json(429, {"error": "rate limit exceeded"}, {"Retry-After": str(retry_after)})
            return

        body = self.rfile.read(length)
        if len(body) != length:
            self._send_json(400, {"error": "truncated body"})
            return

        try:
            payload = json.loads(body.decode("utf-8"), parse_constant=_reject_json_constant)
        except Exception:
            self._send_json(400, {"error": "invalid JSON"})
            return

        ok, reason = validate_payload(payload)
        if not ok:
            self._send_json(400, {"error": reason})
            return

        try:
            self.server.store.insert(payload)
        except Exception:
            self._send_json(500, {"error": "storage error"})
            return

        if self.server.notifier is not None:
            self.server.notifier.enqueue(payload)

        self._send_json(202, {"status": "accepted"})


def main() -> int:
    host = os.environ.get("TELEMETRY_HOST", "0.0.0.0")
    port = int(os.environ.get("TELEMETRY_PORT", "8080"))
    db_path = Path(os.environ.get("TELEMETRY_DB", "/data/telemetry.db"))
    rate_limit = int(os.environ.get("TELEMETRY_RATE_LIMIT", "20"))
    rate_window = float(os.environ.get("TELEMETRY_RATE_WINDOW", "3600"))
    trust_proxy = os.environ.get("TRUST_PROXY_HEADERS", "1") != "0"
    discord_webhook = os.environ.get("DISCORD_WEBHOOK_URL", "")

    store = TelemetryStore(db_path)
    limiter = EphemeralRateLimiter(max_requests=rate_limit, window_sec=rate_window)
    notifier = DiscordNotifier(discord_webhook)
    server = TelemetryHTTPServer(
        (host, port),
        store,
        limiter,
        trust_proxy_headers=trust_proxy,
        notifier=notifier,
    )

    def _stop(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    print(
        f"dopamine-telemetry listening on {host}:{port} db={db_path} discord={'on' if notifier.enabled else 'off'}",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()
        notifier.close()
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
