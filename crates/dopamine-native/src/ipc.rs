//! Shared framed binary wire protocol & FRE value codec between DopamineBH
//! and out-of-process Wwise audio helpers.

use dopamine_fre::{
    BhFreValue, BHFRE_ARRAY, BHFRE_DOUBLE, BHFRE_NULL, BHFRE_STRING, BHFRE_UINT, NCFRE_BOOL,
    NCFRE_BYTES, NCFRE_INT,
};
use libc::c_void;
use std::ptr;

pub const DOPAMINE_AUDIO_OP_LOAD: u8 = 1;
pub const DOPAMINE_AUDIO_OP_CALL: u8 = 2;
pub const DOPAMINE_AUDIO_OP_COUNT: u8 = 3;
pub const DOPAMINE_AUDIO_OP_DISPOSE: u8 = 4;
pub const DOPAMINE_AUDIO_HDR_BYTES: usize = 8;
pub const DOPAMINE_AUDIO_REP_BYTES: usize = 12;
pub const DOPAMINE_AUDIO_MAX_NAME: usize = 4096;
pub const DOPAMINE_AUDIO_MAX_PAYLOAD: usize = 16 << 20;

pub fn audio_fn_is_sync(fn_name: &str) -> u8 {
    match fn_name {
        "Init" | "SetBasePath" | "LoadBank" | "UnloadBank" | "RegisterGameObj" | "PostEvent" => 1,
        _ => 0,
    }
}

/// Arena allocator for temporary C-ABI `BhFreValue` arguments during an ANE call.
pub struct DopamineArena {
    blocks: Vec<*mut c_void>,
}

impl DopamineArena {
    pub fn new() -> Self {
        Self {
            blocks: Vec::with_capacity(16),
        }
    }

    pub unsafe fn alloc_zeroed(&mut self, size: usize) -> *mut c_void {
        let p = libc::calloc(1, size.max(1));
        if !p.is_null() {
            self.blocks.push(p);
        }
        p
    }
}

impl Default for DopamineArena {
    fn default() -> Self {
        Self::new()
    }
}

impl Drop for DopamineArena {
    fn drop(&mut self) {
        for p in self.blocks.drain(..) {
            unsafe { libc::free(p) };
        }
    }
}

/// Decode a single FRE argument from wire bytes into arena-allocated `BhFreValue`.
/// When `alloc_bytes_separately` is true (used by in-process `ncane_call` so ByteArray
/// can be grown/reallocated by `FREAcquireByteArray`/`FRESetObjectProperty`), `NCFRE_BYTES`
/// allocates its buffer with standalone `calloc` rather than the arena.
pub unsafe fn decode_fre_arg(
    arena: &mut DopamineArena,
    buf: &[u8],
    pos: &mut usize,
    alloc_bytes_separately: bool,
) -> *mut BhFreValue {
    if *pos >= buf.len() {
        return ptr::null_mut();
    }
    let v = arena.alloc_zeroed(std::mem::size_of::<BhFreValue>()) as *mut BhFreValue;
    if v.is_null() {
        return ptr::null_mut();
    }
    let kind = buf[*pos] as i32;
    *pos += 1;
    (*v).kind = kind;

    match kind {
        BHFRE_UINT | NCFRE_INT => {
            if *pos + 4 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            (*v).u = u32::from_ne_bytes(buf[*pos..*pos + 4].try_into().unwrap());
            *pos += 4;
        }
        NCFRE_BOOL => {
            if *pos + 1 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            (*v).u = if buf[*pos] != 0 { 1 } else { 0 };
            *pos += 1;
        }
        BHFRE_DOUBLE => {
            if *pos + 8 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            (*v).d = f64::from_ne_bytes(buf[*pos..*pos + 8].try_into().unwrap());
            *pos += 8;
        }
        BHFRE_STRING => {
            if *pos + 4 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            let slen = u32::from_ne_bytes(buf[*pos..*pos + 4].try_into().unwrap());
            *pos += 4;
            if *pos + (slen as usize) > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            let s = arena.alloc_zeroed(slen as usize + 1) as *mut u8;
            if s.is_null() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            if slen > 0 {
                ptr::copy_nonoverlapping(buf.as_ptr().add(*pos), s, slen as usize);
            }
            *pos += slen as usize;
            (*v).length = slen;
            (*v).s = s;
        }
        BHFRE_ARRAY => {
            if *pos + 4 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            let alen = u32::from_ne_bytes(buf[*pos..*pos + 4].try_into().unwrap());
            *pos += 4;
            let items = arena.alloc_zeroed(std::mem::size_of::<*mut BhFreValue>() * (alen as usize + 1))
                as *mut *mut BhFreValue;
            if items.is_null() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            (*v).length = alen;
            (*v).items = items;
            for i in 0..(alen as usize) {
                *items.add(i) = decode_fre_arg(arena, buf, pos, alloc_bytes_separately);
            }
        }
        NCFRE_BYTES => {
            if *pos + 8 > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            let blen = u32::from_ne_bytes(buf[*pos..*pos + 4].try_into().unwrap());
            let bpos = u32::from_ne_bytes(buf[*pos + 4..*pos + 8].try_into().unwrap());
            *pos += 8;
            if *pos + (blen as usize) > buf.len() {
                (*v).kind = BHFRE_NULL;
                return v;
            }
            (*v).length = blen;
            (*v).u = bpos;
            if alloc_bytes_separately {
                let cap = (blen as usize).max(64);
                let data = libc::calloc(1, cap) as *mut u8;
                if !data.is_null() && blen > 0 {
                    ptr::copy_nonoverlapping(buf.as_ptr().add(*pos), data, blen as usize);
                }
                *pos += blen as usize;
                (*v).s = data;
                (*v).d = if data.is_null() { 0.0 } else { cap as f64 };
                if data.is_null() {
                    (*v).length = 0;
                }
                if (*v).u > (*v).length {
                    (*v).u = (*v).length;
                }
            } else {
                let s = arena.alloc_zeroed(blen as usize + 1) as *mut u8;
                if s.is_null() {
                    (*v).kind = BHFRE_NULL;
                    return v;
                }
                if blen > 0 {
                    ptr::copy_nonoverlapping(buf.as_ptr().add(*pos), s, blen as usize);
                }
                *pos += blen as usize;
                (*v).s = s;
            }
        }
        _ => {
            (*v).kind = BHFRE_NULL;
        }
    }
    v
}

pub unsafe fn encode_fre_val(out: &mut Vec<u8>, v: *const BhFreValue, depth: u32) {
    if v.is_null() || depth > 16 {
        out.push(BHFRE_NULL as u8);
        return;
    }
    let v = &*v;
    match v.kind {
        BHFRE_UINT | NCFRE_INT => {
            out.push(v.kind as u8);
            out.extend_from_slice(&v.u.to_ne_bytes());
        }
        NCFRE_BOOL => {
            out.push(NCFRE_BOOL as u8);
            out.push(if v.u != 0 { 1 } else { 0 });
        }
        BHFRE_DOUBLE => {
            out.push(BHFRE_DOUBLE as u8);
            out.extend_from_slice(&v.d.to_ne_bytes());
        }
        BHFRE_STRING => {
            out.push(BHFRE_STRING as u8);
            out.extend_from_slice(&v.length.to_ne_bytes());
            if v.length > 0 && !v.s.is_null() {
                out.extend_from_slice(std::slice::from_raw_parts(v.s, v.length as usize));
            }
        }
        BHFRE_ARRAY => {
            out.push(BHFRE_ARRAY as u8);
            let cname_len = if v.s.is_null() {
                0u32
            } else {
                libc::strlen(v.s as *const libc::c_char) as u32
            };
            out.extend_from_slice(&cname_len.to_ne_bytes());
            if cname_len > 0 {
                out.extend_from_slice(std::slice::from_raw_parts(v.s, cname_len as usize));
            }
            out.extend_from_slice(&v.length.to_ne_bytes());
            for i in 0..(v.length as usize) {
                encode_fre_val(out, *v.items.add(i), depth + 1);
            }
        }
        NCFRE_BYTES => {
            out.push(NCFRE_BYTES as u8);
            out.extend_from_slice(&v.length.to_ne_bytes());
            out.extend_from_slice(&v.u.to_ne_bytes());
            if v.length > 0 && !v.s.is_null() {
                out.extend_from_slice(std::slice::from_raw_parts(v.s, v.length as usize));
            }
        }
        _ => {
            out.push(BHFRE_NULL as u8);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::CStr;

    #[test]
    fn ipc_wire_codec_roundtrip() {
        assert_eq!(audio_fn_is_sync("Init"), 1);
        assert_eq!(audio_fn_is_sync("LoadBank"), 1);
        assert_eq!(audio_fn_is_sync("PostEvent"), 1);
        assert_eq!(audio_fn_is_sync("RenderAudio"), 0);
        assert_eq!(audio_fn_is_sync("SetRtpcValue"), 0);

        let mut wire = Vec::new();
        wire.push(BHFRE_UINT as u8);
        wire.extend_from_slice(&291550u32.to_ne_bytes());
        wire.push(BHFRE_STRING as u8);
        wire.extend_from_slice(&8u32.to_ne_bytes());
        wire.extend_from_slice(b"Init.bnk");
        wire.push(NCFRE_BOOL as u8);
        wire.push(1u8);

        let mut arena = DopamineArena::new();
        let mut pos = 0usize;
        unsafe {
            let v0 = decode_fre_arg(&mut arena, &wire, &mut pos, false);
            let v1 = decode_fre_arg(&mut arena, &wire, &mut pos, false);
            let v2 = decode_fre_arg(&mut arena, &wire, &mut pos, false);
            assert_eq!(pos, wire.len());
            assert_eq!((*v0).kind, BHFRE_UINT);
            assert_eq!((*v0).u, 291550);
            assert_eq!((*v1).kind, BHFRE_STRING);
            assert_eq!((*v1).length, 8);
            assert_eq!(
                CStr::from_ptr((*v1).s as *const libc::c_char).to_bytes(),
                b"Init.bnk"
            );
            assert_eq!((*v2).kind, NCFRE_BOOL);
            assert_eq!((*v2).u, 1);
        }
    }
}
