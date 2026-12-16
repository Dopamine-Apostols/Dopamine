use crate::app::StudioApp;
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, accent_card, card, page_header, pill, primary_button, secondary_button, section_header,
    setting_row, toggle, BG_TERMINAL, STATUS_ERR, STATUS_OK, STATUS_WARN, TEXT_MUTED, TEXT_PRIMARY,
    TEXT_SECONDARY,
};
use crate::ui::render_console_box;
use crate::updater::update_repo;
use eframe::egui::{self, Margin, RichText, Stroke, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_updates(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();
        let checking = self.update_check_rx.is_some();
        let expected_asset = self.platform.updater_asset_name();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(
                    ui,
                    "Updates",
                    "Pull the latest OS updater binary from GitHub Releases to update dependencies, pull modifications, and rebuild DopamineBH Studio.",
                );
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
                        format!(
                            "Latest Release: {} ({})",
                            info.latest_tag, info.release_name
                        )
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
}
