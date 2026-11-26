//! DopamineBH unified Rust CLI: doctor, setup, build, run, bench, test, clean.

use dopamine_pipeline::{build_client, paths, platforms, toolchain};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
struct CliConfig {
    renderer: String,
    display_mode: String,
    vsync: bool,
    fps_cap: u32,
    precision_pacer: bool,
    direct_present: bool,
    pcore_qos: bool,
    gc_min_base_mb: u32,
    gc_defer_in_match: bool,
    fast_net: bool,
    audio_mode: String,
    #[serde(default = "default_overlay")]
    perf_overlay: String,
    #[serde(default = "default_overlay_pos")]
    perf_overlay_pos: String,
    offline_mode: bool,
    #[serde(default)]
    extra_args: Vec<String>,
}

fn default_overlay() -> String { "off".into() }
fn default_overlay_pos() -> String { "top-left".into() }

impl Default for CliConfig {
    fn default() -> Self {
        let plat = platforms::current();
        Self {
            renderer: plat.default_renderer().to_string(),
            display_mode: "game".into(),
            vsync: false,
            fps_cap: 120,
            precision_pacer: true,
            direct_present: true,
            pcore_qos: true,
            gc_min_base_mb: 128,
            gc_defer_in_match: true,
            fast_net: true,
            audio_mode: plat.default_audio_mode().to_string(),
            perf_overlay: "off".into(),
            perf_overlay_pos: "top-left".into(),
            offline_mode: false,
            extra_args: Vec::new(),
        }
    }
}

fn find_root() -> PathBuf {
    if let Ok(cwd) = std::env::current_dir() {
        for anc in cwd.ancestors() {
            if anc.join("Cargo.toml").is_file() && anc.join("engine").is_dir() {
                return anc.to_path_buf();
            }
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        for anc in exe.ancestors() {
            if anc.join("Cargo.toml").is_file() && anc.join("engine").is_dir() {
                return anc.to_path_buf();
            }
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

fn load_config(root: &Path) -> CliConfig {
    let p = root.join("build/dopamine-config.json");
    if let Ok(text) = fs::read_to_string(&p) {
        if let Ok(cfg) = serde_json::from_str::<CliConfig>(&text) {
            return cfg;
        }
    }
    CliConfig::default()
}

fn write_engine_json(storage: &Path, cfg: &CliConfig) {
    let _ = fs::create_dir_all(storage);
    let obj = json!({
        "renderer": cfg.renderer,
        "displayMode": cfg.display_mode,
        "vsync": cfg.vsync,
        "fpsCap": cfg.fps_cap,
        "fullscreenMode": "borderless",
    });
    let _ = fs::write(
        storage.join("engine.json"),
        format!("{}\n", serde_json::to_string_pretty(&obj).unwrap()),
    );
}

#[allow(clippy::too_many_arguments)]
fn build_launch_env(
    root: &Path,
    info: &paths::InstallInfo,
    storage: &Path,
    client_dir: &Path,
    cfg: &CliConfig,
    offline: bool,
    seconds: Option<f64>,
    shots: &[String],
    log_file: &Path,
) -> HashMap<String, String> {
    let plat = platforms::current();
    let mut env: HashMap<String, String> = std::env::vars().collect();
    env.insert("BH_PORT_APP_DIR".into(), info.resources_dir.to_string_lossy().into_owned());
    env.insert("BH_PORT_STORAGE_DIR".into(), storage.to_string_lossy().into_owned());
    env.insert("BH_PORT_LOG".into(), log_file.to_string_lossy().into_owned());
    env.insert("BH_PORT_FPS_CAP".into(), cfg.fps_cap.to_string());
    env.insert("DOPAMINE_RENDERER".into(), cfg.renderer.clone());
    env.insert("DOPAMINE_PACER".into(), if cfg.precision_pacer { "1" } else { "0" }.into());
    env.insert("DOPAMINE_DIRECT_PRESENT".into(), if cfg.direct_present { "1" } else { "0" }.into());
    env.insert("DOPAMINE_QOS".into(), if cfg.pcore_qos { "1" } else { "0" }.into());
    env.insert("DOPAMINE_GC_DEFER".into(), if cfg.gc_defer_in_match { "1" } else { "0" }.into());
    env.insert("DOPAMINE_FAST_NET".into(), if cfg.fast_net { "1" } else { "0" }.into());
    env.insert("DOPAMINE_OVERLAY".into(), cfg.perf_overlay.clone());
    env.insert("DOPAMINE_OVERLAY_POS".into(), cfg.perf_overlay_pos.clone());
    env.insert("HL_GC_MIN_BASE".into(), ((cfg.gc_min_base_mb as u64) * 1024 * 1024).to_string());
    let cpus = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    env.insert("HL_GC_THREADS".into(), (cpus / 2).clamp(2, 8).to_string());

    let effective_offline = offline || cfg.offline_mode;
    if effective_offline {
        env.insert("BH_PORT_OFFLINE".into(), "1".into());
    }
    if cfg.audio_mode == "muted" {
        env.insert("DOPAMINE_MUTE_AUDIO".into(), "1".into());
    }
    let helper = client_dir.join("dopamine-audio-helper");
    if helper.exists() && cfg.audio_mode != "muted" {
        env.insert("DOPAMINE_AUDIO_HELPER".into(), helper.to_string_lossy().into_owned());
    }
    if let Some(secs) = seconds.filter(|&s| s > 0.0) {
        env.insert("BH_PORT_SECONDS".into(), secs.to_string());
    }
    if !shots.is_empty() {
        let abs: Vec<String> = shots
            .iter()
            .map(|s| {
                if let Some((p, f)) = s.rsplit_once('@') {
                    let abs_p = fs::canonicalize(p).unwrap_or_else(|_| PathBuf::from(p));
                    format!("{}@{f}", abs_p.display())
                } else {
                    fs::canonicalize(s).unwrap_or_else(|_| PathBuf::from(s)).to_string_lossy().into_owned()
                }
            })
            .collect();
        env.insert("BH_PORT_SHOTS".into(), abs.join(","));
    }
    let mods_dir = root.join("build/mods-active");
    if mods_dir.is_dir() {
        env.insert("DOPAMINE_MODS_DIR".into(), mods_dir.to_string_lossy().into_owned());
    }
    plat.launch_env_extras(&info.resources_dir, client_dir, &mut env, effective_offline);
    env
}

fn next_opt(args: &[String], i: &mut usize) -> Option<String> {
    if *i + 1 < args.len() {
        *i += 1;
        Some(args[*i].clone())
    } else {
        None
    }
}

fn cmd_doctor(root: &Path, args: &[String]) -> ExitCode {
    let mut game: Option<PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--game" {
            game = next_opt(args, &mut i).map(PathBuf::from);
        }
        i += 1;
    }
    let doc = toolchain::doctor(root);
    let installs = paths::find_installs(game.as_deref());
    let client_bin = root.join("build/client").join(platforms::current().client_binary_name());
    let client_size_mb = fs::metadata(&client_bin)
        .ok()
        .map(|m| ((m.len() as f64 / (1024.0 * 1024.0)) * 100.0).round() / 100.0);
    let report = json!({
        "toolchain": doc,
        "installs": installs.iter().map(|inf| json!({
            "version": inf.game_version,
            "platform": inf.platform_kind,
            "resources": inf.resources_dir.to_string_lossy(),
            "swf_sha256": inf.swf_sha256,
            "steam_air": inf.has_steam_air,
            "sound_engine": inf.has_sound_engine,
        })).collect::<Vec<_>>(),
        "client_binary": client_bin.exists().then(|| client_bin.to_string_lossy().into_owned()),
        "client_size_mb": client_size_mb,
    });
    println!("{}", serde_json::to_string_pretty(&report).unwrap());
    ExitCode::SUCCESS
}

fn cmd_setup(root: &Path) -> ExitCode {
    match toolchain::ensure_toolchain(root) {
        Ok(res) => {
            toolchain::ensure_haxelib_shim(root);
            println!("Toolchain ready: {res:?}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("SETUP FAILED: {e}");
            ExitCode::FAILURE
        }
    }
}

fn cmd_build(root: &Path, args: &[String]) -> ExitCode {
    let (mut game, mut work, mut out, mut force) = (None, None, None, false);
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--game" => game = next_opt(args, &mut i).map(PathBuf::from),
            "--work" => work = next_opt(args, &mut i).map(PathBuf::from),
            "--out" => out = next_opt(args, &mut i).map(PathBuf::from),
            "--force" => force = true,
            _ => {}
        }
        i += 1;
    }
    match build_client::build_all(root, game.as_deref(), work.as_deref(), out.as_deref(), force) {
        Ok(_) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("BUILD FAILED: {e}");
            ExitCode::FAILURE
        }
    }
}

struct RunOpts {
    game: Option<PathBuf>,
    out: Option<PathBuf>,
    storage: Option<PathBuf>,
    offline: bool,
    seconds: Option<f64>,
    shots: Vec<String>,
    fps: Option<u32>,
    vsync: Option<bool>,
    renderer: Option<String>,
    overlay: Option<String>,
    overlay_pos: Option<String>,
    extra: Vec<String>,
}

fn run_client(root: &Path, opts: RunOpts) -> ExitCode {
    let client_dir = opts.out.unwrap_or_else(|| root.join("build/client"));
    let client_dir = fs::canonicalize(&client_dir).unwrap_or(client_dir);
    let bin_path = client_dir.join(platforms::current().client_binary_name());
    if !bin_path.exists() {
        eprintln!("Client binary not built yet ({}). Run: dopamine build", bin_path.display());
        return ExitCode::FAILURE;
    }
    let installs = paths::find_installs(opts.game.as_deref());
    let Some(info) = installs.first() else {
        eprintln!("No Brawlhalla installation found. Pass --game <path>.");
        return ExitCode::FAILURE;
    };
    let mut cfg = load_config(root);
    if let Some(r) = opts.renderer { cfg.renderer = r; }
    if let Some(f) = opts.fps { cfg.fps_cap = f; }
    if let Some(v) = opts.vsync { cfg.vsync = v; }
    if let Some(o) = opts.overlay { cfg.perf_overlay = o; }
    if let Some(p) = opts.overlay_pos { cfg.perf_overlay_pos = p; }

    let storage = opts.storage.unwrap_or_else(|| root.join("build/storage"));
    let _ = fs::create_dir_all(&storage);
    let storage = fs::canonicalize(&storage).unwrap_or(storage);
    write_engine_json(&storage, &cfg);
    let log_file = storage.join("boot.txt");
    let _ = fs::remove_file(&log_file);

    let env = build_launch_env(
        root,
        info,
        &storage,
        &client_dir,
        &cfg,
        opts.offline,
        opts.seconds,
        &opts.shots,
        &log_file,
    );
    let mut cmd = Command::new(&bin_path);
    cmd.args(&cfg.extra_args)
        .args(&opts.extra)
        .current_dir(&client_dir)
        .env_clear()
        .envs(&env);

    println!(
        "Launching {} ({}) against {}",
        bin_path.file_name().unwrap_or_default().to_string_lossy(),
        std::env::consts::ARCH,
        info.resources_dir.display()
    );
    let t0 = Instant::now();
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => {
            eprintln!("Failed to launch {}: {e}", bin_path.display());
            return ExitCode::FAILURE;
        }
    };

    let rc = if let Some(secs) = opts.seconds {
        let limit = Duration::from_secs_f64(secs + 45.0);
        loop {
            match child.try_wait() {
                Ok(Some(st)) => break st.code().unwrap_or(1),
                Ok(None) => {
                    if t0.elapsed() >= limit {
                        let _ = child.kill();
                        let _ = child.wait();
                        eprintln!("Timed out after {:.1}s", secs + 45.0);
                        break 124;
                    }
                    std::thread::sleep(Duration::from_millis(100));
                }
                Err(_) => break 1,
            }
        }
    } else {
        child.wait().ok().and_then(|s| s.code()).unwrap_or(1)
    };

    println!(
        "Exited with code {rc} in {:.1}s (log: {})",
        t0.elapsed().as_secs_f64(),
        log_file.display()
    );
    let telem = storage.join("dopamine-telemetry.json");
    if let Ok(txt) = fs::read_to_string(&telem) {
        println!("Telemetry: {}", txt.trim());
    }
    if rc == 0 { ExitCode::SUCCESS } else { ExitCode::from(rc as u8) }
}

fn cmd_run(root: &Path, args: &[String]) -> ExitCode {
    let mut opts = RunOpts {
        game: None, out: None, storage: None, offline: false, seconds: None,
        shots: Vec::new(), fps: None, vsync: None, renderer: None, overlay: None,
        overlay_pos: None, extra: Vec::new(),
    };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--game" => opts.game = next_opt(args, &mut i).map(PathBuf::from),
            "--out" => opts.out = next_opt(args, &mut i).map(PathBuf::from),
            "--storage" => opts.storage = next_opt(args, &mut i).map(PathBuf::from),
            "--offline" => opts.offline = true,
            "--seconds" => opts.seconds = next_opt(args, &mut i).and_then(|s| s.parse().ok()),
            "--fps" => opts.fps = next_opt(args, &mut i).and_then(|s| s.parse().ok()),
            "--vsync" => opts.vsync = Some(true),
            "--renderer" => opts.renderer = next_opt(args, &mut i),
            "--overlay" => opts.overlay = next_opt(args, &mut i),
            "--overlay-pos" => opts.overlay_pos = next_opt(args, &mut i),
            "--shots" => {
                while i + 1 < args.len() && !args[i + 1].starts_with("--") {
                    i += 1;
                    opts.shots.push(args[i].clone());
                }
            }
            other => opts.extra.push(other.to_string()),
        }
        i += 1;
    }
    run_client(root, opts)
}

fn cmd_bench(root: &Path, args: &[String]) -> ExitCode {
    let bench_dir = root.join("build/bench");
    let _ = fs::create_dir_all(&bench_dir);
    let shot = format!("{}@2400", bench_dir.join("main-menu.png").display());
    let mut opts = RunOpts {
        game: None,
        out: None,
        storage: Some(bench_dir.join("storage")),
        offline: true,
        seconds: Some(35.0),
        shots: vec![shot],
        fps: Some(120),
        vsync: Some(false),
        renderer: None,
        overlay: None,
        overlay_pos: None,
        extra: Vec::new(),
    };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--game" => opts.game = next_opt(args, &mut i).map(PathBuf::from),
            "--out" => opts.out = next_opt(args, &mut i).map(PathBuf::from),
            "--seconds" => opts.seconds = next_opt(args, &mut i).and_then(|s| s.parse().ok()),
            "--fps" => opts.fps = next_opt(args, &mut i).and_then(|s| s.parse().ok()),
            "--renderer" => opts.renderer = next_opt(args, &mut i),
            "--overlay" => opts.overlay = next_opt(args, &mut i),
            "--overlay-pos" => opts.overlay_pos = next_opt(args, &mut i),
            _ => {}
        }
        i += 1;
    }
    run_client(root, opts)
}

fn cmd_test(root: &Path) -> ExitCode {
    println!("=== Running Rust workspace test suite ===");
    let st = Command::new("cargo")
        .args(["test", "--workspace", "--offline"])
        .current_dir(root)
        .status();
    match st {
        Ok(s) if s.success() => ExitCode::SUCCESS,
        _ => ExitCode::FAILURE,
    }
}

fn cmd_clean(root: &Path, args: &[String]) -> ExitCode {
    let all = args.iter().any(|a| a == "--all");
    let targets = if all {
        vec![root.join("build")]
    } else {
        vec![root.join("build/work"), root.join("build/client")]
    };
    for t in targets {
        if t.exists() {
            let _ = fs::remove_dir_all(&t);
            println!("Removed {}", t.display());
        }
    }
    ExitCode::SUCCESS
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        eprintln!("Usage: dopamine <doctor|setup|build|run|bench|test|clean> [options]");
        return ExitCode::FAILURE;
    }
    let root = find_root();
    match args[0].as_str() {
        "doctor" => cmd_doctor(&root, &args[1..]),
        "setup" => cmd_setup(&root),
        "build" => cmd_build(&root, &args[1..]),
        "run" => cmd_run(&root, &args[1..]),
        "bench" => cmd_bench(&root, &args[1..]),
        "test" => cmd_test(&root),
        "clean" => cmd_clean(&root, &args[1..]),
        other => {
            eprintln!("Unknown subcommand: {other}");
            ExitCode::FAILURE
        }
    }
}
