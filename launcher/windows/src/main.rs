#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use dopamine_launcher_core::{
    run_launcher,
    theme::{self, setting_row, toggle},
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
        theme::CYAN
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
                toggle(ui, &mut cfg.pcore_qos);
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
    use std::ffi::OsString;
    use std::sync::{Mutex, MutexGuard};

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    struct EnvGuard {
        _lock: MutexGuard<'static, ()>,
        saved: Vec<(String, Option<OsString>)>,
    }

    impl EnvGuard {
        fn new(keys: &[&str]) -> Self {
            let lock = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
            let saved = keys
                .iter()
                .map(|k| ((*k).to_string(), std::env::var_os(k)))
                .collect();
            Self { _lock: lock, saved }
        }

        fn set(&self, key: &str, val: impl AsRef<std::ffi::OsStr>) {
            std::env::set_var(key, val);
        }

        fn remove(&self, key: &str) {
            std::env::remove_var(key);
        }
    }

    impl Drop for EnvGuard {
        fn drop(&mut self) {
            for (k, v) in self.saved.iter().rev() {
                match v {
                    Some(val) => std::env::set_var(k, val),
                    None => std::env::remove_var(k),
                }
            }
        }
    }

    #[test]
    fn windows_launcher_supports_directx_and_native_wwise() {
        let l = WindowsLauncher;
        assert_eq!(l.os_id(), "windows");
        assert_eq!(l.window_title(), "DopamineBH Studio — Windows");
        assert_eq!(l.edition_badge(), "WINDOWS x64");
        assert_eq!(l.accent_color(), theme::CYAN);
        assert_eq!(l.default_renderer(), "dx11");
        assert_eq!(l.default_audio_mode(), "native");
        assert_eq!(l.client_binary_name(), "DopamineBH.exe");
        assert_eq!(l.python_command(), "python");
        assert_eq!(l.exclusive_section_title(), "Windows Exclusive");
        assert!(l.exclusive_section_subtitle().contains("Win32"));
        assert!(l.updater_asset_name().contains("windows"));
        let _picker = l.mod_archive_picker();

        assert!(l.supported_renderers().iter().any(|(id, _)| *id == "dx11"));
        assert!(!l.supported_renderers().iter().any(|(id, _)| *id == "dx12"));
        assert!(!l.supported_renderers().iter().any(|(id, _)| *id == "metal"));
        assert!(l
            .supported_audio_modes()
            .iter()
            .any(|(id, _)| *id == "native"));
        assert!(l
            .supported_audio_modes()
            .iter()
            .any(|(id, _)| *id == "muted"));
    }

    #[test]
    fn steam_game_candidates_reads_program_files_env() {
        let env = EnvGuard::new(&["ProgramFiles(x86)", "ProgramFiles"]);
        let l = WindowsLauncher;

        env.remove("ProgramFiles(x86)");
        env.remove("ProgramFiles");
        assert!(l.steam_game_candidates().is_empty());

        env.set("ProgramFiles(x86)", r"C:\Program Files (x86)");
        assert_eq!(
            l.steam_game_candidates(),
            vec![PathBuf::from(r"C:\Program Files (x86)").join("Steam/steamapps/common/Brawlhalla")]
        );

        env.set("ProgramFiles", r"C:\Program Files");
        let cands = l.steam_game_candidates();
        assert_eq!(cands.len(), 2);
        assert_eq!(
            cands[1],
            PathBuf::from(r"C:\Program Files").join("Steam/steamapps/common/Brawlhalla")
        );
    }

    #[test]
    fn sidebar_highlights_reflect_boost_and_gc_priority() {
        let l = WindowsLauncher;
        let mut cfg = DopamineConfig {
            pcore_qos: true,
            ..DopamineConfig::default()
        };
        cfg.windows.gc_thread_priority = "above-normal".to_string();
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("Win32 Boost".to_string(), "ON".to_string()),
                ("GC Prio".to_string(), "ABOVE-NORMAL".to_string()),
            ]
        );

        cfg.pcore_qos = false;
        cfg.windows.gc_thread_priority = "below-normal".to_string();
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("Win32 Boost".to_string(), "OFF".to_string()),
                ("GC Prio".to_string(), "BELOW-NORMAL".to_string()),
            ]
        );
    }

    #[test]
    fn render_exclusive_settings_headless_all_gc_priorities() {
        let ctx = egui::Context::default();
        theme::apply_theme(&ctx, theme::CYAN);
        let mut l = WindowsLauncher;
        let mut cfg = DopamineConfig::default();

        for (qos, prio) in [
            (true, "normal"),
            (true, "above-normal"),
            (false, "below-normal"),
        ] {
            cfg.pcore_qos = qos;
            cfg.windows.gc_thread_priority = prio.to_string();
            let _ = ctx.run(egui::RawInput::default(), |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| {
                    l.render_exclusive_settings(ui, &mut cfg);
                });
            });
        }
    }
}
