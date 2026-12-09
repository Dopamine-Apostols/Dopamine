"""Statistical helpers and log/CSV parsers for DopamineBH benchmarks."""
from __future__ import annotations

import csv
import math
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def percentile_sorted(sorted_vals: list[float], share: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = min(len(sorted_vals) - 1, max(0, int(math.ceil(len(sorted_vals) * share)) - 1))
    return float(sorted_vals[idx])


def compute_frametime_stats(frametimes_ms: list[float]) -> dict[str, Any]:
    valid = [float(x) for x in frametimes_ms if math.isfinite(x) and x > 0.0]
    n = len(valid)
    if n == 0:
        return {
            "frame_count": 0,
            "duration_s": 0.0,
            "avg_fps": 0.0,
            "one_percent_low_fps": 0.0,
            "point_one_percent_low_fps": 0.0,
            "frametime_avg_ms": 0.0,
            "frametime_min_ms": 0.0,
            "frametime_p50_ms": 0.0,
            "frametime_p95_ms": 0.0,
            "frametime_p99_ms": 0.0,
            "frametime_max_ms": 0.0,
            "hitches_gt_25ms": 0,
        }
    total_ms = sum(valid)
    avg_ms = total_ms / n
    s = sorted(valid)
    k1 = max(1, math.ceil(n * 0.01))
    k01 = max(1, math.ceil(n * 0.001))
    avg_1pct = sum(s[-k1:]) / k1
    avg_01pct = sum(s[-k01:]) / k01
    return {
        "frame_count": n,
        "duration_s": round(total_ms / 1000.0, 3),
        "avg_fps": round(1000.0 / avg_ms, 2),
        "one_percent_low_fps": round(1000.0 / avg_1pct, 2),
        "point_one_percent_low_fps": round(1000.0 / avg_01pct, 2),
        "frametime_avg_ms": round(avg_ms, 4),
        "frametime_min_ms": round(s[0], 4),
        "frametime_p50_ms": round(percentile_sorted(s, 0.50), 4),
        "frametime_p95_ms": round(percentile_sorted(s, 0.95), 4),
        "frametime_p99_ms": round(percentile_sorted(s, 0.99), 4),
        "frametime_max_ms": round(s[-1], 4),
        "hitches_gt_25ms": sum(1 for v in valid if v > 25.0),
    }


def _trim_warmup(frametimes_ms: list[float], warmup_s: float) -> tuple[list[float], int]:
    if warmup_s <= 0.0:
        return list(range(len(frametimes_ms))), 0
    cutoff_ms = warmup_s * 1000.0
    cum = 0.0
    kept_indices: list[int] = []
    for idx, ft in enumerate(frametimes_ms):
        cum += ft
        if cum > cutoff_ms:
            kept_indices.append(idx)
    return kept_indices, len(frametimes_ms) - len(kept_indices)


def parse_mangohud_csv(path: Path, *, warmup_s: float = 0.0) -> dict[str, Any]:
    """Parse MangoHud CSV (including metadata header rows) into frametime & load stats."""
    rows = list(csv.reader(path.read_text(encoding="utf-8", errors="replace").splitlines()))
    metadata: dict[str, str] = {}
    header: list[str] | None = None
    data_start = 0

    for i, row in enumerate(rows):
        norm = [c.strip().lower() for c in row]
        if "os" in norm and "cpu" in norm and "gpu" in norm and i + 1 < len(rows):
            metadata = {k.strip(): v.strip() for k, v in zip(row, rows[i + 1]) if k.strip()}
            continue
        if "frametime" in norm:
            header = norm
            data_start = i + 1
            break

    if header is None:
        raise ValueError(f"No 'frametime' column header found in MangoHud CSV: {path}")

    idx_ft = header.index("frametime")
    optional_cols = {
        col: header.index(col)
        for col in ("cpu_load", "gpu_load", "ram", "ram_used", "vram", "gpu_vram_used", "process_rss")
        if col in header
    }

    raw_ft: list[float] = []
    extra_series: dict[str, list[float]] = {k: [] for k in optional_cols}
    for row in rows[data_start:]:
        if len(row) <= idx_ft:
            continue
        try:
            ft = float(row[idx_ft])
        except ValueError:
            continue
        if not math.isfinite(ft) or ft <= 0.0:
            continue
        raw_ft.append(ft)
        for col, cidx in optional_cols.items():
            try:
                v = float(row[cidx]) if cidx < len(row) else math.nan
            except ValueError:
                v = math.nan
            extra_series[col].append(v)

    kept_idx, trimmed = _trim_warmup(raw_ft, warmup_s)
    kept_ft = [raw_ft[i] for i in kept_idx]
    stats = compute_frametime_stats(kept_ft)
    stats["warmup_trimmed_frames"] = trimmed
    stats["metadata"] = metadata
    for col, vals in extra_series.items():
        clean = [vals[i] for i in kept_idx if math.isfinite(vals[i])]
        if clean:
            stats[f"mangohud_{col}_avg"] = round(sum(clean) / len(clean), 3)
    return stats


def parse_dopamine_bench_csv(path: Path, *, warmup_s: float = 0.0) -> dict[str, Any]:
    """Parse DopaminePerf.flushBenchCsv() output (`elapsed_ms,frametime_ms,game_ms,render_ms`)."""
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or "frametime_ms" not in reader.fieldnames:
            raise ValueError(f"Invalid DopamineBH bench CSV header in {path}")
        fts: list[float] = []
        game_ms: list[float] = []
        render_ms: list[float] = []
        cutoff_ms = max(0.0, warmup_s * 1000.0)
        for row in reader:
            try:
                elapsed = float(row.get("elapsed_ms") or 0.0)
                ft = float(row["frametime_ms"])
                gm = float(row.get("game_ms") or 0.0)
                rm = float(row.get("render_ms") or 0.0)
            except (TypeError, ValueError):
                continue
            if warmup_s > 0.0 and elapsed < cutoff_ms:
                continue
            if math.isfinite(ft) and ft > 0.0:
                fts.append(ft)
                if math.isfinite(gm) and gm >= 0.0:
                    game_ms.append(gm)
                if math.isfinite(rm) and rm >= 0.0:
                    render_ms.append(rm)
    stats = compute_frametime_stats(fts)
    if game_ms:
        sg = sorted(game_ms)
        stats["game_ms_avg"] = round(sum(game_ms) / len(game_ms), 4)
        stats["game_ms_p95"] = round(percentile_sorted(sg, 0.95), 4)
    if render_ms:
        sr = sorted(render_ms)
        stats["render_ms_avg"] = round(sum(render_ms) / len(render_ms), 4)
        stats["render_ms_p95"] = round(percentile_sorted(sr, 0.95), 4)
    return stats


def parse_xctrace_xml(xml_path: Path, *, warmup_s: float = 0.0) -> tuple[dict[str, Any], list[float]]:
    """Parse `xctrace export --xpath` XML (`display-surface-queue` or `ca-client-present-request`) into frametime stats."""
    import xml.etree.ElementTree as ET

    root = ET.parse(xml_path).getroot()
    ts_ns: list[int] = []
    for row in root.iter("row"):
        st = row.find("start-time")
        if st is not None and st.text:
            try:
                ts_ns.append(int(st.text.strip()))
            except ValueError:
                continue
    ts_ns.sort()
    raw_ft: list[float] = []
    for i in range(1, len(ts_ns)):
        dt_ms = (ts_ns[i] - ts_ns[i - 1]) / 1_000_000.0
        if 0.0 < dt_ms < 5000.0:
            raw_ft.append(dt_ms)
    kept_idx, trimmed = _trim_warmup(raw_ft, warmup_s)
    kept_ft = [raw_ft[i] for i in kept_idx]
    st_dict = compute_frametime_stats(kept_ft)
    st_dict["warmup_trimmed_frames"] = trimmed
    return st_dict, kept_ft


def parse_presentmon_csv(path: Path, *, warmup_s: float = 0.0) -> dict[str, Any]:
    """Parse PresentMon CSV (`MsBetweenPresents` or `FrameTime`) for Windows compatibility."""
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Empty PresentMon CSV: {path}")
        lower_map = {name.strip().lower(): name for name in reader.fieldnames}
        col = lower_map.get("msbetweenpresents") or lower_map.get("frametime")
        if col is None:
            raise ValueError(f"No MsBetweenPresents/FrameTime column in {path}")
        raw_ft: list[float] = []
        for row in reader:
            try:
                v = float(row[col])
            except (TypeError, ValueError):
                continue
            if math.isfinite(v) and v > 0.0:
                raw_ft.append(v)
    kept_idx, trimmed = _trim_warmup(raw_ft, warmup_s)
    stats = compute_frametime_stats([raw_ft[i] for i in kept_idx])
    stats["warmup_trimmed_frames"] = trimmed
    return stats


_TRIPLE_RE = r"([0-9]+(?:\.[0-9]+)?)/([0-9]+(?:\.[0-9]+)?)/([0-9]+(?:\.[0-9]+)?)"


def _parse_triple(m: re.Match[str] | None) -> dict[str, float] | None:
    if m is None:
        return None
    return {"p50": float(m.group(1)), "p95": float(m.group(2)), "max": float(m.group(3))}


def parse_input_timing_log(boot_txt: str) -> list[dict[str, Any]]:
    """Parse `InputTiming.hx` summary lines from `boot.txt`."""
    out: list[dict[str, Any]] = []
    for line in boot_txt.splitlines():
        if "input timing (ms, median/95%/longest):" not in line:
            continue
        entry: dict[str, Any] = {
            "vsync": "vsync on" in line,
            "key_presses": 0,
            "pad_changes": 0,
        }
        km = re.search(rf"keys:\s*(\d+)\s*presses,\s*to present\s*{_TRIPLE_RE}", line)
        if km:
            entry["key_presses"] = int(km.group(1))
            entry["key_to_present_ms"] = {
                "p50": float(km.group(2)),
                "p95": float(km.group(3)),
                "max": float(km.group(4)),
            }
        pm = re.search(
            rf'pad "([^"]+)":\s*(\d+)\s*changes,\s*updates every\s*(\S+),\s*to game read\s*(\S+)\s*\((\d+)\),\s*to present\s*(\S+)',
            line,
        )
        if pm:
            entry["pad_name"] = pm.group(1)
            entry["pad_changes"] = int(pm.group(2))
            entry["pad_updates_ms"] = _parse_triple(re.fullmatch(_TRIPLE_RE, pm.group(3).rstrip(";,")))
            entry["pad_to_read_ms"] = _parse_triple(re.fullmatch(_TRIPLE_RE, pm.group(4).rstrip(";,")))
            entry["pad_read_count"] = int(pm.group(5))
            entry["pad_to_present_ms"] = _parse_triple(re.fullmatch(_TRIPLE_RE, pm.group(6).rstrip(";,")))
        fm = re.search(rf"frames every\s*{_TRIPLE_RE},\s*present\s*{_TRIPLE_RE}", line)
        if fm:
            entry["frames_ms"] = {
                "p50": float(fm.group(1)),
                "p95": float(fm.group(2)),
                "max": float(fm.group(3)),
            }
            entry["present_ms"] = {
                "p50": float(fm.group(4)),
                "p95": float(fm.group(5)),
                "max": float(fm.group(6)),
            }
        out.append(entry)
    return out


def parse_p2p_log(boot_txt: str) -> dict[str, Any]:
    """Parse P2PSession stop summary, DopaminePerf summary, and bench markers from `boot.txt`."""
    res: dict[str, Any] = {}
    p2p_m = re.findall(
        r"p2p: session stopped \(rollbacks=(\d+), deepest=(\d+), waits=(\d+), desyncs=(\d+), ping=(\d+)ms, delay=(\d+)f\)",
        boot_txt,
    )
    if p2p_m:
        rb, dp, wt, ds, pg, dl = (int(x) for x in p2p_m[-1])
        res["p2p"] = {
            "rollbacks": rb,
            "deepest_rollback": dp,
            "waits": wt,
            "desyncs": ds,
            "ping_ms": pg,
            "input_delay_frames": dl,
        }
    perf_m = re.findall(
        r"dopamine perf:\s*([0-9.]+)\s*FPS\s*\|\s*avg\s*([0-9.]+)\s*ms\s*\|\s*p95\s*([0-9.]+)\s*ms\s*\|\s*p99\s*([0-9.]+)\s*ms\s*\|\s*max\s*([0-9.]+)\s*ms\s*\|\s*hitches\(>25ms\)=(\d+)",
        boot_txt,
    )
    if perf_m:
        fps, avg_ms, p95_ms, p99_ms, max_ms, hitches = perf_m[-1]
        res["dopamine_perf"] = {
            "fps": float(fps),
            "avg_ms": float(avg_ms),
            "p95_ms": float(p95_ms),
            "p99_ms": float(p99_ms),
            "max_ms": float(max_ms),
            "hitches_gt_25ms": int(hitches),
        }
    menu_m = re.search(r"boot:\s*main menu reached at frame \d+,\s*(\d+)\s*ms", boot_txt)
    if menu_m:
        res["boot_to_menu_ms"] = int(menu_m.group(1))
    return res


def detect_input_latencies(
    frame_ts_us: list[float],
    frame_diffs: list[float],
    press_ts_us: list[float],
    *,
    min_ms: float = 1.0,
    max_ms: float = 250.0,
    baseline_window_ms: float = 150.0,
    sigma_mult: float = 6.0,
    min_abs_diff: float = 3.0,
) -> dict[str, Any]:
    """Detect first visual-change frame per press timestamp using pre-press baseline noise floor."""
    if len(frame_ts_us) != len(frame_diffs):
        raise ValueError("frame_ts_us and frame_diffs must have equal length")

    n_frames = len(frame_ts_us)
    trials: list[dict[str, Any]] = []
    valid_latencies: list[float] = []

    for idx, t_press in enumerate(press_ts_us, start=1):
        base_start = t_press - baseline_window_ms * 1000.0
        base = [frame_diffs[j] for j in range(n_frames) if base_start <= frame_ts_us[j] <= t_press]
        if base:
            b_mean = sum(base) / len(base)
            b_var = sum((x - b_mean) ** 2 for x in base) / len(base)
            b_std = math.sqrt(b_var)
            b_max = max(base)
            noise_floor = max(b_max * 1.35, b_mean + sigma_mult * b_std)
        else:
            noise_floor = 0.0
        threshold = max(min_abs_diff, noise_floor)

        win_start = t_press + min_ms * 1000.0
        win_end = t_press + max_ms * 1000.0
        found_idx: int | None = None
        for k in range(n_frames):
            ts = frame_ts_us[k]
            if ts < win_start:
                continue
            if ts > win_end:
                break
            d = frame_diffs[k]
            if d >= threshold:
                next_ok = (k + 1 < n_frames) and (frame_diffs[k + 1] >= threshold)
                if d >= 1.5 * threshold or next_ok:
                    found_idx = k
                    break

        if found_idx is None:
            trials.append({
                "trial": idx,
                "press_ts_us": round(t_press, 1),
                "response_ts_us": None,
                "latency_ms": None,
                "threshold": round(threshold, 3),
                "peak_diff": None,
                "status": "no_response",
            })
        else:
            lat_ms = (frame_ts_us[found_idx] - t_press) / 1000.0
            valid_latencies.append(lat_ms)
            trials.append({
                "trial": idx,
                "press_ts_us": round(t_press, 1),
                "response_ts_us": round(frame_ts_us[found_idx], 1),
                "latency_ms": round(lat_ms, 3),
                "threshold": round(threshold, 3),
                "peak_diff": round(frame_diffs[found_idx], 3),
                "status": "ok",
            })

    summary: dict[str, Any] = {
        "total_trials": len(press_ts_us),
        "valid_trials": len(valid_latencies),
        "dropped_trials": len(press_ts_us) - len(valid_latencies),
        "trials": trials,
    }
    if valid_latencies:
        s = sorted(valid_latencies)
        summary.update({
            "mean_ms": round(sum(s) / len(s), 3),
            "median_ms": round(statistics.median(s), 3),
            "p95_ms": round(percentile_sorted(s, 0.95), 3),
            "p99_ms": round(percentile_sorted(s, 0.99), 3),
            "min_ms": round(s[0], 3),
            "max_ms": round(s[-1], 3),
            "stddev_ms": round(statistics.pstdev(s), 3),
        })
    else:
        summary.update({
            "mean_ms": None,
            "median_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "min_ms": None,
            "max_ms": None,
            "stddev_ms": None,
        })
    return summary


def build_run_record(
    *,
    run_id: str,
    client: str,
    client_label: str,
    scene: str,
    run_index: int,
    launch_flags: list[str],
    host: dict[str, Any],
    config: dict[str, Any],
    metrics: dict[str, Any],
    raw_files: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "client": client,
        "client_label": client_label,
        "launch_flags": list(launch_flags),
        "scene": scene,
        "run_index": run_index,
        "host": host,
        "config": config,
        "metrics": metrics,
        "raw_files": raw_files or {},
    }


def _avg_num(records: list[dict[str, Any]], *path: str) -> float | None:
    vals: list[float] = []
    for rec in records:
        cur: Any = rec
        for key in path:
            if not isinstance(cur, dict) or key not in cur:
                cur = None
                break
            cur = cur[key]
        if isinstance(cur, (int, float)) and math.isfinite(cur):
            vals.append(float(cur))
    if not vals:
        return None
    return sum(vals) / len(vals)


def _fmt(v: float | None, digits: int = 1, suffix: str = "") -> str:
    if v is None:
        return "--"
    return f"{v:.{digits}f}{suffix}"


def summarize_runs(records: list[dict[str, Any]]) -> str:
    """Format canonical benchmark run records into Markdown comparison tables."""
    if not records:
        return "_No benchmark runs found._\n"

    sections: list[str] = []

    fps_scenes = [s for s in ("menu", "replay") if any(r.get("scene") == s for r in records)]
    for scene in fps_scenes:
        title = "Main Menu Idle" if scene == "menu" else "1v1 Replay Playback"
        sections.append(f"### {title}\n")
        sections.append(
            "| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) "
            "| Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |"
        )
        sections.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
        by_client: dict[str, list[dict[str, Any]]] = {}
        for r in records:
            if r.get("scene") == scene:
                by_client.setdefault(str(r.get("client_label") or r.get("client")), []).append(r)
        for label, grp in by_client.items():
            # Prefer external MangoHud/PresentMon/xctrace stats when recorded, fall back to built-in frametime metrics.
            has_mh = any(isinstance(r.get("metrics", {}).get("mangohud"), dict) for r in grp)
            has_pm = any(isinstance(r.get("metrics", {}).get("presentmon"), dict) for r in grp)
            has_xc = any(isinstance(r.get("metrics", {}).get("xctrace"), dict) for r in grp)
            if has_mh:
                src = ("metrics", "mangohud")
            elif has_pm:
                src = ("metrics", "presentmon")
            elif has_xc:
                src = ("metrics", "xctrace")
            else:
                src = ("metrics", "internal")
            avg_fps = _avg_num(grp, *src, "avg_fps")
            low1 = _avg_num(grp, *src, "one_percent_low_fps")
            low01 = _avg_num(grp, *src, "point_one_percent_low_fps")
            ft_avg = _avg_num(grp, *src, "frametime_avg_ms")
            ft_p95 = _avg_num(grp, *src, "frametime_p95_ms")
            ft_p99 = _avg_num(grp, *src, "frametime_p99_ms")
            startup = _avg_num(grp, "metrics", "startup_to_main_menu_ms")
            load_ms = _avg_num(grp, "metrics", "match_load_ms")
            rss = _avg_num(grp, "metrics", "proc_rss_avg_mb")
            cpu = _avg_num(grp, "metrics", "proc_cpu_avg_pct")
            ft_str = f"{_fmt(ft_avg, 2)} / {_fmt(ft_p95, 2)} / {_fmt(ft_p99, 2)}" if ft_avg is not None else "--"
            sections.append(
                f"| {label} | {len(grp)} | {_fmt(avg_fps, 1)} | {_fmt(low1, 1)} | {_fmt(low01, 1)} | {ft_str} "
                f"| {_fmt(startup, 0)} | {_fmt(load_ms, 0)} | {_fmt(rss, 1)} | {_fmt(cpu, 1)} |"
            )
        sections.append("")

    lat_scenes = [s for s in ("input_keyboard", "input_controller") if any(r.get("scene") == s for r in records)]
    if lat_scenes:
        has_win = any((r.get("host") or {}).get("os") == "Windows" for r in records if r.get("scene") in lat_scenes)
        has_mac = any((r.get("host") or {}).get("os") == "Darwin" for r in records if r.get("scene") in lat_scenes)
        if has_win:
            lat_heading = "### End-to-End Input Latency (OS Injection to Frame Capture)\n"
        elif has_mac:
            lat_heading = "### End-to-End Input Latency (OS Injection to Screen Capture)\n"
        else:
            lat_heading = "### End-to-End Input Latency (OS Injection to KMS Frame Capture)\n"
        sections.append(lat_heading)
        sections.append(
            "| Input Type | Client | Trials (Valid/Total) | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) | Stddev (ms) | Internal `InputTiming` p50/p95 (ms) |"
        )
        sections.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
        kind_map = {
            "keyboard": "Keyboard (uinput)",
            "gamepad": "Controller (uinput virtual Xbox 360)",
            "uhid": "Controller (uhid virtual HID)",
            "evdev": "Wired USB Controller (evdev)",
            "sendinput": "Keyboard (SendInput)",
            "vgamepad": "Controller (ViGEmBus virtual Xbox 360)",
            "xinput": "Wired USB Controller (XInput)",
            "cgevent": "Keyboard (CGEvent)",
            "virtual_hid": "Controller (virtual HID)",
            "iohid": "Wired USB Controller (IOHID)",
        }
        for scene in lat_scenes:
            for r in records:
                if r.get("scene") != scene:
                    continue
                m = r.get("metrics", {})
                dev = str(m.get("device_type") or "")
                host_os = (r.get("host") or {}).get("os")
                if host_os == "Windows" and dev == "keyboard":
                    kind = kind_map["sendinput"]
                elif host_os == "Windows" and dev == "gamepad":
                    kind = kind_map["vgamepad"]
                elif host_os == "Darwin" and dev == "keyboard":
                    kind = kind_map["cgevent"]
                elif host_os == "Darwin" and dev == "gamepad":
                    kind = kind_map["virtual_hid"]
                elif host_os == "Darwin" and dev in ("iohid", "evdev"):
                    kind = kind_map["iohid"]
                else:
                    kind = kind_map.get(dev, "Keyboard" if scene == "input_keyboard" else "Controller")
                label = str(r.get("client_label") or r.get("client"))
                vt = f"{m.get('valid_trials', 0)}/{m.get('total_trials', 0)}"
                it_str = "--"
                it_list = m.get("internal_input_timing") or []
                if it_list:
                    key = "key_to_present_ms" if scene == "input_keyboard" else "pad_to_present_ms"
                    tp = it_list[-1].get(key)
                    if tp:
                        it_str = f"{tp['p50']:.1f} / {tp['p95']:.1f}"
                sections.append(
                    f"| {kind} | {label} | {vt} | {_fmt(m.get('median_ms'), 2)} | {_fmt(m.get('mean_ms'), 2)} "
                    f"| {_fmt(m.get('p95_ms'), 2)} | {_fmt(m.get('max_ms'), 2)} | {_fmt(m.get('stddev_ms'), 2)} | {it_str} |"
                )
        sections.append("")

    net_recs = [r for r in records if r.get("scene") == "net_loopback"]
    if net_recs:
        sections.append("### P2P Rollback Network Under Injected Impairment\n")
        sections.append(
            "| Profile | Backend | Netem Rule | Host/Guest Ping (ms) | Delay (f) | Guest Rollbacks / Deepest / Waits | Desyncs | Avg FPS | 1% Low FPS | Captured Pkts (Loss %) | Jitter (ms) |"
        )
        sections.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
        for r in net_recs:
            m = r.get("metrics", {})
            hp = m.get("host_p2p", {})
            gp = m.get("guest_p2p", {})
            perf = m.get("host_perf", {})
            hft = m.get("host_frametime_stats", {})
            cap = m.get("capture", {})
            ping_str = f"{hp.get('ping_ms', '--')} / {gp.get('ping_ms', '--')}"
            delay_str = f"{hp.get('input_delay_frames', '--')} / {gp.get('input_delay_frames', '--')}"
            rb_src = gp if gp else hp
            rb_str = f"{rb_src.get('rollbacks', '--')} / {rb_src.get('deepest_rollback', '--')} / {rb_src.get('waits', '--')}"
            desyncs = max(int(hp.get("desyncs", 0)), int(gp.get("desyncs", 0))) if (hp or gp) else "--"
            pkts = cap.get("packets")
            pkt_str = f"{pkts} ({_fmt(cap.get('observed_loss_pct'), 2)}%)" if pkts is not None else "--"
            avg_fps = hft.get("avg_fps") if isinstance(hft, dict) and hft.get("avg_fps") is not None else perf.get("fps")
            sections.append(
                f"| {m.get('profile', r.get('run_id'))} | {m.get('impairment_backend', '--')} | `{m.get('netem_args') or 'none'}` "
                f"| {ping_str} | {delay_str} | {rb_str} | {desyncs} "
                f"| {_fmt(avg_fps, 1)} | {_fmt(m.get('host_one_percent_low_fps'), 1)} "
                f"| {pkt_str} | {_fmt(cap.get('inter_packet_jitter_ms'), 2)} |"
            )
        sections.append("")

    return "\n".join(sections)
