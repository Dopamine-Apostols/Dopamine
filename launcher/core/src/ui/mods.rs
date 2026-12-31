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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{click_at, find_text_center, unique_temp_dir, TestPlatform};
    use std::sync::mpsc;

    #[test]
    fn ui_mods_covers_empty_actions_import_busy_and_mod_toggling() {
        let base = unique_temp_dir("dopamine_ui_mods");
        let ctx = egui::Context::default();
        theme::apply_theme(&ctx, theme::CYAN);
        let size = Vec2::new(1000.0, 720.0);
        let screen = egui::Rect::from_min_size(egui::Pos2::ZERO, size);

        let mut app = StudioApp::new(TestPlatform::default());
        app.data_root = base.clone();
        app.mods = scan_mods(&app.data_root);
        assert!(app.mods.is_empty());

        let render = |ctx: &egui::Context, app: &mut StudioApp<TestPlatform>| {
            egui::CentralPanel::default().show(ctx, |ui| app.ui_mods(ui));
        };

        // 1. Empty list: click Open Mod Folder (Ok), then Err, then Refresh List, then Add Mod
        let out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| render(ctx, &mut app),
        );
        let open_pos = find_text_center(&out.shapes, "OPEN MOD FOLDER").expect("open folder btn");
        let _ = click_at(&ctx, size, open_pos, |ctx| render(ctx, &mut app));
        assert!(app.status_banner.starts_with("Opened mods folder:"));
        assert!(base.join("build/mods").is_dir());

        app.platform.open_folder_err = Some("no file manager".into());
        let _ = click_at(&ctx, size, open_pos, |ctx| render(ctx, &mut app));
        assert!(app
            .status_banner
            .contains("Open folder error: no file manager"));
        app.platform.open_folder_err = None;

        // Add two mods on disk, then click Refresh List
        let mod_a = base.join("build/mods/AlphaMap/mapArt");
        fs::create_dir_all(&mod_a).unwrap();
        fs::write(mod_a.join("bg.png"), b"png").unwrap();
        fs::write(
            base.join("build/mods/Spear.bmod"),
            b"FWS\x0f\x08\x00\x00\x00",
        )
        .unwrap();

        let refresh_pos = find_text_center(&out.shapes, "REFRESH LIST").expect("refresh btn");
        let _ = click_at(&ctx, size, refresh_pos, |ctx| render(ctx, &mut app));
        assert_eq!(app.mods.len(), 2);

        // Enable first mod so both ACTIVE and DISABLED pills render
        let first_mod = app.mods[0].clone();
        set_mod_enabled(&base, &first_mod, true).unwrap();
        app.mods = scan_mods(&base);

        // Render with mod_import_rx active ("Adding Mod..." disabled button)
        let (_tx, rx) = mpsc::channel();
        app.mod_import_rx = Some(rx);
        let busy_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| render(ctx, &mut app),
        );
        assert!(find_text_center(&busy_out.shapes, "ADDING MOD...").is_some());
        app.mod_import_rx = None;

        // Click Add Mod button -> starts background import thread
        let list_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| render(ctx, &mut app),
        );
        assert!(find_text_center(&list_out.shapes, "ACTIVE").is_some());
        assert!(find_text_center(&list_out.shapes, "DISABLED").is_some());

        let add_pos = find_text_center(&list_out.shapes, "ADD MOD").expect("add mod btn");
        let _ = click_at(&ctx, size, add_pos, |ctx| render(ctx, &mut app));
        assert!(app.mod_import_rx.is_some());
        app.mod_import_rx = None;

        // Click the toggle immediately to the left of the first mod's label to disable it
        let name_upper = app.mods[0].name.to_uppercase();
        let name_pos = find_text_center(&list_out.shapes, &name_upper).expect("mod name");
        // Toggle is 50px wide directly to the left of the mod name
        let toggle_pos = egui::Pos2::new((name_pos.x - 75.0).max(20.0), name_pos.y);
        let _ = click_at(&ctx, size, toggle_pos, |ctx| render(ctx, &mut app));
        assert!(
            app.status_banner.contains("disabled") || app.status_banner.contains("enabled"),
            "unexpected status_banner after toggle click: {}",
            app.status_banner
        );

        let _ = fs::remove_dir_all(&base);
    }
}
