#ifndef DOPAMINE_STEAM_IPC_H
#define DOPAMINE_STEAM_IPC_H

/*
 * Framed binary wire protocol between DopamineBH (inside a Flatpak sandbox)
 * and the host-side dopamine-steam-helper process (spawned via
 * `flatpak-spawn --host` so steamclient.so runs in the host PID namespace).
 *
 *   Request:  ds_ipc_req (8 bytes)  + payload[req.len]
 *   Response: ds_ipc_rep (16 bytes) + payload[rep.len]
 */

#include <stdint.h>

enum {
    DS_IPC_INIT        = 1,
    DS_IPC_REQUEST     = 2,
    DS_IPC_PUMP        = 3,
    DS_IPC_STATE       = 4,
    DS_IPC_TAKE_EVENT  = 5,
    DS_IPC_TICKET      = 6,
    DS_IPC_PERSONA     = 7,
    DS_IPC_PERSONA_ID  = 8,
    DS_IPC_STEAM_ID    = 9,
    DS_IPC_LANGUAGE    = 10,
    DS_IPC_USERDATA    = 11,
    DS_IPC_SHUTDOWN    = 12,
    DS_IPC_P2P_OPEN    = 13,
    DS_IPC_P2P_PUMP    = 14,
    DS_IPC_P2P_STATUS  = 15,
    DS_IPC_P2P_LINK    = 16,
    DS_IPC_P2P_ME      = 17,
    DS_IPC_P2P_FRIENDS = 18,
    DS_IPC_P2P_SEND    = 19,
    DS_IPC_P2P_RECEIVE = 20,
    DS_IPC_P2P_REQUEST = 21,
    DS_IPC_P2P_ACCEPT  = 22,
    DS_IPC_P2P_CLOSE   = 23,
    DS_IPC_P2P_STATE   = 24,
    DS_IPC_P2P_AVATAR  = 25,
    DS_IPC_MAX_PAYLOAD = (16u << 20)
};

typedef struct {
    uint8_t  op;
    uint8_t  flags;
    int16_t  arg;
    uint32_t len;
} ds_ipc_req;

typedef struct {
    int32_t  rc;
    int32_t  aux1;
    int32_t  aux2;
    uint32_t len;
} ds_ipc_rep;

#endif
