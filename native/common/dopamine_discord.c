/*
 * DopamineBH Cross-Platform Discord IPC Client (OS-agnostic core)
 *
 * Speaks Discord RPC IPC v1 frames asynchronously on a low-priority worker
 * thread so the game's simulation/render loop never blocks on pipe/socket I/O.
 * All OS-specific socket/pipe/thread primitives live in
 * native/{linux,macos,windows}/discord_<os>.c.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dopamine_discord.h"
#include "dopamine_perf.h"

#ifdef DOPAMINE_HL_NATIVE
#define HL_NAME(n) dopamine_##n
#include <hl.h>
#endif

#define DISCORD_OP_HANDSHAKE 0u
#define DISCORD_OP_FRAME     1u
#define DISCORD_OP_CLOSE     2u

#define DISCORD_TICK_MS      100
#define DISCORD_RETRY_NS     5000000000ULL
#define DISCORD_HANDSHAKE_MS 3000
#define DISCORD_MAX_PAYLOAD  65536u
#define DISCORD_BUF_SIZE     8192

static char g_client_id[64] = "";
static char g_desired[DISCORD_BUF_SIZE] = "";
static char g_override_base[512] = "";
static int g_dirty = 0;
static int g_quit = 0;
static int g_thread_started = 0;
static volatile int g_connected = 0;
static uint32_t g_nonce = 0;

static void encode_u32_le(uint8_t *dst, uint32_t v) {
    dst[0] = (uint8_t)(v & 0xFFu);
    dst[1] = (uint8_t)((v >> 8) & 0xFFu);
    dst[2] = (uint8_t)((v >> 16) & 0xFFu);
    dst[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t decode_u32_le(const uint8_t *src) {
    return (uint32_t)src[0]
         | ((uint32_t)src[1] << 8)
         | ((uint32_t)src[2] << 16)
         | ((uint32_t)src[3] << 24);
}

static int read_exact_until(intptr_t h, uint8_t *buf, int want, uint64_t deadline_ns) {
    int got = 0;
    while (got < want) {
        uint64_t now = dopamine_now_ns();
        int rem_ms = 0;
        if (deadline_ns > now) {
            uint64_t diff_ms = (deadline_ns - now) / 1000000ULL;
            rem_ms = diff_ms > 50 ? 50 : (int)(diff_ms > 0 ? diff_ms : 1);
        }
        int r = dopamine_platform_discord_read(h, buf + got, want - got, rem_ms);
        if (r < 0) return -1;
        if (r > 0) {
            got += r;
            continue;
        }
        if (dopamine_now_ns() >= deadline_ns) return 0;
    }
    return 1;
}

static int write_frame(intptr_t h, uint32_t op, const char *json, size_t len) {
    if (len > DISCORD_MAX_PAYLOAD) return 0;
    uint8_t hdr[8];
    encode_u32_le(hdr, op);
    encode_u32_le(hdr + 4, (uint32_t)len);
    if (!dopamine_platform_discord_write_all(h, hdr, 8)) return 0;
    if (len > 0 && !dopamine_platform_discord_write_all(h, json, (int)len)) return 0;
    return 1;
}

/* Returns 1 if a frame was read, 0 on timeout/no data, -1 on error/EOF. */
static int read_frame(intptr_t h, uint32_t *out_op, char *out_buf, size_t out_cap, int timeout_ms) {
    uint64_t deadline = dopamine_now_ns() + (uint64_t)(timeout_ms > 0 ? timeout_ms : 0) * 1000000ULL;
    uint8_t hdr[8];
    int r = dopamine_platform_discord_read(h, hdr, 8, timeout_ms);
    if (r < 0) return -1;
    if (r == 0) return 0;
    if (r < 8) {
        int rest = read_exact_until(h, hdr + r, 8 - r, deadline + 500000000ULL);
        if (rest <= 0) return -1;
    }
    uint32_t op = decode_u32_le(hdr);
    uint32_t plen = decode_u32_le(hdr + 4);
    if (plen > DISCORD_MAX_PAYLOAD) return -1;

    uint64_t body_deadline = dopamine_now_ns() + 1000000000ULL;
    size_t keep = (out_buf && out_cap > 1) ? (plen < out_cap - 1 ? plen : out_cap - 1) : 0;
    if (keep > 0) {
        if (read_exact_until(h, (uint8_t *)out_buf, (int)keep, body_deadline) <= 0) return -1;
        out_buf[keep] = '\0';
    }
    uint32_t left = plen - (uint32_t)keep;
    uint8_t trash[256];
    while (left > 0) {
        int chunk = left > sizeof(trash) ? (int)sizeof(trash) : (int)left;
        if (read_exact_until(h, trash, chunk, body_deadline) <= 0) return -1;
        left -= (uint32_t)chunk;
    }
    if (out_op) *out_op = op;
    return 1;
}

static int send_activity_frame(intptr_t h, const char *activity_json) {
    uint32_t pid = dopamine_platform_discord_pid();
    uint32_t seq = ++g_nonce;
    const char *act = (activity_json && activity_json[0]) ? activity_json : "null";
    size_t cap = strlen(act) + 160;
    char *frame = (char *)malloc(cap);
    if (!frame) return 0;
    int n = snprintf(
        frame, cap,
        "{\"cmd\":\"SET_ACTIVITY\",\"args\":{\"pid\":%u,\"activity\":%s},\"nonce\":\"dopamine-%u-%u\"}",
        pid, act, pid, seq
    );
    int ok = (n > 0 && (size_t)n < cap) ? write_frame(h, DISCORD_OP_FRAME, frame, (size_t)n) : 0;
    free(frame);
    return ok;
}

static intptr_t connect_and_handshake(const char *client_id, const char *override_base) {
    intptr_t h = dopamine_platform_discord_open(override_base[0] ? override_base : NULL);
    if (h == (intptr_t)-1) return (intptr_t)-1;

    char hello[160];
    int n = snprintf(hello, sizeof(hello), "{\"v\":1,\"client_id\":\"%s\"}", client_id);
    if (n <= 0 || (size_t)n >= sizeof(hello) || !write_frame(h, DISCORD_OP_HANDSHAKE, hello, (size_t)n)) {
        dopamine_platform_discord_close(h);
        return (intptr_t)-1;
    }

    uint32_t op = 0;
    char reply[1024];
    reply[0] = '\0';
    int got = read_frame(h, &op, reply, sizeof(reply), DISCORD_HANDSHAKE_MS);
    if (got <= 0 || op == DISCORD_OP_CLOSE || strstr(reply, "\"evt\":\"ERROR\"") != NULL) {
        dopamine_platform_discord_close(h);
        return (intptr_t)-1;
    }
    return h;
}

static int drain_incoming(intptr_t h) {
    for (;;) {
        uint32_t op = 0;
        char buf[512];
        buf[0] = '\0';
        int r = read_frame(h, &op, buf, sizeof(buf), 0);
        if (r == 0) return 1;
        if (r < 0 || op == DISCORD_OP_CLOSE) return 0;
        if (strstr(buf, "\"evt\":\"ERROR\"") != NULL) {
            fprintf(stderr, "dopamine discord ipc error: %.300s\n", buf);
        }
    }
}

static void discord_worker_main(void) {
    intptr_t pipe_h = (intptr_t)-1;
    uint64_t next_retry_ns = 0;
    char desired[DISCORD_BUF_SIZE];
    char client_id[64];
    char override_base[512];
    desired[0] = '\0';
    client_id[0] = '\0';
    override_base[0] = '\0';
    int dirty = 0;

    for (;;) {
        int quit = 0;
        dopamine_platform_discord_lock();
        quit = g_quit;
        if (g_dirty) {
            snprintf(desired, sizeof(desired), "%s", g_desired);
            snprintf(client_id, sizeof(client_id), "%s", g_client_id);
            snprintf(override_base, sizeof(override_base), "%s", g_override_base);
            dirty = 1;
            g_dirty = 0;
        }
        dopamine_platform_discord_unlock();

        if (quit) break;

        if (pipe_h != (intptr_t)-1 && !drain_incoming(pipe_h)) {
            dopamine_platform_discord_close(pipe_h);
            pipe_h = (intptr_t)-1;
            g_connected = 0;
            if (desired[0] && strcmp(desired, "null") != 0) dirty = 1;
        }

        if (dirty && pipe_h == (intptr_t)-1 && strcmp(desired, "null") == 0) {
            dirty = 0;
        }

        if (dirty && pipe_h == (intptr_t)-1 && client_id[0]) {
            uint64_t now = dopamine_now_ns();
            if (now >= next_retry_ns) {
                pipe_h = connect_and_handshake(client_id, override_base);
                if (pipe_h != (intptr_t)-1) {
                    g_connected = 1;
                } else {
                    next_retry_ns = now + DISCORD_RETRY_NS;
                }
            }
        }

        if (dirty && pipe_h != (intptr_t)-1) {
            if (send_activity_frame(pipe_h, desired)) {
                dirty = 0;
            } else {
                dopamine_platform_discord_close(pipe_h);
                pipe_h = (intptr_t)-1;
                g_connected = 0;
                next_retry_ns = dopamine_now_ns() + DISCORD_RETRY_NS;
            }
        }

        /* Event-driven idle: sleep until next reconnect retry, or poll every 5s when connected to detect Discord restarts. */
        int wait_ms = -1;
        if (pipe_h != (intptr_t)-1) {
            wait_ms = 5000;
        } else if (dirty && client_id[0]) {
            uint64_t now = dopamine_now_ns();
            if (now >= next_retry_ns) {
                wait_ms = 0;
            } else {
                uint64_t rem = (next_retry_ns - now) / 1000000ULL;
                wait_ms = rem > 5000ULL ? 5000 : (int)(rem > 0 ? rem : 1);
            }
        }
        if (wait_ms != 0) {
            dopamine_platform_discord_wait(wait_ms);
        }
    }

    if (pipe_h != (intptr_t)-1) {
        send_activity_frame(pipe_h, "null");
        dopamine_platform_discord_sleep_ms(50);
        dopamine_platform_discord_close(pipe_h);
        g_connected = 0;
    }
}

void dopamine_discord_set_pipe_override(const char *base_path) {
    dopamine_platform_discord_lock();
    if (base_path && base_path[0]) {
        snprintf(g_override_base, sizeof(g_override_base), "%s", base_path);
    } else {
        g_override_base[0] = '\0';
    }
    dopamine_platform_discord_unlock();
}

void dopamine_discord_update(const char *client_id, const char *activity_json) {
    if (!client_id || !client_id[0]) return;
    const char *act = (activity_json && activity_json[0]) ? activity_json : "null";

    dopamine_platform_discord_lock();
    if (!g_thread_started && strcmp(act, "null") == 0) {
        dopamine_platform_discord_unlock();
        return;
    }
    snprintf(g_client_id, sizeof(g_client_id), "%s", client_id);
    snprintf(g_desired, sizeof(g_desired), "%s", act);
    g_dirty = 1;
    int need_start = !g_thread_started;
    if (need_start) {
        g_quit = 0;
        g_thread_started = 1;
    }
    dopamine_platform_discord_unlock();

    if (need_start) {
        if (!dopamine_platform_discord_start_thread(discord_worker_main)) {
            dopamine_platform_discord_lock();
            g_thread_started = 0;
            dopamine_platform_discord_unlock();
        }
    } else {
        dopamine_platform_discord_wake();
    }
}

void dopamine_discord_shutdown(void) {
    int started = 0;
    dopamine_platform_discord_lock();
    started = g_thread_started;
    if (started) g_quit = 1;
    dopamine_platform_discord_unlock();

    if (started) {
        dopamine_platform_discord_wake();
        dopamine_platform_discord_join_thread();
        dopamine_platform_discord_lock();
        g_thread_started = 0;
        g_quit = 0;
        g_dirty = 0;
        g_connected = 0;
        dopamine_platform_discord_unlock();
    }
}

int dopamine_discord_is_connected(void) {
    return g_connected;
}

#ifdef DOPAMINE_HL_NATIVE

HL_PRIM void HL_NAME(discord_set)(vbyte *client_id, vbyte *activity_json) {
    dopamine_discord_update((const char *)client_id, (const char *)activity_json);
}

HL_PRIM void HL_NAME(discord_close)(void) {
    dopamine_discord_shutdown();
}

DEFINE_PRIM(_VOID, discord_set, _BYTES _BYTES);
DEFINE_PRIM(_VOID, discord_close, _NO_ARG);

#endif
