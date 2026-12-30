/*
 * DopamineBH Linux ANE and Headless Winelib Wine64 Audio Helper Backend
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include "../common/dopamine_ane.h"
#include "../common/dopamine_ipc.h"

static pid_t g_audio_pid = -1;
static int g_audio_fd = -1;
static int g_audio_ipc_count = 0;
static int g_audio_atexit_registered = 0;
static char g_audio_helper_path[1024] = {0};

void *dopamine_platform_dlopen(const char *path, int global_symbols) {
    return dlopen(path, RTLD_NOW | (global_symbols ? RTLD_GLOBAL : RTLD_LOCAL));
}

void *dopamine_platform_dlsym(void *mod, const char *symbol) {
    return dlsym(mod, symbol);
}

const char *dopamine_platform_dlerror(void) {
    const char *e = dlerror();
    return e ? e : "dlopen failed";
}

int dopamine_platform_ane_post_init(void *mod, const char *path) {
    (void)mod;
    (void)path;
    return 1;
}

/* ---- Loopback TCP IPC to Headless Winelib Wine64 Wwise Audio Helper ---- */

static void audio_close_handle(void) {
    if (g_audio_fd >= 0) {
        close(g_audio_fd);
        g_audio_fd = -1;
    }
}

static int sock_write_all(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t sent = 0;
    while (sent < n) {
        ssize_t w = send(fd, p + sent, n - sent, MSG_NOSIGNAL);
        if (w <= 0) {
            if (w < 0 && errno == EINTR) continue;
            return 0;
        }
        sent += (size_t)w;
    }
    return 1;
}

static int sock_read_all_timeout(int fd, void *buf, size_t n, int timeout_ms) {
    uint8_t *p = (uint8_t *)buf;
    size_t got = 0;
    while (got < n) {
        if (timeout_ms > 0) {
            struct pollfd pfd = { fd, POLLIN, 0 };
            int pr = poll(&pfd, 1, timeout_ms);
            if (pr < 0) {
                if (errno == EINTR) continue;
                return 0;
            }
            if (pr == 0) return 0;
        }
        ssize_t r = read(fd, p + got, n - got);
        if (r <= 0) {
            if (r < 0 && errno == EINTR) continue;
            return 0;
        }
        got += (size_t)r;
    }
    return 1;
}

static int audio_send_timeout(uint8_t op, uint8_t sync, const char *name, const void *payload, uint32_t payload_len,
                              int timeout_ms, int32_t *out_status, double *out_res) {
    if (g_audio_fd < 0) return 0;
    uint16_t name_len = name ? (uint16_t)strlen(name) : 0;
    size_t total = (size_t)DOPAMINE_AUDIO_HDR_BYTES + (size_t)name_len + (size_t)payload_len;
    if (total <= 1024) {
        /* Coalesce header + name + payload into a single stack buffer / single send() syscall. */
        uint8_t pkt[1024];
        pkt[0] = op;
        pkt[1] = sync;
        memcpy(pkt + 2, &name_len, 2);
        memcpy(pkt + 4, &payload_len, 4);
        if (name_len) memcpy(pkt + DOPAMINE_AUDIO_HDR_BYTES, name, name_len);
        if (payload_len) memcpy(pkt + DOPAMINE_AUDIO_HDR_BYTES + name_len, payload, payload_len);
        if (!sock_write_all(g_audio_fd, pkt, total)) return 0;
    } else {
        uint8_t hdr[DOPAMINE_AUDIO_HDR_BYTES];
        hdr[0] = op;
        hdr[1] = sync;
        memcpy(hdr + 2, &name_len, 2);
        memcpy(hdr + 4, &payload_len, 4);
        if (!sock_write_all(g_audio_fd, hdr, sizeof(hdr))) return 0;
        if (name_len && !sock_write_all(g_audio_fd, name, name_len)) return 0;
        if (payload_len && !sock_write_all(g_audio_fd, payload, payload_len)) return 0;
    }
    if (sync) {
        uint8_t rep[DOPAMINE_AUDIO_REP_BYTES];
        if (!sock_read_all_timeout(g_audio_fd, rep, sizeof(rep), timeout_ms)) return 0;
        if (out_status) memcpy(out_status, rep, 4);
        if (out_res) memcpy(out_res, rep + 4, 8);
    }
    return 1;
}

void dopamine_platform_audio_helper_shutdown(void) {
    if (g_audio_fd >= 0) {
        int32_t st = 0;
        double r = 0.0;
        audio_send_timeout(DOPAMINE_AUDIO_OP_DISPOSE, 1, "", NULL, 0, 2000, &st, &r);
        audio_close_handle();
    }
    if (g_audio_pid > 0) {
        int waited = 0;
        for (int i = 0; i < 100; i++) {
            if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) { waited = 1; break; }
            usleep(20000);
        }
        if (!waited) {
            kill(g_audio_pid, SIGTERM);
            for (int i = 0; i < 25; i++) {
                if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) { waited = 1; break; }
                usleep(20000);
            }
        }
        if (!waited) {
            kill(g_audio_pid, SIGKILL);
            waitpid(g_audio_pid, NULL, 0);
        }
        g_audio_pid = -1;
    }
    /* Shut down DopamineBH's private wineserver so it does not linger after exit. */
    if (g_audio_helper_path[0] && !getenv("DOPAMINE_WINEPREFIX")) {
        pid_t spid = fork();
        if (spid == 0) {
            int devnull = open("/dev/null", O_RDWR);
            if (devnull >= 0) {
                dup2(devnull, STDIN_FILENO);
                dup2(devnull, STDOUT_FILENO);
                dup2(devnull, STDERR_FILENO);
                if (devnull > STDERR_FILENO) close(devnull);
            }
            execl(g_audio_helper_path, g_audio_helper_path, "--shutdown-server", (char *)NULL);
            _exit(127);
        } else if (spid > 0) {
            for (int i = 0; i < 40; i++) {
                if (waitpid(spid, NULL, WNOHANG) == spid) break;
                usleep(25000);
            }
        }
    }
    g_audio_ipc_count = 0;
}

static void linux_audio_atexit(void) {
    dopamine_platform_audio_helper_shutdown();
}

int dopamine_platform_audio_helper_start(const char *ext_path, const char *initializer, const char *finalizer) {
    char helper_path[1024] = {0};
    const char *env_helper = getenv("DOPAMINE_AUDIO_HELPER");
    if (env_helper && env_helper[0]) {
        snprintf(helper_path, sizeof(helper_path), "%s", env_helper);
    } else {
        ssize_t n = readlink("/proc/self/exe", helper_path, sizeof(helper_path) - 1);
        if (n > 0) {
            helper_path[n] = '\0';
            char *slash = strrchr(helper_path, '/');
            if (slash) snprintf(slash + 1, sizeof(helper_path) - (size_t)(slash + 1 - helper_path), "dopamine-audio-helper");
        }
    }
    if (helper_path[0] == 0 || access(helper_path, X_OK) != 0) return -10;
    snprintf(g_audio_helper_path, sizeof(g_audio_helper_path), "%s", helper_path);

    int lfd = socket(AF_INET, SOCK_STREAM, 0);
    if (lfd < 0) return -11;
    int one = 1;
    setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;
    if (bind(lfd, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(lfd, 1) != 0) {
        close(lfd);
        return -11;
    }
    socklen_t alen = sizeof(addr);
    if (getsockname(lfd, (struct sockaddr *)&addr, &alen) != 0) {
        close(lfd);
        return -11;
    }
    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%d", (int)ntohs(addr.sin_port));

    pid_t parent_pid = getpid();
    pid_t pid = fork();
    if (pid < 0) {
        close(lfd);
        return -12;
    }
    if (pid == 0) {
        prctl(PR_SET_PDEATHSIG, SIGTERM);
        if (getppid() != parent_pid) _exit(0);
        close(lfd);
        int devnull = open("/dev/null", O_RDWR);
        if (devnull >= 0) {
            dup2(devnull, STDIN_FILENO);
            dup2(devnull, STDOUT_FILENO);
            if (devnull > STDERR_FILENO) close(devnull);
        }
        execl(helper_path, helper_path, "--tcp", port_str, (char *)NULL);
        _exit(127);
    }

    int conn_fd = -1;
    for (int elapsed_ms = 0; elapsed_ms < 25000; elapsed_ms += 100) {
        struct pollfd pfd = { lfd, POLLIN, 0 };
        int pr = poll(&pfd, 1, 100);
        if (pr > 0 && (pfd.revents & POLLIN)) {
            conn_fd = accept(lfd, NULL, NULL);
            break;
        }
        int wst = 0;
        if (waitpid(pid, &wst, WNOHANG) == pid) {
            pid = -1;
            break;
        }
    }
    close(lfd);
    if (conn_fd < 0) {
        if (pid > 0) {
            kill(pid, SIGTERM);
            waitpid(pid, NULL, 0);
        }
        return -13;
    }
    setsockopt(conn_fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    fcntl(conn_fd, F_SETFD, FD_CLOEXEC);
    g_audio_pid = pid;
    g_audio_fd = conn_fd;

    if (!g_audio_atexit_registered) {
        atexit(linux_audio_atexit);
        g_audio_atexit_registered = 1;
    }

    size_t l1 = strlen(initializer) + 1;
    size_t l2 = strlen(finalizer) + 1;
    char *pay = (char *)malloc(l1 + l2);
    if (!pay) {
        dopamine_platform_audio_helper_shutdown();
        return -13;
    }
    memcpy(pay, initializer, l1);
    memcpy(pay + l1, finalizer, l2);
    int32_t st = -1;
    double cnt = 0.0;
    int ok = audio_send_timeout(DOPAMINE_AUDIO_OP_LOAD, 1, ext_path, pay, (uint32_t)(l1 + l2), 15000, &st, &cnt);
    free(pay);
    if (!ok || st != 0) {
        dopamine_platform_audio_helper_shutdown();
        return st ? st : -13;
    }
    g_audio_ipc_count = (int)cnt;
    return 0;
}

int dopamine_platform_audio_helper_active(void) {
    return g_audio_fd >= 0 ? 1 : 0;
}

int dopamine_platform_audio_helper_function_count(void) {
    return g_audio_ipc_count;
}

int dopamine_platform_audio_helper_call(const char *fn_name, uint8_t sync, const void *args, uint32_t args_len,
                                        int32_t *out_status, double *out_res) {
    if (!audio_send_timeout(DOPAMINE_AUDIO_OP_CALL, sync, fn_name, args, args_len, 15000, out_status, out_res)) {
        audio_close_handle();
        return 0;
    }
    return 1;
}

/* ---- Linux Desktop / Process Queries ---- */

int dopamine_platform_shell_open(const char *path) {
    pid_t pid = fork();
    if (pid == 0) {
        pid_t gpid = fork();
        if (gpid == 0) {
            execlp("xdg-open", "xdg-open", path, (char *)NULL);
            _exit(127);
        }
        _exit(0);
    }
    if (pid > 0) {
        waitpid(pid, NULL, 0);
        return 33;
    }
    return 0;
}

double dopamine_platform_thread_user_ms(void) {
    struct rusage ru;
    if (getrusage(RUSAGE_SELF, &ru) == 0)
        return (double)ru.ru_utime.tv_sec * 1000.0 + (double)ru.ru_utime.tv_usec * 0.001;
    return 0.0;
}

double dopamine_platform_thread_kernel_ms(void) {
    struct rusage ru;
    if (getrusage(RUSAGE_SELF, &ru) == 0)
        return (double)ru.ru_stime.tv_sec * 1000.0 + (double)ru.ru_stime.tv_usec * 0.001;
    return 0.0;
}

int dopamine_platform_page_faults(void) {
    struct rusage ru;
    return getrusage(RUSAGE_SELF, &ru) == 0 ? (int)(ru.ru_minflt + ru.ru_majflt) : 0;
}

const char *dopamine_platform_gpu_adapter_name(void) {
    return "Native Linux GPU (OpenGL)";
}

int dopamine_platform_gpu_trim(void *driver) { (void)driver; return 0; }
int dopamine_platform_gpu_flush(void *driver) { (void)driver; return 0; }

int dopamine_platform_screen_width(void) { return 1920; }
int dopamine_platform_screen_height(void) { return 1080; }

int dopamine_platform_documents_dir(char *buf, size_t buf_sz) {
    const char *home = getenv("HOME");
    if (!home || !buf || buf_sz == 0) return 0;
    return snprintf(buf, buf_sz, "%s/Documents", home);
}
