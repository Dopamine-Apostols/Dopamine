use crate::app::StudioApp;
use crate::config::{scan_mods, set_mod_enabled};
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, card, page_header, pill, primary_button, secondary_button, toggle, STATUS_OK, TEXT_MUTED,
    TEXT_PRIMARY,
};
use eframe::egui::{self, RichText, Vec2};
use std::fs;

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_mods(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(
                    ui,
                    "Local Mod Overrides",
                    "Non-destructive symlink overrides from build/mods/ into build/mods-active/ without modifying Steam files.",
                );
            });
        });

        ui.add_space(12.0);
        let importing = self.mod_import_rx.is_some();
        ui.horizontal(|ui| {
            if primary_button(
                ui,
                if importing {
                    "Adding Mod..."
                } else {
                    "Add Mod"
                },
                accent,
                Vec2::new(124.0, 34.0),
                !importing,
            )
            .clicked()
            {
                self.start_mod_import();
            }
            if secondary_button(ui, "Open Mod Folder", Vec2::new(146.0, 34.0), true).clicked() {
                let mods_dir = self.data_root.join("build/mods");
                if let Err(e) = fs::create_dir_all(&mods_dir) {
                    self.status_banner = format!("Failed to create mods folder: {e}");
                } else {
                    self.mods = scan_mods(&self.data_root);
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
                self.mods = scan_mods(&self.data_root);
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

        let mut toggled: Option<(usize, bool)> = None;
        for (idx, m) in self.mods.iter().enumerate() {
            card(ui, |ui| {
                let mut enabled = m.enabled;
                ui.horizontal(|ui| {
                    let flipped = toggle(ui, &mut enabled).changed();
                    ui.label(theme::heavy(&m.name, 17.0).color(TEXT_PRIMARY));
                    if flipped {
                        toggled = Some((idx, enabled));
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
        if let Some((idx, enabled)) = toggled {
            let m = &self.mods[idx];
            match set_mod_enabled(&self.data_root, m, enabled) {
                Ok(()) => {
                    self.status_banner = format!(
                        "Mod '{}' {}",
                        m.name,
                        if enabled { "enabled" } else { "disabled" }
                    );
                    self.mods = scan_mods(&self.data_root);
                }
                Err(e) => self.status_banner = format!("Mod toggle error: {e}"),
            }
        }
    }
}
