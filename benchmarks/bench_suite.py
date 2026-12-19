#!/usr/bin/env python3
"""DopamineBH Linux & cross-platform benchmark orchestrator."""
from __future__ import annotations

import argparse
import csv
import heapq
import json
import math
import os
import platform
import random
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dopamine
from benchmarks import stats
from pipeline import paths, platforms

DEFAULT_OFFICIAL_FLAGS = ["-setfps", "240", "-triplebuffer", "-noeac"]

NETEM_PROFILES: dict[str, list[str]] = {
    "baseline": [],
    "wan_30ms": ["delay", "30ms", "3ms", "distribution", "normal"],
    "loss_2pct": ["delay", "30ms", "3ms", "loss", "2%"],
    "loss_5pct": ["delay", "30ms", "5ms", "loss", "5%", "25%"],
}

PROXY_PROFILE_PARAMS: dict[str, tuple[float, float, float, float]] = {
    "baseline": (0.0, 0.0, 0.0, 0.0),
    "wan_30ms": (30.0, 3.0, 0.0, 0.0),
    "loss_2pct": (30.0, 3.0, 2.0, 0.0),
    "loss_5pct": (30.0, 5.0, 5.0, 25.0),
}


def _win32_is_default_desktop() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        tdesk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
        name = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_ulong()
        if u32.GetUserObjectInformationW(tdesk, 2, name, 512, ctypes.byref(needed)):
            return name.value.lower() == "default"
    except Exception:
        pass
    return True


def _win32_startupinfo() -> Any:
    if sys.platform != "win32" or _win32_is_default_desktop():
        return None
    si = subprocess.STARTUPINFO()
    si.lpDesktop = r"WinSta0\Default"
    return si


def _win32_attach_input_desktop() -> None:
    if sys.platform != "win32" or _win32_is_default_desktop():
        return
    import ctypes

    u32 = ctypes.windll.user32
    hdesk = u32.OpenInputDesktop(0, False, 0x01FF)
    if hdesk:
        u32.SetThreadDesktop(hdesk)


def collect_host_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": platform.system(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
        "compositor": os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "",
        "session_type": os.environ.get("XDG_SESSION_TYPE") or "",
    }
    if sys.platform == "win32":
        import ctypes
        import struct
        import winreg

        info["compositor"] = "DWM"
        info["session_type"] = "win32"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
                prod = str(winreg.QueryValueEx(k, "ProductName")[0])
                build_str = str(winreg.QueryValueEx(k, "CurrentBuild")[0])
                disp_ver = ""
                try:
                    disp_ver = str(winreg.QueryValueEx(k, "DisplayVersion")[0])
                except OSError:
                    pass
                build_num = int(build_str) if build_str.isdigit() else 0
                if build_num >= 22000 and "Windows 10" in prod:
                    prod = prod.replace("Windows 10", "Windows 11")
                info["os_pretty"] = f"{prod} {disp_ver} (Build {build_str})".strip()
        except OSError:
            info["os_pretty"] = f"Windows {platform.release()}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                info["cpu_model"] = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
        try:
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
                info["gpu"] = dd.DeviceString.strip()
                dm_buf = ctypes.create_string_buffer(220)
                struct.pack_into("H", dm_buf, 68, 220)
                if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, dm_buf):
                    w, h, _flags, hz = struct.unpack_from("IIII", dm_buf, 172)
                    scale = 1.0
                    try:
                        dpi = ctypes.windll.user32.GetDpiForSystem()
                        if dpi > 0:
                            scale = round(dpi / 96.0, 2)
                    except Exception:
                        pass
                    info["monitor"] = {
                        "name": dd.DeviceName.strip(),
                        "width": int(w),
                        "height": int(h),
                        "refresh_hz": round(float(hz), 2),
                        "scale": scale,
                    }
        except Exception:
            pass
        return info

    if sys.platform == "darwin":
        import ctypes

        info["compositor"] = "Quartz"
        info["session_type"] = "aqua"
        try:
            ver = subprocess.check_output(["sw_vers", "-productVersion"], text=True, stderr=subprocess.DEVNULL).strip()
            bld = subprocess.check_output(["sw_vers", "-buildVersion"], text=True, stderr=subprocess.DEVNULL).strip()
            info["os_pretty"] = f"macOS {ver} ({bld})"
        except Exception:
            info["os_pretty"] = f"macOS {platform.release()}"
        try:
            cpu = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, stderr=subprocess.DEVNULL).strip()
            if cpu:
                info["cpu_model"] = cpu
                info["gpu"] = cpu
        except Exception:
            pass
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cg.CGMainDisplayID.restype = ctypes.c_uint32
            cg.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
            cg.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
            cg.CGDisplayModeGetPixelWidth.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeGetPixelWidth.restype = ctypes.c_size_t
            cg.CGDisplayModeGetPixelHeight.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeGetPixelHeight.restype = ctypes.c_size_t
            cg.CGDisplayModeGetRefreshRate.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeGetRefreshRate.restype = ctypes.c_double
            cg.CGDisplayPixelsWide.argtypes = [ctypes.c_uint32]
            cg.CGDisplayPixelsWide.restype = ctypes.c_size_t
            did = cg.CGMainDisplayID()
            mode = cg.CGDisplayCopyDisplayMode(did)
            if mode:
                pw = int(cg.CGDisplayModeGetPixelWidth(mode))
                ph = int(cg.CGDisplayModeGetPixelHeight(mode))
                hz = float(cg.CGDisplayModeGetRefreshRate(mode))
                lw = int(cg.CGDisplayPixelsWide(did))
                scale = round(pw / lw, 2) if lw > 0 else 1.0
                info["monitor"] = {
                    "name": f"CGDisplay-{did}",
                    "width": pw,
                    "height": ph,
                    "refresh_hz": round(hz, 2),
                    "scale": scale,
                }
        except Exception:
            pass
        return info

    os_rel = Path("/etc/os-release")
    if os_rel.is_file():
        for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                info["os_pretty"] = line.split("=", 1)[1].strip().strip('"')
                break
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                info["cpu_model"] = line.split(":", 1)[1].strip()
                break
    if shutil.which("lspci"):
        try:
            out = subprocess.check_output(["lspci"], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if any(k in line for k in ("VGA compatible controller", "3D controller", "Display controller")):
                    info["gpu"] = line.split(":", 2)[-1].strip()
                    break
        except Exception:
            pass
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            mons = json.loads(subprocess.check_output(["hyprctl", "monitors", "-j"], text=True, stderr=subprocess.DEVNULL))
            focused = next((m for m in mons if m.get("focused")), mons[0] if mons else None)
            if focused:
                info["monitor"] = {
                    "name": focused.get("name"),
                    "width": focused.get("width"),
                    "height": focused.get("height"),
                    "refresh_hz": round(float(focused.get("refreshRate", 0)), 2),
                    "scale": focused.get("scale"),
                }
        except Exception:
            pass
    return info


class ProcessTreeSampler:
    """Sample process-tree RSS (MiB) and normalized CPU% from Linux /proc or Windows APIs."""

    def __init__(
        self,
        root_pid: int | None = None,
        *,
        match_names: tuple[str, ...] = (),
        interval_s: float = 0.5,
    ) -> None:
        self.root_pid = root_pid
        self.match_names = tuple(m.lower() for m in match_names)
        self.interval_s = interval_s
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._clk_tck = float(os.sysconf("SC_CLK_TCK")) if hasattr(os, "sysconf") else 100.0
        self._cpu_count = float(os.cpu_count() or 1)
        self._prev_ticks: dict[int, int] = {}
        self._prev_cpu_s: dict[int, float] = {}
        self._prev_wall: float | None = None
        self.rss_samples_mb: list[float] = []
        self.cpu_samples_pct: list[float] = []

    def start(self) -> None:
        if sys.platform not in ("win32", "darwin") and not Path("/proc").is_dir():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _collect_pids(self) -> set[int]:
        children: dict[int, list[int]] = {}
        matched: set[int] = set()
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid == os.getpid():
                continue
            try:
                stat_txt = (entry / "stat").read_text(encoding="utf-8", errors="replace")
                rparen = stat_txt.rfind(")")
                if rparen < 0:
                    continue
                comm = stat_txt[stat_txt.find("(") + 1:rparen].lower()
                fields = stat_txt[rparen + 2:].split()
                ppid = int(fields[1])
                children.setdefault(ppid, []).append(pid)
                if self.match_names:
                    cmd = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").lower()
                    if any(m in comm or m in cmd for m in self.match_names):
                        matched.add(pid)
            except OSError:
                continue

        pids: set[int] = set(matched)
        if self.root_pid is not None and Path(f"/proc/{self.root_pid}").exists():
            stack = [self.root_pid]
            while stack:
                cur = stack.pop()
                if cur in pids:
                    continue
                pids.add(cur)
                stack.extend(children.get(cur, ()))
        return pids

    def _sample_once(self) -> None:
        pids = self._collect_pids()
        if not pids:
            return
        now = time.monotonic()
        total_rss_kb = 0
        cur_ticks: dict[int, int] = {}
        for pid in pids:
            try:
                status_txt = Path(f"/proc/{pid}/status").read_text(encoding="utf-8", errors="replace")
                for line in status_txt.splitlines():
                    if line.startswith("VmRSS:"):
                        total_rss_kb += int(line.split()[1])
                        break
                stat_txt = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
                fields = stat_txt[stat_txt.rfind(")") + 2:].split()
                cur_ticks[pid] = int(fields[11]) + int(fields[12])
            except (OSError, ValueError, IndexError):
                continue

        if total_rss_kb > 0:
            self.rss_samples_mb.append(total_rss_kb / 1024.0)
        if self._prev_wall is not None:
            dt = now - self._prev_wall
            if dt > 0.05:
                d_ticks = 0
                for pid, ticks in cur_ticks.items():
                    prev = self._prev_ticks.get(pid)
                    if prev is not None and ticks >= prev:
                        d_ticks += ticks - prev
                pct = 100.0 * (d_ticks / self._clk_tck) / (dt * self._cpu_count)
                self.cpu_samples_pct.append(min(100.0, max(0.0, pct)))
        self._prev_ticks = cur_ticks
        self._prev_wall = now

    def _sample_once_win32(self) -> None:
        now = time.monotonic()
        total_rss_bytes = 0
        cur_cpu_s: dict[int, float] = {}
        own_pid = os.getpid()

        try:
            import psutil  # type: ignore

            pids: dict[int, psutil.Process] = {}
            if self.root_pid is not None:
                try:
                    root = psutil.Process(self.root_pid)
                    if root.is_running() and root.pid != own_pid:
                        pids[root.pid] = root
                        for ch in root.children(recursive=True):
                            if ch.pid != own_pid:
                                pids[ch.pid] = ch
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            if self.match_names:
                for p in psutil.process_iter(["pid", "name"]):
                    try:
                        pid = p.info["pid"]
                        if pid == own_pid or pid in pids:
                            continue
                        pname = (p.info.get("name") or "").lower()
                        if any(m in pname for m in self.match_names):
                            pids[pid] = p
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue
            if not pids:
                return
            for pid, p in pids.items():
                try:
                    with p.oneshot():
                        total_rss_bytes += int(p.memory_info().rss)
                        ct = p.cpu_times()
                        cur_cpu_s[pid] = float(ct.user + ct.system)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
        except ImportError:
            import ctypes
            from ctypes import wintypes

            class _PROCESSENTRY32W(ctypes.Structure):
                _fields_ = [
                    ("dwSize", wintypes.DWORD),
                    ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260),
                ]

            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            k32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
            if snap == wintypes.HANDLE(-1).value:
                return
            children: dict[int, list[int]] = {}
            matched: set[int] = set()
            all_pids: set[int] = set()
            try:
                pe = _PROCESSENTRY32W()
                pe.dwSize = ctypes.sizeof(pe)
                if k32.Process32FirstW(snap, ctypes.byref(pe)):
                    while True:
                        pid = int(pe.th32ProcessID)
                        ppid = int(pe.th32ParentProcessID)
                        if pid != own_pid:
                            all_pids.add(pid)
                            children.setdefault(ppid, []).append(pid)
                            if self.match_names and any(m in pe.szExeFile.lower() for m in self.match_names):
                                matched.add(pid)
                        if not k32.Process32NextW(snap, ctypes.byref(pe)):
                            break
            finally:
                k32.CloseHandle(snap)

            target_pids: set[int] = set(matched)
            if self.root_pid is not None and self.root_pid in all_pids:
                stack = [self.root_pid]
                while stack:
                    cur = stack.pop()
                    if cur in target_pids:
                        continue
                    target_pids.add(cur)
                    stack.extend(children.get(cur, ()))
            if not target_pids:
                return

            for pid in target_pids:
                h = k32.OpenProcess(0x1000 | 0x0400, False, pid)
                if not h:
                    h = k32.OpenProcess(0x1000, False, pid)
                if not h:
                    continue
                try:
                    pmc = _PROCESS_MEMORY_COUNTERS()
                    pmc.cb = ctypes.sizeof(pmc)
                    if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                        total_rss_bytes += int(pmc.WorkingSetSize)
                    ft_c, ft_e, ft_k, ft_u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                    if k32.GetProcessTimes(h, ctypes.byref(ft_c), ctypes.byref(ft_e), ctypes.byref(ft_k), ctypes.byref(ft_u)):
                        kt = (ft_k.dwHighDateTime << 32) | ft_k.dwLowDateTime
                        ut = (ft_u.dwHighDateTime << 32) | ft_u.dwLowDateTime
                        cur_cpu_s[pid] = (kt + ut) * 1e-7
                finally:
                    k32.CloseHandle(h)

        if total_rss_bytes > 0:
            self.rss_samples_mb.append(total_rss_bytes / (1024.0 * 1024.0))
        if self._prev_wall is not None:
            dt = now - self._prev_wall
            if dt > 0.05:
                d_cpu = 0.0
                for pid, cpu_s in cur_cpu_s.items():
                    prev = self._prev_cpu_s.get(pid)
                    if prev is not None and cpu_s >= prev:
                        d_cpu += cpu_s - prev
                pct = 100.0 * d_cpu / (dt * self._cpu_count)
                self.cpu_samples_pct.append(min(100.0, max(0.0, pct)))
        self._prev_cpu_s = cur_cpu_s
        self._prev_wall = now

    def _sample_once_darwin(self) -> None:
        import ctypes

        libproc = getattr(self, "_darwin_libproc", None)
        if libproc is None:
            libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

            class _MachTimebase(ctypes.Structure):
                _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]

            tb = _MachTimebase()
            libc.mach_timebase_info(ctypes.byref(tb))
            self._darwin_ns_per_tick = (tb.numer / tb.denom) if tb.denom else 1.0
            self._darwin_libproc = libproc

        class _ProcBsdShortInfo(ctypes.Structure):
            _fields_ = [
                ("pbsi_pid", ctypes.c_uint32),
                ("pbsi_ppid", ctypes.c_uint32),
                ("pbsi_pgid", ctypes.c_uint32),
                ("pbsi_status", ctypes.c_uint32),
                ("pbsi_comm", ctypes.c_char * 16),
                ("pbsi_flags", ctypes.c_uint32),
                ("pbsi_uid", ctypes.c_uint32),
                ("pbsi_gid", ctypes.c_uint32),
                ("pbsi_ruid", ctypes.c_uint32),
                ("pbsi_rgid", ctypes.c_uint32),
                ("pbsi_svuid", ctypes.c_uint32),
                ("pbsi_svgid", ctypes.c_uint32),
                ("pbsi_rfu", ctypes.c_uint32),
            ]

        class _RUsageInfoV2(ctypes.Structure):
            _fields_ = [
                ("ri_uuid", ctypes.c_uint8 * 16),
                ("ri_user_time", ctypes.c_uint64),
                ("ri_system_time", ctypes.c_uint64),
                ("ri_pkg_idle_wkups", ctypes.c_uint64),
                ("ri_interrupt_wkups", ctypes.c_uint64),
                ("ri_pageins", ctypes.c_uint64),
                ("ri_wired_size", ctypes.c_uint64),
                ("ri_resident_size", ctypes.c_uint64),
                ("ri_phys_footprint", ctypes.c_uint64),
                ("ri_proc_start_abstime", ctypes.c_uint64),
                ("ri_proc_exit_abstime", ctypes.c_uint64),
                ("ri_child_user_time", ctypes.c_uint64),
                ("ri_child_system_time", ctypes.c_uint64),
                ("ri_child_pkg_idle_wkups", ctypes.c_uint64),
                ("ri_child_interrupt_wkups", ctypes.c_uint64),
                ("ri_child_pageins", ctypes.c_uint64),
                ("ri_child_elapsed_abstime", ctypes.c_uint64),
                ("ri_diskio_bytesread", ctypes.c_uint64),
                ("ri_diskio_byteswritten", ctypes.c_uint64),
            ]

        buf = (ctypes.c_int * 4096)()
        nbytes = libproc.proc_listpids(1, 0, buf, ctypes.sizeof(buf))
        if nbytes <= 0:
            return
        own_pid = os.getpid()
        count = nbytes // ctypes.sizeof(ctypes.c_int)
        children: dict[int, list[int]] = {}
        matched: set[int] = set()
        all_pids: set[int] = set()
        path_buf = ctypes.create_string_buffer(4096)
        bsd = _ProcBsdShortInfo()
        for i in range(count):
            pid = int(buf[i])
            if pid <= 0 or pid == own_pid:
                continue
            if libproc.proc_pidinfo(pid, 13, 0, ctypes.byref(bsd), ctypes.sizeof(bsd)) <= 0:
                continue
            all_pids.add(pid)
            children.setdefault(int(bsd.pbsi_ppid), []).append(pid)
            if self.match_names:
                comm = bytes(bsd.pbsi_comm).split(b"\x00", 1)[0].decode("utf-8", errors="replace").lower()
                plen = libproc.proc_pidpath(pid, path_buf, ctypes.sizeof(path_buf))
                ppath = path_buf.value.decode("utf-8", errors="replace").lower() if plen > 0 else ""
                if any(m in comm or m in ppath for m in self.match_names):
                    matched.add(pid)

        target_pids: set[int] = set(matched)
        if self.root_pid is not None and self.root_pid in all_pids:
            stack = [self.root_pid]
            while stack:
                cur = stack.pop()
                if cur in target_pids:
                    continue
                target_pids.add(cur)
                stack.extend(children.get(cur, ()))
        if not target_pids:
            return

        now = time.monotonic()
        total_rss_bytes = 0
        cur_cpu_s: dict[int, float] = {}
        ns_per_tick = float(getattr(self, "_darwin_ns_per_tick", 1.0))
        ri = _RUsageInfoV2()
        for pid in target_pids:
            if libproc.proc_pid_rusage(pid, 2, ctypes.byref(ri)) == 0:
                total_rss_bytes += int(ri.ri_resident_size)
                cur_cpu_s[pid] = float(ri.ri_user_time + ri.ri_system_time) * ns_per_tick * 1e-9

        if total_rss_bytes > 0:
            self.rss_samples_mb.append(total_rss_bytes / (1024.0 * 1024.0))
        if self._prev_wall is not None:
            dt = now - self._prev_wall
            if dt > 0.05:
                d_cpu = 0.0
                for pid, cpu_s in cur_cpu_s.items():
                    prev = self._prev_cpu_s.get(pid)
                    if prev is not None and cpu_s >= prev:
                        d_cpu += cpu_s - prev
                pct = 100.0 * d_cpu / (dt * self._cpu_count)
                self.cpu_samples_pct.append(min(100.0, max(0.0, pct)))
        self._prev_cpu_s = cur_cpu_s
        self._prev_wall = now

    def _run(self) -> None:
        while not self._stop_ev.is_set():
            if sys.platform == "win32":
                self._sample_once_win32()
            elif sys.platform == "darwin":
                self._sample_once_darwin()
            else:
                self._sample_once()
            self._stop_ev.wait(self.interval_s)

    def stop(self) -> dict[str, Any]:
        self._stop_ev.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        out: dict[str, Any] = {"samples": len(self.rss_samples_mb)}
        if self.rss_samples_mb:
            out["proc_rss_avg_mb"] = round(sum(self.rss_samples_mb) / len(self.rss_samples_mb), 2)
            out["proc_rss_peak_mb"] = round(max(self.rss_samples_mb), 2)
        if self.cpu_samples_pct:
            out["proc_cpu_avg_pct"] = round(sum(self.cpu_samples_pct) / len(self.cpu_samples_pct), 2)
            out["proc_cpu_peak_pct"] = round(max(self.cpu_samples_pct), 2)
        return out


def _find_mangohud_csv(mh_dir: Path, *, require_finished: bool = False) -> Path | None:
    if not mh_dir.is_dir():
        return None
    cands = [
        p for p in mh_dir.glob("*.csv")
        if p.is_file() and not p.name.endswith("_summary.csv") and p.stat().st_size > 0
    ]
    if require_finished:
        cands = [p for p in cands if (p.parent / f"{p.stem}_summary.csv").is_file()]
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_mtime)


def _write_mangohud_config(mh_dir: Path, *, autostart_s: int, duration_s: int) -> Path:
    cfg_path = mh_dir / "mangohud.conf"
    cfg_path.write_text(
        "\n".join([
            f"output_folder={mh_dir}",
            "log_interval=0",
            f"autostart_log={max(0, autostart_s)}",
            f"log_duration={max(1, duration_s)}",
            "preset=1",
            "log_versioning",
        ]) + "\n",
        encoding="utf-8",
    )
    return cfg_path


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _find_presentmon_dll() -> Path | None:
    for cand in (
        Path(r"C:\Program Files\Intel\PresentMon\SDK\PresentMonAPI2Loader.dll"),
        Path(r"C:\Program Files\Intel\PresentMon\PresentMonApplication\PresentMonAPI2Loader.dll"),
        Path(r"C:\Program Files (x86)\Intel\PresentMon\SDK\PresentMonAPI2Loader.dll"),
        Path(r"C:\Program Files (x86)\Intel\PresentMon\PresentMonApplication\PresentMonAPI2Loader.dll"),
    ):
        if cand.is_file():
            return cand
    return None


def _find_presentmon_cli() -> Path | None:
    for name in ("PresentMon", "PresentMonConsole", "PresentMon-2.6.1-x64"):
        found = shutil.which(name)
        if found:
            return Path(found)
    for base in (
        Path(r"C:\Program Files\Intel\PresentMon\PresentMonConsoleApplication"),
        Path(r"C:\Program Files (x86)\Intel\PresentMon\PresentMonConsoleApplication"),
    ):
        if base.is_dir():
            exes = sorted(base.glob("PresentMon*.exe"), reverse=True)
            if exes:
                return exes[0]
    return None


def _wait_for_win32_pid(
    root_pid: int | None,
    exe_names: tuple[str, ...],
    *,
    timeout_s: float = 30.0,
) -> int | None:
    """Wait for a live target PID (preferring child matching exe_names, e.g. Brawlhalla.exe under BrawlhallaEAC.exe)."""
    import psutil  # type: ignore

    names_lower = tuple(n.lower() for n in exe_names)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        # Prefer explicit exe_name match (child of root_pid first, then any match).
        if root_pid is not None:
            try:
                root = psutil.Process(root_pid)
                if root.is_running():
                    for ch in root.children(recursive=True):
                        if ch.name().lower() in names_lower:
                            return ch.pid
                    if root.name().lower() in names_lower:
                        return root.pid
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        for p in psutil.process_iter(["pid", "name"]):
            try:
                pname = (p.info.get("name") or "").lower()
                if pname in names_lower:
                    return int(p.info["pid"])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        time.sleep(0.25)
    return root_pid


def _kill_win32_processes(proc: subprocess.Popen[Any] | None = None, exe_names: tuple[str, ...] = ()) -> None:
    """Cleanly terminate a Windows process tree and any lingering named executables."""
    if sys.platform != "win32":
        return
    try:
        import psutil  # type: ignore

        targets: list[psutil.Process] = []
        if proc is not None and proc.poll() is None:
            try:
                root = psutil.Process(proc.pid)
                targets.extend(root.children(recursive=True))
                targets.append(root)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        names_lower = {n.lower() for n in exe_names}
        if names_lower:
            for p in psutil.process_iter(["pid", "name"]):
                try:
                    if (p.info.get("name") or "").lower() in names_lower:
                        targets.append(p)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        seen: set[int] = set()
        for p in targets:
            if p.pid in seen or p.pid == os.getpid():
                continue
            seen.add(p.pid)
            try:
                p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        _, alive = psutil.wait_procs([t for t in targets if t.pid != os.getpid()], timeout=3.0)
        for p in alive:
            try:
                p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except ImportError:
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        for name in exe_names:
            subprocess.run(["taskkill", "/F", "/IM", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


class _PresentMonServiceCapture:
    """Unprivileged PresentMon capture using Intel PresentMonAPI2Loader.dll + PresentMonSharedService."""

    _METRIC_CPU_START_TIME = 6
    _METRIC_CPU_FRAME_TIME = 8
    _METRIC_DROPPED_FRAMES = 16
    _METRIC_PRESENT_MODE = 20
    _METRIC_BETWEEN_PRESENTS = 78

    def __init__(self, pid: int, app_name: str, csv_path: Path) -> None:
        import ctypes
        import struct

        dll_path = _find_presentmon_dll()
        if dll_path is None:
            raise FileNotFoundError("PresentMonAPI2Loader.dll not found under Program Files\\Intel\\PresentMon")

        class _PM_QUERY_ELEMENT(ctypes.Structure):
            _fields_ = [
                ("metric", ctypes.c_int32),
                ("stat", ctypes.c_int32),
                ("deviceId", ctypes.c_uint32),
                ("arrayIndex", ctypes.c_uint32),
                ("dataOffset", ctypes.c_uint64),
                ("dataSize", ctypes.c_uint64),
            ]

        self._ctypes = ctypes
        self._struct = struct
        self._dll = ctypes.CDLL(str(dll_path))
        self.pid = int(pid)
        self.app_name = app_name
        self.csv_path = csv_path
        self._session = ctypes.c_void_p()
        self._query = ctypes.c_void_p()
        self._blob_size = ctypes.c_uint32(0)
        self._elems = (_PM_QUERY_ELEMENT * 5)(
            _PM_QUERY_ELEMENT(self._METRIC_CPU_START_TIME, 0, 0, 0, 0, 0),
            _PM_QUERY_ELEMENT(self._METRIC_BETWEEN_PRESENTS, 0, 0, 0, 0, 0),
            _PM_QUERY_ELEMENT(self._METRIC_CPU_FRAME_TIME, 0, 0, 0, 0, 0),
            _PM_QUERY_ELEMENT(self._METRIC_DROPPED_FRAMES, 0, 0, 0, 0, 0),
            _PM_QUERY_ELEMENT(self._METRIC_PRESENT_MODE, 0, 0, 0, 0, 0),
        )
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self.rows_written = 0

    def start(self) -> None:
        ct = self._ctypes
        st = self._dll.pmOpenSession(ct.byref(self._session))
        if st != 0:
            raise RuntimeError(f"pmOpenSession failed (status={st}); ensure PresentMonSharedService is running")
        st = self._dll.pmRegisterFrameQuery(
            self._session, ct.byref(self._query), self._elems, 5, ct.byref(self._blob_size)
        )
        if st != 0:
            self._dll.pmCloseSession(self._session)
            self._session = ct.c_void_p()
            raise RuntimeError(f"pmRegisterFrameQuery failed (status={st})")
        st = self._dll.pmStartTrackingProcess(self._session, ct.c_uint32(self.pid))
        if st != 0:
            self._dll.pmFreeFrameQuery(self._query)
            self._dll.pmCloseSession(self._session)
            self._query = ct.c_void_p()
            self._session = ct.c_void_p()
            raise RuntimeError(f"pmStartTrackingProcess({self.pid}) failed (status={st})")

        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _drain(self, writer: Any, buf: Any, batch_size: int) -> None:
        ct = self._ctypes
        st_unp = self._struct.unpack_from
        off_t, off_bp, off_ft, off_dr, off_pm = (int(e.dataOffset) for e in self._elems)
        bsz = int(self._blob_size.value)
        while True:
            n = ct.c_uint32(batch_size)
            rc = self._dll.pmConsumeFrames(self._query, ct.c_uint32(self.pid), buf, ct.byref(n))
            if rc != 0 or n.value == 0:
                break
            raw = bytes(buf[: n.value * bsz])
            for i in range(n.value):
                base = i * bsz
                t_s = st_unp("d", raw, base + off_t)[0]
                ms_bp = st_unp("d", raw, base + off_bp)[0]
                ft_ms = st_unp("d", raw, base + off_ft)[0]
                dropped = int(raw[base + off_dr] != 0)
                pmode = st_unp("i", raw, base + off_pm)[0]
                writer.writerow([
                    self.app_name,
                    self.pid,
                    f"{t_s:.6f}",
                    f"{ms_bp:.4f}",
                    f"{ft_ms:.4f}",
                    dropped,
                    pmode,
                ])
                self.rows_written += 1
            if n.value < batch_size:
                break

    def _run(self) -> None:
        batch_size = 256
        buf = (self._ctypes.c_uint8 * (int(self._blob_size.value) * batch_size))()
        with self.csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Application", "ProcessID", "TimeInSeconds", "MsBetweenPresents", "FrameTime", "Dropped", "PresentMode"])
            while not self._stop_ev.is_set():
                self._drain(writer, buf, batch_size)
                self._stop_ev.wait(0.02)
            try:
                self._dll.pmFlushFrames(self._session, self._ctypes.c_uint32(self.pid))
            except Exception:
                pass
            self._drain(writer, buf, batch_size)

    def stop(self) -> int:
        self._stop_ev.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        ct = self._ctypes
        if self._session:
            try:
                self._dll.pmStopTrackingProcess(self._session, ct.c_uint32(self.pid))
            except Exception:
                pass
        if self._query:
            try:
                self._dll.pmFreeFrameQuery(self._query)
            except Exception:
                pass
            self._query = ct.c_void_p()
        if self._session:
            try:
                self._dll.pmCloseSession(self._session)
            except Exception:
                pass
            self._session = ct.c_void_p()
        return self.rows_written


# ------------------------------------------------------------------ Subcommand: micro


def run_micro_bench(
    *,
    json_out: Path | None = None,
    check: bool = False,
    max_p50_us: float = 250.0,
) -> dict[str, Any]:
    test_bin = dopamine._ensure_native_test_binary(coverage=False)
    if test_bin is None or not test_bin.is_file():
        raise RuntimeError("Failed to build native test_native binary")
    raw = subprocess.check_output([str(test_bin), "--bench-json"], cwd=ROOT, text=True)
    micro = json.loads(raw)
    payload = {
        "schema_version": 1,
        "host": collect_host_info(),
        "micro": micro,
    }
    if json_out is not None:
        _write_json(json_out, payload)

    p120 = micro["pacer_120hz"]
    p240 = micro["pacer_240hz"]
    udp = micro["udp_ringbuffer"]
    udp_str = (
        "skipped"
        if udp["skipped"]
        else f"{udp['packets_in']}pkts drop={udp['dropped']} s2p_p50={udp['send_to_pop_p50_us']:.2f}us"
    )
    print(
        f"micro: 120Hz p50={p120['p50_us']:.2f}us p95={p120['p95_us']:.2f}us max={p120['max_us']:.2f}us | "
        f"240Hz p50={p240['p50_us']:.2f}us p95={p240['p95_us']:.2f}us max={p240['max_us']:.2f}us | "
        f"UDP {udp_str}"
    )

    if check:
        if p120["p50_us"] > max_p50_us:
            raise RuntimeError(f"120Hz pacer p50 {p120['p50_us']} us exceeded limit {max_p50_us} us")
        if p240["p50_us"] > max_p50_us:
            raise RuntimeError(f"240Hz pacer p50 {p240['p50_us']} us exceeded limit {max_p50_us} us")
        if not udp.get("skipped") and udp.get("dropped", 0) != 0:
            raise RuntimeError(f"UDP ringbuffer dropped {udp.get('dropped')} packets")
    return payload


def cmd_micro(args: argparse.Namespace) -> int:
    try:
        run_micro_bench(json_out=args.json, check=args.check, max_p50_us=args.max_p50_us)
        return 0
    except Exception as e:
        print(f"MICRO BENCH FAILED: {e}", file=sys.stderr)
        return 1


# ------------------------------------------------------------------ Subcommand: dopamine


def run_dopamine_bench(args: argparse.Namespace) -> list[dict[str, Any]]:
    client_dir = (args.out or (paths.build_root(ROOT) / "client")).resolve()
    plat = platforms.current()
    bin_path = client_dir / plat.client_binary_name
    if not bin_path.is_file():
        raise FileNotFoundError(f"Client binary not built ({bin_path}). Run: python3 dopamine.py build")

    installs = paths.find_installs(args.game)
    if not installs:
        raise FileNotFoundError("No Brawlhalla installation found. Pass --game <path>.")
    info = installs[0]

    replay_path: Path | None = None
    if args.scene == "replay":
        if not args.replay:
            raise ValueError("--replay PATH is required when --scene replay")
        replay_path = Path(args.replay).resolve()
        if not replay_path.is_file():
            raise FileNotFoundError(f"Replay file not found: {replay_path}")

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()
    records: list[dict[str, Any]] = []

    for run_idx in range(1, args.runs + 1):
        run_id = f"dopaminebh_{args.scene}_r{run_idx}"
        storage = raw_dir / f"{run_id}_storage"
        if storage.exists():
            shutil.rmtree(storage)
        storage.mkdir(parents=True)

        cfg = dopamine.load_config()
        if args.renderer:
            cfg["renderer"] = args.renderer
        cfg["fpsCap"] = args.fps
        cfg["vsync"] = False
        cfg["perfOverlay"] = args.overlay
        if getattr(args, "overlay_pos", None):
            cfg["perfOverlayPos"] = args.overlay_pos
        if args.audio_mode:
            cfg["audioMode"] = args.audio_mode
        dopamine.write_engine_json(storage, cfg)

        bench_csv = raw_dir / f"{run_id}_internal.csv"
        markers_json = raw_dir / f"{run_id}_markers.json"
        log_file = storage / "boot.txt"
        mh_dir = raw_dir / f"{run_id}_mh"
        mh_autostart = 20 if args.scene == "menu" else 22
        effective_warmup = float(args.warmup)
        if args.mangohud:
            effective_warmup = max(effective_warmup, 14.0)
        extra_env: dict[str, str] = {
            "DOPAMINE_BENCH_CSV": str(bench_csv),
            "DOPAMINE_BENCH_MARKERS": str(markers_json),
            "DOPAMINE_BENCH_WARMUP": str(effective_warmup),
            "DOPAMINE_BENCH_DURATION": str(args.duration),
        }
        if replay_path is not None:
            extra_env["DOPAMINE_BENCH_REPLAY"] = str(replay_path)

        if args.mangohud:
            if mh_dir.exists():
                shutil.rmtree(mh_dir)
            mh_dir.mkdir(parents=True)
            mh_conf = _write_mangohud_config(
                mh_dir,
                autostart_s=mh_autostart,
                duration_s=max(1, int(args.duration) + 4),
            )
            extra_env["MANGOHUD_CONFIGFILE"] = str(mh_conf)

        env = dopamine.build_launch_env(
            info,
            storage,
            client_dir,
            cfg,
            offline=True,
            seconds=None,
            shots=None,
            log_file=log_file,
            disable_mods=not args.with_mods,
            extra_env=extra_env,
        )
        cmd = [str(bin_path)]
        if args.mangohud and shutil.which("mangohud"):
            cmd = ["mangohud", "--dlsym", *cmd]
        cmd = plat.wrap_launch_cmd(cmd, cfg)

        pm_capture: _PresentMonServiceCapture | None = None
        pm_csv = raw_dir / f"{run_id}_presentmon.csv"
        use_presentmon = bool(getattr(args, "presentmon", False)) and sys.platform == "win32"

        print(f"[{run_idx}/{args.runs}] Launching DopamineBH ({args.scene}, fps={args.fps}, mods={'on' if args.with_mods else 'off'})...", flush=True)
        t0 = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=client_dir, env=env, startupinfo=_win32_startupinfo())
        sampler = ProcessTreeSampler(proc.pid)
        sampler.start()
        if use_presentmon:
            pm_capture = _PresentMonServiceCapture(proc.pid, bin_path.name, pm_csv)
            pm_capture.start()
        try:
            rc = proc.wait(timeout=args.duration + effective_warmup + 180.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            rc = 124
        finally:
            if pm_capture is not None:
                pm_capture.stop()
            proc_metrics = sampler.stop()
        wall_s = round(time.monotonic() - t0, 2)
        if rc != 0:
            raise RuntimeError(f"DopamineBH exited with code {rc} (see {log_file})")

        markers = json.loads(markers_json.read_text(encoding="utf-8")) if markers_json.is_file() else {}
        boot_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
        telem_file = storage / "dopamine-telemetry.json"
        telemetry = json.loads(telem_file.read_text(encoding="utf-8")) if telem_file.is_file() else {}
        if telem_file.is_file():
            studio_storage = out_dir / "storage"
            studio_storage.mkdir(parents=True, exist_ok=True)
            shutil.copy2(telem_file, studio_storage / "dopamine-telemetry.json")

        metrics: dict[str, Any] = {
            **proc_metrics,
            "wall_time_s": wall_s,
            "startup_to_main_menu_ms": markers.get("startup_to_main_menu_ms"),
            "match_load_ms": markers.get("match_load_ms"),
            "replay_ended_early": markers.get("replay_ended_early", False),
            "telemetry": telemetry,
            "log_summary": stats.parse_p2p_log(boot_txt),
            "internal_input_timing": stats.parse_input_timing_log(boot_txt),
        }
        raw_files: dict[str, str] = {}
        if bench_csv.is_file():
            dst_csv = out_dir / f"{run_id}.csv"
            shutil.copy2(bench_csv, dst_csv)
            raw_files["internal_csv"] = dst_csv.name
            metrics["internal"] = stats.parse_dopamine_bench_csv(dst_csv)

        if args.mangohud:
            mh_csv = _find_mangohud_csv(mh_dir)
            if mh_csv is not None:
                dst_mh = out_dir / f"{run_id}.mangohud.csv"
                shutil.copy2(mh_csv, dst_mh)
                raw_files["mangohud_csv"] = dst_mh.name
                # Trim startup + match load + warmup from MangoHud stream so steady-state matches BenchDriver.
                steady_start_s = (markers.get("startup_to_main_menu_ms") or 0.0) / 1000.0
                if args.scene == "replay" and markers.get("match_load_ms") is not None:
                    steady_start_s += 0.5 + float(markers["match_load_ms"]) / 1000.0
                steady_start_s += float(effective_warmup)
                trim_s = max(0.0, steady_start_s - mh_autostart)
                metrics["mangohud"] = stats.parse_mangohud_csv(dst_mh, warmup_s=trim_s)
            else:
                print(f"  warning: MangoHud CSV not produced in {mh_dir}", file=sys.stderr)

        if use_presentmon:
            if pm_csv.is_file() and pm_csv.stat().st_size > 0:
                dst_pm = out_dir / f"{run_id}.presentmon.csv"
                shutil.copy2(pm_csv, dst_pm)
                raw_files["presentmon_csv"] = dst_pm.name
                full_pm = stats.parse_presentmon_csv(dst_pm, warmup_s=0.0)
                trim_s = max(0.0, float(full_pm.get("duration_s") or 0.0) - float(args.duration))
                metrics["presentmon"] = stats.parse_presentmon_csv(dst_pm, warmup_s=trim_s)
            else:
                print(f"  warning: PresentMon CSV not produced at {pm_csv}", file=sys.stderr)

        rec = stats.build_run_record(
            run_id=run_id,
            client="dopaminebh",
            client_label=args.label or f"DopamineBH Native ({cfg['renderer']})",
            scene=args.scene,
            run_index=run_idx,
            launch_flags=[],
            host=host,
            config={
                "fps_cap": args.fps,
                "vsync": False,
                "renderer": cfg["renderer"],
                "mods_enabled": bool(args.with_mods),
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "game_version": info.game_version,
                "replay": replay_path.name if replay_path else None,
            },
            metrics=metrics,
            raw_files=raw_files,
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        records.append(rec)

        primary = metrics.get("mangohud") or metrics.get("presentmon") or metrics.get("internal") or {}
        print(
            f"  -> {primary.get('avg_fps', '--')} FPS avg | 1% low {primary.get('one_percent_low_fps', '--')} FPS | "
            f"menu {metrics.get('startup_to_main_menu_ms', '--')} ms | load {metrics.get('match_load_ms', '--')} ms | "
            f"RSS {metrics.get('proc_rss_avg_mb', '--')} MiB",
            flush=True,
        )
    return records


def cmd_dopamine(args: argparse.Namespace) -> int:
    run_dopamine_bench(args)
    return 0


# ------------------------------------------------------------------ Subcommand: official (Steam/Proton)


def _find_steam_root(game_dir: Path) -> Path | None:
    for parent in game_dir.resolve().parents:
        if (parent / "steamapps").is_dir():
            return parent
    for cand in platforms.current().steam_roots():
        if (cand / "steamapps").is_dir():
            return cand
    return None


def _find_proton_binary(steam_root: Path, compatdata: Path) -> Path | None:
    cfg_info = compatdata / "config_info"
    if cfg_info.is_file():
        for line in cfg_info.read_text(encoding="utf-8", errors="replace").splitlines():
            p = Path(line.strip())
            if p.is_dir():
                for sub in (p / "proton", p.parent / "proton"):
                    if sub.is_file():
                        return sub
    for base in (
        steam_root / "steamapps" / "common",
        Path.home() / ".local" / "share" / "Steam" / "compatibilitytools.d",
        Path.home() / ".steam" / "steam" / "compatibilitytools.d",
    ):
        if base.is_dir():
            cands = sorted(base.glob("Proton*/proton"), reverse=True)
            if cands:
                return cands[0]
    return None


def _kill_proton_prefix(proton: Path, compatdata: Path, proc: subprocess.Popen[Any] | None = None) -> None:
    """Terminate a Proton launch group and its lingering Wine prefix processes cleanly."""
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, OSError):
            pass
        try:
            proc.wait(timeout=4.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass
            try:
                proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                pass
    wineserver = proton.parent / "files" / "bin" / "wineserver"
    if wineserver.is_file():
        ws_env = {**os.environ, "WINEPREFIX": str(compatdata / "pfx")}
        for flag in ("-k", "-w"):
            try:
                subprocess.run(
                    [str(wineserver), flag],
                    env=ws_env,
                    timeout=10.0,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                pass


def _run_official_windows(
    args: argparse.Namespace,
    info: paths.InstallInfo | None,
    launch_flags: list[str],
    client_key: str,
    client_label: str,
    out_dir: Path,
    raw_dir: Path,
    host: dict[str, Any],
) -> int:
    total_end = args.start_run_index + args.runs
    for run_idx in range(args.start_run_index, total_end):
        run_id = f"{client_key}_{args.scene}_r{run_idx}"
        pm_csv = raw_dir / f"{run_id}_presentmon.csv"
        if pm_csv.exists():
            pm_csv.unlink()

        proc: subprocess.Popen[Any] | None = None
        if args.launch_mode == "attach":
            print(
                f"[{run_idx}/{args.runs}] Attach mode (Windows): waiting for running Brawlhalla.exe...",
                flush=True,
            )
            target_pid = _wait_for_win32_pid(None, ("Brawlhalla.exe",), timeout_s=60.0)
            if target_pid is None:
                raise TimeoutError("Timed out waiting for Brawlhalla.exe process in attach mode")
            sampler = ProcessTreeSampler(target_pid, match_names=("brawlhalla",))
            sampler.start()
            pm = _PresentMonServiceCapture(target_pid, "Brawlhalla.exe", pm_csv)
            pm.start()
            try:
                time.sleep(float(args.duration) + float(args.warmup))
            finally:
                pm.stop()
                proc_metrics = sampler.stop()
        else:
            assert info is not None
            exe = info.root_dir / ("Brawlhalla.exe" if "-noeac" in launch_flags else "BrawlhallaEAC.exe")
            if not exe.is_file():
                exe = info.root_dir / "Brawlhalla.exe"
            _kill_win32_processes(None, ("Brawlhalla.exe", "BrawlhallaEAC.exe"))
            env = dict(os.environ)
            env["SteamAppId"] = "291550"
            env["SteamGameId"] = "291550"
            cmd = [str(exe), *launch_flags]
            print(f"[{run_idx}/{args.runs}] Launching Official Windows ({args.profile}, {args.scene})...", flush=True)
            proc = subprocess.Popen(cmd, cwd=info.root_dir, env=env, startupinfo=_win32_startupinfo())
            target_pid = _wait_for_win32_pid(proc.pid, ("Brawlhalla.exe",), timeout_s=25.0) or proc.pid
            sampler = ProcessTreeSampler(target_pid, match_names=("brawlhalla",))
            sampler.start()
            pm = None
            try:
                time.sleep(max(0.0, float(args.autostart_s)))
                pm = _PresentMonServiceCapture(target_pid, "Brawlhalla.exe", pm_csv)
                pm.start()
                time.sleep(float(args.duration) + float(args.warmup))
            finally:
                if pm is not None:
                    pm.stop()
                _kill_win32_processes(proc, ("Brawlhalla.exe", "BrawlhallaEAC.exe"))
                proc_metrics = sampler.stop()

        if not pm_csv.is_file() or pm_csv.stat().st_size == 0:
            raise RuntimeError(f"Official Windows run did not produce PresentMon CSV at {pm_csv}")
        dst_pm = out_dir / f"{run_id}.csv"
        shutil.copy2(pm_csv, dst_pm)
        pm_stats = stats.parse_presentmon_csv(dst_pm, warmup_s=args.warmup)
        rec = stats.build_run_record(
            run_id=run_id,
            client=client_key,
            client_label=client_label,
            scene=args.scene,
            run_index=run_idx,
            launch_flags=launch_flags,
            host=host,
            config={
                "fps_cap": 240 if args.profile == "flags" else 60,
                "vsync": False,
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "autostart_s": args.autostart_s,
                "game_version": info.game_version if info else "unknown",
            },
            metrics={
                **proc_metrics,
                "presentmon": pm_stats,
            },
            raw_files={"presentmon_csv": dst_pm.name},
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        print(
            f"  -> {pm_stats['avg_fps']} FPS avg | 1% low {pm_stats['one_percent_low_fps']} FPS | "
            f"RSS {proc_metrics.get('proc_rss_avg_mb', '--')} MiB",
            flush=True,
        )
    return 0


def _run_official_macos(
    args: argparse.Namespace,
    info: Any,
    launch_flags: list[str],
    client_key: str,
    client_label: str,
    out_dir: Path,
    raw_dir: Path,
    host: dict[str, Any],
) -> int:
    if info is None:
        raise FileNotFoundError("No macOS Brawlhalla.app installation found. Pass --game <path>.")
    exe = info.root_dir / "Brawlhalla.app" / "Contents" / "MacOS" / "Brawlhalla"
    if not exe.is_file():
        exe = info.root_dir / "MacOS" / "Brawlhalla"
    if not exe.is_file():
        exe = info.root_dir.parent / "MacOS" / "Brawlhalla"
    if not exe.is_file():
        raise FileNotFoundError(f"Could not locate Official Brawlhalla binary near {info.root_dir}")

    client_arch = "unknown"
    try:
        file_out = subprocess.check_output(["file", str(exe)], text=True, stderr=subprocess.DEVNULL)
        if "arm64" in file_out and "x86_64" not in file_out:
            client_arch = "arm64"
        elif "x86_64" in file_out:
            client_arch = "x86_64"
    except Exception:
        pass
    rosetta = client_arch == "x86_64" and platform.machine() == "arm64"

    env = dict(os.environ)
    env["SteamAppId"] = "291550"
    env["SteamGameId"] = "291550"

    total_end = args.start_run_index + args.runs
    attach_mode = args.launch_mode == "attach"
    for run_idx in range(args.start_run_index, total_end):
        run_id = f"{client_key}_{args.scene}_r{run_idx}"
        trace_dir = raw_dir / f"{run_id}.trace"
        xml_path = raw_dir / f"{run_id}_xctrace.xml"
        for p in (trace_dir, xml_path):
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()

        if attach_mode:
            pid_out = subprocess.check_output(["pgrep", "-x", "Brawlhalla"], text=True).strip()
            target_pid = int(pid_out.splitlines()[0])
            proc = None
            print(f"[{run_idx}/{total_end - 1}] Attaching to Official macOS pid={target_pid} ({args.profile}, {args.scene})...", flush=True)
        else:
            subprocess.run(["pkill", "-9", "-x", "Brawlhalla"], stderr=subprocess.DEVNULL)
            time.sleep(0.5)
            print(f"[{run_idx}/{total_end - 1}] Launching Official macOS ({args.profile}, {args.scene}, arch={client_arch}, rosetta={rosetta})...", flush=True)
            proc = subprocess.Popen([str(exe), *launch_flags], cwd=exe.parent, env=env, start_new_session=True)
            target_pid = proc.pid

        sampler = ProcessTreeSampler(target_pid, match_names=("brawlhalla",))
        sampler.start()
        xc_stats: dict[str, Any] | None = None
        dst_csv = out_dir / f"{run_id}.csv"
        try:
            if not attach_mode and args.autostart_s > 0:
                print(f"  waiting {args.autostart_s}s for scene setup/warmup...", flush=True)
                time.sleep(args.autostart_s)
            cap_s = max(5, int(math.ceil(args.duration + args.warmup)))
            if shutil.which("xcrun"):
                xc_cmd = [
                    "xcrun", "xctrace", "record",
                    "--template", "Metal System Trace",
                    "--time-limit", f"{cap_s}s",
                    "--output", str(trace_dir),
                    "--attach", str(target_pid),
                ]
                print(f"  recording {cap_s}s via xctrace Metal System Trace...", flush=True)
                xc_res = subprocess.run(xc_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                if trace_dir.exists():
                    exp = subprocess.run(
                        [
                            "xcrun", "xctrace", "export",
                            "--input", str(trace_dir),
                            "--xpath", '/trace-toc/run[@number="1"]/data/table[@schema="display-surface-queue"]',
                            "--output", str(xml_path),
                        ],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    )
                    if exp.returncode == 0 and xml_path.is_file():
                        xc_stats, kept_ft = stats.parse_xctrace_xml(xml_path, warmup_s=args.warmup)
                        with dst_csv.open("w", encoding="utf-8", newline="") as f:
                            w = csv.writer(f)
                            w.writerow(["frametime_ms"])
                            for ft in kept_ft:
                                w.writerow([f"{ft:.4f}"])
                    else:
                        print(f"  warning: xctrace export failed (rc={exp.returncode})", file=sys.stderr)
                else:
                    print(f"  warning: xctrace record produced no trace (rc={xc_res.returncode})", file=sys.stderr)
            else:
                time.sleep(cap_s)
        finally:
            if not attach_mode:
                try:
                    assert proc is not None
                    proc.terminate()
                    proc.wait(timeout=4.0)
                except Exception:
                    if proc is not None:
                        proc.kill()
                subprocess.run(["pkill", "-9", "-x", "Brawlhalla"], stderr=subprocess.DEVNULL)
            proc_metrics = sampler.stop()
            if trace_dir.is_dir():
                shutil.rmtree(trace_dir, ignore_errors=True)
            xml_path.unlink(missing_ok=True)

        metrics: dict[str, Any] = {**proc_metrics}
        raw_files: dict[str, str] = {}
        if xc_stats is not None:
            metrics["xctrace"] = xc_stats
            raw_files["xctrace_csv"] = dst_csv.name

        rec = stats.build_run_record(
            run_id=run_id,
            client=client_key,
            client_label=client_label,
            scene=args.scene,
            run_index=run_idx,
            launch_flags=launch_flags,
            host=host,
            config={
                "fps_cap": 240 if args.profile == "flags" else 60,
                "vsync": False,
                "client_arch": client_arch,
                "rosetta": rosetta,
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "autostart_s": args.autostart_s,
                "game_version": info.game_version if info else "unknown",
            },
            metrics=metrics,
            raw_files=raw_files,
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        fps_str = str(xc_stats["avg_fps"]) if xc_stats else "--"
        low1_str = str(xc_stats["one_percent_low_fps"]) if xc_stats else "--"
        print(
            f"  -> {fps_str} FPS avg | 1% low {low1_str} FPS | "
            f"RSS {proc_metrics.get('proc_rss_avg_mb', '--')} MiB | CPU {proc_metrics.get('proc_cpu_avg_pct', '--')}%",
            flush=True,
        )
    return 0


def cmd_official(args: argparse.Namespace) -> int:
    installs = paths.find_installs(args.game)
    if not installs and args.launch_mode != "attach":
        raise FileNotFoundError("No Steam Brawlhalla installation found. Pass --game <path>.")
    info = installs[0] if installs else None
    launch_flags = list(DEFAULT_OFFICIAL_FLAGS) if args.profile == "flags" else []
    client_key = f"official_{args.profile}"

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()

    if sys.platform == "win32":
        client_label = args.label or (
            "Official Windows (Stock)" if args.profile == "stock" else "Official Windows (-setfps 240 -triplebuffer -noeac)"
        )
        return _run_official_windows(args, info, launch_flags, client_key, client_label, out_dir, raw_dir, host)

    if sys.platform == "darwin":
        client_label = args.label or (
            "Official macOS (Stock, Rosetta 2)" if args.profile == "stock" else "Official macOS (-setfps 240 -triplebuffer -noeac, Rosetta 2)"
        )
        return _run_official_macos(args, info, launch_flags, client_key, client_label, out_dir, raw_dir, host)

    client_label = args.label or (
        "Official Proton (Stock)" if args.profile == "stock" else "Official Proton (-setfps 240 -triplebuffer -noeac)"
    )

    total_end = args.start_run_index + args.runs
    for run_idx in range(args.start_run_index, total_end):
        run_id = f"{client_key}_{args.scene}_r{run_idx}"
        mh_dir = raw_dir / f"{run_id}_mh"
        if mh_dir.exists():
            shutil.rmtree(mh_dir)
        mh_dir.mkdir(parents=True)
        mh_conf = _write_mangohud_config(mh_dir, autostart_s=args.autostart_s, duration_s=int(args.duration + args.warmup))

        if args.launch_mode == "attach":
            print(
                f"[{run_idx}/{args.runs}] Attach mode: launch Official Brawlhalla via Steam with:\n"
                f"  MANGOHUD=1 MANGOHUD_CONFIGFILE='{mh_conf}' %command% {' '.join(launch_flags)}\n"
                f"Waiting for MangoHud CSV in {mh_dir}...",
                flush=True,
            )
            sampler = ProcessTreeSampler(match_names=("brawlhalla", "wineserver"))
            sampler.start()
            deadline = time.monotonic() + args.autostart_s + args.duration + args.warmup + 180.0
            mh_csv = None
            try:
                while time.monotonic() < deadline:
                    mh_csv = _find_mangohud_csv(mh_dir, require_finished=True)
                    if mh_csv is not None:
                        time.sleep(0.5)
                        break
                    time.sleep(0.5)
            finally:
                proc_metrics = sampler.stop()
            if mh_csv is None:
                mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
            if mh_csv is None:
                raise TimeoutError(f"Timed out waiting for MangoHud CSV in {mh_dir}")
        else:
            assert info is not None
            steam_root = _find_steam_root(info.root_dir)
            if steam_root is None:
                raise RuntimeError("Could not locate Steam root containing steamapps/")
            compatdata = steam_root / "steamapps" / "compatdata" / "291550"
            proton = Path(args.proton) if args.proton else _find_proton_binary(steam_root, compatdata)
            if proton is None or not proton.is_file():
                raise FileNotFoundError("Could not locate Proton binary; pass --proton PATH or use --launch-mode attach")
            exe = info.root_dir / ("Brawlhalla.exe" if "-noeac" in launch_flags else "BrawlhallaEAC.exe")
            if not exe.is_file():
                exe = info.root_dir / "Brawlhalla.exe"
            _kill_proton_prefix(proton, compatdata, None)
            env = dict(os.environ)
            env["STEAM_COMPAT_DATA_PATH"] = str(compatdata)
            env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_root)
            env["SteamAppId"] = "291550"
            env["SteamGameId"] = "291550"
            env["MANGOHUD"] = "1"
            env["MANGOHUD_CONFIGFILE"] = str(mh_conf)
            cmd = [str(proton), "run", str(exe), *launch_flags]
            print(f"[{run_idx}/{args.runs}] Launching Official Proton ({args.profile}, {args.scene})...", flush=True)
            proc = subprocess.Popen(cmd, cwd=info.root_dir, env=env, start_new_session=True)
            sampler = ProcessTreeSampler(proc.pid, match_names=("brawlhalla", "wineserver"))
            sampler.start()
            mh_csv = None
            deadline = time.monotonic() + args.autostart_s + args.duration + args.warmup + 45.0
            try:
                while time.monotonic() < deadline:
                    mh_csv = _find_mangohud_csv(mh_dir, require_finished=True)
                    if mh_csv is not None:
                        time.sleep(0.5)
                        break
                    if proc.poll() is not None:
                        mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
                        break
                    time.sleep(0.5)
            finally:
                _kill_proton_prefix(proton, compatdata, proc)
                proc_metrics = sampler.stop()
            if mh_csv is None:
                mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
            if mh_csv is None:
                raise RuntimeError(f"Official Proton run did not produce MangoHud CSV in {mh_dir}")

        dst_mh = out_dir / f"{run_id}.csv"
        shutil.copy2(mh_csv, dst_mh)
        mh_stats = stats.parse_mangohud_csv(dst_mh, warmup_s=args.warmup)
        rec = stats.build_run_record(
            run_id=run_id,
            client=client_key,
            client_label=client_label,
            scene=args.scene,
            run_index=run_idx,
            launch_flags=launch_flags,
            host=host,
            config={
                "fps_cap": 240 if args.profile == "flags" else 60,
                "vsync": False,
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "autostart_s": args.autostart_s,
                "game_version": info.game_version if info else "unknown",
            },
            metrics={
                **proc_metrics,
                "mangohud": mh_stats,
            },
            raw_files={"mangohud_csv": dst_mh.name},
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        print(
            f"  -> {mh_stats['avg_fps']} FPS avg | 1% low {mh_stats['one_percent_low_fps']} FPS | "
            f"RSS {proc_metrics.get('proc_rss_avg_mb', '--')} MiB",
            flush=True,
        )
    return 0


# ------------------------------------------------------------------ Subcommand: input-latency


def _resolve_monitor_and_fps(monitor: str, capture_fps: int) -> tuple[str, int, int, int]:
    """Return (monitor_name, fps, width, height)."""
    if sys.platform in ("win32", "darwin"):
        host = collect_host_info()
        mon = host.get("monitor") or {}
        w = int(mon.get("width") or 1920)
        h = int(mon.get("height") or 1080)
        default_hz = 120 if sys.platform == "darwin" else 60
        hz = capture_fps if capture_fps > 0 else max(60, int(round(float(mon.get("refresh_hz") or default_hz))))
        default_name = "CGDisplay-main" if sys.platform == "darwin" else r"\\.\DISPLAY1"
        return str(mon.get("name") or default_name), hz, w, h
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        mons = json.loads(subprocess.check_output(["hyprctl", "monitors", "-j"], text=True))
        target = next((m for m in mons if monitor == "auto" and m.get("focused")), None)
        if target is None and monitor != "auto":
            target = next((m for m in mons if m.get("name") == monitor), None)
        if target is None and mons:
            target = mons[0]
        if target is not None:
            hz = capture_fps if capture_fps > 0 else max(60, int(round(float(target.get("refreshRate", 180)))))
            return str(target["name"]), hz, int(target["width"]), int(target["height"])
    if monitor == "auto":
        raise RuntimeError("Could not auto-detect Wayland monitor; pass --monitor and --capture-fps explicitly")
    return monitor, (capture_fps if capture_fps > 0 else 180), 1920, 1080


def _read_gsr_first_frame_ts(ts_path: Path) -> tuple[float, float]:
    """Parse `<monotonic_us> <realtime_us>` written by `gpu-screen-recorder -write-first-frame-ts yes`."""
    lines = [ln.strip() for ln in ts_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    for ln in lines:
        parts = ln.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return float(parts[0]), float(parts[1])
    raise ValueError(f"Could not parse GSR timestamp file: {ts_path}")


def _extract_frame_pts_us(mkv_path: Path, first_mono_us: float) -> list[float]:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "packet=pts_time", "-of", "csv=p=0",
            str(mkv_path),
        ],
        text=True,
    )
    pts_s = [float(ln.strip()) for ln in out.splitlines() if ln.strip() and ln.strip() != "N/A"]
    if not pts_s:
        raise RuntimeError(f"ffprobe found 0 video frames in {mkv_path}")
    t0 = pts_s[0]
    return [first_mono_us + (t - t0) * 1_000_000.0 for t in pts_s]


def _compute_video_diffs(
    mkv_path: Path,
    frame_ts_us: list[float],
    press_ts_us: list[float],
    *,
    roi: str | None,
    src_w: int,
    src_h: int,
) -> tuple[list[float], dict[str, Any]]:
    import numpy as np  # type: ignore

    if roi:
        m = re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", roi.strip())
        if not m:
            raise ValueError(f"Invalid --roi '{roi}', expected WxH+X+Y")
        rw, rh, rx, ry = (int(m.group(i)) for i in range(1, 5))
        vf = f"crop={rw}:{rh}:{rx}:{ry}"
        vw, vh = rw, rh
        roi_info: dict[str, Any] = {"mode": "explicit", "roi": roi}
    else:
        vw, vh = 640, max(180, int(round(640 * src_h / max(1, src_w))) & ~1)
        vf = f"scale={vw}:{vh}"
        roi_info = {"mode": "auto_grid", "grid": "16x9", "scale": f"{vw}x{vh}"}

    proc = subprocess.Popen(
        [
            "ffmpeg", "-v", "error", "-i", str(mkv_path),
            "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ],
        stdout=subprocess.PIPE,
    )
    assert proc.stdout is not None
    frame_bytes = vw * vh
    diffs: list[float] = []
    tile_diffs: list[Any] = []
    prev_arr = None
    grid_x, grid_y = 16, 9
    tw, th = vw // grid_x, vh // grid_y

    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((vh, vw)).astype(np.int16)
            if prev_arr is None:
                diffs.append(0.0)
                if not roi:
                    tile_diffs.append(np.zeros((grid_y, grid_x), dtype=np.float32))
            else:
                abs_diff = np.abs(arr - prev_arr)
                if roi:
                    diffs.append(float(abs_diff.mean()))
                else:
                    cropped = abs_diff[: grid_y * th, : grid_x * tw]
                    grid = cropped.reshape((grid_y, th, grid_x, tw)).mean(axis=(1, 3))
                    tile_diffs.append(grid)
            prev_arr = arr
    finally:
        proc.stdout.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed decoding {mkv_path} (exit {rc})")

    n = min(len(frame_ts_us), len(diffs) if roi else len(tile_diffs))
    frame_ts_us[:] = frame_ts_us[:n]
    if roi:
        return diffs[:n], roi_info

    # Select the tile with the strongest response in [t_press + 4ms, t_press + 120ms] over idle baseline.
    stack = np.stack(tile_diffs[:n], axis=0)  # (N, 9, 16)
    ts_arr = np.asarray(frame_ts_us[:n], dtype=np.float64)
    resp_mask = np.zeros(n, dtype=bool)
    base_mask = np.zeros(n, dtype=bool)
    for t_p in press_ts_us:
        resp_mask |= (ts_arr >= t_p + 4_000.0) & (ts_arr <= t_p + 120_000.0)
        base_mask |= (ts_arr >= t_p - 150_000.0) & (ts_arr <= t_p)
    resp_energy = stack[resp_mask].mean(axis=0) if resp_mask.any() else stack.mean(axis=0)
    base_energy = stack[base_mask].mean(axis=0) if base_mask.any() else np.zeros((grid_y, grid_x))
    score = resp_energy - base_energy
    # Exclude top HUD strip (row 0) and bottom edge (row 8) if interior tiles have signal.
    interior = score[1:8, 1:15]
    iy, ix = np.unravel_index(int(np.argmax(interior)), interior.shape)
    by, bx = iy + 1, ix + 1
    roi_info["selected_tile"] = [int(bx), int(by)]
    # Average a 2x2 neighborhood centered on the active tile for sub-tile sensitivity.
    y0, y1 = max(0, by - 1), min(grid_y, by + 2)
    x0, x1 = max(0, bx - 1), min(grid_x, bx + 2)
    series = stack[:, y0:y1, x0:x1].max(axis=(1, 2)).tolist()
    return [float(x) for x in series], roi_info


def _build_uinput(device_type: str, key_name: str, button_name: str):
    from evdev import AbsInfo, UInput, ecodes  # type: ignore

    if device_type == "keyboard":
        code = getattr(ecodes, key_name)
        ui = UInput({ecodes.EV_KEY: sorted(set(range(1, 120)) | {int(code)})}, name="DopamineBH-Bench-Kbd")
        return ui, int(code)
    caps = {
        ecodes.EV_KEY: [
            ecodes.BTN_SOUTH, ecodes.BTN_EAST, ecodes.BTN_NORTH, ecodes.BTN_WEST,
            ecodes.BTN_TL, ecodes.BTN_TR, ecodes.BTN_SELECT, ecodes.BTN_START,
            ecodes.BTN_THUMBL, ecodes.BTN_THUMBR,
        ],
        ecodes.EV_ABS: [
            (ecodes.ABS_X, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_Y, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_RX, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_RY, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_Z, AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_RZ, AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_HAT0X, AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_HAT0Y, AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)),
        ],
    }
    code = getattr(ecodes, button_name)
    ui = UInput(caps, name="Microsoft X-Box 360 pad", bustype=0x03, vendor=0x045E, product=0x028E, version=0x0110)
    return ui, int(code)


def _win32_send_vk(vk_code: int, down: bool) -> None:
    import ctypes
    from ctypes import wintypes

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("u", _INPUT_UNION),
        ]

    u32 = ctypes.windll.user32
    scan = u32.MapVirtualKeyW(vk_code, 0)
    flags = 0 if down else 0x0002  # KEYEVENTF_KEYUP
    inp = _INPUT()
    inp.type = 1  # INPUT_KEYBOARD
    inp.u.ki = _KEYBDINPUT(wVk=vk_code, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    sent = u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
    if sent != 1:
        raise OSError(f"SendInput failed (err={ctypes.GetLastError()})")


def _resolve_win32_vk(key_name: str) -> int:
    table = {
        "KEY_SPACE": 0x20,
        "VK_SPACE": 0x20,
        "SPACE": 0x20,
        "KEY_W": 0x57,
        "VK_W": 0x57,
        "KEY_J": 0x4A,
        "VK_J": 0x4A,
        "KEY_K": 0x4B,
        "VK_K": 0x4B,
        "KEY_L": 0x4C,
        "VK_L": 0x4C,
        "KEY_UP": 0x26,
        "KEY_DOWN": 0x28,
        "KEY_LEFT": 0x25,
        "KEY_RIGHT": 0x27,
    }
    norm = key_name.strip().upper()
    if norm in table:
        return table[norm]
    if norm.startswith("0X"):
        return int(norm, 16)
    raise ValueError(f"Unsupported Windows virtual key name '{key_name}'")


def _resolve_win32_xusb_button(vg_mod: Any, button_name: str) -> int:
    table = {
        "BTN_SOUTH": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_A,
        "A": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_A,
        "XUSB_GAMEPAD_A": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_A,
        "BTN_WEST": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_X,
        "X": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_X,
        "XUSB_GAMEPAD_X": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_X,
        "BTN_EAST": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_B,
        "B": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_B,
        "XUSB_GAMEPAD_B": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_B,
        "BTN_NORTH": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_Y,
        "Y": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_Y,
        "XUSB_GAMEPAD_Y": vg_mod.XUSB_BUTTON.XUSB_GAMEPAD_Y,
    }
    norm = button_name.strip().upper()
    if norm in table:
        return int(table[norm])
    raise ValueError(f"Unsupported Windows XUSB button name '{button_name}'")


def _win32_probe_roi(
    src_w: int, src_h: int, trigger_fn: Any
) -> tuple[dict[str, int], dict[str, Any]]:
    import mss  # type: ignore
    import numpy as np  # type: ignore

    _win32_attach_input_desktop()
    grid_x, grid_y = 32, 8
    pw = max(grid_x, (int(src_w * 0.80) // grid_x) * grid_x)
    ph = max(grid_y, (int(src_h * 0.24) // grid_y) * grid_y)
    px = max(0, (src_w - pw) // 2)
    py = max(0, min(src_h - ph, int(src_h * 0.42)))
    probe_box = {"left": px, "top": py, "width": pw, "height": ph}
    step = max(1, pw // 640)

    def _grid_diff(raw: Any, prev_rgb: Any) -> tuple[Any, Any]:
        bgra = np.frombuffer(raw.bgra, dtype=np.uint8).reshape((raw.height, raw.width, 4))
        rgb = bgra[::step, ::step, :3].astype(np.int16)
        if prev_rgb is None:
            return rgb, None
        abs_diff = np.abs(rgb - prev_rgb).mean(axis=2)
        gh, gw = abs_diff.shape
        th, tw = max(1, gh // grid_y), max(1, gw // grid_x)
        cropped = abs_diff[: grid_y * th, : grid_x * tw]
        grid = cropped.reshape((grid_y, th, grid_x, tw)).mean(axis=(1, 3))
        return rgb, grid

    base_grids: list[Any] = []
    resp_grids: list[Any] = []
    with mss.MSS() as sct:
        settle_deadline = time.monotonic() + 6.0
        while time.monotonic() < settle_deadline:
            s_prev = None
            s_diffs: list[float] = []
            for _ in range(4):
                s_prev, s_grid = _grid_diff(sct.grab(probe_box), s_prev)
                if s_grid is not None:
                    s_diffs.append(float(s_grid.mean()))
            if s_diffs and max(s_diffs) < 1.5:
                break
            time.sleep(0.4)

        prev_rgb = None
        for _ in range(10):
            prev_rgb, grid = _grid_diff(sct.grab(probe_box), prev_rgb)
            if grid is not None:
                base_grids.append(grid)
        trig = threading.Thread(target=trigger_fn, daemon=True)
        trig.start()
        for _ in range(18):
            prev_rgb, grid = _grid_diff(sct.grab(probe_box), prev_rgb)
            if grid is not None:
                resp_grids.append(grid)
        trig.join(timeout=2.0)

    base_energy = np.stack(base_grids, axis=0).mean(axis=0) if base_grids else np.zeros((grid_y, grid_x))
    resp_energy = np.stack(resp_grids, axis=0).mean(axis=0) if resp_grids else np.zeros((grid_y, grid_x))
    score = resp_energy - base_energy
    by, bx = np.unravel_index(int(np.argmax(score)), score.shape)
    tx = px + (bx + 0.5) * (pw / grid_x)
    ty = py + (by + 0.5) * (ph / grid_y)
    bw, bh = min(160, src_w), min(140, src_h)
    gx = max(0, min(src_w - bw, int(round(tx - bw / 2.0))))
    gy = max(0, min(src_h - bh, int(round(ty - bh / 2.0))))
    grab_box = {"left": gx, "top": gy, "width": bw, "height": bh}
    roi_info: dict[str, Any] = {
        "mode": "auto_probe",
        "probe_box": probe_box,
        "selected_tile": [int(bx), int(by)],
        "probe_score": round(float(score[by, bx]), 3),
        "capture_box": grab_box,
    }
    return grab_box, roi_info


def _run_input_latency_windows(args: argparse.Namespace) -> int:
    import mss  # type: ignore
    import numpy as np  # type: ignore

    monitor, cap_fps, src_w, src_h = _resolve_monitor_and_fps(args.monitor, args.capture_fps)
    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    scene = "input_keyboard" if args.device_type == "keyboard" else "input_controller"
    run_id = args.run_id or f"{args.client}_{scene}_r1"

    roi_arg = args.roi.strip() if args.roi else ""
    auto_probe = roi_arg.lower() == "auto_probe"
    if roi_arg and not auto_probe:
        m = re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", roi_arg)
        if not m:
            raise ValueError(f"Invalid --roi '{args.roi}', expected WxH+X+Y or auto_probe")
        rw, rh, rx, ry = (int(m.group(i)) for i in range(1, 5))
        grab_box = {"left": rx, "top": ry, "width": rw, "height": rh}
        roi_info: dict[str, Any] = {"mode": "explicit", "roi": args.roi}
        use_roi = True
    else:
        cw = max(640, (min(src_w, 960) // 16) * 16)
        ch = max(360, (min(src_h, 540) // 9) * 9)
        cx = max(0, (src_w - cw) // 2)
        cy = max(0, (src_h - ch) // 2)
        grab_box = {"left": cx, "top": cy, "width": min(cw, src_w), "height": min(ch, src_h)}
        roi_info = {"mode": "auto_grid", "grid": "16x9", "capture_box": grab_box}
        use_roi = False

    frame_ts_us: list[float] = []
    diffs: list[float] = []
    tile_diffs: list[Any] = []
    cap_stop = threading.Event()
    cap_ready = threading.Event()
    cap_err: list[BaseException] = []
    verify_shot_path = paths.build_root(ROOT) / "bench" / f"verify_{run_id}.png"
    verify_t1_path = paths.build_root(ROOT) / "bench" / f"verify_{run_id}_t1.png"
    t1_press_ref: list[float | None] = [None]
    t1_shot_buf: list[tuple[tuple[int, int], bytes]] = []

    def _capture_worker() -> None:
        try:
            _win32_attach_input_desktop()
            grid_x, grid_y = 16, 9
            step = max(1, grab_box["width"] // 640)
            prev_rgb = None
            t1_shot_done = False
            with mss.MSS() as sct:
                try:
                    from PIL import Image  # type: ignore

                    verify_shot_path.parent.mkdir(parents=True, exist_ok=True)
                    full_im = sct.grab(sct.monitors[1])
                    Image.frombytes("RGB", full_im.size, full_im.bgra, "raw", "BGRX").save(verify_shot_path)
                except Exception:
                    pass
                while not cap_stop.is_set():
                    raw = sct.grab(grab_box)
                    t_us = time.perf_counter_ns() / 1000.0
                    if not t1_shot_done and t1_press_ref[0] is not None and t_us >= t1_press_ref[0] + 75_000.0:
                        t1_shot_buf.append((raw.size, bytes(raw.bgra)))
                        t1_shot_done = True
                    bgra = np.frombuffer(raw.bgra, dtype=np.uint8).reshape((raw.height, raw.width, 4))
                    rgb = bgra[::step, ::step, :3].astype(np.int16)
                    frame_ts_us.append(t_us)
                    if prev_rgb is None:
                        if use_roi:
                            diffs.append(0.0)
                        else:
                            tile_diffs.append(np.zeros((grid_y, grid_x), dtype=np.float32))
                        cap_ready.set()
                    else:
                        abs_diff = np.abs(rgb - prev_rgb).mean(axis=2)
                        if use_roi:
                            diffs.append(float(abs_diff.mean()))
                        else:
                            gh, gw = abs_diff.shape
                            th, tw = max(1, gh // grid_y), max(1, gw // grid_x)
                            cropped = abs_diff[: grid_y * th, : grid_x * tw]
                            grid = cropped.reshape((grid_y, th, grid_x, tw)).mean(axis=(1, 3))
                            tile_diffs.append(grid)
                    prev_rgb = rgb
        except BaseException as exc:
            cap_err.append(exc)
            cap_ready.set()

    press_ts_us: list[float] = []
    pad = None
    vpad_sock: socket.socket | None = None
    vpad_sf = None
    reported_dev_type = args.device_type

    try:
        if args.device_type == "keyboard":
            reported_dev_type = "sendinput"
            vk_code = _resolve_win32_vk(args.key)
            print(f"Using Win32 SendInput (vk=0x{vk_code:02X}); waiting {args.settle_s:.1f}s for window focus...", flush=True)
            time.sleep(args.settle_s)
        elif args.device_type == "gamepad":
            reported_dev_type = "vgamepad"
            if args.vpad_port:
                vpad_sock = socket.create_connection(("127.0.0.1", args.vpad_port), timeout=5.0)
                vpad_sf = vpad_sock.makefile("rw", encoding="utf-8")
                settle = min(args.settle_s, 1.0)
                print(f"Injecting onto pre-launched ViGEmBus pad (port {args.vpad_port}); waiting {settle:.1f}s...", flush=True)
                time.sleep(settle)
            else:
                import vgamepad as vg  # type: ignore

                pad = vg.VX360Gamepad()
                print(f"Created virtual Xbox 360 gamepad (ViGEmBus); waiting {args.settle_s:.1f}s...", flush=True)
                time.sleep(args.settle_s)
        elif args.device_type == "xinput":
            reported_dev_type = "xinput"
            print(f"Polling XInput slot 0 for A button ({args.trials} presses)...", flush=True)
        else:
            raise ValueError(f"Unsupported Windows --device-type '{args.device_type}'")

        if auto_probe and args.device_type in ("keyboard", "gamepad"):
            def _probe_trigger() -> None:
                if args.device_type == "keyboard":
                    _win32_attach_input_desktop()
                    _win32_send_vk(vk_code, True)
                    time.sleep(0.08)
                    _win32_send_vk(vk_code, False)
                elif vpad_sf is not None:
                    vpad_sf.write(f"PRESS {args.button}\n")
                    vpad_sf.flush()
                    vpad_sf.readline()
                    time.sleep(0.08)
                    vpad_sf.write(f"RELEASE {args.button}\n")
                    vpad_sf.flush()
                    vpad_sf.readline()
                else:
                    import vgamepad as vg  # type: ignore

                    assert pad is not None
                    btn_probe = _resolve_win32_xusb_button(vg, args.button)
                    pad.press_button(button=btn_probe)
                    pad.update()
                    time.sleep(0.08)
                    pad.release_button(button=btn_probe)
                    pad.update()

            grab_box, roi_info = _win32_probe_roi(src_w, src_h, _probe_trigger)
            use_roi = True
            print(
                f"Auto-probe locked ROI {grab_box['width']}x{grab_box['height']}+{grab_box['left']}+{grab_box['top']} "
                f"(tile={roi_info['selected_tile']}, score={roi_info['probe_score']}); settling 1.8s...",
                flush=True,
            )
            time.sleep(1.8)

        cap_thread = threading.Thread(target=_capture_worker, daemon=True)
        cap_thread.start()
        if not cap_ready.wait(timeout=10.0):
            raise TimeoutError("Windows screen capture thread failed to initialize")
        if cap_err:
            raise RuntimeError(f"Windows screen capture failed: {cap_err[0]}")
        time.sleep(0.5)

        if args.device_type == "keyboard":
            def _inject_kbd() -> None:
                _win32_attach_input_desktop()
                rng = random.Random(20261207)
                for i in range(1, args.trials + 1):
                    wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                    time.sleep(wait)
                    t_ns = time.perf_counter_ns()
                    _win32_send_vk(vk_code, True)
                    press_ts_us.append(t_ns / 1000.0)
                    if i == 1:
                        t1_press_ref[0] = press_ts_us[0]
                    time.sleep(0.08)
                    _win32_send_vk(vk_code, False)
                    if i % 10 == 0 or i == args.trials:
                        print(f"  trial {i}/{args.trials}", flush=True)

            inj = threading.Thread(target=_inject_kbd, daemon=True)
            inj.start()
            inj.join()
        elif args.device_type == "gamepad":
            rng = random.Random(20261207)
            if vpad_sf is not None:
                for i in range(1, args.trials + 1):
                    wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                    time.sleep(wait)
                    vpad_sf.write(f"PRESS {args.button}\n")
                    vpad_sf.flush()
                    resp = vpad_sf.readline().strip()
                    t_ns = int(resp)
                    press_ts_us.append(t_ns / 1000.0)
                    if i == 1:
                        t1_press_ref[0] = press_ts_us[0]
                    time.sleep(0.08)
                    vpad_sf.write(f"RELEASE {args.button}\n")
                    vpad_sf.flush()
                    vpad_sf.readline()
                    if i % 10 == 0 or i == args.trials:
                        print(f"  trial {i}/{args.trials}", flush=True)
            else:
                import vgamepad as vg  # type: ignore

                assert pad is not None
                btn = _resolve_win32_xusb_button(vg, args.button)
                for i in range(1, args.trials + 1):
                    wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                    time.sleep(wait)
                    t_ns = time.perf_counter_ns()
                    pad.press_button(button=btn)
                    pad.update()
                    press_ts_us.append(t_ns / 1000.0)
                    if i == 1:
                        t1_press_ref[0] = press_ts_us[0]
                    time.sleep(0.08)
                    pad.release_button(button=btn)
                    pad.update()
                    if i % 10 == 0 or i == args.trials:
                        print(f"  trial {i}/{args.trials}", flush=True)
        else:
            import ctypes
            import struct

            xinput = ctypes.windll.xinput1_4
            buf = (ctypes.c_ubyte * 16)()
            prev_a = False
            while len(press_ts_us) < args.trials:
                if xinput.XInputGetState(0, buf) == 0:
                    w_buttons = struct.unpack_from("H", bytes(buf), 4)[0]
                    cur_a = bool(w_buttons & 0x1000)
                    if cur_a and not prev_a:
                        press_ts_us.append(time.perf_counter_ns() / 1000.0)
                        if len(press_ts_us) == 1:
                            t1_press_ref[0] = press_ts_us[0]
                        print(f"  captured press {len(press_ts_us)}/{args.trials}", flush=True)
                    prev_a = cur_a
                time.sleep(0.0005)
        time.sleep(0.4)
    finally:
        cap_stop.set()
        if "cap_thread" in locals():
            cap_thread.join(timeout=3.0)
        if t1_shot_buf:
            try:
                from PIL import Image  # type: ignore

                sz, bgra_bytes = t1_shot_buf[0]
                verify_t1_path.parent.mkdir(parents=True, exist_ok=True)
                Image.frombytes("RGB", sz, bgra_bytes, "raw", "BGRX").save(verify_t1_path)
            except Exception:
                pass
        if vpad_sf is not None:
            vpad_sf.close()
        if vpad_sock is not None:
            vpad_sock.close()
        if pad is not None:
            del pad

    if cap_err:
        raise RuntimeError(f"Windows screen capture failed: {cap_err[0]}")

    n = min(len(frame_ts_us), len(diffs) if use_roi else len(tile_diffs))
    frame_ts_us[:] = frame_ts_us[:n]
    if use_roi:
        frame_diffs = diffs[:n]
    else:
        grid_x, grid_y = 16, 9
        stack = np.stack(tile_diffs[:n], axis=0)
        ts_arr = np.asarray(frame_ts_us[:n], dtype=np.float64)
        resp_mask = np.zeros(n, dtype=bool)
        base_mask = np.zeros(n, dtype=bool)
        for t_p in press_ts_us:
            resp_mask |= (ts_arr >= t_p + 4_000.0) & (ts_arr <= t_p + 180_000.0)
            base_mask |= (ts_arr >= t_p - 150_000.0) & (ts_arr <= t_p)
        resp_energy = stack[resp_mask].mean(axis=0) if resp_mask.any() else stack.mean(axis=0)
        base_energy = stack[base_mask].mean(axis=0) if base_mask.any() else np.zeros((grid_y, grid_x))
        score = resp_energy - base_energy
        interior = score[1:8, 1:15]
        iy, ix = np.unravel_index(int(np.argmax(interior)), interior.shape)
        by, bx = iy + 1, ix + 1
        roi_info["selected_tile"] = [int(bx), int(by)]
        y0, y1 = max(0, by - 1), min(grid_y, by + 2)
        x0, x1 = max(0, bx - 1), min(grid_x, bx + 2)
        frame_diffs = [float(x) for x in stack[:, y0:y1, x0:x1].max(axis=(1, 2)).tolist()]

    latency = stats.detect_input_latencies(frame_ts_us, frame_diffs, press_ts_us)
    dur_s = max(1e-6, (frame_ts_us[-1] - frame_ts_us[0]) / 1_000_000.0) if len(frame_ts_us) >= 2 else 1.0
    actual_cap_fps = round(len(frame_ts_us) / dur_s, 2)

    trial_csv = out_dir / f"{run_id}.csv"
    with trial_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trial", "press_ts_us", "response_ts_us", "latency_ms", "threshold", "peak_diff", "status"])
        w.writeheader()
        w.writerows(latency["trials"])

    metrics: dict[str, Any] = {
        **{k: v for k, v in latency.items() if k != "trials"},
        "capture_fps": actual_cap_fps,
        "monitor_hz": cap_fps,
        "capture_backend": "mss_bitblt_qpc",
        "captured_frames": len(frame_ts_us),
        "device_type": reported_dev_type,
        "input_action": args.key if args.device_type == "keyboard" else args.button,
        "roi": roi_info,
    }
    if args.boot_log and Path(args.boot_log).is_file():
        metrics["internal_input_timing"] = stats.parse_input_timing_log(
            Path(args.boot_log).read_text(encoding="utf-8", errors="replace")
        )

    rec = stats.build_run_record(
        run_id=run_id,
        client=args.client,
        client_label=args.client_label or args.client,
        scene=scene,
        run_index=1,
        launch_flags=[],
        host=collect_host_info(),
        config={
            "fps_cap": args.fps_cap,
            "vsync": False,
            "capture_monitor": monitor,
            "capture_fps": actual_cap_fps,
            "trials": args.trials,
        },
        metrics=metrics,
        raw_files={"trials_csv": trial_csv.name},
    )
    _write_json(out_dir / f"{run_id}.json", rec)
    print(
        f"input-latency ({args.client}, {reported_dev_type}, {actual_cap_fps} Hz cap): "
        f"valid {latency['valid_trials']}/{latency['total_trials']} | "
        f"median={latency['median_ms']} ms | mean={latency['mean_ms']} ms | p95={latency['p95_ms']} ms | max={latency['max_ms']} ms",
        flush=True,
    )
    return 0


def _macos_key_code(key_name: str) -> int:
    name = key_name.upper().removeprefix("KEY_")
    table = {
        "SPACE": 0x31, "ENTER": 0x24, "RETURN": 0x24, "ESC": 0x35, "ESCAPE": 0x35,
        "A": 0x00, "S": 0x01, "D": 0x02, "F": 0x03, "H": 0x04, "G": 0x05,
        "Z": 0x06, "X": 0x07, "C": 0x08, "V": 0x09, "B": 0x0B, "Q": 0x0C,
        "W": 0x0D, "E": 0x0E, "R": 0x0F, "Y": 0x10, "T": 0x11, "1": 0x12,
        "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "9": 0x19,
        "7": 0x1A, "8": 0x1C, "0": 0x1D, "O": 0x1F, "U": 0x20, "I": 0x22,
        "P": 0x23, "L": 0x25, "J": 0x26, "K": 0x28, "N": 0x2D, "M": 0x2E,
        "LEFT": 0x7B, "RIGHT": 0x7C, "DOWN": 0x7D, "UP": 0x7E,
    }
    if name in table:
        return table[name]
    raise ValueError(f"Unsupported macOS key '{key_name}'")


def _macos_send_key(keycode: int, down: bool) -> None:
    import ctypes

    cg = getattr(_macos_send_key, "_cg", None)
    if cg is None:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
        cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
        cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        cg.CGEventPost.restype = None
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        cf.CFRelease.restype = None
        _macos_send_key._cg = cg
        _macos_send_key._cf = cf
    ev = cg.CGEventCreateKeyboardEvent(None, int(keycode), bool(down))
    if not ev:
        raise RuntimeError("CGEventCreateKeyboardEvent failed (grant Accessibility permission)")
    try:
        cg.CGEventPost(0, ev)
    finally:
        _macos_send_key._cf.CFRelease(ev)


def _macos_wait_iohid_presses(trials: int) -> list[float]:
    """Capture passive physical gamepad button-down timestamps via IOKit IOHIDManager."""
    import ctypes

    iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

    kCFAllocatorDefault = None
    kCFNumberIntType = 9
    kCFStringEncodingUTF8 = 0x08000100

    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFNumberCreate.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFNumberCreate.restype = ctypes.c_void_p
    cf.CFDictionaryCreate.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p,
    ]
    cf.CFDictionaryCreate.restype = ctypes.c_void_p
    cf.CFArrayCreate.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_long, ctypes.c_void_p]
    cf.CFArrayCreate.restype = ctypes.c_void_p
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    cf.CFRunLoopGetCurrent.restype = ctypes.c_void_p
    cf.CFRunLoopRunInMode.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_bool]
    cf.CFRunLoopRunInMode.restype = ctypes.c_int32
    cf.CFRunLoopStop.argtypes = [ctypes.c_void_p]

    iokit.IOHIDManagerCreate.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    iokit.IOHIDManagerCreate.restype = ctypes.c_void_p
    iokit.IOHIDManagerSetDeviceMatchingMultiple.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    iokit.IOHIDManagerScheduleWithRunLoop.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    iokit.IOHIDManagerOpen.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    iokit.IOHIDManagerOpen.restype = ctypes.c_int32
    iokit.IOHIDManagerClose.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    iokit.IOHIDValueGetIntegerValue.argtypes = [ctypes.c_void_p]
    iokit.IOHIDValueGetIntegerValue.restype = ctypes.c_long
    iokit.IOHIDValueGetElement.argtypes = [ctypes.c_void_p]
    iokit.IOHIDValueGetElement.restype = ctypes.c_void_p
    iokit.IOHIDElementGetUsagePage.argtypes = [ctypes.c_void_p]
    iokit.IOHIDElementGetUsagePage.restype = ctypes.c_uint32

    CB_TYPE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p)
    iokit.IOHIDManagerRegisterInputValueCallback.argtypes = [ctypes.c_void_p, CB_TYPE, ctypes.c_void_p]

    press_ts_us: list[float] = []
    rl = cf.CFRunLoopGetCurrent()
    default_mode = cf.CFStringCreateWithCString(kCFAllocatorDefault, b"kCFRunLoopDefaultMode", kCFStringEncodingUTF8)

    def _on_val(_ctx: Any, _res: int, _sender: Any, value: Any) -> None:
        if len(press_ts_us) >= trials:
            return
        elem = iokit.IOHIDValueGetElement(value)
        if not elem:
            return
        usage_page = int(iokit.IOHIDElementGetUsagePage(elem))
        val = int(iokit.IOHIDValueGetIntegerValue(value))
        if usage_page == 0x09 and val == 1:
            press_ts_us.append(time.monotonic_ns() / 1000.0)
            print(f"  captured physical gamepad press {len(press_ts_us)}/{trials}", flush=True)
            if len(press_ts_us) >= trials:
                cf.CFRunLoopStop(rl)

    cb = CB_TYPE(_on_val)
    k_page = cf.CFStringCreateWithCString(kCFAllocatorDefault, b"DeviceUsagePage", kCFStringEncodingUTF8)
    k_usage = cf.CFStringCreateWithCString(kCFAllocatorDefault, b"DeviceUsage", kCFStringEncodingUTF8)
    page_gd = ctypes.c_int(1)
    v_page = cf.CFNumberCreate(kCFAllocatorDefault, kCFNumberIntType, ctypes.byref(page_gd))
    dicts = []
    for gd_usage in (4, 5):
        u_val = ctypes.c_int(gd_usage)
        v_u = cf.CFNumberCreate(kCFAllocatorDefault, kCFNumberIntType, ctypes.byref(u_val))
        ks = (ctypes.c_void_p * 2)(k_page, k_usage)
        vs = (ctypes.c_void_p * 2)(v_page, v_u)
        dicts.append(cf.CFDictionaryCreate(kCFAllocatorDefault, ks, vs, 2, None, None))
    arr_items = (ctypes.c_void_p * len(dicts))(*dicts)
    match_arr = cf.CFArrayCreate(kCFAllocatorDefault, arr_items, len(dicts), None)

    mgr = iokit.IOHIDManagerCreate(kCFAllocatorDefault, 0)
    if not mgr:
        raise RuntimeError("IOHIDManagerCreate failed")
    try:
        iokit.IOHIDManagerSetDeviceMatchingMultiple(mgr, match_arr)
        iokit.IOHIDManagerRegisterInputValueCallback(mgr, cb, None)
        iokit.IOHIDManagerScheduleWithRunLoop(mgr, rl, default_mode)
        rc = iokit.IOHIDManagerOpen(mgr, 0)
        if rc != 0:
            raise RuntimeError(f"IOHIDManagerOpen failed with IOReturn={rc}")
        print("Tap target button on wired controller (presses >= 1.7s apart)...", flush=True)
        while len(press_ts_us) < trials:
            cf.CFRunLoopRunInMode(default_mode, 0.25, False)
    finally:
        iokit.IOHIDManagerClose(mgr, 0)
        cf.CFRelease(mgr)
    return press_ts_us


def _ensure_sc_capture_bin() -> Path:
    src = ROOT / "native" / "macos" / "sc_capture.m"
    out_bin = paths.build_root(ROOT) / "bench" / "sc_capture"
    if not src.is_file():
        raise FileNotFoundError(f"Missing macOS capture helper source: {src}")
    if out_bin.is_file() and out_bin.stat().st_mtime >= src.stat().st_mtime:
        return out_bin
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "clang", "-O3", "-fobjc-arc",
            "-framework", "Cocoa",
            "-framework", "CoreMedia",
            "-framework", "CoreVideo",
            "-framework", "ImageIO",
            "-framework", "ScreenCaptureKit",
            "-framework", "UniformTypeIdentifiers",
            str(src), "-o", str(out_bin),
        ],
        check=True,
    )
    return out_bin


def _run_input_latency_macos(args: argparse.Namespace) -> int:
    import numpy as np  # type: ignore

    monitor, cap_fps, src_w, src_h = _resolve_monitor_and_fps(args.monitor, args.capture_fps)
    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    scene = "input_keyboard" if args.device_type == "keyboard" else "input_controller"
    run_id = args.run_id or f"{args.client}_{scene}_r1"

    sc_bin = _ensure_sc_capture_bin()
    tmp_dir = paths.build_root(ROOT) / "bench" / "capture"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    diff_csv = tmp_dir / f"{run_id}_sc_diffs.csv"
    verify_png = paths.build_root(ROOT) / "bench" / f"verify_{run_id}.png"
    diff_csv.unlink(missing_ok=True)

    roi_arg = args.roi.strip() if args.roi else ""
    use_roi = False
    roi_info: dict[str, Any] = {"mode": "auto_grid", "grid": "16x9", "capture_box": {"left": 0, "top": 0, "width": src_w, "height": src_h}}
    sc_cmd = [str(sc_bin), "--fps", str(cap_fps), "--out", str(diff_csv), "--save-png", str(verify_png)]
    if roi_arg and roi_arg.lower() != "auto_probe":
        if not re.fullmatch(r"\d+x\d+\+\d+\+\d+", roi_arg):
            raise ValueError(f"Invalid --roi '{args.roi}', expected WxH+X+Y")
        sc_cmd.extend(["--roi", roi_arg])
        roi_info = {"mode": "explicit", "roi": roi_arg}
        use_roi = True

    if args.device_type == "keyboard":
        vk = _macos_key_code(args.key)
        print(f"Waiting {args.settle_s:.1f}s for game window focus before CGEvent injection...", flush=True)
        time.sleep(args.settle_s)
    elif args.device_type in ("evdev", "iohid"):
        print(f"Waiting {min(args.settle_s, 1.5):.1f}s before IOHID passive capture...", flush=True)
        time.sleep(min(args.settle_s, 1.5))
    else:
        raise RuntimeError(
            "macOS has no built-in unprivileged virtual gamepad driver; use a wired controller with "
            "--device-type iohid (or --device-type evdev)."
        )

    print(f"Recording {monitor} @ {cap_fps} Hz via ScreenCaptureKit for {args.trials} trials...", flush=True)
    sc_proc = subprocess.Popen(sc_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    press_ts_us: list[float] = []
    try:
        assert sc_proc.stdout is not None
        ready_line = sc_proc.stdout.readline().strip()
        if not ready_line.startswith("READY"):
            err = sc_proc.stderr.read() if sc_proc.stderr else ""
            raise RuntimeError(f"ScreenCaptureKit helper failed to start: {ready_line} {err}")
        time.sleep(0.4)

        if args.device_type == "keyboard":
            rng = random.Random(20261207)
            for i in range(1, args.trials + 1):
                wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                time.sleep(wait)
                t_ns = time.monotonic_ns()
                _macos_send_key(vk, True)
                press_ts_us.append(t_ns / 1000.0)
                time.sleep(0.08)
                _macos_send_key(vk, False)
                if i % 10 == 0 or i == args.trials:
                    print(f"  trial {i}/{args.trials}", flush=True)
        else:
            press_ts_us = _macos_wait_iohid_presses(args.trials)
        time.sleep(0.4)
    finally:
        sc_proc.send_signal(signal.SIGINT)
        try:
            sc_proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            sc_proc.kill()
            sc_proc.wait()

    frame_ts_us: list[float] = []
    diffs: list[float] = []
    tile_rows: list[np.ndarray] = []
    for ln in diff_csv.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = ln.strip().split(",")
        if len(parts) < 2:
            continue
        try:
            ts = float(parts[0])
            vals = [float(x) for x in parts[1:]]
        except ValueError:
            continue
        frame_ts_us.append(ts)
        if use_roi:
            diffs.append(vals[0])
        elif len(vals) == 144:
            tile_rows.append(np.asarray(vals, dtype=np.float32).reshape(9, 16))

    if not use_roi:
        n = min(len(frame_ts_us), len(tile_rows))
        frame_ts_us = frame_ts_us[:n]
        stack = np.stack(tile_rows[:n], axis=0)
        ts_arr = np.asarray(frame_ts_us, dtype=np.float64)
        resp_mask = np.zeros(n, dtype=bool)
        base_mask = np.zeros(n, dtype=bool)
        for t_p in press_ts_us:
            resp_mask |= (ts_arr >= t_p + 4_000.0) & (ts_arr <= t_p + 180_000.0)
            base_mask |= (ts_arr >= t_p - 150_000.0) & (ts_arr <= t_p)
        resp_energy = stack[resp_mask].mean(axis=0) if resp_mask.any() else stack.mean(axis=0)
        base_energy = stack[base_mask].mean(axis=0) if base_mask.any() else np.zeros((9, 16))
        score = resp_energy - base_energy
        interior = score[1:8, 1:15]
        iy, ix = np.unravel_index(int(np.argmax(interior)), interior.shape)
        by, bx = iy + 1, ix + 1
        roi_info["selected_tile"] = [int(bx), int(by)]
        y0, y1 = max(0, by - 1), min(9, by + 2)
        x0, x1 = max(0, bx - 1), min(16, bx + 2)
        diffs = [float(x) for x in stack[:, y0:y1, x0:x1].max(axis=(1, 2)).tolist()]

    latency = stats.detect_input_latencies(frame_ts_us, diffs, press_ts_us)
    dur_s = max(1e-6, (frame_ts_us[-1] - frame_ts_us[0]) / 1_000_000.0) if len(frame_ts_us) >= 2 else 1.0
    actual_cap_fps = round(len(frame_ts_us) / dur_s, 2)

    trial_csv = out_dir / f"{run_id}.csv"
    with trial_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trial", "press_ts_us", "response_ts_us", "latency_ms", "threshold", "peak_diff", "status"])
        w.writeheader()
        w.writerows(latency["trials"])

    rep_dev = "cgevent" if args.device_type == "keyboard" else "iohid"
    metrics: dict[str, Any] = {
        **{k: v for k, v in latency.items() if k != "trials"},
        "capture_fps": actual_cap_fps,
        "monitor_hz": cap_fps,
        "capture_backend": "screencapturekit_scstream",
        "captured_frames": len(frame_ts_us),
        "device_type": rep_dev,
        "input_action": args.key if args.device_type == "keyboard" else args.button,
        "roi": roi_info,
    }
    if args.boot_log and Path(args.boot_log).is_file():
        metrics["internal_input_timing"] = stats.parse_input_timing_log(
            Path(args.boot_log).read_text(encoding="utf-8", errors="replace")
        )

    rec = stats.build_run_record(
        run_id=run_id,
        client=args.client,
        client_label=args.client_label or args.client,
        scene=scene,
        run_index=1,
        launch_flags=[],
        host=collect_host_info(),
        config={
            "fps_cap": args.fps_cap,
            "vsync": False,
            "capture_monitor": monitor,
            "capture_fps": actual_cap_fps,
            "trials": args.trials,
        },
        metrics=metrics,
        raw_files={"trials_csv": trial_csv.name},
    )
    _write_json(out_dir / f"{run_id}.json", rec)
    print(
        f"input-latency ({args.client}, {rep_dev}, {actual_cap_fps} Hz cap): "
        f"valid {latency['valid_trials']}/{latency['total_trials']} | "
        f"median={latency['median_ms']} ms | mean={latency['mean_ms']} ms | p95={latency['p95_ms']} ms | max={latency['max_ms']} ms",
        flush=True,
    )
    if not args.keep_video:
        diff_csv.unlink(missing_ok=True)
    return 0


def cmd_input_latency(args: argparse.Namespace) -> int:
    if sys.platform == "win32":
        return _run_input_latency_windows(args)
    if sys.platform == "darwin":
        return _run_input_latency_macos(args)
    if not shutil.which("gpu-screen-recorder") or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("gpu-screen-recorder, ffmpeg, and ffprobe are required for input-latency capture")

    monitor, cap_fps, src_w, src_h = _resolve_monitor_and_fps(args.monitor, args.capture_fps)
    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    scene = "input_keyboard" if args.device_type == "keyboard" else "input_controller"
    run_id = args.run_id or f"{args.client}_{scene}_r1"

    tmp_dir = paths.build_root(ROOT) / "bench" / "capture"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    mkv_path = tmp_dir / f"{run_id}.mkv"
    ts_path = tmp_dir / f"{run_id}.mkv.ts"
    for p in (mkv_path, ts_path):
        if p.exists():
            p.unlink()

    press_ts_us: list[float] = []
    ui = None
    try:
        from evdev import InputDevice, ecodes  # type: ignore

        if args.device_type == "gamepad" and args.evdev_path:
            ui = InputDevice(str(args.evdev_path))
            ev_code = int(getattr(ecodes, args.button))
            settle = min(args.settle_s, 1.0)
            print(f"Injecting onto existing virtual gamepad ({args.evdev_path}); waiting {settle:.1f}s...", flush=True)
            time.sleep(settle)
        elif args.device_type in ("keyboard", "gamepad"):
            ui, ev_code = _build_uinput(args.device_type, args.key, args.button)
            print(f"Created virtual {args.device_type} ({ui.device.path}); waiting {args.settle_s:.1f}s for window/SDL focus...", flush=True)
            time.sleep(args.settle_s)
        else:
            if not args.evdev_path:
                raise ValueError("--evdev-path is required when --device-type evdev")
            ev_code = getattr(ecodes, args.button if args.button else args.key)

        gsr_cmd = [
            "gpu-screen-recorder",
            "-w", monitor,
            "-f", str(cap_fps),
            "-fm", "vfr",
            "-c", "mkv",
            "-q", "ultra",
            "-cursor", "no",
            "-write-first-frame-ts", "yes",
            "-o", str(mkv_path),
        ]
        print(f"Recording {monitor} @ {cap_fps} Hz via gpu-screen-recorder for {args.trials} trials...", flush=True)
        gsr = subprocess.Popen(gsr_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            # Wait for first-frame timestamp file so GSR is actively capturing before trial 1.
            wait_deadline = time.monotonic() + 10.0
            while not ts_path.is_file() and time.monotonic() < wait_deadline:
                if gsr.poll() is not None:
                    out = gsr.stdout.read() if gsr.stdout else ""
                    raise RuntimeError(f"gpu-screen-recorder exited early: {out}")
                time.sleep(0.05)
            if not ts_path.is_file():
                raise TimeoutError(f"gpu-screen-recorder did not create {ts_path}")
            time.sleep(0.5)

            if args.device_type in ("keyboard", "gamepad"):
                assert ui is not None
                rng = random.Random(20261207)
                for i in range(1, args.trials + 1):
                    wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                    time.sleep(wait)
                    t_ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    ui.write(ecodes.EV_KEY, ev_code, 1)
                    ui.syn()
                    press_ts_us.append(t_ns / 1000.0)
                    time.sleep(0.08)
                    ui.write(ecodes.EV_KEY, ev_code, 0)
                    ui.syn()
                    if i % 10 == 0 or i == args.trials:
                        print(f"  trial {i}/{args.trials}", flush=True)
            else:
                dev = InputDevice(str(args.evdev_path))
                first_mono_us, first_rt_us = _read_gsr_first_frame_ts(ts_path)
                mono_minus_rt_us = first_mono_us - first_rt_us
                print(f"Tap target input on {dev.name} ({args.trials} presses)...", flush=True)
                for ev in dev.read_loop():
                    if ev.type == ecodes.EV_KEY and ev.value == 1 and ev.code == ev_code:
                        rt_us = ev.sec * 1_000_000.0 + ev.usec
                        press_ts_us.append(rt_us + mono_minus_rt_us)
                        print(f"  captured press {len(press_ts_us)}/{args.trials}", flush=True)
                        if len(press_ts_us) >= args.trials:
                            break
            time.sleep(0.4)
        finally:
            gsr.send_signal(signal.SIGINT)
            try:
                gsr.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                gsr.kill()
                gsr.wait()
    finally:
        if ui is not None:
            ui.close()

    first_mono_us, _ = _read_gsr_first_frame_ts(ts_path)
    frame_ts_us = _extract_frame_pts_us(mkv_path, first_mono_us)
    frame_diffs, roi_info = _compute_video_diffs(
        mkv_path, frame_ts_us, press_ts_us, roi=args.roi, src_w=src_w, src_h=src_h
    )
    latency = stats.detect_input_latencies(frame_ts_us, frame_diffs, press_ts_us)

    # Write per-trial CSV
    trial_csv = out_dir / f"{run_id}.csv"
    with trial_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trial", "press_ts_us", "response_ts_us", "latency_ms", "threshold", "peak_diff", "status"])
        w.writeheader()
        w.writerows(latency["trials"])

    metrics: dict[str, Any] = {
        **{k: v for k, v in latency.items() if k != "trials"},
        "capture_fps": cap_fps,
        "captured_frames": len(frame_ts_us),
        "device_type": args.device_type,
        "roi": roi_info,
    }
    if args.boot_log and Path(args.boot_log).is_file():
        metrics["internal_input_timing"] = stats.parse_input_timing_log(
            Path(args.boot_log).read_text(encoding="utf-8", errors="replace")
        )

    rec = stats.build_run_record(
        run_id=run_id,
        client=args.client,
        client_label=args.client_label or args.client,
        scene=scene,
        run_index=1,
        launch_flags=[],
        host=collect_host_info(),
        config={
            "fps_cap": args.fps_cap,
            "vsync": False,
            "capture_monitor": monitor,
            "capture_fps": cap_fps,
            "trials": args.trials,
        },
        metrics=metrics,
        raw_files={"trials_csv": trial_csv.name},
    )
    _write_json(out_dir / f"{run_id}.json", rec)
    print(
        f"input-latency ({args.client}, {args.device_type}): valid {latency['valid_trials']}/{latency['total_trials']} | "
        f"median={latency['median_ms']} ms | mean={latency['mean_ms']} ms | p95={latency['p95_ms']} ms | max={latency['max_ms']} ms",
        flush=True,
    )

    if not args.keep_video:
        mkv_path.unlink(missing_ok=True)
        ts_path.unlink(missing_ok=True)
    return 0


# ------------------------------------------------------------------ Subcommand: net-loopback


def _parse_tcpdump_udp(pcap: Path) -> dict[str, Any]:
    if not pcap.is_file() or not shutil.which("tcpdump"):
        return {}
    out = subprocess.check_output(["tcpdump", "-tt", "-nn", "-q", "-r", str(pcap)], text=True, stderr=subprocess.DEVNULL)
    ts: list[float] = []
    for line in out.splitlines():
        parts = line.split()
        if parts:
            try:
                ts.append(float(parts[0]))
            except ValueError:
                pass
    if len(ts) < 2:
        return {"packets": len(ts)}
    gaps_ms = sorted((ts[i] - ts[i - 1]) * 1000.0 for i in range(1, len(ts)))
    mean_gap = sum(gaps_ms) / len(gaps_ms)
    jitter = sum(abs(g - mean_gap) for g in gaps_ms) / len(gaps_ms)
    return {
        "packets": len(ts),
        "mean_gap_ms": round(mean_gap, 3),
        "p95_gap_ms": round(stats.percentile_sorted(gaps_ms, 0.95), 3),
        "max_gap_ms": round(gaps_ms[-1], 3),
        "inter_packet_jitter_ms": round(jitter, 3),
    }


class _UdpImpairmentProxy:
    """Unprivileged bidirectional UDP relay injecting Gaussian delay/jitter and correlated loss."""

    def __init__(
        self,
        *,
        host_port: int = 27901,
        guest_port: int = 27902,
        proxy_for_host_port: int = 27911,
        proxy_for_guest_port: int = 27912,
        delay_ms: float = 0.0,
        jitter_ms: float = 0.0,
        loss_pct: float = 0.0,
        corr_pct: float = 0.0,
        seed: int = 20261207,
    ) -> None:
        self.delay_ms = delay_ms
        self.jitter_ms = jitter_ms
        self.drop_prob = max(0.0, min(1.0, loss_pct / 100.0))
        self.corr = max(0.0, min(1.0, corr_pct / 100.0))
        self._rng = random.Random(seed)
        self._last_drop = False
        self._stop = threading.Event()
        self._cv = threading.Condition()
        self._heap: list[tuple[float, int, socket.socket, tuple[str, int], bytes]] = []
        self._seq = 0
        self._recv_ts: list[float] = []
        self.packets_seen = 0
        self.packets_forwarded = 0
        self.packets_dropped = 0

        self._s_h2g = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._s_h2g.bind(("127.0.0.1", proxy_for_host_port))
        self._s_h2g.setblocking(False)
        self._s_g2h = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._s_g2h.bind(("127.0.0.1", proxy_for_guest_port))
        self._s_g2h.setblocking(False)
        if sys.platform == "win32" and hasattr(socket, "SIO_UDP_CONNRESET"):
            for sock in (self._s_h2g, self._s_g2h):
                try:
                    sock.ioctl(socket.SIO_UDP_CONNRESET, False)
                except OSError:
                    pass
        self.proxy_for_host_port = self._s_h2g.getsockname()[1]
        self.proxy_for_guest_port = self._s_g2h.getsockname()[1]
        self._host_addr = ("127.0.0.1", host_port)
        self._guest_addr = ("127.0.0.1", guest_port)
        self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)

    def start(self) -> None:
        self._rx_thread.start()
        self._tx_thread.start()

    def _should_drop(self) -> bool:
        if self.drop_prob <= 0.0:
            return False
        p = self.corr + (1.0 - self.corr) * self.drop_prob if self._last_drop else (1.0 - self.corr) * self.drop_prob
        self._last_drop = self._rng.random() < p
        return self._last_drop

    def _rx_loop(self) -> None:
        socks = (self._s_h2g, self._s_g2h)
        while not self._stop.is_set():
            readable, _, _ = select.select(socks, (), (), 0.05)
            now = time.monotonic()
            for s in readable:
                while True:
                    try:
                        data, _ = s.recvfrom(4096)
                    except BlockingIOError:
                        break
                    except ConnectionResetError:
                        continue
                    except OSError:
                        return
                    self.packets_seen += 1
                    self._recv_ts.append(now)
                    # Keep NcTrainLink CONTROL=0 packets reliable (like Steam Sockets) so loss presets test P2P GAME=1 frames cleanly.
                    is_control = len(data) > 0 and data[0] == 0
                    if not is_control and self._should_drop():
                        self.packets_dropped += 1
                        continue
                    d_ms = self.delay_ms + (self._rng.gauss(0.0, self.jitter_ms) if self.jitter_ms > 0.0 else 0.0)
                    deliver_at = now + max(0.0, d_ms) / 1000.0
                    dst = self._guest_addr if s is self._s_h2g else self._host_addr
                    tx_sock = self._s_g2h if s is self._s_h2g else self._s_h2g
                    with self._cv:
                        self._seq += 1
                        heapq.heappush(self._heap, (deliver_at, self._seq, tx_sock, dst, data))
                        self._cv.notify()

    def _tx_loop(self) -> None:
        while not self._stop.is_set():
            with self._cv:
                while not self._heap and not self._stop.is_set():
                    self._cv.wait(timeout=0.05)
                if self._stop.is_set() and not self._heap:
                    break
                if not self._heap:
                    continue
                due = self._heap[0][0]
                now = time.monotonic()
                if due > now:
                    self._cv.wait(timeout=due - now)
                    continue
                _, _, tx_sock, dst, data = heapq.heappop(self._heap)
            try:
                tx_sock.sendto(data, dst)
                self.packets_forwarded += 1
            except OSError:
                pass

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        self._rx_thread.join(timeout=2.0)
        self._tx_thread.join(timeout=2.0)
        self._s_h2g.close()
        self._s_g2h.close()
        res: dict[str, Any] = {
            "packets": self.packets_seen,
            "packets_forwarded": self.packets_forwarded,
            "packets_dropped": self.packets_dropped,
            "observed_loss_pct": round(100.0 * self.packets_dropped / self.packets_seen, 2) if self.packets_seen else 0.0,
        }
        if len(self._recv_ts) >= 2:
            gaps_ms = sorted((self._recv_ts[i] - self._recv_ts[i - 1]) * 1000.0 for i in range(1, len(self._recv_ts)))
            mean_gap = sum(gaps_ms) / len(gaps_ms)
            jitter = sum(abs(g - mean_gap) for g in gaps_ms) / len(gaps_ms)
            res.update({
                "mean_gap_ms": round(mean_gap, 3),
                "p95_gap_ms": round(stats.percentile_sorted(gaps_ms, 0.95), 3),
                "max_gap_ms": round(gaps_ms[-1], 3),
                "inter_packet_jitter_ms": round(jitter, 3),
            })
        return res


def cmd_net_loopback(args: argparse.Namespace) -> int:
    client_dir = (args.out or (paths.build_root(ROOT) / "client")).resolve()
    plat = platforms.current()
    bin_path = client_dir / plat.client_binary_name
    if not bin_path.is_file():
        raise FileNotFoundError(f"Client binary not built ({bin_path}). Run: python3 dopamine.py build")
    installs = paths.find_installs(args.game)
    if not installs:
        raise FileNotFoundError("No Brawlhalla installation found. Pass --game <path>.")
    info = installs[0]

    mode = args.netem_mode
    if mode == "auto":
        has_sudo_tc = (
            sys.platform != "win32"
            and not args.no_netem
            and bool(shutil.which("tc"))
            and subprocess.run(["sudo", "-n", "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        )
        mode = "tc" if has_sudo_tc else "proxy"

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()
    boot_margin_s = 55.0 if sys.platform == "darwin" else (35.0 if sys.platform == "win32" else 20.0)
    total_seconds = float(args.duration) + boot_margin_s

    for idx, profile in enumerate(args.profiles, start=1):
        if profile not in NETEM_PROFILES:
            raise ValueError(f"Unknown netem profile '{profile}' (valid: {list(NETEM_PROFILES)})")
        netem_args = NETEM_PROFILES[profile]
        d_ms, jit_ms, loss_pct, corr_pct = PROXY_PROFILE_PARAMS[profile]
        run_id = f"dopaminebh_net_loopback_{profile}"
        pcap_path = raw_dir / f"{run_id}.pcap"
        if pcap_path.exists():
            pcap_path.unlink()

        storage_host = raw_dir / f"{run_id}_host_storage"
        storage_guest = raw_dir / f"{run_id}_guest_storage"
        for st in (storage_host, storage_guest):
            if st.exists():
                shutil.rmtree(st)
            st.mkdir(parents=True)

        cfg = dopamine.load_config()
        cfg["fpsCap"] = 240
        cfg["vsync"] = False
        cfg["perfOverlay"] = "off"
        cfg["audioMode"] = "muted"
        dopamine.write_engine_json(storage_host, cfg)
        dopamine.write_engine_json(storage_guest, cfg)

        host_csv = raw_dir / f"{run_id}_host.csv"
        guest_csv = raw_dir / f"{run_id}_guest.csv"

        proxy: _UdpImpairmentProxy | None = None
        if mode == "proxy" and not args.no_netem:
            proxy = _UdpImpairmentProxy(
                delay_ms=d_ms, jitter_ms=jit_ms, loss_pct=loss_pct, corr_pct=corr_pct
            )
            host_udp_spec = f"27901:{proxy.proxy_for_host_port}:host"
            guest_udp_spec = f"27902:{proxy.proxy_for_guest_port}:guest"
        else:
            host_udp_spec = "27901:27902:host"
            guest_udp_spec = "27902:27901:guest"

        env_host = dopamine.build_launch_env(
            info, storage_host, client_dir, cfg,
            offline=True, seconds=total_seconds, shots=None, log_file=storage_host / "boot.txt",
            disable_mods=True,
            extra_env={
                "DOPAMINE_TRAIN_UDP": host_udp_spec,
                "DOPAMINE_TRAIN_AUTO": "1",
                "DOPAMINE_BENCH_CSV": str(host_csv),
            },
        )
        env_guest = dopamine.build_launch_env(
            info, storage_guest, client_dir, cfg,
            offline=True, seconds=total_seconds, shots=None, log_file=storage_guest / "boot.txt",
            disable_mods=True,
            extra_env={
                "DOPAMINE_TRAIN_UDP": guest_udp_spec,
                "DOPAMINE_TRAIN_AUTO": "1",
                "DOPAMINE_BENCH_CSV": str(guest_csv),
            },
        )

        netem_active = False
        tcpdump_proc: subprocess.Popen[bytes] | None = None
        cap_stats: dict[str, Any] = {}
        try:
            if proxy is not None:
                proxy.start()
            elif mode == "tc" and netem_args and not args.no_netem:
                subprocess.run(
                    ["sudo", "tc", "qdisc", "replace", "dev", args.iface, "root", "netem", *netem_args],
                    check=True,
                )
                netem_active = True

            if mode == "tc" and shutil.which("tcpdump") and not args.no_pcap:
                tcpdump_proc = subprocess.Popen(
                    ["sudo", "tcpdump", "-i", args.iface, "-nn", "-U", "-w", str(pcap_path), "udp", "and", "(port", "27901", "or", "port", "27902)"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )

            micro = run_micro_bench(check=False)
            print(f"[{idx}/{len(args.profiles)}] Running net-loopback profile '{profile}' ({mode}: {' '.join(netem_args) or 'none'}) for {total_seconds:.0f}s...", flush=True)
            si = _win32_startupinfo()
            p_host = subprocess.Popen([str(bin_path)], cwd=client_dir, env=env_host, startupinfo=si)
            time.sleep(0.5)
            p_guest = subprocess.Popen([str(bin_path)], cwd=client_dir, env=env_guest, startupinfo=si)
            rc_h = p_host.wait(timeout=total_seconds + 60.0)
            rc_g = p_guest.wait(timeout=total_seconds + 60.0)
            if rc_h != 0 or rc_g != 0:
                raise RuntimeError(f"Loopback peer failed (host={rc_h}, guest={rc_g})")
        finally:
            if proxy is not None:
                cap_stats = proxy.stop()
            if tcpdump_proc is not None:
                subprocess.run(["sudo", "kill", "-INT", str(tcpdump_proc.pid)], stderr=subprocess.DEVNULL)
                try:
                    tcpdump_proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    tcpdump_proc.kill()
            if netem_active:
                subprocess.run(["sudo", "tc", "qdisc", "del", "dev", args.iface, "root"], check=False, stderr=subprocess.DEVNULL)

        host_boot = (storage_host / "boot.txt").read_text(encoding="utf-8", errors="replace")
        guest_boot = (storage_guest / "boot.txt").read_text(encoding="utf-8", errors="replace")
        host_log = stats.parse_p2p_log(host_boot)
        guest_log = stats.parse_p2p_log(guest_boot)
        host_frame_stats = stats.parse_dopamine_bench_csv(host_csv, warmup_s=boot_margin_s) if host_csv.is_file() else {}
        if not cap_stats and pcap_path.is_file():
            cap_stats = _parse_tcpdump_udp(pcap_path)

        dst_csv = out_dir / f"{run_id}.csv"
        if host_csv.is_file():
            shutil.copy2(host_csv, dst_csv)

        rec = stats.build_run_record(
            run_id=run_id,
            client="dopaminebh",
            client_label="DopamineBH P2P Loopback",
            scene="net_loopback",
            run_index=idx,
            launch_flags=[],
            host=host,
            config={
                "fps_cap": 240,
                "vsync": False,
                "profile": profile,
                "netem_args": " ".join(netem_args),
                "impairment_backend": "none" if args.no_netem else ("tc_netem" if mode == "tc" else "proxy"),
                "duration_s": args.duration,
            },
            metrics={
                "profile": profile,
                "netem_args": " ".join(netem_args),
                "impairment_backend": "none" if args.no_netem else ("tc_netem" if mode == "tc" else "proxy"),
                "host_p2p": host_log.get("p2p", {}),
                "guest_p2p": guest_log.get("p2p", {}),
                "host_perf": host_log.get("dopamine_perf", {}),
                "host_one_percent_low_fps": host_frame_stats.get("one_percent_low_fps"),
                "host_frametime_stats": host_frame_stats,
                "capture": cap_stats,
                "udp_ringbuffer_micro": micro["micro"]["udp_ringbuffer"],
            },
            raw_files={"host_csv": dst_csv.name} if dst_csv.is_file() else {},
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        hp = rec["metrics"]["host_p2p"]
        print(
            f"  -> ping={hp.get('ping_ms', '--')}ms delay={hp.get('input_delay_frames', '--')}f "
            f"rollbacks={hp.get('rollbacks', '--')} deepest={hp.get('deepest_rollback', '--')} "
            f"desyncs={hp.get('desyncs', '--')} pkts={cap_stats.get('packets', '--')}",
            flush=True,
        )
        pcap_path.unlink(missing_ok=True)
    return 0


# ------------------------------------------------------------------ Subcommand: summarize


def cmd_summarize(args: argparse.Namespace) -> int:
    in_dir = Path(args.dir).resolve()
    records: list[dict[str, Any]] = []
    for p in sorted(in_dir.glob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("schema_version") == 1 and "scene" in obj and "metrics" in obj:
            records.append(obj)
    md = stats.summarize_runs(records)
    print(md)
    if args.out_md:
        Path(args.out_md).write_text(md, encoding="utf-8")
    return 0


# ------------------------------------------------------------------ CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bench_suite", description="DopamineBH benchmark suite")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_m = sub.add_parser("micro", help="Run native C pacer & UDP ringbuffer micro-benchmark")
    p_m.add_argument("--json", type=Path, default=None)
    p_m.add_argument("--check", action="store_true")
    p_m.add_argument("--max-p50-us", type=float, default=250.0)

    p_d = sub.add_parser("dopamine", help="Benchmark DopamineBH client (menu or fixed replay)")
    p_d.add_argument("--scene", choices=("menu", "replay"), default="menu")
    p_d.add_argument("--replay", type=Path, default=None)
    p_d.add_argument("--runs", type=int, default=1)
    p_d.add_argument("--duration", type=float, default=30.0)
    p_d.add_argument("--warmup", type=float, default=2.0)
    p_d.add_argument("--fps", type=int, default=240)
    p_d.add_argument("--renderer", choices=("metal", "opengl", "dx11", "dx12", "vulkan"), default=None)
    p_d.add_argument("--overlay", choices=("off", "compact", "full"), default="off")
    p_d.add_argument("--audio-mode", default=None)
    p_d.add_argument("--with-mods", action="store_true")
    p_d.add_argument("--mangohud", action="store_true")
    p_d.add_argument("--presentmon", action="store_true")
    p_d.add_argument("--game", type=Path, default=None)
    p_d.add_argument("--out", type=Path, default=None)
    p_d.add_argument("--out-dir", type=Path, default=paths.build_root(ROOT) / "bench")
    p_d.add_argument("--label", default=None)

    p_o = sub.add_parser("official", help="Benchmark Official Brawlhalla via Proton/MangoHud or Windows PresentMon")
    p_o.add_argument("--profile", choices=("stock", "flags"), default="stock")
    p_o.add_argument("--scene", choices=("menu", "replay"), default="menu")
    p_o.add_argument("--launch-mode", choices=("proton", "native", "attach"), default="native" if sys.platform == "win32" else "proton")
    p_o.add_argument("--proton", type=Path, default=None)
    p_o.add_argument("--runs", type=int, default=1)
    p_o.add_argument("--start-run-index", type=int, default=1)
    p_o.add_argument("--duration", type=float, default=30.0)
    p_o.add_argument("--warmup", type=float, default=5.0)
    p_o.add_argument("--autostart-s", type=int, default=15)
    p_o.add_argument("--game", type=Path, default=None)
    p_o.add_argument("--out-dir", type=Path, default=paths.build_root(ROOT) / "bench")
    p_o.add_argument("--label", default=None)

    p_i = sub.add_parser("input-latency", help="Measure end-to-end keyboard/controller latency")
    p_i.add_argument("--client", required=True)
    p_i.add_argument("--client-label", default=None)
    p_i.add_argument("--device-type", choices=("keyboard", "gamepad", "evdev", "xinput", "iohid"), required=True)
    p_i.add_argument("--evdev-path", type=Path, default=None)
    p_i.add_argument("--vpad-port", type=int, default=None)
    p_i.add_argument("--key", default="KEY_SPACE")
    p_i.add_argument("--button", default="BTN_SOUTH")
    p_i.add_argument("--trials", type=int, default=40)
    p_i.add_argument("--interval", type=float, default=2.0)
    p_i.add_argument("--jitter", type=float, default=0.3)
    p_i.add_argument("--settle-s", type=float, default=3.0)
    p_i.add_argument("--monitor", default="auto")
    p_i.add_argument("--capture-fps", type=int, default=0)
    p_i.add_argument("--fps-cap", type=int, default=240)
    p_i.add_argument("--roi", default=None)
    p_i.add_argument("--boot-log", type=Path, default=None)
    p_i.add_argument("--keep-video", action="store_true")
    p_i.add_argument("--out-dir", type=Path, default=paths.build_root(ROOT) / "bench")
    p_i.add_argument("--run-id", default=None)

    p_n = sub.add_parser("net-loopback", help="Benchmark DopamineBH P2P rollback under tc netem / proxy impairment")
    p_n.add_argument("--duration", type=float, default=20.0)
    p_n.add_argument("--profiles", nargs="+", default=list(NETEM_PROFILES.keys()))
    p_n.add_argument("--netem-mode", choices=("auto", "proxy", "tc"), default="auto")
    p_n.add_argument("--iface", default="lo")
    p_n.add_argument("--no-netem", action="store_true")
    p_n.add_argument("--no-pcap", action="store_true")
    p_n.add_argument("--game", type=Path, default=None)
    p_n.add_argument("--out", type=Path, default=None)
    p_n.add_argument("--out-dir", type=Path, default=paths.build_root(ROOT) / "bench")

    p_s = sub.add_parser("summarize", help="Render Markdown comparison tables from run JSON files")
    p_s.add_argument("--dir", type=Path, required=True)
    p_s.add_argument("--out-md", type=Path, default=None)

    args = ap.parse_args(argv)
    dispatch = {
        "micro": cmd_micro,
        "dopamine": cmd_dopamine,
        "official": cmd_official,
        "input-latency": cmd_input_latency,
        "net-loopback": cmd_net_loopback,
        "summarize": cmd_summarize,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
