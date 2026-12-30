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
