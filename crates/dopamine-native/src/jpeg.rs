//! Minimal pure-Rust baseline JPEG encoder (YCbCr 4:4:4, 8x8 FDCT, standard Huffman)
//! used by `bhsound_jpeg_encode` to replace `stb_image_write.h`.

use std::f64::consts::PI;

const STD_Y_QUANT: [u8; 64] = [
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
];

const STD_UV_QUANT: [u8; 64] = [
    17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
];

const ZIGZAG: [usize; 64] = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
];

const DC_Y_BITS: [u8; 16] = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0];
const DC_Y_VALS: [u8; 12] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
const DC_UV_BITS: [u8; 16] = [0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0];
const DC_UV_VALS: [u8; 12] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];

const AC_Y_BITS: [u8; 16] = [0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125];
const AC_Y_VALS: [u8; 162] = [
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7,
    0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5,
    0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
    0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
];

const AC_UV_BITS: [u8; 16] = [0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 119];
const AC_UV_VALS: [u8; 162] = [
    0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
    0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xa1, 0xb1, 0xc1, 0x09, 0x23, 0x33, 0x52, 0xf0,
    0x15, 0x62, 0x72, 0xd1, 0x0a, 0x16, 0x24, 0x34, 0xe1, 0x25, 0xf1, 0x17, 0x18, 0x19, 0x1a, 0x26,
    0x27, 0x28, 0x29, 0x2a, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
    0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
    0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
    0x88, 0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5,
    0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3,
    0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda,
    0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
];

struct BitWriter<'a> {
    out: &'a mut Vec<u8>,
    buf: u32,
    bits: u32,
}

impl<'a> BitWriter<'a> {
    fn new(out: &'a mut Vec<u8>) -> Self {
        Self { out, buf: 0, bits: 0 }
    }

    fn write_bits(&mut self, code: u16, len: u8) {
        self.buf = (self.buf << len) | (code as u32 & ((1u32 << len) - 1));
        self.bits += len as u32;
        while self.bits >= 8 {
            self.bits -= 8;
            let b = ((self.buf >> self.bits) & 0xFF) as u8;
            self.out.push(b);
            if b == 0xFF {
                self.out.push(0x00);
            }
        }
    }

    fn flush(&mut self) {
        if self.bits > 0 {
            let pad = (8 - self.bits) as u8;
            self.write_bits((1u16 << pad) - 1, pad);
        }
    }
}

fn build_huff(bits: &[u8; 16], vals: &[u8]) -> [(u16, u8); 256] {
    let mut table = [(0u16, 0u8); 256];
    let mut code = 0u16;
    let mut k = 0usize;
    for len in 1..=16u8 {
        for _ in 0..bits[(len - 1) as usize] {
            table[vals[k] as usize] = (code, len);
            code += 1;
            k += 1;
        }
        code <<= 1;
    }
    table
}

fn scale_quant(base: &[u8; 64], quality: i32) -> [u8; 64] {
    let q = quality.clamp(1, 100);
    let scale = if q < 50 { 5000 / q } else { 200 - q * 2 };
    let mut out = [0u8; 64];
    for i in 0..64 {
        let v = (base[i] as i32 * scale + 50) / 100;
        out[i] = v.clamp(1, 255) as u8;
    }
    out
}

fn fdct_8x8(block: &[f64; 64], cos_tbl: &[[f64; 8]; 8]) -> [f64; 64] {
    let mut tmp = [0.0f64; 64];
    let mut out = [0.0f64; 64];
    for y in 0..8 {
        for u in 0..8 {
            let mut s = 0.0;
            for x in 0..8 {
                s += block[y * 8 + x] * cos_tbl[x][u];
            }
            let cu = if u == 0 { std::f64::consts::FRAC_1_SQRT_2 } else { 1.0 };
            tmp[y * 8 + u] = 0.5 * cu * s;
        }
    }
    for u in 0..8 {
        for v in 0..8 {
            let mut s = 0.0;
            for y in 0..8 {
                s += tmp[y * 8 + u] * cos_tbl[y][v];
            }
            let cv = if v == 0 { std::f64::consts::FRAC_1_SQRT_2 } else { 1.0 };
            out[v * 8 + u] = 0.5 * cv * s;
        }
    }
    out
}

fn encode_val_bits(v: i32) -> (u8, u16) {
    if v == 0 {
        return (0, 0);
    }
    let abs_v = v.unsigned_abs();
    let cat = (32 - abs_v.leading_zeros()) as u8;
    let bits = if v > 0 { v as u16 } else { (v + ((1 << cat) - 1)) as u16 };
    (cat, bits)
}

fn encode_block(
    bw: &mut BitWriter<'_>,
    block: &[f64; 64],
    cos_tbl: &[[f64; 8]; 8],
    quant: &[u8; 64],
    dc_huff: &[(u16, u8); 256],
    ac_huff: &[(u16, u8); 256],
    prev_dc: &mut i32,
) {
    let dct = fdct_8x8(block, cos_tbl);
    let mut zz = [0i32; 64];
    for i in 0..64 {
        let idx = ZIGZAG[i];
        zz[i] = (dct[idx] / quant[idx] as f64).round() as i32;
    }

    let diff = zz[0] - *prev_dc;
    *prev_dc = zz[0];
    let (cat, bits) = encode_val_bits(diff);
    let (hc, hl) = dc_huff[cat as usize];
    bw.write_bits(hc, hl);
    if cat > 0 {
        bw.write_bits(bits, cat);
    }

    let mut last_nz = 63usize;
    while last_nz > 0 && zz[last_nz] == 0 {
        last_nz -= 1;
    }
    let mut i = 1usize;
    while i <= last_nz {
        let mut run = 0u8;
        while i <= last_nz && zz[i] == 0 {
            run += 1;
            i += 1;
            if run == 16 {
                let (hc, hl) = ac_huff[0xF0];
                bw.write_bits(hc, hl);
                run = 0;
            }
        }
        let (cat, bits) = encode_val_bits(zz[i]);
        let sym = ((run << 4) | cat) as usize;
        let (hc, hl) = ac_huff[sym];
        bw.write_bits(hc, hl);
        bw.write_bits(bits, cat);
        i += 1;
    }
    if last_nz < 63 {
        let (hc, hl) = ac_huff[0x00];
        bw.write_bits(hc, hl);
    }
}

/// Encode RGB24 (`width * height * 3`) into a baseline JPEG byte vector.
pub fn encode_rgb_jpeg(rgb: &[u8], width: usize, height: usize, quality: i32) -> Vec<u8> {
    let qy = scale_quant(&STD_Y_QUANT, quality);
    let quv = scale_quant(&STD_UV_QUANT, quality);
    let dc_y = build_huff(&DC_Y_BITS, &DC_Y_VALS);
    let ac_y = build_huff(&AC_Y_BITS, &AC_Y_VALS);
    let dc_uv = build_huff(&DC_UV_BITS, &DC_UV_VALS);
    let ac_uv = build_huff(&AC_UV_BITS, &AC_UV_VALS);

    let mut cos_tbl = [[0.0f64; 8]; 8];
    for x in 0..8 {
        for u in 0..8 {
            cos_tbl[x][u] = (((2 * x + 1) * u) as f64 * PI / 16.0).cos();
        }
    }

    let mut out = Vec::with_capacity(width * height / 2 + 1024);
    // SOI + APP0 (JFIF)
    out.extend_from_slice(&[
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, b'J', b'F', b'I', b'F', 0x00, 0x01, 0x01, 0x00, 0x00,
        0x01, 0x00, 0x01, 0x00, 0x00,
    ]);
    // DQT Y & UV
    for (id, q) in [(0u8, &qy), (1u8, &quv)] {
        out.extend_from_slice(&[0xFF, 0xDB, 0x00, 67, id]);
        for &zi in &ZIGZAG {
            out.push(q[zi]);
        }
    }
    // SOF0 (Baseline 4:4:4)
    out.extend_from_slice(&[
        0xFF,
        0xC0,
        0x00,
        17,
        8,
        (height >> 8) as u8,
        (height & 0xFF) as u8,
        (width >> 8) as u8,
        (width & 0xFF) as u8,
        3,
        1,
        0x11,
        0,
        2,
        0x11,
        1,
        3,
        0x11,
        1,
    ]);
    // DHT tables
    for (id, bits, vals) in [
        (0x00u8, &DC_Y_BITS[..], &DC_Y_VALS[..]),
        (0x10u8, &AC_Y_BITS[..], &AC_Y_VALS[..]),
        (0x01u8, &DC_UV_BITS[..], &DC_UV_VALS[..]),
        (0x11u8, &AC_UV_BITS[..], &AC_UV_VALS[..]),
    ] {
        let len = (3 + bits.len() + vals.len()) as u16;
        out.extend_from_slice(&[0xFF, 0xC4, (len >> 8) as u8, (len & 0xFF) as u8, id]);
        out.extend_from_slice(bits);
        out.extend_from_slice(vals);
    }
    // SOS
    out.extend_from_slice(&[
        0xFF, 0xDA, 0x00, 12, 3, 1, 0x00, 2, 0x11, 3, 0x11, 0x00, 0x3F, 0x00,
    ]);

    let mut bw = BitWriter::new(&mut out);
    let (mut dc_y_prev, mut dc_cb_prev, mut dc_cr_prev) = (0i32, 0i32, 0i32);

    for by in (0..height).step_by(8) {
        for bx in (0..width).step_by(8) {
            let mut y_blk = [0.0f64; 64];
            let mut cb_blk = [0.0f64; 64];
            let mut cr_blk = [0.0f64; 64];
            for dy in 0..8 {
                let sy = (by + dy).min(height - 1);
                for dx in 0..8 {
                    let sx = (bx + dx).min(width - 1);
                    let off = (sy * width + sx) * 3;
                    let r = rgb[off] as f64;
                    let g = rgb[off + 1] as f64;
                    let b = rgb[off + 2] as f64;
                    let i = dy * 8 + dx;
                    y_blk[i] = 0.299 * r + 0.587 * g + 0.114 * b - 128.0;
                    cb_blk[i] = -0.168736 * r - 0.331264 * g + 0.5 * b;
                    cr_blk[i] = 0.5 * r - 0.418688 * g - 0.081312 * b;
                }
            }
            encode_block(&mut bw, &y_blk, &cos_tbl, &qy, &dc_y, &ac_y, &mut dc_y_prev);
            encode_block(&mut bw, &cb_blk, &cos_tbl, &quv, &dc_uv, &ac_uv, &mut dc_cb_prev);
            encode_block(&mut bw, &cr_blk, &cos_tbl, &quv, &dc_uv, &ac_uv, &mut dc_cr_prev);
        }
    }
    bw.flush();
    // EOI
    out.extend_from_slice(&[0xFF, 0xD9]);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn encodes_valid_jfif_markers() {
        let rgb = vec![128u8; 16 * 16 * 3];
        let jpg = encode_rgb_jpeg(&rgb, 16, 16, 85);
        assert!(jpg.len() > 100);
        assert_eq!(&jpg[0..2], &[0xFF, 0xD8]); // SOI
        assert_eq!(&jpg[jpg.len() - 2..], &[0xFF, 0xD9]); // EOI
    }
}
