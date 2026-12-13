use crate::config::{
    discover_game_dir, find_workspace_root, install_mod_archive, load_config, load_manifest,
    load_telemetry, save_config, scan_mods, set_mod_enabled, BuildManifest, DopamineConfig,
    ModEntry, TelemetrySnapshot,
};
use crate::platform::PlatformLauncher;
use crate::runner::{stream_command, TaskEvent, TaskRunner};
use crate::theme::{
    self, accent_card, apply_theme, card, choice_button, draw_area_chart, kpi_tile, nav_button,
    page_header, pill, primary_button, secondary_button, section_header, setting_row,
    status_dot_pill, toggle, BG_TERMINAL, STATUS_ERR, STATUS_OK, STATUS_WARN,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY,
};
use crate::updater::{
    check_for_updates, cleanup_stale_old_binary, detect_installed_version, https_download_file,
    https_get_text, is_installer_asset_name, parse_sha256sums, set_executable_0755, sha256_file,
    update_repo, UpdateCheckResult,
};
use eframe::egui::{self, Color32, Margin, RichText, Stroke, Vec2};
use std::collections::VecDeque;
use std::fs;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Tab {
    Dashboard,
    Settings,
    Mods,
    Telemetry,
    Updates,
    Diagnostics,
}

pub struct StudioApp<P: PlatformLauncher> {
    platform: P,
    root: PathBuf,
    launcher_exe: Option<PathBuf>,
    game_dir: String,
    tab: Tab,
    cfg: DopamineConfig,
    saved_cfg: DopamineConfig,
    manifest: Option<BuildManifest>,
    telemetry: Option<TelemetrySnapshot>,
    fps_history: VecDeque<f64>,
    p99_history: VecDeque<f64>,
    mods: Vec<ModEntry>,
    mod_import_rx: Option<Receiver<Result<Option<String>, String>>>,
    runner: TaskRunner,
    progress: Option<(u32, u32, String)>,
    status_banner: String,
    logs: VecDeque<String>,
    last_refresh: Instant,
    extra_args_buf: String,
    installed_version: String,
    install_mode: String,
    update_check_rx: Option<Receiver<Result<UpdateCheckResult, String>>>,
    update_check: Option<UpdateCheckResult>,
    update_check_error: Option<String>,
    update_deps_opt: bool,
    update_rebuild_client_opt: bool,
    update_ready_to_restart: bool,
    active_is_update: bool,
}

impl<P: PlatformLauncher> StudioApp<P> {
    pub fn new(platform: P) -> Self {
        let root = find_workspace_root();
        let launcher_exe = std::env::current_exe().ok();
        if let Some(ref exe) = launcher_exe {
            cleanup_stale_old_binary(exe);
        }
        let mut cfg = load_config(
            &root,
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
        let manifest = load_manifest(&root);
        let telemetry = load_telemetry(&root);
        let mods = scan_mods(&root);
        let (installed_version, install_mode) = detect_installed_version(&root);

        Self {
            platform,
            root,
            launcher_exe,
            game_dir,
            tab: Tab::Dashboard,
            cfg,
            saved_cfg,
            manifest,
            telemetry,
            fps_history: VecDeque::with_capacity(120),
            p99_history: VecDeque::with_capacity(120),
            mods,
            mod_import_rx: None,
            runner: TaskRunner::new(),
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
        }
    }

    fn push_log(&mut self, line: String) {
        if self.logs.len() >= 600 {
            self.logs.pop_front();
        }
        self.logs.push_back(line);
    }

    fn refresh_disk_state(&mut self) {
        self.manifest = load_manifest(&self.root);
        if let Some(snap) = load_telemetry(&self.root) {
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
        self.mods = scan_mods(&self.root);
        let (ver, mode) = detect_installed_version(&self.root);
        self.installed_version = ver;
        self.install_mode = mode;
    }

    fn sync_extra_args(&mut self) {
        self.cfg.extra_args = self
            .extra_args_buf
            .split_whitespace()
            .map(|s| s.to_string())
            .collect();
    }

    fn has_unsaved_changes(&self) -> bool {
        let parsed_args: Vec<String> = self
            .extra_args_buf
            .split_whitespace()
            .map(|s| s.to_string())
            .collect();
        let mut live = self.cfg.clone();
        live.extra_args = parsed_args;
        live != self.saved_cfg
    }

    fn persist_config(&mut self) {
        self.sync_extra_args();
        match save_config(&self.root, &self.cfg) {
            Ok(()) => {
                self.saved_cfg = self.cfg.clone();
                self.status_banner = "Configuration saved".to_string();
            }
            Err(e) => self.status_banner = format!("Config save error: {e}"),
        }
    }

    fn run_action(&mut self, label: &str, mut args: Vec<String>) {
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
        self.runner
            .start_python(self.platform.python_command(), self.root.clone(), label, args);
    }

    fn client_built(&self) -> bool {
        self.root
            .join("build/client")
            .join(self.platform.client_binary_name())
            .is_file()
    }

    fn start_mod_import(&mut self) {
        if self.mod_import_rx.is_some() {
            return;
        }
        let picker = self.platform.mod_archive_picker();
        let root = self.root.clone();
        let py_cmd = self.platform.python_command().to_string();
        let (tx, rx) = mpsc::channel();
        self.mod_import_rx = Some(rx);
        self.status_banner = "Select a mod archive (.zip, .rar, .bmod, or .swf)...".to_string();
        thread::spawn(move || {
            let res = match picker() {
                Ok(Some(path)) => install_mod_archive(&root, &path, &py_cmd).map(Some),
                Ok(None) => Ok(None),
                Err(e) => Err(e),
            };
            let _ = tx.send(res);
        });
    }

    fn start_update_check(&mut self) {
        if self.update_check_rx.is_some() {
            return;
        }
        self.update_check_error = None;
        self.status_banner = "Checking GitHub Releases for updates...".to_string();
        let root = self.root.clone();
        let asset_name = self.platform.updater_asset_name();
        let (tx, rx) = mpsc::channel();
        self.update_check_rx = Some(rx);
        thread::spawn(move || {
            let _ = tx.send(check_for_updates(&root, &asset_name));
        });
    }

    fn start_updater_run(&mut self, check: UpdateCheckResult) {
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

                if let Some(ref sums_asset) = checksums_asset {
                    match https_get_text(&sums_asset.browser_download_url, None) {
                        Ok(body) => {
                            let map = parse_sha256sums(&body);
                            if let Some(expected_hash) = map.get(&asset.name) {
                                match sha256_file(&dst) {
                                    Ok(actual) if actual == *expected_hash => {
                                        let _ = tx.send(TaskEvent::Line(format!(
                                            "Verified SHA-256 ({}) [PASS]",
                                            &actual[..16]
                                        )));
                                    }
                                    Ok(actual) => {
                                        let _ = fs::remove_file(&dst);
                                        let msg = format!(
                                            "SHA-256 mismatch for {}: expected {expected_hash}, got {actual}",
                                            asset.name
                                        );
                                        let _ = tx.send(TaskEvent::Line(format!("[err] {msg}")));
                                        let _ = tx.send(TaskEvent::Finished {
                                            ok: false,
                                            summary: msg,
                                        });
                                        return;
                                    }
                                    Err(e) => {
                                        let _ = tx.send(TaskEvent::Line(format!("[err] {e}")));
                                        let _ = tx.send(TaskEvent::Finished {
                                            ok: false,
                                            summary: format!("Failed to hash updater: {e}"),
                                        });
                                        return;
                                    }
                                }
                            } else {
                                let _ = tx.send(TaskEvent::Line(format!(
                                    "Note: SHA256SUMS.txt had no entry for {}; continuing.",
                                    asset.name
                                )));
                            }
                        }
                        Err(e) => {
                            let _ = tx.send(TaskEvent::Line(format!(
                                "Note: could not fetch SHA256SUMS.txt ({e}); continuing."
                            )));
                        }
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

    fn restart_launcher(&self) -> Result<(), String> {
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
}

impl<P: PlatformLauncher + 'static> eframe::App for StudioApp<P> {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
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
                            format!("Update available: {} -> {}", info.installed_version, info.latest_tag)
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
                        self.mods = scan_mods(&self.root);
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

        if self.last_refresh.elapsed() >= Duration::from_secs(2) {
            self.last_refresh = Instant::now();
            self.refresh_disk_state();
        }
        if self.runner.is_busy() || self.update_check_rx.is_some() || self.mod_import_rx.is_some() {
            ctx.request_repaint_after(Duration::from_millis(80));
        }

        self.handle_shortcuts(ctx);
        self.render_shell(ctx);
    }
}

impl<P: PlatformLauncher> StudioApp<P> {
    /// Keyboard shortcuts shown in the footer hints.
    fn handle_shortcuts(&mut self, ctx: &egui::Context) {
        if ctx.wants_keyboard_input() || ctx.memory(|m| m.any_popup_open()) {
            return;
        }
        let (back, overlay) = ctx.input(|i| {
            (i.key_pressed(egui::Key::Escape), i.key_pressed(egui::Key::F10))
        });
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

    /// Window chrome: arena background, sidebar, footer and the current page.
    fn render_shell(&mut self, ctx: &egui::Context) {
        theme::paint_background(ctx);
        let accent = self.platform.accent_color();
        let built = self.client_built();

        // Sidebar: logo, slanted navigation plates and the session summary
        egui::SidePanel::left("studio_sidebar")
            .resizable(false)
            .exact_width(262.0)
            .show_separator_line(false)
            .frame(egui::Frame::new().inner_margin(Margin {
                left: 18,
                right: 26,
                top: 22,
                bottom: 16,
            }))
            .show(ctx, |ui| {
                theme::brand(ui, &self.platform.edition_badge());
                ui.add_space(30.0);
                theme::sidebar_rail(ui, ui.cursor().top() + 4.0);

                for (tab, label) in [
                    (Tab::Dashboard, "Dashboard"),
                    (Tab::Settings, "Settings"),
                    (Tab::Mods, "Mods"),
                    (Tab::Telemetry, "Telemetry"),
                    (Tab::Updates, "Updates"),
                    (Tab::Diagnostics, "Diagnostics"),
                ] {
                    if nav_button(ui, label, self.tab == tab, accent).clicked() {
                        self.tab = tab;
                    }
                    ui.add_space(8.0);
                }

                // Session summary pinned to the bottom. In a bottom-up layout the first item
                // added is the lowest one, so the panel is filled from its last line upwards.
                ui.with_layout(egui::Layout::bottom_up(egui::Align::LEFT), |ui| {
                    theme::panel(ui, 14, 12.0, |ui| {
                        let (badge_txt, badge_col) = if built {
                            ("CLIENT READY", STATUS_OK)
                        } else {
                            ("BUILD REQUIRED", STATUS_WARN)
                        };
                        status_dot_pill(ui, badge_txt, badge_col);
                        ui.add_space(4.0);

                        let fps_str = if self.cfg.fps_cap == 0 {
                            "Uncapped".to_string()
                        } else {
                            format!("{} Hz", self.cfg.fps_cap)
                        };
                        let mut rows = vec![
                            ("Renderer".to_string(), self.cfg.renderer.to_uppercase()),
                            ("FPS Cap".to_string(), fps_str),
                            ("Audio".to_string(), self.cfg.audio_mode.clone()),
                        ];
                        rows.extend(self.platform.sidebar_highlights(&self.cfg));

                        let rule = Stroke::new(1.0_f32, theme::with_alpha(theme::CAPTION, 38));
                        for (k, v) in rows.into_iter().rev() {
                            let row = ui
                                .horizontal(|ui| {
                                    ui.label(theme::heavy(&k, 11.5).color(TEXT_MUTED));
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            ui.label(
                                                RichText::new(v)
                                                    .size(12.5)
                                                    .monospace()
                                                    .color(TEXT_PRIMARY),
                                            );
                                        },
                                    );
                                })
                                .response
                                .rect;
                            ui.painter().hline(row.x_range(), row.bottom() + 3.0, rule);
                        }
                        ui.add_space(2.0);
                        ui.label(theme::heavy("Session", 15.0).color(theme::CYAN));
                    });
                });
            });

        // Footer: task status and progress on the left, input hints on the right
        egui::TopBottomPanel::bottom("studio_status")
            .show_separator_line(false)
            .frame(egui::Frame::new().inner_margin(Margin {
                left: 4,
                right: 26,
                top: 6,
                bottom: 14,
            }))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let dot_col = if self.runner.is_busy() {
                        accent
                    } else if self.status_banner.to_lowercase().contains("error")
                        || self.status_banner.to_lowercase().contains("fail")
                    {
                        STATUS_ERR
                    } else {
                        STATUS_OK
                    };
                    theme::status_strip(ui, dot_col, &self.status_banner);
                    if let Some((cur, tot, ref label)) = self.progress {
                        let frac = (cur as f32 / tot.max(1) as f32).clamp(0.0, 1.0);
                        ui.add_space(6.0);
                        theme::progress_strip(ui, frac, 180.0, &format!("{cur}/{tot}: {label}"));
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        theme::key_hints(ui, &[("F10", "Overlay"), ("Esc", "Back")]);
                    });
                });
            });

        // Main content viewport
        egui::CentralPanel::default()
            .frame(
                egui::Frame::new().inner_margin(Margin {
                    left: 4,
                    right: 26,
                    top: 20,
                    bottom: 6,
                }),
            )
            .show(ctx, |ui| {
                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| match self.tab {
                        Tab::Dashboard => self.ui_dashboard(ui),
                        Tab::Settings => self.ui_settings(ui),
                        Tab::Mods => self.ui_mods(ui),
                        Tab::Telemetry => self.ui_telemetry(ui),
                        Tab::Updates => self.ui_updates(ui, ctx),
                        Tab::Diagnostics => self.ui_diagnostics(ui),
                    });
            });
    }
}

impl<P: PlatformLauncher> StudioApp<P> {
    fn ui_dashboard(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let built = self.client_built();
        let busy = self.runner.is_busy();

        // Page header
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Dashboard", "Build, launch, and monitor your native Brawlhalla client.");
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                match self.cfg.effective_online_mode() {
                    "offline" => pill(ui, "OFFLINE ISOLATED", STATUS_WARN),
                    "p2p" => pill(ui, "P2P TRAINING ONLY", accent),
                    _ => pill(ui, "OFFICIAL + P2P", STATUS_OK),
                }
            });
        });

        ui.add_space(14.0);

        // Hero launch card
        accent_card(ui, accent, |ui| {
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.label(theme::heavy("Brawlhalla Native Client", 27.0).color(TEXT_PRIMARY));
                    ui.add_space(2.0);
                    if let Some(ref m) = self.manifest {
                        theme::meta_chips(
                            ui,
                            &[
                                format!("Patch v{}", m.game_version),
                                format!("{} / {}", m.os, m.arch),
                                format!("Built {} · {:.1}s", m.built_at, m.build_seconds),
                                format!(
                                    "SWF {}…",
                                    m.swf_sha256.chars().take(10).collect::<String>()
                                ),
                            ],
                        );
                    } else {
                        ui.label(
                            RichText::new("No native build found yet. Build once from your local Steam Brawlhalla install.")
                                .size(12.0)
                                .color(TEXT_MUTED),
                        );
                    }
                });
            });

            ui.add_space(10.0);
            ui.horizontal(|ui| {
                ui.label(theme::heavy("Steam Path", 12.5).color(theme::CAPTION));
                ui.add(
                    theme::dark_input(egui::TextEdit::singleline(&mut self.game_dir))
                        .desired_width((ui.available_width() - 120.0).max(200.0))
                        .hint_text("Path to Brawlhalla directory containing BrawlhallaAir.swf"),
                );
                if secondary_button(ui, "Auto-Detect", Vec2::new(104.0, 28.0), !busy).clicked() {
                    if let Some(p) = discover_game_dir(self.platform.steam_game_candidates()) {
                        self.game_dir = p.to_string_lossy().to_string();
                        self.status_banner = "Detected Steam Brawlhalla installation".to_string();
                    } else {
                        self.status_banner = "No Steam Brawlhalla installation found".to_string();
                    }
                }
            });

            ui.add_space(14.0);
            ui.horizontal_wrapped(|ui| {
                if primary_button(
                    ui,
                    "Play DopamineBH",
                    accent,
                    Vec2::new(172.0, 42.0),
                    !busy && built,
                )
                .clicked()
                {
                    let args = build_run_args(self.cfg.effective_online_mode(), false);
                    self.run_action("Launch", args);
                }

                if secondary_button(
                    ui,
                    "2v2 Online Training",
                    Vec2::new(166.0, 42.0),
                    !busy && built,
                )
                .clicked()
                {
                    let args = build_run_args(self.cfg.effective_online_mode(), true);
                    self.run_action("2v2 Online Training", args);
                }

                if secondary_button(
                    ui,
                    "Offline Benchmark (15s)",
                    Vec2::new(178.0, 42.0),
                    !busy && built,
                )
                .clicked()
                {
                    self.run_action(
                        "Offline Benchmark",
                        vec![
                            "bench".to_string(),
                            "--seconds".to_string(),
                            "15".to_string(),
                            "--fps".to_string(),
                            self.cfg.fps_cap.to_string(),
                        ],
                    );
                }

                let build_lbl = if built {
                    "Rebuild Native Client"
                } else {
                    "Build Native Client"
                };
                if secondary_button(ui, build_lbl, Vec2::new(170.0, 42.0), !busy).clicked() {
                    self.run_action("Native Build", vec!["build".to_string()]);
                }
            });
        });

        ui.add_space(14.0);

        // KPI metrics strip
        if let Some(ref t) = self.telemetry {
            ui.columns(4, |cols| {
                let fps_col = if t.fps >= (self.cfg.fps_cap.max(60) as f64) * 0.95 {
                    STATUS_OK
                } else {
                    STATUS_WARN
                };
                kpi_tile(
                    &mut cols[0],
                    "Frame Rate",
                    &format!("{:.1}", t.fps),
                    &format!("avg {:.2} ms  |  {}", t.avg_ms, t.renderer.to_uppercase()),
                    fps_col,
                );
                let p99_col = if t.hitches == 0 {
                    accent
                } else {
                    STATUS_WARN
                };
                kpi_tile(
                    &mut cols[1],
                    "Frame Pacing",
                    &format!("{:.2} ms", t.p99_ms),
                    &format!("p50 {:.2}  |  p95 {:.2}  |  {} hitches", t.p50_ms, t.p95_ms, t.hitches),
                    p99_col,
                );
                let hw_val = if t.cpu_percent >= 0.0 || t.gpu_percent >= 0.0 {
                    let c = if t.cpu_percent >= 0.0 {
                        format!("{:.0}%", t.cpu_percent)
                    } else {
                        "--".to_string()
                    };
                    let g = if t.gpu_percent >= 0.0 {
                        format!("{:.0}%", t.gpu_percent)
                    } else {
                        "--".to_string()
                    };
                    format!("{c} / {g}")
                } else {
                    "--".to_string()
                };
                kpi_tile(
                    &mut cols[2],
                    "CPU / GPU Load",
                    &hw_val,
                    &t.arch,
                    TEXT_PRIMARY,
                );
                let mem_val = if t.rss_mb > 0.0 {
                    format!("{:.0} MiB", t.rss_mb)
                } else {
                    format!("{:.0} MiB", t.memory_mb)
                };
                kpi_tile(
                    &mut cols[3],
                    "Memory",
                    &mem_val,
                    &format!("GC {:.1} MiB  |  {} deferred", t.memory_mb, t.suppressed_gc_calls),
                    TEXT_PRIMARY,
                );
            });
            ui.add_space(14.0);
        }

        // Live console card
        card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(theme::heavy("Live Output", 19.0).color(theme::CYAN));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if secondary_button(ui, "Clear", Vec2::new(64.0, 24.0), !self.logs.is_empty())
                        .clicked()
                    {
                        self.logs.clear();
                    }
                });
            });
            ui.add_space(6.0);
            render_console_box(ui, &self.logs, accent, 210.0);
        });
    }

    fn ui_settings(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let dirty = self.has_unsaved_changes();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Settings", "Engine tuning, display pipeline, and OS-exclusive configuration.");
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if dirty {
                    pill(ui, "UNSAVED CHANGES", STATUS_WARN);
                } else {
                    pill(ui, "SAVED", STATUS_OK);
                }
            });
        });

        ui.add_space(14.0);

        // Two columns when the window is wide enough, as in the mockup; stacked otherwise.
        if ui.available_width() >= 1060.0 {
            ui.columns(2, |cols| {
                let (left, right) = cols.split_at_mut(1);
                self.settings_graphics_card(&mut left[0]);
                left[0].add_space(14.0);
                self.settings_engine_card(&mut left[0]);
                self.settings_platform_card(&mut right[0]);
            });
        } else {
            self.settings_graphics_card(ui);
            ui.add_space(14.0);
            self.settings_platform_card(ui);
            ui.add_space(14.0);
            self.settings_engine_card(ui);
        }

        ui.add_space(14.0);

        ui.horizontal(|ui| {
            if primary_button(ui, "Save Settings", accent, Vec2::new(144.0, 36.0), true).clicked() {
                self.persist_config();
            }
            if secondary_button(ui, "Reset OS Defaults", Vec2::new(156.0, 36.0), true).clicked() {
                self.cfg = DopamineConfig::for_platform(
                    self.platform.default_renderer(),
                    self.platform.default_audio_mode(),
                );
                self.extra_args_buf.clear();
                self.persist_config();
            }
        });
    }

    fn settings_graphics_card(&mut self, ui: &mut egui::Ui) {
        // 1. Graphics & Display card
        card(ui, |ui| {
            section_header(
                ui,
                "Graphics & Display",
                "Renderer backend, frame rate ceiling, and in-game HUD overlay.",
                None,
            );

            let renderers = self.platform.supported_renderers();
            let selected_renderer_label = renderers
                .iter()
                .find(|(id, _)| *id == self.cfg.renderer)
                .map(|(_, lbl)| (*lbl).to_string())
                .unwrap_or_else(|| self.cfg.renderer.clone());

            setting_row(
                ui,
                "Graphics Backend",
                "Native rendering driver compiled for this OS.",
                |ui| {
                    egui::ComboBox::from_id_salt("renderer")
                        .selected_text(selected_renderer_label)
                        .show_ui(ui, |ui| {
                            for (id, lbl) in renderers {
                                ui.selectable_value(&mut self.cfg.renderer, (*id).to_string(), *lbl);
                            }
                        });
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Display Mode",
                "Window presentation mode on launch.",
                |ui| {
                    egui::ComboBox::from_id_salt("display_mode")
                        .selected_text(&self.cfg.display_mode)
                        .show_ui(ui, |ui| {
                            for (val, lbl) in [
                                ("game", "Game Default"),
                                ("borderless", "Borderless Fullscreen"),
                                ("fullscreen", "Exclusive Fullscreen"),
                                ("windowed", "Windowed"),
                            ] {
                                ui.selectable_value(&mut self.cfg.display_mode, val.to_string(), lbl);
                            }
                        });
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Target FPS Cap",
                "Match or exceed your monitor refresh rate.",
                |ui| {
                    ui.add(
                        egui::DragValue::new(&mut self.cfg.fps_cap)
                            .range(0..=500)
                            .suffix(" fps"),
                    );
                },
            );
            // Presets on their own line, as in the game's option pickers.
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 8.0;
                for preset in [60u32, 120, 144, 240, 0] {
                    let lbl = if preset == 0 {
                        "Max".to_string()
                    } else {
                        preset.to_string()
                    };
                    if choice_button(ui, &lbl, self.cfg.fps_cap == preset).clicked() {
                        self.cfg.fps_cap = preset;
                    }
                }
                ui.label(
                    RichText::new("0 = uncapped")
                        .monospace()
                        .size(12.0)
                        .color(TEXT_SECONDARY),
                );
            });
            ui.add_space(4.0);
            ui.separator();

            setting_row(
                ui,
                "VSync",
                "Synchronize swaps to vertical blank (adds 1-2 frames latency).",
                |ui| {
                    toggle(ui, &mut self.cfg.vsync);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Direct-Present Fast Path",
                "Skip redundant fullscreen backbuffer blit copies when screenshots are inactive.",
                |ui| {
                    toggle(ui, &mut self.cfg.direct_present);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "In-Game Performance Overlay",
                "Press F10 live in-game to cycle off / compact / full.",
                |ui| {
                    if self.cfg.perf_overlay != "off" {
                        egui::ComboBox::from_id_salt("perf_overlay_pos")
                            .width(120.0)
                            .selected_text(&self.cfg.perf_overlay_pos)
                            .show_ui(ui, |ui| {
                                for p in ["top-left", "top-right", "bottom-left", "bottom-right"] {
                                    ui.selectable_value(
                                        &mut self.cfg.perf_overlay_pos,
                                        p.to_string(),
                                        p,
                                    );
                                }
                            });
                    }
                    egui::ComboBox::from_id_salt("perf_overlay")
                        .width(150.0)
                        .selected_text(&self.cfg.perf_overlay)
                        .show_ui(ui, |ui| {
                            for (val, desc) in [
                                ("off", "Off"),
                                ("compact", "Compact"),
                                ("full", "Full + Graph"),
                            ] {
                                ui.selectable_value(
                                    &mut self.cfg.perf_overlay,
                                    val.to_string(),
                                    desc,
                                );
                            }
                        });
                },
            );
        });
    }

    fn settings_platform_card(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        // 2. OS-Exclusive settings card (rendered by the active OS launcher crate!)
        accent_card(ui, accent, |ui| {
            section_header(
                ui,
                self.platform.exclusive_section_title(),
                self.platform.exclusive_section_subtitle(),
                Some((&self.platform.edition_badge(), accent)),
            );

            // Audio bridge mode (valid modes filtered strictly per OS)
            let audio_modes = self.platform.supported_audio_modes();
            let selected_audio_label = audio_modes
                .iter()
                .find(|(id, _)| *id == self.cfg.audio_mode)
                .map(|(_, lbl)| (*lbl).to_string())
                .unwrap_or_else(|| self.cfg.audio_mode.clone());

            setting_row(
                ui,
                "Wwise Audio Backend",
                "Audio bridge mode supported on this platform.",
                |ui| {
                    egui::ComboBox::from_id_salt("audio_mode")
                        .selected_text(selected_audio_label)
                        .show_ui(ui, |ui| {
                            for (id, lbl) in audio_modes {
                                ui.selectable_value(
                                    &mut self.cfg.audio_mode,
                                    (*id).to_string(),
                                    *lbl,
                                );
                            }
                        });
                },
            );
            ui.separator();

            self.platform.render_exclusive_settings(ui, &mut self.cfg);
        });
    }

    fn settings_engine_card(&mut self, ui: &mut egui::Ui) {
        // 3. Engine, GC & Network card
        card(ui, |ui| {
            section_header(
                ui,
                "Engine, GC & Rollback Network",
                "Low-level runtime tuning shared across all platforms.",
                None,
            );

            setting_row(
                ui,
                "Precision Frame Pacer",
                "Adaptive monotonic deadline sleep + micro-spin tail instead of busy yields.",
                |ui| {
                    toggle(ui, &mut self.cfg.precision_pacer);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "GC Heap Floor",
                "Minimum HashLink heap size before full collections trigger.",
                |ui| {
                    ui.add(
                        egui::Slider::new(&mut self.cfg.gc_min_base_mb, 64..=512).suffix(" MiB"),
                    );
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Mid-Match GC Deferral",
                "Suppress manual stop-the-world GC calls during active combat frames.",
                |ui| {
                    toggle(ui, &mut self.cfg.gc_defer_in_match);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Low-Latency Rollback UDP Socket",
                "Dedicated receive ringbuffer thread + 512 KB buffers + DSCP EF QoS.",
                |ui| {
                    toggle(ui, &mut self.cfg.fast_net);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Online Mode",
                "Official (BMG servers + Steam P2P training), P2P Only (blocks BMG servers, keeps Steam P2P), or Offline (no network).",
                |ui| {
                    let cur = self.cfg.effective_online_mode();
                    let label = match cur {
                        "p2p" => "P2P Only (No BMG)",
                        "offline" => "Offline (Isolated)",
                        _ => "Official + P2P",
                    };
                    let mut chosen = cur;
                    egui::ComboBox::from_id_salt("online_mode_combo")
                        .selected_text(label)
                        .width(190.0)
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut chosen, "official", "Official + P2P");
                            ui.selectable_value(&mut chosen, "p2p", "P2P Only (No BMG)");
                            ui.selectable_value(&mut chosen, "offline", "Offline (Isolated)");
                        });
                    if chosen != cur {
                        self.cfg.set_online_mode(chosen);
                    }
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Extra Launch Flags",
                "Space-separated raw arguments passed to the client binary.",
                |ui| {
                    ui.add(
                        theme::dark_input(egui::TextEdit::singleline(&mut self.extra_args_buf))
                            .desired_width(240.0)
                            .hint_text("-unlockfps ..."),
                    );
                },
            );
        });
    }

    fn ui_mods(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Local Mod Overrides", "Non-destructive symlink overrides from build/mods/ into build/mods-active/ without modifying Steam files.",);
            });
        });

        ui.add_space(12.0);
        let importing = self.mod_import_rx.is_some();
        ui.horizontal(|ui| {
            if primary_button(
                ui,
                if importing { "Adding Mod..." } else { "Add Mod" },
                accent,
                Vec2::new(124.0, 34.0),
                !importing,
            )
            .clicked()
            {
                self.start_mod_import();
            }
            if secondary_button(ui, "Open Mod Folder", Vec2::new(146.0, 34.0), true).clicked() {
                let mods_dir = self.root.join("build/mods");
                if let Err(e) = fs::create_dir_all(&mods_dir) {
                    self.status_banner = format!("Failed to create mods folder: {e}");
                } else {
                    self.mods = scan_mods(&self.root);
                    match self.platform.open_folder(&mods_dir) {
                        Ok(()) => {
                            self.status_banner =
                                format!("Opened mods folder: {}", mods_dir.display());
                        }
                        Err(e) => self.status_banner = format!("Open folder error: {e}"),
                    }
                }
            }
            if secondary_button(ui, "Refresh List", Vec2::new(118.0, 34.0), true).clicked() {
                self.mods = scan_mods(&self.root);
            }
        });

        ui.add_space(14.0);

        if self.mods.is_empty() {
            card(ui, |ui| {
                ui.label(theme::heavy("No local mods installed", 17.5));
                ui.label(
                    RichText::new("Place mod folders under build/mods/<ModName>/ or .bmod files in build/mods/ (map art, SWF, .bmod, or audio overrides), then click Refresh List.")
                        .size(12.0)
                        .color(TEXT_MUTED),
                );
            });
            return;
        }

        let mods_clone = self.mods.clone();
        for m in mods_clone {
            card(ui, |ui| {
                let mut enabled = m.enabled;
                ui.horizontal(|ui| {
                    let flipped = toggle(ui, &mut enabled).changed();
                    ui.label(theme::heavy(&m.name, 17.0).color(TEXT_PRIMARY));
                    if flipped {
                        match set_mod_enabled(&self.root, &m, enabled) {
                            Ok(()) => {
                                self.status_banner = format!(
                                    "Mod '{}' {}",
                                    m.name,
                                    if enabled { "enabled" } else { "disabled" }
                                );
                                self.mods = scan_mods(&self.root);
                            }
                            Err(e) => self.status_banner = format!("Mod toggle error: {e}"),
                        }
                    }
                    ui.label(
                        RichText::new(&m.summary)
                            .monospace()
                            .size(11.5)
                            .color(TEXT_MUTED),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if m.enabled {
                            pill(ui, "ACTIVE", STATUS_OK);
                        } else {
                            pill(ui, "DISABLED", TEXT_MUTED);
                        }
                    });
                });
            });
            ui.add_space(8.0);
        }
    }

    fn ui_telemetry(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();
        let built = self.client_built();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Frame-Time Telemetry", "Live metrics sampled from build/storage/dopamine-telemetry.json.");
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if primary_button(
                    ui,
                    "Run 20s Benchmark",
                    accent,
                    Vec2::new(164.0, 34.0),
                    !busy && built,
                )
                .clicked()
                {
                    self.run_action(
                        "Benchmark",
                        vec![
                            "bench".to_string(),
                            "--seconds".to_string(),
                            "20".to_string(),
                            "--fps".to_string(),
                            self.cfg.fps_cap.to_string(),
                        ],
                    );
                }
                if secondary_button(ui, "Refresh", Vec2::new(88.0, 34.0), true).clicked() {
                    self.refresh_disk_state();
                }
            });
        });

        ui.add_space(14.0);

        if let Some(ref t) = self.telemetry {
            ui.columns(4, |cols| {
                kpi_tile(
                    &mut cols[0],
                    "FPS",
                    &format!("{:.1}", t.fps),
                    &format!("{} frames  |  {:.1}s", t.total_frames, t.uptime_sec),
                    STATUS_OK,
                );
                kpi_tile(
                    &mut cols[1],
                    "p50 / p95",
                    &format!("{:.2} ms", t.p50_ms),
                    &format!("p95 {:.2} ms  |  avg {:.2} ms", t.p95_ms, t.avg_ms),
                    accent,
                );
                kpi_tile(
                    &mut cols[2],
                    "p99 / Max",
                    &format!("{:.2} ms", t.p99_ms),
                    &format!("max {:.2} ms  |  {} hitches", t.max_ms, t.hitches),
                    if t.hitches == 0 { STATUS_OK } else { STATUS_WARN },
                );
                kpi_tile(
                    &mut cols[3],
                    "System",
                    &format!(
                        "{} / {}",
                        if t.cpu_percent >= 0.0 {
                            format!("{:.0}%", t.cpu_percent)
                        } else {
                            "--".to_string()
                        },
                        if t.gpu_percent >= 0.0 {
                            format!("{:.0}%", t.gpu_percent)
                        } else {
                            "--".to_string()
                        }
                    ),
                    &format!(
                        "RAM {:.0} MiB  |  GC {:.1} MiB",
                        if t.rss_mb > 0.0 { t.rss_mb } else { t.memory_mb },
                        t.memory_mb
                    ),
                    TEXT_PRIMARY,
                );
            });

            ui.add_space(14.0);
            if t.frame_history_ms.len() >= 2 {
                let hist: VecDeque<f64> = t.frame_history_ms.iter().copied().collect();
                let target = if self.cfg.fps_cap > 0 {
                    let ms = 1000.0 / self.cfg.fps_cap as f64;
                    Some((ms, if self.cfg.fps_cap == 120 { "120 Hz (8.33 ms)" } else { "target cap" }))
                } else {
                    None
                };
                draw_area_chart(ui, "Recent Frame Times", " ms", &hist, accent, target);
                ui.add_space(10.0);
            }
            draw_area_chart(ui, "Session FPS Trend", " fps", &self.fps_history, STATUS_OK, None);
            ui.add_space(10.0);
            draw_area_chart(
                ui,
                "p99 Frame Time Trend",
                " ms",
                &self.p99_history,
                STATUS_WARN,
                None,
            );
        } else {
            card(ui, |ui| {
                ui.label(theme::heavy("No telemetry recorded yet", 17.5));
                ui.label(
                    RichText::new("Launch the client or run a benchmark to populate dopamine-telemetry.json.")
                        .size(12.0)
                        .color(TEXT_MUTED),
                );
            });
        }
    }

    fn ui_updates(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();
        let checking = self.update_check_rx.is_some();
        let expected_asset = self.platform.updater_asset_name();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Updates", "Pull the latest OS updater binary from GitHub Releases to update dependencies, pull modifications, and rebuild DopamineBH Studio.",);
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if self.update_ready_to_restart {
                    pill(ui, "RESTART REQUIRED", STATUS_OK);
                } else if busy && self.active_is_update {
                    pill(ui, "UPDATING", accent);
                } else if checking {
                    pill(ui, "CHECKING", accent);
                } else if let Some(ref info) = self.update_check {
                    if info.update_available {
                        pill(ui, "UPDATE AVAILABLE", STATUS_WARN);
                    } else {
                        pill(ui, "UP TO DATE", STATUS_OK);
                    }
                } else {
                    pill(ui, "NOT CHECKED", TEXT_MUTED);
                }
            });
        });

        ui.add_space(14.0);

        accent_card(ui, accent, |ui| {
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.set_max_width((ui.available_width() - 220.0).max(240.0));
                    ui.label(
                        theme::heavy(&format!("Installed: {}", self.installed_version), 19.0)
                            .color(TEXT_PRIMARY),
                    );
                    ui.label(
                        RichText::new(format!(
                            "{}  |  Repo: {}  |  Updater asset: {}",
                            self.install_mode,
                            update_repo(),
                            expected_asset
                        ))
                        .monospace()
                        .size(11.5)
                        .color(TEXT_SECONDARY),
                    );
                });
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if secondary_button(
                        ui,
                        if checking {
                            "Checking..."
                        } else {
                            "Check for Updates"
                        },
                        Vec2::new(152.0, 34.0),
                        !checking && !busy,
                    )
                    .clicked()
                    {
                        self.start_update_check();
                    }
                });
            });

            if let Some(ref err) = self.update_check_error {
                ui.add_space(10.0);
                ui.label(RichText::new(err).size(12.0).color(STATUS_ERR));
            }

            if let Some(info) = self.update_check.clone() {
                ui.add_space(10.0);
                ui.separator();
                ui.add_space(8.0);

                ui.horizontal(|ui| {
                    let heading = if info.release_name.trim().is_empty() {
                        format!("Latest Release: {}", info.latest_tag)
                    } else {
                        format!("Latest Release: {} ({})", info.latest_tag, info.release_name)
                    };
                    ui.label(theme::heavy(&heading, 17.5).color(TEXT_PRIMARY));
                    if !info.published_at.is_empty() {
                        ui.label(
                            RichText::new(format!("published {}", info.published_at))
                                .monospace()
                                .size(11.0)
                                .color(TEXT_MUTED),
                        );
                    }
                });

                ui.add_space(6.0);
                match &info.updater_asset {
                    Some(asset) => {
                        let mb = asset.size as f64 / (1024.0 * 1024.0);
                        let sha_note = if info.checksums_asset.is_some() {
                            "SHA256SUMS.txt verification enabled"
                        } else {
                            "no SHA256SUMS.txt in release"
                        };
                        ui.label(
                            RichText::new(format!(
                                "Matched updater: {} ({:.2} MB)  |  {}",
                                asset.name, mb, sha_note
                            ))
                            .monospace()
                            .size(11.5)
                            .color(STATUS_OK),
                        );
                    }
                    None => {
                        ui.label(
                            RichText::new(format!(
                                "Release {} does not contain {}. Wait for a release built with the updater CI job.",
                                info.latest_tag, info.expected_asset_name
                            ))
                            .size(12.0)
                            .color(STATUS_WARN),
                        );
                    }
                }

                if !info.skipped_installers.is_empty() {
                    ui.label(
                        RichText::new(format!(
                            "Ignored {} Setup installer asset(s): {}",
                            info.skipped_installers.len(),
                            info.skipped_installers.join(", ")
                        ))
                        .size(11.5)
                        .color(TEXT_MUTED),
                    );
                }

                if !info.notes.trim().is_empty() {
                    ui.add_space(8.0);
                    egui::Frame::new()
                        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.5_f32, theme::with_alpha(theme::CAPTION, 70)))
                        .inner_margin(Margin::same(10))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());
                            egui::ScrollArea::vertical()
                                .id_salt("release_notes_scroll")
                                .max_height(110.0)
                                .show(ui, |ui| {
                                    ui.label(
                                        RichText::new(info.notes.trim())
                                            .size(11.5)
                                            .color(TEXT_SECONDARY),
                                    );
                                });
                        });
                }

                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    let has_updater = info.updater_asset.is_some();
                    let btn_lbl = if info.update_available {
                        format!("Download & Update to {}", info.latest_tag)
                    } else {
                        format!("Re-run Updater ({})", info.latest_tag)
                    };
                    if primary_button(
                        ui,
                        &btn_lbl,
                        accent,
                        Vec2::new(230.0, 38.0),
                        !busy && !checking && has_updater,
                    )
                    .clicked()
                    {
                        self.start_updater_run(info);
                    }

                    if self.update_ready_to_restart
                        && primary_button(
                            ui,
                            "Restart DopamineBH Studio",
                            STATUS_OK,
                            Vec2::new(210.0, 38.0),
                            !busy,
                        )
                        .clicked()
                    {
                        match self.restart_launcher() {
                            Ok(()) => {
                                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                            }
                            Err(e) => {
                                self.status_banner = format!("Restart failed: {e}");
                            }
                        }
                    }
                });
            }
        });

        ui.add_space(14.0);

        card(ui, |ui| {
            section_header(
                ui,
                "Update Process Options",
                "Passed directly to the downloaded release updater binary.",
                None,
            );
            setting_row(
                ui,
                "Update Dependencies If Needed",
                "Checks system libraries, auto-installs Rust/cargo via rustup if missing, and syncs .tools/ via dopamine.py setup.",
                |ui| {
                    toggle(ui, &mut self.update_deps_opt);
                },
            );
            ui.separator();
            setting_row(
                ui,
                "Also Rebuild Native Brawlhalla Client",
                "Runs `dopamine.py build` after rebuilding the launcher so game runtime changes take effect immediately.",
                |ui| {
                    toggle(ui, &mut self.update_rebuild_client_opt);
                },
            );
        });

        ui.add_space(14.0);
        card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(theme::heavy("Updater Output", 19.0).color(theme::CYAN));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if secondary_button(ui, "Clear", Vec2::new(64.0, 24.0), !self.logs.is_empty())
                        .clicked()
                    {
                        self.logs.clear();
                    }
                });
            });
            ui.add_space(6.0);
            render_console_box(ui, &self.logs, accent, 220.0);
        });
    }

    fn ui_diagnostics(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Diagnostics & Toolchain", "");
                ui.label(
                    RichText::new(format!(
                        "Workspace: {}   |   OS Launcher: {}",
                        self.root.display(),
                        self.platform.os_id()
                    ))
                    .monospace()
                    .size(11.5)
                    .color(TEXT_MUTED),
                );
            });
        });

        ui.add_space(12.0);
        ui.horizontal(|ui| {
            if primary_button(ui, "Run Doctor", accent, Vec2::new(124.0, 34.0), !busy).clicked() {
                self.run_action("Doctor", vec!["doctor".to_string()]);
            }
            if secondary_button(ui, "Run All Tests", Vec2::new(132.0, 34.0), !busy).clicked() {
                self.run_action("Test Suite", vec!["test".to_string()]);
            }
            if secondary_button(ui, "Clear Console", Vec2::new(124.0, 34.0), !self.logs.is_empty())
                .clicked()
            {
                self.logs.clear();
            }
        });

        ui.add_space(14.0);
        card(ui, |ui| {
            render_console_box(ui, &self.logs, accent, 420.0);
        });
    }
}

fn render_console_box(ui: &mut egui::Ui, logs: &VecDeque<String>, accent: Color32, height: f32) {
    egui::Frame::new()
        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.5_f32, theme::with_alpha(theme::CAPTION, 70)))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            egui::ScrollArea::vertical()
                .stick_to_bottom(true)
                .min_scrolled_height(height)
                .max_height(height)
                .show(ui, |ui| {
                    if logs.is_empty() {
                        ui.label(
                            RichText::new("No output yet. Trigger a build, launch, or doctor check.")
                                .monospace()
                                .size(11.5)
                                .color(TEXT_MUTED),
                        );
                        return;
                    }
                    for line in logs {
                        let col = if line.starts_with("step ") {
                            accent
                        } else if line.starts_with("$ ") {
                            TEXT_PRIMARY
                        } else if line.contains("[err]") || line.contains("FAILED") || line.contains("ERROR") {
                            STATUS_ERR
                        } else if line.contains("[PASS]") || line.contains("complete") || line.trim() == "OK" {
                            STATUS_OK
                        } else {
                            TEXT_SECONDARY
                        };
                        ui.label(RichText::new(line).monospace().size(11.5).color(col));
                    }
                });
        });
}

fn build_run_args(online_mode: &str, open_online_training: bool) -> Vec<String> {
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
            apply_theme(&cc.egui_ctx, accent);
            let app = StudioApp::new(platform);
            theme::load_local_assets(&cc.egui_ctx, &app.root);
            Ok(Box::new(app))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    struct DummyPlatform;
    impl PlatformLauncher for DummyPlatform {
        fn os_id(&self) -> &'static str { "test" }
        fn window_title(&self) -> &'static str { "Test Studio" }
        fn edition_badge(&self) -> String { "TEST x64".to_string() }
        fn accent_color(&self) -> Color32 { theme::CYAN }
        fn default_renderer(&self) -> &'static str { "opengl" }
        fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
            &[("opengl", "OpenGL")]
        }
        fn default_audio_mode(&self) -> &'static str { "async-helper" }
        fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
            &[("async-helper", "Helper"), ("muted", "Muted")]
        }
        fn client_binary_name(&self) -> &'static str { "DopamineBH" }
        fn updater_asset_name(&self) -> String { "DopamineBH-Updater-linux-x86_64".to_string() }
        fn python_command(&self) -> &'static str { "python3" }
        fn steam_game_candidates(&self) -> Vec<PathBuf> { Vec::new() }
        fn exclusive_section_title(&self) -> &'static str { "Test Exclusive" }
        fn exclusive_section_subtitle(&self) -> &'static str { "Test subtitle" }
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
}
