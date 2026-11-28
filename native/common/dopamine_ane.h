#ifndef DOPAMINE_ANE_H
#define DOPAMINE_ANE_H

#include <stdint.h>
#include <stddef.h>

/*
 * Platform hooks for native/common/dopamine_ane.c, implemented exclusively by
 * native/{macos,linux,windows}/ane_<os>.c so changes in one OS cannot break another.
 */

void *dopamine_platform_dlopen(const char *path, int global_symbols);
void *dopamine_platform_dlsym(void *mod, const char *symbol);
const char *dopamine_platform_dlerror(void);

/* Returns 1 if loaded ANE context is safe to keep, 0 to roll back and fall back to stub. */
int dopamine_platform_ane_post_init(void *mod, const char *path);

/* Out-of-process Wwise audio helper lifecycle & RPC (returns 0 on load success, <0 on error). */
int dopamine_platform_audio_helper_start(const char *ext_path, const char *initializer, const char *finalizer);
int dopamine_platform_audio_helper_active(void);
int dopamine_platform_audio_helper_function_count(void);
int dopamine_platform_audio_helper_call(const char *fn_name, uint8_t sync, const void *args, uint32_t args_len,
                                        int32_t *out_status, double *out_res);
void dopamine_platform_audio_helper_shutdown(void);

/* OS-specific desktop/process queries */
int dopamine_platform_shell_open(const char *path);
double dopamine_platform_thread_user_ms(void);
double dopamine_platform_thread_kernel_ms(void);
int dopamine_platform_page_faults(void);
const char *dopamine_platform_gpu_adapter_name(void);
int dopamine_platform_gpu_trim(void *driver);
int dopamine_platform_gpu_flush(void *driver);
int dopamine_platform_screen_width(void);
int dopamine_platform_screen_height(void);
int dopamine_platform_documents_dir(char *buf, size_t buf_sz);

#endif
