use dopamine_launcher_core::{
    run_launcher,
    theme::{self, dark_input, pill, setting_row, toggle, STATUS_OK, TEXT_MUTED},
    DopamineConfig, PlatformLauncher,
};
use eframe::egui::{self, Color32};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub struct LinuxLauncher {
    has_gamemode: bool,
    has_wine: bool,
}

impl Default for LinuxLauncher {
    fn default() -> Self {
        Self::new()
    }
}

impl LinuxLauncher {
    pub fn new() -> Self {
        Self {
            has_gamemode: binary_in_path("gamemoderun"),
            has_wine: binary_in_path("wine") || binary_in_path("wine64") || has_proton_wine(),
        }
    }
}

fn has_proton_wine() -> bool {
    let Ok(home) = std::env::var("HOME") else {
        return false;
    };
    let h = PathBuf::from(home);
    let roots = [
        h.join(".local/share/Steam"),
        h.join(".steam/steam"),
        h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"),
    ];
    for root in roots {
        for sub in ["compatibilitytools.d", "steamapps/common"] {
            let Ok(rd) = std::fs::read_dir(root.join(sub)) else {
                continue;
            };
            for entry in rd.flatten() {
                if sub == "steamapps/common"
                    && !entry.file_name().to_string_lossy().starts_with("Proton")
                {
                    continue;
                }
                let p = entry.path();
                if p.join("files/bin/wine").is_file() || p.join("dist/bin/wine").is_file() {
                    return true;
                }
            }
        }
    }
    false
}

fn parse_steam_library_vdf(content: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    for line in content.lines() {
        let mut quoted: Vec<String> = Vec::new();
        let mut chars = line.chars().peekable();
        while let Some(c) = chars.next() {
            if c == '"' {
                let mut buf = String::new();
                while let Some(nc) = chars.next() {
                    if nc == '\\' {
                        if let Some(esc) = chars.next() {
                            buf.push(esc);
                        }
                    } else if nc == '"' {
                        break;
                    } else {
                        buf.push(nc);
                    }
                }
                quoted.push(buf);
            }
        }
        if quoted.len() >= 2 && quoted[0].eq_ignore_ascii_case("path") {
            let p = PathBuf::from(&quoted[1]);
            if !paths.contains(&p) {
                paths.push(p);
            }
        }
    }
    paths
}

fn binary_in_path(name: &str) -> bool {
    let Some(path_var) = std::env::var_os("PATH") else {
        return false;
    };
    std::env::split_paths(&path_var).any(|dir| dir.join(name).is_file())
}

impl PlatformLauncher for LinuxLauncher {
    fn os_id(&self) -> &'static str {
        "linux"
    }

    fn window_title(&self) -> &'static str {
        "DopamineBH Studio — Linux"
    }

    fn edition_badge(&self) -> String {
        format!("LINUX {}", std::env::consts::ARCH.to_uppercase())
    }

    fn accent_color(&self) -> Color32 {
        theme::CYAN
    }

    fn default_renderer(&self) -> &'static str {
        "opengl"
    }

    fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
        &[("opengl", "OpenGL 4.6 (Native Mesa / DRM)")]
    }

    fn default_audio_mode(&self) -> &'static str {
        "async-helper"
    }

    fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
        &[
            ("async-helper", "Wine64 Wwise Bridge (PipeWire / PulseAudio)"),
            ("muted", "Muted (Silent Stub)"),
        ]
    }

    fn client_binary_name(&self) -> &'static str {
        "DopamineBH"
    }

    fn updater_asset_name(&self) -> String {
        dopamine_launcher_core::updater::updater_asset_name_for("linux", std::env::consts::ARCH)
    }

    fn python_command(&self) -> &'static str {
        "python3"
    }

    fn steam_game_candidates(&self) -> Vec<PathBuf> {
        let mut roots = Vec::new();
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(home);
            roots.push(h.join(".steam/steam"));
            roots.push(h.join(".local/share/Steam"));
            roots.push(
                h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"),
            );
        }
        let mut libs: Vec<PathBuf> = Vec::new();
        for root in &roots {
            if !libs.contains(root) {
                libs.push(root.clone());
            }
            let vdf = root.join("steamapps/libraryfolders.vdf");
            if let Ok(text) = std::fs::read_to_string(&vdf) {
                for lib in parse_steam_library_vdf(&text) {
                    if !libs.contains(&lib) {
                        libs.push(lib);
                    }
                }
            }
        }
        libs.into_iter()
            .map(|lib| lib.join("steamapps/common/Brawlhalla"))
            .collect()
    }

    fn exclusive_section_title(&self) -> &'static str {
        "Linux Exclusive"
    }

    fn exclusive_section_subtitle(&self) -> &'static str {
        "Wayland/X11 SDL driver, hybrid GPU offload, Feral GameMode, and headless Wine64 Wwise audio helper overrides."
    }

    fn render_exclusive_settings(&mut self, ui: &mut egui::Ui, cfg: &mut DopamineConfig) {
        setting_row(
            ui,
            "SDL Display Server",
            "Force X11/XWayland if your Wayland compositor has SDL2 OpenGL issues.",
            |ui| {
                let selected_label = match cfg.linux.sdl_video_driver.as_str() {
                    "wayland" => "Wayland",
                    "x11" => "X11 / XWayland",
                    _ => "Auto (System Default)",
                };
                egui::ComboBox::from_id_salt("linux_sdl_driver")
                    .selected_text(selected_label)
                    .show_ui(ui, |ui| {
                        for (val, lbl) in [
                            ("auto", "Auto (System Default)"),
                            ("wayland", "Wayland"),
                            ("x11", "X11 / XWayland"),
                        ] {
                            ui.selectable_value(
                                &mut cfg.linux.sdl_video_driver,
                                val.to_string(),
                                lbl,
                            );
                        }
                    });
            },
        );
        ui.separator();

        setting_row(
            ui,
            "Dedicated GPU",
            "Hybrid laptops (NVIDIA Optimus, AMD/Intel dGPU): render on the dedicated GPU, not the integrated one. Off saves battery.",
            |ui| {
                toggle(ui, &mut cfg.linux.prefer_dedicated_gpu);
            },
        );
        ui.separator();

        setting_row(
            ui,
            "Feral GameMode",
            "Launch through gamemoderun to request CPU performance governor & I/O priority.",
            |ui| {
                toggle(ui, &mut cfg.linux.gamemode);
                if self.has_gamemode {
                    pill(ui, "INSTALLED", STATUS_OK);
                } else {
                    pill(ui, "NOT IN PATH", TEXT_MUTED);
                }
            },
        );
        ui.separator();

        let wine_active = cfg.audio_mode == "async-helper";
        ui.add_enabled_ui(wine_active, |ui| {
            setting_row(
                ui,
                "Wine Binary Override",
                "Optional path for DOPAMINE_WINE (blank auto-detects system wine or Proton).",
                |ui| {
                    ui.add(
                        dark_input(egui::TextEdit::singleline(&mut cfg.linux.wine_binary))
                            .desired_width(220.0)
                            .hint_text("auto (wine / Proton)"),
                    );
                    if self.has_wine {
                        pill(ui, "WINE OK", STATUS_OK);
                    }
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Wine Prefix Override",
                "Optional path for DOPAMINE_WINEPREFIX (blank uses ~/.cache/dopaminebh/wineprefix).",
                |ui| {
                    ui.add(
                        dark_input(egui::TextEdit::singleline(&mut cfg.linux.wine_prefix))
                            .desired_width(240.0)
                            .hint_text("~/.cache/dopaminebh/wineprefix"),
                    );
                },
            );
        });
    }

    fn sidebar_highlights(&self, cfg: &DopamineConfig) -> Vec<(String, String)> {
        vec![
            (
                "Display".to_string(),
                cfg.linux.sdl_video_driver.to_uppercase(),
            ),
            (
                "GameMode".to_string(),
                if cfg.linux.gamemode { "ON" } else { "OFF" }.to_string(),
            ),
        ]
    }

    fn open_folder(&self, path: &Path) -> Result<(), String> {
        Command::new("xdg-open")
            .arg(path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map(|_| ())
            .map_err(|e| format!("Failed to launch xdg-open: {e}"))
    }

    fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String> {
        pick_mod_archive_linux
    }
}

fn pick_mod_archive_linux() -> Result<Option<PathBuf>, String> {
    let prefer_kde = std::env::var("XDG_CURRENT_DESKTOP")
        .map(|v| v.to_ascii_lowercase().contains("kde"))
        .unwrap_or(false);
    let home = std::env::var("HOME").unwrap_or_else(|_| ".".to_string());
    let has_kdialog = binary_in_path("kdialog");
    let has_zenity = binary_in_path("zenity");

    let output = if prefer_kde && has_kdialog {
        Command::new("kdialog")
            .args([
                "--getopenfilename",
                &home,
                "*.zip *.rar *.bmod *.swf|Brawlhalla Mods (*.zip, *.rar, *.bmod, *.swf)",
                "--title",
                "Add Brawlhalla Mod",
            ])
            .output()
            .map_err(|e| format!("Failed to launch kdialog: {e}"))?
    } else if has_zenity {
        Command::new("zenity")
            .args([
                "--file-selection",
                "--title=Add Brawlhalla Mod",
                "--file-filter=Brawlhalla Mods (*.zip, *.rar, *.bmod, *.swf) | *.zip *.rar *.bmod *.swf",
                "--file-filter=All files | *",
            ])
            .output()
            .map_err(|e| format!("Failed to launch zenity: {e}"))?
    } else if has_kdialog {
        Command::new("kdialog")
            .args([
                "--getopenfilename",
                &home,
                "*.zip *.rar *.bmod *.swf|Brawlhalla Mods (*.zip, *.rar, *.bmod, *.swf)",
                "--title",
                "Add Brawlhalla Mod",
            ])
            .output()
            .map_err(|e| format!("Failed to launch kdialog: {e}"))?
    } else {
        return Err(
            "No file dialog tool found (install zenity or kdialog), or use Open Mod Folder.".to_string(),
        );
    };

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
    run_launcher(LinuxLauncher::new())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn linux_launcher_defaults_and_exclusive_modes() {
        let l = LinuxLauncher::new();
        assert_eq!(l.os_id(), "linux");
        assert_eq!(l.default_renderer(), "opengl");
        assert_eq!(l.default_audio_mode(), "async-helper");
        assert_eq!(l.client_binary_name(), "DopamineBH");
        assert!(!l.supported_renderers().iter().any(|(id, _)| *id == "metal" || *id == "dx11"));
        assert!(l.supported_audio_modes().iter().any(|(id, _)| *id == "async-helper"));
        assert!(l.supported_audio_modes().iter().any(|(id, _)| *id == "muted"));
    }
}
