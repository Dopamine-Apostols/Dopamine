//! DopamineBH Cross-Platform Native Engine Bridge (`bhsound_*` & `ncane_*` HashLink bindings).
//!
//! All OS-specific dynamic loading, SteamAir validation, out-of-process audio helper IPC,
//! thread profiling, display metrics, and shell helpers live in `crate::platform`.

use crate::ipc::{audio_fn_is_sync, decode_fre_arg, encode_fre_val, DopamineArena};
use crate::jpeg::encode_rgb_jpeg;
use crate::platform;
use dopamine_fre::{
    ncfre_free, ncfre_pop_event, ncfre_reset, BhFreValue, FREContextFinalizer,
    FREContextInitializer, FREFinalizer, FREInitializer, FRENamedFunction, FREObject, BHFRE_DOUBLE,
    BHFRE_UINT, NCFRE_BOOL, NCFRE_BYTES, NCFRE_INT,
};
use libc::{c_char, c_double, c_int, c_void};
use std::ffi::CStr;
use std::ptr;
use std::sync::Mutex;

#[cfg(feature = "hl-native")]
extern "C" {
    fn hl_alloc_bytes(size: c_int) -> *mut u8;
    fn hl_copy_bytes(ptr: *const u8, size: c_int) -> *mut u8;
}

#[cfg(not(feature = "hl-native"))]
unsafe fn hl_alloc_bytes(size: c_int) -> *mut u8 {
    libc::malloc((size.max(1)) as usize) as *mut u8
}

#[cfg(not(feature = "hl-native"))]
unsafe fn hl_copy_bytes(p: *const u8, size: c_int) -> *mut u8 {
    let n = size.max(1) as usize;
    let out = libc::malloc(n) as *mut u8;
    if !out.is_null() && !p.is_null() && size > 0 {
        ptr::copy_nonoverlapping(p, out, size as usize);
    }
    out
}

unsafe fn cstr_lossy<'a>(p: *const u8) -> &'a str {
    if p.is_null() {
        return "";
    }
    CStr::from_ptr(p as *const c_char).to_str().unwrap_or("")
}

// ============================================================================
// Part 1: bhsound_* primitives (Wwise audio, Math, JPEG, ThreadProbe, Shell)
// ============================================================================

struct SoundState {
    module: *mut c_void,
    data: *mut c_void,
    ctx_fin: Option<FREContextFinalizer>,
    ext_fin: Option<FREFinalizer>,
    funcs: *const FRENamedFunction,
    count: u32,
    ctx_token: c_int,
}

unsafe impl Send for SoundState {}

static SOUND: Mutex<SoundState> = Mutex::new(SoundState {
    module: ptr::null_mut(),
    data: ptr::null_mut(),
    ctx_fin: None,
    ext_fin: None,
    funcs: ptr::null(),
    count: 0,
    ctx_token: 1,
});

#[no_mangle]
pub unsafe extern "C" fn bhsound_load(
    dll_path: *const u8,
    initializer: *const u8,
    finalizer: *const u8,
) -> c_int {
    if std::env::var("DOPAMINE_MUTE_AUDIO").ok().as_deref() == Some("1") {
        return -5;
    }
    let path_s = cstr_lossy(dll_path);
    let init_s = cstr_lossy(initializer);
    let fin_s = cstr_lossy(finalizer);

    let m = platform::dlopen(dll_path as *const c_char, false);
    if m.is_null() {
        return platform::audio_helper_start(path_s, init_s, fin_s);
    }
    let init_sym = platform::dlsym(m, initializer as *const c_char);
    let fin_sym = platform::dlsym(m, finalizer as *const c_char);
    if init_sym.is_null() {
        return -2;
    }
    let init: FREInitializer = std::mem::transmute(init_sym);
    let mut snd = SOUND.lock().unwrap();
    snd.ext_fin = if fin_sym.is_null() {
        None
    } else {
        Some(std::mem::transmute::<*mut c_void, FREFinalizer>(fin_sym))
    };
    let mut ctx_init: Option<FREContextInitializer> = None;
    let mut data = ptr::null_mut();
    let mut ctx_fin = None;
    init(&mut data, &mut ctx_init, &mut ctx_fin);
    let Some(ci) = ctx_init else {
        return -3;
    };
    snd.module = m;
    snd.data = data;
    snd.ctx_fin = ctx_fin;
    let tok_ptr = &mut snd.ctx_token as *mut c_int as *mut c_void;
    let mut count = 0u32;
    let mut funcs = ptr::null();
    ci(data, b"\0".as_ptr(), tok_ptr, &mut count, &mut funcs);
    snd.count = count;
    snd.funcs = funcs;
    ncfre_reset();
    0
}

#[no_mangle]
pub extern "C" fn bhsound_function_count() -> c_int {
    if platform::audio_helper_active() {
        return platform::audio_helper_function_count();
    }
    SOUND.lock().map(|s| s.count as c_int).unwrap_or(0)
}

#[no_mangle]
pub unsafe extern "C" fn bhsound_call(name: *const u8, args: *const u8, length: c_int) -> c_double {
    let fn_name = cstr_lossy(name);
    let slice = if args.is_null() || length <= 0 {
        &[][..]
    } else {
        std::slice::from_raw_parts(args, length as usize)
    };
    if platform::audio_helper_active() {
        let sync = audio_fn_is_sync(fn_name);
        return match platform::audio_helper_call(fn_name, sync, slice) {
            Some((_, res)) => res,
            None => f64::NAN,
        };
    }
    let mut snd = SOUND.lock().unwrap();
    if snd.funcs.is_null() {
        return f64::NAN;
    }
    let mut arena = DopamineArena::new();
    let mut argv = [ptr::null_mut::<BhFreValue>(); 32];
    let mut argc = 0u32;
    let mut pos = 0usize;
    while pos < slice.len() && (argc as usize) < 32 {
        argv[argc as usize] = decode_fre_arg(&mut arena, slice, &mut pos, false);
        argc += 1;
    }
    let mut out = f64::NAN;
    let tok_ptr = &mut snd.ctx_token as *mut c_int as *mut c_void;
    for i in 0..(snd.count as usize) {
        let f = &*snd.funcs.add(i);
        if !f.name.is_null() && CStr::from_ptr(f.name as *const c_char).to_bytes() == fn_name.as_bytes() {
            let ret = (f.function)(tok_ptr, f.function_data, argc, argv.as_mut_ptr() as *mut FREObject)
                as *const BhFreValue;
            if !ret.is_null() {
                out = match (*ret).kind {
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
    out
}

#[no_mangle]
pub unsafe extern "C" fn bhsound_dispose() {
    platform::audio_helper_shutdown();
    if let Ok(mut snd) = SOUND.lock() {
        let tok_ptr = &mut snd.ctx_token as *mut c_int as *mut c_void;
        if let Some(cf) = snd.ctx_fin.take() {
            cf(tok_ptr);
        }
        if let Some(ef) = snd.ext_fin.take() {
            ef(snd.data);
        }
        snd.funcs = ptr::null();
        snd.count = 0;
    }
}

#[no_mangle]
pub unsafe extern "C" fn bhsound_redirect_note() -> *mut u8 {
    hl_copy_bytes(b"\0".as_ptr(), 1)
}

#[no_mangle]
pub extern "C" fn bhsound_math1(op: c_int, x: c_double) -> c_double {
    match op {
        0 => x.sin(),
        1 => x.cos(),
        2 => x.tan(),
        3 => x.asin(),
        4 => x.acos(),
        5 => x.atan(),
        6 => x.exp(),
        7 => x.ln(),
        _ => x,
    }
}

#[no_mangle]
pub extern "C" fn bhsound_math2(op: c_int, x: c_double, y: c_double) -> c_double {
    if op == 0 { x.atan2(y) } else { x.powf(y) }
}

#[no_mangle]
pub extern "C" fn bhsound_math_source() -> c_int {
    0
}

#[no_mangle]
pub unsafe extern "C" fn bhsound_jpeg_encode(
    words: *const u8,
    stride: c_int,
    x: c_int,
    y: c_int,
    width: c_int,
    height: c_int,
    quality: c_int,
    out: *mut u8,
    cap: c_int,
) -> c_int {
    if words.is_null() || out.is_null() || width <= 0 || height <= 0 || cap <= 0 {
        return -1;
    }
    let w = width as usize;
    let h = height as usize;
    let mut rgb = vec![0u8; w * h * 3];
    let src_u32 = words as *const u32;
    for row in 0..h {
        let row_off = ((y as isize + row as isize) * stride as isize + x as isize) as usize;
        for col in 0..w {
            let c = *src_u32.add(row_off + col);
            let dst_off = (row * w + col) * 3;
            rgb[dst_off] = ((c >> 16) & 0xFF) as u8;
            rgb[dst_off + 1] = ((c >> 8) & 0xFF) as u8;
            rgb[dst_off + 2] = (c & 0xFF) as u8;
        }
    }
    let jpg = encode_rgb_jpeg(&rgb, w, h, quality);
    if jpg.len() > cap as usize {
        return -1;
    }
    ptr::copy_nonoverlapping(jpg.as_ptr(), out, jpg.len());
    jpg.len() as c_int
}

#[no_mangle]
pub unsafe extern "C" fn bhsound_shell_open(path: *const u8) -> c_int {
    platform::shell_open(cstr_lossy(path))
}

#[no_mangle]
pub extern "C" fn bhsound_thread_user_ms() -> c_double { platform::thread_user_ms() }
#[no_mangle]
pub extern "C" fn bhsound_thread_kernel_ms() -> c_double { platform::thread_kernel_ms() }
#[no_mangle]
pub extern "C" fn bhsound_thread_mcycles() -> c_double { 0.0 }
#[no_mangle]
pub extern "C" fn bhsound_page_faults() -> c_int { platform::page_faults() }
#[no_mangle]
pub extern "C" fn bhsound_stall_start(_threshold_ms: c_int) -> c_int { 1 }
#[no_mangle]
pub extern "C" fn bhsound_stall_frame(_begin: c_int) {}
#[no_mangle]
pub unsafe extern "C" fn bhsound_stall_take() -> *mut u8 { hl_copy_bytes(b"\0".as_ptr(), 1) }
#[no_mangle]
pub extern "C" fn bhsound_gpu_choose_adapter() -> c_int { 0 }
#[no_mangle]
pub unsafe extern "C" fn bhsound_gpu_adapter_name() -> *mut u8 {
    let s = platform::gpu_adapter_name();
    let mut bytes = Vec::with_capacity(s.len() + 1);
    bytes.extend_from_slice(s.as_bytes());
    bytes.push(0);
    hl_copy_bytes(bytes.as_ptr(), bytes.len() as c_int)
}

// ============================================================================
// Part 2: ncane_* primitives (SteamAir, SoundEngineExtension, OS/Window, Video)
// ============================================================================

const MAX_EXTS: usize = 8;

struct NcExt {
    #[allow(dead_code)]
    module: *mut c_void,
    data: *mut c_void,
    ctx_fin: Option<FREContextFinalizer>,
    ext_fin: Option<FREFinalizer>,
    funcs: *const FRENamedFunction,
    count: u32,
    token: Box<c_int>,
    is_audio_ipc: bool,
}

unsafe impl Send for NcExt {}

static EXTS: Mutex<Vec<NcExt>> = Mutex::new(Vec::new());

#[no_mangle]
pub unsafe extern "C" fn ncane_load(
    dll_path: *const u8,
    _search_dir: *const u8,
    initializer: *const u8,
    finalizer: *const u8,
) -> c_int {
    let path_s = cstr_lossy(dll_path);
    let init_s = cstr_lossy(initializer);
    let fin_s = cstr_lossy(finalizer);

    if std::env::var("BH_PORT_OFFLINE").ok().as_deref() == Some("1") && path_s.contains("SteamAir") {
        return -5;
    }
    if std::env::var("DOPAMINE_MUTE_AUDIO").ok().as_deref() == Some("1")
        && path_s.contains("SoundEngineExtension")
    {
        return -5;
    }

    let mut exts = EXTS.lock().unwrap();
    if exts.len() >= MAX_EXTS {
        return -1;
    }

    let m = platform::dlopen(dll_path as *const c_char, true);
    if m.is_null() {
        if path_s.contains("SoundEngineExtension")
            && platform::audio_helper_start(path_s, init_s, fin_s) == 0
        {
            let handle = exts.len() as c_int;
            exts.push(NcExt {
                module: ptr::null_mut(),
                data: ptr::null_mut(),
                ctx_fin: None,
                ext_fin: None,
                funcs: ptr::null(),
                count: platform::audio_helper_function_count() as u32,
                token: Box::new(handle + 1),
                is_audio_ipc: true,
            });
            return handle;
        }
        eprintln!("dopamine ncane_load({path_s}): {}", platform::dlerror());
        return -3;
    }

    let init_sym = platform::dlsym(m, initializer as *const c_char);
    let fin_sym = platform::dlsym(m, finalizer as *const c_char);
    if init_sym.is_null() {
        return -4;
    }
    let init: FREInitializer = std::mem::transmute(init_sym);
    let ext_fin = if fin_sym.is_null() {
        None
    } else {
        Some(std::mem::transmute::<*mut c_void, FREFinalizer>(fin_sym))
    };
    let mut data = ptr::null_mut();
    let mut ctx_init: Option<FREContextInitializer> = None;
    let mut ctx_fin: Option<FREContextFinalizer> = None;
    init(&mut data, &mut ctx_init, &mut ctx_fin);
    let Some(ci) = ctx_init else {
        return -4;
    };

    let handle = exts.len() as c_int;
    let mut token = Box::new(handle + 1);
    let tok_ptr = (&mut *token) as *mut c_int as *mut c_void;
    let mut count = 0u32;
    let mut funcs = ptr::null();
    ci(data, b"\0".as_ptr(), tok_ptr, &mut count, &mut funcs);
    ncfre_reset();

    if !platform::ane_post_init(m, path_s) {
        if let Some(cf) = ctx_fin {
            cf(tok_ptr);
        }
        if let Some(ef) = ext_fin {
            ef(data);
        }
        return -5;
    }

    exts.push(NcExt {
        module: m,
        data,
        ctx_fin,
        ext_fin,
        funcs,
        count,
        token,
        is_audio_ipc: false,
    });
    handle
}

#[no_mangle]
pub extern "C" fn ncane_function_count(handle: c_int) -> c_int {
    if handle < 0 {
        return 0;
    }
    EXTS.lock()
        .ok()
        .and_then(|v| v.get(handle as usize).map(|e| e.count as c_int))
        .unwrap_or(0)
}

#[no_mangle]
pub unsafe extern "C" fn ncane_call(
    handle: c_int,
    name: *const u8,
    args: *const u8,
    length: c_int,
    out_length: *mut c_int,
) -> *mut u8 {
    if !out_length.is_null() {
        *out_length = -1;
    }
    if handle < 0 {
        return ptr::null_mut();
    }
    let fn_name = cstr_lossy(name);
    let slice = if args.is_null() || length <= 0 {
        &[][..]
    } else {
        std::slice::from_raw_parts(args, length as usize)
    };

    let mut exts = EXTS.lock().unwrap();
    let Some(e) = exts.get_mut(handle as usize) else {
        return ptr::null_mut();
    };

    if e.is_audio_ipc {
        let sync = audio_fn_is_sync(fn_name);
        let res = if platform::audio_helper_active() {
            platform::audio_helper_call(fn_name, sync, slice)
                .map(|(_, r)| r)
                .unwrap_or(0.0)
        } else {
            0.0
        };
        let rv = if res.is_finite() && res >= 0.0 && res <= 4294967295.0 && res.floor() == res {
            BhFreValue {
                kind: BHFRE_UINT,
                u: res as u32,
                d: 0.0,
                s: ptr::null(),
                length: 0,
                items: ptr::null_mut(),
            }
        } else {
            BhFreValue {
                kind: BHFRE_DOUBLE,
                u: 0,
                d: res,
                s: ptr::null(),
                length: 0,
                items: ptr::null_mut(),
            }
        };
        let mut out = Vec::with_capacity(16);
        encode_fre_val(&mut out, &rv, 0);
        let result = hl_alloc_bytes(out.len() as c_int);
        ptr::copy_nonoverlapping(out.as_ptr(), result, out.len());
        if !out_length.is_null() {
            *out_length = out.len() as c_int;
        }
        return result;
    }

    let mut arena = DopamineArena::new();
    let mut argv = [ptr::null_mut::<BhFreValue>(); 64];
    let mut argc = 0u32;
    let mut pos = 0usize;
    let mut out = Vec::new();
    let tok_ptr = (&mut *e.token) as *mut c_int as *mut c_void;

    if !e.funcs.is_null() {
        for i in 0..(e.count as usize) {
            let f = &*e.funcs.add(i);
            if f.name.is_null()
                || CStr::from_ptr(f.name as *const c_char).to_bytes() != fn_name.as_bytes()
            {
                continue;
            }
            while pos < slice.len() && (argc as usize) < 64 {
                argv[argc as usize] = decode_fre_arg(&mut arena, slice, &mut pos, true);
                argc += 1;
            }
            let val = (f.function)(tok_ptr, f.function_data, argc, argv.as_mut_ptr() as *mut FREObject)
                as *const BhFreValue;
            encode_fre_val(&mut out, val, 0);
            for k in 0..(argc as usize) {
                if !argv[k].is_null() && (*argv[k]).kind == NCFRE_BYTES {
                    encode_fre_val(&mut out, argv[k], 0);
                }
            }
            break;
        }
    }
    for k in 0..(argc as usize) {
        if !argv[k].is_null() && (*argv[k]).kind == NCFRE_BYTES && !(*argv[k]).s.is_null() {
            libc::free((*argv[k]).s as *mut c_void);
            (*argv[k]).s = ptr::null();
        }
    }
    ncfre_reset();

    if !out.is_empty() {
        let result = hl_alloc_bytes(out.len() as c_int);
        ptr::copy_nonoverlapping(out.as_ptr(), result, out.len());
        if !out_length.is_null() {
            *out_length = out.len() as c_int;
        }
        result
    } else {
        ptr::null_mut()
    }
}

#[no_mangle]
pub unsafe extern "C" fn ncane_pop_event(out_handle: *mut c_int, out_length: *mut c_int) -> *mut u8 {
    let mut ctx: *mut c_void = ptr::null_mut();
    let mut code: *mut c_char = ptr::null_mut();
    let mut level: *mut c_char = ptr::null_mut();
    if !out_handle.is_null() {
        *out_handle = -1;
    }
    if !out_length.is_null() {
        *out_length = 0;
    }
    if ncfre_pop_event(&mut ctx, &mut code, &mut level) == 0 {
        return ptr::null_mut();
    }
    if let Ok(exts) = EXTS.lock() {
        for (i, e) in exts.iter().enumerate() {
            if (&*e.token) as *const c_int as *mut c_void == ctx && !out_handle.is_null() {
                *out_handle = i as c_int;
            }
        }
    }
    let cl = if code.is_null() { 0 } else { libc::strlen(code) };
    let ll = if level.is_null() { 0 } else { libc::strlen(level) };
    let total = cl + ll + 2;
    let res = hl_alloc_bytes(total as c_int);
    if !res.is_null() {
        if cl > 0 {
            ptr::copy_nonoverlapping(code as *const u8, res, cl);
        }
        *res.add(cl) = 0;
        if ll > 0 {
            ptr::copy_nonoverlapping(level as *const u8, res.add(cl + 1), ll);
        }
        *res.add(cl + 1 + ll) = 0;
    }
    if !out_length.is_null() {
        *out_length = total as c_int;
    }
    ncfre_free(code as *mut c_void);
    ncfre_free(level as *mut c_void);
    res
}

#[no_mangle]
pub unsafe extern "C" fn ncane_dispose(handle: c_int) {
    if handle < 0 {
        return;
    }
    if let Ok(mut exts) = EXTS.lock() {
        if let Some(e) = exts.get_mut(handle as usize) {
            if e.is_audio_ipc {
                platform::audio_helper_shutdown();
                e.is_audio_ipc = false;
            }
            let tok_ptr = (&mut *e.token) as *mut c_int as *mut c_void;
            if let Some(cf) = e.ctx_fin.take() {
                cf(tok_ptr);
            }
            if let Some(ef) = e.ext_fin.take() {
                ef(e.data);
            }
            e.count = 0;
        }
    }
}

// ---- HashLink vclosure / hl_type ABI introspection for AirCoerce ----

#[repr(C)]
struct HlTypeFun {
    args: *const *const HlType,
    ret: *const HlType,
    nargs: c_int,
}

#[repr(C)]
struct HlTypeObj {
    nfields: c_int,
    nproto: c_int,
    nbindings: c_int,
    name: *const u16, // HashLink uchar is UTF-16 (uint16_t)
}

#[repr(C)]
union HlTypePayload {
    fun: *const HlTypeFun,
    obj: *const HlTypeObj,
    raw: *const c_void,
}

#[repr(C)]
struct HlType {
    kind: c_int,
    payload: HlTypePayload,
}

#[repr(C)]
struct VClosure {
    t: *const HlType,
    fun: *mut c_void,
    has_value: c_int,
}

const HL_HFUN: c_int = 10;
const HL_HOBJ: c_int = 11;

#[no_mangle]
pub unsafe extern "C" fn ncane_arg_is_string(fn_ptr: *const c_void, index: c_int) -> bool {
    let c = fn_ptr as *const VClosure;
    if c.is_null() || (*c).t.is_null() {
        return false;
    }
    let t = &*(*c).t;
    if t.kind != HL_HFUN || t.payload.fun.is_null() {
        return false;
    }
    let fun = &*t.payload.fun;
    if index < 0 || index >= fun.nargs || fun.args.is_null() {
        return false;
    }
    let arg = *fun.args.add(index as usize);
    if arg.is_null() || (*arg).kind != HL_HOBJ || (*arg).payload.obj.is_null() {
        return false;
    }
    let name = (*(*arg).payload.obj).name;
    if name.is_null() {
        return false;
    }
    const K_STRING: [u16; 7] = [b'S' as u16, b't' as u16, b'r' as u16, b'i' as u16, b'n' as u16, b'g' as u16, 0];
    for (i, &ch) in K_STRING.iter().enumerate() {
        if *name.add(i) != ch {
            return false;
        }
    }
    true
}

// ---- Window & OS Helpers ----

#[no_mangle]
pub extern "C" fn ncane_window_flash() {}
#[no_mangle]
pub extern "C" fn ncane_window_foreground() -> bool { true }
#[no_mangle]
pub extern "C" fn ncane_os_version() -> c_int { 15 << 24 }
#[no_mangle]
pub extern "C" fn ncane_screen_dpi() -> c_int { 144 }
#[no_mangle]
pub extern "C" fn ncane_screen_width() -> c_int { platform::screen_width() }
#[no_mangle]
pub extern "C" fn ncane_screen_height() -> c_int { platform::screen_height() }
#[no_mangle]
pub extern "C" fn ncane_clipboard_bitmap(_pixels: *const u8, _width: c_int, _height: c_int) -> bool {
    false
}

#[no_mangle]
pub unsafe extern "C" fn ncane_documents_directory(out_length: *mut c_int) -> *mut u8 {
    let Some(dir) = platform::documents_dir() else {
        if !out_length.is_null() {
            *out_length = 0;
        }
        return ptr::null_mut();
    };
    let n = dir.len();
    let res = hl_alloc_bytes((n + 1) as c_int);
    if !res.is_null() {
        ptr::copy_nonoverlapping(dir.as_ptr(), res, n);
        *res.add(n) = 0;
    }
    if !out_length.is_null() {
        *out_length = n as c_int;
    }
    res
}

#[no_mangle]
pub unsafe extern "C" fn ncane_file_version(_path: *const u8, out_length: *mut c_int) -> *mut u8 {
    let ver = b"51,1,1,4\0";
    let res = hl_alloc_bytes(ver.len() as c_int);
    if !res.is_null() {
        ptr::copy_nonoverlapping(ver.as_ptr(), res, ver.len());
    }
    if !out_length.is_null() {
        *out_length = (ver.len() - 1) as c_int;
    }
    res
}

// ---- Video & Steam P2P Stubs ----

#[no_mangle] pub extern "C" fn ncane_video_open(_u: *const u8) -> c_int { -1 }
#[no_mangle] pub extern "C" fn ncane_video_poll(_h: c_int) -> c_int { 0 }
#[no_mangle] pub extern "C" fn ncane_video_error(_h: c_int) -> c_int { 1 }
#[no_mangle] pub extern "C" fn ncane_video_width(_h: c_int) -> c_int { 0 }
#[no_mangle] pub extern "C" fn ncane_video_height(_h: c_int) -> c_int { 0 }
#[no_mangle] pub extern "C" fn ncane_video_duration(_h: c_int) -> c_double { 0.0 }
#[no_mangle] pub extern "C" fn ncane_video_time(_h: c_int) -> c_double { 0.0 }
#[no_mangle] pub extern "C" fn ncane_video_tick(_h: c_int) -> bool { false }
#[no_mangle] pub extern "C" fn ncane_video_copy(_h: c_int, _b: *mut u8, _w: c_int, _ht: c_int) -> bool { false }
#[no_mangle] pub extern "C" fn ncane_video_volume(_h: c_int, _v: c_double) {}
#[no_mangle] pub extern "C" fn ncane_video_pause(_h: c_int, _p: bool) {}
#[no_mangle] pub extern "C" fn ncane_video_seek(_h: c_int, _t: c_double) {}
#[no_mangle] pub extern "C" fn ncane_video_close(_h: c_int) {}

#[no_mangle] pub extern "C" fn ncane_steam_open() -> c_int { -1 }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_status(n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_link(_id: *const u8, n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub extern "C" fn ncane_steam_pump() {}
#[no_mangle] pub unsafe extern "C" fn ncane_steam_me(n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_friends(n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_avatar(_id: *const u8, w: *mut c_int, h: *mut c_int) -> *mut u8 { if !w.is_null() { *w = 0; } if !h.is_null() { *h = 0; } ptr::null_mut() }
#[no_mangle] pub extern "C" fn ncane_steam_send(_id: *const u8, _d: *const u8, _l: c_int, _ch: c_int, _rel: bool) -> c_int { -1 }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_receive(_ch: c_int, n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub unsafe extern "C" fn ncane_steam_request(n: *mut c_int) -> *mut u8 { if !n.is_null() { *n = 0; } ptr::null_mut() }
#[no_mangle] pub extern "C" fn ncane_steam_accept(_id: *const u8) -> bool { false }
#[no_mangle] pub extern "C" fn ncane_steam_close(_id: *const u8) -> bool { false }
#[no_mangle] pub extern "C" fn ncane_steam_state(_id: *const u8) -> c_int { 0 }

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn math_and_jpeg_exports_work() {
        assert!((bhsound_math1(0, 0.0) - 0.0).abs() < 1e-12);
        assert!((bhsound_math1(1, 0.0) - 1.0).abs() < 1e-12);
        assert!((bhsound_math2(1, 2.0, 3.0) - 8.0).abs() < 1e-12);

        let pixels = vec![0x00FF8040u32; 8 * 8];
        let mut out = vec![0u8; 4096];
        let sz = unsafe {
            bhsound_jpeg_encode(
                pixels.as_ptr() as *const u8,
                8,
                0,
                0,
                8,
                8,
                80,
                out.as_mut_ptr(),
                out.len() as c_int,
            )
        };
        assert!(sz > 100);
        assert_eq!(&out[0..2], &[0xFF, 0xD8]);
        assert_eq!(&out[sz as usize - 2..sz as usize], &[0xFF, 0xD9]);
    }
}
