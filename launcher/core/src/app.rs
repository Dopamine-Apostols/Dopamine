use crate::config::{
    discover_game_dir, find_data_root, find_workspace_root, install_mod_archive, is_flatpak,
    load_config, load_manifest, load_telemetry_if_changed, save_config, scan_mods, BuildManifest,
    DopamineConfig, ModEntry, TelemetrySnapshot,
};
use crate::platform::PlatformLauncher;
use crate::runner::{stream_command, TaskEvent, TaskRunner, WakeFn};
use crate::theme;
use crate::uninstaller::{resolve_uninstall_plan, UninstallPlan};
use crate::updater::{
    check_for_updates_in, cleanup_stale_old_binary, detect_installed_version_for,
    https_download_file, https_get_text, is_installer_asset_name, set_executable_0755,
    verify_downloaded_checksum, UpdateCheckResult,
};
use eframe::egui;
use std::collections::VecDeque;
use std::fs;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant, SystemTime};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Tab {
    Dashboard,
    Settings,
    Mods,
    Telemetry,
    Updates,
    Diagnostics,
}

pub struct StudioApp<P: PlatformLauncher> {
    pub(crate) platform: P,
    pub(crate) root: PathBuf,
    pub(crate) data_root: PathBuf,
    pub(crate) in_flatpak: bool,
    pub(crate) launcher_exe: Option<PathBuf>,
    pub(crate) game_dir: String,
    pub(crate) tab: Tab,
    pub(crate) cfg: DopamineConfig,
    pub(crate) saved_cfg: DopamineConfig,
    pub(crate) manifest: Option<BuildManifest>,
    pub(crate) cached_client_built: bool,
    pub(crate) telemetry: Option<TelemetrySnapshot>,
    pub(crate) telemetry_mtime: Option<SystemTime>,
    pub(crate) fps_history: VecDeque<f64>,
    pub(crate) p99_history: VecDeque<f64>,
    pub(crate) mods: Vec<ModEntry>,
    pub(crate) mod_import_rx: Option<Receiver<Result<Option<String>, String>>>,
    pub(crate) runner: TaskRunner,
    pub(crate) wake: Option<WakeFn>,
    pub(crate) progress: Option<(u32, u32, String)>,
    pub(crate) status_banner: String,
    pub(crate) logs: VecDeque<String>,
    pub(crate) last_refresh: Instant,
    pub(crate) extra_args_buf: String,
    pub(crate) installed_version: String,
    pub(crate) install_mode: String,
    pub(crate) update_check_rx: Option<Receiver<Result<UpdateCheckResult, String>>>,
    pub(crate) update_check: Option<UpdateCheckResult>,
    pub(crate) update_check_error: Option<String>,
    pub(crate) update_deps_opt: bool,
    pub(crate) update_rebuild_client_opt: bool,
    pub(crate) update_ready_to_restart: bool,
    pub(crate) active_is_update: bool,
    pub(crate) uninstall_plan: UninstallPlan,
    pub(crate) uninstall_confirm_open: bool,
    pub(crate) uninstall_purge_data: bool,
    pub(crate) uninstall_error: Option<String>,
}

impl<P: PlatformLauncher> StudioApp<P> {
    pub fn new(platform: P) -> Self {
        let root = find_workspace_root();
        let in_flatpak = is_flatpak();
        let data_root = find_data_root(&root);
        let launcher_exe = std::env::current_exe().ok();
        if !in_flatpak {
            if let Some(ref exe) = launcher_exe {
                cleanup_stale_old_binary(exe);
            }
        }
        let mut cfg = load_config(
            &data_root,
            platform.default_renderer(),
            platform.default_audio_mode(),
        );
        cfg.clamp_to_supported(
            platform.supported_renderers(),
            platform.default_renderer(),
            platform.supported_audio_modes(),
            platform.default_audio_mode(),
        );
        let saved_cfg = cfg.clone();
        let extra_args_buf = cfg.extra_args.join(" ");
        let game_dir = discover_game_dir(platform.steam_game_candidates())
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_default();
        let manifest = load_manifest(&data_root);
        let cached_client_built = data_root
            .join("build/client")
            .join(platform.client_binary_name())
            .is_file();
        let mut telemetry_mtime = None;
        let telemetry = load_telemetry_if_changed(&data_root, &mut telemetry_mtime);
        let mods = scan_mods(&data_root);
        let (installed_version, install_mode) =
            detect_installed_version_for(&root, &data_root, in_flatpak);
        let uninstall_plan = resolve_uninstall_plan(platform.os_id(), &root, in_flatpak);

        Self {
            platform,
            root,
            data_root,
            in_flatpak,
            launcher_exe,
            game_dir,
            tab: Tab::Dashboard,
            cfg,
            saved_cfg,
            manifest,
            cached_client_built,
            telemetry,
            telemetry_mtime,
            fps_history: VecDeque::with_capacity(120),
            p99_history: VecDeque::with_capacity(120),
            mods,
            mod_import_rx: None,
            runner: TaskRunner::new(),
            wake: None,
            progress: None,
            status_banner: "Ready".to_string(),
            logs: VecDeque::with_capacity(600),
            last_refresh: Instant::now(),
            extra_args_buf,
            installed_version,
            install_mode,
            update_check_rx: None,
            update_check: None,
            update_check_error: None,
            update_deps_opt: true,
            update_rebuild_client_opt: false,
            update_ready_to_restart: false,
            active_is_update: false,
            uninstall_plan,
            uninstall_confirm_open: false,
            uninstall_purge_data: false,
            uninstall_error: None,
        }
    }

    pub(crate) fn push_log(&mut self, line: String) {
        if self.logs.len() >= 600 {
            self.logs.pop_front();
        }
        self.logs.push_back(line);
    }

    fn ingest_telemetry(&mut self, snap: TelemetrySnapshot) {
        if snap.fps > 0.0 {
            if self.fps_history.len() >= 120 {
                self.fps_history.pop_front();
            }
            self.fps_history.push_back(snap.fps);
        }
        if snap.p99_ms > 0.0 {
            if self.p99_history.len() >= 120 {
                self.p99_history.pop_front();
            }
            self.p99_history.push_back(snap.p99_ms);
        }
        self.telemetry = Some(snap);
    }

    pub(crate) fn refresh_telemetry_only(&mut self) {
        if let Some(snap) = load_telemetry_if_changed(&self.data_root, &mut self.telemetry_mtime) {
            self.ingest_telemetry(snap);
        }
    }

    pub(crate) fn refresh_disk_state(&mut self) {
        self.manifest = load_manifest(&self.data_root);
        self.cached_client_built = self
            .data_root
            .join("build/client")
            .join(self.platform.client_binary_name())
            .is_file();
        self.telemetry_mtime = None;
        self.refresh_telemetry_only();
        self.mods = scan_mods(&self.data_root);
        let (ver, mode) =
            detect_installed_version_for(&self.root, &self.data_root, self.in_flatpak);
        self.installed_version = ver;
        self.install_mode = mode;
        self.uninstall_plan =
            resolve_uninstall_plan(self.platform.os_id(), &self.root, self.in_flatpak);
    }

    fn sync_extra_args(&mut self) {
        self.cfg.extra_args = self
            .extra_args_buf
            .split_whitespace()
            .map(|s| s.to_string())
            .collect();
    }

    pub(crate) fn has_unsaved_changes(&self) -> bool {
        !self
            .cfg
            .matches_with_extra_args(&self.saved_cfg, &self.extra_args_buf)
    }

    pub(crate) fn persist_config(&mut self) {
        self.sync_extra_args();
        match save_config(&self.data_root, &self.cfg) {
            Ok(()) => {
                self.saved_cfg = self.cfg.clone();
                self.status_banner = "Configuration saved".to_string();
            }
            Err(e) => self.status_banner = format!("Config save error: {e}"),
        }
    }

    pub(crate) fn run_action(&mut self, label: &str, mut args: Vec<String>) {
        self.persist_config();
        if !self.game_dir.trim().is_empty()
            && matches!(
                args.first().map(|s| s.as_str()),
                Some("build" | "run" | "bench" | "doctor")
            )
        {
            args.push("--game".to_string());
            args.push(self.game_dir.trim().to_string());
        }
        self.progress = None;
        self.status_banner = format!("Running {label}...");
        self.runner.start_python_in(
            self.platform.python_command(),
            self.root.clone(),
            self.data_root.clone(),
            label,
            args,
        );
    }

    pub(crate) fn client_built(&self) -> bool {
        self.cached_client_built
    }

    pub(crate) fn start_mod_import(&mut self) {
        if self.mod_import_rx.is_some() {
            return;
        }
        let picker = self.platform.mod_archive_picker();
        let data_root = self.data_root.clone();
        let py_cmd = self.platform.python_command().to_string();
        let wake = self.wake.clone();
        let (tx, rx) = mpsc::channel();
        self.mod_import_rx = Some(rx);
        self.status_banner = "Select a mod archive (.zip, .rar, .bmod, or .swf)...".to_string();
        thread::spawn(move || {
            let res = match picker() {
                Ok(Some(path)) => install_mod_archive(&data_root, &path, &py_cmd).map(Some),
                Ok(None) => Ok(None),
                Err(e) => Err(e),
            };
            let _ = tx.send(res);
            if let Some(w) = wake {
                w();
            }
        });
    }

    pub(crate) fn start_update_check(&mut self) {
        if self.update_check_rx.is_some() {
            return;
        }
        self.update_check_error = None;
        self.status_banner = "Checking GitHub Releases for updates...".to_string();
        let root = self.root.clone();
        let data_root = self.data_root.clone();
        let in_flatpak = self.in_flatpak;
        let asset_name = self.platform.updater_asset_name();
        let wake = self.wake.clone();
        let (tx, rx) = mpsc::channel();
        self.update_check_rx = Some(rx);
        thread::spawn(move || {
            let _ = tx.send(check_for_updates_in(
                &root,
                &data_root,
                in_flatpak,
                &asset_name,
            ));
            if let Some(w) = wake {
                w();
            }
        });
    }

    pub(crate) fn start_updater_run(&mut self, check: UpdateCheckResult) {
        if self.in_flatpak {
            self.status_banner = "Self-update is disabled inside Flatpak. Install the latest .flatpak bundle from GitHub Releases or run `flatpak update`.".to_string();
            return;
        }
        if self.runner.is_busy() {
            return;
        }
        let Some(asset) = check.updater_asset.clone() else {
            self.status_banner = format!(
                "Release {} does not contain {}",
                check.latest_tag, check.expected_asset_name
            );
            return;
        };
        if is_installer_asset_name(&asset.name) {
            self.status_banner = format!(
                "Refused to download installer asset {}; expected updater binary",
                asset.name
            );
            return;
        }

        self.persist_config();
        self.progress = None;
        self.update_ready_to_restart = false;
        self.active_is_update = true;
        self.status_banner = format!("Downloading {} ({})...", asset.name, check.latest_tag);

        let root = self.root.clone();
        let launcher_exe = self.launcher_exe.clone();
        let game_dir = self.game_dir.trim().to_string();
        let update_deps = self.update_deps_opt;
        let rebuild_client = self.update_rebuild_client_opt;
        let checksums_asset = check.checksums_asset.clone();
        let latest_tag = check.latest_tag.clone();
        let repo = check.repo.clone();

        self.runner.start_task("Update", move |tx| {
            let updater_path = if let Ok(local_override) = std::env::var("DOPAMINE_UPDATER_BIN") {
                let p = PathBuf::from(local_override.trim());
                if p.is_file() {
                    let _ = tx.send(TaskEvent::Line(format!(
                        "Using local updater override: {}",
                        p.display()
                    )));
                    p
                } else {
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("DOPAMINE_UPDATER_BIN not found: {}", p.display()),
                    });
                    return;
                }
            } else {
                let dst = root.join("build").join("updater").join(&asset.name);
                let _ = tx.send(TaskEvent::Line(format!(
                    "Downloading updater binary {} from {} (skipping Setup installers)...",
                    asset.name, latest_tag
                )));
                match https_download_file(&asset.browser_download_url, &dst) {
                    Ok(sz) => {
                        let _ = tx.send(TaskEvent::Line(format!(
                            "Downloaded {} ({:.2} MB) -> {}",
                            asset.name,
                            sz as f64 / (1024.0 * 1024.0),
                            dst.display()
                        )));
                    }
                    Err(e) => {
                        let _ = tx.send(TaskEvent::Line(format!("[err] {e}")));
                        let _ = tx.send(TaskEvent::Finished {
                            ok: false,
                            summary: format!("Failed to download updater: {e}"),
                        });
                        return;
                    }
                }

                let sums_body = match checksums_asset {
                    Some(ref sums_asset) => match https_get_text(&sums_asset.browser_download_url, None) {
                        Ok(body) => Some(body),
                        Err(e) => {
                            let _ = fs::remove_file(&dst);
                            let msg = format!(
                                "Failed to fetch SHA256SUMS.txt ({e}); refusing to execute unverified {}",
                                asset.name
                            );
                            let _ = tx.send(TaskEvent::Line(format!("[err] {msg}")));
                            let _ = tx.send(TaskEvent::Finished {
                                ok: false,
                                summary: msg,
                            });
                            return;
                        }
                    },
                    None => None,
                };

                match verify_downloaded_checksum(sums_body.as_deref(), &asset.name, &dst) {
                    Ok(actual) => {
                        let _ = tx.send(TaskEvent::Line(format!(
                            "Verified SHA-256 ({}) [PASS]",
                            &actual[..16]
                        )));
                    }
                    Err(msg) => {
                        let _ = fs::remove_file(&dst);
                        let _ = tx.send(TaskEvent::Line(format!("[err] {msg}")));
                        let _ = tx.send(TaskEvent::Finished {
                            ok: false,
                            summary: msg,
                        });
                        return;
                    }
                }

                if let Err(e) = set_executable_0755(&dst) {
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("chmod +x failed on {}: {e}", dst.display()),
                    });
                    return;
                }
                dst
            };

            let mut args = vec![
                "--root".to_string(),
                root.to_string_lossy().to_string(),
                "--tag".to_string(),
                latest_tag.clone(),
                "--repo".to_string(),
                repo,
            ];
            if let Some(ref exe) = launcher_exe {
                args.push("--launcher-bin".to_string());
                args.push(exe.to_string_lossy().to_string());
            }
            if !update_deps {
                args.push("--skip-deps".to_string());
            }
            if rebuild_client {
                args.push("--rebuild-client".to_string());
                if !game_dir.is_empty() {
                    args.push("--game".to_string());
                    args.push(game_dir);
                }
            }

            match stream_command(&updater_path, &args, &root, &tx) {
                Ok(0) => {
                    let _ = tx.send(TaskEvent::Finished {
                        ok: true,
                        summary: format!(
                            "Update to {latest_tag} complete — click Restart DopamineBH Studio"
                        ),
                    });
                }
                Ok(code) => {
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("Updater exited with code {code}"),
                    });
                }
                Err(e) => {
                    let _ = tx.send(TaskEvent::Line(format!("[err] {e}")));
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("Updater failed to start: {e}"),
                    });
                }
            }
        });
    }

    pub(crate) fn restart_launcher(&self) -> Result<(), String> {
        let exe = self
            .launcher_exe
            .as_deref()
            .ok_or_else(|| "Could not determine current launcher executable path.".to_string())?;

        #[cfg(target_os = "macos")]
        {
            if let Some(app_bundle) = exe
                .parent()
                .and_then(|p| p.parent())
                .and_then(|p| p.parent())
            {
                if app_bundle.extension().and_then(|e| e.to_str()) == Some("app") {
                    Command::new("open")
                        .arg("-n")
                        .arg(app_bundle)
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .stderr(Stdio::null())
                        .spawn()
                        .map_err(|e| format!("failed to relaunch {}: {e}", app_bundle.display()))?;
                    return Ok(());
                }
            }
        }

        Command::new(exe)
            .current_dir(&self.root)
            .env("DOPAMINE_ROOT", &self.root)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("failed to relaunch {}: {e}", exe.display()))?;
        Ok(())
    }

    /// Keyboard shortcuts shown in the footer hints.
    fn handle_shortcuts(&mut self, ctx: &egui::Context) {
        if ctx.wants_keyboard_input() || ctx.memory(|m| m.any_popup_open()) {
            return;
        }
        let (back, overlay) = ctx.input(|i| {
            (
                i.key_pressed(egui::Key::Escape),
                i.key_pressed(egui::Key::F10),
            )
        });
        if self.uninstall_confirm_open {
            if back {
                self.uninstall_confirm_open = false;
                self.uninstall_error = None;
            }
            return;
        }
        if back && self.tab != Tab::Dashboard {
            self.tab = Tab::Dashboard;
        }
        if overlay {
            let next = match self.cfg.perf_overlay.as_str() {
                "off" => "compact",
                "compact" => "full",
                _ => "off",
            };
            self.cfg.perf_overlay = next.to_string();
            self.status_banner = format!("In-game overlay: {next} (saved on next launch)");
        }
    }
}

impl<P: PlatformLauncher + 'static> eframe::App for StudioApp<P> {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        if self.wake.is_none() {
            let repaint_ctx = ctx.clone();
            let wake: WakeFn = Arc::new(move || repaint_ctx.request_repaint());
            self.runner.set_wake(wake.clone());
            self.wake = Some(wake);
        }

        for ev in self.runner.poll() {
            match ev {
                TaskEvent::Line(l) => self.push_log(l),
                TaskEvent::Progress {
                    current,
                    total,
                    label,
                } => {
                    self.status_banner = format!("[{current}/{total}] {label}");
                    self.progress = Some((current, total, label));
                }
                TaskEvent::Finished { ok, summary } => {
                    self.status_banner = summary;
                    let was_update = self.active_is_update;
                    self.active_is_update = false;
                    if ok {
                        self.progress = None;
                        self.refresh_disk_state();
                        if was_update {
                            self.update_ready_to_restart = true;
                        }
                    }
                }
            }
        }

        if let Some(rx) = &self.update_check_rx {
            if let Ok(res) = rx.try_recv() {
                self.update_check_rx = None;
                match res {
                    Ok(info) => {
                        self.status_banner = if info.update_available {
                            format!(
                                "Update available: {} -> {}",
                                info.installed_version, info.latest_tag
                            )
                        } else {
                            format!("Up to date ({})", info.latest_tag)
                        };
                        self.update_check = Some(info);
                        self.update_check_error = None;
                    }
                    Err(e) => {
                        self.status_banner = format!("Update check failed: {e}");
                        self.update_check_error = Some(e);
                    }
                }
            }
        }

        if let Some(rx) = &self.mod_import_rx {
            if let Ok(res) = rx.try_recv() {
                self.mod_import_rx = None;
                match res {
                    Ok(Some(mod_name)) => {
                        self.mods = scan_mods(&self.data_root);
                        self.status_banner = format!("Added mod '{mod_name}' to build/mods/");
                    }
                    Ok(None) => {
                        self.status_banner = "Mod import canceled".to_string();
                    }
                    Err(e) => {
                        self.status_banner = format!("Add Mod error: {e}");
                    }
                }
            }
        }

        // Gate telemetry JSON reads strictly on window focus + mtime (zero background polling when unfocused/silent)
        let focused = ctx.input(|i| i.viewport().focused.unwrap_or(true));
        if focused
            && matches!(self.tab, Tab::Telemetry | Tab::Dashboard)
            && self.last_refresh.elapsed() >= Duration::from_secs(2)
        {
            self.last_refresh = Instant::now();
            self.refresh_telemetry_only();
        }
        if focused && matches!(self.tab, Tab::Telemetry | Tab::Dashboard) && self.runner.is_busy() {
            ctx.request_repaint_after(Duration::from_secs(2));
        }

        self.handle_shortcuts(ctx);
        self.render_shell(ctx);
    }
}

pub(crate) fn build_run_args(online_mode: &str, open_online_training: bool) -> Vec<String> {
    let mut args = vec!["run".to_string()];
    if open_online_training {
        // Offline mode disables Steam P2P, so promote to P2P Only (BMG servers remain blocked).
        if online_mode == "offline" || online_mode == "p2p" {
            args.push("--mode".to_string());
            args.push("p2p".to_string());
        }
        args.push("--online-training".to_string());
        return args;
    }
    match online_mode {
        "offline" => args.push("--offline".to_string()),
        "p2p" => {
            args.push("--mode".to_string());
            args.push("p2p".to_string());
        }
        _ => {}
    }
    args
}

pub fn run_launcher<P: PlatformLauncher + 'static>(platform: P) -> eframe::Result<()> {
    let title = platform.window_title();
    let accent = platform.accent_color();
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(title)
            .with_inner_size([1360.0, 840.0])
            .with_min_inner_size([980.0, 640.0]),
        ..Default::default()
    };
    eframe::run_native(
        title,
        options,
        Box::new(move |cc| {
            let app = StudioApp::new(platform);
            theme::apply_theme_with_assets(&cc.egui_ctx, accent, &app.data_root, &app.root);
            Ok(Box::new(app))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::theme::apply_theme;
    use eframe::egui::Color32;

    struct DummyPlatform;
    impl PlatformLauncher for DummyPlatform {
        fn os_id(&self) -> &'static str {
            "test"
        }
        fn window_title(&self) -> &'static str {
            "Test Studio"
        }
        fn edition_badge(&self) -> String {
            "TEST x64".to_string()
        }
        fn accent_color(&self) -> Color32 {
            theme::CYAN
        }
        fn default_renderer(&self) -> &'static str {
            "opengl"
        }
        fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
            &[("opengl", "OpenGL")]
        }
        fn default_audio_mode(&self) -> &'static str {
            "async-helper"
        }
        fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
            &[("async-helper", "Helper"), ("muted", "Muted")]
        }
        fn client_binary_name(&self) -> &'static str {
            "DopamineBH"
        }
        fn updater_asset_name(&self) -> String {
            "DopamineBH-Updater-linux-x86_64".to_string()
        }
        fn python_command(&self) -> &'static str {
            "python3"
        }
        fn steam_game_candidates(&self) -> Vec<PathBuf> {
            Vec::new()
        }
        fn exclusive_section_title(&self) -> &'static str {
            "Test Exclusive"
        }
        fn exclusive_section_subtitle(&self) -> &'static str {
            "Test subtitle"
        }
        fn render_exclusive_settings(&mut self, ui: &mut egui::Ui, cfg: &mut DopamineConfig) {
            ui.checkbox(&mut cfg.offline_mode, "Dummy");
        }
        fn sidebar_highlights(&self, _cfg: &DopamineConfig) -> Vec<(String, String)> {
            vec![("Mode".to_string(), "TEST".to_string())]
        }
        fn open_folder(&self, _path: &std::path::Path) -> Result<(), String> {
            Ok(())
        }
        fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String> {
            || Ok(None)
        }
    }

    #[test]
    fn build_run_args_handles_online_training_and_modes() {
        assert_eq!(build_run_args("official", false), vec!["run"]);
        assert_eq!(build_run_args("offline", false), vec!["run", "--offline"]);
        assert_eq!(build_run_args("p2p", false), vec!["run", "--mode", "p2p"]);
        assert_eq!(
            build_run_args("official", true),
            vec!["run", "--online-training"]
        );
        assert_eq!(
            build_run_args("offline", true),
            vec!["run", "--mode", "p2p", "--online-training"]
        );
        assert_eq!(
            build_run_args("p2p", true),
            vec!["run", "--mode", "p2p", "--online-training"]
        );
    }

    #[test]
    fn renders_all_tabs_headlessly_without_panic() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, theme::CYAN);
        let mut app = StudioApp::new(DummyPlatform);
        app.telemetry = Some(TelemetrySnapshot {
            arch: "Linux-x64".to_string(),
            renderer: "opengl".to_string(),
            total_frames: 1200,
            fps: 120.0,
            avg_ms: 8.33,
            p50_ms: 8.33,
            p95_ms: 8.42,
            p99_ms: 8.55,
            max_ms: 9.1,
            cpu_percent: 12.0,
            gpu_percent: 18.0,
            rss_mb: 340.0,
            hitches: 0,
            memory_mb: 140.0,
            suppressed_gc_calls: 1,
            uptime_sec: 10.0,
            frame_history_ms: vec![8.31, 8.33, 8.35, 8.32, 8.34],
        });
        for tab in [
            Tab::Dashboard,
            Tab::Settings,
            Tab::Mods,
            Tab::Telemetry,
            Tab::Updates,
            Tab::Diagnostics,
        ] {
            app.tab = tab;
            let raw = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::Vec2::new(1100.0, 720.0),
                )),
                ..Default::default()
            };
            let out = ctx.run(raw, |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| match app.tab {
                    Tab::Dashboard => app.ui_dashboard(ui),
                    Tab::Settings => app.ui_settings(ui),
                    Tab::Mods => app.ui_mods(ui),
                    Tab::Telemetry => app.ui_telemetry(ui),
                    Tab::Updates => app.ui_updates(ui, ctx),
                    Tab::Diagnostics => app.ui_diagnostics(ui),
                });
            });
            assert!(!out.shapes.is_empty(), "tab {tab:?} produced no shapes");
        }
    }

    #[test]
    fn flatpak_mode_disables_self_updater_and_renders_cleanly() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, theme::CYAN);
        let mut app = StudioApp::new(DummyPlatform);
        app.in_flatpak = true;
        app.root = PathBuf::from("/app/share/dopaminebh");
        app.data_root = PathBuf::from("/tmp/dopamine-flatpak-data");
        app.install_mode = "Flatpak sandbox".to_string();
        app.uninstall_plan =
            resolve_uninstall_plan(app.platform.os_id(), &app.root, app.in_flatpak);
        assert!(matches!(app.uninstall_plan, UninstallPlan::Flatpak { .. }));
        app.update_check = Some(UpdateCheckResult {
            repo: "Dopamine-Apostols/Dopamine".to_string(),
            installed_version: "v0.9.8".to_string(),
            latest_tag: "v1.0.0".to_string(),
            release_name: "v1.0.0".to_string(),
            published_at: "2026-12-18T00:00:00Z".to_string(),
            notes: "Flatpak release.".to_string(),
            html_url: "https://github.com/Dopamine-Apostols/Dopamine/releases/tag/v1.0.0"
                .to_string(),
            expected_asset_name: "DopamineBH-Updater-linux-x86_64".to_string(),
            updater_asset: None,
            checksums_asset: None,
            skipped_installers: vec!["DopamineBH-linux-x86_64.flatpak".to_string()],
            update_available: true,
        });

        app.start_updater_run(app.update_check.clone().unwrap());
        assert!(!app.runner.is_busy());
        assert!(app.status_banner.contains("Flatpak"));

        for tab in [Tab::Updates, Tab::Diagnostics] {
            app.tab = tab;
            let raw = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::Vec2::new(1100.0, 720.0),
                )),
                ..Default::default()
            };
            let out = ctx.run(raw, |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| match app.tab {
                    Tab::Updates => app.ui_updates(ui, ctx),
                    Tab::Diagnostics => app.ui_diagnostics(ui),
                    _ => {}
                });
            });
            assert!(
                !out.shapes.is_empty(),
                "flatpak tab {tab:?} produced no shapes"
            );
        }
    }

    #[test]
    fn telemetry_opt_in_defaults_off_and_persists_headlessly() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_studio_telemetry_ui_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).expect("create temp root");

        let ctx = egui::Context::default();
        apply_theme(&ctx, theme::CYAN);
        let mut app = StudioApp::new(DummyPlatform);
        app.data_root = base.clone();
        app.cfg = DopamineConfig::for_platform("opengl", "async-helper");
        app.saved_cfg = app.cfg.clone();

        assert!(
            !app.cfg.telemetry_opt_in,
            "Studio must default telemetry opt-in to false"
        );
        assert!(!app.has_unsaved_changes());

        // Toggle on, verify dirty detection, persist, and reload from disk
        app.cfg.telemetry_opt_in = true;
        assert!(app.has_unsaved_changes());
        app.persist_config();
        assert!(!app.has_unsaved_changes());
        assert!(load_config(&base, "opengl", "async-helper").telemetry_opt_in);

        // Render both Settings and Telemetry tabs headlessly while opted in
        for tab in [Tab::Settings, Tab::Telemetry] {
            app.tab = tab;
            let raw = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::Vec2::new(1100.0, 720.0),
                )),
                ..Default::default()
            };
            let out = ctx.run(raw, |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| match app.tab {
                    Tab::Settings => app.ui_settings(ui),
                    Tab::Telemetry => app.ui_telemetry(ui),
                    _ => {}
                });
            });
            assert!(!out.shapes.is_empty(), "tab {tab:?} produced no shapes");
        }

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn updates_tab_renders_uninstall_states_and_confirmation_dialog_headlessly() {
        let base = std::env::temp_dir().join(format!(
            "dopamine_studio_uninstall_ui_test_{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).expect("create temp root");
        let script = base.join("uninstall-dopaminebh.sh");
        fs::write(&script, "#!/usr/bin/env bash\n").expect("write script");

        let ctx = egui::Context::default();
        apply_theme(&ctx, theme::CYAN);
        let mut app = StudioApp::new(DummyPlatform);
        app.root = base.clone();
        app.data_root = base.clone();
        app.in_flatpak = false;
        app.tab = Tab::Updates;

        // Standard installed state with script present and confirmation dialog closed/open.
        app.uninstall_plan = resolve_uninstall_plan("linux", &base, false);
        assert!(matches!(app.uninstall_plan, UninstallPlan::Script { .. }));
        for open in [false, true] {
            app.uninstall_confirm_open = open;
            let mut out = ctx.run(
                egui::RawInput {
                    screen_rect: Some(egui::Rect::from_min_size(
                        egui::Pos2::ZERO,
                        egui::Vec2::new(1100.0, 900.0),
                    )),
                    ..Default::default()
                },
                |ctx| {
                    egui::CentralPanel::default().show(ctx, |ui| app.ui_updates(ui, ctx));
                },
            );
            if open {
                // Anchored egui areas measure on frame 1 and paint centered on frame 2.
                out = ctx.run(
                    egui::RawInput {
                        screen_rect: Some(egui::Rect::from_min_size(
                            egui::Pos2::ZERO,
                            egui::Vec2::new(1100.0, 900.0),
                        )),
                        ..Default::default()
                    },
                    |ctx| {
                        egui::CentralPanel::default().show(ctx, |ui| app.ui_updates(ui, ctx));
                    },
                );
            }
            assert!(
                !out.shapes.is_empty(),
                "uninstall dialog open={open} produced no shapes"
            );
            if open {
                let mut texts = String::new();
                fn gather_text(shape: &egui::Shape, buf: &mut String) {
                    match shape {
                        egui::Shape::Text(t) => {
                            buf.push_str(t.galley.text());
                            buf.push('\n');
                        }
                        egui::Shape::Vec(v) => v.iter().for_each(|s| gather_text(s, buf)),
                        _ => {}
                    }
                }
                for c in &out.shapes {
                    gather_text(&c.shape, &mut texts);
                }
                assert!(
                    texts.contains("UNINSTALL DOPAMINEBH?"),
                    "missing confirmation heading in dialog: {texts}"
                );
                assert!(
                    texts.contains("Steam and Brawlhalla"),
                    "missing Steam/Brawlhalla safety notice in dialog: {texts}"
                );
            }
        }

        // Escape dismisses the confirmation dialog without switching tabs.
        assert!(app.uninstall_confirm_open);
        let esc_raw = egui::RawInput {
            screen_rect: Some(egui::Rect::from_min_size(
                egui::Pos2::ZERO,
                egui::Vec2::new(1100.0, 720.0),
            )),
            events: vec![egui::Event::Key {
                key: egui::Key::Escape,
                physical_key: None,
                pressed: true,
                repeat: false,
                modifiers: egui::Modifiers::NONE,
            }],
            ..Default::default()
        };
        let _ = ctx.run(esc_raw, |ctx| app.handle_shortcuts(ctx));
        assert!(!app.uninstall_confirm_open);
        assert_eq!(app.tab, Tab::Updates);

        // macOS dialog with separate data directory renders cleanly.
        let mac_data = base.join("AppSupport");
        fs::create_dir_all(&mac_data).expect("create mac data dir");
        fs::write(base.join("Uninstall DopamineBH.command"), "#!/bin/bash\n")
            .expect("write mac script");
        app.uninstall_plan = crate::uninstaller::resolve_uninstall_plan_with_data_dir(
            "macos",
            &base,
            false,
            Some(&mac_data),
        );
        app.uninstall_confirm_open = true;
        let mac_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::Vec2::new(1100.0, 720.0),
                )),
                ..Default::default()
            },
            |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| app.ui_updates(ui, ctx));
            },
        );
        assert!(!mac_out.shapes.is_empty());

        // Unavailable (git checkout) state renders cleanly.
        let _ = fs::remove_file(&script);
        fs::create_dir_all(base.join(".git")).expect("create .git");
        app.uninstall_confirm_open = false;
        app.uninstall_plan = resolve_uninstall_plan("linux", &base, false);
        assert!(matches!(
            app.uninstall_plan,
            UninstallPlan::Unavailable {
                is_git_checkout: true,
                ..
            }
        ));
        let unavail_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::Vec2::new(1100.0, 720.0),
                )),
                ..Default::default()
            },
            |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| app.ui_updates(ui, ctx));
            },
        );
        assert!(!unavail_out.shapes.is_empty());

        let _ = fs::remove_dir_all(&base);
    }
}
