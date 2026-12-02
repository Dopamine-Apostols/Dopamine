#[cfg(feature = "gui")]
pub mod app;
pub mod config;
#[cfg(feature = "gui")]
pub mod platform;
pub mod runner;
#[cfg(feature = "gui")]
pub mod theme;
pub mod updater;

#[cfg(feature = "gui")]
pub use app::run_launcher;
pub use config::{
    discover_game_dir, find_workspace_root, install_mod_archive, load_config, load_manifest,
    load_telemetry, save_config, scan_mods, set_mod_enabled, BuildManifest, DopamineConfig,
    LinuxConfig, MacosConfig, ModEntry, TelemetrySnapshot, WindowsConfig,
};
#[cfg(feature = "gui")]
pub use platform::PlatformLauncher;
pub use runner::{parse_step, TaskEvent, TaskRunner};
