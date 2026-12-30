use crate::app::StudioApp;
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, card, draw_area_chart, kpi_tile, page_header, pill, primary_button, secondary_button,
    toggle, STATUS_OK, STATUS_WARN, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY,
};
use eframe::egui::{self, RichText, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_telemetry(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();
        let built = self.client_built();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(
                    ui,
                    "Frame-Time Telemetry",
                    "Live metrics sampled from build/storage/dopamine-telemetry.json.",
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

        card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            theme::heavy("Anonymous Performance Sharing", 14.5).color(TEXT_PRIMARY),
                        );
                        if self.cfg.telemetry_opt_in {
                            pill(ui, "OPTED IN", STATUS_OK);
                        } else {
                            pill(ui, "OFF BY DEFAULT", TEXT_MUTED);
                        }
                    });
                    ui.add_space(2.0);
                    ui.label(
                        RichText::new(
                            "Opt in to send a post-session summary (OS, CPU/GPU family, renderer, audio mode, FPS / 1% low / frame-time percentiles, RSS RAM, CPU%) to help optimize DopamineBH. Zero personal or Steam data is ever collected.",
                        )
                        .size(12.0)
                        .color(TEXT_SECONDARY),
                    );
                });
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    let prev = self.cfg.telemetry_opt_in;
                    toggle(ui, &mut self.cfg.telemetry_opt_in);
                    if self.cfg.telemetry_opt_in != prev {
                        self.persist_config();
                    }
                });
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
                    if t.hitches == 0 {
                        STATUS_OK
                    } else {
                        STATUS_WARN
                    },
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
                        if t.rss_mb > 0.0 {
                            t.rss_mb
                        } else {
                            t.memory_mb
                        },
                        t.memory_mb
                    ),
                    TEXT_PRIMARY,
                );
            });

            ui.add_space(14.0);
            if t.frame_history_ms.len() >= 2 {
                let target = if self.cfg.fps_cap > 0 {
                    let ms = 1000.0 / self.cfg.fps_cap as f64;
                    Some((
                        ms,
                        if self.cfg.fps_cap == 120 {
                            "120 Hz (8.33 ms)"
                        } else {
                            "target cap"
                        },
                    ))
                } else {
                    None
                };
                draw_area_chart(
                    ui,
                    "Recent Frame Times",
                    " ms",
                    t.frame_history_ms.iter().copied(),
                    accent,
                    target,
                );
                ui.add_space(10.0);
            }
            draw_area_chart(
                ui,
                "Session FPS Trend",
                " fps",
                self.fps_history.iter().copied(),
                STATUS_OK,
                None,
            );
            ui.add_space(10.0);
            draw_area_chart(
                ui,
                "p99 Frame Time Trend",
                " ms",
                self.p99_history.iter().copied(),
                STATUS_WARN,
                None,
            );
        } else {
            card(ui, |ui| {
                ui.label(theme::heavy("No telemetry recorded yet", 17.5));
                ui.label(
                    RichText::new(
                        "Launch the client or run a benchmark to populate dopamine-telemetry.json.",
                    )
                    .size(12.0)
                    .color(TEXT_MUTED),
                );
            });
        }
    }
}
