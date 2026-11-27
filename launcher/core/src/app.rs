use crate::config::{
    discover_game_dir, find_workspace_root, load_config, load_manifest, load_telemetry,
    save_config, scan_mods, set_mod_enabled, BuildManifest, DopamineConfig, ModEntry,
    TelemetrySnapshot,
};
use crate::platform::PlatformLauncher;
use crate::runner::{TaskEvent, TaskRunner};
use crate::theme::{
    self, accent_card, apply_theme, card, draw_area_chart, kpi_tile, nav_button, pill,
    primary_button, secondary_button, section_header, setting_row, status_dot_pill, BG_CANVAS,
    BG_CARD, BG_SIDEBAR, BG_TERMINAL, BORDER_SUBTLE, STATUS_ERR, STATUS_OK, STATUS_WARN,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY,
};
use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke, Vec2};
use std::collections::VecDeque;
use std::fs;
use std::path::PathBuf;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Tab {
    Dashboard,
    Settings,
    Mods,
    Telemetry,
    Diagnostics,
}

pub struct StudioApp<P: PlatformLauncher> {
    platform: P,
    root: PathBuf,
    game_dir: String,
    tab: Tab,
    cfg: DopamineConfig,
    saved_cfg: DopamineConfig,
    manifest: Option<BuildManifest>,
    telemetry: Option<TelemetrySnapshot>,
    fps_history: VecDeque<f64>,
    p99_history: VecDeque<f64>,
    mods: Vec<ModEntry>,
    runner: TaskRunner,
    progress: Option<(u32, u32, String)>,
    status_banner: String,
    logs: VecDeque<String>,
    last_refresh: Instant,
    extra_args_buf: String,
}

impl<P: PlatformLauncher> StudioApp<P> {
    pub fn new(platform: P) -> Self {
        let root = find_workspace_root();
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

        Self {
            platform,
            root,
            game_dir,
            tab: Tab::Dashboard,
            cfg,
            saved_cfg,
            manifest,
            telemetry,
            fps_history: VecDeque::with_capacity(120),
            p99_history: VecDeque::with_capacity(120),
            mods,
            runner: TaskRunner::new(),
            progress: None,
            status_banner: "Ready".to_string(),
            logs: VecDeque::with_capacity(600),
            last_refresh: Instant::now(),
            extra_args_buf,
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
                    if ok {
                        self.progress = None;
                        self.refresh_disk_state();
                    }
                }
            }
        }

        if self.last_refresh.elapsed() >= Duration::from_secs(2) {
            self.last_refresh = Instant::now();
            self.refresh_disk_state();
        }
        if self.runner.is_busy() {
            ctx.request_repaint_after(Duration::from_millis(80));
        }

        let accent = self.platform.accent_color();
        let built = self.client_built();

        // Sidebar navigation rail
        egui::SidePanel::left("studio_sidebar")
            .resizable(false)
            .exact_width(220.0)
            .frame(
                egui::Frame::new()
                    .fill(BG_SIDEBAR)
                    .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                    .inner_margin(Margin::same(16)),
            )
            .show(ctx, |ui| {
                // Brand mark
                ui.vertical(|ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            RichText::new("DOPAMINE")
                                .size(19.0)
                                .strong()
                                .color(TEXT_PRIMARY),
                        );
                        ui.label(RichText::new("BH").size(19.0).strong().color(accent));
                    });
                    ui.add_space(4.0);
                    pill(ui, &self.platform.edition_badge(), accent);
                });

                ui.add_space(18.0);
                ui.label(
                    RichText::new("WORKSPACE")
                        .size(10.5)
                        .strong()
                        .color(TEXT_MUTED),
                );
                ui.add_space(6.0);

                for (tab, label) in [
                    (Tab::Dashboard, "Dashboard"),
                    (Tab::Settings, "Settings"),
                    (Tab::Mods, "Mods"),
                    (Tab::Telemetry, "Telemetry"),
                    (Tab::Diagnostics, "Diagnostics"),
                ] {
                    if nav_button(ui, label, self.tab == tab, accent).clicked() {
                        self.tab = tab;
                    }
                    ui.add_space(3.0);
                }

                // Push profile summary to bottom of sidebar
                ui.with_layout(egui::Layout::bottom_up(egui::Align::LEFT), |ui| {
                    egui::Frame::new()
                        .fill(BG_CARD)
                        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                        .corner_radius(CornerRadius::same(10))
                        .inner_margin(Margin::same(12))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());
                            let (badge_txt, badge_col) = if built {
                                ("CLIENT READY", STATUS_OK)
                            } else {
                                ("BUILD REQUIRED", STATUS_WARN)
                            };
                            status_dot_pill(ui, badge_txt, badge_col);
                            ui.add_space(8.0);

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

                            for (k, v) in rows {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(k).size(11.5).color(TEXT_MUTED));
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            ui.label(
                                                RichText::new(v)
                                                    .size(11.5)
                                                    .monospace()
                                                    .color(TEXT_PRIMARY),
                                            );
                                        },
                                    );
                                });
                            }
                        });
                });
            });

        // Bottom slim status footer
        egui::TopBottomPanel::bottom("studio_status")
            .frame(
                egui::Frame::new()
                    .fill(BG_SIDEBAR)
                    .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                    .inner_margin(Margin::symmetric(16, 7)),
            )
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
                    let (r, _) = ui.allocate_exact_size(Vec2::splat(7.0), egui::Sense::hover());
                    ui.painter().circle_filled(r.center(), 3.5, dot_col);
                    ui.label(
                        RichText::new(&self.status_banner)
                            .monospace()
                            .size(11.5)
                            .color(TEXT_SECONDARY),
                    );
                    if let Some((cur, tot, ref label)) = self.progress {
                        let frac = (cur as f32 / tot.max(1) as f32).clamp(0.0, 1.0);
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            ui.add(
                                egui::ProgressBar::new(frac)
                                    .desired_width(260.0)
                                    .fill(accent)
                                    .text(format!("{cur}/{tot}: {label}")),
                            );
                        });
                    }
                });
            });

        // Main content viewport
        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG_CANVAS)
                    .inner_margin(Margin::same(22)),
            )
            .show(ctx, |ui| {
                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| match self.tab {
                        Tab::Dashboard => self.ui_dashboard(ui),
                        Tab::Settings => self.ui_settings(ui),
                        Tab::Mods => self.ui_mods(ui),
                        Tab::Telemetry => self.ui_telemetry(ui),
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
                ui.label(
                    RichText::new("Dashboard")
                        .size(22.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.label(
                    RichText::new("Build, launch, and monitor your native Brawlhalla client.")
                        .size(12.5)
                        .color(TEXT_MUTED),
                );
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if self.cfg.offline_mode {
                    pill(ui, "OFFLINE ISOLATED", STATUS_WARN);
                } else {
                    pill(ui, "ONLINE READY", STATUS_OK);
                }
            });
        });

        ui.add_space(14.0);

        // Hero launch card
        accent_card(ui, accent, |ui| {
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.label(
                        RichText::new("Brawlhalla Native Client")
                            .size(16.5)
                            .strong()
                            .color(TEXT_PRIMARY),
                    );
                    if let Some(ref m) = self.manifest {
                        ui.label(
                            RichText::new(format!(
                                "Patch v{}  |  {} / {}  |  Built {} ({:.1}s)  |  SWF {}...",
                                m.game_version,
                                m.os,
                                m.arch,
                                m.built_at,
                                m.build_seconds,
                                m.swf_sha256.chars().take(10).collect::<String>()
                            ))
                            .monospace()
                            .size(11.5)
                            .color(TEXT_SECONDARY),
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
                ui.label(RichText::new("Steam Path").size(12.0).color(TEXT_MUTED));
                ui.add(
                    egui::TextEdit::singleline(&mut self.game_dir)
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
            ui.horizontal(|ui| {
                if primary_button(
                    ui,
                    "Play DopamineBH",
                    accent,
                    Vec2::new(186.0, 42.0),
                    !busy && built,
                )
                .clicked()
                {
                    let mut args = vec!["run".to_string()];
                    if self.cfg.offline_mode {
                        args.push("--offline".to_string());
                    }
                    self.run_action("Launch", args);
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
                if secondary_button(ui, build_lbl, Vec2::new(176.0, 42.0), !busy).clicked() {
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
                ui.label(RichText::new("Live Output").size(14.5).strong().color(TEXT_PRIMARY));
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
                ui.label(
                    RichText::new("Settings")
                        .size(22.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.label(
                    RichText::new("Engine tuning, display pipeline, and OS-exclusive configuration.")
                        .size(12.5)
                        .color(TEXT_MUTED),
                );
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
                "0 = uncapped. Match or exceed your monitor refresh rate.",
                |ui| {
                    ui.add(
                        egui::DragValue::new(&mut self.cfg.fps_cap)
                            .range(0..=500)
                            .suffix(" fps"),
                    );
                    for preset in [0u32, 240, 144, 120, 60] {
                        let lbl = if preset == 0 {
                            "Max".to_string()
                        } else {
                            preset.to_string()
                        };
                        let active = self.cfg.fps_cap == preset;
                        let btn = egui::Button::new(RichText::new(lbl).size(12.0).color(
                            if active {
                                Color32::from_rgb(10, 14, 22)
                            } else {
                                TEXT_PRIMARY
                            },
                        ))
                        .fill(if active { accent } else { theme::BG_CARD_ALT })
                        .corner_radius(CornerRadius::same(6));
                        if ui.add(btn).clicked() {
                            self.cfg.fps_cap = preset;
                        }
                    }
                },
            );
            ui.separator();

            setting_row(
                ui,
                "VSync",
                "Synchronize swaps to vertical blank (adds 1-2 frames latency).",
                |ui| {
                    ui.checkbox(&mut self.cfg.vsync, "");
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Direct-Present Fast Path",
                "Skip redundant fullscreen backbuffer blit copies when screenshots are inactive.",
                |ui| {
                    ui.checkbox(&mut self.cfg.direct_present, "");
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

        ui.add_space(14.0);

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

        ui.add_space(14.0);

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
                    ui.checkbox(&mut self.cfg.precision_pacer, "");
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
                    ui.checkbox(&mut self.cfg.gc_defer_in_match, "");
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Low-Latency Rollback UDP Socket",
                "Dedicated receive ringbuffer thread + 512 KB buffers + DSCP EF QoS.",
                |ui| {
                    ui.checkbox(&mut self.cfg.fast_net, "");
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Offline Mode",
                "Launch isolated from Ubisoft servers with separate local saves.",
                |ui| {
                    ui.checkbox(&mut self.cfg.offline_mode, "");
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Extra Launch Flags",
                "Space-separated raw arguments passed to the client binary.",
                |ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.extra_args_buf)
                            .desired_width(240.0)
                            .hint_text("-unlockfps ..."),
                    );
                },
            );
        });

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

    fn ui_mods(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.label(
                    RichText::new("Local Mod Overrides")
                        .size(22.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.label(
                    RichText::new(
                        "Non-destructive symlink overrides from build/mods/ into build/mods-active/ without modifying Steam files.",
                    )
                    .size(12.5)
                    .color(TEXT_MUTED),
                );
            });
        });

        ui.add_space(12.0);
        ui.horizontal(|ui| {
            if secondary_button(ui, "Refresh List", Vec2::new(118.0, 34.0), true).clicked() {
                self.mods = scan_mods(&self.root);
            }
            if primary_button(
                ui,
                "Create Mods Folder",
                accent,
                Vec2::new(164.0, 34.0),
                true,
            )
            .clicked()
            {
                let _ = fs::create_dir_all(self.root.join("build/mods"));
                self.mods = scan_mods(&self.root);
                self.status_banner =
                    format!("Mods directory ready: {}", self.root.join("build/mods").display());
            }
        });

        ui.add_space(14.0);

        if self.mods.is_empty() {
            card(ui, |ui| {
                ui.label(RichText::new("No local mods installed").size(14.5).strong());
                ui.label(
                    RichText::new("Place mod folders under build/mods/<ModName>/ (map art, SWF, or language overrides), then click Refresh List.")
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
                    if ui
                        .checkbox(&mut enabled, RichText::new(&m.name).size(14.5).strong())
                        .changed()
                    {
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
                        RichText::new(format!("{} files", m.file_count))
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
                ui.label(
                    RichText::new("Frame-Time Telemetry")
                        .size(22.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.label(
                    RichText::new("Live metrics sampled from build/storage/dopamine-telemetry.json.")
                        .size(12.5)
                        .color(TEXT_MUTED),
                );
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
                ui.label(RichText::new("No telemetry recorded yet").size(14.5).strong());
                ui.label(
                    RichText::new("Launch the client or run a benchmark to populate dopamine-telemetry.json.")
                        .size(12.0)
                        .color(TEXT_MUTED),
                );
            });
        }
    }

    fn ui_diagnostics(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.label(
                    RichText::new("Diagnostics & Toolchain")
                        .size(22.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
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
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(8))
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

pub fn run_launcher<P: PlatformLauncher + 'static>(platform: P) -> eframe::Result<()> {
    let title = platform.window_title();
    let accent = platform.accent_color();
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(title)
            .with_inner_size([1100.0, 720.0])
            .with_min_inner_size([880.0, 580.0]),
        ..Default::default()
    };
    eframe::run_native(
        title,
        options,
        Box::new(move |cc| {
            apply_theme(&cc.egui_ctx, accent);
            Ok(Box::new(StudioApp::new(platform)))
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
        fn accent_color(&self) -> Color32 { Color32::from_rgb(56, 189, 248) }
        fn default_renderer(&self) -> &'static str { "opengl" }
        fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
            &[("opengl", "OpenGL")]
        }
        fn default_audio_mode(&self) -> &'static str { "async-helper" }
        fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
            &[("async-helper", "Helper"), ("muted", "Muted")]
        }
        fn client_binary_name(&self) -> &'static str { "DopamineBH" }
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
    }

    #[test]
    fn renders_all_tabs_headlessly_without_panic() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, Color32::from_rgb(56, 189, 248));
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
                    Tab::Diagnostics => app.ui_diagnostics(ui),
                });
            });
            assert!(!out.shapes.is_empty(), "tab {tab:?} produced no shapes");
        }
    }
}
