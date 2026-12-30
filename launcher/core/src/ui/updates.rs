use crate::app::StudioApp;
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, accent_card, card, danger_button, page_header, pill, primary_button, secondary_button,
    section_header, setting_row, toggle, BG_TERMINAL, STATUS_ERR, STATUS_OK, STATUS_WARN,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY,
};
use crate::ui::render_console_box;
use crate::uninstaller::{spawn_uninstaller, UninstallPlan};
use crate::updater::update_repo;
use eframe::egui::{self, Color32, Margin, Pos2, RichText, Stroke, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_updates(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();
        let checking = self.update_check_rx.is_some();
        let expected_asset = self.platform.updater_asset_name();

        let subtitle = if self.in_flatpak {
            "Flatpak installs are read-only under /app. Check for new releases here and install updates via Flatpak."
        } else {
            "Pull the latest OS updater binary from GitHub Releases to update dependencies, pull modifications, and rebuild DopamineBH Studio."
        };
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Updates", subtitle);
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
                } else if self.in_flatpak {
                    pill(ui, "FLATPAK MANAGED", accent);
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
                    let detail_line = if self.in_flatpak {
                        format!(
                            "{}  |  Repo: {}  |  Self-updater disabled (read-only /app)",
                            self.install_mode,
                            update_repo(),
                        )
                    } else {
                        format!(
                            "{}  |  Repo: {}  |  Updater asset: {}",
                            self.install_mode,
                            update_repo(),
                            expected_asset
                        )
                    };
                    ui.label(
                        RichText::new(detail_line)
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

            let mut start_update = false;
            let mut do_restart = false;
            let mut copied_banner: Option<String> = None;

            if let Some(ref info) = self.update_check {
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
                if self.in_flatpak {
                    ui.label(
                        RichText::new(
                            "Running inside Flatpak: download the latest DopamineBH-linux-x86_64.flatpak from GitHub Releases and install it with Flatpak (your build/, .tools/, mods, and config in $XDG_DATA_HOME are preserved).",
                        )
                        .size(12.0)
                        .color(TEXT_SECONDARY),
                    );
                } else {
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
                                "Ignored {} Setup/bundle asset(s): {}",
                                info.skipped_installers.len(),
                                info.skipped_installers.join(", ")
                            ))
                            .size(11.5)
                            .color(TEXT_MUTED),
                        );
                    }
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
                    if self.in_flatpak {
                        let update_cmd = "flatpak install --user DopamineBH-linux-x86_64.flatpak";
                        if secondary_button(
                            ui,
                            "Copy Flatpak Update Command",
                            Vec2::new(240.0, 36.0),
                            true,
                        )
                        .clicked()
                        {
                            ctx.copy_text(update_cmd.to_string());
                            copied_banner = Some(format!("Copied: {update_cmd}"));
                        }
                        if !info.html_url.trim().is_empty()
                            && secondary_button(
                                ui,
                                "Copy Release URL",
                                Vec2::new(150.0, 36.0),
                                true,
                            )
                            .clicked()
                        {
                            ctx.copy_text(info.html_url.clone());
                            copied_banner = Some(format!("Copied: {}", info.html_url));
                        }
                    } else {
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
                            start_update = true;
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
                            do_restart = true;
                        }
                    }
                });
            }
            if let Some(banner) = copied_banner {
                self.status_banner = banner;
            }
            if start_update {
                if let Some(info) = self.update_check.clone() {
                    self.start_updater_run(info);
                }
            }
            if do_restart {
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

        ui.add_space(14.0);

        if self.in_flatpak {
            card(ui, |ui| {
                section_header(
                    ui,
                    "Flatpak Update Instructions",
                    "Flatpak manages the immutable /app payload; Studio cannot overwrite itself in place.",
                    Some(("SANDBOX", accent)),
                );
                ui.label(
                    RichText::new("flatpak install --user DopamineBH-linux-x86_64.flatpak")
                        .monospace()
                        .size(12.0)
                        .color(TEXT_PRIMARY),
                );
                ui.add_space(4.0);
                ui.label(
                    RichText::new(
                        "If installed from a Flatpak remote, run `flatpak update io.github.dopamine_apostols.DopamineBH`. Your build outputs, .tools/, mods, and config in your Flatpak data folder are preserved.",
                    )
                    .size(12.0)
                    .color(TEXT_SECONDARY),
                );
            });
        } else {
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
        }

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

        ui.add_space(14.0);
        self.ui_uninstall_card(ui, ctx, accent, busy);
        self.ui_uninstall_confirm_dialog(ctx, busy);
    }

    fn ui_uninstall_card(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        accent: Color32,
        busy: bool,
    ) {
        let mut copied_banner: Option<String> = None;
        let plan = self.uninstall_plan.clone();
        card(ui, |ui| match plan {
            UninstallPlan::Flatpak {
                uninstall_cmd,
                purge_data_cmd,
            } => {
                section_header(
                    ui,
                    "Uninstall DopamineBH",
                    "Flatpak installs are sandboxed and cannot uninstall themselves. Run one of these commands in your terminal (Steam and Brawlhalla are never touched).",
                    Some(("FLATPAK", accent)),
                );
                ui.label(
                    RichText::new(uninstall_cmd)
                        .monospace()
                        .size(12.0)
                        .color(TEXT_PRIMARY),
                );
                ui.add_space(4.0);
                ui.label(
                    RichText::new(
                        "Removes the Flatpak app while preserving build outputs, .tools/, mods, and config in your Flatpak data folder.",
                    )
                    .size(11.5)
                    .color(TEXT_SECONDARY),
                );
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    if secondary_button(ui, "Copy Uninstall Command", Vec2::new(210.0, 34.0), true)
                        .clicked()
                    {
                        ctx.copy_text(uninstall_cmd.to_string());
                        copied_banner = Some(format!("Copied: {uninstall_cmd}"));
                    }
                    if secondary_button(ui, "Copy Purge Command", Vec2::new(190.0, 34.0), true)
                        .clicked()
                    {
                        ctx.copy_text(purge_data_cmd.to_string());
                        copied_banner = Some(format!("Copied: {purge_data_cmd}"));
                    }
                });
                ui.add_space(4.0);
                ui.label(
                    RichText::new(format!(
                        "To also delete Flatpak user data: {purge_data_cmd}"
                    ))
                    .monospace()
                    .size(11.0)
                    .color(TEXT_MUTED),
                );
            }
            UninstallPlan::Script { script_path, .. } => {
                section_header(
                    ui,
                    "Uninstall DopamineBH",
                    "Launches the installer-generated uninstaller script and closes DopamineBH Studio. Steam and Brawlhalla are never modified.",
                    None,
                );
                ui.horizontal(|ui| {
                    ui.vertical(|ui| {
                        ui.set_max_width((ui.available_width() - 250.0).max(220.0));
                        ui.label(
                            RichText::new(format!("Uninstaller: {}", script_path.display()))
                                .monospace()
                                .size(11.5)
                                .color(TEXT_MUTED),
                        );
                        if busy {
                            ui.label(
                                RichText::new(
                                    "Wait for the active task to finish before uninstalling.",
                                )
                                .size(11.5)
                                .color(STATUS_WARN),
                            );
                        }
                    });
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if danger_button(ui, "Uninstall DopamineBH", Vec2::new(220.0, 36.0), !busy)
                            .clicked()
                        {
                            self.uninstall_confirm_open = true;
                            self.uninstall_purge_data = false;
                            self.uninstall_error = None;
                        }
                    });
                });
            }
            UninstallPlan::Unavailable {
                expected_path,
                is_git_checkout,
            } => {
                let subtitle = if is_git_checkout {
                    "Running from a Git checkout — automatic uninstall is disabled so your repository cannot be deleted accidentally."
                } else {
                    "No installer-generated uninstaller script was found in this installation directory."
                };
                section_header(ui, "Uninstall DopamineBH", subtitle, None);
                ui.horizontal(|ui| {
                    ui.vertical(|ui| {
                        ui.set_max_width((ui.available_width() - 250.0).max(220.0));
                        ui.label(
                            RichText::new(format!("Expected: {}", expected_path.display()))
                                .monospace()
                                .size(11.5)
                                .color(TEXT_MUTED),
                        );
                    });
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        let _ = danger_button(
                            ui,
                            "Uninstall DopamineBH",
                            Vec2::new(220.0, 36.0),
                            false,
                        );
                    });
                });
            }
        });
        if let Some(banner) = copied_banner {
            self.status_banner = banner;
        }
    }

    fn ui_uninstall_confirm_dialog(&mut self, ctx: &egui::Context, busy: bool) {
        if !self.uninstall_confirm_open {
            return;
        }
        let UninstallPlan::Script {
            os_id,
            script_path,
            target_display,
            separate_data_dir,
        } = self.uninstall_plan.clone()
        else {
            self.uninstall_confirm_open = false;
            return;
        };

        let screen = ctx.screen_rect();
        egui::Area::new(egui::Id::new("uninstall_confirm_backdrop"))
            .order(egui::Order::Middle)
            .fixed_pos(Pos2::ZERO)
            .show(ctx, |ui| {
                let (rect, _) = ui.allocate_exact_size(screen.size(), egui::Sense::click());
                ui.painter().rect_filled(
                    rect,
                    egui::CornerRadius::ZERO,
                    Color32::from_rgba_unmultiplied(2, 11, 29, 195),
                );
            });

        let mut close_dialog = false;
        let mut confirm_uninstall = false;

        let dialog_w = 520.0_f32.min((screen.width() - 48.0).max(280.0));
        egui::Area::new(egui::Id::new("uninstall_confirm_dialog"))
            .order(egui::Order::Foreground)
            .anchor(egui::Align2::CENTER_CENTER, Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_width(dialog_w);
                theme::panel(ui, 22, 16.0, |ui| {
                    ui.label(theme::heavy("Uninstall DopamineBH?", 24.0).color(STATUS_ERR));
                    ui.add_space(6.0);
                    ui.label(
                        RichText::new("DopamineBH Studio will close and launch the uninstaller to remove:")
                            .size(13.0)
                            .color(TEXT_PRIMARY),
                    );
                    ui.add_space(8.0);

                    match os_id.as_str() {
                        "macos" => {
                            bullet_line(ui, &format!("Application bundle: {target_display}"));
                            if let Some(ref data_dir) = separate_data_dir {
                                ui.add_space(8.0);
                                ui.checkbox(
                                    &mut self.uninstall_purge_data,
                                    format!(
                                        "Also remove user data ({})",
                                        data_dir.display()
                                    ),
                                );
                            }
                        }
                        "windows" => {
                            bullet_line(
                                ui,
                                &format!(
                                    "Installation folder (Studio, pipeline, .tools/, builds, mods, config): {target_display}"
                                ),
                            );
                            bullet_line(ui, "Start Menu and Desktop shortcuts (DopamineBH Studio.lnk)");
                            bullet_line(
                                ui,
                                "Installed Apps registry entry (HKCU\\...\\Uninstall\\DopamineBH)",
                            );
                        }
                        _ => {
                            bullet_line(
                                ui,
                                &format!(
                                    "Installation folder (Studio, pipeline, .tools/, builds, mods, config): {target_display}"
                                ),
                            );
                            bullet_line(ui, "CLI symlink (~/.local/bin/dopamine-studio)");
                            bullet_line(
                                ui,
                                "Application menu entry and Desktop shortcut (if present)",
                            );
                        }
                    }

                    ui.add_space(10.0);
                    ui.label(
                        RichText::new(format!("Script: {}", script_path.display()))
                            .monospace()
                            .size(11.0)
                            .color(TEXT_MUTED),
                    );
                    ui.add_space(10.0);
                    egui::Frame::new()
                        .fill(BG_TERMINAL)
                        .stroke(Stroke::new(1.5_f32, theme::with_alpha(STATUS_OK, 120)))
                        .inner_margin(Margin::same(10))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());
                            ui.label(
                                RichText::new(
                                    "Your Steam and Brawlhalla installations will NOT be modified or removed.",
                                )
                                .size(12.5)
                                .color(STATUS_OK),
                            );
                        });

                    if let Some(ref err) = self.uninstall_error {
                        ui.add_space(8.0);
                        ui.label(RichText::new(err).size(12.0).color(STATUS_ERR));
                    }

                    ui.add_space(16.0);
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if danger_button(
                            ui,
                            "Confirm Uninstall",
                            Vec2::new(180.0, 36.0),
                            !busy,
                        )
                        .clicked()
                        {
                            confirm_uninstall = true;
                        }
                        if secondary_button(ui, "Cancel", Vec2::new(104.0, 36.0), true).clicked() {
                            close_dialog = true;
                        }
                    });
                });
            });

        if close_dialog {
            self.uninstall_confirm_open = false;
            self.uninstall_error = None;
            return;
        }
        if confirm_uninstall {
            match spawn_uninstaller(&self.uninstall_plan, self.uninstall_purge_data) {
                Ok(()) => {
                    self.uninstall_confirm_open = false;
                    self.uninstall_error = None;
                    self.status_banner =
                        "Uninstaller launched — closing DopamineBH Studio...".to_string();
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
                Err(e) => {
                    self.uninstall_error = Some(e.clone());
                    self.status_banner = format!("Uninstall failed to start: {e}");
                }
            }
        }
    }
}

fn bullet_line(ui: &mut egui::Ui, text: &str) {
    ui.horizontal_wrapped(|ui| {
        ui.label(RichText::new("•").size(13.0).color(STATUS_ERR));
        ui.label(RichText::new(text).size(12.5).color(TEXT_SECONDARY));
    });
}
