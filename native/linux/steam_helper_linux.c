/*
 * Host-side Steam IPC helper for Flatpak-packaged DopamineBH on Linux.
 *
 * Spawned by native/common/dopamine_steam.c via `flatpak-spawn --host` so
 * steamclient.so executes in the host PID namespace where native Steam can
 * inspect our PID instead of dropping the pipe and aborting after ~7 s.
 *
 * Reads framed ds_ipc_req messages on stdin, invokes dopamine_steam_*(), and
 * writes framed ds_ipc_rep messages on stdout. Exits cleanly on stdin EOF.
 */
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "dopamine_steam.h"
#include "dopamine_steam_ipc.h"

static int read_exact(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    while (n > 0) {
        ssize_t r = read(fd, p, n);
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

static int write_exact(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    while (n > 0) {
        ssize_t w = write(fd, p, n);
        if (w < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        p += (size_t)w;
        n -= (size_t)w;
    }
    return 1;
}

static int send_reply(int32_t rc, int32_t aux1, int32_t aux2, const void *payload, uint32_t len) {
    ds_ipc_rep rep;
    rep.rc = rc;
    rep.aux1 = aux1;
    rep.aux2 = aux2;
    rep.len = payload ? len : 0u;
    if (!write_exact(STDOUT_FILENO, &rep, sizeof rep)) return 0;
    if (rep.len > 0 && !write_exact(STDOUT_FILENO, payload, rep.len)) return 0;
    return 1;
}

static int send_str_reply(int32_t rc, const char *s) {
    uint32_t n = s ? (uint32_t)strlen(s) : 0u;
    return send_reply(rc, 0, 0, s, n);
}

int main(void) {
    signal(SIGPIPE, SIG_IGN);

    for (;;) {
        ds_ipc_req req;
        if (!read_exact(STDIN_FILENO, &req, sizeof req)) break;
        if (req.len > DS_IPC_MAX_PAYLOAD) {
            fprintf(stderr, "steam-helper: payload too large (%u)\n", req.len);
            break;
        }

        uint8_t *payload = NULL;
        if (req.len > 0) {
            payload = (uint8_t *)malloc((size_t)req.len + 1u);
            if (!payload) break;
            if (!read_exact(STDIN_FILENO, payload, req.len)) {
                free(payload);
                break;
            }
            payload[req.len] = 0;
        }

        const char *str_arg = payload ? (const char *)payload : "";
        int ok = 1;
        int stop = 0;
        char buf[4096];

        switch (req.op) {
        case DS_IPC_INIT:
            ok = send_reply(dopamine_steam_init(), dopamine_steam_state(), 0, NULL, 0);
            break;
        case DS_IPC_REQUEST:
            ok = send_reply(dopamine_steam_request(), dopamine_steam_state(), 0, NULL, 0);
            break;
        case DS_IPC_PUMP:
            ok = send_reply(dopamine_steam_pump(), dopamine_steam_state(), 0, NULL, 0);
            break;
        case DS_IPC_STATE:
            ok = send_reply(dopamine_steam_state(), 0, 0, NULL, 0);
            break;
        case DS_IPC_TAKE_EVENT:
            ok = send_reply(dopamine_steam_take_event(), 0, 0, NULL, 0);
            break;
        case DS_IPC_TICKET: {
            const uint8_t *tb = NULL;
            int tlen = 0;
            int has = dopamine_steam_ticket(&tb, &tlen);
            ok = send_reply(has, 0, 0, (has && tb && tlen > 0) ? tb : NULL,
                            (has && tb && tlen > 0) ? (uint32_t)tlen : 0u);
            break;
        }
        case DS_IPC_PERSONA:
            ok = send_str_reply(dopamine_steam_persona(buf, sizeof buf), buf);
            break;
        case DS_IPC_PERSONA_ID:
            ok = send_str_reply(dopamine_steam_persona_id(buf, sizeof buf), buf);
            break;
        case DS_IPC_STEAM_ID:
            ok = send_str_reply(dopamine_steam_steam_id(buf, sizeof buf), buf);
            break;
        case DS_IPC_LANGUAGE:
            ok = send_str_reply(dopamine_steam_language(buf, sizeof buf), buf);
            break;
        case DS_IPC_USERDATA:
            ok = send_str_reply(dopamine_steam_userdata(buf, sizeof buf), buf);
            break;
        case DS_IPC_SHUTDOWN:
            dopamine_steam_shutdown();
            ok = send_reply(1, 0, 0, NULL, 0);
            stop = 1;
            break;
        case DS_IPC_P2P_OPEN:
            ok = send_reply(dopamine_steam_p2p_open(), 0, 0, NULL, 0);
            break;
        case DS_IPC_P2P_PUMP:
            dopamine_steam_p2p_pump();
            ok = send_reply(1, 0, 0, NULL, 0);
            break;
        case DS_IPC_P2P_STATUS:
            ok = send_str_reply(dopamine_steam_p2p_status(buf, sizeof buf), buf);
            break;
        case DS_IPC_P2P_LINK:
            ok = send_str_reply(dopamine_steam_p2p_link(str_arg, buf, sizeof buf), buf);
            break;
        case DS_IPC_P2P_ME:
            ok = send_str_reply(dopamine_steam_p2p_me(buf, sizeof buf), buf);
            break;
        case DS_IPC_P2P_FRIENDS: {
            int flen = 0;
            char *friends = dopamine_steam_p2p_friends(&flen);
            ok = send_reply(friends ? 1 : 0, 0, 0, friends, (friends && flen > 0) ? (uint32_t)flen : 0u);
            free(friends);
            break;
        }
        case DS_IPC_P2P_SEND: {
            int rc = -1;
            if (payload && req.len >= 2u) {
                uint16_t id_len = 0;
                memcpy(&id_len, payload, 2);
                if (2u + (uint32_t)id_len <= req.len && id_len < sizeof buf) {
                    memcpy(buf, payload + 2, id_len);
                    buf[id_len] = 0;
                    const uint8_t *msg_data = payload + 2u + id_len;
                    int msg_len = (int)(req.len - 2u - id_len);
                    rc = dopamine_steam_p2p_send(buf, msg_data, msg_len, (int)req.arg, (int)req.flags);
                }
            }
            ok = send_reply(rc, 0, 0, NULL, 0);
            break;
        }
        case DS_IPC_P2P_RECEIVE: {
            int mlen = 0;
            uint8_t *msg = dopamine_steam_p2p_receive((int)req.arg, &mlen);
            ok = send_reply(msg ? 1 : 0, 0, 0, msg, (msg && mlen > 0) ? (uint32_t)mlen : 0u);
            free(msg);
            break;
        }
        case DS_IPC_P2P_REQUEST:
            ok = send_str_reply(dopamine_steam_p2p_request(buf, sizeof buf), buf);
            break;
        case DS_IPC_P2P_ACCEPT:
            ok = send_reply(dopamine_steam_p2p_accept(str_arg), 0, 0, NULL, 0);
            break;
        case DS_IPC_P2P_CLOSE:
            ok = send_reply(dopamine_steam_p2p_close(str_arg), 0, 0, NULL, 0);
            break;
        case DS_IPC_P2P_STATE:
            ok = send_reply(dopamine_steam_p2p_state(str_arg), 0, 0, NULL, 0);
            break;
        case DS_IPC_P2P_AVATAR: {
            int w = 0, h = 0;
            uint8_t *rgba = dopamine_steam_p2p_avatar(str_arg, &w, &h);
            uint32_t nbytes = (rgba && w > 0 && h > 0) ? (uint32_t)(w * h * 4) : 0u;
            ok = send_reply(rgba ? 1 : 0, w, h, rgba, nbytes);
            free(rgba);
            break;
        }
        default:
            ok = send_reply(-1, 0, 0, NULL, 0);
            break;
        }

        free(payload);
        if (!ok || stop) break;
    }

    dopamine_steam_shutdown();
    return 0;
}
