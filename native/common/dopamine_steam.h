#ifndef DOPAMINE_STEAM_H
#define DOPAMINE_STEAM_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Resolve the official Brawlhalla.app/Contents directory.
 * Order: DOPAMINE_BH_OFFICIAL_DIR, parent of BH_PORT_APP_DIR, default Steam library.
 * Returns 1 on success. */
int dopamine_steam_find_base(char *out, size_t cap);

/* dlopen the official libsteam_api.dylib, SteamAPI_Init, hash the 7 files and
 * assemble the 234-byte userdata. Returns 1 on success. */
int dopamine_steam_init(void);

/* Start (or re-start) RequestEncryptedAppTicket. Returns 1 if the request was
 * accepted or a ticket is already available. */
int dopamine_steam_request(void);

/* Pump SteamAPI_RunCallbacks and poll GetEncryptedAppTicket.
 * Returns 1 once the ticket has arrived. */
int dopamine_steam_pump(void);

/* 0 = requesting/idle, 1 = ticket ready, -1 = failed. */
int dopamine_steam_state(void);

/* Consume a pending ANE status event: 0 none, 1 ok, 2 general failure,
 * 3 offline, 6 logged in elsewhere. */
int dopamine_steam_take_event(void);

/* Borrowed pointer to the ticket bytes; valid until the next pump. */
int dopamine_steam_ticket(const uint8_t **bytes, int *len);

int dopamine_steam_persona(char *out, size_t cap);
int dopamine_steam_persona_id(char *out, size_t cap);
int dopamine_steam_steam_id(char *out, size_t cap);
int dopamine_steam_language(char *out, size_t cap);

/* Lowercase hex of the exact 234-byte userdata, NUL terminated. */
int dopamine_steam_userdata(char *hex, size_t cap);

void dopamine_steam_shutdown(void);

#ifdef __cplusplus
}
#endif

#endif
