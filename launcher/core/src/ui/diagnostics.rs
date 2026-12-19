use crate::app::StudioApp;
use crate::platform::PlatformLauncher;
use crate::theme::{card, page_header, primary_button, secondary_button, TEXT_MUTED};
use crate::ui::render_console_box;
use eframe::egui::{self, RichText, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_diagnostics(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let busy = self.runner.is_busy();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(ui, "Diagnostics & Toolchain", "");
                let info_line = if self.data_root != self.root {
                    format!(
                        "App: {}   |   Data: {}   |   OS Launcher: {}{}",
                        self.root.display(),
                        self.data_root.display(),
                        self.platform.os_id(),
                        if self.in_flatpak { " (Flatpak)" } else { "" }
                    )
                } else {
                    format!(
                        "Workspace: {}   |   OS Launcher: {}",
                        self.root.display(),
                        self.platform.os_id()
                    )
                };
                ui.label(
                    RichText::new(info_line)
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
            if secondary_button(
                ui,
                "Clear Console",
                Vec2::new(124.0, 34.0),
                !self.logs.is_empty(),
            )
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
