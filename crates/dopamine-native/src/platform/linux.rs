//! DopamineBH Linux Native Backend (x86_64 & ARM64, clock_nanosleep, loopback TCP Wine64 helper)

use crate::ipc::{
    DOPAMINE_AUDIO_HDR_BYTES, DOPAMINE_AUDIO_OP_CALL, DOPAMINE_AUDIO_OP_DISPOSE,
    DOPAMINE_AUDIO_OP_LOAD, DOPAMINE_AUDIO_REP_BYTES,
};
use libc::{c_char, c_int, c_void};
use std::ffi::{CStr, CString};
use std::fs;
use std::ptr;
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicU64, Ordering};

pub fn now_ns() -> u64 {
    let mut ts = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut ts) };
    (ts.tv_sec as u64) * 1_000_000_000 + (ts.tv_nsec as u64)
}

pub fn sleep_until_ns(sleep_target_ns: u64, _now_ns: u64) {
    let ts = libc::timespec {
        tv_sec: (sleep_target_ns / 1_000_000_000) as libc::time_t,
        tv_nsec: (sleep_target_ns % 1_000_000_000) as libc::c_long,
    };
    unsafe { libc::clock_nanosleep(libc::CLOCK_MONOTONIC, libc::TIMER_ABSTIME, &ts, ptr::null_mut()) };
}

pub fn default_overshoot_ns() -> f64 {
    1_000_000.0
}

pub fn boost_thread(_realtime_hint: bool) -> bool {
    true
}

pub fn tune_socket_extra(_fd: c_int) -> c_int {
    0
}

pub fn arch_tag() -> c_int {
    #[cfg(target_arch = "aarch64")]
    {
        4
    }
    #[cfg(not(target_arch = "aarch64"))]
    {
        5
    }
}

static PREV_CPU_BUSY: AtomicU64 = AtomicU64::new(0);
static PREV_CPU_TOTAL: AtomicU64 = AtomicU64::new(0);
static HAS_PREV_CPU: AtomicBool = AtomicBool::new(false);

pub fn cpu_percent() -> f64 {
    let Ok(text) = fs::read_to_string("/proc/stat") else {
        return -1.0;
    };
    let Some(first) = text.lines().next() else {
        return -1.0;
    };
    let nums: Vec<u64> = first
        .split_whitespace()
        .skip(1)
        .filter_map(|s| s.parse().ok())
        .collect();
    if nums.len() < 4 {
        return -1.0;
    }
    let user = nums[0];
    let nice = nums[1];
    let sys = nums[2];
    let idle = nums[3];
    let iowait = *nums.get(4).unwrap_or(&0);
    let irq = *nums.get(5).unwrap_or(&0);
    let softirq = *nums.get(6).unwrap_or(&0);
    let steal = *nums.get(7).unwrap_or(&0);
    let busy = user + nice + sys + irq + softirq + steal;
    let total = busy + idle + iowait;
    if !HAS_PREV_CPU.swap(true, Ordering::Relaxed) {
        PREV_CPU_BUSY.store(busy, Ordering::Relaxed);
        PREV_CPU_TOTAL.store(total, Ordering::Relaxed);
        return 0.0;
    }
    let d_busy = busy.saturating_sub(PREV_CPU_BUSY.swap(busy, Ordering::Relaxed));
    let d_total = total.saturating_sub(PREV_CPU_TOTAL.swap(total, Ordering::Relaxed));
    if d_total == 0 {
        return 0.0;
    }
    ((d_busy as f64) * 100.0 / (d_total as f64)).min(100.0)
}

pub fn gpu_percent() -> f64 {
    for card in 0..4 {
        let p = format!("/sys/class/drm/card{card}/device/gpu_busy_percent");
        if let Ok(s) = fs::read_to_string(&p) {
            if let Ok(pct) = s.trim().parse::<i32>() {
                if (0..=100).contains(&pct) {
                    return pct as f64;
                }
            }
        }
    }
    -1.0
}

pub fn memory_mb() -> f64 {
    let Ok(s) = fs::read_to_string("/proc/self/statm") else {
        return -1.0;
    };
    let mut parts = s.split_whitespace();
    let _size = parts.next();
    let Some(rss_pages) = parts.next().and_then(|v| v.parse::<u64>().ok()) else {
        return -1.0;
    };
    let ps = unsafe { libc::sysconf(libc::_SC_PAGESIZE) }.max(4096) as f64;
    (rss_pages as f64 * ps) / (1024.0 * 1024.0)
}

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

pub unsafe fn ane_post_init(_module: *mut c_void, _path: &str) -> bool {
    true
}

// ---- Loopback TCP IPC to Headless Winelib Wine64 Audio Helper ----

static AUDIO_PID: AtomicI32 = AtomicI32::new(-1);
static AUDIO_FD: AtomicI32 = AtomicI32::new(-1);
static AUDIO_IPC_COUNT: AtomicI32 = AtomicI32::new(0);
static AUDIO_ATEXIT_REGISTERED: AtomicBool = AtomicBool::new(false);

fn audio_close_handle() {
    let fd = AUDIO_FD.swap(-1, Ordering::Relaxed);
    if fd >= 0 {
        unsafe { libc::close(fd) };
    }
}

fn sock_write_all(fd: c_int, buf: &[u8]) -> bool {
    let mut sent = 0usize;
    while sent < buf.len() {
        let w = unsafe { libc::send(fd, buf.as_ptr().add(sent) as *const c_void, buf.len() - sent, libc::MSG_NOSIGNAL) };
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

fn sock_read_all_timeout(fd: c_int, buf: &mut [u8], timeout_ms: c_int) -> bool {
    let mut got = 0usize;
    while got < buf.len() {
        if timeout_ms > 0 {
            let mut pfd = libc::pollfd { fd, events: libc::POLLIN, revents: 0 };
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

fn audio_send_timeout(op: u8, sync: u8, name: &str, payload: &[u8], timeout_ms: c_int) -> Option<(i32, f64)> {
    let fd = AUDIO_FD.load(Ordering::Relaxed);
    if fd < 0 {
        return None;
    }
    let name_bytes = name.as_bytes();
    let mut hdr = [0u8; DOPAMINE_AUDIO_HDR_BYTES];
    hdr[0] = op;
    hdr[1] = sync;
    hdr[2..4].copy_from_slice(&(name_bytes.len() as u16).to_ne_bytes());
    hdr[4..8].copy_from_slice(&(payload.len() as u32).to_ne_bytes());
    if !sock_write_all(fd, &hdr) { return None; }
    if !name_bytes.is_empty() && !sock_write_all(fd, name_bytes) { return None; }
    if !payload.is_empty() && !sock_write_all(fd, payload) { return None; }
    if sync != 0 {
        let mut rep = [0u8; DOPAMINE_AUDIO_REP_BYTES];
        if !sock_read_all_timeout(fd, &mut rep, timeout_ms) { return None; }
        let st = i32::from_ne_bytes(rep[0..4].try_into().unwrap());
        let res = f64::from_ne_bytes(rep[4..12].try_into().unwrap());
        Some((st, res))
    } else {
        Some((0, 1.0))
    }
}

extern "C" fn linux_audio_atexit() {
    audio_helper_shutdown();
}

pub fn audio_helper_shutdown() {
    if AUDIO_FD.load(Ordering::Relaxed) >= 0 {
        let _ = audio_send_timeout(DOPAMINE_AUDIO_OP_DISPOSE, 1, "", &[], 2000);
        audio_close_handle();
    }
    let pid = AUDIO_PID.swap(-1, Ordering::Relaxed);
    if pid > 0 {
        let mut waited = false;
        for _ in 0..100 {
            if unsafe { libc::waitpid(pid, ptr::null_mut(), libc::WNOHANG) } == pid {
                waited = true;
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        if !waited {
            unsafe { libc::kill(pid, libc::SIGTERM) };
            for _ in 0..25 {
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
    let helper_path = std::env::var("DOPAMINE_AUDIO_HELPER")
        .ok()
        .filter(|s| !s.is_empty())
        .or_else(|| {
            std::env::current_exe()
                .ok()
                .and_then(|p| p.parent().map(|d| d.join("dopamine-audio-helper").to_string_lossy().into_owned()))
        });
    let Some(helper_path) = helper_path else { return -10 };
    let Ok(c_helper) = CString::new(helper_path) else { return -10 };
    if unsafe { libc::access(c_helper.as_ptr(), libc::X_OK) } != 0 { return -10; }

    let lfd = unsafe { libc::socket(libc::AF_INET, libc::SOCK_STREAM, 0) };
    if lfd < 0 { return -11; }
    let one: c_int = 1;
    unsafe {
        libc::setsockopt(lfd, libc::SOL_SOCKET, libc::SO_REUSEADDR, &one as *const _ as *const c_void, 4);
    }
    let mut addr: libc::sockaddr_in = unsafe { std::mem::zeroed() };
    addr.sin_family = libc::AF_INET as libc::sa_family_t;
    addr.sin_addr.s_addr = libc::INADDR_LOOPBACK.to_be();
    addr.sin_port = 0;
    if unsafe {
        libc::bind(lfd, &addr as *const _ as *const libc::sockaddr, std::mem::size_of::<libc::sockaddr_in>() as u32) != 0
            || libc::listen(lfd, 1) != 0
    } {
        unsafe { libc::close(lfd) };
        return -11;
    }
    let mut alen = std::mem::size_of::<libc::sockaddr_in>() as u32;
    if unsafe { libc::getsockname(lfd, &mut addr as *mut _ as *mut libc::sockaddr, &mut alen) } != 0 {
        unsafe { libc::close(lfd) };
        return -11;
    }
    let port_str = CString::new(u16::from_be(addr.sin_port).to_string()).unwrap();

    let pid = unsafe { libc::fork() };
    if pid < 0 {
        unsafe { libc::close(lfd) };
        return -12;
    }
    if pid == 0 {
        unsafe {
            libc::close(lfd);
            let devnull = libc::open(b"/dev/null\0".as_ptr() as *const c_char, libc::O_RDWR);
            if devnull >= 0 {
                libc::dup2(devnull, libc::STDIN_FILENO);
                libc::dup2(devnull, libc::STDOUT_FILENO);
                if devnull > libc::STDERR_FILENO { libc::close(devnull); }
            }
            libc::execl(
                c_helper.as_ptr(),
                c_helper.as_ptr(),
                b"--tcp\0".as_ptr() as *const c_char,
                port_str.as_ptr(),
                ptr::null::<c_char>(),
            );
            libc::_exit(127);
        }
    }

    let mut conn_fd = -1;
    let mut child_pid = pid;
    for _ in 0..250 {
        let mut pfd = libc::pollfd { fd: lfd, events: libc::POLLIN, revents: 0 };
        let pr = unsafe { libc::poll(&mut pfd, 1, 100) };
        if pr > 0 && (pfd.revents & libc::POLLIN) != 0 {
            conn_fd = unsafe { libc::accept(lfd, ptr::null_mut(), ptr::null_mut()) };
            break;
        }
        let mut wst = 0;
        if unsafe { libc::waitpid(child_pid, &mut wst, libc::WNOHANG) } == child_pid {
            child_pid = -1;
            break;
        }
    }
    unsafe { libc::close(lfd) };
    if conn_fd < 0 {
        if child_pid > 0 {
            unsafe {
                libc::kill(child_pid, libc::SIGTERM);
                libc::waitpid(child_pid, ptr::null_mut(), 0);
            }
        }
        return -13;
    }
    unsafe {
        libc::setsockopt(conn_fd, libc::IPPROTO_TCP, libc::TCP_NODELAY, &one as *const _ as *const c_void, 4);
        libc::fcntl(conn_fd, libc::F_SETFD, libc::FD_CLOEXEC);
    }
    AUDIO_PID.store(child_pid, Ordering::Relaxed);
    AUDIO_FD.store(conn_fd, Ordering::Relaxed);
    if !AUDIO_ATEXIT_REGISTERED.swap(true, Ordering::Relaxed) {
        unsafe { libc::atexit(linux_audio_atexit) };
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

pub fn audio_helper_active() -> bool { AUDIO_FD.load(Ordering::Relaxed) >= 0 }
pub fn audio_helper_function_count() -> c_int { AUDIO_IPC_COUNT.load(Ordering::Relaxed) }
pub fn audio_helper_call(fn_name: &str, sync: u8, args: &[u8]) -> Option<(i32, f64)> {
    let res = audio_send_timeout(DOPAMINE_AUDIO_OP_CALL, sync, fn_name, args, 15000);
    if res.is_none() { audio_close_handle(); }
    res
}

pub fn shell_open(path: &str) -> c_int {
    let Ok(c_path) = CString::new(path) else { return 0 };
    let pid = unsafe { libc::fork() };
    if pid == 0 {
        unsafe {
            libc::execlp(b"xdg-open\0".as_ptr() as *const c_char, b"xdg-open\0".as_ptr() as *const c_char, c_path.as_ptr(), ptr::null::<c_char>());
            libc::_exit(127);
        }
    }
    if pid > 0 { 33 } else { 0 }
}

pub fn thread_user_ms() -> f64 {
    let mut ru: libc::rusage = unsafe { std::mem::zeroed() };
    if unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut ru) } == 0 {
        ru.ru_utime.tv_sec as f64 * 1000.0 + ru.ru_utime.tv_usec as f64 * 0.001
    } else { 0.0 }
}

pub fn thread_kernel_ms() -> f64 {
    let mut ru: libc::rusage = unsafe { std::mem::zeroed() };
    if unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut ru) } == 0 {
        ru.ru_stime.tv_sec as f64 * 1000.0 + ru.ru_stime.tv_usec as f64 * 0.001
    } else { 0.0 }
}

pub fn page_faults() -> c_int {
    let mut ru: libc::rusage = unsafe { std::mem::zeroed() };
    if unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut ru) } == 0 {
        (ru.ru_minflt + ru.ru_majflt) as c_int
    } else { 0 }
}

pub fn gpu_adapter_name() -> &'static str { "Native Linux GPU (OpenGL)" }
pub fn screen_width() -> c_int { 1920 }
pub fn screen_height() -> c_int { 1080 }
pub fn documents_dir() -> Option<String> { std::env::var("HOME").ok().map(|h| format!("{h}/Documents")) }
