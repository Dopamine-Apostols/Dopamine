pub mod app;
pub mod config;
pub mod platform;
pub mod runner;
pub mod theme;

pub use app::run_launcher;
pub use config::{
    discover_game_dir, find_workspace_root, load_config, load_manifest, load_telemetry,
    save_config, scan_mods, set_mod_enabled, BuildManifest, DopamineConfig, LinuxConfig,
    MacosConfig, ModEntry, TelemetrySnapshot, WindowsConfig,
};
pub use platform::PlatformLauncher;
pub use runner::{parse_step, TaskEvent, TaskRunner};
