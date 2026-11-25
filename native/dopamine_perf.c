/*
 * DopamineBH High-Precision Runtime Performance Layer (C)
 *
 * Addresses root causes of freezes, micro-stutters, and false rollbacks across macOS (Apple Silicon),
 * Windows, and Linux:
 *  1. Sub-100us monotonic deadline frame pacer:
 *       - macOS:   mach_wait_until() + arm64 yield spin tail (eliminates Sys.sleep(0) scheduler jitter)
 *       - Windows: CreateWaitableTimerExW(HIGH_RESOLUTION) + _mm_pause() spin tail
 *       - Linux:   clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME) + pause/yield spin tail
 *  2. Apple Silicon P-Core Thread Pinning & QoS:
 *       - pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0) prevents macOS from migrating
 *         the game simulation/render thread onto Efficiency cores mid-match.
 *  3. Low-Latency Network Socket Tuning + Dedicated Non-Blocking UDP Receive Ringbuffer:
 *       - Applies TCP_NODELAY, 512KB SO_RCVBUF/SO_SNDBUF, DSCP EF (IP_TOS = 0xB8), and macOS
 *         SO_NET_SERVICE_TYPE = NET_SERVICE_TYPE_RV / VO.
 *       - Dedicated high-priority receiver thread drains UDP match sockets immediately on arrival
 *         with monotonic kernel-close timestamps, preventing GC/frame stalls from turning into
 *         delayed packet bursts and false rollbacks.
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

#ifdef DOPAMINE_HL_NATIVE
#define HL_NAME(n) dopamine_##n
#include <hl.h>
#endif

#if defined(__APPLE__)
#include <mach/mach_time.h>
#include <mach/mach.h>
#include <mach/thread_policy.h>
#include <pthread.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>
#include <poll.h>
#include <errno.h>
#include <signal.h>
#include <execinfo.h>
#elif defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <timeapi.h>
#include <intrin.h>
#else
#include <time.h>
#include <pthread.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>
#include <poll.h>
#include <errno.h>
#include <signal.h>
#include <execinfo.h>
#endif

/* ---- Monotonic Nanosecond Clock & CPU Pause ---- */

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

#if defined(__APPLE__)
static mach_timebase_info_data_t g_timebase = {0, 0};

static inline void init_timebase(void) {
    if (g_timebase.denom == 0) mach_timebase_info(&g_timebase);
}

uint64_t dopamine_now_ns(void) {
    init_timebase();
    uint64_t t = mach_absolute_time();
    /* 128-bit multiply avoids overflow for centuries of uptime */
    return (uint64_t)(((__uint128_t)t * g_timebase.numer) / g_timebase.denom);
}

static inline uint64_t ns_to_mach(uint64_t ns) {
    init_timebase();
    return (uint64_t)(((__uint128_t)ns * g_timebase.denom) / g_timebase.numer);
}
#elif defined(_WIN32)
static LARGE_INTEGER g_qpc_freq = {0};

uint64_t dopamine_now_ns(void) {
    LARGE_INTEGER now;
    if (g_qpc_freq.QuadPart == 0) QueryPerformanceFrequency(&g_qpc_freq);
    QueryPerformanceCounter(&now);
    return (uint64_t)((double)now.QuadPart * (1e9 / (double)g_qpc_freq.QuadPart));
}
#else
uint64_t dopamine_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}
#endif

/* ---- Thread Priority & Apple Silicon P-Core Pinning ---- */

#if defined(__APPLE__) || defined(__linux__)
static void dopamine_crash_handler(int sig) {
    void *frames[32];
    int n = backtrace(frames, 32);
    fprintf(stderr, "\n=== DOPAMINE CRASH signal %d ===\n", sig);
    backtrace_symbols_fd(frames, n, STDERR_FILENO);
    _exit(128 + sig);
}
#endif

int dopamine_boost_thread(int realtime_hint) {
#if defined(__APPLE__) || defined(__linux__)
    static int installed_sig = 0;
    if (!installed_sig) {
        installed_sig = 1;
        signal(SIGSEGV, dopamine_crash_handler);
        signal(SIGBUS, dopamine_crash_handler);
        signal(SIGILL, dopamine_crash_handler);
        signal(SIGABRT, dopamine_crash_handler);
    }
#endif
#if defined(__APPLE__)
    int rc = pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    if (realtime_hint) {
        /* Hint macOS scheduler for low-latency 60-240Hz frame deadlines on P-cores */
        init_timebase();
        thread_time_constraint_policy_data_t policy;
        policy.period = (uint32_t)ns_to_mach(4166667ULL);       /* 240Hz base cadence */
        policy.computation = (uint32_t)ns_to_mach(1500000ULL);  /* 1.5ms budget */
        policy.constraint = (uint32_t)ns_to_mach(3500000ULL);   /* 3.5ms max deadline */
        policy.preemptible = TRUE;
        thread_policy_set(mach_thread_self(), THREAD_TIME_CONSTRAINT_POLICY,
                          (thread_policy_t)&policy, THREAD_TIME_CONSTRAINT_POLICY_COUNT);
    }
    return rc == 0 ? 1 : 0;
#elif defined(_WIN32)
    (void)realtime_hint;
    timeBeginPeriod(1);
    return SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST) ? 1 : 0;
#else
    (void)realtime_hint;
    return 1;
#endif
}

/* ---- Hybrid Adaptive Precision Sleep + Spin-Tail Frame Pacer ---- */

static double g_overshoot_ema_ns =
#if defined(__APPLE__)
    1800000.0; /* macOS timer coalescing adds ~1.2-1.8ms slack on normal QoS threads */
#else
    1000000.0;
#endif

void dopamine_sleep_until_ns(uint64_t deadline_ns, uint64_t spin_tail_ns) {
    uint64_t now = dopamine_now_ns();
    if (now >= deadline_ns) return;

    uint64_t tail = spin_tail_ns;
    if (tail == 0) {
        double adaptive = g_overshoot_ema_ns + 400000.0;
        if (adaptive < 400000.0) adaptive = 400000.0;
        if (adaptive > 3500000.0) adaptive = 3500000.0;
        tail = (uint64_t)adaptive;
    }

    if (deadline_ns - now > tail) {
        uint64_t sleep_target = deadline_ns - tail;
#if defined(__APPLE__)
        mach_wait_until(ns_to_mach(sleep_target));
#elif defined(_WIN32)
        static HANDLE timer = NULL;
        if (!timer) {
            timer = CreateWaitableTimerExW(NULL, NULL, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
            if (!timer) timer = CreateWaitableTimerW(NULL, TRUE, NULL);
        }
        if (timer) {
            LARGE_INTEGER due;
            int64_t wait_100ns = (int64_t)((sleep_target - now) / 100ULL);
            if (wait_100ns > 0) {
                due.QuadPart = -wait_100ns;
                SetWaitableTimer(timer, &due, 0, NULL, NULL, FALSE);
                WaitForSingleObject(timer, INFINITE);
            }
        }
#else
        struct timespec ts;
        ts.tv_sec = (time_t)(sleep_target / 1000000000ULL);
        ts.tv_nsec = (long)(sleep_target % 1000000000ULL);
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
#endif
        uint64_t woke = dopamine_now_ns();
        if (woke > sleep_target) {
            double overshot = (double)(woke - sleep_target);
            if (overshot < 5000000.0) {
                /* Fast attack on spikes, slow decay when scheduler is quiet */
                double alpha = overshot > g_overshoot_ema_ns ? 0.35 : 0.05;
                g_overshoot_ema_ns += (overshot - g_overshoot_ema_ns) * alpha;
            }
        }
    }

    while (dopamine_now_ns() < deadline_ns) {
        cpu_relax();
    }
}

void dopamine_sleep_seconds(double seconds) {
    if (seconds <= 0.0 || !isfinite(seconds)) return;
    if (seconds > 5.0) seconds = 5.0;
    uint64_t now = dopamine_now_ns();
    uint64_t delta = (uint64_t)(seconds * 1e9);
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

    /* DSCP Expedited Forwarding (EF = 46 -> TOS 0xB8) for fighting game rollback packets */
    int tos = 0xB8;
    if (setsockopt(fd, IPPROTO_IP, IP_TOS, (const char *)&tos, sizeof(tos)) == 0) applied |= 8;

#if defined(__APPLE__) && defined(SO_NET_SERVICE_TYPE) && defined(NET_SERVICE_TYPE_RV)
    /* Apple QoS marking for real-time interactive gaming traffic (Wi-Fi WMM AC_VI/AC_VO) */
    int svc = NET_SERVICE_TYPE_RV;
    if (setsockopt(fd, SOL_SOCKET, SO_NET_SERVICE_TYPE, &svc, sizeof(svc)) == 0) applied |= 16;
#endif

    return applied;
}

/* ---- Dedicated Low-Latency Non-Blocking UDP Match Socket Ringbuffer ---- */

#ifndef _WIN32
#define UDP_RING_SLOTS 256 /* power of two */
#define UDP_MAX_PKT    2048

typedef struct {
    uint16_t len;
    uint16_t src_port;
    uint32_t src_ip;
    uint64_t recv_ns;
    uint8_t  data[UDP_MAX_PKT];
} DopamineUdpSlot;

typedef struct {
    int fd;
    volatile int running;
    pthread_t thread;
    uint32_t head; /* written by I/O thread */
    uint32_t tail; /* read by game thread */
    uint64_t packets_in;
    uint64_t packets_dropped;
    uint64_t last_recv_ns;
    double   jitter_ema_ms;
    double   max_gap_ms;
    DopamineUdpSlot slots[UDP_RING_SLOTS];
} DopamineUdpChannel;

#define MAX_UDP_CHANNELS 8
static DopamineUdpChannel *g_udp_channels[MAX_UDP_CHANNELS] = {0};

static void *udp_io_loop(void *arg) {
    DopamineUdpChannel *ch = (DopamineUdpChannel *)arg;
    dopamine_boost_thread(0);

    struct pollfd pfd;
    pfd.fd = ch->fd;
    pfd.events = POLLIN;

    while (ch->running) {
        int pr = poll(&pfd, 1, 20);
        if (pr <= 0 || !(pfd.revents & POLLIN)) continue;

        for (;;) {
            uint32_t h = __atomic_load_n(&ch->head, __ATOMIC_RELAXED);
            uint32_t t = __atomic_load_n(&ch->tail, __ATOMIC_ACQUIRE);
            struct sockaddr_in from;
            socklen_t from_len = sizeof(from);
            uint8_t tmp[UDP_MAX_PKT];

            if ((h - t) >= UDP_RING_SLOTS) {
                /* Drain to avoid kernel drop burst, count ring drop */
                ssize_t n = recvfrom(ch->fd, tmp, sizeof(tmp), 0, (struct sockaddr *)&from, &from_len);
                if (n < 0) break;
                ch->packets_dropped++;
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
                if (gap_ms > ch->max_gap_ms) ch->max_gap_ms = gap_ms;
                /* RFC 3550-style smoothed inter-arrival deviation around 16.67ms 60Hz tick */
                double dev = fabs(gap_ms - 16.6667);
                ch->jitter_ema_ms += (dev - ch->jitter_ema_ms) * 0.0625;
            }
            ch->last_recv_ns = now;
            slot->len = (uint16_t)n;
            slot->src_ip = ntohl(from.sin_addr.s_addr);
            slot->src_port = ntohs(from.sin_port);
            slot->recv_ns = now;
            ch->packets_in++;
            __atomic_store_n(&ch->head, h + 1, __ATOMIC_RELEASE);
        }
    }
    return NULL;
}

int dopamine_udp_open(const char *bind_ip, int bind_port, int *out_bound_port) {
    int slot_idx = -1;
    for (int i = 0; i < MAX_UDP_CHANNELS; i++) {
        if (!g_udp_channels[i]) { slot_idx = i; break; }
    }
    if (slot_idx < 0) return -1;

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
    ch->fd = fd;
    ch->running = 1;
    if (pthread_create(&ch->thread, NULL, udp_io_loop, ch) != 0) {
        close(fd);
        free(ch);
        return -5;
    }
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
    return (int)sendto(g_udp_channels[handle]->fd, data, (size_t)len, 0, (struct sockaddr *)&to, sizeof(to));
}

int dopamine_udp_pop(int handle, uint8_t *out_buf, int max_len, uint32_t *out_ip, int *out_port, uint64_t *out_ns) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return 0;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    uint32_t t = __atomic_load_n(&ch->tail, __ATOMIC_RELAXED);
    uint32_t h = __atomic_load_n(&ch->head, __ATOMIC_ACQUIRE);
    if (t == h) return 0;
    DopamineUdpSlot *slot = &ch->slots[t & (UDP_RING_SLOTS - 1)];
    int n = slot->len < max_len ? slot->len : max_len;
    memcpy(out_buf, slot->data, (size_t)n);
    if (out_ip) *out_ip = slot->src_ip;
    if (out_port) *out_port = slot->src_port;
    if (out_ns) *out_ns = slot->recv_ns;
    __atomic_store_n(&ch->tail, t + 1, __ATOMIC_RELEASE);
    return n;
}

void dopamine_udp_stats(int handle, double *jitter_ms, double *max_gap_ms, uint64_t *packets_in, uint64_t *dropped) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    if (jitter_ms) *jitter_ms = ch->jitter_ema_ms;
    if (max_gap_ms) *max_gap_ms = ch->max_gap_ms;
    if (packets_in) *packets_in = ch->packets_in;
    if (dropped) *dropped = ch->packets_dropped;
    ch->max_gap_ms = 0.0;
}

void dopamine_udp_close(int handle) {
    if (handle < 0 || handle >= MAX_UDP_CHANNELS || !g_udp_channels[handle]) return;
    DopamineUdpChannel *ch = g_udp_channels[handle];
    g_udp_channels[handle] = NULL;
    ch->running = 0;
    pthread_join(ch->thread, NULL);
    close(ch->fd);
    free(ch);
}
#endif

/* ---- HashLink Native Bindings (when compiled into engine binary) ---- */

#ifdef DOPAMINE_HL_NATIVE

HL_PRIM double HL_NAME(now_seconds)(void) {
    return (double)dopamine_now_ns() * 1e-9;
}

HL_PRIM void HL_NAME(sleep_until)(double target_seconds) {
    if (!isfinite(target_seconds) || target_seconds <= 0.0) return;
    dopamine_sleep_until_ns((uint64_t)(target_seconds * 1e9), 0);
}

HL_PRIM int HL_NAME(arch_tag)(void) {
#if defined(__APPLE__) && defined(__aarch64__)
    return 1; /* macOS Apple Silicon ARM64 native */
#elif defined(__APPLE__) && defined(__x86_64__)
    return 2; /* macOS x86_64 */
#elif defined(_WIN32)
    return 3; /* Windows x64 */
#elif defined(__linux__) && defined(__aarch64__)
    return 4; /* Linux ARM64 */
#else
    return 5; /* Linux/Other x64 */
#endif
}

HL_PRIM int HL_NAME(net_udp_open)(vbyte *bind_ip, int bind_port, int *out_port) {
#ifndef _WIN32
    return dopamine_udp_open((const char *)bind_ip, bind_port, out_port);
#else
    (void)bind_ip; (void)bind_port; (void)out_port;
    return -1;
#endif
}

HL_PRIM int HL_NAME(net_udp_send)(int handle, int ip_host, int port, vbyte *data, int offset, int len) {
#ifndef _WIN32
    if (!data || offset < 0 || len <= 0) return -1;
    return dopamine_udp_send(handle, (uint32_t)ip_host, port, (const uint8_t *)data + offset, len);
#else
    (void)handle; (void)ip_host; (void)port; (void)data; (void)offset; (void)len;
    return -1;
#endif
}

HL_PRIM int HL_NAME(net_udp_pop)(int handle, vbyte *out_buf, int max_len, int *out_ip, int *out_port) {
#ifndef _WIN32
    uint32_t ip = 0;
    int port = 0;
    int n = dopamine_udp_pop(handle, (uint8_t *)out_buf, max_len, &ip, &port, NULL);
    if (n > 0) {
        if (out_ip) *out_ip = (int)ip;
        if (out_port) *out_port = port;
    }
    return n;
#else
    (void)handle; (void)out_buf; (void)max_len; (void)out_ip; (void)out_port;
    return 0;
#endif
}

HL_PRIM void HL_NAME(net_udp_close)(int handle) {
#ifndef _WIN32
    dopamine_udp_close(handle);
#else
    (void)handle;
#endif
}

DEFINE_PRIM(_F64, now_seconds, _NO_ARG);
DEFINE_PRIM(_VOID, sleep_until, _F64);
DEFINE_PRIM(_VOID, sleep_seconds, _F64);
DEFINE_PRIM(_I32, boost_thread, _I32);
DEFINE_PRIM(_I32, arch_tag, _NO_ARG);
DEFINE_PRIM(_I32, net_udp_open, _BYTES _I32 _REF(_I32));
DEFINE_PRIM(_I32, net_udp_send, _I32 _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_I32, net_udp_pop, _I32 _BYTES _I32 _REF(_I32) _REF(_I32));
DEFINE_PRIM(_VOID, net_udp_close, _I32);

#endif
