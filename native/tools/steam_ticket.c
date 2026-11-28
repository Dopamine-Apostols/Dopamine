/*
 * Standalone acceptance tool for the reproduced Steam EncryptedAppTicket.
 *
 * build: clang -O2 -Wall -Wextra -I native/common \
 *          native/common/dopamine_steam.c native/tools/steam_ticket.c \
 *          -o build/steam_ticket -ldl
 * run:   DOPAMINE_BH_OFFICIAL_DIR=/path/to/Brawlhalla.app/Contents build/steam_ticket
 */
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
static void st_sleep_ms(unsigned int ms) { Sleep(ms); }
#else
#include <unistd.h>
static void st_sleep_ms(unsigned int ms) { usleep(ms * 1000u); }
#endif

#include "dopamine_steam.h"

int main(void) {
    char base[4096];
    char hex[2048];
    const uint8_t *ticket = NULL;
    int len = 0;

    if (!dopamine_steam_find_base(base, sizeof base)) {
        fprintf(stderr, "FAIL: no official install; set DOPAMINE_BH_OFFICIAL_DIR\n");
        return 2;
    }
    printf("base: %s\n", base);

    if (!dopamine_steam_init()) {
        fprintf(stderr, "FAIL: steam init\n");
        return 3;
    }
    if (!dopamine_steam_userdata(hex, sizeof hex)) {
        fprintf(stderr, "FAIL: userdata\n");
        return 4;
    }
    printf("userdata: %s\n", hex);

    if (!dopamine_steam_request()) {
        fprintf(stderr, "FAIL: ticket request\n");
        return 5;
    }
    for (int i = 0; i < 600; i++) {
        if (dopamine_steam_pump()) break;
        st_sleep_ms(50);
    }
    if (!dopamine_steam_ticket(&ticket, &len)) {
        fprintf(stderr, "FAIL: no ticket (state=%d)\n", dopamine_steam_state());
        return 6;
    }

    printf("ticket_len: %d\n", len);
    printf("ticket: ");
    for (int i = 0; i < len; i++) printf("%02x", ticket[i]);
    printf("\n");

    dopamine_steam_shutdown();
    return 0;
}
