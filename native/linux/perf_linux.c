/*
 * DopamineBH Linux Performance Backend (x86_64 & ARM64)
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <ctype.h>
#include <dirent.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <signal.h>
#include <execinfo.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include "../common/dopamine_perf.h"

static inline void linux_cpu_relax(void) {
#if defined(__aarch64__)
    __asm__ __volatile__("yield");
#elif defined(__x86_64__) || defined(__i386__)
    __asm__ __volatile__("pause");
#endif
}

uint64_t dopamine_platform_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    (void)now_ns;
    struct timespec ts;
    ts.tv_sec = (time_t)(sleep_target_ns / 1000000000ULL);
    ts.tv_nsec = (long)(sleep_target_ns % 1000000000ULL);
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
}

void dopamine_platform_spin_until_ns(uint64_t deadline_ns) {
    while (dopamine_platform_now_ns() < deadline_ns) {
        linux_cpu_relax();
    }
}

double dopamine_platform_default_overshoot_ns(void) {
    /* With PR_SET_TIMERSLACK=1, clock_nanosleep(TIMER_ABSTIME) wakes within ~50-150us */
    return 180000.0;
}

double dopamine_platform_min_tail_ns(void) {
    return 120000.0;
}

double dopamine_platform_max_tail_ns(void) {
    return 1000000.0;
}

static void linux_crash_handler(int sig) {
    void *frames[32];
    int n = backtrace(frames, 32);
    char msg[64] = "\n=== DOPAMINE CRASH signal ";
    size_t pos = 27;
    int s = sig < 0 ? 0 : sig;
    char digits[12];
    int nd = 0;
    do { digits[nd++] = (char)('0' + (s % 10)); s /= 10; } while (s > 0 && nd < 12);
    while (nd > 0 && pos < sizeof(msg) - 6) msg[pos++] = digits[--nd];
    msg[pos++] = ' '; msg[pos++] = '='; msg[pos++] = '='; msg[pos++] = '='; msg[pos++] = '\n';
    (void)!write(STDERR_FILENO, msg, pos);
    backtrace_symbols_fd(frames, n, STDERR_FILENO);
    _exit(128 + sig);
}

int dopamine_platform_boost_thread(int realtime_hint) {
    (void)realtime_hint;
    static int installed_sig = 0;
    if (!installed_sig) {
        installed_sig = 1;
        signal(SIGSEGV, linux_crash_handler);
        signal(SIGBUS, linux_crash_handler);
        signal(SIGILL, linux_crash_handler);
        signal(SIGABRT, linux_crash_handler);
    }
    prctl(PR_SET_TIMERSLACK, 1UL, 0UL, 0UL, 0UL);
    return 1;
}

void dopamine_platform_set_low_priority(void) {
    setpriority(PRIO_PROCESS, 0, 10);
}

int dopamine_platform_cpu_count(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (int)n : 4;
}

int dopamine_platform_tune_socket_extra(int fd) {
    (void)fd;
    return 0;
}

int dopamine_platform_arch_tag(void) {
#if defined(__aarch64__)
    return 4; /* Linux ARM64 */
#else
    return 5; /* Linux x86_64 */
#endif
}

double dopamine_platform_cpu_percent(void) {
    static int stat_fd = -2;
    static unsigned long long prev_busy = 0;
    static unsigned long long prev_total = 0;
    static int has_prev = 0;

    if (stat_fd == -2) {
        stat_fd = open("/proc/stat", O_RDONLY | O_CLOEXEC);
    }
    if (stat_fd < 0) return -1.0;

    char buf[256];
    ssize_t n = pread(stat_fd, buf, sizeof(buf) - 1, 0);
    if (n <= 0) return -1.0;
    buf[n] = '\0';

    unsigned long long user = 0, nice = 0, sys = 0, idle = 0, iowait = 0, irq = 0, softirq = 0, steal = 0;
    int got = sscanf(buf, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
                     &user, &nice, &sys, &idle, &iowait, &irq, &softirq, &steal);
    if (got < 4) return -1.0;

    unsigned long long busy = user + nice + sys + irq + softirq + steal;
    unsigned long long total = busy + idle + iowait;
    if (!has_prev) {
        prev_busy = busy;
        prev_total = total;
        has_prev = 1;
        return 0.0;
    }
    unsigned long long d_busy = busy >= prev_busy ? (busy - prev_busy) : 0;
    unsigned long long d_total = total >= prev_total ? (total - prev_total) : 0;
    prev_busy = busy;
    prev_total = total;
    if (d_total == 0) return 0.0;
    double pct = (double)d_busy * 100.0 / (double)d_total;
    return pct > 100.0 ? 100.0 : pct;
}

/* Minimal stable NVML ABI (dlopen'd at runtime; no CUDA/NVML build dependency). */
typedef int nvmlReturn_t;
#define NVML_SUCCESS 0
typedef void *nvmlDevice_t;
typedef struct {
    unsigned int gpu;
    unsigned int memory;
} nvmlUtilization_t;
typedef nvmlReturn_t (*nvmlInit_fn)(void);
typedef nvmlReturn_t (*nvmlShutdown_fn)(void);
typedef nvmlReturn_t (*nvmlDeviceGetHandleByPciBusId_fn)(const char *, nvmlDevice_t *);
typedef nvmlReturn_t (*nvmlDeviceGetHandleByIndex_fn)(unsigned int, nvmlDevice_t *);
typedef nvmlReturn_t (*nvmlDeviceGetUtilizationRates_fn)(nvmlDevice_t, nvmlUtilization_t *);

static int read_small_file(const char *path, char *buf, size_t cap) {
    if (!path || !buf || cap < 2) return -1;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t n = read(fd, buf, cap - 1);
    close(fd);
    if (n <= 0) return -1;
    buf[n] = '\0';
    return (int)n;
}

static int read_busy_percent_fd(int fd) {
    char buf[32];
    ssize_t n = pread(fd, buf, sizeof(buf) - 1, 0);
    if (n <= 0) return -1;
    buf[n] = '\0';
    int pct = -1;
    if (sscanf(buf, "%d", &pct) == 1 && pct >= 0 && pct <= 100) return pct;
    return -1;
}

static int probe_busy_path(const char *path) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    int pct = read_busy_percent_fd(fd);
    close(fd);
    return pct >= 0;
}

static int parse_card_index(const char *name) {
    if (!name || strncmp(name, "card", 4) != 0 || !isdigit((unsigned char)name[4])) return -1;
    char *end = NULL;
    long idx = strtol(name + 4, &end, 10);
    if (!end || *end != '\0' || idx < 0 || idx > 1000000) return -1;
    return (int)idx;
}

static int slot_matches_dri_prime(const char *slot, const char *dri_prime) {
    if (!slot || !slot[0] || !dri_prime || strncmp(dri_prime, "pci-", 4) != 0) return 0;
    const char *p = dri_prime + 4;
    size_t i = 0;
    for (; slot[i] != '\0' && p[i] != '\0'; i++) {
        char a = slot[i];
        char b = p[i];
        if (a == ':' || a == '.') {
            if (b != '_') return 0;
        } else if (tolower((unsigned char)a) != tolower((unsigned char)b)) {
            return 0;
        }
    }
    return slot[i] == '\0' && p[i] == '\0';
}

static void copy_uevent_val(const char *line, size_t len, char *out, size_t cap) {
    if (!out || cap == 0) return;
    while (len > 0 && (line[len - 1] == '\r' || line[len - 1] == ' ' || line[len - 1] == '\t')) len--;
    if (len >= cap) len = cap - 1;
    memcpy(out, line, len);
    out[len] = '\0';
}

static void parse_drm_uevent(
    const char *text,
    char *driver, size_t driver_cap,
    char *slot, size_t slot_cap,
    unsigned long *pci_class
) {
    driver[0] = '\0';
    slot[0] = '\0';
    *pci_class = 0;
    const char *p = text;
    while (p && *p) {
        const char *nl = strchr(p, '\n');
        size_t len = nl ? (size_t)(nl - p) : strlen(p);
        if (len > 7 && strncmp(p, "DRIVER=", 7) == 0) {
            copy_uevent_val(p + 7, len - 7, driver, driver_cap);
        } else if (len > 14 && strncmp(p, "PCI_SLOT_NAME=", 14) == 0) {
            copy_uevent_val(p + 14, len - 14, slot, slot_cap);
        } else if (len > 10 && strncmp(p, "PCI_CLASS=", 10) == 0) {
            char tmp[32];
            copy_uevent_val(p + 10, len - 10, tmp, sizeof(tmp));
            char *end = NULL;
            unsigned long v = strtoul(tmp, &end, 16);
            if (end && end != tmp) *pci_class = v;
        }
        if (!nl) break;
        p = nl + 1;
    }
}

static int is_boot_vga(const char *card_path) {
    char path[512];
    char buf[16];
    int n = snprintf(path, sizeof(path), "%s/device/boot_vga", card_path);
    if (n < 0 || (size_t)n >= sizeof(path)) return 0;
    if (read_small_file(path, buf, sizeof(buf)) <= 0) return 0;
    return buf[0] == '1';
}

static int is_runtime_suspended(const char *card_path) {
    char path[512];
    char buf[32];
    int n = snprintf(path, sizeof(path), "%s/device/power/runtime_status", card_path);
    if (n < 0 || (size_t)n >= sizeof(path)) return 0;
    if (read_small_file(path, buf, sizeof(buf)) <= 0) return 0;
    return strncmp(buf, "suspended", 9) == 0;
}

/*
 * Selects which Linux GPU utilization backend to probe:
 *   1 = NVML (out_nvidia_slot populated if found in sysfs, else empty for index 0)
 *   0 = DRM sysfs gpu_busy_percent (out_sysfs_busy_path populated)
 *  -1 = unavailable (e.g. Intel iGPU + suspended NVIDIA dGPU without offload)
 *
 * Non-static solely for native/tests/test_native.c; stripped from DopamineBH by --gc-sections.
 */
int dopamine_linux_select_gpu_source(
    const char *drm_dir,
    const char *nv_offload,
    const char *glx_vendor,
    const char *dri_prime,
    char *out_nvidia_slot, size_t nvidia_slot_cap,
    char *out_sysfs_busy_path, size_t sysfs_busy_path_cap,
    int *out_nvidia_count,
    int *out_strict_nvidia
) {
    if (out_nvidia_slot && nvidia_slot_cap > 0) out_nvidia_slot[0] = '\0';
    if (out_sysfs_busy_path && sysfs_busy_path_cap > 0) out_sysfs_busy_path[0] = '\0';
    if (out_nvidia_count) *out_nvidia_count = 0;
    if (out_strict_nvidia) *out_strict_nvidia = 0;

    int nv_forced = (nv_offload && strcmp(nv_offload, "1") == 0)
                 || (glx_vendor && strcmp(glx_vendor, "nvidia") == 0);
    int dri_prime_set = (dri_prime && dri_prime[0] != '\0');

    DIR *dir = drm_dir ? opendir(drm_dir) : NULL;
    if (!dir) {
        if (nv_forced) {
            if (out_strict_nvidia) *out_strict_nvidia = 1;
            return 1;
        }
        return dri_prime_set ? -1 : 1;
    }

    int nvidia_count = 0;
    int other_gpu_count = 0;
    int best_nv_boot = 0;
    int best_nv_suspended = 0;
    char best_nv_slot[64] = "";

    int boot_busy_idx = -1;
    int first_busy_idx = -1;
    char prime_busy_path[512] = "";
    char boot_busy_path[512] = "";
    char first_busy_path[512] = "";

    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL) {
        int card_idx = parse_card_index(ent->d_name);
        if (card_idx < 0) continue;

        char card_path[512];
        int pn = snprintf(card_path, sizeof(card_path), "%s/%s", drm_dir, ent->d_name);
        if (pn < 0 || (size_t)pn >= sizeof(card_path)) continue;

        char uevent_path[512];
        pn = snprintf(uevent_path, sizeof(uevent_path), "%s/device/uevent", card_path);
        if (pn < 0 || (size_t)pn >= sizeof(uevent_path)) continue;

        char uevent_buf[1024];
        if (read_small_file(uevent_path, uevent_buf, sizeof(uevent_buf)) <= 0) continue;

        char driver[64];
        char slot[64];
        unsigned long pci_class = 0;
        parse_drm_uevent(uevent_buf, driver, sizeof(driver), slot, sizeof(slot), &pci_class);
        if (!slot[0] || !driver[0] || (pci_class >> 16) != 0x03) continue;

        int boot = is_boot_vga(card_path);
        if (strcmp(driver, "nvidia") == 0) {
            int suspended = is_runtime_suspended(card_path);
            nvidia_count++;
            if (!best_nv_slot[0]
                || (boot && !best_nv_boot)
                || (boot == best_nv_boot && strcmp(slot, best_nv_slot) < 0)) {
                best_nv_boot = boot;
                best_nv_suspended = suspended;
                snprintf(best_nv_slot, sizeof(best_nv_slot), "%s", slot);
            }
            continue;
        }

        other_gpu_count++;
        char busy_path[512];
        pn = snprintf(busy_path, sizeof(busy_path), "%s/device/gpu_busy_percent", card_path);
        if (pn < 0 || (size_t)pn >= sizeof(busy_path)) continue;
        if (!probe_busy_path(busy_path)) continue;

        if (dri_prime_set && slot_matches_dri_prime(slot, dri_prime)) {
            snprintf(prime_busy_path, sizeof(prime_busy_path), "%s", busy_path);
        }
        if (boot && (boot_busy_idx < 0 || card_idx < boot_busy_idx)) {
            boot_busy_idx = card_idx;
            snprintf(boot_busy_path, sizeof(boot_busy_path), "%s", busy_path);
        }
        if (first_busy_idx < 0 || card_idx < first_busy_idx) {
            first_busy_idx = card_idx;
            snprintf(first_busy_path, sizeof(first_busy_path), "%s", busy_path);
        }
    }
    closedir(dir);

    if (out_nvidia_count) *out_nvidia_count = nvidia_count;
    if (out_nvidia_slot && nvidia_slot_cap > 0) {
        snprintf(out_nvidia_slot, nvidia_slot_cap, "%s", best_nv_slot);
    }

    const char *chosen_busy = NULL;
    if (nv_forced) {
        if (out_strict_nvidia) *out_strict_nvidia = 1;
        return 1;
    }
    if (dri_prime_set) {
        chosen_busy = prime_busy_path[0] ? prime_busy_path : (first_busy_path[0] ? first_busy_path : NULL);
        if (!chosen_busy) return -1;
        if (out_sysfs_busy_path && sysfs_busy_path_cap > 0) {
            snprintf(out_sysfs_busy_path, sysfs_busy_path_cap, "%s", chosen_busy);
        }
        return 0;
    }
    if (nvidia_count > 0) {
        if (best_nv_boot || (other_gpu_count == 0 && !best_nv_suspended)) {
            if (out_strict_nvidia) *out_strict_nvidia = 1;
            return 1;
        }
        /* Hybrid system without NVIDIA offload: avoid waking/pinning a secondary dGPU out of D3cold. */
        chosen_busy = boot_busy_path[0] ? boot_busy_path : (first_busy_path[0] ? first_busy_path : NULL);
        if (!chosen_busy) return -1;
        if (out_sysfs_busy_path && sysfs_busy_path_cap > 0) {
            snprintf(out_sysfs_busy_path, sysfs_busy_path_cap, "%s", chosen_busy);
        }
        return 0;
    }

    chosen_busy = boot_busy_path[0] ? boot_busy_path : (first_busy_path[0] ? first_busy_path : NULL);
    if (chosen_busy) {
        if (out_sysfs_busy_path && sysfs_busy_path_cap > 0) {
            snprintf(out_sysfs_busy_path, sysfs_busy_path_cap, "%s", chosen_busy);
        }
        return 0;
    }
    /* No PCI display GPUs visible in sysfs (e.g. restricted container): try NVML by index 0. */
    if (other_gpu_count == 0) return 1;
    return -1;
}

static void *nvml_sym(void *lib, const char *primary, const char *fallback) {
    void *s = dlsym(lib, primary);
    if (!s && fallback) s = dlsym(lib, fallback);
    return s;
}

static nvmlDevice_t g_nvml_dev = NULL;
static nvmlDeviceGetUtilizationRates_fn g_nvml_get_util = NULL;

static double nvml_init_and_sample(const char *pci_slot, int nvidia_count) {
    void *lib = dlopen("libnvidia-ml.so.1", RTLD_LAZY | RTLD_LOCAL);
    if (!lib) return -1.0;

    nvmlInit_fn p_init = NULL;
    nvmlShutdown_fn p_shutdown = NULL;
    nvmlDeviceGetHandleByPciBusId_fn p_by_bus = NULL;
    nvmlDeviceGetHandleByIndex_fn p_by_index = NULL;
    nvmlDeviceGetUtilizationRates_fn p_get_util = NULL;

    void *s_init = nvml_sym(lib, "nvmlInit_v2", "nvmlInit");
    void *s_shutdown = nvml_sym(lib, "nvmlShutdown", NULL);
    void *s_by_bus = nvml_sym(lib, "nvmlDeviceGetHandleByPciBusId_v2", "nvmlDeviceGetHandleByPciBusId");
    void *s_by_index = nvml_sym(lib, "nvmlDeviceGetHandleByIndex_v2", "nvmlDeviceGetHandleByIndex");
    void *s_get_util = nvml_sym(lib, "nvmlDeviceGetUtilizationRates", NULL);

    if (s_init) memcpy(&p_init, &s_init, sizeof(p_init));
    if (s_shutdown) memcpy(&p_shutdown, &s_shutdown, sizeof(p_shutdown));
    if (s_by_bus) memcpy(&p_by_bus, &s_by_bus, sizeof(p_by_bus));
    if (s_by_index) memcpy(&p_by_index, &s_by_index, sizeof(p_by_index));
    if (s_get_util) memcpy(&p_get_util, &s_get_util, sizeof(p_get_util));

    if (!p_init || !p_get_util || (!p_by_bus && !p_by_index)) {
        dlclose(lib);
        return -1.0;
    }
    if (p_init() != NVML_SUCCESS) {
        dlclose(lib);
        return -1.0;
    }

    nvmlDevice_t dev = NULL;
    int got_dev = 0;
    if (pci_slot && pci_slot[0] && p_by_bus && p_by_bus(pci_slot, &dev) == NVML_SUCCESS) {
        got_dev = 1;
    } else if (p_by_index && (!pci_slot || !pci_slot[0] || nvidia_count <= 1) && p_by_index(0, &dev) == NVML_SUCCESS) {
        got_dev = 1;
    }
    if (!got_dev) {
        if (p_shutdown) (void)p_shutdown();
        return -1.0;
    }

    nvmlUtilization_t util;
    memset(&util, 0, sizeof(util));
    if (p_get_util(dev, &util) != NVML_SUCCESS || util.gpu > 100) {
        if (p_shutdown) (void)p_shutdown();
        return -1.0;
    }

    g_nvml_dev = dev;
    g_nvml_get_util = p_get_util;
    return (double)util.gpu;
}

double dopamine_platform_gpu_percent(void) {
    /* 0 = unprobed, -1 = unavailable, 1 = DRM sysfs fd, 2 = NVML */
    static int gpu_mode = 0;
    static int gpu_fd = -1;

    if (gpu_mode == 0) {
        gpu_mode = -1;
        char nv_slot[64];
        char busy_path[512];
        int nv_count = 0;
        int strict_nv = 0;
        int sel = dopamine_linux_select_gpu_source(
            "/sys/class/drm",
            getenv("__NV_PRIME_RENDER_OFFLOAD"),
            getenv("__GLX_VENDOR_LIBRARY_NAME"),
            getenv("DRI_PRIME"),
            nv_slot, sizeof(nv_slot),
            busy_path, sizeof(busy_path),
            &nv_count,
            &strict_nv
        );
        if (sel == 1) {
            double pct = nvml_init_and_sample(nv_slot, nv_count);
            if (pct >= 0.0) {
                gpu_mode = 2;
                return pct;
            }
            if (strict_nv || !busy_path[0]) return -1.0;
            sel = 0;
        }
        if (sel == 0 && busy_path[0]) {
            int fd = open(busy_path, O_RDONLY | O_CLOEXEC);
            if (fd >= 0) {
                int pct = read_busy_percent_fd(fd);
                if (pct >= 0) {
                    gpu_fd = fd;
                    gpu_mode = 1;
                    return (double)pct;
                }
                close(fd);
            }
        }
        return -1.0;
    }
    if (gpu_mode == 2) {
        nvmlUtilization_t util;
        memset(&util, 0, sizeof(util));
        if (g_nvml_get_util && g_nvml_dev && g_nvml_get_util(g_nvml_dev, &util) == NVML_SUCCESS && util.gpu <= 100) {
            return (double)util.gpu;
        }
        return -1.0;
    }
    if (gpu_mode == 1 && gpu_fd >= 0) {
        int pct = read_busy_percent_fd(gpu_fd);
        return pct >= 0 ? (double)pct : -1.0;
    }
    return -1.0;
}

double dopamine_platform_memory_mb(void) {
    static int statm_fd = -2;
    static long page_size = 0;
    if (statm_fd == -2) {
        statm_fd = open("/proc/self/statm", O_RDONLY | O_CLOEXEC);
        page_size = sysconf(_SC_PAGESIZE);
        if (page_size <= 0) page_size = 4096;
    }
    if (statm_fd < 0) return -1.0;
    char buf[128];
    ssize_t n = pread(statm_fd, buf, sizeof(buf) - 1, 0);
    if (n <= 0) return -1.0;
    buf[n] = '\0';
    unsigned long size_pages = 0, rss_pages = 0;
    if (sscanf(buf, "%lu %lu", &size_pages, &rss_pages) < 2) return -1.0;
    return ((double)rss_pages * (double)page_size) / (1024.0 * 1024.0);
}
