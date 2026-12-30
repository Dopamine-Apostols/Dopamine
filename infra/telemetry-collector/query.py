#!/usr/bin/env python3
"""Read-only summary query helper for the DopamineBH telemetry SQLite database."""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Summarize anonymous DopamineBH telemetry SQLite DB")
    ap.add_argument("db", nargs="?", type=Path, default=Path("/data/telemetry.db"))
    ap.add_argument("--days", type=int, default=30, help="Lookback window in days (0 = all)")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    where = ""
    params: tuple = ()
    if args.days > 0:
        where = "WHERE received_day >= date('now', ?)"
        params = (f"-{args.days} days",)

    total = conn.execute(f"SELECT COUNT(*) FROM sessions {where}", params).fetchone()[0]
    print(f"Total sessions: {total}")
    rows = conn.execute(
        f"""
        SELECT os, renderer, gpu_vendor, dopamine_version,
               COUNT(*) AS n,
               ROUND(AVG(fps_avg), 1) AS avg_fps,
               ROUND(AVG(fps_one_percent_low), 1) AS avg_1p_low,
               ROUND(AVG(frame_ms_p99), 2) AS avg_p99_ms,
               ROUND(AVG(rss_mb_peak), 1) AS avg_rss_mb
        FROM sessions
        {where}
        GROUP BY os, renderer, gpu_vendor, dopamine_version
        ORDER BY n DESC
        """,
        params,
    ).fetchall()
    print(f"{'OS':<8} {'Renderer':<8} {'GPU':<8} {'Version':<10} {'N':>5} {'FPS':>6} {'1%Low':>6} {'p99ms':>7} {'RSSMB':>7}")
    for r in rows:
        print(f"{r[0]:<8} {r[1]:<8} {r[2]:<8} {r[3]:<10} {r[4]:>5} {r[5]:>6} {r[6]:>6} {r[7]:>7} {r[8]:>7}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
