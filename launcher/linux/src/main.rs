use dopamine_launcher_core::{
    parse_steam_library_vdf, run_launcher,
    theme::{self, dark_input, pill, setting_row, toggle, STATUS_OK, TEXT_MUTED},
    DopamineConfig, PlatformLauncher,
};
use eframe::egui::{self, Color32};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub struct LinuxLauncher {
    has_gamemode: bool,
    has_wine: bool,
    in_flatpak: bool,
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
            in_flatpak: dopamine_launcher_core::config::is_flatpak(),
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
        if self.in_flatpak {
            format!("LINUX {} · FLATPAK", std::env::consts::ARCH.to_uppercase())
        } else {
            format!("LINUX {}", std::env::consts::ARCH.to_uppercase())
        }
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
            (
                "async-helper",
                "Wine64 Wwise Bridge (PipeWire / PulseAudio)",
            ),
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
            roots.push(h.join(".steam/root"));
            roots.push(h.join(".local/share/Steam"));
            roots.push(h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"));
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
        if self.in_flatpak {
            ui.add_space(8.0);
            ui.label(
                egui::RichText::new(
                    "Flatpak note: Wwise audio helper builds require winegcc/mingw-w64 (otherwise game audio defaults to muted). Steam online/P2P modes are also isolated by Flatpak PID namespaces; use Offline mode inside Flatpak or the native Linux installer for Steam online/P2P play.",
                )
                .size(11.5)
                .color(TEXT_MUTED),
            );
        }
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
            "No file dialog tool found (install zenity or kdialog), or use Open Mod Folder."
                .to_string(),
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
    use std::ffi::OsString;
    use std::sync::{Mutex, MutexGuard};
    use std::time::{SystemTime, UNIX_EPOCH};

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

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(tag: &str) -> Self {
            let nanos = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let dir = std::env::temp_dir().join(format!(
                "dopamine_linux_launcher_{tag}_{}_{nanos}",
                std::process::id()
            ));
            std::fs::create_dir_all(&dir).unwrap();
            Self(dir)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn linux_launcher_defaults_and_exclusive_modes() {
        let _env = EnvGuard::new(&[]);
        let l = LinuxLauncher::default();
        assert_eq!(l.os_id(), "linux");
        assert_eq!(l.window_title(), "DopamineBH Studio — Linux");
        assert_eq!(l.accent_color(), theme::CYAN);
        assert_eq!(l.default_renderer(), "opengl");
        assert_eq!(l.default_audio_mode(), "async-helper");
        assert_eq!(l.client_binary_name(), "DopamineBH");
        assert_eq!(l.python_command(), "python3");
        assert_eq!(l.exclusive_section_title(), "Linux Exclusive");
        assert!(l.exclusive_section_subtitle().contains("Wayland"));
        assert!(l.updater_asset_name().contains("linux"));
        let _picker = l.mod_archive_picker();
        assert!(!l
            .supported_renderers()
            .iter()
            .any(|(id, _)| *id == "metal" || *id == "dx11"));
        assert!(l
            .supported_audio_modes()
            .iter()
            .any(|(id, _)| *id == "async-helper"));
        assert!(l
            .supported_audio_modes()
            .iter()
            .any(|(id, _)| *id == "muted"));
    }

    #[test]
    fn edition_badge_reflects_flatpak_state() {
        let native = LinuxLauncher {
            has_gamemode: false,
            has_wine: false,
            in_flatpak: false,
        };
        let flatpak = LinuxLauncher {
            has_gamemode: false,
            has_wine: false,
            in_flatpak: true,
        };
        assert!(native.edition_badge().starts_with("LINUX "));
        assert!(!native.edition_badge().contains("FLATPAK"));
        assert!(flatpak.edition_badge().contains("FLATPAK"));
    }

    #[test]
    fn sidebar_highlights_reflect_sdl_driver_and_gamemode() {
        let l = LinuxLauncher {
            has_gamemode: true,
            has_wine: true,
            in_flatpak: false,
        };
        let mut cfg = DopamineConfig::default();
        cfg.linux.sdl_video_driver = "auto".to_string();
        cfg.linux.gamemode = false;
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("Display".to_string(), "AUTO".to_string()),
                ("GameMode".to_string(), "OFF".to_string()),
            ]
        );

        cfg.linux.sdl_video_driver = "wayland".to_string();
        cfg.linux.gamemode = true;
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("Display".to_string(), "WAYLAND".to_string()),
                ("GameMode".to_string(), "ON".to_string()),
            ]
        );
    }

    #[test]
    fn binary_in_path_finds_and_rejects_entries() {
        let env = EnvGuard::new(&["PATH"]);
        let tmp = TempDir::new("binpath");
        let fake_bin = tmp.path().join("dopamine-fake-tool");
        std::fs::write(&fake_bin, b"").unwrap();

        let joined = std::env::join_paths([tmp.path()]).unwrap();
        env.set("PATH", &joined);
        assert!(binary_in_path("dopamine-fake-tool"));
        assert!(!binary_in_path("definitely-not-present-xyz"));

        env.remove("PATH");
        assert!(!binary_in_path("dopamine-fake-tool"));
    }

    #[test]
    fn has_proton_wine_checks_compat_and_proton_dirs() {
        let env = EnvGuard::new(&["HOME"]);
        env.remove("HOME");
        assert!(!has_proton_wine());

        let tmp = TempDir::new("proton");
        env.set("HOME", tmp.path());
        assert!(!has_proton_wine());

        // Non-Proton directory in steamapps/common must be ignored.
        let other = tmp
            .path()
            .join(".steam/steam/steamapps/common/SomeGame/files/bin");
        std::fs::create_dir_all(&other).unwrap();
        std::fs::write(other.join("wine"), b"").unwrap();
        assert!(!has_proton_wine());

        // Proton directory with dist/bin/wine must be detected.
        let proton_dist = tmp
            .path()
            .join(".steam/steam/steamapps/common/Proton - Experimental/dist/bin");
        std::fs::create_dir_all(&proton_dist).unwrap();
        std::fs::write(proton_dist.join("wine"), b"").unwrap();
        assert!(has_proton_wine());

        // Compatibility tools directory with files/bin/wine must also be detected.
        let tmp2 = TempDir::new("proton_compat");
        env.set("HOME", tmp2.path());
        let ge = tmp2
            .path()
            .join(".local/share/Steam/compatibilitytools.d/GE-Proton9/files/bin");
        std::fs::create_dir_all(&ge).unwrap();
        std::fs::write(ge.join("wine"), b"").unwrap();
        assert!(has_proton_wine());
    }

    #[test]
    fn steam_game_candidates_collects_defaults_and_vdf_libraries() {
        let env = EnvGuard::new(&["HOME"]);
        env.remove("HOME");
        let l = LinuxLauncher {
            has_gamemode: false,
            has_wine: false,
            in_flatpak: false,
        };
        assert!(l.steam_game_candidates().is_empty());

        let tmp = TempDir::new("steam_vdf");
        let steamapps = tmp.path().join(".local/share/Steam/steamapps");
        std::fs::create_dir_all(&steamapps).unwrap();
        let vdf = r#"
"libraryfolders"
{
    "0"
    {
        "path" "/mnt/games/SteamLibrary"
    }
    "1"
    {
        "path" "/mnt/games/SteamLibrary"
    }
}
"#;
        std::fs::write(steamapps.join("libraryfolders.vdf"), vdf).unwrap();
        env.set("HOME", tmp.path());

        let candidates = l.steam_game_candidates();
        assert_eq!(candidates.len(), 5);
        assert!(candidates.contains(
            &tmp.path()
                .join(".local/share/Steam/steamapps/common/Brawlhalla")
        ));
        assert!(candidates.contains(&PathBuf::from(
            "/mnt/games/SteamLibrary/steamapps/common/Brawlhalla"
        )));
    }

    #[test]
    fn render_exclusive_settings_covers_all_ui_branches() {
        let ctx = egui::Context::default();
        theme::apply_theme(&ctx, theme::CYAN);
        let mut cfg = DopamineConfig::default();

        let cases = [
            (true, true, true, "async-helper", "wayland"),
            (false, false, false, "muted", "x11"),
            (false, true, false, "async-helper", "auto"),
        ];
        for (has_gamemode, has_wine, in_flatpak, audio_mode, sdl_driver) in cases {
            let mut l = LinuxLauncher {
                has_gamemode,
                has_wine,
                in_flatpak,
            };
            cfg.audio_mode = audio_mode.to_string();
            cfg.linux.sdl_video_driver = sdl_driver.to_string();
            let _ = ctx.run(egui::RawInput::default(), |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| {
                    l.render_exclusive_settings(ui, &mut cfg);
                });
            });
        }
    }

    #[test]
    fn pick_mod_archive_returns_error_when_no_dialog_tool_installed() {
        let env = EnvGuard::new(&["PATH", "XDG_CURRENT_DESKTOP"]);
        let empty = TempDir::new("empty_path");
        env.set("PATH", empty.path());
        env.set("XDG_CURRENT_DESKTOP", "KDE");
        let err = pick_mod_archive_linux().unwrap_err();
        assert!(err.contains("No file dialog tool found"));
    }
}
