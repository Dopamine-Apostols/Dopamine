#ifndef DOPAMINE_FAST_H
#define DOPAMINE_FAST_H

#include <stdint.h>
#include <stddef.h>
#include <string.h>

/* Bit-exact WELL512 PRNG stream cipher matching SwzRandom / SwzArchive.hx */
static inline int dopamine_swz_xor_bytes(uint8_t *buf, int len, uint32_t state[16], int index) {
    if (!buf || len <= 0 || !state) return index;
    int idx = index & 15;
    for (int i = 0; i < len; i++) {
        uint32_t a = state[idx];
        uint32_t b = state[(idx + 13) & 15];
        uint32_t c = a ^ (a << 16) ^ b ^ (b << 15);
        b = state[(idx + 9) & 15];
        b ^= (b >> 11);
        state[idx] = b ^ c;
        a = state[idx];
        uint32_t d = a ^ ((a << 5) & 0xDA442D24u);
        idx = (idx + 15) & 15;
        a = state[idx];
        uint32_t w = a ^ (a << 2) ^ (b << 28) ^ c ^ (c << 18) ^ d;
        state[idx] = w;
        buf[i] ^= (uint8_t)((w >> (i & 15)) & 0xFFu);
    }
    return idx;
}

static inline uint32_t dopamine_rotr32(uint32_t x, unsigned int n) {
    return (x >> n) | (x << (32u - n));
}

static const uint32_t DOPAMINE_SHA256_K[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
    0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
    0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
    0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
    0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
    0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

static inline void dopamine_sha256_compress(uint32_t h[8], const uint32_t block[16]) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++) w[i] = block[i];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = dopamine_rotr32(w[i - 15], 7) ^ dopamine_rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = dopamine_rotr32(w[i - 2], 17) ^ dopamine_rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3];
    uint32_t e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t S1 = dopamine_rotr32(e, 6) ^ dopamine_rotr32(e, 11) ^ dopamine_rotr32(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t temp1 = hh + S1 + ch + DOPAMINE_SHA256_K[i] + w[i];
        uint32_t S0 = dopamine_rotr32(a, 2) ^ dopamine_rotr32(a, 13) ^ dopamine_rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t temp2 = S0 + maj;
        hh = g; g = f; f = e; e = d + temp1;
        d = c; c = b; b = a; a = temp1 + temp2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

static inline void dopamine_sha256_hex(const uint32_t h[8], char out_hex[65]) {
    static const char HEX[16] = "0123456789abcdef";
    for (int i = 0; i < 8; i++) {
        uint32_t v = h[i];
        out_hex[i * 8 + 0] = HEX[(v >> 28) & 0xFu];
        out_hex[i * 8 + 1] = HEX[(v >> 24) & 0xFu];
        out_hex[i * 8 + 2] = HEX[(v >> 20) & 0xFu];
        out_hex[i * 8 + 3] = HEX[(v >> 16) & 0xFu];
        out_hex[i * 8 + 4] = HEX[(v >> 12) & 0xFu];
        out_hex[i * 8 + 5] = HEX[(v >> 8) & 0xFu];
        out_hex[i * 8 + 6] = HEX[(v >> 4) & 0xFu];
        out_hex[i * 8 + 7] = HEX[v & 0xFu];
    }
    out_hex[64] = '\0';
}

/* Compresses pre-padded big-endian uint32 word array (matching Crypto.SHA256_Internal) */
static inline void dopamine_sha256_words_hex(const uint32_t *words, int word_count, char out_hex[65]) {
    uint32_t h[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u
    };
    if (words && word_count > 0) {
        int pos = 0;
        while (pos < word_count) {
            if (word_count - pos >= 16) {
                dopamine_sha256_compress(h, words + pos);
            } else {
                uint32_t tail[16];
                memset(tail, 0, sizeof(tail));
                for (int i = 0; i < word_count - pos; i++) tail[i] = words[pos + i];
                dopamine_sha256_compress(h, tail);
            }
            pos += 16;
        }
    }
    dopamine_sha256_hex(h, out_hex);
}

/* Standard FIPS-180-4 SHA-256 on raw bytes -> 64 lowercase hex chars + NUL */
static inline void dopamine_sha256_bytes_hex(const uint8_t *data, size_t len, char out_hex[65]) {
    if (!data) len = 0;
    uint32_t h[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u
    };
    uint32_t w[16];
    size_t pos = 0;
    while (pos + 64 <= len) {
        const uint8_t *p = data + pos;
        for (int i = 0; i < 16; i++) {
            w[i] = ((uint32_t)p[i * 4] << 24) | ((uint32_t)p[i * 4 + 1] << 16)
                 | ((uint32_t)p[i * 4 + 2] << 8) | (uint32_t)p[i * 4 + 3];
        }
        dopamine_sha256_compress(h, w);
        pos += 64;
    }
    uint8_t pad[128];
    size_t rem = len - pos;
    if (rem > 0 && data) memcpy(pad, data + pos, rem);
    pad[rem++] = 0x80u;
    size_t pad_blocks = (rem <= 56) ? 64 : 128;
    memset(pad + rem, 0, pad_blocks - rem);
    uint64_t bit_len = (uint64_t)len * 8u;
    for (int i = 0; i < 8; i++) {
        pad[pad_blocks - 8 + i] = (uint8_t)((bit_len >> (56 - i * 8)) & 0xFFu);
    }
    for (size_t off = 0; off < pad_blocks; off += 64) {
        const uint8_t *p = pad + off;
        for (int i = 0; i < 16; i++) {
            w[i] = ((uint32_t)p[i * 4] << 24) | ((uint32_t)p[i * 4 + 1] << 16)
                 | ((uint32_t)p[i * 4 + 2] << 8) | (uint32_t)p[i * 4 + 3];
        }
        dopamine_sha256_compress(h, w);
    }
    dopamine_sha256_hex(h, out_hex);
}

/* Fast full-buffer 128-bit content hash (2 cross-mixed 64-bit SplitMix/Murmur lanes, >8 GB/s) -> 32 hex chars + NUL */
static inline void dopamine_hash128_hex(const uint8_t *data, size_t len, char out_hex[33]) {
    if (!data) len = 0;
    uint64_t h1 = 0x9e3779b97f4a7c15ULL ^ (uint64_t)len;
    uint64_t h2 = 0xbf58476d1ce4e5b9ULL ^ ((uint64_t)len * 0x94d049bb133111ebULL);
    size_t i = 0;
    while (i + 16 <= len) {
        uint64_t v1, v2;
        memcpy(&v1, data + i, 8);
        memcpy(&v2, data + i + 8, 8);
        h1 ^= v1;
        h1 = (h1 ^ (h1 >> 30)) * 0xbf58476d1ce4e5b9ULL;
        h2 ^= v2;
        h2 = (h2 ^ (h2 >> 27)) * 0x94d049bb133111ebULL;
        h1 += h2;
        h2 += h1;
        i += 16;
    }
    if (i + 8 <= len) {
        uint64_t v1;
        memcpy(&v1, data + i, 8);
        h1 ^= v1;
        h1 = (h1 ^ (h1 >> 30)) * 0xbf58476d1ce4e5b9ULL;
        h2 ^= h1;
        i += 8;
    }
    uint64_t tail = 0;
    size_t rem = len - i;
    if (rem > 0) memcpy(&tail, data + i, rem);
    h2 ^= tail ^ ((uint64_t)rem << 56);
    h1 ^= h2;
    h1 = (h1 ^ (h1 >> 30)) * 0xbf58476d1ce4e5b9ULL;
    h1 = (h1 ^ (h1 >> 27)) * 0x94d049bb133111ebULL;
    h1 ^= (h1 >> 31);
    h2 ^= h1;
    h2 = (h2 ^ (h2 >> 30)) * 0x94d049bb133111ebULL;
    h2 = (h2 ^ (h2 >> 27)) * 0xbf58476d1ce4e5b9ULL;
    h2 ^= (h2 >> 31);
    static const char HEX[16] = "0123456789abcdef";
    for (int j = 0; j < 16; j++) {
        out_hex[j]      = HEX[(h1 >> (60 - j * 4)) & 0xFu];
        out_hex[16 + j] = HEX[(h2 >> (60 - j * 4)) & 0xFu];
    }
    out_hex[32] = '\0';
}

#endif
