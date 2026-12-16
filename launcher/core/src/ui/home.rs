use crate::app::{build_run_args, StudioApp};
use crate::config::discover_game_dir;
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, accent_card, card, kpi_tile, page_header, pill, primary_button, secondary_button,
    STATUS_OK, STATUS_WARN, TEXT_MUTED, TEXT_PRIMARY,
};
use crate::ui::render_console_box;
use eframe::egui::{self, RichText, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_dashboard(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let built = self.client_built();
        let busy = self.runner.is_busy();

        // Page header
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(
                    ui,
                    "Dashboard",
                    "Build, launch, and monitor your native Brawlhalla client.",
                );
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
                    &format!(
                        "p50 {:.2}  |  p95 {:.2}  |  {} hitches",
                        t.p50_ms, t.p95_ms, t.hitches
                    ),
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
                    &format!(
                        "GC {:.1} MiB  |  {} deferred",
                        t.memory_mb, t.suppressed_gc_calls
                    ),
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
}
