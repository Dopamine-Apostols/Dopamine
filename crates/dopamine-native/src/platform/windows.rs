//! DopamineBH Windows Native Backend (x86_64)

use libc::{c_char, c_int, c_void};
use std::ptr;
use std::sync::OnceLock;
use std::time::{Duration, Instant};

static START: OnceLock<Instant> = OnceLock::new();

pub fn now_ns() -> u64 {
    START.get_or_init(Instant::now).elapsed().as_nanos() as u64
}

pub fn sleep_until_ns(sleep_target_ns: u64, now_ns_val: u64) {
    if sleep_target_ns > now_ns_val {
        std::thread::sleep(Duration::from_nanos(sleep_target_ns - now_ns_val));
    }
}

pub fn default_overshoot_ns() -> f64 { 1_000_000.0 }
pub fn boost_thread(_realtime_hint: bool) -> bool { true }
pub fn tune_socket_extra(_fd: c_int) -> c_int { 0 }
pub fn arch_tag() -> c_int { 3 }
pub fn cpu_percent() -> f64 { -1.0 }
pub fn gpu_percent() -> f64 { -1.0 }
pub fn memory_mb() -> f64 { -1.0 }

#[link(name = "kernel32")]
extern "system" {
    fn LoadLibraryA(lp_lib_file_name: *const c_char) -> *mut c_void;
    fn GetProcAddress(h_module: *mut c_void, lp_proc_name: *const c_char) -> *mut c_void;
}

pub unsafe fn dlopen(path: *const c_char, _global_symbols: bool) -> *mut c_void {
    LoadLibraryA(path)
}
pub unsafe fn dlsym(module: *mut c_void, symbol: *const c_char) -> *mut c_void {
    GetProcAddress(module, symbol)
}
pub unsafe fn dlerror() -> &'static str { "LoadLibraryA failed" }
pub unsafe fn ane_post_init(_module: *mut c_void, _path: &str) -> bool { true }

pub fn audio_helper_start(_ext_path: &str, _initializer: &str, _finalizer: &str) -> c_int { -10 }
pub fn audio_helper_active() -> bool { false }
pub fn audio_helper_function_count() -> c_int { 0 }
pub fn audio_helper_call(_fn_name: &str, _sync: u8, _args: &[u8]) -> Option<(i32, f64)> { None }
pub fn audio_helper_shutdown() {}

pub fn shell_open(_path: &str) -> c_int { 0 }
pub fn thread_user_ms() -> f64 { 0.0 }
pub fn thread_kernel_ms() -> f64 { 0.0 }
pub fn page_faults() -> c_int { 0 }
pub fn gpu_adapter_name() -> &'static str { "Windows GPU (Direct3D)" }
pub fn screen_width() -> c_int { 1920 }
pub fn screen_height() -> c_int { 1080 }
pub fn documents_dir() -> Option<String> {
    std::env::var("USERPROFILE").ok().map(|p| format!("{p}\\Documents"))
}

const _: *mut c_void = ptr::null_mut();
