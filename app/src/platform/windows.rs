use std::path::{Path, PathBuf};

pub fn default_renderer() -> &'static str {
    "dx11"
}

pub fn default_audio_mode() -> &'static str {
    "native"
}

pub fn client_binary_name() -> &'static str {
    "DopamineBH.exe"
}

pub fn python_command() -> &'static str {
    "python"
}

pub fn steam_game_candidates() -> Vec<PathBuf> {
    let mut out = Vec::new();
    if let Ok(pf) = std::env::var("ProgramFiles(x86)") {
        out.push(PathBuf::from(pf).join("Steam/steamapps/common/Brawlhalla"));
    }
    if let Ok(pf) = std::env::var("ProgramFiles") {
        out.push(PathBuf::from(pf).join("Steam/steamapps/common/Brawlhalla"));
    }
    out
}

pub fn symlink_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::os::windows::fs::symlink_dir(src, dst)
}
