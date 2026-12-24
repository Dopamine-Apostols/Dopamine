#ifndef DOPAMINE_DISCORD_H
#define DOPAMINE_DISCORD_H

#include <stdint.h>

/*
 * Platform hooks for native/common/dopamine_discord.c, implemented exclusively
 * by native/{linux,macos,windows}/discord_<os>.c.
 */
intptr_t dopamine_platform_discord_open(const char *override_base);
int dopamine_platform_discord_write_all(intptr_t handle, const void *buf, int len);
/* Returns >0 bytes read, 0 on timeout/no data ready, -1 on EOF/error. */
int dopamine_platform_discord_read(intptr_t handle, void *buf, int max_len, int timeout_ms);
void dopamine_platform_discord_close(intptr_t handle);
uint32_t dopamine_platform_discord_pid(void);
void dopamine_platform_discord_sleep_ms(int ms);
/* Block until woken by dopamine_platform_discord_wake() or timeout_ms expires (<0 = indefinite). */
void dopamine_platform_discord_wait(int timeout_ms);
void dopamine_platform_discord_wake(void);
void dopamine_platform_discord_lock(void);
void dopamine_platform_discord_unlock(void);
int dopamine_platform_discord_start_thread(void (*entry)(void));
void dopamine_platform_discord_join_thread(void);

/* Public C API (also linked & tested by native/tests/test_native.c) */
void dopamine_discord_update(const char *client_id, const char *activity_json);
void dopamine_discord_shutdown(void);
int dopamine_discord_is_connected(void);
void dopamine_discord_set_pipe_override(const char *base_path);

#endif
