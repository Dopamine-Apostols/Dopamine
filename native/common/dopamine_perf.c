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

#ifdef DOPAMINE_HL_NATIVE
#define HL_NAME(n) dopamine_##n
#include <hl.h>
#endif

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

uint64_t dopamine_now_ns(void) {
    return dopamine_platform_now_ns();
}

int dopamine_boost_thread(int realtime_hint) {
    return dopamine_platform_boost_thread(realtime_hint);
}

double dopamine_cpu_percent(void) {
    return dopamine_platform_cpu_percent();
}

double dopamine_gpu_percent(void) {
    return dopamine_platform_gpu_percent();
}

double dopamine_memory_mb(void) {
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
        double adaptive = g_overshoot_ema_ns + 400000.0;
        if (adaptive < 400000.0) adaptive = 400000.0;
        if (adaptive > 3500000.0) adaptive = 3500000.0;
        tail = (uint64_t)adaptive;
    }

    if (deadline_ns - now > tail) {
        uint64_t sleep_target = deadline_ns - tail;
        dopamine_platform_sleep_until_ns(sleep_target, now);
        uint64_t woke = dopamine_now_ns();
        if (woke > sleep_target) {
            double overshot = (double)(woke - sleep_target);
            if (overshot < 5000000.0) {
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

    int tos = 0xB8;
    if (setsockopt(fd, IPPROTO_IP, IP_TOS, (const char *)&tos, sizeof(tos)) == 0) applied |= 8;

    applied |= dopamine_platform_tune_socket_extra(fd);
    return applied;
}

/* ---- Dedicated Low-Latency Non-Blocking UDP Match Socket Ringbuffer ---- */

#ifndef _WIN32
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
    int fd;
    volatile int running;
    pthread_t thread;
    uint32_t head;
    uint32_t tail;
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
DEFINE_PRIM(_F64, cpu_percent, _NO_ARG);
DEFINE_PRIM(_F64, gpu_percent, _NO_ARG);
DEFINE_PRIM(_F64, memory_mb, _NO_ARG);
DEFINE_PRIM(_I32, net_udp_open, _BYTES _I32 _REF(_I32));
DEFINE_PRIM(_I32, net_udp_send, _I32 _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_I32, net_udp_pop, _I32 _BYTES _I32 _REF(_I32) _REF(_I32));
DEFINE_PRIM(_VOID, net_udp_close, _I32);

#endif
