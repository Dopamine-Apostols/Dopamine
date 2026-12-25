/*
 * DopamineBH Steam EncryptedAppTicket reproduction.
 *
 * Reproduces the official SteamAir ANE file-attestation userdata and requests
 * an EncryptedAppTicket directly from Steam on macOS, Linux, and Windows:
 *   - macOS:   7 files ('em' header, 234 B) via libsteam_api.dylib
 *   - Linux:   9 files ('eW' header + NIC MAC, 302/314 B) via steamclient.so
 *   - Windows: 9 files ('eW' header + NIC MAC, 302/314 B) via steam_api64.dll
 */
#include "dopamine_steam.h"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <iphlpapi.h>
#include <io.h>
#else
#include <ctype.h>
#include <dirent.h>
#include <dlfcn.h>
#include <time.h>
#include <unistd.h>
#endif

#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <pthread.h>
#endif
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
#include <sys/socket.h>
#include <sys/wait.h>
#include "dopamine_steam_ipc.h"
#endif

#define DS_PATH       4096
#define DS_UD_LEN     234
#define DS_UD_MAX     1024
#define DS_TICKET_MAX 1024
#define DS_FILE_COUNT 7
#define DS_WIN_FILE_COUNT 9
#define DS_APPID_A    "202149"   /* app context used by the shipped macOS SteamAir ANE */
#define DS_APPID_B    "291550"   /* Brawlhalla's Steam manifest id */

/*
 * Userdata framing:
 *   macOS:   0x65 0x6d ('em'), then per file 0x01 + 32-byte word-reversed SHA-256, then 0x00.
 *   Windows: 0x65 0x57 ('eW'), then per file 0x01 + 32-byte word-reversed SHA-256, then 0x00,
 *            then u16be(mac_len) + lowercase 12-hex MAC (empty if no physical NIC).
 * Set DOPAMINE_STEAM_CANONICAL_SHA=1 to test non-word-reversed digests.
 */
#if defined(__APPLE__)
static const char *DS_FILES[DS_FILE_COUNT] = {
    "MacOS/Brawlhalla",
    "Resources/BrawlhallaAir.swf",
    "Resources/Dynamic.swz",
    "Resources/Engine.swz",
    "Resources/Game.swz",
    "Resources/Init.swz",
    "Resources/META-INF/AIR/extensions/RawData/META-INF/ANE/MacOS-x86-64/RawData.framework/RawData",
};
#endif

#if defined(__linux__) || defined(_WIN32)
static const char *DS_WIN_FILES[DS_WIN_FILE_COUNT] = {
    "Brawlhalla.exe",
    "BrawlhallaAir.swf",
    "Dynamic.swz",
    "Engine.swz",
    "Game.swz",
    "Init.swz",
    "META-INF/AIR/extensions/DnaManager/META-INF/ANE/Windows-x86-64/DnaManager.dll",
    "META-INF/AIR/extensions/RawData/META-INF/ANE/Windows-x86-64/RawData.dll",
    "META-INF/AIR/extensions/SteamAir/META-INF/ANE/Windows-x86-64/SteamAir.dll",
};
#endif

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

/* ------------------------------------------------------------- Shared state */

static void    *g_lib;
static int      g_inited;
static int      g_state;   /* 0 idle, 1 requesting, 2 ready, -1 failed */
static int      g_event;   /* 0 none, 1 ok, 2 fail, 3 offline, 6 elsewhere */
static uint8_t  g_userdata[DS_UD_MAX];
static int      g_userdata_len;
static uint8_t  g_ticket[DS_TICKET_MAX];
static int      g_ticket_len;
static char     g_base[DS_PATH];
static char     g_persona_id[65];
static char     g_appid[32];
static uint64_t g_t0;

static uint64_t ds_now_ms(void) {
#ifdef _WIN32
    return (uint64_t)GetTickCount64();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u;
#endif
}

static int ds_offline_requested(void) {
    const char *a = getenv("BH_PORT_OFFLINE");
    const char *b = getenv("DOPAMINE_OFFLINE");
    return (a && strcmp(a, "1") == 0) || (b && strcmp(b, "1") == 0);
}

static int ds_p2p_allowed(void) {
    const char *p2p = getenv("DOPAMINE_STEAM_P2P");
    if (p2p && strcmp(p2p, "1") == 0) return 1;
    if (p2p && strcmp(p2p, "0") == 0) return 0;
    return !ds_offline_requested();
}

/* ----------------------------------------------------- Steam P2P shared ABI */

#pragma pack(push, 8)
typedef struct {
    int type;
    int size;
    union {
        uint64_t steam_id;
        char raw[128];
    } u;
} ds_p2p_identity;

typedef struct ds_p2p_msg {
    void *data;
    int size;
    uint32_t conn;
    ds_p2p_identity peer;
    int64_t conn_user_data;
    int64_t received;
    int64_t number;
    void (*free_data)(struct ds_p2p_msg *);
    void (*release)(struct ds_p2p_msg *);
    int channel;
    int flags;
    int64_t user_data;
    uint16_t lane;
    uint16_t pad;
} ds_p2p_msg;

typedef struct {
    uint64_t game_id;
    uint32_t game_ip;
    uint16_t game_port;
    uint16_t query_port;
    uint64_t lobby;
} ds_p2p_friend_game;

typedef struct {
    ds_p2p_identity remote;
    int64_t user_data;
    uint32_t listen_socket;
    uint8_t address[18];
    uint16_t pad;
    uint32_t pop_remote;
    uint32_t pop_relay;
    int state;
    int end_reason;
    char end_debug[128];
    char description[128];
    int flags;
    uint32_t reserved[63];
} ds_p2p_session_info;

typedef struct {
    int available;
    int measuring_ping;
    int network_config;
    int any_relay;
    char debug[256];
} ds_p2p_relay_status;

typedef struct {
    int available;
    char debug[256];
} ds_p2p_auth_status;
#pragma pack(pop)

enum {
    DS_P2P_ID_STEAM64 = 16,
    DS_P2P_FRIENDS_IMMEDIATE = 4,
    DS_P2P_SEND_UNRELIABLE_NO_DELAY = 5,
    DS_P2P_SEND_RELIABLE = 8,
    DS_P2P_SEND_AUTO_RESTART = 32,
    DS_P2P_APP_ID = 291550,
    DS_P2P_MAX_REQUESTS = 32,
    DS_P2P_CB_SESSION_REQUEST = 1251,
    DS_P2P_CFG_CALLBACK_SESSION_REQUEST = 204,
    DS_P2P_CFG_SCOPE_GLOBAL = 1,
    DS_P2P_CFG_TYPE_PTR = 5
};

static int g_p2p_state = 0; /* 0 = unopened, 1 = ready, <0 = error */
static uint64_t g_p2p_requests[DS_P2P_MAX_REQUESTS];
static int g_p2p_request_count = 0;
#ifdef _WIN32
static INIT_ONCE g_p2p_lock_once = INIT_ONCE_STATIC_INIT;
static CRITICAL_SECTION g_p2p_lock;
static BOOL CALLBACK ds_p2p_lock_init_cb(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once; (void)param; (void)ctx;
    InitializeCriticalSection(&g_p2p_lock);
    return TRUE;
}
static void ds_p2p_lock_init(void) {
    InitOnceExecuteOnce(&g_p2p_lock_once, ds_p2p_lock_init_cb, NULL, NULL);
}
static void ds_p2p_lock(void) { ds_p2p_lock_init(); EnterCriticalSection(&g_p2p_lock); }
static void ds_p2p_unlock(void) { LeaveCriticalSection(&g_p2p_lock); }
#else
static pthread_mutex_t g_p2p_lock = PTHREAD_MUTEX_INITIALIZER;
static void ds_p2p_lock_init(void) {}
static void ds_p2p_lock(void) { pthread_mutex_lock(&g_p2p_lock); }
static void ds_p2p_unlock(void) { pthread_mutex_unlock(&g_p2p_lock); }
#endif

static void ds_p2p_push_request_id(uint64_t sid) {
    if (sid == 0) return;
    ds_p2p_lock();
    for (int i = 0; i < g_p2p_request_count; i++) {
        if (g_p2p_requests[i] == sid) { ds_p2p_unlock(); return; }
    }
    if (g_p2p_request_count < DS_P2P_MAX_REQUESTS) {
        g_p2p_requests[g_p2p_request_count++] = sid;
    }
    ds_p2p_unlock();
}

static void ds_p2p_on_request(void *info) {
    if (!info) return;
    const ds_p2p_identity *who = (const ds_p2p_identity *)info;
    if (who->type != DS_P2P_ID_STEAM64) return;
    ds_p2p_push_request_id(who->u.steam_id);
}

static uint64_t ds_p2p_parse_id(const char *s) {
    if (!s || !*s) return 0;
    return (uint64_t)strtoull(s, NULL, 10);
}

static int ds_p2p_make_identity(const char *s, ds_p2p_identity *out) {
    uint64_t v = ds_p2p_parse_id(s);
    if (v == 0) return 0;
    memset(out, 0, sizeof *out);
    out->type = DS_P2P_ID_STEAM64;
    out->size = 8;
    out->u.steam_id = v;
    return 1;
}

typedef struct {
    void *messages;
    void *friends;
    void *user;
    void *net_utils;
    void *steam_utils;
    void *sockets;
    int (*send_to)(void *, const ds_p2p_identity *, const void *, uint32_t, int, int);
    int (*receive_on)(void *, int, ds_p2p_msg **, int);
    void (*release_msg)(ds_p2p_msg *);
    bool (*accept_session)(void *, const ds_p2p_identity *);
    bool (*close_session)(void *, const ds_p2p_identity *);
    int (*session_info)(void *, const ds_p2p_identity *, void *, void *);
    int (*relay_status)(void *, ds_p2p_relay_status *);
    int (*auth_status)(void *, ds_p2p_auth_status *);
    void (*run_sockets_cb)(void *);
    int (*friend_count)(void *, int);
    uint64_t (*friend_by_index)(void *, int, int);
    const char *(*friend_name)(void *, uint64_t);
    bool (*friend_game)(void *, uint64_t, ds_p2p_friend_game *);
    const char *(*persona_name)(void *);
    uint64_t (*user_id)(void *);
    int (*medium_avatar)(void *, uint64_t);
    bool (*request_info)(void *, uint64_t, bool);
    bool (*image_size)(void *, int, uint32_t *, uint32_t *);
    bool (*image_rgba)(void *, int, uint8_t *, int);
    int (*persona_state)(void *, uint64_t);
} ds_p2p_api;

static ds_p2p_api g_p2p;

static int ds_copy(const char *s, char *out, size_t cap) {
    if (!out || cap == 0) return 0;
    if (!s) { out[0] = 0; return 0; }
    snprintf(out, cap, "%s", s);
    return 1;
}

static void ds_compute_persona_id(unsigned long long owner) {
    char s[64];
    uint8_t md[32];
    snprintf(s, sizeof s, "hf873gf%llu", owner);
    ds_sha256_data(s, strlen(s), md);
    for (int i = 0; i < 32; i++) snprintf(g_persona_id + 2 * i, 3, "%02x", md[i]);
    g_persona_id[64] = 0;
}

static uint8_t *ds_hash_files(uint8_t *p, const char *const *files, int count) {
    int canonical = getenv("DOPAMINE_STEAM_CANONICAL_SHA") &&
                    strcmp(getenv("DOPAMINE_STEAM_CANONICAL_SHA"), "1") == 0;
    for (int i = 0; i < count; i++) {
        char path[DS_PATH];
        uint8_t md[32];
        snprintf(path, sizeof path, "%s/%s", g_base, files[i]);
        for (char *q = path; *q; q++) {
            if (*q == '\\') *q = '/';
        }
        int rc = ds_sha256_file(path, md);
        if (rc != 0) {
            memset(md, 0, 32);
            fprintf(stderr, "steam: attest FAILED %s (%d)\n", files[i], rc);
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
        fprintf(stderr, "steam: attest %-78s %02x%02x%02x%02x%s\n",
                files[i], p[0], p[1], p[2], p[3], rc ? " (zeros)" : "");
        p += 32;
    }
    return p;
}

#if defined(__linux__) || defined(_WIN32)
static int ds_valid_mac(const uint8_t m[6]) {
    /* Same VM OUI & unicast/global filter as SteamAir.dll (0x180002040). */
    static const uint8_t vm_ouis[][3] = {
        {0x00, 0x50, 0x56}, {0x00, 0x05, 0x69}, {0x00, 0x0c, 0x29},
        {0x00, 0x1c, 0x14}, {0x00, 0x03, 0xff}, {0x00, 0x0f, 0x4b},
        {0x00, 0x16, 0x3e},
    };
    if ((m[0] | m[1] | m[2] | m[3] | m[4] | m[5]) == 0) return 0;
    if ((m[0] & 3u) != 0) return 0;
    for (size_t i = 0; i < sizeof(vm_ouis) / sizeof(vm_ouis[0]); i++) {
        if (m[0] == vm_ouis[i][0] && m[1] == vm_ouis[i][1] && m[2] == vm_ouis[i][2]) return 0;
    }
    return 1;
}
#endif

#if defined(_WIN32)

/* ----------------------------------------- Windows: steam_api64.dll + 'eW' 9-file */

typedef int32_t  ds_pipe_t;
typedef int32_t  ds_user_t;
typedef uint64_t ds_call_t;

typedef struct {
    ds_user_t m_hSteamUser;
    int32_t   m_iCallback;
    uint8_t  *m_pubParam;
    int32_t   m_cubParam;
} ds_cb_msg;

typedef struct {
    int (*init_flat)(char *);
    uint8_t (*init_safe)(void);
    uint8_t (*init_legacy)(void);
    void (*shutdown)(void);
    void (*run_cb)(void);

    void (*md_init)(void);
    void (*md_run_frame)(ds_pipe_t);
    uint8_t (*md_get_cb)(ds_pipe_t, ds_cb_msg *);
    void (*md_free_cb)(ds_pipe_t);
    uint8_t (*md_get_call_result)(ds_pipe_t, ds_call_t, void *, int, int, uint8_t *);
    ds_pipe_t (*get_pipe)(void);

    void *(*user)(void);
    void *(*apps)(void);
    void *(*friends)(void);

    ds_call_t (*req_ticket)(void *, void *, int);
    uint8_t (*get_ticket)(void *, void *, int, uint32_t *);
    uint64_t (*get_steam_id)(void *);
    uint64_t (*get_owner)(void *);
    const char *(*persona)(void *);
    const char *(*language)(void *);

    int use_manual_dispatch;
    ds_pipe_t pipe;
    void *iuser;
    void *iapps;
    void *ifriends;
    ds_call_t call;
} ds_win_api;

static ds_win_api g_win;

static int ds_is_win_dir(const char *p) {
    char a[DS_PATH], b[DS_PATH];
    snprintf(a, sizeof a, "%s/Brawlhalla.exe", p);
    snprintf(b, sizeof b, "%s/BrawlhallaAir.swf", p);
    return _access(a, 4) == 0 && _access(b, 4) == 0;
}

static void ds_setenv_win(const char *name, const char *val, int overwrite) {
    if (!overwrite && getenv(name) != NULL) return;
    SetEnvironmentVariableA(name, val);
    _putenv_s(name, val);
}

int dopamine_steam_find_base(char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_OFFICIAL_DIR");
    if (e && *e) {
        if (ds_is_win_dir(e)) { snprintf(out, cap, "%s", e); return 1; }
        return 0;
    }
    const char *app = getenv("BH_PORT_APP_DIR");
    if (app && *app && ds_is_win_dir(app)) {
        snprintf(out, cap, "%s", app);
        return 1;
    }
    HKEY hkey = NULL;
    if (RegOpenKeyExA(HKEY_CURRENT_USER, "Software\\Valve\\Steam", 0, KEY_READ, &hkey) == ERROR_SUCCESS) {
        char spath[DS_PATH] = {0};
        DWORD sz = (DWORD)sizeof(spath) - 1;
        DWORD type = 0;
        if (RegQueryValueExA(hkey, "SteamPath", NULL, &type, (LPBYTE)spath, &sz) == ERROR_SUCCESS &&
            (type == REG_SZ || type == REG_EXPAND_SZ) && spath[0]) {
            char t[DS_PATH];
            snprintf(t, sizeof t, "%s\\steamapps\\common\\Brawlhalla", spath);
            if (ds_is_win_dir(t)) {
                RegCloseKey(hkey);
                snprintf(out, cap, "%s", t);
                return 1;
            }
        }
        RegCloseKey(hkey);
    }
    const char *pf86 = getenv("ProgramFiles(x86)");
    const char *pf = getenv("ProgramFiles");
    const char *roots[2] = {
        (pf86 && *pf86) ? pf86 : "C:\\Program Files (x86)",
        (pf && *pf) ? pf : "C:\\Program Files",
    };
    for (int i = 0; i < 2; i++) {
        char t[DS_PATH];
        snprintf(t, sizeof t, "%s\\Steam\\steamapps\\common\\Brawlhalla", roots[i]);
        if (ds_is_win_dir(t)) { snprintf(out, cap, "%s", t); return 1; }
    }
    return 0;
}

static int ds_find_lib(const char *base, char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_STEAM_DLL");
    if (!e || !*e) e = getenv("DOPAMINE_BH_STEAM_SO");
    if (!e || !*e) e = getenv("DOPAMINE_BH_STEAM_DYLIB");
    if (e && *e) { snprintf(out, cap, "%s", e); return 1; }
    if (base && *base) {
        snprintf(out, cap, "%s\\steam_api64.dll", base);
        if (_access(out, 4) == 0) return 1;
        snprintf(out, cap,
                 "%s\\META-INF\\AIR\\extensions\\SteamAir\\META-INF\\ANE\\Windows-x86-64\\steam_api64.dll",
                 base);
        if (_access(out, 4) == 0) return 1;
    }
    snprintf(out, cap, "steam_api64.dll");
    return 1;
}

static void ds_get_mac(char out[13]) {
    out[0] = 0;
    const char *env_mac = getenv("DOPAMINE_STEAM_MAC");
    if (env_mac) {
        snprintf(out, 13, "%s", env_mac);
        return;
    }

    /* Stage 1 (matches SteamAir.dll 0x180002240): query the active route to 8.8.8.8 via
     * GetBestInterface + GetIfEntry and accept its 6-byte physical address directly
     * (without VM OUI filtering, which SteamAir.dll only applies in its fallback scan). */
    DWORD best_if = 0;
    if (GetBestInterface(0x08080808u, &best_if) == NO_ERROR) {
        MIB_IFROW row;
        memset(&row, 0, sizeof(row));
        row.dwIndex = best_if;
        if (GetIfEntry(&row) == NO_ERROR && row.dwPhysAddrLen == 6 &&
            (row.bPhysAddr[0] | row.bPhysAddr[1] | row.bPhysAddr[2] |
             row.bPhysAddr[3] | row.bPhysAddr[4] | row.bPhysAddr[5]) != 0) {
            snprintf(out, 13, "%02x%02x%02x%02x%02x%02x",
                     row.bPhysAddr[0], row.bPhysAddr[1], row.bPhysAddr[2],
                     row.bPhysAddr[3], row.bPhysAddr[4], row.bPhysAddr[5]);
            return;
        }
    }

    /* Stage 2 (matches SteamAir.dll 0x180002100): fall back to GetAdaptersAddresses with
     * the VM OUI / unicast / globally-administered MAC filter. */
    ULONG flags = GAA_FLAG_SKIP_ANYCAST | GAA_FLAG_SKIP_MULTICAST | GAA_FLAG_SKIP_DNS_SERVER;
    ULONG buf_len = 16384;
    IP_ADAPTER_ADDRESSES *addrs = (IP_ADAPTER_ADDRESSES *)malloc(buf_len);
    if (!addrs) return;
    ULONG rc = GetAdaptersAddresses(AF_UNSPEC, flags, NULL, addrs, &buf_len);
    if (rc == ERROR_BUFFER_OVERFLOW) {
        IP_ADAPTER_ADDRESSES *grown = (IP_ADAPTER_ADDRESSES *)realloc(addrs, buf_len);
        if (!grown) { free(addrs); return; }
        addrs = grown;
        rc = GetAdaptersAddresses(AF_UNSPEC, flags, NULL, addrs, &buf_len);
    }
    if (rc != ERROR_SUCCESS) {
        free(addrs);
        return;
    }

    for (int pass = 0; pass < 2 && out[0] == 0; pass++) {
        for (IP_ADAPTER_ADDRESSES *a = addrs; a != NULL; a = a->Next) {
            if (a->IfType == IF_TYPE_SOFTWARE_LOOPBACK) continue;
            if (a->PhysicalAddressLength != 6) continue;
            if (pass == 0 && a->OperStatus != IfOperStatusUp) continue;
            if (!ds_valid_mac(a->PhysicalAddress)) continue;
            snprintf(out, 13, "%02x%02x%02x%02x%02x%02x",
                     a->PhysicalAddress[0], a->PhysicalAddress[1], a->PhysicalAddress[2],
                     a->PhysicalAddress[3], a->PhysicalAddress[4], a->PhysicalAddress[5]);
            break;
        }
    }
    free(addrs);
}

static int ds_build_userdata(void) {
    char mac[13];
    ds_get_mac(mac);
    size_t mlen = strlen(mac);
    size_t need = 2 + (size_t)DS_WIN_FILE_COUNT * 33 + 1 + 2 + mlen;
    if (need > DS_UD_MAX) {
        fprintf(stderr, "steam: userdata size %zu exceeds %d\n", need, DS_UD_MAX);
        return 0;
    }
    uint8_t *p = g_userdata;
    *p++ = 0x65;
    *p++ = 0x57;
    p = ds_hash_files(p, DS_WIN_FILES, DS_WIN_FILE_COUNT);
    *p++ = 0x00;
    *p++ = (uint8_t)((mlen >> 8) & 0xffu);
    *p++ = (uint8_t)(mlen & 0xffu);
    if (mlen > 0) {
        memcpy(p, mac, mlen);
        p += mlen;
    }
    g_userdata_len = (int)(p - g_userdata);
    fprintf(stderr, "steam: mac=%s userdata=%d bytes\n", mlen ? mac : "(none)", g_userdata_len);
    return 1;
}

static void ds_persona_id(void) {
    if (g_win.iapps && g_win.get_owner) {
        ds_compute_persona_id((unsigned long long)g_win.get_owner(g_win.iapps));
    }
}

static int ds_win_init_session(int need_attestation) {
    if (g_inited) {
        if (need_attestation && g_userdata_len <= 0) {
            if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) return 0;
            if (!ds_build_userdata()) return 0;
        }
        return 1;
    }
    if (need_attestation && ds_offline_requested()) return 0;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base) && need_attestation) {
        fprintf(stderr,
                "steam: no official Brawlhalla install found "
                "(set DOPAMINE_BH_OFFICIAL_DIR)\n");
        g_state = -1;
        return 0;
    }
    const char *e_app = getenv("DOPAMINE_STEAM_APPID");
    snprintf(g_appid, sizeof g_appid, "%s", (e_app && *e_app) ? e_app : DS_APPID_B);
    ds_setenv_win("SteamAppId", g_appid, 0);
    ds_setenv_win("SteamGameId", g_appid, 0);

    char lib[DS_PATH];
    ds_find_lib(g_base, lib, sizeof lib);
    HMODULE hm = LoadLibraryA(lib);
    if (!hm) {
        fprintf(stderr, "steam: LoadLibraryA(%s) failed: Win32 error %lu\n",
                lib, (unsigned long)GetLastError());
        if (need_attestation) g_state = -1;
        return 0;
    }
    g_lib = (void *)hm;
    memset(&g_win, 0, sizeof g_win);

#define DS_WOPT(field, name)                                                       \
    do {                                                                           \
        void *sym_ = (void *)GetProcAddress(hm, name);                             \
        if (sym_) memcpy(&g_win.field, &sym_, sizeof sym_);                        \
    } while (0)
#define DS_WREQ(field, name)                                                       \
    do {                                                                           \
        void *sym_ = (void *)GetProcAddress(hm, name);                             \
        if (!sym_) {                                                               \
            fprintf(stderr, "steam: missing symbol %s in %s\n", name, lib);        \
            dopamine_steam_shutdown();                                             \
            if (need_attestation) g_state = -1;                                    \
            return 0;                                                              \
        }                                                                          \
        memcpy(&g_win.field, &sym_, sizeof sym_);                                  \
    } while (0)

    DS_WOPT(init_flat, "SteamAPI_InitFlat");
    DS_WOPT(init_safe, "SteamAPI_InitSafe");
    DS_WOPT(init_legacy, "SteamAPI_Init");
    DS_WREQ(shutdown, "SteamAPI_Shutdown");
    DS_WOPT(run_cb, "SteamAPI_RunCallbacks");

    DS_WOPT(md_init, "SteamAPI_ManualDispatch_Init");
    DS_WOPT(md_run_frame, "SteamAPI_ManualDispatch_RunFrame");
    DS_WOPT(md_get_cb, "SteamAPI_ManualDispatch_GetNextCallback");
    DS_WOPT(md_free_cb, "SteamAPI_ManualDispatch_FreeLastCallback");
    DS_WOPT(md_get_call_result, "SteamAPI_ManualDispatch_GetAPICallResult");
    DS_WOPT(get_pipe, "SteamAPI_GetHSteamPipe");

    DS_WOPT(user, "SteamAPI_SteamUser_v023");
    if (!g_win.user) DS_WOPT(user, "SteamAPI_SteamUser_v021");
    DS_WREQ(apps, "SteamAPI_SteamApps_v008");
    DS_WREQ(friends, "SteamAPI_SteamFriends_v017");
    DS_WREQ(req_ticket, "SteamAPI_ISteamUser_RequestEncryptedAppTicket");
    DS_WREQ(get_ticket, "SteamAPI_ISteamUser_GetEncryptedAppTicket");
    DS_WREQ(get_steam_id, "SteamAPI_ISteamUser_GetSteamID");
    DS_WREQ(get_owner, "SteamAPI_ISteamApps_GetAppOwner");
    DS_WREQ(persona, "SteamAPI_ISteamFriends_GetPersonaName");
    DS_WREQ(language, "SteamAPI_ISteamApps_GetCurrentGameLanguage");
#undef DS_WOPT
#undef DS_WREQ

    if (!g_win.user || (!g_win.init_flat && !g_win.init_safe && !g_win.init_legacy)) {
        fprintf(stderr, "steam: missing required init/user symbols in %s\n", lib);
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    int init_ok = 0;
    if (g_win.init_flat) {
        char err_msg[1024] = {0};
        int res = g_win.init_flat(err_msg);
        if (res == 0) {
            init_ok = 1;
        } else {
            fprintf(stderr, "steam: SteamAPI_InitFlat failed (%d): %s\n", res, err_msg);
        }
    } else if (g_win.init_safe) {
        init_ok = g_win.init_safe() != 0;
    } else if (g_win.init_legacy) {
        init_ok = g_win.init_legacy() != 0;
    }
    if (!init_ok) {
        fprintf(stderr, "steam: Steam API init failed (is Steam running and logged in?)\n");
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    if (g_win.md_init && g_win.md_run_frame && g_win.md_get_cb &&
        g_win.md_free_cb && g_win.md_get_call_result && g_win.get_pipe) {
        g_win.md_init();
        g_win.pipe = g_win.get_pipe();
        g_win.use_manual_dispatch = (g_win.pipe != 0);
    }

    g_win.iuser = g_win.user();
    g_win.iapps = g_win.apps();
    g_win.ifriends = g_win.friends();
    if (!g_win.iuser || !g_win.iapps || !g_win.ifriends) {
        fprintf(stderr, "steam: failed to acquire Steam interfaces\n");
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    if (need_attestation && !ds_build_userdata()) {
        dopamine_steam_shutdown();
        g_state = -1;
        return 0;
    }
    ds_persona_id();
    g_inited = 1;
    fprintf(stderr, "steam: base=%s appid=%s lib=%s manual_dispatch=%d\n",
            g_base, g_appid, lib, g_win.use_manual_dispatch);
    return 1;
}

int dopamine_steam_init(void) {
    return ds_win_init_session(1);
}

static int ds_p2p_bind_os(void) {
    if (!ds_win_init_session(0) || !g_lib) return -1;
    HMODULE hm = (HMODULE)g_lib;
    typedef void *(*AccFn)(void);
    typedef bool (*SetCbFn)(void *, void (*)(void *));
    typedef void (*RelayFn)(void *);
    typedef int (*InitAuthFn)(void *);

    memset(&g_p2p, 0, sizeof g_p2p);
    AccFn acc_msg = (AccFn)GetProcAddress(hm, "SteamAPI_SteamNetworkingMessages_SteamAPI_v002");
    AccFn acc_nu = (AccFn)GetProcAddress(hm, "SteamAPI_SteamNetworkingUtils_SteamAPI_v004");
    if (!acc_nu) acc_nu = (AccFn)GetProcAddress(hm, "SteamAPI_SteamNetworkingUtils_SteamAPI_v003");
    AccFn acc_su = (AccFn)GetProcAddress(hm, "SteamAPI_SteamUtils_v010");
    if (!acc_su) acc_su = (AccFn)GetProcAddress(hm, "SteamAPI_SteamUtils_v009");
    AccFn acc_sock = (AccFn)GetProcAddress(hm, "SteamAPI_SteamNetworkingSockets_SteamAPI_v012");
    if (!acc_sock) acc_sock = (AccFn)GetProcAddress(hm, "SteamAPI_SteamNetworkingSockets_SteamAPI_v009");

    g_p2p.messages = acc_msg ? acc_msg() : NULL;
    g_p2p.net_utils = acc_nu ? acc_nu() : NULL;
    g_p2p.steam_utils = acc_su ? acc_su() : NULL;
    g_p2p.sockets = acc_sock ? acc_sock() : NULL;
    g_p2p.friends = g_win.ifriends;
    g_p2p.user = g_win.iuser;

#define DS_P2P_WSYM(field, name) do { \
    void *s_ = (void *)GetProcAddress(hm, name); \
    if (s_) memcpy(&g_p2p.field, &s_, sizeof s_); \
} while (0)
    DS_P2P_WSYM(send_to, "SteamAPI_ISteamNetworkingMessages_SendMessageToUser");
    DS_P2P_WSYM(receive_on, "SteamAPI_ISteamNetworkingMessages_ReceiveMessagesOnChannel");
    DS_P2P_WSYM(release_msg, "SteamAPI_SteamNetworkingMessage_t_Release");
    DS_P2P_WSYM(accept_session, "SteamAPI_ISteamNetworkingMessages_AcceptSessionWithUser");
    DS_P2P_WSYM(close_session, "SteamAPI_ISteamNetworkingMessages_CloseSessionWithUser");
    DS_P2P_WSYM(session_info, "SteamAPI_ISteamNetworkingMessages_GetSessionConnectionInfo");
    DS_P2P_WSYM(relay_status, "SteamAPI_ISteamNetworkingUtils_GetRelayNetworkStatus");
    DS_P2P_WSYM(auth_status, "SteamAPI_ISteamNetworkingSockets_GetAuthenticationStatus");
    DS_P2P_WSYM(run_sockets_cb, "SteamAPI_ISteamNetworkingSockets_RunCallbacks");
    DS_P2P_WSYM(friend_count, "SteamAPI_ISteamFriends_GetFriendCount");
    DS_P2P_WSYM(friend_by_index, "SteamAPI_ISteamFriends_GetFriendByIndex");
    DS_P2P_WSYM(friend_name, "SteamAPI_ISteamFriends_GetFriendPersonaName");
    DS_P2P_WSYM(friend_game, "SteamAPI_ISteamFriends_GetFriendGamePlayed");
    DS_P2P_WSYM(persona_name, "SteamAPI_ISteamFriends_GetPersonaName");
    DS_P2P_WSYM(user_id, "SteamAPI_ISteamUser_GetSteamID");
    DS_P2P_WSYM(medium_avatar, "SteamAPI_ISteamFriends_GetMediumFriendAvatar");
    DS_P2P_WSYM(request_info, "SteamAPI_ISteamFriends_RequestUserInformation");
    DS_P2P_WSYM(image_size, "SteamAPI_ISteamUtils_GetImageSize");
    DS_P2P_WSYM(image_rgba, "SteamAPI_ISteamUtils_GetImageRGBA");
    DS_P2P_WSYM(persona_state, "SteamAPI_ISteamFriends_GetFriendPersonaState");
#undef DS_P2P_WSYM

    if (!g_p2p.messages || !g_p2p.net_utils || !g_p2p.friends || !g_p2p.user ||
        !g_p2p.send_to || !g_p2p.receive_on || !g_p2p.accept_session || !g_p2p.close_session ||
        !g_p2p.session_info || !g_p2p.friend_count || !g_p2p.friend_by_index || !g_p2p.friend_name ||
        !g_p2p.friend_game || !g_p2p.persona_name || !g_p2p.user_id || !g_p2p.persona_state) {
        fprintf(stderr, "steam p2p (windows): missing SteamNetworkingMessages/Friends exports\n");
        return -2;
    }

    SetCbFn set_cb = (SetCbFn)GetProcAddress(hm, "SteamAPI_ISteamNetworkingUtils_SetGlobalCallback_MessagesSessionRequest");
    RelayFn init_relay = (RelayFn)GetProcAddress(hm, "SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess");
    InitAuthFn init_auth = (InitAuthFn)GetProcAddress(hm, "SteamAPI_ISteamNetworkingSockets_InitAuthentication");
    if (set_cb) set_cb(g_p2p.net_utils, ds_p2p_on_request);
    if (g_p2p.sockets && init_auth) init_auth(g_p2p.sockets);
    if (init_relay) init_relay(g_p2p.net_utils);
    return 1;
}

int dopamine_steam_request(void) {
    if (!g_inited) return 0;
    if (g_state == 2) return 1;
    if (g_state == 1) return 1;
    g_win.call = g_win.req_ticket(g_win.iuser, g_userdata, g_userdata_len);
    if (!g_win.call) {
        fprintf(stderr, "steam: RequestEncryptedAppTicket returned 0\n");
        g_state = -1;
        g_event = 2;
        return 0;
    }
    g_state = 1;
    g_t0 = ds_now_ms();
    return 1;
}

int dopamine_steam_pump(void) {
    if (!g_inited) return 0;
    {
        static uint64_t last_idle_pump_ms = 0;
        if (g_state != 1 && g_p2p_state != 1) {
            uint64_t now = ds_now_ms();
            if (now - last_idle_pump_ms < 200u) return g_state == 2;
            last_idle_pump_ms = now;
        }
    }
    if (g_win.use_manual_dispatch) {
        int call_ok = 0;
        g_win.md_run_frame(g_win.pipe);
        ds_cb_msg cb;
        while (g_win.md_get_cb(g_win.pipe, &cb)) {
            if (cb.m_iCallback == DS_P2P_CB_SESSION_REQUEST && cb.m_pubParam &&
                cb.m_cubParam >= (int)sizeof(ds_p2p_identity)) {
                ds_p2p_on_request(cb.m_pubParam);
            }
            if (g_state == 1 && cb.m_iCallback == 703 && cb.m_pubParam && cb.m_cubParam >= 8) {
                ds_call_t hcall = 0;
                memcpy(&hcall, cb.m_pubParam, sizeof hcall);
                if (hcall == g_win.call) {
                    int32_t eres = 0;
                    uint8_t io_fail = 0;
                    if (g_win.md_get_call_result(g_win.pipe, g_win.call, &eres, (int)sizeof eres, 154, &io_fail)) {
                        if (io_fail || (eres != 1 && eres != 25)) {
                            fprintf(stderr, "steam: EncryptedAppTicketResponse failed (io=%d eresult=%d)\n",
                                    (int)io_fail, (int)eres);
                            g_state = -1;
                            g_event = (eres == 3) ? 3 : ((eres == 6) ? 6 : 2);
                        } else {
                            call_ok = (eres == 25) ? 2 : 1;
                        }
                    }
                }
            }
            g_win.md_free_cb(g_win.pipe);
        }
        if (g_state != 1) return g_state == 2;
        if (call_ok) {
            uint32_t n = 0;
            uint32_t min_len = (call_ok == 2) ? (uint32_t)g_userdata_len : 1u;
            if (g_win.get_ticket(g_win.iuser, g_ticket, DS_TICKET_MAX, &n) &&
                n >= min_len && n <= DS_TICKET_MAX) {
                g_ticket_len = (int)n;
                g_state = 2;
                g_event = 1;
                ds_persona_id();
                fprintf(stderr, "steam: ticket %d bytes%s\n", g_ticket_len,
                        call_ok == 2 ? " (cached, rate-limited)" : "");
                return 1;
            }
            fprintf(stderr, "steam: GetEncryptedAppTicket failed after callback (mode=%d len=%u)\n",
                    call_ok, (unsigned)n);
            g_state = -1;
            g_event = 2;
            return 0;
        }
    } else {
        if (g_win.run_cb) g_win.run_cb();
        if (g_state != 1) return g_state == 2;
        uint32_t n = 0;
        if (g_win.get_ticket(g_win.iuser, g_ticket, DS_TICKET_MAX, &n) && n > 0 && n <= DS_TICKET_MAX) {
            g_ticket_len = (int)n;
            g_state = 2;
            g_event = 1;
            ds_persona_id();
            fprintf(stderr, "steam: ticket %d bytes\n", g_ticket_len);
            return 1;
        }
    }
    if (ds_now_ms() - g_t0 > 30000u) {
        fprintf(stderr, "steam: ticket timeout\n");
        g_state = -1;
        g_event = 2;
    }
    return 0;
}

int dopamine_steam_persona(char *out, size_t cap) {
    return g_inited ? ds_copy(g_win.persona(g_win.ifriends), out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_steam_id(char *out, size_t cap) {
    if (!g_inited) return ds_copy("", out, cap);
    char s[32];
    snprintf(s, sizeof s, "%llu", (unsigned long long)g_win.get_steam_id(g_win.iuser));
    return ds_copy(s, out, cap);
}

int dopamine_steam_language(char *out, size_t cap) {
    return g_inited ? ds_copy(g_win.language(g_win.iapps), out, cap) : ds_copy("english", out, cap);
}

void dopamine_steam_shutdown(void) {
    if (g_inited && g_win.shutdown) g_win.shutdown();
    if (g_lib) FreeLibrary((HMODULE)g_lib);
    memset(&g_win, 0, sizeof g_win);
    g_lib = NULL;
    g_inited = 0;
    g_p2p_state = 0;
    memset(&g_p2p, 0, sizeof g_p2p);
    g_state = 0;
    g_event = 0;
    g_ticket_len = 0;
    g_userdata_len = 0;
}

#elif defined(__linux__)

/* ------------------------------------------ Linux: steamclient.so + 'eW' 9-file */

typedef int32_t  ds_pipe_t;
typedef int32_t  ds_user_t;
typedef uint64_t ds_call_t;

typedef struct {
    ds_user_t m_hSteamUser;
    int       m_iCallback;
    uint8_t  *m_pubParam;
    int       m_cubParam;
} ds_cb_msg;

typedef struct {
    void *(*create_iface)(const char *, int *);
    ds_pipe_t (*create_pipe)(void);
    int (*release_pipe)(ds_pipe_t);
    ds_user_t (*connect_global)(ds_pipe_t);
    void (*release_user)(ds_pipe_t, ds_user_t);
    int (*get_cb)(ds_pipe_t, ds_cb_msg *);
    void (*free_cb)(ds_pipe_t);
    int (*get_call_result)(ds_pipe_t, ds_call_t, void *, int, int, int8_t *);

    void *client;
    void *iuser;
    void *ifriends;
    void *iapps;
    ds_pipe_t pipe;
    ds_user_t huser;
    ds_call_t call;

    uint64_t (*get_steam_id)(void *);
    ds_call_t (*req_ticket)(void *, void *, int);
    int (*get_ticket)(void *, void *, int, uint32_t *);
    const char *(*persona)(void *);
    const char *(*language)(void *);
    uint64_t (*get_owner)(void *);
} ds_linux_sc;

static ds_linux_sc g_sc;

#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
/*
 * Flatpak host-side Steam helper client.
 * Activated only when DOPAMINE_STEAM_HELPER points to dopamine-steam-helper:
 * spawns it on the host via `flatpak-spawn --host` so steamclient.so runs in
 * the host PID namespace alongside native Steam.
 */
static int             g_helper_fd = -1;
static pid_t           g_helper_pid = -1;
static pthread_mutex_t g_helper_lock = PTHREAD_MUTEX_INITIALIZER;

static const char *ds_helper_path(void) {
    const char *p = getenv("DOPAMINE_STEAM_HELPER");
    return (p && *p) ? p : NULL;
}

static int ds_helper_configured(void) {
    return ds_helper_path() != NULL;
}

static int ds_using_helper(void) {
    return g_helper_fd >= 0;
}

static void ds_helper_close_locked(void) {
    if (g_helper_fd >= 0) {
        close(g_helper_fd);
        g_helper_fd = -1;
    }
    if (g_helper_pid > 0) {
        int status = 0;
        while (waitpid(g_helper_pid, &status, 0) < 0 && errno == EINTR) {}
        g_helper_pid = -1;
    }
}

static int ds_helper_send_all(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    while (n > 0) {
        ssize_t w = send(fd, p, n, MSG_NOSIGNAL);
        if (w < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        p += (size_t)w;
        n -= (size_t)w;
    }
    return 1;
}

static int ds_helper_recv_all(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    while (n > 0) {
        ssize_t r = recv(fd, p, n, 0);
        if (r < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        if (r == 0) return 0;
        p += (size_t)r;
        n -= (size_t)r;
    }
    return 1;
}

static int ds_helper_spawn_locked(void) {
    if (g_helper_fd >= 0) return 1;
    const char *helper = ds_helper_path();
    if (!helper) return 0;

    int sv[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, sv) != 0) {
        fprintf(stderr, "steam: socketpair failed (%d)\n", errno);
        return 0;
    }

    const char *direct = getenv("DOPAMINE_STEAM_HELPER_DIRECT");
    int use_direct = (direct && strcmp(direct, "1") == 0);

    static const char *const fwd_keys[] = {
        "SteamAppId",
        "SteamGameId",
        "DOPAMINE_BH_OFFICIAL_DIR",
        "BH_PORT_APP_DIR",
        "DOPAMINE_BH_STEAM_SO",
        "DOPAMINE_BH_STEAM_DYLIB",
        "DOPAMINE_STEAM_APPID",
        "DOPAMINE_STEAM_MAC",
        "DOPAMINE_STEAM_CANONICAL_SHA",
        "DOPAMINE_STEAM_P2P",
        "BH_PORT_OFFLINE",
        "DOPAMINE_OFFLINE",
    };
    enum { FWD_COUNT = (int)(sizeof(fwd_keys) / sizeof(fwd_keys[0])) };
    char env_args[FWD_COUNT][DS_PATH + 64];
    char *argv[FWD_COUNT + 8];
    int argc = 0;

    if (!use_direct) {
        argv[argc++] = "flatpak-spawn";
        argv[argc++] = "--host";
        argv[argc++] = "--watch-bus";
        const char *e_app = getenv("DOPAMINE_STEAM_APPID");
        const char *def_app = (e_app && *e_app) ? e_app : DS_APPID_B;
        for (int i = 0; i < FWD_COUNT; i++) {
            const char *val = getenv(fwd_keys[i]);
            if (!val && (strcmp(fwd_keys[i], "SteamAppId") == 0 ||
                         strcmp(fwd_keys[i], "SteamGameId") == 0)) {
                val = def_app;
            }
            if (val && *val) {
                snprintf(env_args[i], sizeof env_args[i], "--env=%s=%s", fwd_keys[i], val);
                argv[argc++] = env_args[i];
            }
        }
        argv[argc++] = (char *)helper;
        argv[argc] = NULL;
    }

    pid_t pid = fork();
    if (pid < 0) {
        close(sv[0]);
        close(sv[1]);
        fprintf(stderr, "steam: fork failed (%d)\n", errno);
        return 0;
    }
    if (pid == 0) {
        if (dup2(sv[1], STDIN_FILENO) < 0 || dup2(sv[1], STDOUT_FILENO) < 0) _exit(127);
        if (sv[0] > 2) close(sv[0]);
        if (sv[1] > 2) close(sv[1]);
        if (use_direct) {
            unsetenv("DOPAMINE_STEAM_HELPER");
            execl(helper, helper, (char *)NULL);
        } else {
            execvp("flatpak-spawn", argv);
        }
        _exit(127);
    }

    close(sv[1]);
    g_helper_fd = sv[0];
    g_helper_pid = pid;
    fprintf(stderr, "steam: started host helper %s (%s, pid=%d)\n",
            helper, use_direct ? "direct" : "flatpak-spawn --host", (int)pid);
    return 1;
}

static int ds_helper_rpc(uint8_t op, uint8_t flags, int16_t arg,
                         const void *req_data, uint32_t req_len,
                         ds_ipc_rep *rep_out, uint8_t **rep_data_out) {
    if (rep_data_out) *rep_data_out = NULL;
    if (rep_out) memset(rep_out, 0, sizeof *rep_out);

    pthread_mutex_lock(&g_helper_lock);
    if (g_helper_fd < 0) {
        pthread_mutex_unlock(&g_helper_lock);
        return 0;
    }

    ds_ipc_req req;
    req.op = op;
    req.flags = flags;
    req.arg = arg;
    req.len = req_data ? req_len : 0u;

    int ok = ds_helper_send_all(g_helper_fd, &req, sizeof req);
    if (ok && req.len > 0) ok = ds_helper_send_all(g_helper_fd, req_data, req.len);

    ds_ipc_rep rep;
    memset(&rep, 0, sizeof rep);
    if (ok) ok = ds_helper_recv_all(g_helper_fd, &rep, sizeof rep);
    if (ok && rep.len > DS_IPC_MAX_PAYLOAD) ok = 0;

    uint8_t *buf = NULL;
    if (ok && rep.len > 0) {
        buf = (uint8_t *)malloc((size_t)rep.len + 1u);
        if (!buf) {
            ok = 0;
        } else {
            ok = ds_helper_recv_all(g_helper_fd, buf, rep.len);
            if (ok) buf[rep.len] = 0;
        }
    }

    if (!ok) {
        free(buf);
        buf = NULL;
        ds_helper_close_locked();
        g_inited = 0;
        if (g_state == 1) { g_state = -1; g_event = 2; }
        if (g_p2p_state == 1) g_p2p_state = -1;
        pthread_mutex_unlock(&g_helper_lock);
        return 0;
    }

    if (op == DS_IPC_SHUTDOWN) {
        ds_helper_close_locked();
    }
    pthread_mutex_unlock(&g_helper_lock);

    if (rep_out) *rep_out = rep;
    if (rep_data_out) {
        *rep_data_out = buf;
    } else {
        free(buf);
    }
    return 1;
}

static int ds_helper_str(uint8_t op, const char *arg_str, const char *fallback, char *out, size_t cap) {
    ds_ipc_rep rep;
    uint8_t *buf = NULL;
    uint32_t alen = arg_str ? (uint32_t)strlen(arg_str) : 0u;
    if (!ds_helper_rpc(op, 0, 0, arg_str, alen, &rep, &buf)) {
        return ds_copy(fallback, out, cap);
    }
    int ok = rep.rc;
    ds_copy(buf ? (const char *)buf : fallback, out, cap);
    free(buf);
    return ok;
}
#endif

static int ds_is_win_dir(const char *p) {
    char a[DS_PATH], b[DS_PATH];
    snprintf(a, sizeof a, "%s/Brawlhalla.exe", p);
    snprintf(b, sizeof b, "%s/BrawlhallaAir.swf", p);
    return access(a, R_OK) == 0 && access(b, R_OK) == 0;
}

int dopamine_steam_find_base(char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_OFFICIAL_DIR");
    if (e && *e) {
        if (ds_is_win_dir(e)) { snprintf(out, cap, "%s", e); return 1; }
        return 0;
    }
    const char *app = getenv("BH_PORT_APP_DIR");
    if (app && *app && ds_is_win_dir(app)) {
        snprintf(out, cap, "%s", app);
        return 1;
    }
    const char *home = getenv("HOME");
    if (home && *home) {
        static const char *const suffixes[] = {
            ".local/share/Steam/steamapps/common/Brawlhalla",
            ".steam/steam/steamapps/common/Brawlhalla",
            ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/Brawlhalla",
        };
        for (size_t i = 0; i < sizeof(suffixes) / sizeof(suffixes[0]); i++) {
            char t[DS_PATH];
            snprintf(t, sizeof t, "%s/%s", home, suffixes[i]);
            if (ds_is_win_dir(t)) { snprintf(out, cap, "%s", t); return 1; }
        }
    }
    return 0;
}

static int ds_find_lib(char *out, size_t cap) {
    const char *e = getenv("DOPAMINE_BH_STEAM_SO");
    if (!e || !*e) e = getenv("DOPAMINE_BH_STEAM_DYLIB");
    if (e && *e) { snprintf(out, cap, "%s", e); return 1; }
    const char *home = getenv("HOME");
    if (home && *home) {
        static const char *const cands[] = {
            ".local/share/Steam/linux64/steamclient.so",
            ".steam/sdk64/steamclient.so",
            ".steam/steam/linux64/steamclient.so",
            ".var/app/com.valvesoftware.Steam/.local/share/Steam/linux64/steamclient.so",
        };
        for (size_t i = 0; i < sizeof(cands) / sizeof(cands[0]); i++) {
            snprintf(out, cap, "%s/%s", home, cands[i]);
            if (access(out, R_OK) == 0) return 1;
        }
    }
    snprintf(out, cap, "steamclient.so");
    return 1;
}

static int ds_read_iface_mac(const char *iface, char out[13]) {
    char p[256], line[64];
    unsigned int b[6];
    snprintf(p, sizeof p, "/sys/class/net/%s/address", iface);
    FILE *f = fopen(p, "r");
    if (!f) return 0;
    int ok = fgets(line, sizeof line, f) != NULL;
    fclose(f);
    if (!ok || sscanf(line, "%x:%x:%x:%x:%x:%x", &b[0], &b[1], &b[2], &b[3], &b[4], &b[5]) != 6) {
        return 0;
    }
    uint8_t m[6] = { (uint8_t)b[0], (uint8_t)b[1], (uint8_t)b[2],
                     (uint8_t)b[3], (uint8_t)b[4], (uint8_t)b[5] };
    if (!ds_valid_mac(m)) return 0;
    snprintf(out, 13, "%02x%02x%02x%02x%02x%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
    return 1;
}

static void ds_get_mac(char out[13]) {
    out[0] = 0;
    const char *env_mac = getenv("DOPAMINE_STEAM_MAC");
    if (env_mac) {
        snprintf(out, 13, "%s", env_mac);
        return;
    }
    /* Prefer the default-route interface (matches Windows GetBestInterface). */
    FILE *rf = fopen("/proc/net/route", "r");
    if (rf) {
        char line[256], iface[64];
        unsigned long dest = 0, gw = 0, flags = 0, mask = 0;
        if (fgets(line, sizeof line, rf)) {
            while (fgets(line, sizeof line, rf)) {
                unsigned long ref = 0, use = 0, metric = 0;
                if (sscanf(line, "%63s %lx %lx %lx %lu %lu %lu %lx",
                           iface, &dest, &gw, &flags, &ref, &use, &metric, &mask) == 8) {
                    if (dest == 0 && mask == 0 && (flags & 1u) && ds_read_iface_mac(iface, out)) {
                        fclose(rf);
                        return;
                    }
                }
            }
        }
        fclose(rf);
    }
    DIR *d = opendir("/sys/class/net");
    if (!d) return;
    struct dirent *ent;
    while ((ent = readdir(d)) != NULL) {
        if (ent->d_name[0] == '.' || strcmp(ent->d_name, "lo") == 0) continue;
        if (ds_read_iface_mac(ent->d_name, out)) break;
    }
    closedir(d);
}

static int ds_build_userdata(void) {
    char mac[13];
    ds_get_mac(mac);
    size_t mlen = strlen(mac);
    size_t need = 2 + (size_t)DS_WIN_FILE_COUNT * 33 + 1 + 2 + mlen;
    if (need > DS_UD_MAX) {
        fprintf(stderr, "steam: userdata size %zu exceeds %d\n", need, DS_UD_MAX);
        return 0;
    }
    uint8_t *p = g_userdata;
    *p++ = 0x65;
    *p++ = 0x57;
    p = ds_hash_files(p, DS_WIN_FILES, DS_WIN_FILE_COUNT);
    *p++ = 0x00;
    *p++ = (uint8_t)((mlen >> 8) & 0xffu);
    *p++ = (uint8_t)(mlen & 0xffu);
    if (mlen > 0) {
        memcpy(p, mac, mlen);
        p += mlen;
    }
    g_userdata_len = (int)(p - g_userdata);
    fprintf(stderr, "steam: mac=%s userdata=%d bytes\n", mlen ? mac : "(none)", g_userdata_len);
    return 1;
}

static void ds_persona_id(void) {
    if (g_sc.iapps && g_sc.get_owner) {
        ds_compute_persona_id((unsigned long long)g_sc.get_owner(g_sc.iapps));
    }
}

static int ds_linux_init_session(int need_attestation) {
    if (g_inited) {
        if (need_attestation && g_userdata_len <= 0) {
            if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) return 0;
            if (!ds_build_userdata()) return 0;
        }
        return 1;
    }
    if (need_attestation && ds_offline_requested()) return 0;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base) && need_attestation) {
        fprintf(stderr,
                "steam: no official Brawlhalla install found "
                "(set DOPAMINE_BH_OFFICIAL_DIR)\n");
        g_state = -1;
        return 0;
    }
    const char *e_app = getenv("DOPAMINE_STEAM_APPID");
    snprintf(g_appid, sizeof g_appid, "%s", (e_app && *e_app) ? e_app : DS_APPID_B);
    setenv("SteamAppId", g_appid, 0);
    setenv("SteamGameId", g_appid, 0);

    char lib[DS_PATH];
    ds_find_lib(lib, sizeof lib);
    g_lib = dlopen(lib, RTLD_NOW | RTLD_LOCAL);
    if (!g_lib) {
        fprintf(stderr, "steam: dlopen %s: %s\n", lib, dlerror());
        if (need_attestation) g_state = -1;
        return 0;
    }

    memset(&g_sc, 0, sizeof g_sc);
#define DS_LOAD(field, name)                                                       \
    do {                                                                           \
        void *sym_ = dlsym(g_lib, name);                                           \
        if (!sym_) {                                                               \
            fprintf(stderr, "steam: missing symbol %s in %s\n", name, lib);        \
            dopamine_steam_shutdown();                                             \
            if (need_attestation) g_state = -1;                                    \
            return 0;                                                              \
        }                                                                          \
        memcpy(&g_sc.field, &sym_, sizeof sym_);                                   \
    } while (0)
    DS_LOAD(create_iface, "CreateInterface");
    DS_LOAD(create_pipe, "Steam_CreateSteamPipe");
    DS_LOAD(release_pipe, "Steam_BReleaseSteamPipe");
    DS_LOAD(connect_global, "Steam_ConnectToGlobalUser");
    DS_LOAD(release_user, "Steam_ReleaseUser");
    DS_LOAD(get_cb, "Steam_BGetCallback");
    DS_LOAD(free_cb, "Steam_FreeLastCallback");
    DS_LOAD(get_call_result, "Steam_GetAPICallResult");
#undef DS_LOAD

    int rc = 0;
    g_sc.client = g_sc.create_iface("SteamClient021", &rc);
    if (!g_sc.client) g_sc.client = g_sc.create_iface("SteamClient020", &rc);
    if (!g_sc.client) g_sc.client = g_sc.create_iface("SteamClient017", &rc);
    if (!g_sc.client) {
        fprintf(stderr, "steam: CreateInterface(SteamClient) failed\n");
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    g_sc.pipe = g_sc.create_pipe();
    g_sc.huser = g_sc.pipe ? g_sc.connect_global(g_sc.pipe) : 0;
    if (!g_sc.pipe || !g_sc.huser) {
        fprintf(stderr, "steam: Steam client connection failed (is Steam running and logged in?)\n");
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    void **cv = *(void ***)g_sc.client;
    void *(*get_user)(void *, ds_user_t, ds_pipe_t, const char *);
    void *(*get_friends)(void *, ds_user_t, ds_pipe_t, const char *);
    void *(*get_apps)(void *, ds_user_t, ds_pipe_t, const char *);
    memcpy(&get_user, &cv[5], sizeof get_user);
    memcpy(&get_friends, &cv[8], sizeof get_friends);
    memcpy(&get_apps, &cv[15], sizeof get_apps);

    g_sc.iuser = get_user(g_sc.client, g_sc.huser, g_sc.pipe, "SteamUser023");
    if (!g_sc.iuser) g_sc.iuser = get_user(g_sc.client, g_sc.huser, g_sc.pipe, "SteamUser021");
    g_sc.ifriends = get_friends(g_sc.client, g_sc.huser, g_sc.pipe, "SteamFriends017");
    g_sc.iapps = get_apps(g_sc.client, g_sc.huser, g_sc.pipe, "STEAMAPPS_INTERFACE_VERSION008");
    if (!g_sc.iuser || !g_sc.ifriends || !g_sc.iapps) {
        fprintf(stderr, "steam: failed to acquire Steam interfaces\n");
        dopamine_steam_shutdown();
        if (need_attestation) g_state = -1;
        return 0;
    }

    void **uv = *(void ***)g_sc.iuser;
    void **fv = *(void ***)g_sc.ifriends;
    void **av = *(void ***)g_sc.iapps;
    memcpy(&g_sc.get_steam_id, &uv[2], sizeof g_sc.get_steam_id);
    memcpy(&g_sc.req_ticket, &uv[21], sizeof g_sc.req_ticket);
    memcpy(&g_sc.get_ticket, &uv[22], sizeof g_sc.get_ticket);
    memcpy(&g_sc.persona, &fv[0], sizeof g_sc.persona);
    memcpy(&g_sc.language, &av[4], sizeof g_sc.language);
    memcpy(&g_sc.get_owner, &av[20], sizeof g_sc.get_owner);

    if (need_attestation && !ds_build_userdata()) {
        dopamine_steam_shutdown();
        g_state = -1;
        return 0;
    }
    ds_persona_id();
    g_inited = 1;
    fprintf(stderr, "steam: base=%s appid=%s lib=%s\n", g_base, g_appid, lib);
    return 1;
}

int dopamine_steam_init(void) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_helper_configured()) {
        if (ds_offline_requested()) return 0;
        pthread_mutex_lock(&g_helper_lock);
        int spawned = ds_helper_spawn_locked();
        pthread_mutex_unlock(&g_helper_lock);
        if (!spawned) {
            g_state = -1;
            return 0;
        }
        ds_ipc_rep rep;
        if (!ds_helper_rpc(DS_IPC_INIT, 0, 0, NULL, 0, &rep, NULL)) {
            g_state = -1;
            return 0;
        }
        g_inited = rep.rc ? 1 : 0;
        g_state = rep.aux1;
        return rep.rc;
    }
#endif
    return ds_linux_init_session(1);
}

static int ds_p2p_bind_os(void) {
    if (!ds_linux_init_session(0) || !g_sc.client) return -1;
    memset(&g_p2p, 0, sizeof g_p2p);

    /* ISteamClient vtable slots (SteamClient021 / Steamworks SDK isteamclient.h):
     *   [9]  GetISteamUtils(HSteamPipe, const char *)
     *   [12] GetISteamGenericInterface(HSteamUser, HSteamPipe, const char *) */
    void **cv = *(void ***)g_sc.client;
    void *(*get_utils)(void *, ds_pipe_t, const char *);
    void *(*get_generic)(void *, ds_user_t, ds_pipe_t, const char *);
    memcpy(&get_utils, &cv[9], sizeof get_utils);
    memcpy(&get_generic, &cv[12], sizeof get_generic);

    g_p2p.messages = get_generic(g_sc.client, g_sc.huser, g_sc.pipe, "SteamNetworkingMessages002");
    g_p2p.net_utils = get_generic(g_sc.client, g_sc.huser, g_sc.pipe, "SteamNetworkingUtils004");
    if (!g_p2p.net_utils) g_p2p.net_utils = get_generic(g_sc.client, g_sc.huser, g_sc.pipe, "SteamNetworkingUtils003");
    g_p2p.sockets = get_generic(g_sc.client, g_sc.huser, g_sc.pipe, "SteamNetworkingSockets012");
    if (!g_p2p.sockets) g_p2p.sockets = get_generic(g_sc.client, g_sc.huser, g_sc.pipe, "SteamNetworkingSockets009");
    g_p2p.steam_utils = get_utils(g_sc.client, g_sc.pipe, "SteamUtils010");
    if (!g_p2p.steam_utils) g_p2p.steam_utils = get_utils(g_sc.client, g_sc.pipe, "SteamUtils009");
    g_p2p.friends = g_sc.ifriends;
    g_p2p.user = g_sc.iuser;

    if (!g_p2p.messages || !g_p2p.net_utils || !g_p2p.friends || !g_p2p.user) {
        fprintf(stderr, "steam p2p (linux): failed to acquire SteamNetworkingMessages002/Utils004\n");
        return -2;
    }

    /* ISteamNetworkingMessages002 vtable slots (isteamnetworkingmessages.h) */
    void **mv = *(void ***)g_p2p.messages;
    memcpy(&g_p2p.send_to, &mv[0], sizeof g_p2p.send_to);
    memcpy(&g_p2p.receive_on, &mv[1], sizeof g_p2p.receive_on);
    memcpy(&g_p2p.accept_session, &mv[2], sizeof g_p2p.accept_session);
    memcpy(&g_p2p.close_session, &mv[3], sizeof g_p2p.close_session);
    memcpy(&g_p2p.session_info, &mv[5], sizeof g_p2p.session_info);

    /* ISteamNetworkingUtils004 vtable slots (isteamnetworkingutils.h) */
    void **nuv = *(void ***)g_p2p.net_utils;
    bool (*check_ping)(void *, float);
    bool (*set_cfg)(void *, int, int, intptr_t, int, const void *);
    memcpy(&g_p2p.relay_status, &nuv[1], sizeof g_p2p.relay_status);
    memcpy(&check_ping, &nuv[7], sizeof check_ping);
    memcpy(&set_cfg, &nuv[16], sizeof set_cfg);

    /* ISteamFriends017 vtable slots (isteamfriends.h) */
    void **fv = *(void ***)g_p2p.friends;
    memcpy(&g_p2p.persona_name, &fv[0], sizeof g_p2p.persona_name);
    memcpy(&g_p2p.friend_count, &fv[3], sizeof g_p2p.friend_count);
    memcpy(&g_p2p.friend_by_index, &fv[4], sizeof g_p2p.friend_by_index);
    memcpy(&g_p2p.persona_state, &fv[6], sizeof g_p2p.persona_state);
    memcpy(&g_p2p.friend_name, &fv[7], sizeof g_p2p.friend_name);
    memcpy(&g_p2p.friend_game, &fv[8], sizeof g_p2p.friend_game);
    memcpy(&g_p2p.medium_avatar, &fv[35], sizeof g_p2p.medium_avatar);
    memcpy(&g_p2p.request_info, &fv[37], sizeof g_p2p.request_info);

    /* ISteamUser vtable slot [2] = GetSteamID */
    g_p2p.user_id = g_sc.get_steam_id;

    /* ISteamUtils010 vtable slots [5]=GetImageSize, [6]=GetImageRGBA */
    if (g_p2p.steam_utils) {
        void **suv = *(void ***)g_p2p.steam_utils;
        memcpy(&g_p2p.image_size, &suv[5], sizeof g_p2p.image_size);
        memcpy(&g_p2p.image_rgba, &suv[6], sizeof g_p2p.image_rgba);
    }

    /* ISteamNetworkingSockets012 vtable slots [22]=InitAuthentication, [23]=GetAuthenticationStatus */
    if (g_p2p.sockets) {
        void **sv = *(void ***)g_p2p.sockets;
        int (*init_auth)(void *);
        memcpy(&init_auth, &sv[22], sizeof init_auth);
        memcpy(&g_p2p.auth_status, &sv[23], sizeof g_p2p.auth_status);
        if (init_auth) init_auth(g_p2p.sockets);
    }

    void (*req_cb)(void *) = ds_p2p_on_request;
    set_cfg(g_p2p.net_utils, DS_P2P_CFG_CALLBACK_SESSION_REQUEST,
            DS_P2P_CFG_SCOPE_GLOBAL, 0, DS_P2P_CFG_TYPE_PTR, &req_cb);
    check_ping(g_p2p.net_utils, 1e10f); /* InitRelayNetworkAccess() */
    return 1;
}

int dopamine_steam_request(void) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        if (!ds_helper_rpc(DS_IPC_REQUEST, 0, 0, NULL, 0, &rep, NULL)) return 0;
        g_state = rep.aux1;
        return rep.rc;
    }
#endif
    if (!g_inited) return 0;
    if (g_state == 2) return 1;
    if (g_state == 1) return 1;
    g_sc.call = g_sc.req_ticket(g_sc.iuser, g_userdata, g_userdata_len);
    if (!g_sc.call) {
        fprintf(stderr, "steam: RequestEncryptedAppTicket returned 0\n");
        g_state = -1;
        g_event = 2;
        return 0;
    }
    g_state = 1;
    g_t0 = ds_now_ms();
    return 1;
}

int dopamine_steam_pump(void) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        static uint64_t last_idle_rpc_ms = 0;
        if (g_state != 1 && g_p2p_state != 1) {
            uint64_t now = ds_now_ms();
            if (now - last_idle_rpc_ms < 200u) return g_state == 2;
            last_idle_rpc_ms = now;
        }
        ds_ipc_rep rep;
        if (!ds_helper_rpc(DS_IPC_PUMP, 0, 0, NULL, 0, &rep, NULL)) return 0;
        g_state = rep.aux1;
        return rep.rc;
    }
#endif
    if (!g_inited) return 0;
    {
        static uint64_t last_idle_pump_ms = 0;
        if (g_state != 1 && g_p2p_state != 1) {
            uint64_t now = ds_now_ms();
            if (now - last_idle_pump_ms < 200u) return g_state == 2;
            last_idle_pump_ms = now;
        }
    }
    int call_ok = 0;
    ds_cb_msg cb;
    while (g_sc.get_cb(g_sc.pipe, &cb)) {
        if (cb.m_iCallback == DS_P2P_CB_SESSION_REQUEST && cb.m_pubParam &&
            cb.m_cubParam >= (int)sizeof(ds_p2p_identity)) {
            ds_p2p_on_request(cb.m_pubParam);
        }
        if (g_state == 1 && cb.m_iCallback == 703 && cb.m_pubParam && cb.m_cubParam >= 8) {
            ds_call_t hcall = 0;
            memcpy(&hcall, cb.m_pubParam, sizeof hcall);
            if (hcall == g_sc.call) {
                int32_t eres = 0;
                int8_t io_fail = 0;
                if (g_sc.get_call_result(g_sc.pipe, g_sc.call, &eres, (int)sizeof eres, 154, &io_fail)) {
                    if (io_fail || (eres != 1 && eres != 25)) {
                        fprintf(stderr, "steam: EncryptedAppTicketResponse failed (io=%d eresult=%d)\n",
                                (int)io_fail, (int)eres);
                        g_state = -1;
                        g_event = (eres == 3) ? 3 : ((eres == 6) ? 6 : 2);
                    } else {
                        call_ok = (eres == 25) ? 2 : 1;
                    }
                }
            }
        }
        g_sc.free_cb(g_sc.pipe);
    }
    if (g_state != 1) return g_state == 2;
    if (call_ok) {
        uint32_t n = 0;
        uint32_t min_len = (call_ok == 2) ? (uint32_t)g_userdata_len : 1u;
        if (g_sc.get_ticket(g_sc.iuser, g_ticket, DS_TICKET_MAX, &n) && n >= min_len && n <= DS_TICKET_MAX) {
            g_ticket_len = (int)n;
            g_state = 2;
            g_event = 1;
            ds_persona_id();
            fprintf(stderr, "steam: ticket %d bytes%s\n", g_ticket_len,
                    call_ok == 2 ? " (cached, rate-limited)" : "");
            return 1;
        }
        fprintf(stderr, "steam: GetEncryptedAppTicket failed after callback (mode=%d len=%u)\n",
                call_ok, (unsigned)n);
        g_state = -1;
        g_event = 2;
        return 0;
    }
    if (ds_now_ms() - g_t0 > 30000u) {
        fprintf(stderr, "steam: ticket timeout\n");
        g_state = -1;
        g_event = 2;
    }
    return 0;
}

int dopamine_steam_persona(char *out, size_t cap) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_PERSONA, NULL, "", out, cap);
#endif
    return g_inited ? ds_copy(g_sc.persona(g_sc.ifriends), out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_steam_id(char *out, size_t cap) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_STEAM_ID, NULL, "", out, cap);
#endif
    if (!g_inited) return ds_copy("", out, cap);
    char s[32];
    snprintf(s, sizeof s, "%llu", (unsigned long long)g_sc.get_steam_id(g_sc.iuser));
    return ds_copy(s, out, cap);
}

int dopamine_steam_language(char *out, size_t cap) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_LANGUAGE, NULL, "english", out, cap);
#endif
    return g_inited ? ds_copy(g_sc.language(g_sc.iapps), out, cap) : ds_copy("english", out, cap);
}

void dopamine_steam_shutdown(void) {
#if !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_helper_rpc(DS_IPC_SHUTDOWN, 0, 0, NULL, 0, NULL, NULL);
    }
#endif
    if (g_sc.pipe && g_sc.huser && g_sc.release_user) g_sc.release_user(g_sc.pipe, g_sc.huser);
    if (g_sc.pipe && g_sc.release_pipe) g_sc.release_pipe(g_sc.pipe);
    if (g_lib) dlclose(g_lib);
    memset(&g_sc, 0, sizeof g_sc);
    g_lib = NULL;
    g_inited = 0;
    g_p2p_state = 0;
    memset(&g_p2p, 0, sizeof g_p2p);
    g_state = 0;
    g_event = 0;
    g_ticket_len = 0;
    g_userdata_len = 0;
}

#else

/* ------------------------------------------- macOS: libsteam_api.dylib + 'em' */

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

static ds_api g_api;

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
    *p++ = 0x65;
    *p++ = 0x6d;
    p = ds_hash_files(p, DS_FILES, DS_FILE_COUNT);
    *p++ = 0x00;
    if ((size_t)(p - g_userdata) != DS_UD_LEN) {
        fprintf(stderr, "steam: userdata size %ld != %d\n",
                (long)(p - g_userdata), DS_UD_LEN);
        return 0;
    }
    g_userdata_len = DS_UD_LEN;
    return 1;
}

static void ds_persona_id(void) {
    ds_compute_persona_id(g_api.get_owner(g_api.apps()));
}

static int ds_mac_init_session(int need_attestation) {
    if (g_inited) {
        if (need_attestation && g_userdata_len <= 0) {
            if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) return 0;
            if (!ds_build_userdata()) return 0;
        }
        return 1;
    }
    if (need_attestation && ds_offline_requested()) return 0;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base) && need_attestation) {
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
        if (need_attestation) g_state = -1;
        return 0;
    }
#define DS_SYM(field, name)                                                        \
    do {                                                                           \
        *(void **)(&g_api.field) = dlsym(g_lib, name);                             \
        if (!g_api.field) {                                                        \
            fprintf(stderr, "steam: missing symbol %s\n", name);                   \
            dopamine_steam_shutdown();                                             \
            if (need_attestation) g_state = -1;                                    \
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

    if (!ds_appid_init()) { dopamine_steam_shutdown(); if (need_attestation) g_state = -1; return 0; }
    if (need_attestation && !ds_build_userdata()) { dopamine_steam_shutdown(); g_state = -1; return 0; }
    ds_persona_id();
    g_inited = 1;
    fprintf(stderr, "steam: base=%s appid=%s\n", g_base, g_appid);
    return 1;
}

int dopamine_steam_init(void) {
    return ds_mac_init_session(1);
}

static int ds_p2p_bind_os(void) {
    if (!ds_mac_init_session(0) || !g_lib) return -1;
    typedef void *(*AccFn)(void);
    typedef bool (*SetCbFn)(void *, void (*)(void *));
    typedef void (*RelayFn)(void *);
    typedef int (*InitAuthFn)(void *);

    memset(&g_p2p, 0, sizeof g_p2p);
    AccFn acc_msg = (AccFn)dlsym(g_lib, "SteamAPI_SteamNetworkingMessages_SteamAPI_v002");
    AccFn acc_nu = (AccFn)dlsym(g_lib, "SteamAPI_SteamNetworkingUtils_SteamAPI_v004");
    if (!acc_nu) acc_nu = (AccFn)dlsym(g_lib, "SteamAPI_SteamNetworkingUtils_SteamAPI_v003");
    AccFn acc_su = (AccFn)dlsym(g_lib, "SteamAPI_SteamUtils_v010");
    if (!acc_su) acc_su = (AccFn)dlsym(g_lib, "SteamAPI_SteamUtils_v009");
    AccFn acc_sock = (AccFn)dlsym(g_lib, "SteamAPI_SteamNetworkingSockets_SteamAPI_v012");
    if (!acc_sock) acc_sock = (AccFn)dlsym(g_lib, "SteamAPI_SteamNetworkingSockets_SteamAPI_v009");

    g_p2p.messages = acc_msg ? acc_msg() : NULL;
    g_p2p.net_utils = acc_nu ? acc_nu() : NULL;
    g_p2p.steam_utils = acc_su ? acc_su() : NULL;
    g_p2p.sockets = acc_sock ? acc_sock() : NULL;
    g_p2p.friends = g_api.friends ? g_api.friends() : NULL;
    g_p2p.user = g_api.user ? g_api.user() : NULL;

#define DS_P2P_MSYM(field, name) do { \
    void *s_ = dlsym(g_lib, name); \
    if (s_) memcpy(&g_p2p.field, &s_, sizeof s_); \
} while (0)
    DS_P2P_MSYM(send_to, "SteamAPI_ISteamNetworkingMessages_SendMessageToUser");
    DS_P2P_MSYM(receive_on, "SteamAPI_ISteamNetworkingMessages_ReceiveMessagesOnChannel");
    DS_P2P_MSYM(release_msg, "SteamAPI_SteamNetworkingMessage_t_Release");
    DS_P2P_MSYM(accept_session, "SteamAPI_ISteamNetworkingMessages_AcceptSessionWithUser");
    DS_P2P_MSYM(close_session, "SteamAPI_ISteamNetworkingMessages_CloseSessionWithUser");
    DS_P2P_MSYM(session_info, "SteamAPI_ISteamNetworkingMessages_GetSessionConnectionInfo");
    DS_P2P_MSYM(relay_status, "SteamAPI_ISteamNetworkingUtils_GetRelayNetworkStatus");
    DS_P2P_MSYM(auth_status, "SteamAPI_ISteamNetworkingSockets_GetAuthenticationStatus");
    DS_P2P_MSYM(run_sockets_cb, "SteamAPI_ISteamNetworkingSockets_RunCallbacks");
    DS_P2P_MSYM(friend_count, "SteamAPI_ISteamFriends_GetFriendCount");
    DS_P2P_MSYM(friend_by_index, "SteamAPI_ISteamFriends_GetFriendByIndex");
    DS_P2P_MSYM(friend_name, "SteamAPI_ISteamFriends_GetFriendPersonaName");
    DS_P2P_MSYM(friend_game, "SteamAPI_ISteamFriends_GetFriendGamePlayed");
    DS_P2P_MSYM(persona_name, "SteamAPI_ISteamFriends_GetPersonaName");
    DS_P2P_MSYM(user_id, "SteamAPI_ISteamUser_GetSteamID");
    DS_P2P_MSYM(medium_avatar, "SteamAPI_ISteamFriends_GetMediumFriendAvatar");
    DS_P2P_MSYM(request_info, "SteamAPI_ISteamFriends_RequestUserInformation");
    DS_P2P_MSYM(image_size, "SteamAPI_ISteamUtils_GetImageSize");
    DS_P2P_MSYM(image_rgba, "SteamAPI_ISteamUtils_GetImageRGBA");
    DS_P2P_MSYM(persona_state, "SteamAPI_ISteamFriends_GetFriendPersonaState");
#undef DS_P2P_MSYM

    if (!g_p2p.messages || !g_p2p.net_utils || !g_p2p.friends || !g_p2p.user ||
        !g_p2p.send_to || !g_p2p.receive_on || !g_p2p.accept_session || !g_p2p.close_session ||
        !g_p2p.session_info || !g_p2p.friend_count || !g_p2p.friend_by_index || !g_p2p.friend_name ||
        !g_p2p.friend_game || !g_p2p.persona_name || !g_p2p.user_id || !g_p2p.persona_state) {
        fprintf(stderr, "steam p2p (macos): missing SteamNetworkingMessages/Friends exports in libsteam_api.dylib\n");
        return -2;
    }

    SetCbFn set_cb = (SetCbFn)dlsym(g_lib, "SteamAPI_ISteamNetworkingUtils_SetGlobalCallback_MessagesSessionRequest");
    RelayFn init_relay = (RelayFn)dlsym(g_lib, "SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess");
    InitAuthFn init_auth = (InitAuthFn)dlsym(g_lib, "SteamAPI_ISteamNetworkingSockets_InitAuthentication");
    if (set_cb) set_cb(g_p2p.net_utils, ds_p2p_on_request);
    if (g_p2p.sockets && init_auth) init_auth(g_p2p.sockets);
    if (init_relay) init_relay(g_p2p.net_utils);
    return 1;
}

int dopamine_steam_request(void) {
    if (!g_inited) return 0;
    if (g_state == 2) return 1;
    if (g_state == 1) return 1;
    if (!g_api.request(g_api.user(), g_userdata, g_userdata_len)) {
        fprintf(stderr, "steam: RequestEncryptedAppTicket returned false\n");
        g_state = -1;
        g_event = 2;
        return 0;
    }
    g_state = 1;
    g_t0 = ds_now_ms();
    return 1;
}

int dopamine_steam_pump(void) {
    if (!g_inited) return 0;
    {
        static uint64_t last_idle_pump_ms = 0;
        if (g_state != 1 && g_p2p_state != 1) {
            uint64_t now = ds_now_ms();
            if (now - last_idle_pump_ms < 200u) return g_state == 2;
            last_idle_pump_ms = now;
        }
    }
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

int dopamine_steam_persona(char *out, size_t cap) {
    return g_inited ? ds_copy(g_api.persona(g_api.friends()), out, cap) : ds_copy("", out, cap);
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

void dopamine_steam_shutdown(void) {
    if (g_inited && g_api.shutdown) g_api.shutdown();
    if (g_lib) dlclose(g_lib);
    g_lib = NULL;
    g_inited = 0;
    g_p2p_state = 0;
    memset(&g_p2p, 0, sizeof g_p2p);
    g_state = 0;
    g_event = 0;
    g_ticket_len = 0;
    g_userdata_len = 0;
}

#endif /* _WIN32 / __linux__ / __APPLE__ */

/* ----------------------------------------------------------- Shared getters */

int dopamine_steam_state(void) {
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        if (ds_helper_rpc(DS_IPC_STATE, 0, 0, NULL, 0, &rep, NULL)) g_state = rep.rc;
    }
#endif
    return g_state;
}

int dopamine_steam_take_event(void) {
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        if (ds_helper_rpc(DS_IPC_TAKE_EVENT, 0, 0, NULL, 0, &rep, NULL)) return rep.rc;
    }
#endif
    int e = g_event;
    g_event = 0;
    return e;
}

int dopamine_steam_ticket(const uint8_t **bytes, int *len) {
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        uint8_t *buf = NULL;
        if (ds_helper_rpc(DS_IPC_TICKET, 0, 0, NULL, 0, &rep, &buf) &&
            rep.rc && buf && rep.len > 0 && rep.len <= DS_TICKET_MAX) {
            memcpy(g_ticket, buf, rep.len);
            g_ticket_len = (int)rep.len;
        }
        free(buf);
    }
#endif
    *bytes = g_ticket_len > 0 ? g_ticket : NULL;
    *len = g_ticket_len;
    return g_ticket_len > 0;
}

int dopamine_steam_persona_id(char *out, size_t cap) {
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_PERSONA_ID, NULL, "", out, cap);
#endif
    return g_inited ? ds_copy(g_persona_id, out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_userdata(char *hex, size_t cap) {
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        if (!hex || cap == 0) return 0;
        return ds_helper_str(DS_IPC_USERDATA, NULL, "", hex, cap);
    }
#endif
    if (!hex || g_userdata_len <= 0 || cap < (size_t)g_userdata_len * 2 + 1) return 0;
    for (int i = 0; i < g_userdata_len; i++) snprintf(hex + 2 * i, 3, "%02x", g_userdata[i]);
    hex[g_userdata_len * 2] = 0;
    return 1;
}

/* ------------------------------------------- Cross-platform Steam P2P API */

int dopamine_steam_p2p_open(void) {
    if (g_p2p_state != 0) return g_p2p_state;
    if (!ds_p2p_allowed()) return g_p2p_state = -4;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_helper_configured()) {
        pthread_mutex_lock(&g_helper_lock);
        int spawned = ds_helper_spawn_locked();
        pthread_mutex_unlock(&g_helper_lock);
        if (!spawned) return g_p2p_state = -1;
        ds_ipc_rep rep;
        if (!ds_helper_rpc(DS_IPC_P2P_OPEN, 0, 0, NULL, 0, &rep, NULL)) return g_p2p_state = -1;
        return g_p2p_state = rep.rc;
    }
#endif
    ds_p2p_lock_init();
    g_p2p_state = ds_p2p_bind_os();
    return g_p2p_state;
}

void dopamine_steam_p2p_pump(void) {
    if (g_p2p_state != 1) return;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_helper_rpc(DS_IPC_P2P_PUMP, 0, 0, NULL, 0, NULL, NULL);
        return;
    }
#endif
    dopamine_steam_pump();
    if (g_p2p.sockets && g_p2p.run_sockets_cb) {
        g_p2p.run_sockets_cb(g_p2p.sockets);
    }
}

int dopamine_steam_p2p_status(char *out, size_t cap) {
    if (!out || cap == 0) return 0;
    if (g_p2p_state != 1) return ds_copy("unavailable", out, cap);
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_P2P_STATUS, NULL, "unavailable", out, cap);
#endif
    ds_p2p_relay_status network;
    ds_p2p_auth_status auth;
    memset(&network, 0, sizeof network);
    memset(&auth, 0, sizeof auth);
    if (g_p2p.sockets && g_p2p.auth_status) g_p2p.auth_status(g_p2p.sockets, &auth);
    if (g_p2p.net_utils && g_p2p.relay_status) g_p2p.relay_status(g_p2p.net_utils, &network);
    snprintf(out, cap, "login %d (%s), relay %d, config %d, any relay %d (%s)",
             auth.available, auth.debug, network.available,
             network.network_config, network.any_relay, network.debug);
    return 1;
}

int dopamine_steam_p2p_link(const char *steam_id_str, char *out, size_t cap) {
    ds_p2p_identity who;
    ds_p2p_session_info info;
    if (!out || cap == 0) return 0;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        if (g_p2p_state != 1 || !steam_id_str) return ds_copy("", out, cap);
        return ds_helper_str(DS_IPC_P2P_LINK, steam_id_str, "", out, cap);
    }
#endif
    if (g_p2p_state != 1 || !ds_p2p_make_identity(steam_id_str, &who)) return ds_copy("", out, cap);
    memset(&info, 0, sizeof info);
    int st = g_p2p.session_info(g_p2p.messages, &who, &info, NULL);
    if (st != info.state) {
        snprintf(out, cap, "state %d, details unreadable (%d)", st, info.state);
    } else {
        snprintf(out, cap, "state %d, end %d (%s), %s", st, info.end_reason, info.end_debug, info.description);
    }
    return 1;
}

int dopamine_steam_p2p_me(char *out, size_t cap) {
    if (!out || cap == 0) return 0;
    if (g_p2p_state != 1) return ds_copy("", out, cap);
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_P2P_ME, NULL, "", out, cap);
#endif
    const char *name = g_p2p.persona_name(g_p2p.friends);
    snprintf(out, cap, "%llu\t%s", (unsigned long long)g_p2p.user_id(g_p2p.user), name ? name : "");
    return 1;
}

char *dopamine_steam_p2p_friends(int *out_len) {
    if (out_len) *out_len = 0;
    if (g_p2p_state != 1) return NULL;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        uint8_t *buf = NULL;
        if (!ds_helper_rpc(DS_IPC_P2P_FRIENDS, 0, 0, NULL, 0, &rep, &buf) || !rep.rc) {
            free(buf);
            return NULL;
        }
        if (!buf) {
            buf = (uint8_t *)calloc(1, 1);
            if (!buf) return NULL;
        }
        if (out_len) *out_len = (int)rep.len;
        return (char *)buf;
    }
#endif
    int count = g_p2p.friend_count(g_p2p.friends, DS_P2P_FRIENDS_IMMEDIATE);
    if (count < 0) count = 0;
    int used = 0, cap = 4096;
    char *text = (char *)malloc((size_t)cap);
    if (!text) return NULL;
    text[0] = 0;
    for (int i = 0; i < count; i++) {
        ds_p2p_friend_game game;
        uint64_t id = g_p2p.friend_by_index(g_p2p.friends, i, DS_P2P_FRIENDS_IMMEDIATE);
        const char *name = g_p2p.friend_name(g_p2p.friends, id);
        memset(&game, 0, sizeof game);
        int playing = (g_p2p.friend_game(g_p2p.friends, id, &game) &&
                       (uint32_t)(game.game_id & 0xFFFFFFu) == DS_P2P_APP_ID) ? 1 : 0;
        int pstate = g_p2p.persona_state(g_p2p.friends, id);
        int need = (int)strlen(name ? name : "") + 64;
        if (used + need >= cap) {
            cap = cap * 2 + need;
            char *grown = (char *)realloc(text, (size_t)cap);
            if (!grown) { free(text); return NULL; }
            text = grown;
        }
        used += snprintf(text + used, (size_t)(cap - used), "%llu\t%d\t%d\t%s\n",
                         (unsigned long long)id, playing, pstate, name ? name : "");
    }
    if (out_len) *out_len = used;
    return text;
}

int dopamine_steam_p2p_send(const char *steam_id_str, const void *data, int length, int channel, int reliable) {
    ds_p2p_identity who;
    if (g_p2p_state != 1 || !data || length < 0 || !steam_id_str) return -1;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        size_t id_len = strlen(steam_id_str);
        if (id_len == 0 || id_len > 65535u || (size_t)length > DS_IPC_MAX_PAYLOAD - 2u - id_len) return -1;
        uint32_t total = (uint32_t)(2u + id_len + (size_t)length);
        uint8_t *buf = (uint8_t *)malloc(total);
        if (!buf) return -1;
        uint16_t id16 = (uint16_t)id_len;
        memcpy(buf, &id16, 2);
        memcpy(buf + 2, steam_id_str, id_len);
        if (length > 0) memcpy(buf + 2 + id_len, data, (size_t)length);
        ds_ipc_rep rep;
        int ok = ds_helper_rpc(DS_IPC_P2P_SEND, reliable ? 1u : 0u, (int16_t)channel, buf, total, &rep, NULL);
        free(buf);
        return ok ? rep.rc : -1;
    }
#endif
    if (!ds_p2p_make_identity(steam_id_str, &who)) return -1;
    int flags = (reliable ? DS_P2P_SEND_RELIABLE : DS_P2P_SEND_UNRELIABLE_NO_DELAY) | DS_P2P_SEND_AUTO_RESTART;
    return g_p2p.send_to(g_p2p.messages, &who, data, (uint32_t)length, flags, channel);
}

uint8_t *dopamine_steam_p2p_receive(int channel, int *out_len) {
    if (out_len) *out_len = 0;
    if (g_p2p_state != 1) return NULL;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        uint8_t *buf = NULL;
        if (!ds_helper_rpc(DS_IPC_P2P_RECEIVE, 0, (int16_t)channel, NULL, 0, &rep, &buf) || !rep.rc || !buf) {
            free(buf);
            return NULL;
        }
        if (out_len) *out_len = (int)rep.len;
        return buf;
    }
#endif
    ds_p2p_msg *msg = NULL;
    if (g_p2p.receive_on(g_p2p.messages, channel, &msg, 1) < 1 || !msg) return NULL;
    int sz = msg->size > 0 ? msg->size : 0;
    uint8_t *out = (uint8_t *)malloc((size_t)(sz + 8));
    if (out) {
        if (msg->peer.type == DS_P2P_ID_STEAM64) {
            memcpy(out, &msg->peer.u.steam_id, 8);
        } else {
            memset(out, 0, 8);
        }
        if (sz > 0 && msg->data) memcpy(out + 8, msg->data, (size_t)sz);
        if (out_len) *out_len = sz + 8;
    }
    if (g_p2p.release_msg) g_p2p.release_msg(msg);
    else if (msg->release) msg->release(msg);
    return out;
}

int dopamine_steam_p2p_request(char *out, size_t cap) {
    if (!out || cap == 0) return 0;
    out[0] = 0;
    if (g_p2p_state != 1) return 0;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) return ds_helper_str(DS_IPC_P2P_REQUEST, NULL, "", out, cap);
#endif
    uint64_t sid = 0;
    ds_p2p_lock();
    if (g_p2p_request_count > 0) {
        sid = g_p2p_requests[0];
        if (--g_p2p_request_count > 0) {
            memmove(g_p2p_requests, g_p2p_requests + 1, sizeof(uint64_t) * (size_t)g_p2p_request_count);
        }
    }
    ds_p2p_unlock();
    if (sid == 0) return 0;
    snprintf(out, cap, "%llu", (unsigned long long)sid);
    return 1;
}

int dopamine_steam_p2p_accept(const char *steam_id_str) {
    ds_p2p_identity who;
    if (g_p2p_state != 1 || !steam_id_str) return 0;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        return ds_helper_rpc(DS_IPC_P2P_ACCEPT, 0, 0, steam_id_str, (uint32_t)strlen(steam_id_str), &rep, NULL) ? rep.rc : 0;
    }
#endif
    if (!ds_p2p_make_identity(steam_id_str, &who)) return 0;
    return g_p2p.accept_session(g_p2p.messages, &who) ? 1 : 0;
}

int dopamine_steam_p2p_close(const char *steam_id_str) {
    ds_p2p_identity who;
    if (g_p2p_state != 1 || !steam_id_str) return 0;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        return ds_helper_rpc(DS_IPC_P2P_CLOSE, 0, 0, steam_id_str, (uint32_t)strlen(steam_id_str), &rep, NULL) ? rep.rc : 0;
    }
#endif
    if (!ds_p2p_make_identity(steam_id_str, &who)) return 0;
    return g_p2p.close_session(g_p2p.messages, &who) ? 1 : 0;
}

int dopamine_steam_p2p_state(const char *steam_id_str) {
    ds_p2p_identity who;
    if (g_p2p_state != 1 || !steam_id_str) return -1;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        return ds_helper_rpc(DS_IPC_P2P_STATE, 0, 0, steam_id_str, (uint32_t)strlen(steam_id_str), &rep, NULL) ? rep.rc : -1;
    }
#endif
    if (!ds_p2p_make_identity(steam_id_str, &who)) return -1;
    return g_p2p.session_info(g_p2p.messages, &who, NULL, NULL);
}

uint8_t *dopamine_steam_p2p_avatar(const char *steam_id_str, int *out_w, int *out_h) {
    if (out_w) *out_w = 0;
    if (out_h) *out_h = 0;
    if (g_p2p_state != 1 || !steam_id_str) return NULL;
#if defined(__linux__) && !defined(DOPAMINE_STEAM_HELPER_MAIN)
    if (ds_using_helper()) {
        ds_ipc_rep rep;
        uint8_t *buf = NULL;
        if (!ds_helper_rpc(DS_IPC_P2P_AVATAR, 0, 0, steam_id_str, (uint32_t)strlen(steam_id_str), &rep, &buf) ||
            !rep.rc || !buf || rep.aux1 <= 0 || rep.aux2 <= 0) {
            free(buf);
            return NULL;
        }
        if (out_w) *out_w = rep.aux1;
        if (out_h) *out_h = rep.aux2;
        return buf;
    }
#endif
    if (!g_p2p.steam_utils || !g_p2p.medium_avatar ||
        !g_p2p.image_size || !g_p2p.image_rgba) return NULL;
    uint64_t who = ds_p2p_parse_id(steam_id_str);
    if (who == 0) return NULL;
    int img = g_p2p.medium_avatar(g_p2p.friends, who);
    if (img == 0 && g_p2p.request_info) g_p2p.request_info(g_p2p.friends, who, false);
    uint32_t w = 0, h = 0;
    if (img <= 0 || !g_p2p.image_size(g_p2p.steam_utils, img, &w, &h) ||
        w == 0 || h == 0 || w > 256 || h > 256) return NULL;
    int nbytes = (int)(w * h * 4u);
    uint8_t *rgba = (uint8_t *)malloc((size_t)nbytes);
    if (!rgba) return NULL;
    if (!g_p2p.image_rgba(g_p2p.steam_utils, img, rgba, nbytes)) {
        free(rgba);
        return NULL;
    }
    if (out_w) *out_w = (int)w;
    if (out_h) *out_h = (int)h;
    return rgba;
}
