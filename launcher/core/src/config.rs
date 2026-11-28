use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

fn default_perf_overlay() -> String {
    "off".to_string()
}

fn default_perf_overlay_pos() -> String {
    "top-left".to_string()
}

fn default_sdl_video_driver() -> String {
    "auto".to_string()
}

fn default_gc_thread_priority() -> String {
    "normal".to_string()
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct LinuxConfig {
    #[serde(default = "default_sdl_video_driver")]
    pub sdl_video_driver: String,
    #[serde(default)]
    pub gamemode: bool,
    #[serde(default)]
    pub wine_binary: String,
    #[serde(default)]
    pub wine_prefix: String,
}

impl Default for LinuxConfig {
    fn default() -> Self {
        Self {
            sdl_video_driver: default_sdl_video_driver(),
            gamemode: false,
            wine_binary: String::new(),
            wine_prefix: String::new(),
        }
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct MacosConfig {
    #[serde(default)]
    pub metal_hud: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct WindowsConfig {
    #[serde(default = "default_gc_thread_priority")]
    pub gc_thread_priority: String,
}

impl Default for WindowsConfig {
    fn default() -> Self {
        Self {
            gc_thread_priority: default_gc_thread_priority(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct DopamineConfig {
    pub renderer: String,
    pub display_mode: String,
    pub vsync: bool,
    pub fps_cap: u32,
    pub precision_pacer: bool,
    pub direct_present: bool,
    pub pcore_qos: bool,
    pub gc_min_base_mb: u32,
    pub gc_defer_in_match: bool,
    pub fast_net: bool,
    pub audio_mode: String,
    #[serde(default = "default_perf_overlay")]
    pub perf_overlay: String,
    #[serde(default = "default_perf_overlay_pos")]
    pub perf_overlay_pos: String,
    pub offline_mode: bool,
    pub extra_args: Vec<String>,
    #[serde(default)]
    pub linux: LinuxConfig,
    #[serde(default)]
    pub macos: MacosConfig,
    #[serde(default)]
    pub windows: WindowsConfig,
}

impl DopamineConfig {
    pub fn for_platform(default_renderer: &str, default_audio_mode: &str) -> Self {
        Self {
            renderer: default_renderer.to_string(),
            display_mode: "game".to_string(),
            vsync: false,
            fps_cap: 120,
            precision_pacer: true,
            direct_present: true,
            pcore_qos: true,
            gc_min_base_mb: 128,
            gc_defer_in_match: true,
            fast_net: true,
            audio_mode: default_audio_mode.to_string(),
            perf_overlay: default_perf_overlay(),
            perf_overlay_pos: default_perf_overlay_pos(),
            offline_mode: false,
            extra_args: Vec::new(),
            linux: LinuxConfig::default(),
            macos: MacosConfig::default(),
            windows: WindowsConfig::default(),
        }
    }

    pub fn clamp_to_supported(
        &mut self,
        renderers: &[(&str, &str)],
        default_renderer: &str,
        audio_modes: &[(&str, &str)],
        default_audio_mode: &str,
    ) {
        if !renderers.iter().any(|(id, _)| *id == self.renderer) {
            self.renderer = default_renderer.to_string();
        }
        if !audio_modes.iter().any(|(id, _)| *id == self.audio_mode) {
            self.audio_mode = default_audio_mode.to_string();
        }
    }
}

impl Default for DopamineConfig {
    fn default() -> Self {
        Self::for_platform("opengl", "async-helper")
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TelemetrySnapshot {
    #[serde(default)]
    pub arch: String,
    #[serde(default)]
    pub renderer: String,
    #[serde(default)]
    pub total_frames: u64,
    #[serde(default)]
    pub fps: f64,
    #[serde(default)]
    pub avg_ms: f64,
    #[serde(default)]
    pub p50_ms: f64,
    #[serde(default)]
    pub p95_ms: f64,
    #[serde(default)]
    pub p99_ms: f64,
    #[serde(default)]
    pub max_ms: f64,
    #[serde(default = "default_neg_one")]
    pub cpu_percent: f64,
    #[serde(default = "default_neg_one")]
    pub gpu_percent: f64,
    #[serde(default)]
    pub rss_mb: f64,
    #[serde(default)]
    pub hitches: u64,
    #[serde(default)]
    pub memory_mb: f64,
    #[serde(default)]
    pub suppressed_gc_calls: u64,
    #[serde(default)]
    pub uptime_sec: f64,
    #[serde(default)]
    pub frame_history_ms: Vec<f64>,
}

fn default_neg_one() -> f64 {
    -1.0
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct BuildManifest {
    #[serde(default)]
    pub game_version: String,
    #[serde(default)]
    pub swf_sha256: String,
    #[serde(default)]
    pub resources_dir: String,
    #[serde(default)]
    pub binary: String,
    #[serde(default)]
    pub arch: String,
    #[serde(default)]
    pub os: String,
    #[serde(default)]
    pub built_at: String,
    #[serde(default)]
    pub build_seconds: f64,
}

#[derive(Debug, Clone)]
pub struct ModEntry {
    pub name: String,
    pub path: PathBuf,
    pub enabled: bool,
    pub file_count: usize,
}

fn has_dopamine_py(dir: &Path) -> bool {
    dir.join("dopamine.py").is_file()
}

fn check_ancestors_for_root(start: &Path, macos_resources_only: bool) -> Option<PathBuf> {
    for anc in start.ancestors() {
        if macos_resources_only {
            let res = anc.join("Resources");
            if has_dopamine_py(&res) {
                return Some(res);
            }
        } else if has_dopamine_py(anc) {
            return Some(anc.to_path_buf());
        }
    }
    None
}

fn resolve_workspace_root(
    env_root: Option<&Path>,
    cwd: Option<&Path>,
    exe: Option<&Path>,
    install_candidates: &[PathBuf],
) -> PathBuf {
    if let Some(p) = env_root {
        if !p.as_os_str().is_empty() {
            if has_dopamine_py(p) {
                return p.to_path_buf();
            }
            let app_res = p.join("Contents").join("Resources");
            if has_dopamine_py(&app_res) {
                return app_res;
            }
        }
    }
    // Prefer an enclosing macOS .app bundle's Contents/Resources over an arbitrary cwd.
    if let Some(exe_path) = exe {
        if let Some(res) = check_ancestors_for_root(exe_path, true) {
            return res;
        }
        if let Ok(canon) = fs::canonicalize(exe_path) {
            if let Some(res) = check_ancestors_for_root(&canon, true) {
                return res;
            }
        }
    }
    if let Some(cwd_path) = cwd {
        if let Some(found) = check_ancestors_for_root(cwd_path, false) {
            return found;
        }
        if let Ok(canon) = fs::canonicalize(cwd_path) {
            if let Some(found) = check_ancestors_for_root(&canon, false) {
                return found;
            }
        }
    }
    if let Some(exe_path) = exe {
        if let Some(found) = check_ancestors_for_root(exe_path, false) {
            return found;
        }
        if let Ok(canon) = fs::canonicalize(exe_path) {
            if let Some(found) = check_ancestors_for_root(&canon, false) {
                return found;
            }
        }
    }
    for cand in install_candidates {
        if has_dopamine_py(cand) {
            return cand.clone();
        }
        let app_res = cand.join("Contents").join("Resources");
        if has_dopamine_py(&app_res) {
            return app_res;
        }
    }
    PathBuf::from(".")
}

fn default_install_candidates() -> Vec<PathBuf> {
    let mut cands = Vec::new();
    let env_dir = |k: &str| {
        std::env::var(k)
            .ok()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
    };
    if let Some(xdg) = env_dir("XDG_DATA_HOME") {
        cands.push(xdg.join("DopamineBH"));
    }
    if let Some(local_app) = env_dir("LOCALAPPDATA") {
        cands.push(local_app.join("DopamineBH"));
    }
    if let Some(user_profile) = env_dir("USERPROFILE") {
        cands.push(user_profile.join("AppData").join("Local").join("DopamineBH"));
    }
    if let Some(home) = env_dir("HOME") {
        cands.push(home.join(".local").join("share").join("DopamineBH"));
        if let Ok(bin_target) = fs::canonicalize(home.join(".local/bin/dopamine-studio")) {
            if let Some(parent) = bin_target.parent() {
                cands.push(parent.to_path_buf());
            }
        }
        cands.push(
            home.join("Applications")
                .join("DopamineBH Studio.app")
                .join("Contents")
                .join("Resources"),
        );
        cands.push(
            home.join("Library")
                .join("Application Support")
                .join("DopamineBH"),
        );
    }
    cands.push(PathBuf::from(
        "/Applications/DopamineBH Studio.app/Contents/Resources",
    ));
    cands
}

pub fn find_workspace_root() -> PathBuf {
    let env_root = std::env::var("DOPAMINE_ROOT")
        .ok()
        .map(|s| PathBuf::from(s.trim().to_string()));
    let cwd = std::env::current_dir().ok();
    let exe = std::env::current_exe().ok();
    let install_candidates = default_install_candidates();
    resolve_workspace_root(
        env_root.as_deref(),
        cwd.as_deref(),
        exe.as_deref(),
        &install_candidates,
    )
}

pub fn discover_game_dir(platform_candidates: Vec<PathBuf>) -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(env_dir) = std::env::var("DOPAMINE_GAME_DIR") {
        candidates.push(PathBuf::from(env_dir));
    }
    candidates.extend(platform_candidates);
    for c in candidates {
        if c.join("BrawlhallaAir.swf").is_file() {
            return Some(c);
        }
        let app_res = c.join("Brawlhalla.app/Contents/Resources");
        if app_res.join("BrawlhallaAir.swf").is_file() {
            return Some(app_res);
        }
    }
    None
}

pub fn load_config(root: &Path, default_renderer: &str, default_audio_mode: &str) -> DopamineConfig {
    let path = root.join("build").join("dopamine-config.json");
    if let Ok(text) = fs::read_to_string(&path) {
        if let Ok(cfg) = serde_json::from_str::<DopamineConfig>(&text) {
            return cfg;
        }
    }
    DopamineConfig::for_platform(default_renderer, default_audio_mode)
}

pub fn save_config(root: &Path, cfg: &DopamineConfig) -> Result<(), String> {
    let path = root.join("build").join("dopamine-config.json");
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let json = serde_json::to_string_pretty(cfg).map_err(|e| e.to_string())?;
    fs::write(&path, format!("{json}\n")).map_err(|e| e.to_string())
}

pub fn load_manifest(root: &Path) -> Option<BuildManifest> {
    let path = root.join("build/client/build-manifest.json");
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

pub fn load_telemetry(root: &Path) -> Option<TelemetrySnapshot> {
    for rel in [
        "build/storage/dopamine-telemetry.json",
        "build/bench/storage/dopamine-telemetry.json",
    ] {
        let p = root.join(rel);
        if let Ok(text) = fs::read_to_string(p) {
            if let Ok(snap) = serde_json::from_str(&text) {
                return Some(snap);
            }
        }
    }
    None
}

pub fn scan_mods(root: &Path) -> Vec<ModEntry> {
    let mods_root = root.join("build/mods");
    let active_root = root.join("build/mods-active");
    let mut entries = Vec::new();
    let Ok(rd) = fs::read_dir(&mods_root) else {
        return entries;
    };
    for item in rd.flatten() {
        let path = item.path();
        if !path.is_dir() {
            continue;
        }
        let name = item.file_name().to_string_lossy().to_string();
        let enabled = active_root.join(&name).exists();
        let file_count = count_files(&path);
        entries.push(ModEntry {
            name,
            path,
            enabled,
            file_count,
        });
    }
    entries.sort_by(|a, b| a.name.cmp(&b.name));
    entries
}

pub fn set_mod_enabled(root: &Path, mod_entry: &ModEntry, enable: bool) -> Result<(), String> {
    let active_root = root.join("build/mods-active");
    fs::create_dir_all(&active_root).map_err(|e| e.to_string())?;
    let link = active_root.join(&mod_entry.name);
    remove_link_or_dir(&link).map_err(|e| e.to_string())?;
    if enable {
        symlink_dir(&mod_entry.path, &link).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[cfg(unix)]
fn remove_link_or_dir(link: &Path) -> std::io::Result<()> {
    if let Ok(meta) = link.symlink_metadata() {
        if meta.file_type().is_dir() && !meta.file_type().is_symlink() {
            fs::remove_dir_all(link)?;
        } else {
            fs::remove_file(link)?;
        }
    }
    Ok(())
}

#[cfg(windows)]
fn remove_link_or_dir(link: &Path) -> std::io::Result<()> {
    use std::os::windows::fs::MetadataExt;
    const FILE_ATTRIBUTE_DIRECTORY: u32 = 0x0010;
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
    if let Ok(meta) = link.symlink_metadata() {
        let attrs = meta.file_attributes();
        let is_dir = (attrs & FILE_ATTRIBUTE_DIRECTORY) != 0;
        let is_reparse = (attrs & FILE_ATTRIBUTE_REPARSE_POINT) != 0;
        if is_reparse {
            if is_dir {
                fs::remove_dir(link)?;
            } else {
                fs::remove_file(link)?;
            }
        } else if is_dir {
            fs::remove_dir_all(link)?;
        } else {
            fs::remove_file(link)?;
        }
    }
    Ok(())
}

#[cfg(unix)]
fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::os::unix::fs::symlink(src, dst)
}

#[cfg(windows)]
fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    if std::os::windows::fs::symlink_dir(src, dst).is_ok() {
        return Ok(());
    }
    // Non-admin Windows accounts without Developer Mode cannot create symlinks (WinError 1314),
    // so fall back to an NTFS directory junction via mklink /J (no elevation required).
    // cmd.exe treats '/' as an option switch, so normalize both paths to backslashes.
    let target = fs::canonicalize(src).unwrap_or_else(|_| src.to_path_buf());
    let target_str = target.to_string_lossy();
    let clean_target = target_str
        .strip_prefix(r"\\?\")
        .unwrap_or(&target_str)
        .replace('/', "\\");
    let clean_dst = dst.to_string_lossy().replace('/', "\\");
    let status = std::process::Command::new("cmd")
        .args(["/C", "mklink", "/J", &clean_dst, &clean_target])
        .output()?;
    if status.status.success() {
        Ok(())
    } else {
        Err(std::io::Error::new(
            std::io::ErrorKind::Other,
            format!(
                "mklink /J failed: {}",
                String::from_utf8_lossy(&status.stderr).trim()
            ),
        ))
    }
}

fn count_files(dir: &Path) -> usize {
    let mut n = 0;
    if let Ok(rd) = fs::read_dir(dir) {
        for entry in rd.flatten() {
            let p = entry.path();
            if p.is_dir() {
                n += count_files(&p);
            } else {
                n += 1;
            }
        }
    }
    n
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn config_roundtrip_json_with_os_sections() {
        let mut cfg = DopamineConfig::for_platform("opengl", "async-helper");
        cfg.fps_cap = 240;
        cfg.gc_min_base_mb = 256;
        cfg.perf_overlay = "full".to_string();
        cfg.perf_overlay_pos = "top-right".to_string();
        cfg.extra_args = vec!["-unlockfps".to_string()];
        cfg.linux.sdl_video_driver = "wayland".to_string();
        cfg.linux.gamemode = true;
        cfg.linux.wine_binary = "/usr/bin/wine".to_string();
        cfg.macos.metal_hud = true;
        cfg.windows.gc_thread_priority = "above-normal".to_string();

        let s = serde_json::to_string(&cfg).expect("serialize");
        let parsed: DopamineConfig = serde_json::from_str(&s).expect("deserialize");
        assert_eq!(cfg, parsed);
    }

    #[test]
    fn legacy_config_without_overlay_or_os_sections_uses_defaults() {
        let legacy = r#"{"renderer":"opengl","displayMode":"game","vsync":false,"fpsCap":120,"precisionPacer":true,"directPresent":true,"pcoreQos":true,"gcMinBaseMb":128,"gcDeferInMatch":true,"fastNet":true,"audioMode":"async-helper","offlineMode":false,"extraArgs":[]}"#;
        let parsed: DopamineConfig = serde_json::from_str(legacy).expect("parse legacy");
        assert_eq!(parsed.perf_overlay, "off");
        assert_eq!(parsed.perf_overlay_pos, "top-left");
        assert_eq!(parsed.linux.sdl_video_driver, "auto");
        assert!(!parsed.linux.gamemode);
        assert!(!parsed.macos.metal_hud);
        assert_eq!(parsed.windows.gc_thread_priority, "normal");
    }

    #[test]
    fn clamp_to_supported_replaces_foreign_os_backends() {
        let mut cfg = DopamineConfig::for_platform("metal", "native");
        cfg.clamp_to_supported(
            &[("opengl", "OpenGL 4.6")],
            "opengl",
            &[("async-helper", "Wine64 Wwise"), ("muted", "Muted")],
            "async-helper",
        );
        assert_eq!(cfg.renderer, "opengl");
        assert_eq!(cfg.audio_mode, "async-helper");
    }

    #[test]
    fn telemetry_parses_engine_json() {
        let raw = r#"{"arch":"macOS-ARM64 (Apple Silicon Native)","renderer":"opengl","totalFrames":600,"fps":120.1,"avgMs":8.32,"p50Ms":8.33,"p95Ms":8.41,"p99Ms":8.55,"maxMs":9.1,"cpuPercent":16.5,"gpuPercent":28.0,"rssMb":384.2,"hitches":0,"memoryMb":142.5,"suppressedGcCalls":2,"uptimeSec":5.0,"frameHistoryMs":[8.32,8.33]}"#;
        let snap: TelemetrySnapshot = serde_json::from_str(raw).expect("parse telemetry");
        assert!(snap.arch.contains("ARM64"));
        assert!(snap.fps > 119.0);
        assert_eq!(snap.cpu_percent, 16.5);
        assert_eq!(snap.gpu_percent, 28.0);
        assert_eq!(snap.rss_mb, 384.2);
        assert_eq!(snap.hitches, 0);
        assert_eq!(snap.suppressed_gc_calls, 2);
        assert_eq!(snap.frame_history_ms.len(), 2);
    }

    #[test]
    fn mod_enable_and_disable_preserves_source_files() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_mod_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        let mod_src = base.join("build/mods/test-mod");
        fs::create_dir_all(&mod_src).expect("create mod dir");
        let marker = mod_src.join("marker.txt");
        fs::write(&marker, "keep-me").expect("write marker");

        let entry = ModEntry {
            name: "test-mod".to_string(),
            path: mod_src.clone(),
            enabled: false,
            file_count: 1,
        };
        set_mod_enabled(&base, &entry, true).expect("enable mod");
        assert!(base.join("build/mods-active/test-mod/marker.txt").is_file());

        set_mod_enabled(&base, &entry, false).expect("disable mod");
        assert!(!base.join("build/mods-active/test-mod").exists());
        assert!(marker.is_file(), "source mod files must remain intact");

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn workspace_root_discovers_macos_app_resources_and_env_override() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_ws_root_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);

        let app = base.join("DopamineBH Studio.app");
        let exe = app.join("Contents/MacOS/dopamine-studio-macos");
        let res = app.join("Contents/Resources");
        fs::create_dir_all(exe.parent().unwrap()).expect("create MacOS dir");
        fs::create_dir_all(&res).expect("create Resources dir");
        fs::write(&exe, b"").expect("write fake exe");
        fs::write(res.join("dopamine.py"), b"# cli\n").expect("write dopamine.py");

        let other_repo = base.join("other-repo");
        fs::create_dir_all(&other_repo).expect("create other repo");
        fs::write(other_repo.join("dopamine.py"), b"# other\n").expect("write other dopamine.py");

        // .app bundle discovers its own Contents/Resources even when cwd is root or another repo.
        assert_eq!(
            resolve_workspace_root(None, Some(Path::new("/")), Some(&exe), &[]),
            res
        );
        assert_eq!(
            resolve_workspace_root(None, Some(&other_repo), Some(&exe), &[]),
            res
        );
        // Explicit DOPAMINE_ROOT overrides everything (direct path or .app path).
        assert_eq!(
            resolve_workspace_root(Some(&other_repo), Some(Path::new("/")), Some(&exe), &[]),
            other_repo
        );
        assert_eq!(
            resolve_workspace_root(Some(&app), Some(Path::new("/")), None, &[]),
            res
        );
        // Non-bundle executable falls back to cwd / exe ancestors.
        let dev_exe = other_repo.join("launcher/target/release/dopamine-studio-macos");
        assert_eq!(
            resolve_workspace_root(None, Some(Path::new("/")), Some(&dev_exe), &[]),
            other_repo
        );
        // Standalone updater/launcher in an unrelated directory discovers installed candidates.
        let unrelated_exe = base.join("downloads/DopamineBH-Updater");
        assert_eq!(
            resolve_workspace_root(
                None,
                Some(Path::new("/")),
                Some(&unrelated_exe),
                &[base.join("missing"), other_repo.clone()]
            ),
            other_repo
        );
        assert_eq!(
            resolve_workspace_root(
                None,
                Some(Path::new("/")),
                Some(&unrelated_exe),
                &[app.clone()]
            ),
            res
        );

        let _ = fs::remove_dir_all(&base);
    }
}
