use std::path::{Path, PathBuf};

pub fn default_renderer() -> &'static str {
    if cfg!(target_arch = "aarch64") {
        "metal"
    } else {
        "opengl"
    }
}

pub fn default_audio_mode() -> &'static str {
    if cfg!(target_arch = "aarch64") {
        "async-helper"
    } else {
        "native"
    }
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
        out.push(h.join("Library/Application Support/Steam/steamapps/common/Brawlhalla/Brawlhalla.app/Contents/Resources"));
        out.push(h.join("Library/Application Support/Steam/steamapps/common/Brawlhalla"));
    }
    out
}

pub fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::os::unix::fs::symlink(src, dst)
}
