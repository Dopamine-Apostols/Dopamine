use dopamine_launcher_core::{
    run_launcher,
    theme::{self, setting_row, toggle},
    DopamineConfig, PlatformLauncher,
};
use eframe::egui::{self, Color32};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub struct MacosLauncher;

impl Default for MacosLauncher {
    fn default() -> Self {
        Self
    }
}

impl PlatformLauncher for MacosLauncher {
    fn os_id(&self) -> &'static str {
        "macos"
    }

    fn window_title(&self) -> &'static str {
        "DopamineBH Studio — macOS"
    }

    fn edition_badge(&self) -> String {
        let arch = if cfg!(target_arch = "aarch64") {
            "APPLE SILICON"
        } else {
            "INTEL x64"
        };
        format!("MACOS {arch}")
    }

    fn accent_color(&self) -> Color32 {
        theme::CYAN
    }

    fn default_renderer(&self) -> &'static str {
        if cfg!(target_arch = "aarch64") {
            "metal"
        } else {
            "opengl"
        }
    }

    fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
        &[
            ("metal", "Apple Metal (Recommended on Apple Silicon)"),
            ("opengl", "OpenGL 4.1 (Compatibility Fallback)"),
        ]
    }

    fn default_audio_mode(&self) -> &'static str {
        if cfg!(target_arch = "aarch64") {
            "async-helper"
        } else {
            "native"
        }
    }

    fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
        &[
            (
                "async-helper",
                "Rosetta x86_64 Wwise Helper (Zero-Rosetta Game)",
            ),
            ("native", "Native In-Process (Intel macOS)"),
            ("muted", "Muted (Silent Stub)"),
        ]
    }

    fn client_binary_name(&self) -> &'static str {
        "DopamineBH"
    }

    fn updater_asset_name(&self) -> String {
        dopamine_launcher_core::updater::updater_asset_name_for("macos", std::env::consts::ARCH)
    }

    fn python_command(&self) -> &'static str {
        "python3"
    }

    fn steam_game_candidates(&self) -> Vec<PathBuf> {
        let mut out = Vec::new();
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(home);
            out.push(
                h.join("Library/Application Support/Steam/steamapps/common/Brawlhalla/Brawlhalla.app/Contents/Resources"),
            );
            out.push(h.join("Library/Application Support/Steam/steamapps/common/Brawlhalla"));
        }
        out
    }

    fn exclusive_section_title(&self) -> &'static str {
        "macOS Exclusive"
    }

    fn exclusive_section_subtitle(&self) -> &'static str {
        "Apple Silicon P-Core real-time QoS pinning and Metal Performance HUD controls."
    }

    fn render_exclusive_settings(&mut self, ui: &mut egui::Ui, cfg: &mut DopamineConfig) {
        setting_row(
            ui,
            "Apple Silicon P-Core Real-Time QoS",
            "Pin simulation & render thread with QOS_CLASS_USER_INTERACTIVE + THREAD_TIME_CONSTRAINT_POLICY.",
            |ui| {
                toggle(ui, &mut cfg.pcore_qos);
            },
        );
        ui.separator();

        let is_metal = cfg.renderer == "metal";
        ui.add_enabled_ui(is_metal, |ui| {
            setting_row(
                ui,
                "Apple Metal Performance HUD",
                "Sets MTL_HUD_ENABLED=1 to show Apple's native GPU/FPS overlay (Metal backend only).",
                |ui| {
                    toggle(ui, &mut cfg.macos.metal_hud);
                },
            );
        });
    }

    fn sidebar_highlights(&self, cfg: &DopamineConfig) -> Vec<(String, String)> {
        let mut rows = vec![(
            "P-Core QoS".to_string(),
            if cfg.pcore_qos { "ON" } else { "OFF" }.to_string(),
        )];
        if cfg.renderer == "metal" {
            rows.push((
                "Metal HUD".to_string(),
                if cfg.macos.metal_hud { "ON" } else { "OFF" }.to_string(),
            ));
        }
        rows
    }

    fn open_folder(&self, path: &Path) -> Result<(), String> {
        Command::new("open")
            .arg(path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map(|_| ())
            .map_err(|e| format!("Failed to open Finder: {e}"))
    }

    fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String> {
        pick_mod_archive_macos
    }
}

fn pick_mod_archive_macos() -> Result<Option<PathBuf>, String> {
    let output = Command::new("osascript")
        .args([
            "-e",
            "POSIX path of (choose file with prompt \"Select a Brawlhalla Mod (.zip, .rar, .bmod, .swf)\" of type {\"zip\", \"rar\", \"bmod\", \"swf\"})",
        ])
        .output()
        .map_err(|e| format!("Failed to open macOS file dialog: {e}"))?;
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
    run_launcher(MacosLauncher)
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
    fn macos_launcher_supports_metal_and_opengl_only() {
        let l = MacosLauncher;
        let _def = MacosLauncher;
        assert_eq!(l.os_id(), "macos");
        assert_eq!(l.window_title(), "DopamineBH Studio — macOS");
        assert_eq!(l.accent_color(), theme::CYAN);
        assert_eq!(l.python_command(), "python3");
        assert_eq!(l.exclusive_section_title(), "macOS Exclusive");
        assert!(l.exclusive_section_subtitle().contains("Apple Silicon"));
        assert!(l.updater_asset_name().contains("macos"));
        let _picker = l.mod_archive_picker();

        if cfg!(target_arch = "aarch64") {
            assert_eq!(l.edition_badge(), "MACOS APPLE SILICON");
            assert_eq!(l.default_renderer(), "metal");
            assert_eq!(l.default_audio_mode(), "async-helper");
        } else {
            assert_eq!(l.edition_badge(), "MACOS INTEL x64");
            assert_eq!(l.default_renderer(), "opengl");
            assert_eq!(l.default_audio_mode(), "native");
        }

        assert!(l.supported_renderers().iter().any(|(id, _)| *id == "metal"));
        assert!(l
            .supported_renderers()
            .iter()
            .any(|(id, _)| *id == "opengl"));
        assert!(!l
            .supported_renderers()
            .iter()
            .any(|(id, _)| *id == "dx11" || *id == "dx12"));
        assert_eq!(l.supported_audio_modes().len(), 3);
        assert_eq!(l.client_binary_name(), "DopamineBH");
    }

    #[test]
    fn steam_game_candidates_uses_home_library_paths() {
        let env = EnvGuard::new(&["HOME"]);
        let l = MacosLauncher;

        env.remove("HOME");
        assert!(l.steam_game_candidates().is_empty());

        env.set("HOME", "/Users/alice");
        let cands = l.steam_game_candidates();
        assert_eq!(cands.len(), 2);
        assert_eq!(
            cands[0],
            PathBuf::from("/Users/alice/Library/Application Support/Steam/steamapps/common/Brawlhalla/Brawlhalla.app/Contents/Resources")
        );
        assert_eq!(
            cands[1],
            PathBuf::from(
                "/Users/alice/Library/Application Support/Steam/steamapps/common/Brawlhalla"
            )
        );
    }

    #[test]
    fn sidebar_highlights_toggles_metal_hud_by_renderer() {
        let l = MacosLauncher;
        let mut cfg = DopamineConfig {
            renderer: "metal".to_string(),
            pcore_qos: true,
            ..DopamineConfig::default()
        };
        cfg.macos.metal_hud = true;
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("P-Core QoS".to_string(), "ON".to_string()),
                ("Metal HUD".to_string(), "ON".to_string()),
            ]
        );

        cfg.pcore_qos = false;
        cfg.macos.metal_hud = false;
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![
                ("P-Core QoS".to_string(), "OFF".to_string()),
                ("Metal HUD".to_string(), "OFF".to_string()),
            ]
        );

        cfg.renderer = "opengl".to_string();
        cfg.pcore_qos = true;
        cfg.macos.metal_hud = true;
        assert_eq!(
            l.sidebar_highlights(&cfg),
            vec![("P-Core QoS".to_string(), "ON".to_string())]
        );
    }

    #[test]
    fn render_exclusive_settings_headless_metal_and_opengl() {
        let ctx = egui::Context::default();
        theme::apply_theme(&ctx, theme::CYAN);
        let mut l = MacosLauncher;
        let mut cfg = DopamineConfig::default();

        for (renderer, qos, hud) in [("metal", true, true), ("opengl", false, false)] {
            cfg.renderer = renderer.to_string();
            cfg.pcore_qos = qos;
            cfg.macos.metal_hud = hud;
            let _ = ctx.run(egui::RawInput::default(), |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| {
                    l.render_exclusive_settings(ui, &mut cfg);
                });
            });
        }
    }
}
