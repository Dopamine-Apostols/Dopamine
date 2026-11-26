use std::path::{Path, PathBuf};

pub fn default_renderer() -> &'static str {
    "opengl"
}

pub fn default_audio_mode() -> &'static str {
    "async-helper"
}

pub fn client_binary_name() -> &'static str {
    "DopamineBH"
}

pub fn python_command() -> &'static str {
    "python3"
}

pub fn steam_game_candidates() -> Vec<PathBuf> {
    let mut out = Vec::new();
    if let Ok(home) = std::env::var("HOME") {
        let h = PathBuf::from(home);
        out.push(h.join(".steam/steam/steamapps/common/Brawlhalla"));
        out.push(h.join(".local/share/Steam/steamapps/common/Brawlhalla"));
        out.push(h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/Brawlhalla"));
    }
    out
}

pub fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::os::unix::fs::symlink(src, dst)
}
