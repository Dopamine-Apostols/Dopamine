# Anonymous Performance Telemetry

DopamineBH includes an **opt-in, zero-PII** post-session performance telemetry pipeline to measure real-world frame pacing, memory usage, and renderer behavior across Linux, macOS, and Windows hardware.

## Privacy Guarantees

- **User-controlled:** In raw configs (`build/dopamine-config.json` / git checkouts), `telemetryOptIn` defaults to `false`. The guided OS setup installers pre-check the anonymous telemetry option by default; you can uncheck it during setup, pass `--no-telemetry` for `--silent` installs, or turn it off anytime in Studio (**Settings** or **Telemetry** tab).
- **Zero PII & zero tracking IDs:** There is no user ID, device ID, session UUID, or cookie. Two sessions from the same machine cannot be linked to a person or account.
- **Explicitly excluded data:**
  - Steam IDs, Steam usernames, friend lists, or tickets
  - OS usernames, hostnames, MAC addresses, or serial numbers
  - IP addresses (never written to disk or logs by the collector)
  - File paths, installation directories, or Steam library paths
  - Mod names, mod counts, or `extraArgs`
  - Match IDs, replay files, inputs, chat, or screenshots
  - Sub-day timestamps (the collector stores only the coarse UTC calendar day `YYYY-MM-DD`)
- **Strict schema enforcement:** Both the client ([pipeline/telemetry.py](../pipeline/telemetry.py)) and the collector ([infra/telemetry-collector/collector.py](../infra/telemetry-collector/collector.py)) enforce an identical 32-field allowlist, strict type/range bounds, ASCII-safe string sanitization (blocking `/`, `\`, `:`, `@`, and control characters), and a 2,048-byte maximum body size. Any payload with unknown or malformed fields is rejected.

## When Data Is Sent (and When It Is Skipped)

A single HTTPS `POST` is attempted **only after the game exits** when **all** of the following hold:

1. `telemetryOptIn` is strictly `true` in `build/dopamine-config.json`.
2. The session did not run in `--offline` / `onlineMode: "offline"`.
3. The session was not a benchmark (`dopamine.py bench`) or a timed smoke run (`--seconds`).
4. `storage/dopamine-telemetry.json` was freshly written during this run (stale files from previous runs are ignored).
5. The session lasted at least **30 seconds** and rendered at least **300 frames**.
6. A valid `https://` collector URL is configured (default: `https://dopamine-telemetry.oscar-labbe.fr/v1/telemetry`).

### Non-Blocking, Best-Effort Delivery

- The sender spawns as a detached background process with closed stdio and a 3-second HTTP timeout, then deletes its temporary payload file.
- Gameplay and shutdown are never delayed.
- Network, TLS, rate-limit, or server errors fail silently with zero user-facing errors and no retry queue.

### Disabling or Overriding

- Toggle **Anonymous Performance Telemetry** in DopamineBH Studio (**Settings** or **Telemetry** tab), choose it in the setup wizard (or pass `--telemetry-opt-in` / `--no-telemetry` to `--silent` installers), or edit `"telemetryOptIn"` in `build/dopamine-config.json` (default: `false`).
- Override or disable via environment variable:
  - `DOPAMINE_TELEMETRY_URL=off` disables submission even if `telemetryOptIn` is `true`.
  - `DOPAMINE_TELEMETRY_URL=https://your-collector.example/v1/telemetry` points to your own collector instance. Non-HTTPS URLs are refused.

## Exact Payload Schema (`schemaVersion: 1`)

Every submitted JSON document contains **exactly** these 32 scalar fields and nothing else:

| Field | Type | Bounds / Allowed Values | Source / Description |
|---|---|---|---|
| `schemaVersion` | `int` | `1` | Schema version |
| `dopamineVersion` | `string` | `<= 32` chars (`[0-9A-Za-z._+-]`) | DopamineBH release version (e.g. `0.9.9`) |
| `brawlhallaVersion` | `string` | `<= 32` chars (`[0-9A-Za-z._+-]`) | Local Brawlhalla patch version (e.g. `11.02.96325`) |
| `os` | `enum` | `linux`, `macos`, `windows` | Operating system family |
| `osVersion` | `string` | `<= 32` chars | Coarse OS release (e.g. `arch`, `ubuntu-24.04`, `15.2`, `11-24H2`) |
| `arch` | `enum` | `x86_64`, `arm64` | CPU architecture |
| `packaging` | `enum` | `native`, `flatpak` | Distribution package type |
| `cpuFamily` | `string` | `<= 64` chars | Normalized CPU model family (clock/core suffixes stripped) |
| `cpuCores` | `int` | `1..512` | Logical CPU core count |
| `gpuVendor` | `enum` | `AMD`, `NVIDIA`, `Intel`, `Apple`, `Other`, `Unknown` | Active rendering GPU vendor |
| `gpuFamily` | `string` | `<= 64` chars | Normalized GPU model family (or DRM driver + PCI ID in Flatpak) |
| `renderer` | `enum` | `metal`, `opengl`, `dx11`, `dx12`, `vulkan` | Active graphics backend |
| `audioMode` | `enum` | `native`, `async-helper`, `muted` | Configured audio backend mode |
| `displayMode` | `enum` | `game`, `borderless`, `fullscreen`, `windowed` | Window presentation mode |
| `fpsCap` | `int` | `0..1000` | Configured frame rate cap (`0` = uncapped) |
| `vsync` | `bool` | `true` / `false` | VSync toggle |
| `precisionPacer` | `bool` | `true` / `false` | High-precision frame pacer toggle |
| `directPresent` | `bool` | `true` / `false` | Direct-present fast path toggle |
| `gcDeferInMatch` | `bool` | `true` / `false` | Mid-match GC deferral toggle |
| `modsActive` | `bool` | `true` / `false` | Whether any mod is enabled (no names or paths) |
| `sessionSec` | `float` | `30.0..86400.0` | Total session uptime in seconds |
| `totalFrames` | `int` | `300..100000000` | Total frames measured in session |
| `fpsAvg` | `float` | `0.0..2000.0` | Session-wide mean FPS |
| `fpsOnePercentLow` | `float` | `0.0..2000.0` | Session-wide 1% low FPS (from fixed-bucket histogram) |
| `frameMsP50` | `float` | `0.0..5000.0` | Session-wide median frame time (ms) |
| `frameMsP95` | `float` | `0.0..5000.0` | Session-wide 95th-percentile frame time (ms) |
| `frameMsP99` | `float` | `0.0..5000.0` | Session-wide 99th-percentile frame time (ms) |
| `frameMsMax` | `float` | `0.0..5000.0` | Session-wide maximum frame time (ms) |
| `hitches` | `int` | `0..10000000` | Count of frames exceeding 25 ms |
| `rssMbPeak` | `float` | `0.0..131072.0` | Peak process resident memory (MiB) |
| `cpuPercentAvg` | `float` | `-1.0..10000.0` | Mean process CPU% (`-1.0` if unavailable) |
| `gpuPercentAvg` | `float` | `-1.0..100.0` | Mean GPU% (`-1.0` if unavailable) |

### Session-Wide Measurement

`DopaminePerf.hx` maintains a static, zero-allocation 315-bucket piecewise-linear frame-time histogram (0.1 ms resolution up to 20 ms, 0.5 ms up to 50 ms, 10 ms up to 500 ms, 500 ms up to 5,000 ms) alongside running peak RSS and mean CPU/GPU accumulators. Session recording stays paused during startup until 2 seconds after the Main Menu first becomes active (15-second fallback) and pauses during match loading screens so launch/load stalls never distort 1% lows or hitch counts. Older client binaries without the `session` sub-object fall back gracefully to the top-level rolling fields.

## Self-Hosted Collector (`infra/telemetry-collector/`)

The reference collector is a single zero-dependency Python 3.12 container backed by SQLite (WAL mode):

- **Endpoints:** `POST /v1/telemetry` (`202 Accepted` on store) and `GET /healthz` (`200 OK`).
- **Rate limiting:** In-memory sliding window (default 20 requests/hour) keyed by an ephemeral `HMAC-SHA256` with a random 256-bit key rotated every 24 hours in RAM. Raw IPs are never persisted or logged.
- **Deployment:** Deploy `infra/telemetry-collector/compose.yaml` in Docker Swarm / Portainer (multi-arch `linux/amd64` + `linux/arm64` image published to `ghcr.io/dopamine-apostols/dopamine-telemetry:latest`), and route `dopamine-telemetry.oscar-labbe.fr` via Traefik (`traefik-dynamic.example.yml`) or Cloudflare Tunnel with IP access logging disabled on the telemetry vhost.
- **Querying:** Run `python3 /app/query.py /data/telemetry.db` inside the container to view aggregated metrics grouped by OS, renderer, GPU vendor, and version.
- **Optional Discord feed:** Set `DISCORD_WEBHOOK_URL` as a server-side container environment variable (never in client code or git) to forward each accepted anonymous session summary as a Discord embed asynchronously without blocking ingestion.
