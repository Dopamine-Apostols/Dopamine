/*
 * DopamineBH Steam EncryptedAppTicket reproduction.
 *
 * The official Mac client's SteamAir ANE attests the 7 files listed below by
 * SHA-256 and passes the resulting 234-byte blob to
 * ISteamUser::RequestEncryptedAppTicket.  We do the same against the official
 * libsteam_api.dylib, so the server sees an identical ticket.
 */
#include "dopamine_steam.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define DS_PATH       4096
#define DS_UD_LEN     234
#define DS_TICKET_MAX 1024
#define DS_FILE_COUNT 7
#define DS_APPID_A    "202149"   /* app context used by the shipped SteamAir ANE */
#define DS_APPID_B    "291550"   /* Brawlhalla's Steam manifest id */

/*
 * ASSUMPTION: userdata framing is 0x65 0x6d, then per file 0x01 + 32-byte
 * word-reversed SHA-256, then 0x00.  The "10-byte header" is the 2 magic bytes
 * + 7 per-file markers + 1 terminator (interleaved with the 224 digest bytes).
 * verify by: diff the printed userdata hex against bytes 29..262 of the
 * captured official 0x0014 packet; set DOPAMINE_STEAM_CANONICAL_SHA=1 to test
 * the non-word-reversed variant in one run.
 */
static const char *DS_FILES[DS_FILE_COUNT] = {
    "MacOS/Brawlhalla",
    "Resources/BrawlhallaAir.swf",
    "Resources/Dynamic.swz",
    "Resources/Engine.swz",
    "Resources/Game.swz",
    "Resources/Init.swz",
    "Resources/META-INF/AIR/extensions/RawData/META-INF/ANE/MacOS-x86-64/RawData.framework/RawData",
};

#if defined(_WIN32)

int dopamine_steam_find_base(char *out, size_t cap) { (void)out; (void)cap; return 0; }
int dopamine_steam_init(void) { fprintf(stderr, "steam: unsupported on this platform\n"); return 0; }
int dopamine_steam_request(void) { return 0; }
int dopamine_steam_pump(void) { return 0; }
int dopamine_steam_state(void) { return -1; }
int dopamine_steam_take_event(void) { return 0; }
int dopamine_steam_ticket(const uint8_t **bytes, int *len) { (void)bytes; *len = 0; return 0; }
int dopamine_steam_persona(char *out, size_t cap) { if (cap) out[0] = 0; return 0; }
int dopamine_steam_persona_id(char *out, size_t cap) { if (cap) out[0] = 0; return 0; }
int dopamine_steam_steam_id(char *out, size_t cap) { if (cap) out[0] = 0; return 0; }
int dopamine_steam_language(char *out, size_t cap) { if (cap) out[0] = 0; return 0; }
int dopamine_steam_userdata(char *hex, size_t cap) { if (cap) hex[0] = 0; return 0; }
void dopamine_steam_shutdown(void) {}

#else

#include <dlfcn.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>

/* ------------------------------------------------------------------ SHA-256 */

typedef struct {
    uint32_t h[8];
    uint64_t bits;
    uint8_t  buf[64];
    size_t   len;
} ds_sha256;

static const uint32_t DS_K[64] = {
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
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u,
};

static uint32_t ds_rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

static void ds_block(ds_sha256 *c, const uint8_t *p) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++) {
        w[i] = ((uint32_t)p[4 * i] << 24) | ((uint32_t)p[4 * i + 1] << 16) |
               ((uint32_t)p[4 * i + 2] << 8) | (uint32_t)p[4 * i + 3];
    }
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ds_rotr(w[i - 15], 7) ^ ds_rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = ds_rotr(w[i - 2], 17) ^ ds_rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = c->h[0], b = c->h[1], cc = c->h[2], d = c->h[3];
    uint32_t e = c->h[4], f = c->h[5], g = c->h[6], h = c->h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t s1 = ds_rotr(e, 6) ^ ds_rotr(e, 11) ^ ds_rotr(e, 25);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t t1 = h + s1 + ch + DS_K[i] + w[i];
        uint32_t s0 = ds_rotr(a, 2) ^ ds_rotr(a, 13) ^ ds_rotr(a, 22);
        uint32_t maj = (a & b) ^ (a & cc) ^ (b & cc);
        uint32_t t2 = s0 + maj;
        h = g; g = f; f = e; e = d + t1;
        d = cc; cc = b; b = a; a = t1 + t2;
    }
    c->h[0] += a; c->h[1] += b; c->h[2] += cc; c->h[3] += d;
    c->h[4] += e; c->h[5] += f; c->h[6] += g; c->h[7] += h;
}

static void ds_sha_init(ds_sha256 *c) {
    c->h[0] = 0x6a09e667u; c->h[1] = 0xbb67ae85u;
    c->h[2] = 0x3c6ef372u; c->h[3] = 0xa54ff53au;
    c->h[4] = 0x510e527fu; c->h[5] = 0x9b05688cu;
    c->h[6] = 0x1f83d9abu; c->h[7] = 0x5be0cd19u;
    c->bits = 0; c->len = 0;
}

static void ds_sha_update(ds_sha256 *c, const uint8_t *p, size_t n) {
    c->bits += (uint64_t)n * 8u;
    if (c->len) {
        size_t take = 64 - c->len;
        if (take > n) take = n;
        memcpy(c->buf + c->len, p, take);
        c->len += take; p += take; n -= take;
        if (c->len == 64) { ds_block(c, c->buf); c->len = 0; }
    }
    while (n >= 64) { ds_block(c, p); p += 64; n -= 64; }
    if (n) { memcpy(c->buf, p, n); c->len = n; }
}

static void ds_sha_final(ds_sha256 *c, uint8_t out[32]) {
    uint64_t bits = c->bits;
    uint8_t pad = 0x80, zero = 0, lenbuf[8];
    ds_sha_update(c, &pad, 1);
    while (c->len != 56) ds_sha_update(c, &zero, 1);
    for (int i = 0; i < 8; i++) lenbuf[i] = (uint8_t)(bits >> (56 - 8 * i));
    ds_sha_update(c, lenbuf, 8);
    for (int i = 0; i < 8; i++) {
        out[4 * i + 0] = (uint8_t)(c->h[i] >> 24);
        out[4 * i + 1] = (uint8_t)(c->h[i] >> 16);
        out[4 * i + 2] = (uint8_t)(c->h[i] >> 8);
        out[4 * i + 3] = (uint8_t)(c->h[i]);
    }
}

static void ds_sha256_data(const void *data, size_t n, uint8_t out[32]) {
    ds_sha256 c;
    ds_sha_init(&c);
    ds_sha_update(&c, (const uint8_t *)data, n);
    ds_sha_final(&c, out);
}

static int ds_sha256_file(const char *path, uint8_t out[32]) {
    FILE *f = fopen(path, "rb");
    if (!f) return -errno;
    ds_sha256 c;
    ds_sha_init(&c);
    uint8_t buf[1 << 16];
    size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) ds_sha_update(&c, buf, n);
    int bad = ferror(f);
    fclose(f);
    if (bad) return -EIO;
    ds_sha_final(&c, out);
    return 0;
}

/* --------------------------------------------------------------- Steam API */

typedef struct {
    void *lib;
    int  (*init)(void);
    void (*shutdown)(void);
    void (*run)(void);
    void *(*user)(void);
    void *(*apps)(void);
    void *(*friends)(void);
    int  (*request)(void *, void *, int);
    int  (*get_ticket)(void *, void *, int, uint32_t *);
    unsigned long long (*get_steam_id)(void *);
    unsigned long long (*get_owner)(void *);
    const char *(*persona)(void *);
    const char *(*language)(void *);
} ds_api;

static ds_api   g_api;
static void    *g_lib;
static int      g_inited;
static int      g_state;   /* 0 idle, 1 requesting, 2 ready, -1 failed */
static int      g_event;   /* 0 none, 1 ok, 2 fail, 3 offline, 6 elsewhere */
static uint8_t  g_userdata[DS_UD_LEN];
static uint8_t  g_ticket[DS_TICKET_MAX];
static int      g_ticket_len;
static char     g_base[DS_PATH];
static char     g_persona_id[65];
static char     g_appid[32];
static uint64_t g_t0;

static void ds_persona_id(void);

static uint64_t ds_now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u;
}

static int ds_is_contents(const char *p) {
    char t[DS_PATH];
    snprintf(t, sizeof t, "%s/MacOS/Brawlhalla", p);
    return access(t, R_OK) == 0;
}

int dopamine_steam_find_base(char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_OFFICIAL_DIR");
    if (e && *e) {
        char t[DS_PATH];
        if (ds_is_contents(e)) { snprintf(out, cap, "%s", e); return 1; }
        snprintf(t, sizeof t, "%s/Contents", e);
        if (ds_is_contents(t)) { snprintf(out, cap, "%s", t); return 1; }
        snprintf(t, sizeof t, "%s/Brawlhalla.app/Contents", e);
        if (ds_is_contents(t)) { snprintf(out, cap, "%s", t); return 1; }
        return 0;
    }
    const char *app = getenv("BH_PORT_APP_DIR");
    if (app && *app) {
        char t[DS_PATH];
        snprintf(t, sizeof t, "%s", app);
        char *slash = strrchr(t, '/');
        if (slash) *slash = 0;
        if (ds_is_contents(t)) { snprintf(out, cap, "%s", t); return 1; }
    }
    const char *home = getenv("HOME");
    if (home && *home) {
        char t[DS_PATH];
        snprintf(t, sizeof t,
                 "%s/Library/Application Support/Steam/steamapps/common/Brawlhalla/Brawlhalla.app/Contents",
                 home);
        if (ds_is_contents(t)) { snprintf(out, cap, "%s", t); return 1; }
    }
    return 0;
}

static int ds_find_lib(const char *base, char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_STEAM_DYLIB");
    if (e && *e) { snprintf(out, cap, "%s", e); return 1; }
    if (base && *base) {
        snprintf(out, cap,
                 "%s/Resources/META-INF/AIR/extensions/SteamAir/META-INF/ANE/MacOS-x86-64/libsteam_api.dylib",
                 base);
        if (access(out, R_OK) == 0) return 1;
        snprintf(out, cap,
                 "%s/Resources/META-INF/AIR/extensions/SteamAir/META-INF/ANE/MacOS-x86-64/"
                 "SteamAir.framework/Versions/A/libsteam_api.dylib",
                 base);
        if (access(out, R_OK) == 0) return 1;
    }
    snprintf(out, cap, "libsteam_api.dylib");
    return 1;
}

static int ds_appid_init(void) {
    const char *e = getenv("DOPAMINE_STEAM_APPID");
    snprintf(g_appid, sizeof g_appid, "%s", (e && *e) ? e : DS_APPID_A);
    setenv("SteamAppId", g_appid, 0);
    setenv("SteamGameId", g_appid, 0);
    if (g_api.init()) return 1;
    if (strcmp(g_appid, DS_APPID_B) != 0) {
        fprintf(stderr,
                "steam: SteamAPI_Init failed with appid %s; retrying with %s\n",
                g_appid, DS_APPID_B);
        snprintf(g_appid, sizeof g_appid, "%s", DS_APPID_B);
        setenv("SteamAppId", g_appid, 1);
        setenv("SteamGameId", g_appid, 1);
        if (g_api.init()) return 1;
    }
    fprintf(stderr, "steam: SteamAPI_Init failed (is Steam running and logged in?)\n");
    return 0;
}

static int ds_build_userdata(void) {
    uint8_t *p = g_userdata;
    int canonical = getenv("DOPAMINE_STEAM_CANONICAL_SHA") &&
                    strcmp(getenv("DOPAMINE_STEAM_CANONICAL_SHA"), "1") == 0;
    *p++ = 0x65;
    *p++ = 0x6d;
    for (int i = 0; i < DS_FILE_COUNT; i++) {
        char path[DS_PATH];
        uint8_t md[32];
        snprintf(path, sizeof path, "%s/%s", g_base, DS_FILES[i]);
        int rc = ds_sha256_file(path, md);
        if (rc != 0) {
            memset(md, 0, 32);
            fprintf(stderr, "steam: attest FAILED %s (%d)\n", DS_FILES[i], rc);
        }
        *p++ = 0x01;
        if (canonical) {
            memcpy(p, md, 32);
        } else {
            for (int k = 0; k < 8; k++) {
                p[4 * k + 0] = md[4 * k + 3];
                p[4 * k + 1] = md[4 * k + 2];
                p[4 * k + 2] = md[4 * k + 1];
                p[4 * k + 3] = md[4 * k + 0];
            }
        }
        fprintf(stderr, "steam: attest %-72s %02x%02x%02x%02x%s\n",
                DS_FILES[i], p[0], p[1], p[2], p[3], rc ? " (zeros)" : "");
        p += 32;
    }
    *p++ = 0x00;
    if ((size_t)(p - g_userdata) != DS_UD_LEN) {
        fprintf(stderr, "steam: userdata size %ld != %d\n",
                (long)(p - g_userdata), DS_UD_LEN);
        return 0;
    }
    return 1;
}

int dopamine_steam_init(void) {
    if (g_inited) return 1;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) {
        fprintf(stderr,
                "steam: no official Brawlhalla.app/Contents found "
                "(set DOPAMINE_BH_OFFICIAL_DIR)\n");
        g_state = -1;
        return 0;
    }
    char lib[DS_PATH];
    ds_find_lib(g_base, lib, sizeof lib);
    g_lib = dlopen(lib, RTLD_NOW | RTLD_LOCAL);
    if (!g_lib) {
        fprintf(stderr, "steam: dlopen %s: %s\n", lib, dlerror());
        g_state = -1;
        return 0;
    }
#define DS_SYM(field, name)                                                        \
    do {                                                                           \
        *(void **)(&g_api.field) = dlsym(g_lib, name);                             \
        if (!g_api.field) {                                                        \
            fprintf(stderr, "steam: missing symbol %s\n", name);                   \
            g_state = -1;                                                          \
            return 0;                                                              \
        }                                                                          \
    } while (0)
    DS_SYM(init, "SteamAPI_Init");
    DS_SYM(shutdown, "SteamAPI_Shutdown");
    DS_SYM(run, "SteamAPI_RunCallbacks");
    DS_SYM(user, "SteamAPI_SteamUser_v021");
    DS_SYM(apps, "SteamAPI_SteamApps_v008");
    DS_SYM(friends, "SteamAPI_SteamFriends_v017");
    DS_SYM(request, "SteamAPI_ISteamUser_RequestEncryptedAppTicket");
    DS_SYM(get_ticket, "SteamAPI_ISteamUser_GetEncryptedAppTicket");
    DS_SYM(get_steam_id, "SteamAPI_ISteamUser_GetSteamID");
    DS_SYM(get_owner, "SteamAPI_ISteamApps_GetAppOwner");
    DS_SYM(persona, "SteamAPI_ISteamFriends_GetPersonaName");
    DS_SYM(language, "SteamAPI_ISteamApps_GetCurrentGameLanguage");
#undef DS_SYM

    if (!ds_appid_init()) { g_state = -1; return 0; }
    if (!ds_build_userdata()) { g_state = -1; return 0; }
    ds_persona_id();
    g_inited = 1;
    fprintf(stderr, "steam: base=%s appid=%s\n", g_base, g_appid);
    return 1;
}

int dopamine_steam_request(void) {
    if (!g_inited) return 0;
    if (g_state == 2) return 1;
    if (g_state == 1) return 1;
    if (!g_api.request(g_api.user(), g_userdata, DS_UD_LEN)) {
        fprintf(stderr, "steam: RequestEncryptedAppTicket returned false\n");
        g_state = -1;
        g_event = 2;
        return 0;
    }
    g_state = 1;
    g_t0 = ds_now_ms();
    return 1;
}

static void ds_persona_id(void) {
    unsigned long long owner = g_api.get_owner(g_api.apps());
    char s[64];
    uint8_t md[32];
    snprintf(s, sizeof s, "hf873gf%llu", owner);
    ds_sha256_data(s, strlen(s), md);
    for (int i = 0; i < 32; i++) snprintf(g_persona_id + 2 * i, 3, "%02x", md[i]);
    g_persona_id[64] = 0;
}

int dopamine_steam_pump(void) {
    if (!g_inited) return 0;
    g_api.run();
    if (g_state != 1) return g_state == 2;
    uint32_t n = 0;
    if (g_api.get_ticket(g_api.user(), g_ticket, DS_TICKET_MAX, &n) && n > 0 &&
        n <= DS_TICKET_MAX) {
        g_ticket_len = (int)n;
        g_state = 2;
        g_event = 1;
        ds_persona_id();
        fprintf(stderr, "steam: ticket %d bytes\n", g_ticket_len);
        return 1;
    }
    if (ds_now_ms() - g_t0 > 30000u) {
        fprintf(stderr, "steam: ticket timeout\n");
        g_state = -1;
        g_event = 2;
    }
    return 0;
}

int dopamine_steam_state(void) { return g_state; }

int dopamine_steam_take_event(void) {
    int e = g_event;
    g_event = 0;
    return e;
}

int dopamine_steam_ticket(const uint8_t **bytes, int *len) {
    *bytes = g_ticket_len > 0 ? g_ticket : NULL;
    *len = g_ticket_len;
    return g_ticket_len > 0;
}

static int ds_copy(const char *s, char *out, size_t cap) {
    if (!out || cap == 0) return 0;
    if (!s) { out[0] = 0; return 0; }
    snprintf(out, cap, "%s", s);
    return 1;
}

int dopamine_steam_persona(char *out, size_t cap) {
    return g_inited ? ds_copy(g_api.persona(g_api.friends()), out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_persona_id(char *out, size_t cap) {
    return g_inited ? ds_copy(g_persona_id, out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_steam_id(char *out, size_t cap) {
    if (!g_inited) return ds_copy("", out, cap);
    char s[32];
    snprintf(s, sizeof s, "%llu", g_api.get_steam_id(g_api.user()));
    return ds_copy(s, out, cap);
}

int dopamine_steam_language(char *out, size_t cap) {
    return g_inited ? ds_copy(g_api.language(g_api.apps()), out, cap) : ds_copy("english", out, cap);
}

int dopamine_steam_userdata(char *hex, size_t cap) {
    if (!hex || cap < DS_UD_LEN * 2 + 1) return 0;
    for (int i = 0; i < DS_UD_LEN; i++) snprintf(hex + 2 * i, 3, "%02x", g_userdata[i]);
    hex[DS_UD_LEN * 2] = 0;
    return 1;
}

void dopamine_steam_shutdown(void) {
    if (g_inited && g_api.shutdown) g_api.shutdown();
    if (g_lib) dlclose(g_lib);
    g_lib = NULL;
    g_inited = 0;
    g_state = 0;
    g_event = 0;
    g_ticket_len = 0;
}

#endif /* _WIN32 */
