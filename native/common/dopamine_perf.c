/*
 * DopamineBH High-Precision Runtime Performance Layer (OS-agnostic core)
 *
 * Delegates clock, deadline sleep, thread QoS, crash handler, and OS socket QoS
 * to native/{macos,linux,windows}/perf_<os>.c.
 */
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif

#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <math.h>
#include "dopamine_perf.h"
#include "dopamine_fast.h"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <intrin.h>
#else
#include <pthread.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>
#include <poll.h>
#include <errno.h>
#endif

#ifdef DOPAMINE_HL_NATIVE
#define HL_NAME(n) dopamine_##n
#include <hl.h>
#endif

static inline void cpu_relax(void) {
#if defined(__aarch64__) || defined(_M_ARM64)
    __asm__ __volatile__("yield");
#elif defined(__x86_64__) || defined(_M_X64) || defined(__i386__)
#ifdef _MSC_VER
    _mm_pause();
#else
    __asm__ __volatile__("pause");
#endif
#endif
}

static inline uint64_t perf_f64_to_u64(double v) {
    uint64_t u;
    memcpy(&u, &v, sizeof(u));
    return u;
}

static inline double perf_u64_to_f64(uint64_t u) {
    double v;
    memcpy(&v, &u, sizeof(v));
    return v;
}

static inline uint64_t perf_atomic_load_u64(const uint64_t *p) {
#ifdef _MSC_VER
    return (uint64_t)InterlockedCompareExchange64((volatile LONG64 *)p, 0, 0);
#else
    return __atomic_load_n(p, __ATOMIC_RELAXED);
#endif
}

static inline void perf_atomic_store_u64(uint64_t *p, uint64_t v) {
#ifdef _MSC_VER
    InterlockedExchange64((volatile LONG64 *)p, (LONG64)v);
#else
    __atomic_store_n(p, v, __ATOMIC_RELAXED);
#endif
}

uint64_t dopamine_now_ns(void) {
    return dopamine_platform_now_ns();
}

int dopamine_boost_thread(int realtime_hint) {
    return dopamine_platform_boost_thread(realtime_hint);
}

int dopamine_cpu_count(void) {
    return dopamine_platform_cpu_count();
}

/* ---- Background Low-Priority System Metrics & Async Telemetry Writer ---- */

static volatile int g_metrics_running = 0;
static volatile int g_metrics_stop_req = 0;
static uint64_t g_cached_cpu_bits = 0;
static uint64_t g_cached_gpu_bits = 0;
static uint64_t g_cached_mem_bits = 0;

static char *g_pending_write_path = NULL;
static char *g_pending_write_data = NULL;
static int   g_pending_write_len = 0;

#ifdef _WIN32
static HANDLE g_metrics_thread = NULL;
static HANDLE g_metrics_event = NULL;
static CRITICAL_SECTION g_metrics_lock;
static volatile LONG g_metrics_lock_init = 0;

static void metrics_lock_ensure(void) {
    if (InterlockedCompareExchange(&g_metrics_lock_init, 1, 0) == 0) {
        InitializeCriticalSection(&g_metrics_lock);
        InterlockedExchange(&g_metrics_lock_init, 2);
    } else {
        while (InterlockedCompareExchange(&g_metrics_lock_init, 2, 2) == 1) SwitchToThread();
    }
}
static void metrics_lock(void) { metrics_lock_ensure(); EnterCriticalSection(&g_metrics_lock); }
static void metrics_unlock(void) { LeaveCriticalSection(&g_metrics_lock); }
#else
static pthread_t g_metrics_thread;
static int g_metrics_pipe[2] = { -1, -1 };
static pthread_mutex_t g_metrics_lock = PTHREAD_MUTEX_INITIALIZER;
static void metrics_lock(void) { pthread_mutex_lock(&g_metrics_lock); }
static void metrics_unlock(void) { pthread_mutex_unlock(&g_metrics_lock); }
#endif

static void atomic_write_file(const char *path, const char *data, int len) {
    if (!path || !path[0] || !data || len < 0) return;
    size_t plen = strlen(path);
    char *tmp = (char *)malloc(plen + 32);
    if (tmp) {
#ifdef _WIN32
        snprintf(tmp, plen + 32, "%s.tmp.%lu", path, (unsigned long)GetCurrentProcessId());
#else
        snprintf(tmp, plen + 32, "%s.tmp.%lu", path, (unsigned long)getpid());
#endif
        FILE *f = fopen(tmp, "wb");
        if (f) {
            size_t wrote = len > 0 ? fwrite(data, 1, (size_t)len, f) : 0;
            int closed = fclose(f);
            if (wrote == (size_t)len && closed == 0) {
#ifdef _WIN32
                int moved = MoveFileExA(tmp, path, MOVEFILE_REPLACE_EXISTING) != 0;
#else
                int moved = rename(tmp, path) == 0;
#endif
                if (moved) {
                    free(tmp);
                    return;
                }
            }
            remove(tmp);
        }
        free(tmp);
    }
    FILE *f = fopen(path, "wb");
    if (f) {
        if (len > 0) (void)fwrite(data, 1, (size_t)len, f);
        fclose(f);
    }
}

static void metrics_flush_pending_write(void) {
    char *path = NULL;
    char *data = NULL;
    int len = 0;
    metrics_lock();
    path = g_pending_write_path;
    data = g_pending_write_data;
    len  = g_pending_write_len;
    g_pending_write_path = NULL;
    g_pending_write_data = NULL;
    g_pending_write_len  = 0;
    metrics_unlock();

    if (path && data && len >= 0) {
        atomic_write_file(path, data, len);
    }
    free(path);
    free(data);
}

static void metrics_sample_once(void) {
    double cpu = dopamine_platform_cpu_percent();
    double gpu = dopamine_platform_gpu_percent();
    double mem = dopamine_platform_memory_mb();
    perf_atomic_store_u64(&g_cached_cpu_bits, perf_f64_to_u64(cpu));
    perf_atomic_store_u64(&g_cached_gpu_bits, perf_f64_to_u64(gpu));
    perf_atomic_store_u64(&g_cached_mem_bits, perf_f64_to_u64(mem));
}

#ifdef _WIN32
static DWORD WINAPI metrics_worker(LPVOID arg) {
    (void)arg;
    dopamine_platform_set_low_priority();
    uint64_t next_sample = dopamine_now_ns();
    while (!g_metrics_stop_req) {
        uint64_t now = dopamine_now_ns();
        if (now >= next_sample) {
            metrics_sample_once();
            next_sample = dopamine_now_ns() + 1000000000ULL;
        }
        metrics_flush_pending_write();
        if (g_metrics_stop_req) break;
        now = dopamine_now_ns();
        DWORD wait_ms = (next_sample > now) ? (DWORD)((next_sample - now) / 1000000ULL) : 10;
        if (wait_ms > 1000) wait_ms = 1000;
        WaitForSingleObject(g_metrics_event, wait_ms);
    }
    metrics_flush_pending_write();
    return 0;
}
#else
static void *metrics_worker(void *arg) {
    (void)arg;
    dopamine_platform_set_low_priority();
    uint64_t next_sample = dopamine_now_ns();
    while (!g_metrics_stop_req) {
        uint64_t now = dopamine_now_ns();
        if (now >= next_sample) {
            metrics_sample_once();
            next_sample = dopamine_now_ns() + 1000000000ULL;
        }
        metrics_flush_pending_write();
        if (g_metrics_stop_req) break;
        now = dopamine_now_ns();
        int wait_ms = (next_sample > now) ? (int)((next_sample - now) / 1000000ULL) : 10;
        if (wait_ms > 1000) wait_ms = 1000;
        struct pollfd pfd;
        pfd.fd = g_metrics_pipe[0];
        pfd.events = POLLIN;
        pfd.revents = 0;
        if (poll(&pfd, 1, wait_ms) > 0 && (pfd.revents & POLLIN)) {
            char drain[64];
            while (read(g_metrics_pipe[0], drain, sizeof(drain)) > 0) {}
        }
    }
    metrics_flush_pending_write();
    return NULL;
}
#endif

static void metrics_wake(void) {
#ifdef _WIN32
    if (g_metrics_event) SetEvent(g_metrics_event);
#else
    if (g_metrics_pipe[1] >= 0) {
        char b = 1;
        (void)!write(g_metrics_pipe[1], &b, 1);
    }
#endif
}

void dopamine_metrics_stop(void) {
    if (!g_metrics_running || g_metrics_stop_req) return;
    /* Discard any queued async write so exit-time synchronous telemetry is never overwritten by an older snapshot. */
    metrics_lock();
    char *drop_p = g_pending_write_path;
    char *drop_d = g_pending_write_data;
    g_pending_write_path = NULL;
    g_pending_write_data = NULL;
    g_pending_write_len  = 0;
    metrics_unlock();
    free(drop_p);
    free(drop_d);

    g_metrics_stop_req = 1;
    metrics_wake();
#ifdef _WIN32
    int joined = 1;
    if (g_metrics_thread) {
        DWORD wr = WaitForSingleObject(g_metrics_thread, 2000);
        if (wr == WAIT_TIMEOUT) {
            joined = 0;
        } else {
            CloseHandle(g_metrics_thread);
            g_metrics_thread = NULL;
        }
    }
    if (joined) {
        if (g_metrics_event) {
            CloseHandle(g_metrics_event);
            g_metrics_event = NULL;
        }
        g_metrics_running = 0;
    }
    /* If the PDH worker timed out, keep g_metrics_running = 1 so exit queries read cached atomics
       instead of invoking unsynchronized PDH on the main thread concurrently with the worker. */
#else
    pthread_join(g_metrics_thread, NULL);
    if (g_metrics_pipe[0] >= 0) { close(g_metrics_pipe[0]); g_metrics_pipe[0] = -1; }
    if (g_metrics_pipe[1] >= 0) { close(g_metrics_pipe[1]); g_metrics_pipe[1] = -1; }
    g_metrics_running = 0;
#endif
}

void dopamine_metrics_start(void) {
    if (g_metrics_running) return;
    static int atexit_added = 0;
    perf_atomic_store_u64(&g_cached_cpu_bits, perf_f64_to_u64(-1.0));
    perf_atomic_store_u64(&g_cached_gpu_bits, perf_f64_to_u64(-1.0));
    perf_atomic_store_u64(&g_cached_mem_bits, perf_f64_to_u64(0.0));
    g_metrics_stop_req = 0;
#ifdef _WIN32
    metrics_lock_ensure();
    g_metrics_event = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!g_metrics_event) return;
    g_metrics_running = 1;
    g_metrics_thread = CreateThread(NULL, 0, metrics_worker, NULL, 0, NULL);
    if (!g_metrics_thread) {
        CloseHandle(g_metrics_event);
        g_metrics_event = NULL;
        g_metrics_running = 0;
        return;
    }
#else
    if (pipe(g_metrics_pipe) != 0) return;
    for (int i = 0; i < 2; i++) {
        int fl = fcntl(g_metrics_pipe[i], F_GETFL, 0);
        if (fl >= 0) fcntl(g_metrics_pipe[i], F_SETFL, fl | O_NONBLOCK);
        int fdfl = fcntl(g_metrics_pipe[i], F_GETFD, 0);
        if (fdfl >= 0) fcntl(g_metrics_pipe[i], F_SETFD, fdfl | FD_CLOEXEC);
    }
    g_metrics_running = 1;
    if (pthread_create(&g_metrics_thread, NULL, metrics_worker, NULL) != 0) {
        close(g_metrics_pipe[0]); close(g_metrics_pipe[1]);
        g_metrics_pipe[0] = g_metrics_pipe[1] = -1;
        g_metrics_running = 0;
        return;
    }
#endif
    if (!atexit_added) {
        atexit_added = 1;
        atexit(dopamine_metrics_stop);
    }
}

void dopamine_write_file_async(const char *path, const char *data, int len) {
    if (!path || !path[0] || !data || len < 0) return;
    if (!g_metrics_running) {
        atomic_write_file(path, data, len);
        return;
    }
    size_t plen = strlen(path);
    char *pcopy = (char *)malloc(plen + 1);
    char *dcopy = (char *)malloc((size_t)(len > 0 ? len : 1));
    if (!pcopy || !dcopy) {
        free(pcopy);
        free(dcopy);
        return;
    }
    memcpy(pcopy, path, plen + 1);
    if (len > 0) memcpy(dcopy, data, (size_t)len);

    metrics_lock();
    char *old_p = g_pending_write_path;
    char *old_d = g_pending_write_data;
    g_pending_write_path = pcopy;
    g_pending_write_data = dcopy;
    g_pending_write_len  = len;
    metrics_unlock();

    free(old_p);
    free(old_d);
    metrics_wake();
}

double dopamine_cpu_percent(void) {
    if (g_metrics_running) return perf_u64_to_f64(perf_atomic_load_u64(&g_cached_cpu_bits));
    return dopamine_platform_cpu_percent();
}

double dopamine_gpu_percent(void) {
    if (g_metrics_running) return perf_u64_to_f64(perf_atomic_load_u64(&g_cached_gpu_bits));
    return dopamine_platform_gpu_percent();
}

double dopamine_memory_mb(void) {
    if (g_metrics_running) return perf_u64_to_f64(perf_atomic_load_u64(&g_cached_mem_bits));
    return dopamine_platform_memory_mb();
}

/* ---- Hybrid Adaptive Precision Sleep + Spin-Tail Frame Pacer ---- */

static double g_overshoot_ema_ns = -1.0;

void dopamine_sleep_until_ns(uint64_t deadline_ns, uint64_t spin_tail_ns) {
    uint64_t now = dopamine_now_ns();
    if (now >= deadline_ns) return;

    if (g_overshoot_ema_ns < 0.0) {
        g_overshoot_ema_ns = dopamine_platform_default_overshoot_ns();
    }

    uint64_t tail = spin_tail_ns;
    if (tail == 0) {
        double min_tail = dopamine_platform_min_tail_ns();
        double max_tail = dopamine_platform_max_tail_ns();
        double adaptive = g_overshoot_ema_ns + 120000.0;
        if (adaptive < min_tail) adaptive = min_tail;
        if (adaptive > max_tail) adaptive = max_tail;
        tail = (uint64_t)adaptive;
    }

    if (deadline_ns - now > tail) {
        uint64_t sleep_target = deadline_ns - tail;
        dopamine_platform_sleep_until_ns(sleep_target, now);
        uint64_t woke = dopamine_now_ns();
        if (woke > sleep_target) {
            double overshot = (double)(woke - sleep_target);
            if (overshot < 5000000.0) {
                double alpha = overshot > g_overshoot_ema_ns ? 0.20 : 0.10;
                g_overshoot_ema_ns += (overshot - g_overshoot_ema_ns) * alpha;
            }
        }
    }

    dopamine_platform_spin_until_ns(deadline_ns);
}

void dopamine_sleep_seconds(double seconds) {
    if (seconds <= 0.0 || !isfinite(seconds)) return;
    if (seconds > 5.0) seconds = 5.0;
    uint64_t now = dopamine_now_ns();
    uint64_t delta = (uint64_t)(seconds * 1e9);
    /* Long sleeps bypass pacer EMA and spin tail to avoid polluting frame pacing */
    if (seconds >= 0.05) {
        dopamine_platform_sleep_until_ns(now + delta, now);
        return;
    }
    dopamine_sleep_until_ns(now + delta, 0);
}

/* ---- Low-Latency Gaming Socket Tuning ---- */

int dopamine_tune_socket_fd(int fd, int is_tcp, int buf_bytes) {
    int applied = 0;
    if (fd < 0) return 0;
    if (buf_bytes <= 0) buf_bytes = 512 * 1024;

    if (setsockopt(fd, SOL_SOCKET, SO_RCVBUF, (const char *)&buf_bytes, sizeof(buf_bytes)) == 0) applied |= 1;
    if (setsockopt(fd, SOL_SOCKET, SO_SNDBUF, (const char *)&buf_bytes, sizeof(buf_bytes)) == 0) applied |= 2;

    if (is_tcp) {
        int one = 1;
        if (setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof(one)) == 0) applied |= 4;
    }

    int tos = 0xB8;
    if (setsockopt(fd, IPPROTO_IP, IP_TOS, (const char *)&tos, sizeof(tos)) == 0) applied |= 8;

    applied |= dopamine_platform_tune_socket_extra(fd);
    return applied;
}

/* ---- Dedicated Low-Latency Non-Blocking UDP Match Socket Ringbuffer ---- */

#define UDP_RING_SLOTS 256
#define UDP_MAX_PKT    2048

typedef struct {
    uint16_t len;
    uint16_t src_port;
    uint32_t src_ip;
    uint64_t recv_ns;
    uint8_t  data[UDP_MAX_PKT];
} DopamineUdpSlot;

typedef struct {
#ifdef _WIN32
    SOCKET fd;
    HANDLE thread;
    WSAEVENT sock_ev;
    HANDLE stop_ev;
#else
    int fd;
    int wake_pipe[2];
    pthread_t thread;
#endif
    volatile int running;
    uint32_t head;
    uint32_t tail;
    uint64_t packets_in;
    uint64_t packets_dropped;
    uint64_t last_recv_ns;
    uint64_t jitter_ema_bits;
    uint64_t max_gap_bits;
    DopamineUdpSlot slots[UDP_RING_SLOTS];
} DopamineUdpChannel;

#define MAX_UDP_CHANNELS 8
static DopamineUdpChannel *g_udp_channels[MAX_UDP_CHANNELS] = {0};

static inline uint32_t udp_atomic_load_acq(const uint32_t *p) {
#ifdef _MSC_VER
    uint32_t v = *(const volatile uint32_t *)p;
    _ReadWriteBarrier();
    return v;
#else
    return __atomic_load_n(p, __ATOMIC_ACQUIRE);
#endif
}

static inline uint32_t udp_atomic_load_rlx(const uint32_t *p) {
#ifdef _MSC_VER
    return *(const volatile uint32_t *)p;
#else
    return __atomic_load_n(p, __ATOMIC_RELAXED);
#endif
}

static inline void udp_atomic_store_rel(uint32_t *p, uint32_t v) {
#ifdef _MSC_VER
    _ReadWriteBarrier();
    *(volatile uint32_t *)p = v;
#else
    __atomic_store_n(p, v, __ATOMIC_RELEASE);
#endif
}

#ifdef _WIN32
static void udp_ensure_wsa(void) {
    static volatile LONG wsa_init = 0;
    if (InterlockedCompareExchange(&wsa_init, 1, 0) == 0) {
        WSADATA wsa;
        if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
            InterlockedExchange(&wsa_init, 0);
        } else {
            InterlockedExchange(&wsa_init, 2);
        }
    } else {
        while (InterlockedCompareExchange(&wsa_init, 2, 2) == 1) {
            SwitchToThread();
        }
    }
}

static DWORD WINAPI udp_io_loop(LPVOID arg) {
    DopamineUdpChannel *ch = (DopamineUdpChannel *)arg;
    dopamine_boost_thread(0);

    WSAEVENT evs[2] = { ch->sock_ev, ch->stop_ev };
    double local_jitter = 0.0;

    while (ch->running) {
        DWORD wr = WSAWaitForMultipleEvents(2, evs, FALSE, WSA_INFINITE, FALSE);
        if (!ch->running || wr == WSA_WAIT_EVENT_0 + 1 || wr == WSA_WAIT_FAILED) break;
        if (wr == WSA_WAIT_EVENT_0) {
            WSANETWORKEVENTS net_ev;
            WSAEnumNetworkEvents(ch->fd, ch->sock_ev, &net_ev);
        }

        for (;;) {
            uint32_t h = udp_atomic_load_rlx(&ch->head);
            uint32_t t = udp_atomic_load_acq(&ch->tail);
            struct sockaddr_in from;
            int from_len = (int)sizeof(from);
            uint8_t tmp[UDP_MAX_PKT];

            if ((h - t) >= UDP_RING_SLOTS) {
                int n = recvfrom(ch->fd, (char *)tmp, (int)sizeof(tmp), 0, (struct sockaddr *)&from, &from_len);
                if (n < 0) {
                    int err = WSAGetLastError();
                    if (err == WSAEMSGSIZE || err == WSAECONNRESET) continue;
                    break;
                }
                perf_atomic_store_u64(&ch->packets_dropped, perf_atomic_load_u64(&ch->packets_dropped) + 1);
                continue;
            }

            DopamineUdpSlot *slot = &ch->slots[h & (UDP_RING_SLOTS - 1)];
            int n = recvfrom(ch->fd, (char *)slot->data, UDP_MAX_PKT, 0, (struct sockaddr *)&from, &from_len);
            if (n < 0) {
                int err = WSAGetLastError();
                if (err == WSAEMSGSIZE || err == WSAECONNRESET) continue;
                break;
            }

            uint64_t now = dopamine_now_ns();
            if (ch->last_recv_ns != 0) {
                double gap_ms = (double)(now - ch->last_recv_ns) * 1e-6;
                double cur_max = perf_u64_to_f64(perf_atomic_load_u64(&ch->max_gap_bits));
                if (gap_ms > cur_max) perf_atomic_store_u64(&ch->max_gap_bits, perf_f64_to_u64(gap_ms));
                double dev = fabs(gap_ms - 16.6667);
                local_jitter += (dev - local_jitter) * 0.0625;
                perf_atomic_store_u64(&ch->jitter_ema_bits, perf_f64_to_u64(local_jitter));
            }
            ch->last_recv_ns = now;
            perf_atomic_store_u64(&ch->packets_in, perf_atomic_load_u64(&ch->packets_in) + 1);
            slot->len = (uint16_t)n;
            slot->src_ip = ntohl(from.sin_addr.s_addr);
            slot->src_port = ntohs(from.sin_port);
            slot->recv_ns = now;
            udp_atomic_store_rel(&ch->head, h + 1);
        }
    }
    return 0;
}
#else
static void *udp_io_loop(void *arg) {
    DopamineUdpChannel *ch = (DopamineUdpChannel *)arg;
    dopamine_boost_thread(0);

    struct pollfd pfds[2];
    pfds[0].fd = ch->fd;
    pfds[0].events = POLLIN;
    pfds[1].fd = ch->wake_pipe[0];
    pfds[1].events = POLLIN;
    double local_jitter = 0.0;

    while (ch->running) {
        pfds[0].revents = 0;
        pfds[1].revents = 0;
        int pr = poll(pfds, 2, -1);
        if (!ch->running || (pr > 0 && (pfds[1].revents & POLLIN))) break;
        if (pr <= 0) continue;
        if (pfds[0].revents & POLLNVAL) break;
        if (pfds[0].revents & (POLLERR | POLLHUP)) {
            int so_err = 0;
            socklen_t so_len = sizeof(so_err);
            (void)getsockopt(ch->fd, SOL_SOCKET, SO_ERROR, &so_err, &so_len);
#ifdef MSG_ERRQUEUE
            /* Drain socket error queue without touching or discarding real incoming datagrams. */
            if (!(pfds[0].revents & POLLIN)) {
                struct sockaddr_in err_from;
                socklen_t err_len = sizeof(err_from);
                uint8_t err_buf[64];
                while (recvfrom(ch->fd, err_buf, sizeof(err_buf), MSG_ERRQUEUE | MSG_DONTWAIT,
                                (struct sockaddr *)&err_from, &err_len) >= 0) {}
            }
#endif
            if (!(pfds[0].revents & POLLIN)) {
                if (so_err == 0 && (pfds[0].revents & POLLHUP)) {
                    struct timespec ts = {0, 1000000L};
                    nanosleep(&ts, NULL);
                }
                continue;
            }
        }
        if (!(pfds[0].revents & POLLIN)) continue;

        for (;;) {
            uint32_t h = udp_atomic_load_rlx(&ch->head);
            uint32_t t = udp_atomic_load_acq(&ch->tail);
            struct sockaddr_in from;
            socklen_t from_len = sizeof(from);
            uint8_t tmp[UDP_MAX_PKT];

            if ((h - t) >= UDP_RING_SLOTS) {
                ssize_t n = recvfrom(ch->fd, tmp, sizeof(tmp), 0, (struct sockaddr *)&from, &from_len);
                if (n < 0) break;
                perf_atomic_store_u64(&ch->packets_dropped, perf_atomic_load_u64(&ch->packets_dropped) + 1);
                continue;
            }

            DopamineUdpSlot *slot = &ch->slots[h & (UDP_RING_SLOTS - 1)];
            ssize_t n = recvfrom(ch->fd, slot->data, UDP_MAX_PKT, 0, (struct sockaddr *)&from, &from_len);
            if (n < 0) {
                if (errno == EAGAIN || errno == EWOULDBLOCK) break;
                break;
            }
            uint64_t now = dopamine_now_ns();
            if (ch->last_recv_ns != 0) {
                double gap_ms = (double)(now - ch->last_recv_ns) * 1e-6;
                double cur_max = perf_u64_to_f64(perf_atomic_load_u64(&ch->max_gap_bits));
                if (gap_ms > cur_max) perf_atomic_store_u64(&ch->max_gap_bits, perf_f64_to_u64(gap_ms));
                double dev = fabs(gap_ms - 16.6667);
                local_jitter += (dev - local_jitter) * 0.0625;
                perf_atomic_store_u64(&ch->jitter_ema_bits, perf_f64_to_u64(local_jitter));
            }
            ch->last_recv_ns = now;
            perf_atomic_store_u64(&ch->packets_in, perf_atomic_load_u64(&ch->packets_in) + 1);
            slot->len = (uint16_t)n;
            slot->src_ip = ntohl(from.sin_addr.s_addr);
            slot->src_port = ntohs(from.sin_port);
            slot->recv_ns = now;
            udp_atomic_store_rel(&ch->head, h + 1);
        }
    }
    return NULL;
}
#endif

int dopamine_udp_open(const char *bind_ip, int bind_port, int *out_bound_port) {
    int slot_idx = -1;
    for (int i = 0; i < MAX_UDP_CHANNELS; i++) {
        if (!g_udp_channels[i]) { slot_idx = i; break; }
    }
    if (slot_idx < 0) return -1;

#ifdef _WIN32
    udp_ensure_wsa();
    SOCKET fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (fd == INVALID_SOCKET) return -2;

    u_long nb = 1;
    ioctlsocket(fd, FIONBIO, &nb);
    /* Suppress WSAECONNRESET on unreachable UDP peers (classic Windows ICMP port-unreachable quirk) */
    {
        BOOL new_behavior = FALSE;
        DWORD bytes_returned = 0;
        WSAIoctl(fd, (DWORD)0x9800000C, &new_behavior, sizeof(new_behavior), NULL, 0, &bytes_returned, NULL, NULL);
    }
    dopamine_tune_socket_fd((int)fd, 0, 512 * 1024);

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)(bind_port > 0 ? bind_port : 0));
    addr.sin_addr.s_addr = (bind_ip && bind_ip[0]) ? inet_addr(bind_ip) : INADDR_ANY;

    if (bind(fd, (struct sockaddr *)&addr, (int)sizeof(addr)) != 0) {
        closesocket(fd);
        return -3;
    }

    int alen = (int)sizeof(addr);
    if (getsockname(fd, (struct sockaddr *)&addr, &alen) == 0 && out_bound_port) {
        *out_bound_port = (int)ntohs(addr.sin_port);
    }

    DopamineUdpChannel *ch = (DopamineUdpChannel *)calloc(1, sizeof(DopamineUdpChannel));
    if (!ch) { closesocket(fd); return -4; }
    ch->fd = fd;
    ch->sock_ev = WSACreateEvent();
    ch->stop_ev = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (ch->sock_ev == WSA_INVALID_EVENT || !ch->stop_ev || WSAEventSelect(fd, ch->sock_ev, FD_READ) != 0) {
        if (ch->sock_ev != WSA_INVALID_EVENT) WSACloseEvent(ch->sock_ev);
        if (ch->stop_ev) CloseHandle(ch->stop_ev);
        closesocket(fd);
        free(ch);
        return -5;
    }
    ch->running = 1;
    ch->thread = CreateThread(NULL, 0, udp_io_loop, ch, 0, NULL);
    if (!ch->thread) {
        WSACloseEvent(ch->sock_ev);
        CloseHandle(ch->stop_ev);
        closesocket(fd);
        free(ch);
        return -5;
    }
#else
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) return -2;

    int flags = fcntl(fd, F_GETFL, 0);
    fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    dopamine_tune_socket_fd(fd, 0, 512 * 1024);

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)(bind_port > 0 ? bind_port : 0));
    addr.sin_addr.s_addr = (bind_ip && bind_ip[0]) ? inet_addr(bind_ip) : INADDR_ANY;

    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -3;
    }

    socklen_t alen = sizeof(addr);
    if (getsockname(fd, (struct sockaddr *)&addr, &alen) == 0 && out_bound_port) {
        *out_bound_port = (int)ntohs(addr.sin_port);
    }

    DopamineUdpChannel *ch = (DopamineUdpChannel *)calloc(1, sizeof(DopamineUdpChannel));
    if (!ch) { close(fd); return -4; }
    if (pipe(ch->wake_pipe) != 0) {
        close(fd);
        free(ch);
        return -5;
    }
    for (int i = 0; i < 2; i++) {
        int fl = fcntl(ch->wake_pipe[i], F_GETFL, 0);
        if (fl >= 0) fcntl(ch->wake_pipe[i], F_SETFL, fl | O_NONBLOCK);
        int fdfl = fcntl(ch->wake_pipe[i], F_GETFD, 0);
        if (fdfl >= 0) fcntl(ch->wake_pipe[i], F_SETFD, fdfl | FD_CLOEXEC);
    }
    ch->fd = fd;
    ch->running = 1;
    if (pthread_create(&ch->thread, NULL, udp_io_loop, ch) != 0) {
        close(ch->wake_pipe[0]); close(ch->wake_pipe[1]);
        close(fd);
        free(ch);
        return -5;
    }
#endif
    g_udp_channels[slot_idx] = ch;
    return slot_idx;
}

int dopamine_udp_send(int handle, uint32_t ip_host_order, int port, const uint8_t *data, int len) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return -1;
    struct sockaddr_in to;
    memset(&to, 0, sizeof(to));
    to.sin_family = AF_INET;
    to.sin_port = htons((uint16_t)port);
    to.sin_addr.s_addr = htonl(ip_host_order);
#ifdef _WIN32
    return sendto(g_udp_channels[handle]->fd, (const char *)data, len, 0, (struct sockaddr *)&to, (int)sizeof(to));
#else
    return (int)sendto(g_udp_channels[handle]->fd, data, (size_t)len, 0, (struct sockaddr *)&to, sizeof(to));
#endif
}

int dopamine_udp_pop(int handle, uint8_t *out_buf, int max_len, uint32_t *out_ip, int *out_port, uint64_t *out_ns) {
    if (!out_buf || max_len <= 0) return 0;
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return 0;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    uint32_t t = udp_atomic_load_rlx(&ch->tail);
    uint32_t h = udp_atomic_load_acq(&ch->head);
    if (t == h) return 0;
    DopamineUdpSlot *slot = &ch->slots[t & (UDP_RING_SLOTS - 1)];
    int n = slot->len < max_len ? slot->len : max_len;
    memcpy(out_buf, slot->data, (size_t)n);
    if (out_ip) *out_ip = slot->src_ip;
    if (out_port) *out_port = slot->src_port;
    if (out_ns) *out_ns = slot->recv_ns;
    udp_atomic_store_rel(&ch->tail, t + 1);
    return n;
}

void dopamine_udp_stats(int handle, double *jitter_ms, double *max_gap_ms, uint64_t *packets_in, uint64_t *dropped) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    if (jitter_ms) *jitter_ms = perf_u64_to_f64(perf_atomic_load_u64(&ch->jitter_ema_bits));
    if (max_gap_ms) *max_gap_ms = perf_u64_to_f64(perf_atomic_load_u64(&ch->max_gap_bits));
    if (packets_in) *packets_in = perf_atomic_load_u64(&ch->packets_in);
    if (dropped) *dropped = perf_atomic_load_u64(&ch->packets_dropped);
    perf_atomic_store_u64(&ch->max_gap_bits, perf_f64_to_u64(0.0));
}

void dopamine_udp_close(int handle) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    g_udp_channels[handle] = NULL;
    ch->running = 0;
#ifdef _WIN32
    SetEvent(ch->stop_ev);
    WaitForSingleObject(ch->thread, INFINITE);
    CloseHandle(ch->thread);
    WSACloseEvent(ch->sock_ev);
    CloseHandle(ch->stop_ev);
    closesocket(ch->fd);
#else
    {
        char b = 1;
        (void)!write(ch->wake_pipe[1], &b, 1);
    }
    pthread_join(ch->thread, NULL);
    close(ch->wake_pipe[0]);
    close(ch->wake_pipe[1]);
    close(ch->fd);
#endif
    free(ch);
}

/* ---- HashLink Native Bindings ---- */

#ifdef DOPAMINE_HL_NATIVE

HL_PRIM double HL_NAME(now_seconds)(void) {
    return (double)dopamine_now_ns() * 1e-9;
}

HL_PRIM void HL_NAME(sleep_until)(double target_seconds) {
    if (!isfinite(target_seconds) || target_seconds <= 0.0) return;
    dopamine_sleep_until_ns((uint64_t)(target_seconds * 1e9), 0);
}

HL_PRIM int HL_NAME(arch_tag)(void) {
    return dopamine_platform_arch_tag();
}

HL_PRIM void HL_NAME(start_metrics)(void) {
    dopamine_metrics_start();
}

HL_PRIM void HL_NAME(stop_metrics)(void) {
    dopamine_metrics_stop();
}

HL_PRIM vbyte *HL_NAME(hash128)(vbyte *data, int len) {
    char hex[33];
    dopamine_hash128_hex((const uint8_t *)data, len > 0 ? (size_t)len : 0u, hex);
    vbyte *out = hl_alloc_bytes(33);
    memcpy(out, hex, 33);
    return out;
}

HL_PRIM void HL_NAME(write_bytes_async)(vbyte *path, vbyte *data, int len) {
    if (!path || !data || len < 0) return;
    dopamine_write_file_async((const char *)path, (const char *)data, len);
}

HL_PRIM int HL_NAME(net_udp_open)(vbyte *bind_ip, int bind_port, int *out_port) {
    return dopamine_udp_open((const char *)bind_ip, bind_port, out_port);
}

HL_PRIM int HL_NAME(net_udp_send)(int handle, int ip_host, int port, vbyte *data, int offset, int len) {
    if (!data || offset < 0 || len <= 0) return -1;
    return dopamine_udp_send(handle, (uint32_t)ip_host, port, (const uint8_t *)data + offset, len);
}

HL_PRIM int HL_NAME(net_udp_pop)(int handle, vbyte *out_buf, int max_len, int *out_ip, int *out_port) {
    uint32_t ip = 0;
    int port = 0;
    int n = dopamine_udp_pop(handle, (uint8_t *)out_buf, max_len, &ip, &port, NULL);
    if (n > 0) {
        if (out_ip) *out_ip = (int)ip;
        if (out_port) *out_port = port;
    }
    return n;
}

HL_PRIM void HL_NAME(net_udp_close)(int handle) {
    dopamine_udp_close(handle);
}

DEFINE_PRIM(_F64, now_seconds, _NO_ARG);
DEFINE_PRIM(_VOID, sleep_until, _F64);
DEFINE_PRIM(_VOID, sleep_seconds, _F64);
DEFINE_PRIM(_I32, boost_thread, _I32);
DEFINE_PRIM(_I32, arch_tag, _NO_ARG);
DEFINE_PRIM(_VOID, start_metrics, _NO_ARG);
DEFINE_PRIM(_VOID, stop_metrics, _NO_ARG);
DEFINE_PRIM(_BYTES, hash128, _BYTES _I32);
DEFINE_PRIM(_VOID, write_bytes_async, _BYTES _BYTES _I32);
DEFINE_PRIM(_I32, cpu_count, _NO_ARG);
DEFINE_PRIM(_F64, cpu_percent, _NO_ARG);
DEFINE_PRIM(_F64, gpu_percent, _NO_ARG);
DEFINE_PRIM(_F64, memory_mb, _NO_ARG);
DEFINE_PRIM(_I32, net_udp_open, _BYTES _I32 _REF(_I32));
DEFINE_PRIM(_I32, net_udp_send, _I32 _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_I32, net_udp_pop, _I32 _BYTES _I32 _REF(_I32) _REF(_I32));
DEFINE_PRIM(_VOID, net_udp_close, _I32);

#endif
