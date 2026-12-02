#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use dopamine_launcher_core::{
    run_launcher,
    theme::setting_row,
    DopamineConfig, PlatformLauncher,
};
use eframe::egui::{self, Color32};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub struct WindowsLauncher;

impl Default for WindowsLauncher {
    fn default() -> Self {
        Self
    }
}

impl PlatformLauncher for WindowsLauncher {
    fn os_id(&self) -> &'static str {
        "windows"
    }

    fn window_title(&self) -> &'static str {
        "DopamineBH Studio — Windows"
    }

    fn edition_badge(&self) -> String {
        "WINDOWS x64".to_string()
    }

    fn accent_color(&self) -> Color32 {
        Color32::from_rgb(129, 140, 248)
    }

    fn default_renderer(&self) -> &'static str {
        "dx11"
    }

    fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
        &[("dx11", "Direct3D 11")]
    }

    fn default_audio_mode(&self) -> &'static str {
        "native"
    }

    fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
        &[
            ("native", "Native In-Process Wwise DLL"),
            ("muted", "Muted (Silent Stub)"),
        ]
    }

    fn client_binary_name(&self) -> &'static str {
        "DopamineBH.exe"
    }

    fn updater_asset_name(&self) -> String {
        dopamine_launcher_core::updater::updater_asset_name_for("windows", std::env::consts::ARCH)
    }

    fn python_command(&self) -> &'static str {
        "python"
    }

    fn steam_game_candidates(&self) -> Vec<PathBuf> {
        let mut out = Vec::new();
        if let Ok(pf) = std::env::var("ProgramFiles(x86)") {
            out.push(PathBuf::from(pf).join("Steam/steamapps/common/Brawlhalla"));
        }
        if let Ok(pf) = std::env::var("ProgramFiles") {
            out.push(PathBuf::from(pf).join("Steam/steamapps/common/Brawlhalla"));
        }
        out
    }

    fn exclusive_section_title(&self) -> &'static str {
        "Windows Exclusive"
    }

    fn exclusive_section_subtitle(&self) -> &'static str {
        "Win32 1ms high-resolution multimedia timer, thread boost, and HashLink GC worker priority."
    }

    fn render_exclusive_settings(&mut self, ui: &mut egui::Ui, cfg: &mut DopamineConfig) {
        setting_row(
            ui,
            "High-Priority Thread & 1ms Timer",
            "Enables timeBeginPeriod(1), WaitableTimerEx(HIGH_RESOLUTION), and THREAD_PRIORITY_HIGHEST.",
            |ui| {
                ui.checkbox(&mut cfg.pcore_qos, "");
            },
        );
        ui.separator();

        setting_row(
            ui,
            "GC Worker Thread Priority",
            "Sets HL_GC_THREAD_PRIORITY for parallel HashLink GC mark threads on Windows.",
            |ui| {
                let selected_label = match cfg.windows.gc_thread_priority.as_str() {
                    "above-normal" => "Above Normal (+1)",
                    "below-normal" => "Below Normal (-1)",
                    _ => "Normal (0)",
                };
                egui::ComboBox::from_id_salt("win_gc_prio")
                    .selected_text(selected_label)
                    .show_ui(ui, |ui| {
                        for (val, lbl) in [
                            ("normal", "Normal (0)"),
                            ("above-normal", "Above Normal (+1)"),
                            ("below-normal", "Below Normal (-1)"),
                        ] {
                            ui.selectable_value(
                                &mut cfg.windows.gc_thread_priority,
                                val.to_string(),
                                lbl,
                            );
                        }
                    });
            },
        );
    }

    fn sidebar_highlights(&self, cfg: &DopamineConfig) -> Vec<(String, String)> {
        vec![
            (
                "Win32 Boost".to_string(),
                if cfg.pcore_qos { "ON" } else { "OFF" }.to_string(),
            ),
            (
                "GC Prio".to_string(),
                cfg.windows.gc_thread_priority.to_uppercase(),
            ),
        ]
    }

    fn open_folder(&self, path: &Path) -> Result<(), String> {
        Command::new("explorer")
            .arg(path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map(|_| ())
            .map_err(|e| format!("Failed to launch Explorer: {e}"))
    }

    fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String> {
        pick_mod_archive_windows
    }
}

fn pick_mod_archive_windows() -> Result<Option<PathBuf>, String> {
    let script = concat!(
        "Add-Type -AssemblyName System.Windows.Forms; ",
        "$f = New-Object System.Windows.Forms.OpenFileDialog; ",
        "$f.Title = 'Add Brawlhalla Mod'; ",
        "$f.Filter = 'Brawlhalla Mods (*.zip;*.rar;*.bmod;*.swf)|*.zip;*.rar;*.bmod;*.swf|All Files (*.*)|*.*'; ",
        "if ($f.ShowDialog() -eq 'OK') { [Console]::Out.Write($f.FileName) }"
    );
    let output = Command::new("powershell")
        .args(["-NoProfile", "-Sta", "-Command", script])
        .output()
        .map_err(|e| format!("Failed to open Windows file dialog: {e}"))?;
    if !output.status.success() {
        return Ok(None);
    }
    let chosen = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if chosen.is_empty() {
        Ok(None)
    } else {
        Ok(Some(PathBuf::from(chosen)))
    }
}

fn main() -> eframe::Result<()> {
    run_launcher(WindowsLauncher)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_launcher_supports_directx_and_native_wwise() {
        let l = WindowsLauncher;
        assert_eq!(l.os_id(), "windows");
        assert_eq!(l.default_renderer(), "dx11");
        assert_eq!(l.default_audio_mode(), "native");
        assert_eq!(l.client_binary_name(), "DopamineBH.exe");
        assert!(l.supported_renderers().iter().any(|(id, _)| *id == "dx11"));
        assert!(!l.supported_renderers().iter().any(|(id, _)| *id == "dx12"));
        assert!(!l.supported_renderers().iter().any(|(id, _)| *id == "metal"));
    }
}
