#[cfg(feature = "gui")]
pub mod app;
pub mod bundle;
pub mod config;
#[cfg(feature = "gui")]
pub mod installer;
pub mod linux_deps;
#[cfg(feature = "gui")]
pub mod platform;
pub mod runner;
#[cfg(feature = "gui")]
pub mod theme;
#[cfg(feature = "gui")]
pub(crate) mod ui;
pub mod uninstaller;
pub mod updater;

#[cfg(feature = "gui")]
pub use app::run_launcher;
pub use config::{
    discover_game_dir, find_workspace_root, install_mod_archive, load_config, load_manifest,
    load_telemetry, parse_steam_library_vdf, save_config, scan_mods, set_mod_enabled,
    BuildManifest, DopamineConfig, LinuxConfig, MacosConfig, ModEntry, TelemetrySnapshot,
    WindowsConfig,
};
#[cfg(feature = "gui")]
pub use platform::PlatformLauncher;
pub use runner::{
    find_python, hide_console_window, parse_step, probe_python, read_lossy_lines, resolve_python,
    run_streamed, TaskEvent, TaskRunner,
};

#[cfg(test)]
pub(crate) mod test_support {
    use std::ffi::OsString;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::{Mutex, MutexGuard};

    /// Global lock serializing tests that mutate process-wide environment variables.
    pub(crate) static ENV_LOCK: Mutex<()> = Mutex::new(());

    static TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

    pub(crate) fn unique_temp_dir(prefix: &str) -> PathBuf {
        let n = TEMP_COUNTER.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("{prefix}_{}_{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("create temp test dir");
        dir
    }

    pub(crate) struct EnvGuard {
        _lock: MutexGuard<'static, ()>,
        saved: Vec<(String, Option<OsString>)>,
    }

    impl EnvGuard {
        pub(crate) fn lock() -> Self {
            let guard = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
            Self {
                _lock: guard,
                saved: Vec::new(),
            }
        }

        fn save_once(&mut self, key: &str) {
            if !self.saved.iter().any(|(k, _)| k == key) {
                self.saved.push((key.to_string(), std::env::var_os(key)));
            }
        }

        pub(crate) fn set(&mut self, key: &str, val: impl AsRef<std::ffi::OsStr>) {
            self.save_once(key);
            std::env::set_var(key, val);
        }

        pub(crate) fn remove(&mut self, key: &str) {
            self.save_once(key);
            std::env::remove_var(key);
        }

        pub(crate) fn prepend_path(&mut self, dir: &std::path::Path) {
            let mut dirs = vec![dir.to_path_buf()];
            if let Some(cur) = std::env::var_os("PATH") {
                dirs.extend(std::env::split_paths(&cur));
            }
            if let Ok(joined) = std::env::join_paths(dirs) {
                self.set("PATH", joined);
            }
        }
    }

    impl Drop for EnvGuard {
        fn drop(&mut self) {
            for (k, orig) in self.saved.drain(..).rev() {
                match orig {
                    Some(v) => std::env::set_var(&k, v),
                    None => std::env::remove_var(&k),
                }
            }
        }
    }

    #[cfg(feature = "gui")]
    pub(crate) fn find_text_center(
        shapes: &[eframe::egui::epaint::ClippedShape],
        needle: &str,
    ) -> Option<eframe::egui::Pos2> {
        use eframe::egui::Shape;
        fn walk(shape: &Shape, needle: &str) -> Option<eframe::egui::Pos2> {
            match shape {
                Shape::Text(t) => {
                    if t.galley.text().contains(needle) {
                        let rect = eframe::egui::Rect::from_min_size(t.pos, t.galley.size());
                        return Some(rect.center());
                    }
                    None
                }
                Shape::Vec(v) => v.iter().find_map(|s| walk(s, needle)),
                _ => None,
            }
        }
        shapes.iter().find_map(|c| walk(&c.shape, needle))
    }

    #[cfg(feature = "gui")]
    pub(crate) fn find_last_text_center(
        shapes: &[eframe::egui::epaint::ClippedShape],
        needle: &str,
    ) -> Option<eframe::egui::Pos2> {
        use eframe::egui::Shape;
        fn walk(shape: &Shape, needle: &str, out: &mut Option<eframe::egui::Pos2>) {
            match shape {
                Shape::Text(t) => {
                    if t.galley.text().contains(needle) {
                        let rect = eframe::egui::Rect::from_min_size(t.pos, t.galley.size());
                        *out = Some(rect.center());
                    }
                }
                Shape::Vec(v) => {
                    for s in v {
                        walk(s, needle, out);
                    }
                }
                _ => {}
            }
        }
        let mut last = None;
        for c in shapes {
            walk(&c.shape, needle, &mut last);
        }
        last
    }

    #[cfg(feature = "gui")]
    pub(crate) fn click_at(
        ctx: &eframe::egui::Context,
        size: eframe::egui::Vec2,
        pos: eframe::egui::Pos2,
        mut ui_fn: impl FnMut(&eframe::egui::Context),
    ) -> eframe::egui::FullOutput {
        use eframe::egui::{Event, Modifiers, PointerButton, Pos2, RawInput, Rect};
        let screen = Rect::from_min_size(Pos2::ZERO, size);
        let _ = ctx.run(
            RawInput {
                screen_rect: Some(screen),
                events: vec![
                    Event::PointerMoved(pos),
                    Event::PointerButton {
                        pos,
                        button: PointerButton::Primary,
                        pressed: true,
                        modifiers: Modifiers::NONE,
                    },
                ],
                ..Default::default()
            },
            &mut ui_fn,
        );
        ctx.run(
            RawInput {
                screen_rect: Some(screen),
                events: vec![
                    Event::PointerMoved(pos),
                    Event::PointerButton {
                        pos,
                        button: PointerButton::Primary,
                        pressed: false,
                        modifiers: Modifiers::NONE,
                    },
                ],
                ..Default::default()
            },
            &mut ui_fn,
        )
    }

    #[cfg(feature = "gui")]
    pub(crate) struct TestPlatform {
        pub open_folder_err: Option<String>,
        pub picker: fn() -> Result<Option<PathBuf>, String>,
    }

    #[cfg(feature = "gui")]
    impl Default for TestPlatform {
        fn default() -> Self {
            Self {
                open_folder_err: None,
                picker: || Ok(None),
            }
        }
    }

    #[cfg(feature = "gui")]
    impl crate::platform::PlatformLauncher for TestPlatform {
        fn os_id(&self) -> &'static str {
            "linux"
        }
        fn window_title(&self) -> &'static str {
            "Test Studio"
        }
        fn edition_badge(&self) -> String {
            "TEST x64".to_string()
        }
        fn accent_color(&self) -> eframe::egui::Color32 {
            crate::theme::CYAN
        }
        fn default_renderer(&self) -> &'static str {
            "opengl"
        }
        fn supported_renderers(&self) -> &'static [(&'static str, &'static str)] {
            &[("opengl", "OpenGL")]
        }
        fn default_audio_mode(&self) -> &'static str {
            "async-helper"
        }
        fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)] {
            &[("async-helper", "Helper"), ("muted", "Muted")]
        }
        fn client_binary_name(&self) -> &'static str {
            "DopamineBH"
        }
        fn updater_asset_name(&self) -> String {
            "DopamineBH-Updater-linux-x86_64".to_string()
        }
        fn python_command(&self) -> &'static str {
            if cfg!(windows) {
                "python"
            } else {
                "python3"
            }
        }
        fn steam_game_candidates(&self) -> Vec<PathBuf> {
            Vec::new()
        }
        fn exclusive_section_title(&self) -> &'static str {
            "Test Exclusive"
        }
        fn exclusive_section_subtitle(&self) -> &'static str {
            "Test subtitle"
        }
        fn render_exclusive_settings(
            &mut self,
            ui: &mut eframe::egui::Ui,
            cfg: &mut crate::config::DopamineConfig,
        ) {
            ui.checkbox(&mut cfg.offline_mode, "Dummy");
        }
        fn sidebar_highlights(
            &self,
            _cfg: &crate::config::DopamineConfig,
        ) -> Vec<(String, String)> {
            vec![("Mode".to_string(), "TEST".to_string())]
        }
        fn open_folder(&self, _path: &std::path::Path) -> Result<(), String> {
            match &self.open_folder_err {
                Some(e) => Err(e.clone()),
                None => Ok(()),
            }
        }
        fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String> {
            self.picker
        }
    }
}
