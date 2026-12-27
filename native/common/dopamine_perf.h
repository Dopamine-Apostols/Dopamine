#ifndef DOPAMINE_PERF_H
#define DOPAMINE_PERF_H

#include <stdint.h>

/* Platform hooks implemented by native/{macos,linux,windows}/perf_<os>.c */
uint64_t dopamine_platform_now_ns(void);
void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns);
void dopamine_platform_spin_until_ns(uint64_t deadline_ns);
double dopamine_platform_default_overshoot_ns(void);
double dopamine_platform_min_tail_ns(void);
double dopamine_platform_max_tail_ns(void);
int dopamine_platform_boost_thread(int realtime_hint);
void dopamine_platform_set_low_priority(void);
int dopamine_platform_cpu_count(void);
int dopamine_platform_tune_socket_extra(int fd);
int dopamine_platform_arch_tag(void);
double dopamine_platform_cpu_percent(void);
double dopamine_platform_gpu_percent(void);
double dopamine_platform_memory_mb(void);

/* Public native C API (also linked by native/tests/test_native.c) */
uint64_t dopamine_now_ns(void);
int dopamine_boost_thread(int realtime_hint);
int dopamine_cpu_count(void);
void dopamine_sleep_until_ns(uint64_t deadline_ns, uint64_t spin_tail_ns);
void dopamine_sleep_seconds(double seconds);
int dopamine_tune_socket_fd(int fd, int is_tcp, int buf_bytes);
void dopamine_metrics_start(void);
void dopamine_metrics_stop(void);
void dopamine_write_file_async(const char *path, const char *data, int len);
double dopamine_cpu_percent(void);
double dopamine_gpu_percent(void);
double dopamine_memory_mb(void);

int dopamine_udp_open(const char *bind_ip, int bind_port, int *out_bound_port);
int dopamine_udp_send(int handle, uint32_t ip_host_order, int port, const uint8_t *data, int len);
int dopamine_udp_pop(int handle, uint8_t *out_buf, int max_len, uint32_t *out_ip, int *out_port, uint64_t *out_ns);
void dopamine_udp_stats(int handle, double *jitter_ms, double *max_gap_ms, uint64_t *packets_in, uint64_t *dropped);
void dopamine_udp_close(int handle);

#endif
