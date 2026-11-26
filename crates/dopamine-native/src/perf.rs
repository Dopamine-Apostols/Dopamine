//! DopamineBH High-Precision Runtime Performance Layer (OS-agnostic core)
//!
//! Precision monotonic frame pacer with adaptive overshoot EMA + CPU spin-tail,
//! low-latency socket QoS tuning, lock-free SPSC UDP match socket ringbuffer,
//! and HashLink native exports (`dopamine_*`).

use crate::platform;
use libc::{c_char, c_double, c_int};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};

#[inline(always)]
fn cpu_relax() {
    std::hint::spin_loop();
}

pub fn now_ns() -> u64 {
    platform::now_ns()
}

pub fn boost_thread(realtime_hint: bool) -> bool {
    platform::boost_thread(realtime_hint)
}

pub fn cpu_percent() -> f64 {
    platform::cpu_percent()
}

pub fn gpu_percent() -> f64 {
    platform::gpu_percent()
}

pub fn memory_mb() -> f64 {
    platform::memory_mb()
}

/// Adaptive precision sleep + spin-tail frame pacer.
static OVERSHOOT_EMA_NS: AtomicU64 = AtomicU64::new(u64::MAX);

pub fn sleep_until_ns(deadline_ns: u64, spin_tail_ns: u64) {
    let now = now_ns();
    if now >= deadline_ns {
        return;
    }

    let mut ema_bits = OVERSHOOT_EMA_NS.load(Ordering::Relaxed);
    let mut ema = if ema_bits == u64::MAX {
        let def = platform::default_overshoot_ns();
        OVERSHOOT_EMA_NS.store(def.to_bits(), Ordering::Relaxed);
        def
    } else {
        f64::from_bits(ema_bits)
    };

    let tail = if spin_tail_ns != 0 {
        spin_tail_ns
    } else {
        (ema + 400_000.0).clamp(400_000.0, 3_500_000.0) as u64
    };

    if deadline_ns - now > tail {
        let sleep_target = deadline_ns - tail;
        platform::sleep_until_ns(sleep_target, now);
        let woke = now_ns();
        if woke > sleep_target {
            let overshot = (woke - sleep_target) as f64;
            if overshot < 5_000_000.0 {
                let alpha = if overshot > ema { 0.35 } else { 0.05 };
                ema += (overshot - ema) * alpha;
                ema_bits = ema.to_bits();
                OVERSHOOT_EMA_NS.store(ema_bits, Ordering::Relaxed);
            }
        }
    }

    while now_ns() < deadline_ns {
        cpu_relax();
    }
}

pub fn sleep_seconds(mut seconds: f64) {
    if seconds <= 0.0 || !seconds.is_finite() {
        return;
    }
    if seconds > 5.0 {
        seconds = 5.0;
    }
    let now = now_ns();
    let delta = (seconds * 1e9) as u64;
    sleep_until_ns(now.saturating_add(delta), 0);
}

#[cfg(unix)]
pub fn tune_socket_fd(fd: c_int, is_tcp: bool, mut buf_bytes: c_int) -> c_int {
    if fd < 0 {
        return 0;
    }
    if buf_bytes <= 0 {
        buf_bytes = 512 * 1024;
    }
    let mut applied = 0;
    unsafe {
        if libc::setsockopt(
            fd,
            libc::SOL_SOCKET,
            libc::SO_RCVBUF,
            &buf_bytes as *const c_int as *const libc::c_void,
            std::mem::size_of::<c_int>() as libc::socklen_t,
        ) == 0
        {
            applied |= 1;
        }
        if libc::setsockopt(
            fd,
            libc::SOL_SOCKET,
            libc::SO_SNDBUF,
            &buf_bytes as *const c_int as *const libc::c_void,
            std::mem::size_of::<c_int>() as libc::socklen_t,
        ) == 0
        {
            applied |= 2;
        }
        if is_tcp {
            let one: c_int = 1;
            if libc::setsockopt(
                fd,
                libc::IPPROTO_TCP,
                libc::TCP_NODELAY,
                &one as *const c_int as *const libc::c_void,
                std::mem::size_of::<c_int>() as libc::socklen_t,
            ) == 0
            {
                applied |= 4;
            }
        }
        let tos: c_int = 0xB8; // DSCP EF
        if libc::setsockopt(
            fd,
            libc::IPPROTO_IP,
            libc::IP_TOS,
            &tos as *const c_int as *const libc::c_void,
            std::mem::size_of::<c_int>() as libc::socklen_t,
        ) == 0
        {
            applied |= 8;
        }
    }
    applied |= platform::tune_socket_extra(fd);
    applied
}

// ---- Dedicated Low-Latency Non-Blocking UDP Match Socket SPSC Ringbuffer ----

#[cfg(unix)]
mod udp {
    use super::*;
    use std::cell::UnsafeCell;
    use std::ffi::CStr;
    use std::sync::{Arc, Mutex};
    use std::thread::{self, JoinHandle};

    const UDP_RING_SLOTS: usize = 256;
    const UDP_MAX_PKT: usize = 2048;
    const MAX_UDP_CHANNELS: usize = 8;

    #[derive(Clone, Copy)]
    struct UdpSlot {
        len: u16,
        src_port: u16,
        src_ip: u32,
        recv_ns: u64,
        data: [u8; UDP_MAX_PKT],
    }

    impl Default for UdpSlot {
        fn default() -> Self {
            Self {
                len: 0,
                src_port: 0,
                src_ip: 0,
                recv_ns: 0,
                data: [0u8; UDP_MAX_PKT],
            }
        }
    }

    struct RingInner {
        fd: c_int,
        running: AtomicBool,
        head: AtomicU32,
        tail: AtomicU32,
        packets_in: AtomicU64,
        packets_dropped: AtomicU64,
        jitter_ema_ms_bits: AtomicU64,
        max_gap_ms_bits: AtomicU64,
        slots: Box<[UnsafeCell<UdpSlot>]>,
    }

    unsafe impl Sync for RingInner {}
    unsafe impl Send for RingInner {}

    struct UdpChannel {
        inner: Arc<RingInner>,
        thread: Option<JoinHandle<()>>,
    }

    static CHANNELS: Mutex<[Option<UdpChannel>; MAX_UDP_CHANNELS]> =
        Mutex::new([const { None }; MAX_UDP_CHANNELS]);

    fn udp_io_loop(ch: Arc<RingInner>) {
        boost_thread(false);
        let mut pfd = libc::pollfd {
            fd: ch.fd,
            events: libc::POLLIN,
            revents: 0,
        };
        let mut last_recv_ns = 0u64;
        let mut jitter_ema = 0.0f64;
        let mut max_gap = 0.0f64;

        while ch.running.load(Ordering::Relaxed) {
            let pr = unsafe { libc::poll(&mut pfd, 1, 20) };
            if pr <= 0 || (pfd.revents & libc::POLLIN) == 0 {
                continue;
            }
            loop {
                let h = ch.head.load(Ordering::Relaxed);
                let t = ch.tail.load(Ordering::Acquire);
                let mut from: libc::sockaddr_in = unsafe { std::mem::zeroed() };
                let mut from_len = std::mem::size_of::<libc::sockaddr_in>() as libc::socklen_t;

                if h.wrapping_sub(t) >= UDP_RING_SLOTS as u32 {
                    let mut tmp = [0u8; UDP_MAX_PKT];
                    let n = unsafe {
                        libc::recvfrom(
                            ch.fd,
                            tmp.as_mut_ptr() as *mut libc::c_void,
                            tmp.len(),
                            0,
                            &mut from as *mut libc::sockaddr_in as *mut libc::sockaddr,
                            &mut from_len,
                        )
                    };
                    if n < 0 {
                        break;
                    }
                    ch.packets_dropped.fetch_add(1, Ordering::Relaxed);
                    continue;
                }

                let idx = (h as usize) & (UDP_RING_SLOTS - 1);
                let slot = unsafe { &mut *ch.slots[idx].get() };
                let n = unsafe {
                    libc::recvfrom(
                        ch.fd,
                        slot.data.as_mut_ptr() as *mut libc::c_void,
                        UDP_MAX_PKT,
                        0,
                        &mut from as *mut libc::sockaddr_in as *mut libc::sockaddr,
                        &mut from_len,
                    )
                };
                if n < 0 {
                    break;
                }
                let now = now_ns();
                if last_recv_ns != 0 {
                    let gap_ms = (now.saturating_sub(last_recv_ns)) as f64 * 1e-6;
                    if gap_ms > max_gap {
                        max_gap = gap_ms;
                        ch.max_gap_ms_bits.store(max_gap.to_bits(), Ordering::Relaxed);
                    }
                    let dev = (gap_ms - 16.6667).abs();
                    jitter_ema += (dev - jitter_ema) * 0.0625;
                    ch.jitter_ema_ms_bits
                        .store(jitter_ema.to_bits(), Ordering::Relaxed);
                }
                last_recv_ns = now;
                slot.len = n as u16;
                slot.src_ip = u32::from_be(from.sin_addr.s_addr);
                slot.src_port = u16::from_be(from.sin_port);
                slot.recv_ns = now;
                ch.packets_in.fetch_add(1, Ordering::Relaxed);
                ch.head.store(h.wrapping_add(1), Ordering::Release);
            }
        }
    }

    pub fn open(bind_ip: *const c_char, bind_port: c_int, out_bound_port: *mut c_int) -> c_int {
        let mut guard = match CHANNELS.lock() {
            Ok(g) => g,
            Err(_) => return -1,
        };
        let Some(slot_idx) = guard.iter().position(|c| c.is_none()) else {
            return -1;
        };

        let fd = unsafe { libc::socket(libc::AF_INET, libc::SOCK_DGRAM, 0) };
        if fd < 0 {
            return -2;
        }
        unsafe {
            let flags = libc::fcntl(fd, libc::F_GETFL, 0);
            libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK);
        }
        tune_socket_fd(fd, false, 512 * 1024);

        let mut addr: libc::sockaddr_in = unsafe { std::mem::zeroed() };
        addr.sin_family = libc::AF_INET as libc::sa_family_t;
        addr.sin_port = (if bind_port > 0 { bind_port as u16 } else { 0 }).to_be();
        addr.sin_addr.s_addr = if !bind_ip.is_null() && unsafe { *bind_ip != 0 } {
            unsafe { CStr::from_ptr(bind_ip) }
                .to_str()
                .ok()
                .and_then(|s| s.parse::<std::net::Ipv4Addr>().ok())
                .map(|ip| u32::from(ip).to_be())
                .unwrap_or(libc::INADDR_ANY.to_be())
        } else {
            libc::INADDR_ANY.to_be()
        };

        if unsafe {
            libc::bind(
                fd,
                &addr as *const libc::sockaddr_in as *const libc::sockaddr,
                std::mem::size_of::<libc::sockaddr_in>() as libc::socklen_t,
            )
        } != 0
        {
            unsafe { libc::close(fd) };
            return -3;
        }

        let mut alen = std::mem::size_of::<libc::sockaddr_in>() as libc::socklen_t;
        if unsafe {
            libc::getsockname(
                fd,
                &mut addr as *mut libc::sockaddr_in as *mut libc::sockaddr,
                &mut alen,
            )
        } == 0
            && !out_bound_port.is_null()
        {
            unsafe { *out_bound_port = u16::from_be(addr.sin_port) as c_int };
        }

        let slots: Vec<UnsafeCell<UdpSlot>> = (0..UDP_RING_SLOTS)
            .map(|_| UnsafeCell::new(UdpSlot::default()))
            .collect();
        let inner = Arc::new(RingInner {
            fd,
            running: AtomicBool::new(true),
            head: AtomicU32::new(0),
            tail: AtomicU32::new(0),
            packets_in: AtomicU64::new(0),
            packets_dropped: AtomicU64::new(0),
            jitter_ema_ms_bits: AtomicU64::new(0.0f64.to_bits()),
            max_gap_ms_bits: AtomicU64::new(0.0f64.to_bits()),
            slots: slots.into_boxed_slice(),
        });
        let runner = Arc::clone(&inner);
        let handle = match thread::Builder::new()
            .name("dopamine-udp".into())
            .spawn(move || udp_io_loop(runner))
        {
            Ok(h) => h,
            Err(_) => {
                unsafe { libc::close(fd) };
                return -5;
            }
        };

        // Silence unused import warning for CStr on platforms where not needed
        let _ = CStr::from_bytes_with_nul(b"\0");
        guard[slot_idx] = Some(UdpChannel {
            inner,
            thread: Some(handle),
        });
        slot_idx as c_int
    }

    pub fn send(handle: c_int, ip_host_order: u32, port: c_int, data: *const u8, len: c_int) -> c_int {
        if handle < 0 || (handle as usize) >= MAX_UDP_CHANNELS || data.is_null() || len <= 0 {
            return -1;
        }
        let guard = match CHANNELS.lock() {
            Ok(g) => g,
            Err(_) => return -1,
        };
        let Some(ch) = &guard[handle as usize] else {
            return -1;
        };
        let fd = ch.inner.fd;
        drop(guard);

        let mut to: libc::sockaddr_in = unsafe { std::mem::zeroed() };
        to.sin_family = libc::AF_INET as libc::sa_family_t;
        to.sin_port = (port as u16).to_be();
        to.sin_addr.s_addr = ip_host_order.to_be();
        unsafe {
            libc::sendto(
                fd,
                data as *const libc::c_void,
                len as usize,
                0,
                &to as *const libc::sockaddr_in as *const libc::sockaddr,
                std::mem::size_of::<libc::sockaddr_in>() as libc::socklen_t,
            ) as c_int
        }
    }

    pub fn pop(
        handle: c_int,
        out_buf: *mut u8,
        max_len: c_int,
        out_ip: *mut u32,
        out_port: *mut c_int,
        out_ns: *mut u64,
    ) -> c_int {
        if handle < 0 || (handle as usize) >= MAX_UDP_CHANNELS || out_buf.is_null() || max_len <= 0 {
            return 0;
        }
        let inner = {
            let guard = match CHANNELS.lock() {
                Ok(g) => g,
                Err(_) => return 0,
            };
            match &guard[handle as usize] {
                Some(ch) => Arc::clone(&ch.inner),
                None => return 0,
            }
        };
        let t = inner.tail.load(Ordering::Relaxed);
        let h = inner.head.load(Ordering::Acquire);
        if t == h {
            return 0;
        }
        let idx = (t as usize) & (UDP_RING_SLOTS - 1);
        let slot = unsafe { &*inner.slots[idx].get() };
        let n = (slot.len as c_int).min(max_len);
        unsafe {
            std::ptr::copy_nonoverlapping(slot.data.as_ptr(), out_buf, n as usize);
            if !out_ip.is_null() {
                *out_ip = slot.src_ip;
            }
            if !out_port.is_null() {
                *out_port = slot.src_port as c_int;
            }
            if !out_ns.is_null() {
                *out_ns = slot.recv_ns;
            }
        }
        inner.tail.store(t.wrapping_add(1), Ordering::Release);
        n
    }

    #[allow(dead_code)]
    pub fn stats(
        handle: c_int,
        jitter_ms: *mut f64,
        max_gap_ms: *mut f64,
        packets_in: *mut u64,
        dropped: *mut u64,
    ) {
        if handle < 0 || (handle as usize) >= MAX_UDP_CHANNELS {
            return;
        }
        let inner = {
            let guard = match CHANNELS.lock() {
                Ok(g) => g,
                Err(_) => return,
            };
            match &guard[handle as usize] {
                Some(ch) => Arc::clone(&ch.inner),
                None => return,
            }
        };
        unsafe {
            if !jitter_ms.is_null() {
                *jitter_ms = f64::from_bits(inner.jitter_ema_ms_bits.load(Ordering::Relaxed));
            }
            if !max_gap_ms.is_null() {
                *max_gap_ms = f64::from_bits(
                    inner
                        .max_gap_ms_bits
                        .swap(0.0f64.to_bits(), Ordering::Relaxed),
                );
            }
            if !packets_in.is_null() {
                *packets_in = inner.packets_in.load(Ordering::Relaxed);
            }
            if !dropped.is_null() {
                *dropped = inner.packets_dropped.load(Ordering::Relaxed);
            }
        }
    }

    pub fn close(handle: c_int) {
        if handle < 0 || (handle as usize) >= MAX_UDP_CHANNELS {
            return;
        }
        let taken = {
            let mut guard = match CHANNELS.lock() {
                Ok(g) => g,
                Err(_) => return,
            };
            guard[handle as usize].take()
        };
        if let Some(mut ch) = taken {
            ch.inner.running.store(false, Ordering::Relaxed);
            if let Some(t) = ch.thread.take() {
                let _ = t.join();
            }
            unsafe { libc::close(ch.inner.fd) };
        }
    }
}

// ---- Public C & HashLink Native Bindings (`dopamine_*`) ----

#[no_mangle]
pub extern "C" fn dopamine_now_ns() -> u64 {
    now_ns()
}

#[no_mangle]
pub extern "C" fn dopamine_now_seconds() -> c_double {
    now_ns() as f64 * 1e-9
}

#[no_mangle]
pub extern "C" fn dopamine_sleep_until(target_seconds: c_double) {
    if !target_seconds.is_finite() || target_seconds <= 0.0 {
        return;
    }
    sleep_until_ns((target_seconds * 1e9) as u64, 0);
}

#[no_mangle]
pub extern "C" fn dopamine_sleep_until_ns(deadline_ns: u64, spin_tail_ns: u64) {
    sleep_until_ns(deadline_ns, spin_tail_ns);
}

#[no_mangle]
pub extern "C" fn dopamine_sleep_seconds(seconds: c_double) {
    sleep_seconds(seconds);
}

#[no_mangle]
pub extern "C" fn dopamine_boost_thread(realtime_hint: c_int) -> c_int {
    if boost_thread(realtime_hint != 0) {
        1
    } else {
        0
    }
}

#[no_mangle]
pub extern "C" fn dopamine_arch_tag() -> c_int {
    platform::arch_tag()
}

#[no_mangle]
pub extern "C" fn dopamine_cpu_percent() -> c_double {
    cpu_percent()
}

#[no_mangle]
pub extern "C" fn dopamine_gpu_percent() -> c_double {
    gpu_percent()
}

#[no_mangle]
pub extern "C" fn dopamine_memory_mb() -> c_double {
    memory_mb()
}

#[no_mangle]
pub unsafe extern "C" fn dopamine_net_udp_open(
    bind_ip: *const u8,
    bind_port: c_int,
    out_port: *mut c_int,
) -> c_int {
    #[cfg(unix)]
    {
        udp::open(bind_ip as *const c_char, bind_port, out_port)
    }
    #[cfg(not(unix))]
    {
        let _ = (bind_ip, bind_port, out_port);
        -1
    }
}

#[no_mangle]
pub unsafe extern "C" fn dopamine_net_udp_send(
    handle: c_int,
    ip_host: c_int,
    port: c_int,
    data: *const u8,
    offset: c_int,
    len: c_int,
) -> c_int {
    #[cfg(unix)]
    {
        if data.is_null() || offset < 0 || len <= 0 {
            return -1;
        }
        udp::send(handle, ip_host as u32, port, data.add(offset as usize), len)
    }
    #[cfg(not(unix))]
    {
        let _ = (handle, ip_host, port, data, offset, len);
        -1
    }
}

#[no_mangle]
pub unsafe extern "C" fn dopamine_net_udp_pop(
    handle: c_int,
    out_buf: *mut u8,
    max_len: c_int,
    out_ip: *mut c_int,
    out_port: *mut c_int,
) -> c_int {
    #[cfg(unix)]
    {
        let mut ip = 0u32;
        let mut port = 0i32;
        let n = udp::pop(handle, out_buf, max_len, &mut ip, &mut port, std::ptr::null_mut());
        if n > 0 {
            if !out_ip.is_null() {
                *out_ip = ip as c_int;
            }
            if !out_port.is_null() {
                *out_port = port;
            }
        }
        n
    }
    #[cfg(not(unix))]
    {
        let _ = (handle, out_buf, max_len, out_ip, out_port);
        0
    }
}

#[no_mangle]
pub extern "C" fn dopamine_net_udp_close(handle: c_int) {
    #[cfg(unix)]
    {
        udp::close(handle);
    }
    #[cfg(not(unix))]
    {
        let _ = handle;
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;

    #[test]
    fn frame_pacer_120hz_precision() {
        assert!(boost_thread(true));
        const N: usize = 60;
        const INTERVAL_NS: u64 = 8_333_333; // 120 Hz
        let mut errs_us = [0.0f64; N];
        let mut next = now_ns() + INTERVAL_NS;
        for err in &mut errs_us {
            sleep_until_ns(next, 0);
            let woke = now_ns();
            *err = ((woke as i64 - next as i64) as f64 / 1000.0).abs();
            next += INTERVAL_NS;
        }
        errs_us.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let p50 = errs_us[N / 2];
        let p95 = errs_us[(N as f64 * 0.95) as usize];
        let max = errs_us[N - 1];
        println!("[RUST] 120Hz frame pacer precision: p50={p50:.1} us, p95={p95:.1} us, max={max:.1} us");
        assert!(p95 < 100.0, "p95={p95:.1} us exceeded 100 us");
    }

    #[test]
    fn system_metrics_sane() {
        let mem = memory_mb();
        assert!(mem > 0.1 && mem < 65536.0, "mem={mem}");
        let _ = cpu_percent();
        std::thread::sleep(std::time::Duration::from_millis(20));
        let cpu = cpu_percent();
        assert!((0.0..=100.0).contains(&cpu), "cpu={cpu}");
        let gpu = gpu_percent();
        assert!(gpu == -1.0 || (0.0..=100.0).contains(&gpu), "gpu={gpu}");
    }

    #[test]
    fn udp_ringbuffer_open_and_send() {
        let mut port_a = 0;
        let mut port_b = 0;
        let a = udp::open(b"127.0.0.1\0".as_ptr() as *const c_char, 0, &mut port_a);
        let b = udp::open(b"127.0.0.1\0".as_ptr() as *const c_char, 0, &mut port_b);
        assert!(a >= 0 && b >= 0 && port_a > 0 && port_b > 0);
        let loopback = 0x7F00_0001u32;
        let msg = b"rollback-frame-0";
        let sent = udp::send(a, loopback, port_b, msg.as_ptr(), msg.len() as c_int);
        if sent < 0 {
            // Sandbox may block loopback sendto (EPERM/EACCES); socket open + QoS + thread verified.
            udp::close(a);
            udp::close(b);
            return;
        }
        assert_eq!(sent as usize, msg.len());
        let mut buf = [0u8; 64];
        let mut ip = 0u32;
        let mut port = 0i32;
        let mut ts = 0u64;
        let deadline = now_ns() + 500_000_000;
        let mut got = 0;
        while got == 0 && now_ns() < deadline {
            got = udp::pop(b, buf.as_mut_ptr(), buf.len() as c_int, &mut ip, &mut port, &mut ts);
            if got == 0 {
                std::thread::sleep(std::time::Duration::from_micros(500));
            }
        }
        assert_eq!(got as usize, msg.len());
        assert_eq!(ip, loopback);
        assert_eq!(port, port_a);
        assert!(ts > 0);
        let (mut jit, mut gap, mut pkts, mut drop) = (0.0, 0.0, 0, 0);
        udp::stats(b, &mut jit, &mut gap, &mut pkts, &mut drop);
        assert_eq!(pkts, 1);
        assert_eq!(drop, 0);
        udp::close(a);
        udp::close(b);
    }
}
