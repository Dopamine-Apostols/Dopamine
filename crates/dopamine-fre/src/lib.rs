//! DopamineBH Cross-Platform FlashRuntimeExtensions (FRE) ABI Shim
//!
//! Implements the Adobe AIR native extension C API in Rust so Brawlhalla's native extensions
//! (`SteamAir.framework`, `SoundEngineExtension`, etc.) resolve their dynamic imports cleanly
//! without Adobe AIR installed.

use libc::{c_char, c_double, c_int, c_void};
use std::collections::VecDeque;
use std::ffi::CStr;
use std::ptr;
use std::sync::Mutex;

pub type FREContext = *mut c_void;
pub type FREObject = *mut c_void;

#[repr(u32)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FREResult {
    Ok = 0,
    NoSuchName = 1,
    InvalidObject = 2,
    TypeMismatch = 3,
    ActionScriptError = 4,
    InvalidArgument = 5,
    ReadOnly = 6,
    WrongThread = 7,
    IllegalState = 8,
    InsufficientMemory = 9,
}

#[repr(u32)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FREObjectType {
    Object = 0,
    Number = 1,
    String = 2,
    ByteArray = 3,
    Array = 4,
    Vector = 5,
    BitmapData = 6,
    Boolean = 7,
    Null = 8,
}

#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct FREByteArray {
    pub length: u32,
    pub bytes: *mut u8,
}

#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct FREBitmapData2 {
    pub width: u32,
    pub height: u32,
    pub has_alpha: u32,
    pub is_premultiplied: u32,
    pub line_stride32: u32,
    pub is_inverted_y: u32,
    pub bits32: *mut u32,
}

pub type FREFunction = unsafe extern "C" fn(
    ctx: FREContext,
    function_data: *mut c_void,
    argc: u32,
    argv: *mut FREObject,
) -> FREObject;

#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct FRENamedFunction {
    pub name: *const u8,
    pub function_data: *mut c_void,
    pub function: FREFunction,
}

pub type FREContextInitializer = unsafe extern "C" fn(
    ext_data: *mut c_void,
    ctx_type: *const u8,
    ctx: FREContext,
    num_functions_to_set: *mut u32,
    functions_to_set: *mut *const FRENamedFunction,
);
pub type FREContextFinalizer = unsafe extern "C" fn(ctx: FREContext);
pub type FREInitializer = unsafe extern "C" fn(
    ext_data_to_set: *mut *mut c_void,
    ctx_initializer_to_set: *mut Option<FREContextInitializer>,
    ctx_finalizer_to_set: *mut Option<FREContextFinalizer>,
);
pub type FREFinalizer = unsafe extern "C" fn(ext_data: *mut c_void);

pub const BHFRE_UINT: c_int = 0;
pub const BHFRE_DOUBLE: c_int = 1;
pub const BHFRE_STRING: c_int = 2;
pub const BHFRE_ARRAY: c_int = 3;
pub const BHFRE_NULL: c_int = 4;
pub const NCFRE_BOOL: c_int = 5;
pub const NCFRE_INT: c_int = 6;
pub const NCFRE_BYTES: c_int = 7;

#[repr(C)]
pub struct BhFreValue {
    pub kind: c_int,
    pub u: u32,
    pub d: c_double,
    pub s: *const u8,
    pub length: u32,
    pub items: *mut *mut BhFreValue,
}

// Compile-time ABI layout assertions matching native/common/bhfre.h
const _: () = {
    assert!(std::mem::size_of::<FREResult>() == 4);
    assert!(std::mem::size_of::<FREBitmapData2>() == 24 + std::mem::size_of::<*mut u32>());
};

struct SendPtr(*mut BhFreValue);
unsafe impl Send for SendPtr {}

struct Event {
    ctx: usize,
    code: *mut c_char,
    level: *mut c_char,
}
unsafe impl Send for Event {}

static ARENA: Mutex<Vec<SendPtr>> = Mutex::new(Vec::new());
static EVENTS: Mutex<VecDeque<Event>> = Mutex::new(VecDeque::new());

unsafe fn fresh(kind: c_int) -> *mut BhFreValue {
    let v = libc::calloc(1, std::mem::size_of::<BhFreValue>()) as *mut BhFreValue;
    if v.is_null() {
        return ptr::null_mut();
    }
    (*v).kind = kind;
    if let Ok(mut arena) = ARENA.lock() {
        arena.push(SendPtr(v));
    }
    v
}

unsafe fn copy_text(text: *const u8, limit: usize) -> *mut c_char {
    if text.is_null() {
        return ptr::null_mut();
    }
    let mut n = 0usize;
    while n < limit && *text.add(n) != 0 {
        n += 1;
    }
    let out = libc::malloc(n + 1) as *mut c_char;
    if out.is_null() {
        return ptr::null_mut();
    }
    if n > 0 {
        ptr::copy_nonoverlapping(text, out as *mut u8, n);
    }
    *out.add(n) = 0;
    out
}

unsafe fn reserve_items(v: &mut BhFreValue, need: u32) -> FREResult {
    let cap = v.d as u32;
    if need <= cap {
        return FREResult::Ok;
    }
    let mut grown = if cap != 0 { cap } else { 16 };
    while grown < need {
        grown = match grown.checked_mul(2) {
            Some(x) => x,
            None => return FREResult::InsufficientMemory,
        };
    }
    let items = libc::realloc(
        v.items as *mut c_void,
        std::mem::size_of::<*mut BhFreValue>() * (grown as usize),
    ) as *mut *mut BhFreValue;
    if items.is_null() {
        return FREResult::InsufficientMemory;
    }
    ptr::write_bytes(items.add(cap as usize), 0, (grown - cap) as usize);
    v.items = items;
    v.d = grown as f64;
    FREResult::Ok
}

unsafe fn ensure_byte_capacity(v: &mut BhFreValue, need: u32) -> FREResult {
    let cap = v.d as u32;
    if need <= cap && !v.s.is_null() {
        return FREResult::Ok;
    }
    let mut grown = if cap != 0 { cap } else { 64 };
    while grown < need {
        grown = match grown.checked_mul(2) {
            Some(x) => x,
            None => return FREResult::InsufficientMemory,
        };
    }
    let buf = libc::realloc(v.s as *mut c_void, grown as usize) as *mut u8;
    if buf.is_null() {
        return FREResult::InsufficientMemory;
    }
    if grown > cap {
        ptr::write_bytes(buf.add(cap as usize), 0, (grown - cap) as usize);
    }
    v.s = buf;
    v.d = grown as f64;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn ncfre_reset() {
    if let Ok(mut arena) = ARENA.lock() {
        for SendPtr(v) in arena.drain(..) {
            if !v.is_null() {
                libc::free((*v).s as *mut c_void);
                libc::free((*v).items as *mut c_void);
                libc::free(v as *mut c_void);
            }
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn ncfre_pop_event(
    ctx: *mut *mut c_void,
    code: *mut *mut c_char,
    level: *mut *mut c_char,
) -> c_int {
    let ev = EVENTS.lock().ok().and_then(|mut q| q.pop_front());
    let Some(e) = ev else {
        return 0;
    };
    if !ctx.is_null() {
        *ctx = e.ctx as *mut c_void;
    }
    if !code.is_null() {
        *code = e.code;
    }
    if !level.is_null() {
        *level = e.level;
    }
    1
}

#[no_mangle]
pub unsafe extern "C" fn ncfre_free(p: *mut c_void) {
    libc::free(p);
}

#[no_mangle]
pub unsafe extern "C" fn FREDispatchStatusEventAsync(
    ctx: FREContext,
    code: *const u8,
    level: *const u8,
) -> FREResult {
    if code.is_null() || level.is_null() {
        return FREResult::InvalidArgument;
    }
    let e = Event {
        ctx: ctx as usize,
        code: copy_text(code, usize::MAX),
        level: copy_text(level, usize::MAX),
    };
    if let Ok(mut q) = EVENTS.lock() {
        q.push_back(e);
    }
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectType(
    object: FREObject,
    object_type: *mut FREObjectType,
) -> FREResult {
    if object_type.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = object as *const BhFreValue;
    if v.is_null() || (*v).kind == BHFRE_NULL {
        *object_type = FREObjectType::Null;
        return FREResult::Ok;
    }
    *object_type = match (*v).kind {
        BHFRE_UINT | NCFRE_INT | BHFRE_DOUBLE => FREObjectType::Number,
        NCFRE_BOOL => FREObjectType::Boolean,
        BHFRE_STRING => FREObjectType::String,
        BHFRE_ARRAY => FREObjectType::Array,
        NCFRE_BYTES => FREObjectType::ByteArray,
        _ => FREObjectType::Object,
    };
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectAsInt32(object: FREObject, value: *mut i32) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = &*v;
    if v.kind == NCFRE_INT {
        *value = v.u as i32;
        return FREResult::Ok;
    }
    if v.kind == BHFRE_UINT && v.u <= 0x7fff_ffff {
        *value = v.u as i32;
        return FREResult::Ok;
    }
    if v.kind == BHFRE_DOUBLE
        && v.d >= -2147483648.0
        && v.d <= 2147483647.0
        && v.d == (v.d as i32) as f64
    {
        *value = v.d as i32;
        return FREResult::Ok;
    }
    FREResult::TypeMismatch
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectAsUint32(object: FREObject, value: *mut u32) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = &*v;
    if v.kind == BHFRE_UINT || v.kind == NCFRE_INT {
        *value = v.u;
        return FREResult::Ok;
    }
    if v.kind == BHFRE_DOUBLE
        && v.d >= 0.0
        && v.d <= 4294967295.0
        && v.d == (v.d as u32) as f64
    {
        *value = v.d as u32;
        return FREResult::Ok;
    }
    FREResult::TypeMismatch
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectAsDouble(object: FREObject, value: *mut f64) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = &*v;
    match v.kind {
        BHFRE_DOUBLE => {
            *value = v.d;
            FREResult::Ok
        }
        BHFRE_UINT => {
            *value = v.u as f64;
            FREResult::Ok
        }
        NCFRE_INT => {
            *value = (v.u as i32) as f64;
            FREResult::Ok
        }
        _ => FREResult::TypeMismatch,
    }
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectAsBool(object: FREObject, value: *mut u32) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = &*v;
    match v.kind {
        BHFRE_UINT | NCFRE_BOOL | NCFRE_INT => {
            *value = if v.u != 0 { 1 } else { 0 };
            FREResult::Ok
        }
        BHFRE_DOUBLE => {
            *value = if v.d != 0.0 { 1 } else { 0 };
            FREResult::Ok
        }
        _ => FREResult::TypeMismatch,
    }
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectAsUTF8(
    object: FREObject,
    length: *mut u32,
    value: *mut *const u8,
) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() || length.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = &*v;
    if v.kind != BHFRE_STRING {
        return FREResult::TypeMismatch;
    }
    *length = v.length;
    *value = if !v.s.is_null() {
        v.s
    } else {
        b"\0".as_ptr()
    };
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObjectFromBool(value: u32, object: *mut FREObject) -> FREResult {
    if object.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = fresh(NCFRE_BOOL);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    (*v).u = if value != 0 { 1 } else { 0 };
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObjectFromInt32(value: i32, object: *mut FREObject) -> FREResult {
    if object.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = fresh(NCFRE_INT);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    (*v).u = value as u32;
    (*v).d = value as f64;
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObjectFromUint32(value: u32, object: *mut FREObject) -> FREResult {
    if object.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = fresh(BHFRE_UINT);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    (*v).u = value;
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObjectFromDouble(value: f64, object: *mut FREObject) -> FREResult {
    if object.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = fresh(BHFRE_DOUBLE);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    (*v).d = value;
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObjectFromUTF8(
    length: u32,
    value: *const u8,
    object: *mut FREObject,
) -> FREResult {
    if object.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    let v = fresh(BHFRE_STRING);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    let copied = copy_text(value, length as usize);
    (*v).s = copied as *const u8;
    (*v).length = if copied.is_null() {
        0
    } else {
        libc::strlen(copied) as u32
    };
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRENewObject(
    class_name: *const u8,
    _argc: u32,
    _argv: *mut FREObject,
    object: *mut FREObject,
    thrown_exception: *mut FREObject,
) -> FREResult {
    if !thrown_exception.is_null() {
        *thrown_exception = ptr::null_mut();
    }
    if object.is_null() || class_name.is_null() {
        return FREResult::InvalidArgument;
    }
    let cname = CStr::from_ptr(class_name as *const c_char);
    if cname.to_bytes() == b"flash.utils.ByteArray" {
        let v = fresh(NCFRE_BYTES);
        if v.is_null() {
            return FREResult::InsufficientMemory;
        }
        *object = v as FREObject;
        return FREResult::Ok;
    }
    let v = fresh(BHFRE_ARRAY);
    if v.is_null() {
        return FREResult::InsufficientMemory;
    }
    (*v).s = copy_text(class_name, usize::MAX) as *const u8;
    *object = v as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREGetArrayLength(
    array_or_vector: FREObject,
    length: *mut u32,
) -> FREResult {
    let v = array_or_vector as *const BhFreValue;
    if v.is_null() || length.is_null() {
        return FREResult::InvalidArgument;
    }
    if (*v).kind != BHFRE_ARRAY {
        return FREResult::TypeMismatch;
    }
    *length = (*v).length;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRESetArrayLength(array_or_vector: FREObject, length: u32) -> FREResult {
    let v = array_or_vector as *mut BhFreValue;
    if v.is_null() {
        return FREResult::InvalidArgument;
    }
    if (*v).kind != BHFRE_ARRAY {
        return FREResult::TypeMismatch;
    }
    let r = reserve_items(&mut *v, length);
    if r != FREResult::Ok {
        return r;
    }
    if length < (*v).length {
        ptr::write_bytes(
            (*v).items.add(length as usize),
            0,
            ((*v).length - length) as usize,
        );
    }
    (*v).length = length;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREGetArrayElementAt(
    array_or_vector: FREObject,
    index: u32,
    value: *mut FREObject,
) -> FREResult {
    let v = array_or_vector as *const BhFreValue;
    if v.is_null() || value.is_null() {
        return FREResult::InvalidArgument;
    }
    if (*v).kind != BHFRE_ARRAY {
        return FREResult::TypeMismatch;
    }
    if index >= (*v).length {
        return FREResult::InvalidArgument;
    }
    *value = *(*v).items.add(index as usize) as FREObject;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRESetArrayElementAt(
    array_or_vector: FREObject,
    index: u32,
    value: FREObject,
) -> FREResult {
    let v = array_or_vector as *mut BhFreValue;
    if v.is_null() || index == u32::MAX {
        return FREResult::InvalidArgument;
    }
    if (*v).kind != BHFRE_ARRAY {
        return FREResult::TypeMismatch;
    }
    let r = reserve_items(&mut *v, index + 1);
    if r != FREResult::Ok {
        return r;
    }
    *(*v).items.add(index as usize) = value as *mut BhFreValue;
    if index >= (*v).length {
        (*v).length = index + 1;
    }
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREAcquireByteArray(
    object: FREObject,
    byte_array_to_set: *mut FREByteArray,
) -> FREResult {
    let v = object as *mut BhFreValue;
    if v.is_null() || byte_array_to_set.is_null() {
        return FREResult::InvalidArgument;
    }
    if (*v).kind != NCFRE_BYTES {
        return FREResult::TypeMismatch;
    }
    if (*v).s.is_null() && (*v).length > 0 {
        let r = ensure_byte_capacity(&mut *v, (*v).length);
        if r != FREResult::Ok {
            return r;
        }
    }
    (*byte_array_to_set).length = (*v).length;
    (*byte_array_to_set).bytes = (*v).s as *mut u8;
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREReleaseByteArray(object: FREObject) -> FREResult {
    let v = object as *const BhFreValue;
    if v.is_null() {
        return FREResult::InvalidArgument;
    }
    if (*v).kind == NCFRE_BYTES {
        FREResult::Ok
    } else {
        FREResult::TypeMismatch
    }
}

#[no_mangle]
pub unsafe extern "C" fn FREGetObjectProperty(
    object: FREObject,
    property_name: *const u8,
    property_value: *mut FREObject,
    thrown_exception: *mut FREObject,
) -> FREResult {
    if !thrown_exception.is_null() {
        *thrown_exception = ptr::null_mut();
    }
    let v = object as *const BhFreValue;
    if v.is_null() || property_name.is_null() || property_value.is_null() {
        return FREResult::InvalidArgument;
    }
    let prop = CStr::from_ptr(property_name as *const c_char).to_bytes();
    if (*v).kind == NCFRE_BYTES {
        if prop == b"length" {
            return FRENewObjectFromUint32((*v).length, property_value);
        }
        if prop == b"position" {
            return FRENewObjectFromUint32((*v).u, property_value);
        }
        if prop == b"bytesAvailable" {
            let avail = (*v).length.saturating_sub((*v).u);
            return FRENewObjectFromUint32(avail, property_value);
        }
    } else if (*v).kind == BHFRE_ARRAY && prop == b"length" {
        return FRENewObjectFromUint32((*v).length, property_value);
    }
    *property_value = ptr::null_mut();
    FREResult::NoSuchName
}

#[no_mangle]
pub unsafe extern "C" fn FRESetObjectProperty(
    object: FREObject,
    property_name: *const u8,
    property_value: FREObject,
    thrown_exception: *mut FREObject,
) -> FREResult {
    if !thrown_exception.is_null() {
        *thrown_exception = ptr::null_mut();
    }
    let v = object as *mut BhFreValue;
    if v.is_null() || property_name.is_null() {
        return FREResult::InvalidArgument;
    }
    let prop = CStr::from_ptr(property_name as *const c_char).to_bytes();
    if (*v).kind == NCFRE_BYTES {
        let mut num = 0u32;
        if prop == b"length" {
            if FREGetObjectAsUint32(property_value, &mut num) != FREResult::Ok {
                return FREResult::TypeMismatch;
            }
            let r = ensure_byte_capacity(&mut *v, num);
            if r != FREResult::Ok {
                return r;
            }
            if num > (*v).length {
                ptr::write_bytes(
                    ((*v).s as *mut u8).add((*v).length as usize),
                    0,
                    (num - (*v).length) as usize,
                );
            }
            (*v).length = num;
            if (*v).u > (*v).length {
                (*v).u = (*v).length;
            }
            return FREResult::Ok;
        }
        if prop == b"position" {
            if FREGetObjectAsUint32(property_value, &mut num) != FREResult::Ok {
                return FREResult::TypeMismatch;
            }
            (*v).u = num;
            return FREResult::Ok;
        }
    }
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRECallObjectMethod(
    object: FREObject,
    method_name: *const u8,
    argc: u32,
    argv: *mut FREObject,
    result: *mut FREObject,
    thrown_exception: *mut FREObject,
) -> FREResult {
    if !thrown_exception.is_null() {
        *thrown_exception = ptr::null_mut();
    }
    if !result.is_null() {
        *result = ptr::null_mut();
    }
    let v = object as *mut BhFreValue;
    if v.is_null() || method_name.is_null() {
        return FREResult::InvalidArgument;
    }
    let meth = CStr::from_ptr(method_name as *const c_char).to_bytes();
    if (*v).kind == NCFRE_BYTES {
        if meth == b"clear" {
            (*v).length = 0;
            (*v).u = 0;
            return FREResult::Ok;
        }
        if meth == b"writeBytes" && argc >= 1 && !argv.is_null() {
            let src = *argv as *const BhFreValue;
            if src.is_null() || (*src).kind != NCFRE_BYTES {
                return FREResult::TypeMismatch;
            }
            let mut off = 0u32;
            let mut len = 0u32;
            if argc >= 2 {
                let _ = FREGetObjectAsUint32(*argv.add(1), &mut off);
            }
            if argc >= 3 {
                let _ = FREGetObjectAsUint32(*argv.add(2), &mut len);
            }
            if off > (*src).length {
                return FREResult::InvalidArgument;
            }
            if len == 0 || off.saturating_add(len) > (*src).length {
                len = (*src).length - off;
            }
            let need = (*v).u.saturating_add(len);
            let r = ensure_byte_capacity(&mut *v, need);
            if r != FREResult::Ok {
                return r;
            }
            if len > 0 && !(*src).s.is_null() {
                ptr::copy_nonoverlapping(
                    (*src).s.add(off as usize),
                    ((*v).s as *mut u8).add((*v).u as usize),
                    len as usize,
                );
            }
            (*v).u += len;
            if (*v).u > (*v).length {
                (*v).length = (*v).u;
            }
            return FREResult::Ok;
        }
    }
    FREResult::NoSuchName
}

#[no_mangle]
pub unsafe extern "C" fn FREGetContextNativeData(
    _ctx: FREContext,
    native_data: *mut *mut c_void,
) -> FREResult {
    if !native_data.is_null() {
        *native_data = ptr::null_mut();
    }
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRESetContextNativeData(
    _ctx: FREContext,
    _native_data: *mut c_void,
) -> FREResult {
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREGetContextActionScriptData(
    _ctx: FREContext,
    action_script_data: *mut FREObject,
) -> FREResult {
    if !action_script_data.is_null() {
        *action_script_data = ptr::null_mut();
    }
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FRESetContextActionScriptData(
    _ctx: FREContext,
    _action_script_data: FREObject,
) -> FREResult {
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREAcquireBitmapData2(
    _object: FREObject,
    descriptor_to_set: *mut FREBitmapData2,
) -> FREResult {
    if !descriptor_to_set.is_null() {
        ptr::write_bytes(descriptor_to_set, 0, 1);
    }
    FREResult::InvalidObject
}

#[no_mangle]
pub unsafe extern "C" fn FREReleaseBitmapData(_object: FREObject) -> FREResult {
    FREResult::Ok
}

#[no_mangle]
pub unsafe extern "C" fn FREInvalidateBitmapDataRect(
    _object: FREObject,
    _x: u32,
    _y: u32,
    _w: u32,
    _h: u32,
) -> FREResult {
    FREResult::Ok
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fre_abi_roundtrip() {
        unsafe {
            let mut s: FREObject = ptr::null_mut();
            let mut u: FREObject = ptr::null_mut();
            let mut ba: FREObject = ptr::null_mut();
            let mut len_obj: FREObject = ptr::null_mut();
            let mut n = 0u32;
            let mut utf8: *const u8 = ptr::null();

            assert_eq!(FRENewObjectFromUTF8(10, b"DopamineBH\0".as_ptr(), &mut s), FREResult::Ok);
            assert_eq!(FREGetObjectAsUTF8(s, &mut n, &mut utf8), FREResult::Ok);
            assert_eq!(n, 10);
            assert_eq!(CStr::from_ptr(utf8 as *const c_char).to_bytes(), b"DopamineBH");

            assert_eq!(FRENewObjectFromUint32(291550, &mut u), FREResult::Ok);
            assert_eq!(FREGetObjectAsUint32(u, &mut n), FREResult::Ok);
            assert_eq!(n, 291550);

            let mut dbl: FREObject = ptr::null_mut();
            let mut dv = 0.0f64;
            assert_eq!(FRENewObjectFromDouble(75.5, &mut dbl), FREResult::Ok);
            assert_eq!(FREGetObjectAsDouble(dbl, &mut dv), FREResult::Ok);
            assert!((dv - 75.5).abs() < 1e-9);
            assert_eq!(FREGetObjectAsDouble(u, &mut dv), FREResult::Ok);
            assert!((dv - 291550.0).abs() < 1e-9);

            let mut arr: FREObject = ptr::null_mut();
            let mut elem: FREObject = ptr::null_mut();
            assert_eq!(FRENewObject(b"Array\0".as_ptr(), 0, ptr::null_mut(), &mut arr, ptr::null_mut()), FREResult::Ok);
            assert_eq!(FRESetArrayElementAt(arr, 0, u), FREResult::Ok);
            assert_eq!(FREGetArrayElementAt(arr, 0, &mut elem), FREResult::Ok);
            assert_eq!(elem, u);

            assert_eq!(FRENewObject(b"flash.utils.ByteArray\0".as_ptr(), 0, ptr::null_mut(), &mut ba, ptr::null_mut()), FREResult::Ok);
            assert_eq!(FRENewObjectFromUint32(16, &mut len_obj), FREResult::Ok);
            assert_eq!(FRESetObjectProperty(ba, b"length\0".as_ptr(), len_obj, ptr::null_mut()), FREResult::Ok);
            let mut raw = FREByteArray { length: 0, bytes: ptr::null_mut() };
            assert_eq!(FREAcquireByteArray(ba, &mut raw), FREResult::Ok);
            assert_eq!(raw.length, 16);
            assert!(!raw.bytes.is_null());
            *raw.bytes = 0xAB;
            assert_eq!(FREReleaseByteArray(ba), FREResult::Ok);

            let mut fake_ctx: c_int = 42;
            assert_eq!(
                FREDispatchStatusEventAsync(&mut fake_ctx as *mut c_int as FREContext, b"1\0".as_ptr(), b"OK\0".as_ptr()),
                FREResult::Ok
            );
            let mut ctx_out: *mut c_void = ptr::null_mut();
            let mut code: *mut c_char = ptr::null_mut();
            let mut level: *mut c_char = ptr::null_mut();
            assert_eq!(ncfre_pop_event(&mut ctx_out, &mut code, &mut level), 1);
            assert_eq!(ctx_out, &mut fake_ctx as *mut c_int as *mut c_void);
            assert_eq!(CStr::from_ptr(code).to_bytes(), b"1");
            assert_eq!(CStr::from_ptr(level).to_bytes(), b"OK");
            ncfre_free(code as *mut c_void);
            ncfre_free(level as *mut c_void);
            ncfre_reset();
        }
    }
}
