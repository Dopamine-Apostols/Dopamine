//! DopamineBH Out-of-Process Wwise Audio Helper (Rust)
//!
//! Spawns under Rosetta 2 (`x86_64`) on Apple Silicon (or natively on x86_64) over stdin/stdout pipes
//! to host Brawlhalla's `SoundEngineExtension.framework` (Audiokinetic Wwise).
//!
//! STDOUT is duplicated onto a private reply fd and redirected to STDERR before `dlopen` so any
//! Wwise/CoreAudio console diagnostic can never corrupt the framed binary IPC stream.

#[cfg(unix)]
fn main() {
    use dopamine_fre::{
        ncfre_reset, BhFreValue, FREContextFinalizer, FREContextInitializer, FREFinalizer,
        FREInitializer, FRENamedFunction, FREObject, BHFRE_DOUBLE, BHFRE_UINT, NCFRE_BOOL,
        NCFRE_INT,
    };
    use dopamine_native::ipc::{
        decode_fre_arg, DopamineArena, DOPAMINE_AUDIO_HDR_BYTES, DOPAMINE_AUDIO_MAX_NAME,
        DOPAMINE_AUDIO_MAX_PAYLOAD, DOPAMINE_AUDIO_OP_CALL, DOPAMINE_AUDIO_OP_COUNT,
        DOPAMINE_AUDIO_OP_DISPOSE, DOPAMINE_AUDIO_OP_LOAD, DOPAMINE_AUDIO_REP_BYTES,
    };
    use libc::{c_char, c_int, c_void};
    use std::ffi::{CStr, CString};
    use std::ptr;

    fn read_exact(fd: c_int, buf: &mut [u8]) -> bool {
        let mut got = 0usize;
        while got < buf.len() {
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

    fn write_exact(fd: c_int, buf: &[u8]) -> bool {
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

    fn send_reply(fd: c_int, status: i32, result: f64) {
        let mut out = [0u8; DOPAMINE_AUDIO_REP_BYTES];
        out[0..4].copy_from_slice(&status.to_ne_bytes());
        out[4..12].copy_from_slice(&result.to_ne_bytes());
        let _ = write_exact(fd, &out);
    }

    let args: Vec<String> = std::env::args().collect();
    let (in_fd, out_fd): (c_int, c_int) = if args.len() >= 3 {
        (
            args[1].parse().unwrap_or(libc::STDIN_FILENO),
            args[2].parse().unwrap_or(libc::STDOUT_FILENO),
        )
    } else {
        let dup_fd = unsafe { libc::dup(libc::STDOUT_FILENO) };
        if dup_fd < 0 {
            std::process::exit(2);
        }
        unsafe { libc::dup2(libc::STDERR_FILENO, libc::STDOUT_FILENO) };
        (libc::STDIN_FILENO, dup_fd)
    };

    let mut ext_data: *mut c_void = ptr::null_mut();
    let mut ctx_finalizer: Option<FREContextFinalizer> = None;
    let mut ext_finalizer: Option<FREFinalizer> = None;
    let mut functions: *const FRENamedFunction = ptr::null();
    let mut function_count: u32 = 0;
    let mut ctx_token: c_int = 1;
    let mut disposed = false;

    loop {
        let mut hdr = [0u8; DOPAMINE_AUDIO_HDR_BYTES];
        if !read_exact(in_fd, &mut hdr) {
            break;
        }
        let op = hdr[0];
        let sync = hdr[1];
        let name_len = u16::from_ne_bytes([hdr[2], hdr[3]]) as usize;
        let payload_len = u32::from_ne_bytes([hdr[4], hdr[5], hdr[6], hdr[7]]) as usize;
        if name_len > DOPAMINE_AUDIO_MAX_NAME || payload_len > DOPAMINE_AUDIO_MAX_PAYLOAD {
            break;
        }

        let mut name_buf = vec![0u8; name_len];
        if name_len > 0 && !read_exact(in_fd, &mut name_buf) {
            break;
        }
        let mut payload = vec![0u8; payload_len];
        if payload_len > 0 && !read_exact(in_fd, &mut payload) {
            break;
        }

        match op {
            DOPAMINE_AUDIO_OP_LOAD => {
                let mut parts = payload.split(|&b| b == 0);
                let init_name = parts
                    .next()
                    .filter(|s| !s.is_empty())
                    .and_then(|s| std::str::from_utf8(s).ok())
                    .unwrap_or("SoundEngineExtInitializer");
                let fin_name = parts
                    .next()
                    .filter(|s| !s.is_empty())
                    .and_then(|s| std::str::from_utf8(s).ok())
                    .unwrap_or("SoundEngineExtFinalizer");

                let c_path = CString::new(name_buf).unwrap_or_default();
                let c_init = CString::new(init_name).unwrap_or_default();
                let c_fin = CString::new(fin_name).unwrap_or_default();

                unsafe {
                    let module = libc::dlopen(c_path.as_ptr(), libc::RTLD_NOW | libc::RTLD_LOCAL);
                    if module.is_null() {
                        let err = libc::dlerror();
                        let msg = if err.is_null() {
                            "dlopen failed"
                        } else {
                            CStr::from_ptr(err).to_str().unwrap_or("dlopen failed")
                        };
                        eprintln!("dopamine-audio-helper: dlopen failed: {msg}");
                        if sync != 0 {
                            send_reply(out_fd, -3, f64::NAN);
                        }
                    } else {
                        let init_sym = libc::dlsym(module, c_init.as_ptr());
                        let fin_sym = libc::dlsym(module, c_fin.as_ptr());
                        if !fin_sym.is_null() {
                            ext_finalizer = Some(std::mem::transmute::<*mut c_void, FREFinalizer>(fin_sym));
                        }
                        if init_sym.is_null() {
                            if sync != 0 {
                                send_reply(out_fd, -4, f64::NAN);
                            }
                        } else {
                            let init: FREInitializer = std::mem::transmute(init_sym);
                            let mut ctx_init: Option<FREContextInitializer> = None;
                            init(&mut ext_data, &mut ctx_init, &mut ctx_finalizer);
                            if let Some(ci) = ctx_init {
                                ci(
                                    ext_data,
                                    b"\0".as_ptr(),
                                    &mut ctx_token as *mut c_int as *mut c_void,
                                    &mut function_count,
                                    &mut functions,
                                );
                                if sync != 0 {
                                    send_reply(out_fd, 0, function_count as f64);
                                }
                            } else if sync != 0 {
                                send_reply(out_fd, -5, f64::NAN);
                            }
                        }
                    }
                }
            }
            DOPAMINE_AUDIO_OP_CALL => {
                let mut res = f64::NAN;
                let mut found = -1i32;
                if !functions.is_null() {
                    let mut arena = DopamineArena::new();
                    let mut fargv = [ptr::null_mut::<BhFreValue>(); 32];
                    let mut fargc = 0u32;
                    let mut pos = 0usize;
                    unsafe {
                        while pos < payload.len() && (fargc as usize) < 32 {
                            fargv[fargc as usize] = decode_fre_arg(&mut arena, &payload, &mut pos, false);
                            fargc += 1;
                        }
                        for i in 0..(function_count as usize) {
                            let f = &*functions.add(i);
                            if !f.name.is_null() && CStr::from_ptr(f.name as *const c_char).to_bytes() == name_buf.as_slice() {
                                found = 0;
                                let ret = (f.function)(
                                    &mut ctx_token as *mut c_int as *mut c_void,
                                    f.function_data,
                                    fargc,
                                    fargv.as_mut_ptr() as *mut FREObject,
                                ) as *const BhFreValue;
                                if !ret.is_null() {
                                    res = match (*ret).kind {
                                        BHFRE_UINT => (*ret).u as f64,
                                        NCFRE_INT => ((*ret).u as i32) as f64,
                                        BHFRE_DOUBLE => (*ret).d,
                                        NCFRE_BOOL => if (*ret).u != 0 { 1.0 } else { 0.0 },
                                        _ => f64::NAN,
                                    };
                                }
                                break;
                            }
                        }
                        ncfre_reset();
                    }
                }
                if sync != 0 {
                    send_reply(out_fd, found, res);
                }
            }
            DOPAMINE_AUDIO_OP_COUNT => {
                if sync != 0 {
                    send_reply(out_fd, function_count as i32, function_count as f64);
                }
            }
            DOPAMINE_AUDIO_OP_DISPOSE => {
                if !disposed {
                    unsafe {
                        if let Some(cf) = ctx_finalizer {
                            cf(&mut ctx_token as *mut c_int as *mut c_void);
                        }
                        if let Some(ef) = ext_finalizer {
                            ef(ext_data);
                        }
                    }
                    disposed = true;
                }
                if sync != 0 {
                    send_reply(out_fd, 0, 0.0);
                }
                break;
            }
            _ => {}
        }
    }

    if !disposed {
        unsafe {
            if let Some(cf) = ctx_finalizer {
                cf(&mut ctx_token as *mut c_int as *mut c_void);
            }
            if let Some(ef) = ext_finalizer {
                ef(ext_data);
            }
        }
    }
    if out_fd >= 0 && out_fd != libc::STDOUT_FILENO {
        unsafe { libc::close(out_fd) };
    }
}

#[cfg(not(unix))]
fn main() {
    eprintln!("dopamine-audio-helper is only needed on Unix platforms.");
}
