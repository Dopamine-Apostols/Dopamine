mod diagnostics;
mod home;
mod mods;
mod settings;
mod telemetry;
mod updates;

use crate::app::{StudioApp, Tab};
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, nav_button, status_dot_pill, BG_TERMINAL, STATUS_ERR, STATUS_OK, STATUS_WARN, TEXT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY,
};
use eframe::egui::{self, Color32, Margin, RichText, Stroke};
use std::collections::VecDeque;

impl<P: PlatformLauncher> StudioApp<P> {
    /// Window chrome: arena background, sidebar, footer and the current page.
    pub(crate) fn render_shell(&mut self, ctx: &egui::Context) {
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
            .frame(egui::Frame::new().inner_margin(Margin {
                left: 4,
                right: 26,
                top: 20,
                bottom: 6,
            }))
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

pub(super) fn render_console_box(
    ui: &mut egui::Ui,
    logs: &VecDeque<String>,
    accent: Color32,
    height: f32,
) {
    egui::Frame::new()
        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.5_f32, theme::with_alpha(theme::CAPTION, 70)))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            let row_h = ui.text_style_height(&egui::TextStyle::Monospace).max(15.0);
            if logs.is_empty() {
                egui::ScrollArea::vertical()
                    .min_scrolled_height(height)
                    .max_height(height)
                    .show(ui, |ui| {
                        ui.label(
                            RichText::new(
                                "No output yet. Trigger a build, launch, or doctor check.",
                            )
                            .monospace()
                            .size(11.5)
                            .color(TEXT_MUTED),
                        );
                    });
            } else {
                egui::ScrollArea::both()
                    .stick_to_bottom(true)
                    .min_scrolled_height(height)
                    .max_height(height)
                    .show_rows(ui, row_h, logs.len(), |ui, range| {
                        for idx in range {
                            let line = &logs[idx];
                            let col = if line.starts_with("step ") {
                                accent
                            } else if line.starts_with("$ ") {
                                TEXT_PRIMARY
                            } else if line.contains("[err]")
                                || line.contains("FAILED")
                                || line.contains("ERROR")
                            {
                                STATUS_ERR
                            } else if line.contains("[PASS]")
                                || line.contains("complete")
                                || line.trim() == "OK"
                            {
                                STATUS_OK
                            } else {
                                TEXT_SECONDARY
                            };
                            ui.add(
                                egui::Label::new(
                                    RichText::new(line).monospace().size(11.5).color(col),
                                )
                                .wrap_mode(egui::TextWrapMode::Extend),
                            );
                        }
                    });
            }
        });
}
