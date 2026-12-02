use crate::config::DopamineConfig;
use eframe::egui::{self, Color32};
use std::path::{Path, PathBuf};

/// Contract implemented by each OS-specific launcher crate (`launcher/{linux,macos,windows}`).
pub trait PlatformLauncher {
    /// Short OS identifier: `"linux"`, `"macos"`, or `"windows"`.
    fn os_id(&self) -> &'static str;

    /// Window title shown in the native titlebar.
    fn window_title(&self) -> &'static str;

    /// Compact edition pill displayed in the sidebar brand block (e.g. `"LINUX x86_64"`).
    fn edition_badge(&self) -> String;

    /// Signature accent color for this OS launcher.
    fn accent_color(&self) -> Color32;

    /// Default graphics backend identifier for this OS.
    fn default_renderer(&self) -> &'static str;

    /// Valid graphics backends for this OS as `(id, display_label)` pairs.
    fn supported_renderers(&self) -> &'static [(&'static str, &'static str)];

    /// Default audio mode identifier for this OS.
    fn default_audio_mode(&self) -> &'static str;

    /// Valid audio modes for this OS as `(id, display_label)` pairs.
    fn supported_audio_modes(&self) -> &'static [(&'static str, &'static str)];

    /// Expected built native client executable filename inside `build/client/`.
    fn client_binary_name(&self) -> &'static str;

    /// Expected GitHub Release updater binary asset name for this OS/architecture.
    fn updater_asset_name(&self) -> String;

    /// Python command used to invoke `dopamine.py`.
    fn python_command(&self) -> &'static str;

    /// Candidate directories searched for a legal Steam Brawlhalla installation.
    fn steam_game_candidates(&self) -> Vec<PathBuf>;

    /// Heading for the OS-exclusive settings card.
    fn exclusive_section_title(&self) -> &'static str;

    /// Subtitle describing what the OS-exclusive settings control.
    fn exclusive_section_subtitle(&self) -> &'static str;

    /// Render the OS-exclusive settings inside the Settings view.
    fn render_exclusive_settings(&mut self, ui: &mut egui::Ui, cfg: &mut DopamineConfig);

    /// Concise `(label, value)` rows shown in the sidebar status card for this OS.
    fn sidebar_highlights(&self, cfg: &DopamineConfig) -> Vec<(String, String)>;

    /// Open a local directory in the OS file manager.
    fn open_folder(&self, path: &Path) -> Result<(), String>;

    /// Return a `Send + 'static` OS file-picker callback that lets the user choose a mod archive (`.zip`, `.bmod`, `.swf`).
    fn mod_archive_picker(&self) -> fn() -> Result<Option<PathBuf>, String>;
}
