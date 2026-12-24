use serde::{Deserialize, Serialize};
use std::fs;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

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

fn default_prefer_dedicated_gpu() -> bool {
    true
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct LinuxConfig {
    #[serde(default = "default_sdl_video_driver")]
    pub sdl_video_driver: String,
    /// Hybrid laptops: render on the dedicated GPU (PRIME offload, pipeline/platforms/linux.py).
    #[serde(default = "default_prefer_dedicated_gpu")]
    pub prefer_dedicated_gpu: bool,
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
            prefer_dedicated_gpu: default_prefer_dedicated_gpu(),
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
    #[serde(default)]
    pub online_mode: String,
    pub offline_mode: bool,
    #[serde(default)]
    pub telemetry_opt_in: bool,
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
            online_mode: "official".to_string(),
            offline_mode: false,
            telemetry_opt_in: false,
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
        let normalized = self.effective_online_mode().to_string();
        self.set_online_mode(&normalized);
    }

    pub fn effective_online_mode(&self) -> &'static str {
        match self.online_mode.as_str() {
            "official" => "official",
            "p2p" => "p2p",
            "offline" => "offline",
            _ => {
                if self.offline_mode {
                    "offline"
                } else {
                    "official"
                }
            }
        }
    }

    pub fn set_online_mode(&mut self, mode: &str) {
        let normalized = match mode {
            "p2p" => "p2p",
            "offline" => "offline",
            _ => "official",
        };
        self.online_mode = normalized.to_string();
        self.offline_mode = normalized == "offline";
    }

    /// Compares all config fields against `other` without cloning, comparing `extra_args_str`
    /// whitespace tokens directly against `other.extra_args`.
    pub fn matches_with_extra_args(&self, other: &Self, extra_args_str: &str) -> bool {
        self.renderer == other.renderer
            && self.display_mode == other.display_mode
            && self.vsync == other.vsync
            && self.fps_cap == other.fps_cap
            && self.precision_pacer == other.precision_pacer
            && self.direct_present == other.direct_present
            && self.pcore_qos == other.pcore_qos
            && self.gc_min_base_mb == other.gc_min_base_mb
            && self.gc_defer_in_match == other.gc_defer_in_match
            && self.fast_net == other.fast_net
            && self.audio_mode == other.audio_mode
            && self.perf_overlay == other.perf_overlay
            && self.perf_overlay_pos == other.perf_overlay_pos
            && self.online_mode == other.online_mode
            && self.offline_mode == other.offline_mode
            && self.telemetry_opt_in == other.telemetry_opt_in
            && self.linux == other.linux
            && self.macos == other.macos
            && self.windows == other.windows
            && extra_args_str
                .split_whitespace()
                .eq(other.extra_args.iter().map(|s| s.as_str()))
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
    pub summary: String,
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
        cands.push(
            user_profile
                .join("AppData")
                .join("Local")
                .join("DopamineBH"),
        );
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
    cands.push(PathBuf::from("/app/share/dopaminebh"));
    cands.push(PathBuf::from(
        "/Applications/DopamineBH Studio.app/Contents/Resources",
    ));
    cands
}

pub fn is_flatpak_env(flatpak_id: Option<&str>, flatpak_info: &Path) -> bool {
    if flatpak_id.map(|s| !s.trim().is_empty()).unwrap_or(false) {
        return true;
    }
    flatpak_info.is_file()
}

pub fn is_flatpak() -> bool {
    let id = std::env::var("FLATPAK_ID").ok();
    is_flatpak_env(id.as_deref(), Path::new("/.flatpak-info"))
}

pub fn resolve_data_root(
    app_root: &Path,
    env_data_dir: Option<&Path>,
    xdg_data_home: Option<&Path>,
    home: Option<&Path>,
    in_flatpak: bool,
) -> PathBuf {
    if let Some(p) = env_data_dir {
        if !p.as_os_str().is_empty() {
            return p.to_path_buf();
        }
    }
    if in_flatpak {
        if let Some(xdg) = xdg_data_home {
            if !xdg.as_os_str().is_empty() {
                return xdg.join("DopamineBH");
            }
        }
        if let Some(h) = home {
            if !h.as_os_str().is_empty() {
                return h.join(".local").join("share").join("DopamineBH");
            }
        }
    }
    app_root.to_path_buf()
}

pub fn find_data_root(app_root: &Path) -> PathBuf {
    let env_dir = |k: &str| {
        std::env::var(k)
            .ok()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
    };
    let explicit = env_dir("DOPAMINE_DATA_DIR");
    let xdg = env_dir("XDG_DATA_HOME");
    let home = env_dir("HOME");
    resolve_data_root(
        app_root,
        explicit.as_deref(),
        xdg.as_deref(),
        home.as_deref(),
        is_flatpak(),
    )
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

pub fn parse_steam_library_vdf(content: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    for line in content.lines() {
        let mut quoted: Vec<String> = Vec::new();
        let mut chars = line.chars().peekable();
        while let Some(c) = chars.next() {
            if c == '"' {
                let mut buf = String::new();
                while let Some(nc) = chars.next() {
                    if nc == '\\' {
                        if let Some(esc) = chars.next() {
                            buf.push(esc);
                        }
                    } else if nc == '"' {
                        break;
                    } else {
                        buf.push(nc);
                    }
                }
                quoted.push(buf);
            }
        }
        if quoted.len() >= 2 && quoted[0].eq_ignore_ascii_case("path") && !quoted[1].is_empty() {
            let p = PathBuf::from(&quoted[1]);
            if !paths.contains(&p) {
                paths.push(p);
            }
        }
    }
    paths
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

pub fn load_config(
    root: &Path,
    default_renderer: &str,
    default_audio_mode: &str,
) -> DopamineConfig {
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

/// Persists the user's telemetry opt-in preference into `<root>/build/dopamine-config.json`,
/// preserving any existing settings on upgrade or creating OS defaults on fresh installs.
pub fn apply_telemetry_opt_in(
    root: &Path,
    default_renderer: &str,
    default_audio_mode: &str,
    opt_in: bool,
) -> Result<(), String> {
    let mut cfg = load_config(root, default_renderer, default_audio_mode);
    cfg.telemetry_opt_in = opt_in;
    save_config(root, &cfg)
}

pub fn load_manifest(root: &Path) -> Option<BuildManifest> {
    let path = root.join("build/client/build-manifest.json");
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

pub fn load_telemetry(root: &Path) -> Option<TelemetrySnapshot> {
    let mut ignored = None;
    load_telemetry_if_changed(root, &mut ignored)
}

/// Reads telemetry JSON only if the file's mtime changed since `last_mtime`.
pub fn load_telemetry_if_changed(
    root: &Path,
    last_mtime: &mut Option<SystemTime>,
) -> Option<TelemetrySnapshot> {
    for rel in [
        "build/storage/dopamine-telemetry.json",
        "build/bench/storage/dopamine-telemetry.json",
    ] {
        let p = root.join(rel);
        let Ok(meta) = fs::metadata(&p) else {
            continue;
        };
        let mtime = meta.modified().ok();
        if mtime.is_some() && mtime == *last_mtime {
            return None;
        }
        if let Ok(text) = fs::read_to_string(&p) {
            if let Ok(snap) = serde_json::from_str(&text) {
                *last_mtime = mtime;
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
        let name = item.file_name().to_string_lossy().to_string();
        if name.starts_with('.') {
            continue;
        }
        let is_dir = path.is_dir();
        let is_bmod = !is_dir
            && path
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("bmod"))
                .unwrap_or(false);
        if !is_dir && !is_bmod {
            continue;
        }
        let enabled = active_root.join(&name).exists();
        let (file_count, summary) = if is_bmod {
            (1, summarize_bmod(&path))
        } else {
            scan_mod_dir(&path)
        };
        entries.push(ModEntry {
            name,
            path,
            enabled,
            file_count,
            summary,
        });
    }
    entries.sort_by(|a, b| {
        a.name
            .to_lowercase()
            .cmp(&b.name.to_lowercase())
            .then_with(|| a.name.cmp(&b.name))
    });
    entries
}

pub fn set_mod_enabled(root: &Path, mod_entry: &ModEntry, enable: bool) -> Result<(), String> {
    let active_root = root.join("build/mods-active");
    fs::create_dir_all(&active_root).map_err(|e| e.to_string())?;
    let link = active_root.join(&mod_entry.name);
    remove_link_or_dir(&link).map_err(|e| e.to_string())?;
    if enable {
        if mod_entry.path.is_dir() {
            symlink_dir(&mod_entry.path, &link).map_err(|e| e.to_string())?;
        } else {
            symlink_file(&mod_entry.path, &link).map_err(|e| e.to_string())?;
        }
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

#[cfg(unix)]
fn symlink_file(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::os::unix::fs::symlink(src, dst)
}

#[cfg(windows)]
fn symlink_file(src: &Path, dst: &Path) -> std::io::Result<()> {
    if std::os::windows::fs::symlink_file(src, dst).is_ok() {
        return Ok(());
    }
    if fs::hard_link(src, dst).is_ok() {
        return Ok(());
    }
    fs::copy(src, dst).map(|_| ())
}

#[cfg(windows)]
fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    if std::os::windows::fs::symlink_dir(src, dst).is_ok() {
        return Ok(());
    }
    // Non-admin Windows accounts without Developer Mode cannot create symlinks (WinError 1314),
    // so fall back to an NTFS directory junction via PowerShell with env-bound paths (no cmd.exe).
    let target = fs::canonicalize(src).unwrap_or_else(|_| src.to_path_buf());
    let target_str = target.to_string_lossy();
    let clean_target = target_str
        .strip_prefix(r"\\?\")
        .unwrap_or(&target_str)
        .replace('/', "\\");
    let clean_dst = dst.to_string_lossy().replace('/', "\\");
    let status = std::process::Command::new("powershell")
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "New-Item -ItemType Junction -Path $env:DOPAMINE_DST -Target $env:DOPAMINE_SRC | Out-Null",
        ])
        .env("DOPAMINE_DST", &clean_dst)
        .env("DOPAMINE_SRC", &clean_target)
        .output()?;
    if status.status.success() {
        Ok(())
    } else {
        Err(std::io::Error::new(
            std::io::ErrorKind::Other,
            format!(
                "New-Item Junction failed: {}",
                String::from_utf8_lossy(&status.stderr).trim()
            ),
        ))
    }
}

fn summarize_bmod(path: &Path) -> String {
    let Ok(file) = fs::File::open(path) else {
        return ".bmod (unreadable)".to_string();
    };
    let file_len = file.metadata().map(|m| m.len()).unwrap_or(0);
    if file_len < 12 {
        return ".bmod (invalid)".to_string();
    }
    let mut reader = BufReader::new(file);
    let mut header = [0u8; 9];
    if reader.read_exact(&mut header).is_err() {
        return ".bmod (invalid)".to_string();
    }
    if &header[0..4] == b"PK\x03\x04" {
        return ".bmod (ZIP package)".to_string();
    }
    if &header[0..3] == b"CWS" {
        // shortcut: CWS-compressed .bmod metadata preview skipped in launcher without flate2; runtime parses full CWS
        return ".bmod (compressed SWF)".to_string();
    }
    if &header[0..3] != b"FWS" {
        return ".bmod (unknown container)".to_string();
    }
    let nbits = (header[8] >> 3) as usize;
    let rect_bytes = (5 + 4 * nbits).div_ceil(8);
    // Header already consumed byte 0 of RECT (byte 8); skip remaining rect bytes + 4-byte frame rate/count
    let skip_after_hdr = rect_bytes.saturating_sub(1) + 4;
    if reader
        .seek(SeekFrom::Current(skip_after_hdr as i64))
        .is_err()
    {
        return ".bmod".to_string();
    }
    let mut pos: u64 = 9 + skip_after_hdr as u64;
    const MAX_META_BYTES: usize = 2 * 1024 * 1024;
    while pos + 2 <= file_len {
        let mut tc_buf = [0u8; 2];
        if reader.read_exact(&mut tc_buf).is_err() {
            break;
        }
        pos += 2;
        let tc = u16::from_le_bytes(tc_buf);
        let tag_type = tc >> 6;
        let mut tag_len = (tc & 0x3F) as u64;
        if tag_len == 0x3F {
            if pos + 4 > file_len {
                break;
            }
            let mut len_buf = [0u8; 4];
            if reader.read_exact(&mut len_buf).is_err() {
                break;
            }
            pos += 4;
            tag_len = u32::from_le_bytes(len_buf) as u64;
        }
        if pos.saturating_add(tag_len) > file_len {
            break;
        }
        if tag_type == 77 && (tag_len as usize) <= MAX_META_BYTES {
            let mut raw = vec![0u8; tag_len as usize];
            if reader.read_exact(&mut raw).is_err() {
                break;
            }
            let trimmed = raw
                .iter()
                .rposition(|&b| b != 0)
                .map(|i| &raw[..=i])
                .unwrap_or(&[]);
            if let Ok(val) = serde_json::from_slice::<serde_json::Value>(trimmed) {
                let mut swf_count = 0usize;
                let mut sym_count = 0usize;
                if let Some(swfs) = val.get("swfs").and_then(|v| v.as_object()) {
                    swf_count = swfs.len();
                    for entry in swfs.values() {
                        if let Some(arr) = entry.get("sprites").and_then(|v| v.as_array()) {
                            sym_count += arr.len();
                        }
                    }
                }
                let file_count = val
                    .get("files")
                    .and_then(|v| v.as_object())
                    .map(|m| m.len())
                    .unwrap_or(0);
                let mut parts = Vec::new();
                if swf_count > 0 {
                    parts.push(format!("{sym_count} symbols in {swf_count} SWF"));
                }
                if file_count > 0 {
                    parts.push(format!("{file_count} files"));
                }
                let meta_name = val.get("name").and_then(|v| v.as_str()).unwrap_or("");
                let detail = if parts.is_empty() {
                    "empty".to_string()
                } else {
                    parts.join(", ")
                };
                return if !meta_name.is_empty() {
                    format!(".bmod · {meta_name} ({detail})")
                } else {
                    format!(".bmod ({detail})")
                };
            }
        } else {
            if tag_type == 0 {
                break;
            }
            if reader.seek(SeekFrom::Current(tag_len as i64)).is_err() {
                break;
            }
        }
        if tag_type == 0 {
            break;
        }
        pos += tag_len;
    }
    ".bmod".to_string()
}

fn scan_mod_dir(dir: &Path) -> (usize, String) {
    let mut file_count = 0usize;
    let mut bmods = Vec::new();
    let mut swfs = 0usize;
    let mut stack = vec![dir.to_path_buf()];
    while let Some(d) = stack.pop() {
        if let Ok(rd) = fs::read_dir(&d) {
            for entry in rd.flatten() {
                let p = entry.path();
                if p.is_dir() {
                    stack.push(p);
                } else {
                    file_count += 1;
                    if let Some(ext) = p.extension().and_then(|e| e.to_str()) {
                        if ext.eq_ignore_ascii_case("bmod") {
                            bmods.push(p);
                        } else if ext.eq_ignore_ascii_case("swf") {
                            swfs += 1;
                        }
                    }
                }
            }
        }
    }
    if bmods.len() == 1 && file_count == 1 {
        return (1, summarize_bmod(&bmods[0]));
    }
    let mut parts = vec![format!("{file_count} files")];
    if !bmods.is_empty() {
        parts.push(format!("{} .bmod", bmods.len()));
    }
    if swfs > 0 {
        parts.push(format!("{swfs} SWF"));
    }
    (file_count, parts.join(" · "))
}

const EXTRACT_MOD_ARCHIVE_PY: &str = r#"
import os, pathlib, platform, shutil, subprocess, sys, tempfile, zipfile

archive_path = pathlib.Path(sys.argv[1])
mods_root = pathlib.Path(sys.argv[2])
GAME_DIRS = {"mapart", "images", "bones", "audio", "anims", "fontdata", "backgrounds", "thumbnails", "cupbackgrounds"}
IGNORED_DOCS = {"readme.txt", "readme.md", "license.txt", "license", "thumbs.db", "desktop.ini"}

SHELL_META = set("&|^%<>")

def validate_mod_name(name: str):
    if not name or name in (".", "..") or any(ch in SHELL_META or ch in "/\\:" for ch in name):
        raise ValueError(f"Unsafe characters in mod name: {name}")

def clean_parts(name: str):
    norm = name.replace("\\", "/")
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        raise ValueError(f"Unsafe absolute path in archive: {name}")
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal in archive: {name}")
    if any(ch in SHELL_META for p in parts for ch in p):
        raise ValueError(f"Unsafe shell metacharacter in archive path: {name}")
    if not parts or parts[0] == "__MACOSX" or parts[-1] == ".DS_Store" or parts[-1].startswith("._"):
        return None
    return parts

def find_rar_tool():
    candidates = []
    if platform.system() == "Windows":
        candidates.extend([
            ("unrar", shutil.which("unrar") or shutil.which("UnRAR")),
            ("unrar", r"C:\Program Files\WinRAR\UnRAR.exe"),
            ("unrar", r"C:\Program Files (x86)\WinRAR\UnRAR.exe"),
            ("7z", shutil.which("7z")),
            ("7z", r"C:\Program Files\7-Zip\7z.exe"),
            ("7z", r"C:\Program Files (x86)\7-Zip\7z.exe"),
            ("bsdtar", shutil.which("tar")),
        ])
    else:
        unar = shutil.which("unar")
        lsar = shutil.which("lsar")
        candidates.extend([
            ("unrar", shutil.which("unrar")),
            ("7z", shutil.which("7z") or shutil.which("7zz")),
            ("bsdtar", shutil.which("bsdtar")),
            ("unar", unar if lsar else None),
        ])
        if platform.system() == "Darwin":
            candidates.append(("bsdtar", shutil.which("tar")))
    for kind, exe in candidates:
        if exe and pathlib.Path(exe).is_file():
            return kind, exe
    raise RuntimeError("No RAR extractor found (install unrar, 7z, or bsdtar/libarchive)")

def validate_rar_entries(kind: str, exe: str, rar_path: pathlib.Path):
    if kind == "unrar":
        r = subprocess.run([exe, "lb", "--", str(rar_path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"unrar failed (exit {r.returncode})")
        names = [line.strip() for line in r.stdout.splitlines() if line.strip()]
    elif kind == "7z":
        r = subprocess.run([exe, "l", "-slt", "-ba", "--", str(rar_path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"7z failed (exit {r.returncode})")
        names = [line[7:].strip() for line in r.stdout.splitlines() if line.startswith("Path = ")]
    elif kind == "bsdtar":
        r = subprocess.run([exe, "-tf", str(rar_path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"bsdtar failed (exit {r.returncode})")
        names = [line.strip() for line in r.stdout.splitlines() if line.strip()]
    elif kind == "unar":
        lsar = shutil.which("lsar")
        if not lsar:
            raise RuntimeError("lsar is required to validate RAR archives before unar extraction")
        r = subprocess.run([lsar, "-j", "--", str(rar_path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"lsar failed (exit {r.returncode})")
        import json
        payload = json.loads(r.stdout)
        names = [
            entry.get("XADFileName", "")
            for entry in payload.get("lsarContents", [])
            if entry.get("XADFileName")
        ]
    else:
        raise RuntimeError(f"Unsupported RAR tool: {kind}")
    for n in names:
        clean_parts(n)

def extract_rar_to_stage(rar_path: pathlib.Path, stage: pathlib.Path):
    kind, exe = find_rar_tool()
    validate_rar_entries(kind, exe, rar_path)
    if kind == "unrar":
        cmd = [exe, "x", "-o+", "-inul", "-y", "--", str(rar_path), str(stage) + os.sep]
    elif kind == "7z":
        cmd = [exe, "x", "-y", f"-o{stage}", "--", str(rar_path)]
    elif kind == "bsdtar":
        cmd = [exe, "-xf", str(rar_path), "-C", str(stage)]
    else:
        cmd = [exe, "-f", "-D", "-o", str(stage), str(rar_path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or f"{kind} extract failed (exit {r.returncode})")

def extract_zip_to_stage(zip_path: pathlib.Path, stage: pathlib.Path):
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = clean_parts(info.filename)
            if parts is None:
                continue
            out_path = stage.joinpath(*parts)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(out_path, "wb") as out:
                shutil.copyfileobj(src, out)

mods_root.mkdir(parents=True, exist_ok=True)
stage = pathlib.Path(tempfile.mkdtemp(prefix=".stage-", dir=mods_root))
tmp = None
try:
    if archive_path.suffix.lower() == ".rar":
        extract_rar_to_stage(archive_path, stage)
    else:
        extract_zip_to_stage(archive_path, stage)

    stage_res = stage.resolve()
    files = []
    for p in sorted(stage.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"Refusing symlink in archive: {p.relative_to(stage)}")
        if p.is_dir():
            continue
        if not p.resolve().is_relative_to(stage_res):
            raise ValueError(f"Path escape in archive: {p}")
        parts = clean_parts(p.relative_to(stage).as_posix())
        if parts is None:
            continue
        files.append((p, parts))

    if not files:
        raise ValueError("Archive contains no mod files")

    top_names = {parts[0] for _, parts in files}
    all_nested = all(len(parts) > 1 for _, parts in files)
    non_doc = [(p, parts) for p, parts in files if parts[-1].lower() not in IGNORED_DOCS]

    # Single .bmod at archive root -> place directly into build/mods/<name>.bmod
    if len(non_doc) == 1 and len(non_doc[0][1]) == 1 and non_doc[0][1][0].lower().endswith(".bmod"):
        src_p, parts = non_doc[0]
        mod_name = parts[0]
        validate_mod_name(mod_name)
        dst = mods_root / mod_name
        shutil.copy2(src_p, dst)
        print(mod_name)
        raise SystemExit(0)

    # Single top-level wrapper folder (not a game asset root like mapArt/images/bones) -> unwrap
    if len(top_names) == 1 and all_nested:
        sole = next(iter(top_names))
        if sole.lower() not in GAME_DIRS:
            mod_name = sole
            rel_files = [(p, parts[1:]) for p, parts in files]
        else:
            mod_name = archive_path.stem
            rel_files = files
    else:
        mod_name = archive_path.stem
        rel_files = files

    validate_mod_name(mod_name)

    tmp = pathlib.Path(tempfile.mkdtemp(prefix=".import-", dir=mods_root))
    for src_p, parts in rel_files:
        out_path = tmp.joinpath(*parts)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_p), str(out_path))

    target = mods_root / mod_name
    if target.exists() or target.is_symlink():
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()
    tmp.rename(target)
    tmp = None
    print(mod_name)
finally:
    shutil.rmtree(stage, ignore_errors=True)
    if tmp is not None:
        shutil.rmtree(tmp, ignore_errors=True)
"#;

fn validate_mod_name(name: &str) -> Result<(), String> {
    if name.is_empty()
        || name == "."
        || name == ".."
        || name
            .chars()
            .any(|c| matches!(c, '&' | '|' | '^' | '%' | '<' | '>' | '/' | '\\' | ':'))
    {
        return Err(format!("Unsafe characters in mod name: {name}"));
    }
    Ok(())
}

pub fn install_mod_archive(
    root: &Path,
    archive: &Path,
    python_cmd: &str,
) -> Result<String, String> {
    if !archive.is_file() {
        return Err(format!(
            "Selected mod file does not exist: {}",
            archive.display()
        ));
    }
    let mods_root = root.join("build/mods");
    fs::create_dir_all(&mods_root).map_err(|e| format!("Failed to create build/mods: {e}"))?;

    let ext = archive
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.to_ascii_lowercase())
        .unwrap_or_default();

    match ext.as_str() {
        "zip" | "rar" => {
            let py = crate::runner::resolve_python(python_cmd);
            let output = std::process::Command::new(&py)
                .args(["-c", EXTRACT_MOD_ARCHIVE_PY])
                .arg(archive)
                .arg(&mods_root)
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8")
                .output()
                .map_err(|e| format!("Failed to run Python ({py}) to extract archive: {e}"))?;
            if !output.status.success() {
                let err = String::from_utf8_lossy(&output.stderr).trim().to_string();
                return Err(if err.is_empty() {
                    format!(
                        "Archive extraction failed (exit {:?})",
                        output.status.code()
                    )
                } else {
                    err.lines().last().unwrap_or(&err).to_string()
                });
            }
            let name = String::from_utf8_lossy(&output.stdout).trim().to_string();
            Ok(if name.is_empty() {
                archive
                    .file_stem()
                    .map(|s| s.to_string_lossy().to_string())
                    .unwrap_or_else(|| "mod".to_string())
            } else {
                name
            })
        }
        "bmod" => {
            let file_name = archive
                .file_name()
                .ok_or_else(|| "Invalid .bmod file name".to_string())?
                .to_string_lossy()
                .to_string();
            validate_mod_name(&file_name)?;
            let dst = mods_root.join(&file_name);
            fs::copy(archive, &dst).map_err(|e| format!("Failed to copy .bmod: {e}"))?;
            Ok(file_name)
        }
        "swf" => {
            let file_name = archive
                .file_name()
                .ok_or_else(|| "Invalid .swf file name".to_string())?
                .to_string_lossy()
                .to_string();
            let stem = archive
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| "swf-mod".to_string());
            validate_mod_name(&file_name)?;
            validate_mod_name(&stem)?;
            let dir = mods_root.join(&stem);
            fs::create_dir_all(&dir).map_err(|e| format!("Failed to create mod folder: {e}"))?;
            fs::copy(archive, dir.join(&file_name))
                .map_err(|e| format!("Failed to copy .swf: {e}"))?;
            Ok(stem)
        }
        _ => Err(format!(
            "Unsupported mod file '{}' (expected .zip, .rar, .bmod, or .swf)",
            archive.display()
        )),
    }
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
        cfg.linux.prefer_dedicated_gpu = false;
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
        assert!(
            parsed.linux.prefer_dedicated_gpu,
            "configs saved before the hybrid-GPU fix keep it on"
        );
        let older_linux = legacy.replace(
            "\"extraArgs\":[]",
            "\"extraArgs\":[],\"linux\":{\"sdlVideoDriver\":\"x11\",\"gamemode\":true}",
        );
        let parsed_linux: DopamineConfig =
            serde_json::from_str(&older_linux).expect("parse older linux section");
        assert_eq!(parsed_linux.linux.sdl_video_driver, "x11");
        assert!(parsed_linux.linux.prefer_dedicated_gpu);
        assert_eq!(parsed.effective_online_mode(), "official");

        let legacy_off = legacy.replace("\"offlineMode\":false", "\"offlineMode\":true");
        let parsed_off: DopamineConfig =
            serde_json::from_str(&legacy_off).expect("parse legacy offline");
        assert_eq!(parsed_off.effective_online_mode(), "offline");

        let mut p2p = parsed.clone();
        p2p.set_online_mode("p2p");
        assert_eq!(p2p.effective_online_mode(), "p2p");
        assert!(!p2p.offline_mode);
        let roundtrip: DopamineConfig =
            serde_json::from_str(&serde_json::to_string(&p2p).unwrap()).unwrap();
        assert_eq!(roundtrip.effective_online_mode(), "p2p");
        assert!(!parsed.macos.metal_hud);
        assert_eq!(parsed.windows.gc_thread_priority, "normal");
        assert!(
            !parsed.telemetry_opt_in,
            "telemetry must default to opt-out"
        );

        let mut opted_in = parsed.clone();
        opted_in.telemetry_opt_in = true;
        let rt: DopamineConfig =
            serde_json::from_str(&serde_json::to_string(&opted_in).unwrap()).unwrap();
        assert!(rt.telemetry_opt_in);
    }

    #[test]
    fn apply_telemetry_opt_in_writes_config_and_preserves_existing_fields() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_telemetry_opt_in_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);

        // Fresh install default-off
        apply_telemetry_opt_in(&base, "opengl", "async-helper", false).expect("write default off");
        let loaded = load_config(&base, "opengl", "async-helper");
        assert!(!loaded.telemetry_opt_in);
        assert_eq!(loaded.renderer, "opengl");
        assert_eq!(loaded.audio_mode, "async-helper");

        // Customize an existing setting, then opt in during reinstall: existing fields must survive
        let mut custom = loaded;
        custom.fps_cap = 240;
        save_config(&base, &custom).expect("save custom");
        apply_telemetry_opt_in(&base, "opengl", "async-helper", true).expect("opt in");
        let after = load_config(&base, "opengl", "async-helper");
        assert!(after.telemetry_opt_in);
        assert_eq!(after.fps_cap, 240);

        // Explicit opt-out persists false back to disk
        apply_telemetry_opt_in(&base, "opengl", "async-helper", false).expect("opt out");
        let raw = fs::read_to_string(base.join("build/dopamine-config.json")).expect("read raw");
        assert!(raw.contains("\"telemetryOptIn\": false"));
        assert!(!load_config(&base, "opengl", "async-helper").telemetry_opt_in);

        let _ = fs::remove_dir_all(&base);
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
        let base = std::env::temp_dir().join(format!("dopamine_mod_test_{}", std::process::id()));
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
            summary: "1 files".to_string(),
        };
        set_mod_enabled(&base, &entry, true).expect("enable mod");
        assert!(base.join("build/mods-active/test-mod/marker.txt").is_file());

        set_mod_enabled(&base, &entry, false).expect("disable mod");
        assert!(!base.join("build/mods-active/test-mod").exists());
        assert!(marker.is_file(), "source mod files must remain intact");

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn scan_and_toggle_top_level_bmod_with_metadata() {
        let base = std::env::temp_dir().join(format!("dopamine_bmod_test_{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        let mods_dir = base.join("build/mods");
        fs::create_dir_all(&mods_dir).expect("create mods dir");

        // Build minimal valid FWS .bmod containing tag 77 (Metadata JSON) + tag 0 (End).
        let meta = br#"{"formatVersion":2,"name":"TestSpear","swfs":{"Bones_Roboengineer.swf":{"sprites":["a_SwooshSpAttackSidea","a_SwooshSpAttackSideb"]}},"files":{"5":"BG_DemonIsland.jpg"}}"#;
        let mut body = vec![0u8, 0, 24, 1, 0]; // 1-byte RECT + 24fps + 1 frame
                                               // Tag 77 (long header: (77 << 6) | 0x3F = 0x137F)
        let tag_hdr: u16 = (77 << 6) | 0x3F;
        body.extend_from_slice(&tag_hdr.to_le_bytes());
        body.extend_from_slice(&(meta.len() as u32).to_le_bytes());
        body.extend_from_slice(meta);
        body.extend_from_slice(&0u16.to_le_bytes()); // End tag
        let total_len = (8 + body.len()) as u32;
        let mut swf = b"FWS\x0f".to_vec();
        swf.extend_from_slice(&total_len.to_le_bytes());
        swf.extend_from_slice(&body);

        let bmod_path = mods_dir.join("TestSpear.bmod");
        fs::write(&bmod_path, &swf).expect("write bmod");

        let found = scan_mods(&base);
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].name, "TestSpear.bmod");
        assert!(!found[0].enabled);
        assert!(
            found[0].summary.contains("TestSpear"),
            "summary was: {}",
            found[0].summary
        );
        assert!(
            found[0].summary.contains("2 symbols in 1 SWF"),
            "summary was: {}",
            found[0].summary
        );
        assert!(
            found[0].summary.contains("1 files"),
            "summary was: {}",
            found[0].summary
        );

        set_mod_enabled(&base, &found[0], true).expect("enable bmod");
        assert!(base.join("build/mods-active/TestSpear.bmod").is_file());
        let found_after = scan_mods(&base);
        assert!(found_after[0].enabled);

        set_mod_enabled(&base, &found_after[0], false).expect("disable bmod");
        assert!(!base.join("build/mods-active/TestSpear.bmod").exists());
        assert!(bmod_path.is_file(), "source .bmod must remain intact");

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn install_mod_archive_extracts_zip_layouts_and_blocks_traversal() {
        let base =
            std::env::temp_dir().join(format!("dopamine_mod_import_test_{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).expect("create temp base");

        let py = crate::runner::resolve_python(if cfg!(windows) { "python" } else { "python3" });
        let make_zip = |zip_path: &Path, entries: &[(&str, &[u8])]| {
            let mut script =
                String::from("import sys, zipfile\nwith zipfile.ZipFile(sys.argv[1], 'w') as z:\n");
            for (name, data) in entries {
                let hex: String = data.iter().map(|b| format!("{b:02x}")).collect();
                script.push_str(&format!(
                    "    z.writestr({name:?}, bytes.fromhex('{hex}'))\n"
                ));
            }
            let st = std::process::Command::new(&py)
                .args(["-c", &script])
                .arg(zip_path)
                .status()
                .expect("run python zipfile builder");
            assert!(st.success(), "failed building test zip");
        };

        // 1. Single wrapper folder + __MACOSX noise -> unwrapped cleanly into build/mods/<Wrapper>/
        let z1 = base.join("wrapped.zip");
        make_zip(
            &z1,
            &[
                (
                    "SakuraMap/mapArt/Backgrounds/BG_DemonIsland.jpg",
                    b"jpg-data",
                ),
                ("__MACOSX/SakuraMap/._BG_DemonIsland.jpg", b"junk"),
            ],
        );
        let n1 = install_mod_archive(&base, &z1, &py).expect("install wrapped zip");
        assert_eq!(n1, "SakuraMap");
        assert!(base
            .join("build/mods/SakuraMap/mapArt/Backgrounds/BG_DemonIsland.jpg")
            .is_file());
        assert!(!base.join("build/mods/SakuraMap/__MACOSX").exists());

        // 2. Game asset folder directly at ZIP root -> kept under build/mods/<zip_stem>/mapArt/...
        let z2 = base.join("FlatMapMod.zip");
        make_zip(
            &z2,
            &[("mapArt/DemonIsland/Platform_Demon8.png", b"png-data")],
        );
        let n2 = install_mod_archive(&base, &z2, &py).expect("install game-dir zip");
        assert_eq!(n2, "FlatMapMod");
        assert!(base
            .join("build/mods/FlatMapMod/mapArt/DemonIsland/Platform_Demon8.png")
            .is_file());

        // 2b. MapArt subfolder (Backgrounds/) directly at ZIP root -> not unwrapped as mod name
        let z2b = base.join("DemonBGOnly.zip");
        make_zip(&z2b, &[("Backgrounds/BG_DemonIsland.jpg", b"bg-data")]);
        let n2b = install_mod_archive(&base, &z2b, &py).expect("install backgrounds-only zip");
        assert_eq!(n2b, "DemonBGOnly");
        assert!(base
            .join("build/mods/DemonBGOnly/Backgrounds/BG_DemonIsland.jpg")
            .is_file());

        // 3. Single .bmod at ZIP root -> placed directly in build/mods/RedSpear.bmod
        let z3 = base.join("spear_pack.zip");
        make_zip(
            &z3,
            &[
                ("RedSpear.bmod", b"FWS\x0f\x08\x00\x00\x00"),
                ("Readme.txt", b"hi"),
            ],
        );
        let n3 = install_mod_archive(&base, &z3, &py).expect("install bmod zip");
        assert_eq!(n3, "RedSpear.bmod");
        assert!(base.join("build/mods/RedSpear.bmod").is_file());

        // 4. Zip Slip traversal entry -> rejected with nothing written outside
        let z_bad = base.join("evil.zip");
        make_zip(&z_bad, &[("../escaped.txt", b"pwned")]);
        let err = install_mod_archive(&base, &z_bad, &py).expect_err("must reject traversal");
        assert!(
            err.to_lowercase().contains("traversal"),
            "unexpected err: {err}"
        );
        assert!(!base.join("build/escaped.txt").exists());

        // 5. Direct .swf copy -> build/mods/<stem>/<file>.swf
        let direct_swf = base.join("SFX_1.swf");
        fs::write(&direct_swf, b"FWS\x0f\x08\x00\x00\x00").expect("write swf");
        let n5 = install_mod_archive(&base, &direct_swf, &py).expect("install direct swf");
        assert_eq!(n5, "SFX_1");
        assert!(base.join("build/mods/SFX_1/SFX_1.swf").is_file());

        // 6. .rar archive extraction + traversal rejection (when a RAR tool is available on host)
        let make_rar = |rar_path: &Path, name: &str, data: &[u8]| {
            let hex: String = data.iter().map(|b| format!("{b:02x}")).collect();
            let script = format!(
                concat!(
                    "import struct, sys, zlib\n",
                    "name = {name:?}.encode('utf-8')\n",
                    "data = bytes.fromhex('{hex}')\n",
                    "out = bytearray(b'Rar!\\x1a\\x07\\x00')\n",
                    "hdr = struct.pack('<BHHHI', 0x73, 0, 13, 0, 0)\n",
                    "out += struct.pack('<H', zlib.crc32(hdr) & 0xFFFF) + hdr\n",
                    "hsize = 7 + 25 + len(name)\n",
                    "body = struct.pack('<BHHIIBIIBBHI', 0x74, 0x8000, hsize, len(data), len(data), 3, zlib.crc32(data) & 0xFFFFFFFF, 0, 20, 0x30, len(name), 0o100644) + name\n",
                    "out += struct.pack('<H', zlib.crc32(body) & 0xFFFF) + body + data\n",
                    "end = struct.pack('<BHH', 0x7b, 0x4000, 7)\n",
                    "out += struct.pack('<H', zlib.crc32(end) & 0xFFFF) + end\n",
                    "open(sys.argv[1], 'wb').write(out)\n",
                ),
                name = name,
                hex = hex,
            );
            let st = std::process::Command::new(&py)
                .args(["-c", &script])
                .arg(rar_path)
                .status()
                .expect("run python rar4 builder");
            assert!(st.success(), "failed building test rar");
        };
        let r1 = base.join("wrapped.rar");
        make_rar(
            &r1,
            "RarSakura/mapArt/Backgrounds/BG_DemonIsland.jpg",
            b"rar-jpg",
        );
        match install_mod_archive(&base, &r1, &py) {
            Ok(name) => {
                assert_eq!(name, "RarSakura");
                assert_eq!(
                    fs::read(
                        base.join("build/mods/RarSakura/mapArt/Backgrounds/BG_DemonIsland.jpg")
                    )
                    .expect("read extracted rar file"),
                    b"rar-jpg"
                );
                let r_bad = base.join("evil.rar");
                make_rar(&r_bad, "../escaped_rar.txt", b"pwned");
                let err =
                    install_mod_archive(&base, &r_bad, &py).expect_err("must reject rar traversal");
                assert!(
                    err.to_lowercase().contains("traversal"),
                    "unexpected rar err: {err}"
                );
                assert!(!base.join("build/escaped_rar.txt").exists());
            }
            Err(e) if e.contains("No RAR extractor found") => {
                // Host has no unrar/7z/bsdtar installed; error message verified.
            }
            Err(e) => panic!("unexpected rar install error: {e}"),
        }

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn workspace_root_discovers_macos_app_resources_and_env_override() {
        let base =
            std::env::temp_dir().join(format!("dopamine_ws_root_test_{}", std::process::id()));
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
                std::slice::from_ref(&app)
            ),
            res
        );

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn parse_steam_library_vdf_handles_unix_windows_escapes_and_dedups() {
        let vdf = r#"
"libraryfolders"
{
    "0"
    {
        "path"        "/Users/test/Library/Application Support/Steam"
        "label"       "Primary"
    }
    "1"
    {
        "PATH"        "D:\\SteamLibrary"
    }
    "2"
    {
        "path"        "/Users/test/Library/Application Support/Steam"
    }
    "3"
    {
        "path"        ""
    }
}
"#;
        let libs = parse_steam_library_vdf(vdf);
        assert_eq!(
            libs,
            vec![
                PathBuf::from("/Users/test/Library/Application Support/Steam"),
                PathBuf::from(r"D:\SteamLibrary"),
            ]
        );
    }

    #[test]
    fn install_mod_archive_rejects_shell_metacharacters() {
        let base =
            std::env::temp_dir().join(format!("dopamine_mod_meta_test_{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).expect("create temp root");
        let py = crate::runner::resolve_python("python3");

        let make_zip = |zip_path: &Path, entry_name: &str| {
            let script = format!(
                "import sys, zipfile\nwith zipfile.ZipFile(sys.argv[1], 'w') as z:\n    z.writestr({entry_name:?}, b'data')\n"
            );
            let st = std::process::Command::new(&py)
                .args(["-c", &script])
                .arg(zip_path)
                .status()
                .expect("run python zip builder");
            assert!(st.success(), "failed building test zip");
        };

        for bad_dir in [
            "mod&calc.exe",
            "mod|whoami",
            "mod%TEMP%",
            "mod^x",
            "mod<in",
            "mod>out",
        ] {
            let z = base.join("payload.zip");
            make_zip(&z, &format!("{bad_dir}/mapArt/bg.jpg"));
            let err = install_mod_archive(&base, &z, &py)
                .expect_err(&format!("must reject zip folder {bad_dir}"));
            assert!(
                err.to_lowercase().contains("metacharacter")
                    || err.to_lowercase().contains("unsafe"),
                "unexpected err for {bad_dir}: {err}"
            );
            assert!(!base.join("build/mods").join(bad_dir).exists());
        }

        // Reject metacharacters in direct .bmod / .swf names and validate_mod_name directly.
        let bad_bmod = base.join("evil&calc.bmod");
        fs::write(&bad_bmod, b"FWS\x0f\x08\x00\x00\x00").expect("write bad bmod");
        assert!(install_mod_archive(&base, &bad_bmod, &py).is_err());

        let bad_swf = base.join("evil%TEMP%.swf");
        fs::write(&bad_swf, b"FWS\x0f\x08\x00\x00\x00").expect("write bad swf");
        assert!(install_mod_archive(&base, &bad_swf, &py).is_err());

        assert!(validate_mod_name("CleanMod_1.0").is_ok());
        assert!(validate_mod_name("mod&calc").is_err());
        assert!(validate_mod_name("mod|pipe").is_err());
        assert!(validate_mod_name("mod%PATH%").is_err());

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn flatpak_detection_and_data_root_separation() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_flatpak_paths_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).expect("create temp base");

        let missing_info = base.join("no-flatpak-info");
        let present_info = base.join(".flatpak-info");
        fs::write(
            &present_info,
            b"[Application]\nname=io.github.dopamine_apostols.DopamineBH\n",
        )
        .expect("write flatpak-info");

        assert!(!is_flatpak_env(None, &missing_info));
        assert!(!is_flatpak_env(Some("   "), &missing_info));
        assert!(is_flatpak_env(
            Some("io.github.dopamine_apostols.DopamineBH"),
            &missing_info
        ));
        assert!(is_flatpak_env(None, &present_info));

        let app_root = PathBuf::from("/app/share/dopaminebh");
        let xdg = PathBuf::from("/home/user/.var/app/io.github.dopamine_apostols.DopamineBH/data");
        let home = PathBuf::from("/home/user");
        let custom = PathBuf::from("/tmp/custom-data");

        // Outside Flatpak -> data_root equals app_root.
        assert_eq!(
            resolve_data_root(&app_root, None, Some(&xdg), Some(&home), false),
            app_root
        );
        // Inside Flatpak with XDG_DATA_HOME -> $XDG_DATA_HOME/DopamineBH.
        assert_eq!(
            resolve_data_root(&app_root, None, Some(&xdg), Some(&home), true),
            xdg.join("DopamineBH")
        );
        // Inside Flatpak without XDG_DATA_HOME -> $HOME/.local/share/DopamineBH.
        assert_eq!(
            resolve_data_root(&app_root, None, None, Some(&home), true),
            home.join(".local/share/DopamineBH")
        );
        // Explicit DOPAMINE_DATA_DIR always wins.
        assert_eq!(
            resolve_data_root(&app_root, Some(&custom), Some(&xdg), Some(&home), true),
            custom
        );

        let _ = fs::remove_dir_all(&base);
    }
}
