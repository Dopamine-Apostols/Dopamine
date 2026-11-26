mod config;
mod platform;
mod runner;

use config::{
    discover_game_dir, find_workspace_root, load_config, load_manifest, load_telemetry, save_config,
    scan_mods, set_mod_enabled, BuildManifest, DopamineConfig, ModEntry, TelemetrySnapshot,
};
use eframe::egui::{self, Color32, Pos2, Rect, RichText, Stroke, Vec2};
use runner::{TaskEvent, TaskRunner};
use std::collections::VecDeque;
use std::fs;
use std::path::PathBuf;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Tab {
    Dashboard,
    Performance,
    Mods,
    Telemetry,
    Diagnostics,
}

struct StudioApp {
    root: PathBuf,
    game_dir: String,
    tab: Tab,
    cfg: DopamineConfig,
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

impl StudioApp {
    fn new() -> Self {
        let root = find_workspace_root();
        let cfg = load_config(&root);
        let extra_args_buf = cfg.extra_args.join(" ");
        let game_dir = discover_game_dir()
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_default();
        let manifest = load_manifest(&root);
        let telemetry = load_telemetry(&root);
        let mods = scan_mods(&root);

        Self {
            root,
            game_dir,
            tab: Tab::Dashboard,
            cfg,
            manifest,
            telemetry,
            fps_history: VecDeque::with_capacity(120),
            p99_history: VecDeque::with_capacity(120),
            mods,
            runner: TaskRunner::new(),
            progress: None,
            status_banner: "Ready".to_string(),
            logs: VecDeque::with_capacity(500),
            last_refresh: Instant::now(),
            extra_args_buf,
        }
    }

    fn push_log(&mut self, line: String) {
        if self.logs.len() >= 500 {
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

    fn persist_config(&mut self) {
        self.cfg.extra_args = self
            .extra_args_buf
            .split_whitespace()
            .map(|s| s.to_string())
            .collect();
        match save_config(&self.root, &self.cfg) {
            Ok(()) => self.status_banner = "Configuration saved".to_string(),
            Err(e) => self.status_banner = format!("Config save error: {e}"),
        }
    }

    fn run_action(&mut self, label: &str, mut args: Vec<String>) {
        self.persist_config();
        if !self.game_dir.trim().is_empty() && matches!(args.first().map(|s| s.as_str()), Some("build" | "run" | "bench" | "doctor")) {
            args.push("--game".to_string());
            args.push(self.game_dir.trim().to_string());
        }
        self.progress = None;
        self.status_banner = format!("Running {label}...");
        self.runner.start_python(self.root.clone(), label, args);
    }

    fn client_built(&self) -> bool {
        self.root
            .join("build/client")
            .join(platform::client_binary_name())
            .is_file()
    }
}

impl eframe::App for StudioApp {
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

        egui::TopBottomPanel::top("header").show(ctx, |ui| {
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new("DopamineBH Studio")
                        .size(20.0)
                        .strong()
                        .color(Color32::from_rgb(120, 210, 255)),
                );
                ui.separator();
                let arch_label = format!("{} / {}", std::env::consts::OS, std::env::consts::ARCH);
                ui.label(RichText::new(arch_label).monospace().weak());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    let built = self.client_built();
                    let badge = if built {
                        RichText::new("NATIVE CLIENT READY").color(Color32::from_rgb(90, 225, 140)).strong()
                    } else {
                        RichText::new("BUILD REQUIRED").color(Color32::from_rgb(245, 175, 80)).strong()
                    };
                    ui.label(badge);
                });
            });
            ui.add_space(4.0);
        });

        egui::TopBottomPanel::bottom("status_bar").show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new(&self.status_banner).monospace().size(12.0));
                if let Some((cur, tot, ref label)) = self.progress {
                    let frac = (cur as f32 / tot.max(1) as f32).clamp(0.0, 1.0);
                    ui.add(egui::ProgressBar::new(frac).text(format!("{cur}/{tot}: {label}")));
                }
            });
        });

        egui::SidePanel::left("nav")
            .resizable(false)
            .default_width(175.0)
            .show(ctx, |ui| {
                ui.add_space(8.0);
                for (tab, label) in [
                    (Tab::Dashboard, "Dashboard"),
                    (Tab::Performance, "Performance"),
                    (Tab::Mods, "Mods"),
                    (Tab::Telemetry, "Telemetry"),
                    (Tab::Diagnostics, "Logs & Doctor"),
                ] {
                    if ui.selectable_label(self.tab == tab, RichText::new(label).size(15.0)).clicked() {
                        self.tab = tab;
                    }
                    ui.add_space(4.0);
                }
                ui.separator();
                ui.label(RichText::new("Active Optimizations").strong().size(12.0));
                ui.label(format!("Pacer: {}", if self.cfg.precision_pacer { "ON" } else { "OFF" }));
                ui.label(format!("Direct Present: {}", if self.cfg.direct_present { "ON" } else { "OFF" }));
                ui.label(format!("P-Core QoS: {}", if self.cfg.pcore_qos { "ON" } else { "OFF" }));
                ui.label(format!("Fast UDP Net: {}", if self.cfg.fast_net { "ON" } else { "OFF" }));
                ui.label(format!("GC Floor: {} MiB", self.cfg.gc_min_base_mb));
                ui.label(format!("Overlay: {}", self.cfg.perf_overlay.to_uppercase()));
            });

        egui::CentralPanel::default().show(ctx, |ui| match self.tab {
            Tab::Dashboard => self.ui_dashboard(ui),
            Tab::Performance => self.ui_performance(ui),
            Tab::Mods => self.ui_mods(ui),
            Tab::Telemetry => self.ui_telemetry(ui),
            Tab::Diagnostics => self.ui_diagnostics(ui),
        });
    }
}

impl StudioApp {
    fn ui_dashboard(&mut self, ui: &mut egui::Ui) {
        ui.heading("Launch & Build");
        ui.add_space(6.0);

        egui::Frame::group(ui.style()).show(ui, |ui| {
            ui.label(RichText::new("Brawlhalla Installation").strong());
            ui.horizontal(|ui| {
                ui.text_edit_singleline(&mut self.game_dir);
                if ui.button("Auto-Detect").clicked() {
                    if let Some(p) = discover_game_dir() {
                        self.game_dir = p.to_string_lossy().to_string();
                        self.status_banner = "Detected Steam Brawlhalla installation".to_string();
                    } else {
                        self.status_banner = "No Steam Brawlhalla installation found".to_string();
                    }
                }
            });
            if let Some(ref m) = self.manifest {
                ui.label(
                    RichText::new(format!(
                        "Built v{} ({}/{}) at {} in {:.1}s | SWF {}...",
                        m.game_version,
                        m.os,
                        m.arch,
                        m.built_at,
                        m.build_seconds,
                        &m.swf_sha256.chars().take(12).collect::<String>()
                    ))
                    .monospace()
                    .size(11.5),
                );
            } else {
                ui.label("No local native build manifest yet. Click Build Native Client to convert your local SWF.");
            }
        });

        ui.add_space(10.0);
        ui.horizontal(|ui| {
            let busy = self.runner.is_busy();
            let built = self.client_built();
            if ui
                .add_enabled(
                    !busy && built,
                    egui::Button::new(RichText::new("Play DopamineBH").size(16.0).strong())
                        .min_size(Vec2::new(180.0, 42.0)),
                )
                .clicked()
            {
                let mut args = vec!["run".to_string()];
                if self.cfg.offline_mode {
                    args.push("--offline".to_string());
                }
                self.run_action("Launch", args);
            }
            if ui
                .add_enabled(
                    !busy && built,
                    egui::Button::new(RichText::new("Offline Test (15s)").size(14.0))
                        .min_size(Vec2::new(150.0, 42.0)),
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
            if ui
                .add_enabled(
                    !busy,
                    egui::Button::new(RichText::new("Build / Rebuild Native Client").size(14.0))
                        .min_size(Vec2::new(210.0, 42.0)),
                )
                .clicked()
            {
                self.run_action("Native Build", vec!["build".to_string()]);
            }
        });

        ui.add_space(10.0);
        if let Some(ref t) = self.telemetry {
            egui::Frame::group(ui.style()).show(ui, |ui| {
                ui.label(RichText::new("Last Session Performance Telemetry").strong());
                ui.horizontal_wrapped(|ui| {
                    ui.label(format!("Arch: {}", t.arch));
                    ui.separator();
                    ui.label(format!("FPS: {:.1}", t.fps));
                    ui.separator();
                    ui.label(format!("p50: {:.2} ms", t.p50_ms));
                    ui.separator();
                    ui.label(format!("p95: {:.2} ms", t.p95_ms));
                    ui.separator();
                    ui.label(format!("p99: {:.2} ms", t.p99_ms));
                    ui.separator();
                    ui.label(format!("Hitches: {}", t.hitches));
                    ui.separator();
                    if t.cpu_percent >= 0.0 {
                        ui.label(format!("CPU: {:.0}%", t.cpu_percent));
                        ui.separator();
                    }
                    if t.gpu_percent >= 0.0 {
                        ui.label(format!("GPU: {:.0}%", t.gpu_percent));
                        ui.separator();
                    }
                    if t.rss_mb > 0.0 {
                        ui.label(format!("RAM: {:.0} MiB", t.rss_mb));
                        ui.separator();
                    }
                    ui.label(format!("GC Heap: {:.1} MiB", t.memory_mb));
                });
            });
        }

        ui.add_space(8.0);
        ui.label(RichText::new("Live Output").strong());
        egui::ScrollArea::vertical()
            .stick_to_bottom(true)
            .max_height(260.0)
            .show(ui, |ui| {
                for line in &self.logs {
                    ui.label(RichText::new(line).monospace().size(11.5));
                }
            });
    }

    fn ui_performance(&mut self, ui: &mut egui::Ui) {
        ui.heading("Performance & Engine Tuning");
        ui.add_space(6.0);

        egui::Grid::new("perf_grid")
            .num_columns(2)
            .spacing([18.0, 10.0])
            .show(ui, |ui| {
                ui.label("Graphics Backend");
                egui::ComboBox::from_id_salt("renderer")
                    .selected_text(&self.cfg.renderer)
                    .show_ui(ui, |ui| {
                        for r in ["metal", "opengl", "dx11", "dx12", "vulkan"] {
                            ui.selectable_value(&mut self.cfg.renderer, r.to_string(), r);
                        }
                    });
                ui.end_row();

                ui.label("Display Mode");
                egui::ComboBox::from_id_salt("display_mode")
                    .selected_text(&self.cfg.display_mode)
                    .show_ui(ui, |ui| {
                        for m in ["game", "windowed", "borderless", "fullscreen"] {
                            ui.selectable_value(&mut self.cfg.display_mode, m.to_string(), m);
                        }
                    });
                ui.end_row();

                ui.label("Target FPS Cap (0 = Unlimited)");
                ui.horizontal(|ui| {
                    ui.add(egui::DragValue::new(&mut self.cfg.fps_cap).range(0..=500));
                    for preset in [60, 120, 144, 240, 0] {
                        let lbl = if preset == 0 {
                            "Uncapped".to_string()
                        } else {
                            preset.to_string()
                        };
                        if ui.button(lbl).clicked() {
                            self.cfg.fps_cap = preset;
                        }
                    }
                });
                ui.end_row();

                ui.label("VSync");
                ui.checkbox(&mut self.cfg.vsync, "Enable display VSync (adds 1-2 frames latency)");
                ui.end_row();

                ui.label("Precision Frame Pacer");
                ui.checkbox(
                    &mut self.cfg.precision_pacer,
                    "Adaptive monotonic deadline sleep + micro-spin tail (replaces busy Sys.sleep(0))",
                );
                ui.end_row();

                ui.label("Direct-Present Fast Path");
                ui.checkbox(
                    &mut self.cfg.direct_present,
                    "Skip redundant fullscreen backbuffer blit copies when screenshots are inactive",
                );
                ui.end_row();

                ui.label("CPU Thread Priority");
                ui.checkbox(
                    &mut self.cfg.pcore_qos,
                    "Pin game loop to Apple Silicon P-cores / real-time scheduler QoS",
                );
                ui.end_row();

                ui.label("GC Heap Floor (MiB)");
                ui.add(egui::Slider::new(&mut self.cfg.gc_min_base_mb, 64..=512).suffix(" MiB"));
                ui.end_row();

                ui.label("Mid-Match GC Deferral");
                ui.checkbox(
                    &mut self.cfg.gc_defer_in_match,
                    "Defer manual stop-the-world GC calls during active combat frames",
                );
                ui.end_row();

                ui.label("Low-Latency Rollback Netcode Socket");
                ui.checkbox(
                    &mut self.cfg.fast_net,
                    "Dedicated UDP receive ringbuffer thread + 512KB buffers + DSCP EF QoS",
                );
                ui.end_row();

                ui.label("Wwise Audio Bridge");
                egui::ComboBox::from_id_salt("audio_mode")
                    .selected_text(&self.cfg.audio_mode)
                    .show_ui(ui, |ui| {
                        for a in ["async-helper", "native", "muted"] {
                            ui.selectable_value(&mut self.cfg.audio_mode, a.to_string(), a);
                        }
                    });
                ui.end_row();

                ui.label("Performance Overlay (HUD)");
                ui.horizontal(|ui| {
                    egui::ComboBox::from_id_salt("perf_overlay")
                        .selected_text(&self.cfg.perf_overlay)
                        .show_ui(ui, |ui| {
                            for (val, desc) in [
                                ("off", "off (disabled)"),
                                ("compact", "compact (FPS, frametime, CPU/GPU, RAM)"),
                                ("full", "full (+ percentiles, sim/render, GC, graph)"),
                            ] {
                                ui.selectable_value(&mut self.cfg.perf_overlay, val.to_string(), desc);
                            }
                        });
                    ui.label(RichText::new("F10 cycles live in-game").weak().size(11.5));
                });
                ui.end_row();

                ui.label("Overlay Corner");
                ui.add_enabled_ui(self.cfg.perf_overlay != "off", |ui| {
                    egui::ComboBox::from_id_salt("perf_overlay_pos")
                        .selected_text(&self.cfg.perf_overlay_pos)
                        .show_ui(ui, |ui| {
                            for p in ["top-left", "top-right", "bottom-left", "bottom-right"] {
                                ui.selectable_value(&mut self.cfg.perf_overlay_pos, p.to_string(), p);
                            }
                        });
                });
                ui.end_row();

                ui.label("Offline Mode");
                ui.checkbox(&mut self.cfg.offline_mode, "Launch isolated from Ubisoft servers");
                ui.end_row();

                ui.label("Extra Launch Flags");
                ui.text_edit_singleline(&mut self.extra_args_buf);
                ui.end_row();
            });

        ui.add_space(12.0);
        ui.horizontal(|ui| {
            if ui.button("Save Settings").clicked() {
                self.persist_config();
            }
            if ui.button("Reset Defaults").clicked() {
                self.cfg = DopamineConfig::default();
                self.extra_args_buf.clear();
                self.persist_config();
            }
        });
    }

    fn ui_mods(&mut self, ui: &mut egui::Ui) {
        ui.heading("Local Mod Overrides");
        ui.label(
            "Place mod folders under build/mods/<ModName>/ (e.g. map art, SWF, or language overrides). \
             DopamineBH activates them via symlinks in build/mods-active/ without modifying your Steam install.",
        );
        ui.add_space(6.0);
        ui.horizontal(|ui| {
            if ui.button("Refresh Mods").clicked() {
                self.mods = scan_mods(&self.root);
            }
            if ui.button("Create Mods Folder").clicked() {
                let _ = fs::create_dir_all(self.root.join("build/mods"));
                self.mods = scan_mods(&self.root);
                self.status_banner = format!("Mods directory ready: {}", self.root.join("build/mods").display());
            }
        });
        ui.separator();

        if self.mods.is_empty() {
            ui.label("No local mods found in build/mods/.");
            return;
        }
        let mods_clone = self.mods.clone();
        for m in mods_clone {
            let mut enabled = m.enabled;
            ui.horizontal(|ui| {
                if ui.checkbox(&mut enabled, RichText::new(&m.name).strong()).changed() {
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
                ui.label(RichText::new(format!("({} files)", m.file_count)).weak());
            });
        }
    }

    fn ui_telemetry(&mut self, ui: &mut egui::Ui) {
        ui.heading("Frame-Time Telemetry & Benchmarks");
        ui.horizontal(|ui| {
            if ui.button("Refresh Now").clicked() {
                self.refresh_disk_state();
            }
            if ui
                .add_enabled(!self.runner.is_busy() && self.client_built(), egui::Button::new("Run 20s Benchmark"))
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
        });
        ui.add_space(8.0);

        if let Some(ref t) = self.telemetry {
            egui::Grid::new("telem_stats").num_columns(4).spacing([20.0, 8.0]).show(ui, |ui| {
                ui.label(RichText::new(format!("FPS: {:.1}", t.fps)).strong().size(16.0));
                ui.label(format!("Avg: {:.2} ms", t.avg_ms));
                ui.label(format!("p50: {:.2} ms", t.p50_ms));
                ui.label(format!("p95: {:.2} ms", t.p95_ms));
                ui.end_row();
                ui.label(format!("p99: {:.2} ms", t.p99_ms));
                ui.label(format!("Max: {:.2} ms", t.max_ms));
                ui.label(format!("Hitches (>25ms): {}", t.hitches));
                ui.label(format!("GC Heap: {:.1} MiB (deferred: {})", t.memory_mb, t.suppressed_gc_calls));
                ui.end_row();
                ui.label(if t.cpu_percent >= 0.0 {
                    format!("CPU: {:.1}%", t.cpu_percent)
                } else {
                    "CPU: --".to_string()
                });
                ui.label(if t.gpu_percent >= 0.0 {
                    format!("GPU: {:.1}%", t.gpu_percent)
                } else {
                    "GPU: --".to_string()
                });
                ui.label(if t.rss_mb > 0.0 {
                    format!("Process RAM: {:.1} MiB", t.rss_mb)
                } else {
                    "Process RAM: --".to_string()
                });
                ui.label(format!("Renderer: {}", t.renderer));
                ui.end_row();
            });
            ui.add_space(10.0);
            if t.frame_history_ms.len() >= 2 {
                let hist: VecDeque<f64> = t.frame_history_ms.iter().copied().collect();
                draw_sparkline(ui, "Recent Frame Times (ms)", &hist, Color32::from_rgb(120, 210, 255));
                ui.add_space(8.0);
            }
            draw_sparkline(ui, "FPS Trend", &self.fps_history, Color32::from_rgb(90, 225, 140));
            ui.add_space(8.0);
            draw_sparkline(ui, "p99 Frame Time (ms)", &self.p99_history, Color32::from_rgb(245, 185, 80));
        } else {
            ui.label("No telemetry file found yet. Run the native client or benchmark to populate dopamine-telemetry.json.");
        }
    }

    fn ui_diagnostics(&mut self, ui: &mut egui::Ui) {
        ui.heading("Logs & Toolchain Diagnostics");
        ui.horizontal(|ui| {
            let busy = self.runner.is_busy();
            if ui.add_enabled(!busy, egui::Button::new("Run Doctor")).clicked() {
                self.run_action("Doctor", vec!["doctor".to_string()]);
            }
            if ui.add_enabled(!busy, egui::Button::new("Run All Tests")).clicked() {
                self.run_action("Test Suite", vec!["test".to_string()]);
            }
            if ui.button("Clear Console").clicked() {
                self.logs.clear();
            }
        });
        ui.separator();
        egui::ScrollArea::vertical().stick_to_bottom(true).show(ui, |ui| {
            for line in &self.logs {
                ui.label(RichText::new(line).monospace().size(11.5));
            }
        });
    }
}

fn draw_sparkline(ui: &mut egui::Ui, title: &str, data: &VecDeque<f64>, color: Color32) {
    ui.label(RichText::new(title).strong());
    let desired = Vec2::new(ui.available_width().max(300.0), 90.0);
    let (rect, _) = ui.allocate_exact_size(desired, egui::Sense::hover());
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, 4.0, Color32::from_gray(24));
    painter.rect_stroke(rect, 4.0, Stroke::new(1.0_f32, Color32::from_gray(55)), egui::StrokeKind::Inside);

    if data.len() < 2 {
        return;
    }
    let min_v = data.iter().copied().fold(f64::INFINITY, f64::min);
    let max_v = data.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let span = (max_v - min_v).max(1.0);
    let pad = 8.0;
    let inner = Rect::from_min_max(
        Pos2::new(rect.left() + pad, rect.top() + pad),
        Pos2::new(rect.right() - pad, rect.bottom() - pad),
    );
    let step_x = inner.width() / (data.len() - 1) as f32;

    let mut prev: Option<Pos2> = None;
    for (i, &val) in data.iter().enumerate() {
        let x = inner.left() + i as f32 * step_x;
        let norm = ((val - min_v) / span) as f32;
        let y = inner.bottom() - norm * inner.height();
        let pt = Pos2::new(x, y);
        if let Some(p0) = prev {
            painter.line_segment([p0, pt], Stroke::new(1.8_f32, color));
        }
        prev = Some(pt);
    }
}

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("DopamineBH Studio")
            .with_inner_size([1020.0, 680.0])
            .with_min_inner_size([820.0, 560.0]),
        ..Default::default()
    };
    eframe::run_native(
        "DopamineBH Studio",
        options,
        Box::new(|_cc| Ok(Box::new(StudioApp::new()))),
    )
}
