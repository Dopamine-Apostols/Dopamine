//! DopamineBH macOS Native Backend (Apple Silicon ARM64 & Intel x86_64)

use crate::ipc::{
    DOPAMINE_AUDIO_HDR_BYTES, DOPAMINE_AUDIO_OP_CALL, DOPAMINE_AUDIO_OP_DISPOSE,
    DOPAMINE_AUDIO_OP_LOAD, DOPAMINE_AUDIO_REP_BYTES,
};
use libc::{c_char, c_int, c_uint, c_void};
use std::ffi::{CStr, CString};
use std::ptr;
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicU64, Ordering};

// ---- Mach / Darwin FFI ----

#[repr(C)]
#[derive(Clone, Copy)]
struct MachTimebaseInfo {
    numer: u32,
    denom: u32,
}

#[repr(C)]
struct ThreadTimeConstraintPolicy {
    period: u32,
    computation: u32,
    constraint: u32,
    preemptible: i32,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct TimeValue {
    seconds: i32,
    microseconds: i32,
}

#[repr(C)]
struct ThreadBasicInfo {
    user_time: TimeValue,
    system_time: TimeValue,
    cpu_usage: i32,
    policy: i32,
    run_state: i32,
    flags: i32,
    suspend_count: i32,
    sleep_time: i32,
}

#[repr(C)]
struct HostCpuLoadInfo {
    cpu_ticks: [u32; 4], // USER=0, SYSTEM=1, IDLE=2, NICE=3
}

#[repr(C)]
struct TaskVmInfo {
    virtual_size: u64,
    region_count: i32,
    page_size: i32,
    resident_size: u64,
    resident_size_peak: u64,
    device: u64,
    device_peak: u64,
    internal: u64,
    internal_peak: u64,
    external: u64,
    external_peak: u64,
    reusable: u64,
    reusable_peak: u64,
    purgeable_volatile_pmap: u64,
    purgeable_volatile_resident: u64,
    purgeable_volatile_virtual: u64,
    compressed: u64,
    compressed_peak: u64,
    compressed_lifetime: u64,
    phys_footprint: u64,
    min_address: u64,
    max_address: u64,
    ledger_phys_footprint_peak: i64,
    ledger_purgeable_nonvolatile: i64,
    ledger_purgeable_novolatile_compressed: i64,
    ledger_purgeable_volatile: i64,
    ledger_purgeable_volatile_compressed: i64,
    ledger_tag_network_nonvolatile: i64,
    ledger_tag_network_nonvolatile_compressed: i64,
    ledger_tag_network_volatile: i64,
    ledger_tag_network_volatile_compressed: i64,
    ledger_tag_media_footprint: i64,
    ledger_tag_media_footprint_compressed: i64,
    ledger_tag_media_nofootprint: i64,
    ledger_tag_media_nofootprint_compressed: i64,
    ledger_tag_graphics_footprint: i64,
    ledger_tag_graphics_footprint_compressed: i64,
    ledger_tag_graphics_nofootprint: i64,
    ledger_tag_graphics_nofootprint_compressed: i64,
    ledger_tag_neural_footprint: i64,
    ledger_tag_neural_footprint_compressed: i64,
    ledger_tag_neural_nofootprint: i64,
    ledger_tag_neural_nofootprint_compressed: i64,
    limit_bytes_remaining: u64,
    decompressions: i32,
    ledger_swapins: i64,
    ledger_tag_neural_footprint_total: i64,
    ledger_tag_neural_footprint_total_compressed: i64,
}

const KERN_SUCCESS: i32 = 0;
const QOS_CLASS_USER_INTERACTIVE: u32 = 0x21;
const THREAD_TIME_CONSTRAINT_POLICY: u32 = 2;
const THREAD_TIME_CONSTRAINT_POLICY_COUNT: u32 = 4;
const THREAD_BASIC_INFO: u32 = 3;
const THREAD_BASIC_INFO_COUNT: u32 = 10;
const HOST_CPU_LOAD_INFO: i32 = 3;
const HOST_CPU_LOAD_INFO_COUNT: u32 = 4;
const TASK_VM_INFO: u32 = 22;
const SO_NET_SERVICE_TYPE: c_int = 0x1116;
const NET_SERVICE_TYPE_RV: c_int = 5;

#[link(name = "CoreFoundation", kind = "framework")]
#[link(name = "IOKit", kind = "framework")]
#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn mach_timebase_info(info: *mut MachTimebaseInfo) -> i32;
    fn mach_absolute_time() -> u64;
    fn mach_wait_until(deadline: u64) -> i32;
    fn mach_thread_self() -> u32;
    fn mach_host_self() -> u32;
    fn mach_task_self() -> u32;
    fn pthread_set_qos_class_self_np(qos_class: u32, relative_priority: c_int) -> c_int;
    fn thread_policy_set(thread: u32, flavor: u32, policy_info: *const c_void, count: u32) -> i32;
    fn thread_info(thread: u32, flavor: u32, info: *mut c_void, count: *mut u32) -> i32;
    fn host_statistics(host: u32, flavor: i32, info: *mut c_void, count: *mut u32) -> i32;
    fn task_info(task: u32, flavor: u32, info: *mut c_void, count: *mut u32) -> i32;
    fn backtrace(array: *mut *mut c_void, size: c_int) -> c_int;
    fn backtrace_symbols_fd(array: *const *mut c_void, size: c_int, fd: c_int);
    fn _NSGetExecutablePath(buf: *mut c_char, bufsize: *mut u32) -> c_int;

    fn CGMainDisplayID() -> u32;
    fn CGDisplayPixelsWide(display: u32) -> usize;
    fn CGDisplayPixelsHigh(display: u32) -> usize;

    fn IOServiceMatching(name: *const c_char) -> *mut c_void;
    fn IOServiceGetMatchingServices(main_port: u32, matching: *mut c_void, existing: *mut u32) -> i32;
    fn IOIteratorNext(iterator: u32) -> u32;
    fn IOObjectRelease(object: u32) -> i32;
    fn IORegistryEntryCreateCFProperty(
        entry: u32,
        key: *const c_void,
        allocator: *const c_void,
        options: u32,
    ) -> *const c_void;

    fn CFStringCreateWithCString(
        alloc: *const c_void,
        c_str: *const c_char,
        encoding: u32,
    ) -> *const c_void;
    fn CFRelease(cf: *const c_void);
    fn CFGetTypeID(cf: *const c_void) -> usize;
    fn CFDictionaryGetTypeID() -> usize;
    fn CFNumberGetTypeID() -> usize;
    fn CFDictionaryGetValue(dict: *const c_void, key: *const c_void) -> *const c_void;
    fn CFNumberGetValue(number: *const c_void, the_type: isize, value_ptr: *mut c_void) -> u8;
}

const K_CF_STRING_ENCODING_UTF8: u32 = 0x0800_0100;
const K_CF_NUMBER_DOUBLE_TYPE: isize = 13;

static TIMEBASE_NUMER: AtomicU64 = AtomicU64::new(0);
static TIMEBASE_DENOM: AtomicU64 = AtomicU64::new(0);

#[inline]
fn timebase() -> (u64, u64) {
    let d = TIMEBASE_DENOM.load(Ordering::Relaxed);
    if d != 0 {
        return (TIMEBASE_NUMER.load(Ordering::Relaxed), d);
    }
    let mut tb = MachTimebaseInfo { numer: 1, denom: 1 };
    unsafe { mach_timebase_info(&mut tb) };
    TIMEBASE_NUMER.store(tb.numer as u64, Ordering::Relaxed);
    TIMEBASE_DENOM.store(tb.denom as u64, Ordering::Relaxed);
    (tb.numer as u64, tb.denom as u64)
}

#[inline]
fn ns_to_mach(ns: u64) -> u64 {
    let (numer, denom) = timebase();
    ((ns as u128 * denom as u128) / numer as u128) as u64
}

pub fn now_ns() -> u64 {
    let (numer, denom) = timebase();
    let t = unsafe { mach_absolute_time() };
    ((t as u128 * numer as u128) / denom as u128) as u64
}

pub fn sleep_until_ns(sleep_target_ns: u64, _now_ns: u64) {
    unsafe { mach_wait_until(ns_to_mach(sleep_target_ns)) };
}

pub fn default_overshoot_ns() -> f64 {
    1_800_000.0
}

extern "C" fn macos_crash_handler(sig: c_int) {
    unsafe {
        let mut frames = [ptr::null_mut::<c_void>(); 32];
        let n = backtrace(frames.as_mut_ptr(), 32);
        let msg = b"\n=== DOPAMINE CRASH ===\n";
        libc::write(libc::STDERR_FILENO, msg.as_ptr() as *const c_void, msg.len());
        backtrace_symbols_fd(frames.as_ptr(), n, libc::STDERR_FILENO);
        libc::_exit(128 + sig);
    }
}

static INSTALLED_SIG: AtomicBool = AtomicBool::new(false);

pub fn boost_thread(realtime_hint: bool) -> bool {
    if !INSTALLED_SIG.swap(true, Ordering::Relaxed) {
        unsafe {
            let h = macos_crash_handler as *const () as usize;
            libc::signal(libc::SIGSEGV, h);
            libc::signal(libc::SIGBUS, h);
            libc::signal(libc::SIGILL, h);
            libc::signal(libc::SIGABRT, h);
        }
    }
    let rc = unsafe { pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0) };
    if realtime_hint {
        let policy = ThreadTimeConstraintPolicy {
            period: ns_to_mach(4_166_667) as u32,
            computation: ns_to_mach(1_500_000) as u32,
            constraint: ns_to_mach(3_500_000) as u32,
            preemptible: 1,
        };
        unsafe {
            thread_policy_set(
                mach_thread_self(),
                THREAD_TIME_CONSTRAINT_POLICY,
                &policy as *const _ as *const c_void,
                THREAD_TIME_CONSTRAINT_POLICY_COUNT,
            );
        }
    }
    rc == 0
}

pub fn tune_socket_extra(fd: c_int) -> c_int {
    let svc: c_int = NET_SERVICE_TYPE_RV;
    let ok = unsafe {
        libc::setsockopt(
            fd,
            libc::SOL_SOCKET,
            SO_NET_SERVICE_TYPE,
            &svc as *const c_int as *const c_void,
            std::mem::size_of::<c_int>() as libc::socklen_t,
        )
    };
    if ok == 0 { 16 } else { 0 }
}

pub fn arch_tag() -> c_int {
    #[cfg(target_arch = "aarch64")]
    {
        1
    }
    #[cfg(not(target_arch = "aarch64"))]
    {
        2
    }
}

static PREV_CPU_BUSY: AtomicU64 = AtomicU64::new(0);
static PREV_CPU_TOTAL: AtomicU64 = AtomicU64::new(0);
static HAS_PREV_CPU: AtomicBool = AtomicBool::new(false);

pub fn cpu_percent() -> f64 {
    let mut info = HostCpuLoadInfo { cpu_ticks: [0; 4] };
    let mut count = HOST_CPU_LOAD_INFO_COUNT;
    let kr = unsafe {
        host_statistics(
            mach_host_self(),
            HOST_CPU_LOAD_INFO,
            &mut info as *mut _ as *mut c_void,
            &mut count,
        )
    };
    if kr != KERN_SUCCESS {
        return -1.0;
    }
    let busy = info.cpu_ticks[0] as u64 + info.cpu_ticks[1] as u64 + info.cpu_ticks[3] as u64;
    let total = busy + info.cpu_ticks[2] as u64;
    if !HAS_PREV_CPU.swap(true, Ordering::Relaxed) {
        PREV_CPU_BUSY.store(busy, Ordering::Relaxed);
        PREV_CPU_TOTAL.store(total, Ordering::Relaxed);
        return 0.0;
    }
    let prev_busy = PREV_CPU_BUSY.swap(busy, Ordering::Relaxed);
    let prev_total = PREV_CPU_TOTAL.swap(total, Ordering::Relaxed);
    let d_busy = busy.saturating_sub(prev_busy);
    let d_total = total.saturating_sub(prev_total);
    if d_total == 0 {
        return 0.0;
    }
    ((d_busy as f64) * 100.0 / (d_total as f64)).min(100.0)
}

pub fn gpu_percent() -> f64 {
    unsafe {
        let matching = IOServiceMatching(b"IOAccelerator\0".as_ptr() as *const c_char);
        if matching.is_null() {
            return -1.0;
        }
        let mut iter: u32 = 0;
        if IOServiceGetMatchingServices(0, matching, &mut iter) != KERN_SUCCESS {
            return -1.0;
        }
        let k_perf = CFStringCreateWithCString(
            ptr::null(),
            b"PerformanceStatistics\0".as_ptr() as *const c_char,
            K_CF_STRING_ENCODING_UTF8,
        );
        let k_dev = CFStringCreateWithCString(
            ptr::null(),
            b"Device Utilization %\0".as_ptr() as *const c_char,
            K_CF_STRING_ENCODING_UTF8,
        );
        let k_ren = CFStringCreateWithCString(
            ptr::null(),
            b"Renderer Utilization %\0".as_ptr() as *const c_char,
            K_CF_STRING_ENCODING_UTF8,
        );
        let mut result = -1.0f64;
        loop {
            let svc = IOIteratorNext(iter);
            if svc == 0 {
                break;
            }
            let stats = IORegistryEntryCreateCFProperty(svc, k_perf, ptr::null(), 0);
            if !stats.is_null() && CFGetTypeID(stats) == CFDictionaryGetTypeID() {
                let mut val = CFDictionaryGetValue(stats, k_dev);
                if val.is_null() {
                    val = CFDictionaryGetValue(stats, k_ren);
                }
                if !val.is_null() && CFGetTypeID(val) == CFNumberGetTypeID() {
                    let mut pct = -1.0f64;
                    if CFNumberGetValue(val, K_CF_NUMBER_DOUBLE_TYPE, &mut pct as *mut f64 as *mut c_void) != 0
                        && pct >= 0.0
                    {
                        result = pct.min(100.0);
                    }
                }
            }
            if !stats.is_null() {
                CFRelease(stats);
            }
            IOObjectRelease(svc);
            if result >= 0.0 {
                break;
            }
        }
        if !k_perf.is_null() { CFRelease(k_perf); }
        if !k_dev.is_null() { CFRelease(k_dev); }
        if !k_ren.is_null() { CFRelease(k_ren); }
        IOObjectRelease(iter);
        result
    }
}

pub fn memory_mb() -> f64 {
    unsafe {
        let mut vm: TaskVmInfo = std::mem::zeroed();
        let mut count = (std::mem::size_of::<TaskVmInfo>() / std::mem::size_of::<u32>()) as u32;
        if task_info(mach_task_self(), TASK_VM_INFO, &mut vm as *mut _ as *mut c_void, &mut count) == KERN_SUCCESS {
            if vm.phys_footprint > 0 {
                return vm.phys_footprint as f64 / (1024.0 * 1024.0);
            }
            if vm.resident_size > 0 {
                return vm.resident_size as f64 / (1024.0 * 1024.0);
            }
        }
    }
    -1.0
}

// ---- Dynamic Loading & SteamAir Safety Probe ----

pub unsafe fn dlopen(path: *const c_char, global_symbols: bool) -> *mut c_void {
    let flags = libc::RTLD_NOW | if global_symbols { libc::RTLD_GLOBAL } else { libc::RTLD_LOCAL };
    libc::dlopen(path, flags)
}

pub unsafe fn dlsym(module: *mut c_void, symbol: *const c_char) -> *mut c_void {
    libc::dlsym(module, symbol)
}

pub unsafe fn dlerror() -> &'static str {
    let e = libc::dlerror();
    if e.is_null() {
        "dlopen failed"
    } else {
        CStr::from_ptr(e).to_str().unwrap_or("dlopen failed")
    }
}

unsafe fn lookup_steam_sym(module: *mut c_void, name: &[u8]) -> *mut c_void {
    let mut sym = if !module.is_null() {
        libc::dlsym(module, name.as_ptr() as *const c_char)
    } else {
        ptr::null_mut()
    };
    if sym.is_null() {
        sym = libc::dlsym(libc::RTLD_DEFAULT, name.as_ptr() as *const c_char);
    }
    sym
}

pub unsafe fn ane_post_init(module: *mut c_void, path: &str) -> bool {
    if !path.contains("SteamAir") {
        return true;
    }
    type SteamHandleFn = unsafe extern "C" fn() -> i32;
    type SteamIfaceFn = unsafe extern "C" fn() -> *mut c_void;
    type SteamBoolFn = unsafe extern "C" fn() -> bool;

    let get_user = lookup_steam_sym(module, b"SteamAPI_GetHSteamUser\0");
    let get_pipe = lookup_steam_sym(module, b"SteamAPI_GetHSteamPipe\0");
    let get_apps_v8 = lookup_steam_sym(module, b"SteamAPI_SteamApps_v008\0");
    let get_apps_legacy = lookup_steam_sym(module, b"SteamApps\0");
    let get_user_legacy = lookup_steam_sym(module, b"SteamUser\0");
    let is_running = lookup_steam_sym(module, b"SteamAPI_IsSteamRunning\0");

    let mut ok = true;
    if !get_user.is_null() && std::mem::transmute::<*mut c_void, SteamHandleFn>(get_user)() == 0 {
        ok = false;
    }
    if !get_pipe.is_null() && std::mem::transmute::<*mut c_void, SteamHandleFn>(get_pipe)() == 0 {
        ok = false;
    }
    if !get_apps_v8.is_null() && std::mem::transmute::<*mut c_void, SteamIfaceFn>(get_apps_v8)().is_null() {
        ok = false;
    }
    if !get_apps_legacy.is_null() && std::mem::transmute::<*mut c_void, SteamIfaceFn>(get_apps_legacy)().is_null() {
        ok = false;
    }
    if !get_user_legacy.is_null() && std::mem::transmute::<*mut c_void, SteamIfaceFn>(get_user_legacy)().is_null() {
        ok = false;
    }
    if !is_running.is_null() && !std::mem::transmute::<*mut c_void, SteamBoolFn>(is_running)() {
        ok = false;
    }
    if !ok {
        eprintln!("dopamine: SteamAPI_Init did not establish a live Steam session; falling back to offline Steam stub");
    }
    ok
}

// ---- Pipe IPC to x86_64 Rosetta Wwise Audio Helper ----

static AUDIO_PID: AtomicI32 = AtomicI32::new(-1);
static AUDIO_WFD: AtomicI32 = AtomicI32::new(-1);
static AUDIO_RFD: AtomicI32 = AtomicI32::new(-1);
static AUDIO_IPC_COUNT: AtomicI32 = AtomicI32::new(0);
static AUDIO_ATEXIT_REGISTERED: AtomicBool = AtomicBool::new(false);

fn audio_close_handles() {
    let w = AUDIO_WFD.swap(-1, Ordering::Relaxed);
    let r = AUDIO_RFD.swap(-1, Ordering::Relaxed);
    unsafe {
        if w >= 0 {
            libc::close(w);
        }
        if r >= 0 && r != w {
            libc::close(r);
        }
    }
}

fn pipe_write_all(fd: c_int, buf: &[u8]) -> bool {
    let mut sent = 0usize;
    while sent < buf.len() {
        let w = unsafe { libc::write(fd, buf.as_ptr().add(sent) as *const c_void, buf.len() - sent) };
        if w <= 0 {
            if w < 0 && std::io::Error::last_os_error().raw_os_error() == Some(libc::EINTR) {
                continue;
            }
            return false;
        }
        sent += w as usize;
    }
    true
}

fn pipe_read_all_timeout(fd: c_int, buf: &mut [u8], timeout_ms: c_int) -> bool {
    let mut got = 0usize;
    while got < buf.len() {
        if timeout_ms > 0 {
            let mut pfd = libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            };
            let pr = unsafe { libc::poll(&mut pfd, 1, timeout_ms) };
            if pr < 0 {
                if std::io::Error::last_os_error().raw_os_error() == Some(libc::EINTR) {
                    continue;
                }
                return false;
            }
            if pr == 0 {
                return false;
            }
        }
        let r = unsafe { libc::read(fd, buf.as_mut_ptr().add(got) as *mut c_void, buf.len() - got) };
        if r <= 0 {
            if r < 0 && std::io::Error::last_os_error().raw_os_error() == Some(libc::EINTR) {
                continue;
            }
            return false;
        }
        got += r as usize;
    }
    true
}

fn audio_send_timeout(
    op: u8,
    sync: u8,
    name: &str,
    payload: &[u8],
    timeout_ms: c_int,
) -> Option<(i32, f64)> {
    let wfd = AUDIO_WFD.load(Ordering::Relaxed);
    let rfd = AUDIO_RFD.load(Ordering::Relaxed);
    if wfd < 0 {
        return None;
    }
    let name_bytes = name.as_bytes();
    let name_len = name_bytes.len() as u16;
    let payload_len = payload.len() as u32;
    let mut hdr = [0u8; DOPAMINE_AUDIO_HDR_BYTES];
    hdr[0] = op;
    hdr[1] = sync;
    hdr[2..4].copy_from_slice(&name_len.to_ne_bytes());
    hdr[4..8].copy_from_slice(&payload_len.to_ne_bytes());
    if !pipe_write_all(wfd, &hdr) {
        return None;
    }
    if !name_bytes.is_empty() && !pipe_write_all(wfd, name_bytes) {
        return None;
    }
    if !payload.is_empty() && !pipe_write_all(wfd, payload) {
        return None;
    }
    if sync != 0 {
        let mut rep = [0u8; DOPAMINE_AUDIO_REP_BYTES];
        if !pipe_read_all_timeout(rfd, &mut rep, timeout_ms) {
            return None;
        }
        let st = i32::from_ne_bytes(rep[0..4].try_into().unwrap());
        let res = f64::from_ne_bytes(rep[4..12].try_into().unwrap());
        Some((st, res))
    } else {
        Some((0, 1.0))
    }
}

extern "C" fn macos_audio_atexit() {
    audio_helper_shutdown();
}

pub fn audio_helper_shutdown() {
    if AUDIO_WFD.load(Ordering::Relaxed) >= 0 {
        let _ = audio_send_timeout(DOPAMINE_AUDIO_OP_DISPOSE, 1, "", &[], 2000);
        audio_close_handles();
    }
    let pid = AUDIO_PID.swap(-1, Ordering::Relaxed);
    if pid > 0 {
        let mut waited = false;
        for _ in 0..50 {
            if unsafe { libc::waitpid(pid, ptr::null_mut(), libc::WNOHANG) } == pid {
                waited = true;
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        if !waited {
            unsafe { libc::kill(pid, libc::SIGTERM) };
            for _ in 0..20 {
                if unsafe { libc::waitpid(pid, ptr::null_mut(), libc::WNOHANG) } == pid {
                    waited = true;
                    break;
                }
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
        }
        if !waited {
            unsafe {
                libc::kill(pid, libc::SIGKILL);
                libc::waitpid(pid, ptr::null_mut(), 0);
            }
        }
    }
    AUDIO_IPC_COUNT.store(0, Ordering::Relaxed);
}

pub fn audio_helper_start(ext_path: &str, initializer: &str, finalizer: &str) -> c_int {
    let helper_path = if let Ok(p) = std::env::var("DOPAMINE_AUDIO_HELPER") {
        if !p.is_empty() { Some(p) } else { None }
    } else {
        let mut buf = [0u8; 1024];
        let mut sz = buf.len() as u32;
        if unsafe { _NSGetExecutablePath(buf.as_mut_ptr() as *mut c_char, &mut sz) } == 0 {
            let exe = unsafe { CStr::from_ptr(buf.as_ptr() as *const c_char) }
                .to_string_lossy()
                .into_owned();
            std::path::Path::new(&exe)
                .parent()
                .map(|d| d.join("dopamine-audio-helper").to_string_lossy().into_owned())
        } else {
            None
        }
    };
    let Some(helper_path) = helper_path else {
        return -10;
    };
    let Ok(c_helper) = CString::new(helper_path) else {
        return -10;
    };
    if unsafe { libc::access(c_helper.as_ptr(), libc::X_OK) } != 0 {
        return -10;
    }

    unsafe { libc::signal(libc::SIGPIPE, libc::SIG_IGN) };
    let mut to_child = [-1 as c_int; 2];
    let mut from_child = [-1 as c_int; 2];
    if unsafe { libc::pipe(to_child.as_mut_ptr()) } != 0 {
        return -11;
    }
    if unsafe { libc::pipe(from_child.as_mut_ptr()) } != 0 {
        unsafe {
            libc::close(to_child[0]);
            libc::close(to_child[1]);
        }
        return -11;
    }

    let pid = unsafe { libc::fork() };
    if pid < 0 {
        unsafe {
            libc::close(to_child[0]);
            libc::close(to_child[1]);
            libc::close(from_child[0]);
            libc::close(from_child[1]);
        }
        return -12;
    }
    if pid == 0 {
        unsafe {
            libc::dup2(to_child[0], libc::STDIN_FILENO);
            libc::dup2(from_child[1], libc::STDOUT_FILENO);
            libc::close(to_child[0]);
            libc::close(to_child[1]);
            libc::close(from_child[0]);
            libc::close(from_child[1]);
            libc::execl(c_helper.as_ptr(), c_helper.as_ptr(), ptr::null::<c_char>());
            libc::_exit(127);
        }
    }
    unsafe {
        libc::close(to_child[0]);
        libc::close(from_child[1]);
        libc::fcntl(to_child[1], libc::F_SETFD, libc::FD_CLOEXEC);
        libc::fcntl(from_child[0], libc::F_SETFD, libc::FD_CLOEXEC);
    }
    AUDIO_PID.store(pid, Ordering::Relaxed);
    AUDIO_WFD.store(to_child[1], Ordering::Relaxed);
    AUDIO_RFD.store(from_child[0], Ordering::Relaxed);

    if !AUDIO_ATEXIT_REGISTERED.swap(true, Ordering::Relaxed) {
        unsafe { libc::atexit(macos_audio_atexit) };
    }

    let mut payload = Vec::with_capacity(initializer.len() + finalizer.len() + 2);
    payload.extend_from_slice(initializer.as_bytes());
    payload.push(0);
    payload.extend_from_slice(finalizer.as_bytes());
    payload.push(0);

    match audio_send_timeout(DOPAMINE_AUDIO_OP_LOAD, 1, ext_path, &payload, 15000) {
        Some((0, cnt)) => {
            AUDIO_IPC_COUNT.store(cnt as i32, Ordering::Relaxed);
            0
        }
        Some((st, _)) => {
            audio_helper_shutdown();
            if st != 0 { st } else { -13 }
        }
        None => {
            audio_helper_shutdown();
            -13
        }
    }
}

pub fn audio_helper_active() -> bool {
    AUDIO_WFD.load(Ordering::Relaxed) >= 0
}

pub fn audio_helper_function_count() -> c_int {
    AUDIO_IPC_COUNT.load(Ordering::Relaxed)
}

pub fn audio_helper_call(fn_name: &str, sync: u8, args: &[u8]) -> Option<(i32, f64)> {
    let res = audio_send_timeout(DOPAMINE_AUDIO_OP_CALL, sync, fn_name, args, 15000);
    if res.is_none() {
        audio_close_handles();
    }
    res
}

// ---- macOS Desktop / Process Queries ----

pub fn shell_open(path: &str) -> c_int {
    let Ok(c_path) = CString::new(path) else {
        return 0;
    };
    let pid = unsafe { libc::fork() };
    if pid == 0 {
        unsafe {
            libc::execlp(
                b"open\0".as_ptr() as *const c_char,
                b"open\0".as_ptr() as *const c_char,
                c_path.as_ptr(),
                ptr::null::<c_char>(),
            );
            libc::_exit(127);
        }
    }
    if pid > 0 { 33 } else { 0 }
}

pub fn thread_user_ms() -> f64 {
    unsafe {
        let mut info: ThreadBasicInfo = std::mem::zeroed();
        let mut count = THREAD_BASIC_INFO_COUNT;
        if thread_info(mach_thread_self(), THREAD_BASIC_INFO, &mut info as *mut _ as *mut c_void, &mut count) == KERN_SUCCESS {
            return info.user_time.seconds as f64 * 1000.0 + info.user_time.microseconds as f64 * 0.001;
        }
    }
    0.0
}

pub fn thread_kernel_ms() -> f64 {
    unsafe {
        let mut info: ThreadBasicInfo = std::mem::zeroed();
        let mut count = THREAD_BASIC_INFO_COUNT;
        if thread_info(mach_thread_self(), THREAD_BASIC_INFO, &mut info as *mut _ as *mut c_void, &mut count) == KERN_SUCCESS {
            return info.system_time.seconds as f64 * 1000.0 + info.system_time.microseconds as f64 * 0.001;
        }
    }
    0.0
}

pub fn page_faults() -> c_int {
    unsafe {
        let mut ru: libc::rusage = std::mem::zeroed();
        if libc::getrusage(libc::RUSAGE_SELF, &mut ru) == 0 {
            (ru.ru_minflt + ru.ru_majflt) as c_int
        } else {
            0
        }
    }
}

pub fn gpu_adapter_name() -> &'static str {
    "Apple Silicon GPU (OpenGL/Metal)"
}

pub fn screen_width() -> c_int {
    unsafe { CGDisplayPixelsWide(CGMainDisplayID()) as c_int }
}

pub fn screen_height() -> c_int {
    unsafe { CGDisplayPixelsHigh(CGMainDisplayID()) as c_int }
}

pub fn documents_dir() -> Option<String> {
    std::env::var("HOME").ok().map(|h| format!("{h}/Documents"))
}

// Keep c_uint import used cleanly
const _: c_uint = 0;
