/*
 * DopamineBH Linux Discord IPC Transport (AF_UNIX socket + pthreads)
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <errno.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#include "../common/dopamine_discord.h"

static pthread_mutex_t g_discord_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_discord_wait_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_discord_wait_cond;
static int g_discord_cond_init = 0;
static int g_discord_woken = 0;
static pthread_t g_discord_thread;
static void (*g_discord_entry)(void) = NULL;

static void ensure_discord_cond(void) {
    if (!g_discord_cond_init) {
        pthread_condattr_t attr;
        pthread_condattr_init(&attr);
        pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
        pthread_cond_init(&g_discord_wait_cond, &attr);
        pthread_condattr_destroy(&attr);
        g_discord_cond_init = 1;
    }
}

static int try_connect_unix(const char *path) {
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    if (strlen(path) >= sizeof(addr.sun_path)) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    addr.sun_family = AF_UNIX;
    snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", path);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -1;
    }
    return fd;
}

intptr_t dopamine_platform_discord_open(const char *override_base) {
    char path[256];
    if (override_base && override_base[0]) {
        for (int i = 0; i < 10; i++) {
            snprintf(path, sizeof(path), "%s%d", override_base, i);
            int fd = try_connect_unix(path);
            if (fd >= 0) return (intptr_t)fd;
        }
        return (intptr_t)-1;
    }

    const char *xdg = getenv("XDG_RUNTIME_DIR");
    const char *dirs[8];
    int ndirs = 0;
    char flatpak_dir[256];
    char snap_dir[256];
    if (xdg && xdg[0]) {
        dirs[ndirs++] = xdg;
        snprintf(flatpak_dir, sizeof(flatpak_dir), "%s/app/com.discordapp.Discord", xdg);
        dirs[ndirs++] = flatpak_dir;
        snprintf(snap_dir, sizeof(snap_dir), "%s/snap.discord", xdg);
        dirs[ndirs++] = snap_dir;
    }
    const char *env_vars[] = {"TMPDIR", "TMP", "TEMP"};
    for (int e = 0; e < 3; e++) {
        const char *v = getenv(env_vars[e]);
        if (v && v[0] && ndirs < 7) dirs[ndirs++] = v;
    }
    dirs[ndirs++] = "/tmp";

    for (int d = 0; d < ndirs; d++) {
        size_t dl = strlen(dirs[d]);
        const char *sep = (dl > 0 && dirs[d][dl - 1] == '/') ? "" : "/";
        for (int i = 0; i < 10; i++) {
            snprintf(path, sizeof(path), "%s%sdiscord-ipc-%d", dirs[d], sep, i);
            int fd = try_connect_unix(path);
            if (fd >= 0) return (intptr_t)fd;
        }
    }
    return (intptr_t)-1;
}

int dopamine_platform_discord_write_all(intptr_t handle, const void *buf, int len) {
    int fd = (int)handle;
    const uint8_t *p = (const uint8_t *)buf;
    int left = len;
    while (left > 0) {
        ssize_t n = send(fd, p, (size_t)left, MSG_NOSIGNAL);
        if (n < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        if (n == 0) return 0;
        p += n;
        left -= (int)n;
    }
    return 1;
}

int dopamine_platform_discord_read(intptr_t handle, void *buf, int max_len, int timeout_ms) {
    int fd = (int)handle;
    struct pollfd pfd;
    pfd.fd = fd;
    pfd.events = POLLIN;
    pfd.revents = 0;
    int pr;
    do {
        pr = poll(&pfd, 1, timeout_ms);
    } while (pr < 0 && errno == EINTR);
    if (pr < 0) return -1;
    if (pr == 0) return 0;
    if (pfd.revents & (POLLERR | POLLNVAL)) return -1;
    if (!(pfd.revents & POLLIN)) {
        return (pfd.revents & POLLHUP) ? -1 : 0;
    }
    ssize_t n;
    do {
        n = recv(fd, buf, (size_t)max_len, 0);
    } while (n < 0 && errno == EINTR);
    if (n <= 0) return -1;
    return (int)n;
}

void dopamine_platform_discord_close(intptr_t handle) {
    if (handle != (intptr_t)-1) close((int)handle);
}

uint32_t dopamine_platform_discord_pid(void) {
    return (uint32_t)getpid();
}

void dopamine_platform_discord_sleep_ms(int ms) {
    if (ms <= 0) return;
    struct timespec ts;
    ts.tv_sec = ms / 1000;
    ts.tv_nsec = (long)(ms % 1000) * 1000000L;
    nanosleep(&ts, NULL);
}

void dopamine_platform_discord_wait(int timeout_ms) {
    pthread_mutex_lock(&g_discord_wait_mutex);
    ensure_discord_cond();
    if (!g_discord_woken) {
        if (timeout_ms < 0) {
            pthread_cond_wait(&g_discord_wait_cond, &g_discord_wait_mutex);
        } else if (timeout_ms > 0) {
            struct timespec ts;
            clock_gettime(CLOCK_MONOTONIC, &ts);
            ts.tv_sec += timeout_ms / 1000;
            ts.tv_nsec += (long)(timeout_ms % 1000) * 1000000L;
            if (ts.tv_nsec >= 1000000000L) {
                ts.tv_sec += 1;
                ts.tv_nsec -= 1000000000L;
            }
            pthread_cond_timedwait(&g_discord_wait_cond, &g_discord_wait_mutex, &ts);
        }
    }
    g_discord_woken = 0;
    pthread_mutex_unlock(&g_discord_wait_mutex);
}

void dopamine_platform_discord_wake(void) {
    pthread_mutex_lock(&g_discord_wait_mutex);
    ensure_discord_cond();
    g_discord_woken = 1;
    pthread_cond_signal(&g_discord_wait_cond);
    pthread_mutex_unlock(&g_discord_wait_mutex);
}

void dopamine_platform_discord_lock(void) {
    pthread_mutex_lock(&g_discord_mutex);
}

void dopamine_platform_discord_unlock(void) {
    pthread_mutex_unlock(&g_discord_mutex);
}

static void *linux_discord_thread_trampoline(void *arg) {
    (void)arg;
    if (g_discord_entry) g_discord_entry();
    return NULL;
}

int dopamine_platform_discord_start_thread(void (*entry)(void)) {
    g_discord_entry = entry;
    return pthread_create(&g_discord_thread, NULL, linux_discord_thread_trampoline, NULL) == 0 ? 1 : 0;
}

void dopamine_platform_discord_join_thread(void) {
    pthread_join(g_discord_thread, NULL);
}
