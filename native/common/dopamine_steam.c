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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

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

int dopamine_steam_init(void) {
    if (g_inited) return 1;
    if (ds_offline_requested()) return 0;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) {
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
        g_state = -1;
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
            g_state = -1;                                                          \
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
        g_state = -1;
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
        g_state = -1;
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
        g_state = -1;
        return 0;
    }

    if (!ds_build_userdata()) {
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
    if (g_win.use_manual_dispatch) {
        int call_ok = 0;
        g_win.md_run_frame(g_win.pipe);
        ds_cb_msg cb;
        while (g_win.md_get_cb(g_win.pipe, &cb)) {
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

int dopamine_steam_init(void) {
    if (g_inited) return 1;
    if (ds_offline_requested()) return 0;
    if (!g_base[0] && !dopamine_steam_find_base(g_base, sizeof g_base)) {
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
        g_state = -1;
        return 0;
    }

    memset(&g_sc, 0, sizeof g_sc);
#define DS_LOAD(field, name)                                                       \
    do {                                                                           \
        void *sym_ = dlsym(g_lib, name);                                           \
        if (!sym_) {                                                               \
            fprintf(stderr, "steam: missing symbol %s in %s\n", name, lib);        \
            dopamine_steam_shutdown();                                             \
            g_state = -1;                                                          \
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
        g_state = -1;
        return 0;
    }

    g_sc.pipe = g_sc.create_pipe();
    g_sc.huser = g_sc.pipe ? g_sc.connect_global(g_sc.pipe) : 0;
    if (!g_sc.pipe || !g_sc.huser) {
        fprintf(stderr, "steam: Steam client connection failed (is Steam running and logged in?)\n");
        dopamine_steam_shutdown();
        g_state = -1;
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
        g_state = -1;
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

    if (!ds_build_userdata()) {
        dopamine_steam_shutdown();
        g_state = -1;
        return 0;
    }
    ds_persona_id();
    g_inited = 1;
    fprintf(stderr, "steam: base=%s appid=%s lib=%s\n", g_base, g_appid, lib);
    return 1;
}

int dopamine_steam_request(void) {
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
    if (!g_inited) return 0;
    int call_ok = 0;
    ds_cb_msg cb;
    while (g_sc.get_cb(g_sc.pipe, &cb)) {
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
    return g_inited ? ds_copy(g_sc.persona(g_sc.ifriends), out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_steam_id(char *out, size_t cap) {
    if (!g_inited) return ds_copy("", out, cap);
    char s[32];
    snprintf(s, sizeof s, "%llu", (unsigned long long)g_sc.get_steam_id(g_sc.iuser));
    return ds_copy(s, out, cap);
}

int dopamine_steam_language(char *out, size_t cap) {
    return g_inited ? ds_copy(g_sc.language(g_sc.iapps), out, cap) : ds_copy("english", out, cap);
}

void dopamine_steam_shutdown(void) {
    if (g_sc.pipe && g_sc.huser && g_sc.release_user) g_sc.release_user(g_sc.pipe, g_sc.huser);
    if (g_sc.pipe && g_sc.release_pipe) g_sc.release_pipe(g_sc.pipe);
    if (g_lib) dlclose(g_lib);
    memset(&g_sc, 0, sizeof g_sc);
    g_lib = NULL;
    g_inited = 0;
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

int dopamine_steam_init(void) {
    if (g_inited) return 1;
    if (ds_offline_requested()) return 0;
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
    g_state = 0;
    g_event = 0;
    g_ticket_len = 0;
    g_userdata_len = 0;
}

#endif /* _WIN32 / __linux__ / __APPLE__ */

/* ----------------------------------------------------------- Shared getters */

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

int dopamine_steam_persona_id(char *out, size_t cap) {
    return g_inited ? ds_copy(g_persona_id, out, cap) : ds_copy("", out, cap);
}

int dopamine_steam_userdata(char *hex, size_t cap) {
    if (!hex || g_userdata_len <= 0 || cap < (size_t)g_userdata_len * 2 + 1) return 0;
    for (int i = 0; i < g_userdata_len; i++) snprintf(hex + 2 * i, 3, "%02x", g_userdata[i]);
    hex[g_userdata_len * 2] = 0;
    return 1;
}
