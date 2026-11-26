//! Cross-platform HashLink 1.15 runtime patcher & parallel native AOT library builder.

use crate::platforms;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;

fn copy_dir_recursive(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| format!("mkdir {}: {e}", dst.display()))?;
    for entry in fs::read_dir(src).map_err(|e| format!("readdir {}: {e}", src.display()))? {
        let entry = entry.map_err(|e| e.to_string())?;
        let ty = entry.file_type().map_err(|e| e.to_string())?;
        let s = entry.path();
        let d = dst.join(entry.file_name());
        if ty.is_dir() {
            copy_dir_recursive(&s, &d)?;
        } else {
            fs::copy(&s, &d).map_err(|e| format!("copy {} -> {}: {e}", s.display(), d.display()))?;
        }
    }
    Ok(())
}

fn replace_once(path: &Path, old: &str, new: &str, label: &str) -> Result<(), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    let norm = text.replace("\r\n", "\n");
    let old_n = old.replace("\r\n", "\n");
    let count = norm.matches(&old_n).count();
    if count != 1 {
        return Err(format!(
            "hashlink patch '{label}' failed in {}: expected 1 match, got {count}",
            path.display()
        ));
    }
    let updated = norm.replacen(&old_n, new, 1);
    fs::write(path, updated).map_err(|e| format!("write {}: {e}", path.display()))?;
    Ok(())
}

pub fn patch_hashlink_tree(src_orig: &Path, staged: &Path) -> Result<PathBuf, String> {
    if staged.exists() {
        fs::remove_dir_all(staged).map_err(|e| e.to_string())?;
    }
    copy_dir_recursive(src_orig, staged)?;

    let gc_c = staged.join("src/gc.c");
    let alloc_c = staged.join("src/allocator.c");
    let sys_c = staged.join("src/std/sys.c");
    let file_c = staged.join("src/std/file.c");
    let rand_c = staged.join("src/std/random.c");
    let fmt_c = staged.join("libs/fmt/fmt.c");

    // 1. Cross-platform GC mark telemetry headers + monotonic timer
    replace_once(
        &gc_c,
        "#include \"hl.h\"",
        "#include \"hl.h\"\n\
#if defined(__APPLE__)\n\
#include <mach/mach_time.h>\n\
#include <pthread.h>\n\
#include <unistd.h>\n\
#elif !defined(HL_WIN)\n\
#include <time.h>\n\
#include <unistd.h>\n\
#endif\n\
static double dopamine_gc_now_sec(void) {\n\
#if defined(HL_WIN)\n\
    LARGE_INTEGER q, f; QueryPerformanceCounter(&q); QueryPerformanceFrequency(&f);\n\
    return (double)q.QuadPart / (double)f.QuadPart;\n\
#elif defined(__APPLE__)\n\
    static mach_timebase_info_data_t tb = {0,0};\n\
    if( tb.denom == 0 ) mach_timebase_info(&tb);\n\
    return (double)mach_absolute_time() * (double)tb.numer / (double)tb.denom * 1e-9;\n\
#else\n\
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);\n\
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;\n\
#endif\n\
}",
        "gc_headers",
    )?;

    // 2. Raise GC_MAX_MARK_THREADS to 8, default 4, auto-scale
    replace_once(&gc_c, "#\tdefine GC_MAX_MARK_THREADS 4", "#\tdefine GC_MAX_MARK_THREADS 8", "gc_max_threads")?;
    replace_once(&gc_c, "static int gc_mark_threads = GC_MAX_MARK_THREADS;", "static int gc_mark_threads = 4;", "gc_def_threads")?;
    replace_once(
        &gc_c,
        "\t\tif( gc_mark_threads > GC_MAX_MARK_THREADS ) gc_mark_threads = GC_MAX_MARK_THREADS;\n\t}\n",
        "\t\tif( gc_mark_threads > GC_MAX_MARK_THREADS ) gc_mark_threads = GC_MAX_MARK_THREADS;\n\t}\n\
\telse {\n\
#if defined(HL_WIN)\n\
\t\tSYSTEM_INFO si; GetSystemInfo(&si); int cpus = (int)si.dwNumberOfProcessors;\n\
#else\n\
\t\tlong cpus_l = sysconf(_SC_NPROCESSORS_ONLN); int cpus = cpus_l > 0 ? (int)cpus_l : 4;\n\
#endif\n\
\t\tint half = cpus / 2;\n\
\t\tif( half > gc_mark_threads ) gc_mark_threads = half > GC_MAX_MARK_THREADS ? GC_MAX_MARK_THREADS : half;\n\
\t}\n",
        "gc_auto_threads",
    )?;

    // 3. Pin GC mark worker threads to Apple Silicon P-cores / high priority
    replace_once(
        &gc_c,
        "\tgc_mthread *inf = &mark_threads[index];\n\twhile( true ) {",
        "\tgc_mthread *inf = &mark_threads[index];\n\
#if defined(__APPLE__)\n\
\tpthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);\n\
#elif defined(HL_WIN)\n\
\t{ char *prio = getenv(\"HL_GC_THREAD_PRIORITY\"); int p = prio ? atoi(prio) : 0; if( p != 0 ) SetThreadPriority(GetCurrentThread(), p); }\n\
#endif\n\
\twhile( true ) {",
        "gc_thread_qos",
    )?;

    // 4. GC heap floor (default 96 MiB)
    replace_once(
        &gc_c,
        "\tif( (m > gc_stats.pages_total_memory * gc_mark_threshold || b > gc_stats.pages_blocks * gc_mark_threshold || (gc_flags & GC_FORCE_MAJOR)) && gc_is_active )",
        "\tstatic int64 min_base = -1;\n\
\tif( min_base < 0 ) {\n\
\t\tchar *base = getenv(\"HL_GC_MIN_BASE\");\n\
\t\tmin_base = base ? (int64)strtoll(base, NULL, 10) : ((int64)96 << 20);\n\
\t\tif( min_base < 0 ) min_base = 0;\n\
\t}\n\
\tint64 mem_base = gc_stats.pages_total_memory < min_base ? min_base : gc_stats.pages_total_memory;\n\
\tint64 block_base = gc_stats.pages_blocks;\n\
\tif( gc_stats.pages_total_memory > 0 && mem_base > gc_stats.pages_total_memory )\n\
\t\tblock_base = (int64)((double)block_base * mem_base / gc_stats.pages_total_memory);\n\
\tif( (m > mem_base * gc_mark_threshold || b > block_base * gc_mark_threshold || (gc_flags & GC_FORCE_MAJOR)) && gc_is_active )",
        "gc_min_base",
    )?;

    // 5. GC mark timing stats
    replace_once(&gc_c, "} gc_stats = {0};", "} gc_stats = {0};\nstatic double gc_mark_seconds = 0.0;", "gc_mark_decl")?;
    replace_once(
        &gc_c,
        "\tgc_stop_world(true);\n\tgc_mark();\n\tgc_stop_world(false);\n\tdt = TIMESTAMP() - time;",
        "\tdouble mark_t0 = dopamine_gc_now_sec();\n\
\tgc_stop_world(true);\n\tgc_mark();\n\tgc_stop_world(false);\n\tdt = TIMESTAMP() - time;\n\
\tgc_mark_seconds += dopamine_gc_now_sec() - mark_t0;",
        "gc_mark_time",
    )?;
    replace_once(
        &gc_c,
        "HL_API void hl_gc_enable( bool b ) {",
        "HL_API void hl_gc_mark_stats( double *count, double *seconds ) {\n\
\t*count = (double)gc_stats.mark_count;\n\
\t*seconds = gc_mark_seconds;\n\
}\n\nHL_API void hl_gc_enable( bool b ) {",
        "gc_mark_api",
    )?;
    replace_once(
        &gc_c,
        "DEFINE_PRIM(_VOID, gc_stats, _REF(_F64) _REF(_F64) _REF(_F64));",
        "DEFINE_PRIM(_VOID, gc_stats, _REF(_F64) _REF(_F64) _REF(_F64));\n\
DEFINE_PRIM(_VOID, gc_mark_stats, _REF(_F64) _REF(_F64));",
        "gc_mark_prim",
    )?;

    // 6. Allocator page cap (default 64 KiB) + first-open fill
    replace_once(
        &alloc_c,
        "\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE ) {",
        "\t\tstatic int page_cap = -1;\n\
\t\tif( page_cap < 0 ) {\n\
\t\t\tchar *cap = getenv(\"HL_GC_PAGE_CAP\");\n\
\t\t\tpage_cap = cap ? atoi(cap) : 65536;\n\
\t\t\tif( page_cap < 0 ) page_cap = 0;\n\
\t\t}\n\
\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE && (page_cap == 0 || (size<<1) <= page_cap) ) {",
        "alloc_page_cap",
    )?;
    replace_once(
        &alloc_c,
        "\tfl_cursor nblocks = (fl_cursor)(size >> GC_SBITS[part]);\n\
\tint bid = -1;\n\
\twhile( ph ) {\n\
\t\tp = &ph->alloc;\n\
\t\tif( p->need_flush )\n\
\t\t\tflush_free_list(ph);\n\
\t\tgc_freelist *fl = &p->free;\n\
\t\tint k;",
        "\tfl_cursor nblocks = (fl_cursor)(size >> GC_SBITS[part]);\n\
\tint bid = -1;\n\
\tstatic int fill = -1;\n\
\tif( fill < 0 ) { char *f = getenv(\"HL_GC_FILL\"); fill = f && atoi(f) > 0 ? 1 : 0; }\n\
\tgc_pheader *first_open = NULL;\n\
\twhile( ph ) {\n\
\t\tp = &ph->alloc;\n\
\t\tif( p->need_flush )\n\
\t\t\tflush_free_list(ph);\n\
\t\tgc_freelist *fl = &p->free;\n\
\t\tif( fill && !first_open && fl->current < fl->count ) first_open = ph;\n\
\t\tint k;",
        "alloc_fill_decl",
    )?;
    replace_once(
        &alloc_c,
        "\tp->sizes[bid] = (unsigned char)nblocks;\n\tgc_free_pages[pid] = ph;\n\treturn ptr;",
        "\tp->sizes[bid] = (unsigned char)nblocks;\n\
\tgc_free_pages[pid] = (first_open && first_open != ph) ? first_open : ph;\n\treturn ptr;",
        "alloc_fill_set",
    )?;
    replace_once(
        &alloc_c,
        "\t\tph = gc_allocator_new_page(pid, GC_SIZES[part], psize, kind, true);",
        "\t\tfirst_open = NULL;\n\t\tph = gc_allocator_new_page(pid, GC_SIZES[part], psize, kind, true);",
        "alloc_fill_new",
    )?;

    // 7. Non-blocking stat()/fopen() wrt GC stop-the-world + optional RNG seed
    replace_once(
        &sys_c,
        "\tpstat st;\n\treturn stat((pchar*)path,&st) == 0;",
        "\tpstat st;\n\thl_blocking(true);\n\tbool found = stat((pchar*)path,&st) == 0;\n\thl_blocking(false);\n\treturn found;",
        "sys_exists_blocking",
    )?;
    replace_once(
        &file_c,
        "\tFILE *f = fopen((uchar*)name,USTR(\"rb\"));\n#\telse\n\tFILE *f = fopen((char*)name,\"rb\");\n#\tendif\n\tif( f == NULL )\n\t\treturn NULL;\n\thl_blocking(true);",
        "\thl_blocking(true);\n\tFILE *f = fopen((uchar*)name,USTR(\"rb\"));\n#\telse\n\thl_blocking(true);\n\tFILE *f = fopen((char*)name,\"rb\");\n#\tendif\n\tif( f == NULL ) { hl_blocking(false); return NULL; }",
        "file_contents_blocking",
    )?;
    replace_once(
        &rand_c,
        "\thl_rnd_set_seed(r,time ^ (pid | (pid << 16)));",
        "\t{ char *seed = getenv(\"HL_RANDOM_SEED\"); if( seed && *seed ) { time = (unsigned int)atoi(seed); pid = 0; } }\n\
\thl_rnd_set_seed(r,time ^ (pid | (pid << 16)));",
        "random_seed",
    )?;

    // 8. Optional Vorbis-free fmt.c guard
    replace_once(
        &fmt_c,
        "#include <vorbis/vorbisfile.h>",
        "#ifndef DOPAMINE_NO_VORBIS\n#include <vorbis/vorbisfile.h>\n#endif",
        "fmt_vorbis_inc",
    )?;
    replace_once(
        &fmt_c,
        "typedef struct _fmt_ogg fmt_ogg;",
        "#ifndef DOPAMINE_NO_VORBIS\ntypedef struct _fmt_ogg fmt_ogg;",
        "fmt_vorbis_start",
    )?;
    replace_once(
        &fmt_c,
        "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);",
        "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);\n\
#else\n\
typedef struct _fmt_ogg { void (*finalize)(struct _fmt_ogg *); } fmt_ogg;\n\
HL_PRIM fmt_ogg *HL_NAME(ogg_open)(char *b, int s) { (void)b; (void)s; return NULL; }\n\
HL_PRIM void HL_NAME(ogg_info)(fmt_ogg *o, int *br, int *fr, int *sa, int *ch) { (void)o; *br=0;*fr=0;*sa=0;*ch=0; }\n\
HL_PRIM int HL_NAME(ogg_tell)(fmt_ogg *o) { (void)o; return 0; }\n\
HL_PRIM bool HL_NAME(ogg_seek)(fmt_ogg *o, int s) { (void)o; (void)s; return false; }\n\
HL_PRIM int HL_NAME(ogg_read)(fmt_ogg *o, char *out, int s, int f) { (void)o;(void)out;(void)s;(void)f; return 0; }\n\
#define _OGG _ABSTRACT(fmt_ogg)\n\
DEFINE_PRIM(_OGG, ogg_open, _BYTES _I32);\n\
DEFINE_PRIM(_VOID, ogg_info, _OGG _REF(_I32) _REF(_I32) _REF(_I32) _REF(_I32));\n\
DEFINE_PRIM(_I32, ogg_tell, _OGG);\n\
DEFINE_PRIM(_BOOL, ogg_seek, _OGG _I32);\n\
DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);\n\
#endif",
        "fmt_vorbis_end",
    )?;

    Ok(staged.to_path_buf())
}

pub struct HashLinkArtifacts {
    pub src: PathBuf,
    pub libhl: PathBuf,
    pub libs: PathBuf,
}

pub fn build_native_hl_static(src_orig: &Path, out_dir: &Path) -> Result<HashLinkArtifacts, String> {
    fs::create_dir_all(out_dir).map_err(|e| e.to_string())?;
    let staged = out_dir.join("hl-src-patched");
    let obj_dir = out_dir.join("obj");
    let libhl_a = out_dir.join("libhl.a");
    let libs_a = out_dir.join("libhl_libs.a");

    if libhl_a.exists() && libs_a.exists() && staged.join("src/hl.h").exists() {
        return Ok(HashLinkArtifacts { src: staged, libhl: libhl_a, libs: libs_a });
    }

    patch_hashlink_tree(src_orig, &staged)?;
    fs::create_dir_all(&obj_dir).map_err(|e| e.to_string())?;

    let plat = platforms::current();
    let arch = plat.arch_tag();
    let cc = plat.c_compiler();
    let cxx = plat.cxx_compiler();
    let base_flags = plat.hashlink_base_flags(&staged, &arch);

    let pcre_names = [
        "pcre2_auto_possess.c", "pcre2_chartables.c", "pcre2_compile.c", "pcre2_config.c",
        "pcre2_context.c", "pcre2_convert.c", "pcre2_dfa_match.c", "pcre2_error.c",
        "pcre2_extuni.c", "pcre2_find_bracket.c", "pcre2_jit_compile.c", "pcre2_maketables.c",
        "pcre2_match_data.c", "pcre2_match.c", "pcre2_newline.c", "pcre2_ord2utf.c",
        "pcre2_pattern_info.c", "pcre2_script_run.c", "pcre2_serialize.c", "pcre2_string_utils.c",
        "pcre2_study.c", "pcre2_substitute.c", "pcre2_substring.c", "pcre2_tables.c",
        "pcre2_ucd.c", "pcre2_valid_utf.c", "pcre2_xclass.c",
    ];
    let std_names = [
        "src/gc.c", "src/std/array.c", "src/std/buffer.c", "src/std/bytes.c", "src/std/cast.c",
        "src/std/date.c", "src/std/debug.c", "src/std/error.c", "src/std/file.c", "src/std/fun.c",
        "src/std/maps.c", "src/std/math.c", "src/std/obj.c", "src/std/process.c", "src/std/random.c",
        "src/std/regexp.c", "src/std/socket.c", "src/std/string.c", "src/std/sys.c",
        "src/std/thread.c", "src/std/track.c", "src/std/types.c", "src/std/ucs2.c",
    ];
    let heaps_cpp_names = [
        "libs/heaps/meshoptimizer.cpp", "libs/heaps/vhacd.cpp",
        "include/meshoptimizer/allocator.cpp", "include/meshoptimizer/overdrawoptimizer.cpp",
        "include/meshoptimizer/vcacheoptimizer.cpp", "include/meshoptimizer/clusterizer.cpp",
        "include/meshoptimizer/quantization.cpp", "include/meshoptimizer/vertexcodec.cpp",
        "include/meshoptimizer/indexcodec.cpp", "include/meshoptimizer/simplifier.cpp",
        "include/meshoptimizer/vertexfilter.cpp", "include/meshoptimizer/indexgenerator.cpp",
        "include/meshoptimizer/spatialorder.cpp", "include/meshoptimizer/vfetchanalyzer.cpp",
        "include/meshoptimizer/stripifier.cpp", "include/meshoptimizer/vfetchoptimizer.cpp",
        "include/meshoptimizer/overdrawanalyzer.cpp", "include/meshoptimizer/vcacheanalyzer.cpp",
    ];

    struct Job {
        is_libhl: bool,
        obj: PathBuf,
        compiler: String,
        args: Vec<String>,
    }

    let mut jobs = Vec::new();
    let mut add_job = |is_libhl: bool, src: PathBuf, extra: &[String], compiler: &str, is_cpp: bool| {
        let rel = src.strip_prefix(&staged).unwrap_or(&src).to_string_lossy().replace(['/', '\\'], "_");
        let obj = obj_dir.join(format!("{rel}.o"));
        let mut args = vec!["-c".into(), src.to_string_lossy().into_owned(), "-o".into(), obj.to_string_lossy().into_owned()];
        for f in &base_flags {
            if !(is_cpp && f == "-std=c11") {
                args.push(f.clone());
            }
        }
        if is_cpp {
            args.push("-std=c++17".into());
        }
        args.extend(extra.iter().cloned());
        jobs.push(Job { is_libhl, obj, compiler: compiler.to_string(), args });
    };

    let pcre_extra = vec![
        format!("-I{}", staged.join("include/pcre").display()),
        "-DHAVE_CONFIG_H".into(), "-DPCRE2_CODE_UNIT_WIDTH=16".into(), "-w".into(),
    ];
    for name in pcre_names {
        add_job(true, staged.join("include/pcre").join(name), &pcre_extra, &cc, false);
    }
    let std_extra = vec!["-DPCRE2_CODE_UNIT_WIDTH=16".into(), "-w".into()];
    for rel in std_names {
        add_job(true, staged.join(rel), &std_extra, &cc, false);
    }

    let mut sdl_extra = plat.sdl2_cflags();
    sdl_extra.push("-w".into());
    for rel in ["libs/sdl/sdl.c", "libs/sdl/gl.c"] {
        add_job(false, staged.join(rel), &sdl_extra, &cc, false);
    }

    let fmt_extra = vec![
        format!("-I{}", staged.join("include/mikktspace").display()),
        format!("-I{}", staged.join("include/minimp3").display()),
        "-DDOPAMINE_NO_VORBIS".into(), "-w".into(),
    ];
    for rel in ["libs/fmt/fmt.c", "libs/fmt/sha1.c", "libs/fmt/mikkt.c", "libs/fmt/dxt.c", "include/mikktspace/mikktspace.c"] {
        add_job(false, staged.join(rel), &fmt_extra, &cc, false);
    }

    let ssl_extra = vec![
        format!("-I{}", staged.join("libs/ssl").display()),
        format!("-I{}", staged.join("include/mbedtls/include").display()),
        "-DMBEDTLS_USER_CONFIG_FILE=\"mbedtls_user_config.h\"".into(), "-w".into(),
    ];
    add_job(false, staged.join("libs/ssl/ssl.c"), &ssl_extra, &cc, false);
    let mut mbed_files: Vec<PathBuf> = fs::read_dir(staged.join("include/mbedtls/library"))
        .map_err(|e| e.to_string())?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("c"))
        .collect();
    mbed_files.sort();
    for p in mbed_files {
        add_job(false, p, &ssl_extra, &cc, false);
    }

    add_job(false, staged.join("libs/uv/uv.c"), &["-w".into()], &cc, false);
    add_job(false, staged.join("libs/ui/ui_stub.c"), &["-w".into()], &cc, false);

    let heaps_inc = vec![
        format!("-I{}", staged.join("include/mikktspace").display()),
        format!("-I{}", staged.join("include/meshoptimizer").display()),
        format!("-I{}", staged.join("include/vhacd").display()),
        "-w".into(),
    ];
    add_job(false, staged.join("libs/heaps/mikkt.c"), &heaps_inc, &cc, false);
    for rel in heaps_cpp_names {
        add_job(false, staged.join(rel), &heaps_inc, &cxx, true);
    }

    println!("Building patched HashLink 1.15 ({arch}, {} translation units)...", jobs.len());
    let next_idx = std::sync::atomic::AtomicUsize::new(0);
    let err_slot: Mutex<Option<String>> = Mutex::new(None);
    let workers = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);

    std::thread::scope(|s| {
        for _ in 0..workers {
            s.spawn(|| loop {
                if err_slot.lock().unwrap().is_some() {
                    break;
                }
                let idx = next_idx.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if idx >= jobs.len() {
                    break;
                }
                let job = &jobs[idx];
                match Command::new(&job.compiler).args(&job.args).output() {
                    Ok(out) if out.status.success() => {}
                    Ok(out) => {
                        let msg = format!(
                            "Failed compiling {}:\n{}{}",
                            job.args.get(1).cloned().unwrap_or_default(),
                            String::from_utf8_lossy(&out.stdout),
                            String::from_utf8_lossy(&out.stderr)
                        );
                        *err_slot.lock().unwrap() = Some(msg);
                        break;
                    }
                    Err(e) => {
                        *err_slot.lock().unwrap() = Some(format!("spawn {} failed: {e}", job.compiler));
                        break;
                    }
                }
            });
        }
    });

    if let Some(err) = err_slot.into_inner().unwrap() {
        return Err(err);
    }

    let libhl_objs: Vec<&Path> = jobs.iter().filter(|j| j.is_libhl).map(|j| j.obj.as_path()).collect();
    let libs_objs: Vec<&Path> = jobs.iter().filter(|j| !j.is_libhl).map(|j| j.obj.as_path()).collect();

    for (archive, objs) in [(&libhl_a, &libhl_objs), (&libs_a, &libs_objs)] {
        let _ = fs::remove_file(archive);
        let st = Command::new("ar")
            .arg("rcs")
            .arg(archive)
            .args(objs.iter())
            .status()
            .map_err(|e| format!("ar failed: {e}"))?;
        if !st.success() {
            return Err(format!("ar rcs {} failed", archive.display()));
        }
    }

    Ok(HashLinkArtifacts { src: staged, libhl: libhl_a, libs: libs_a })
}
