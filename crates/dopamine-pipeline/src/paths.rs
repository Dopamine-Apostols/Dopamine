//! Cross-platform Brawlhalla installation discovery and inspection.

use crate::platforms;
use crate::sha256::sha256_file;
use flate2::read::ZlibDecoder;
use serde::Serialize;
use std::collections::HashSet;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

pub const STEAM_APP_ID: &str = "291550";

#[derive(Debug, Clone, Serialize)]
pub struct InstallInfo {
    pub root_dir: PathBuf,
    pub resources_dir: PathBuf,
    pub swf_path: PathBuf,
    pub swf_sha256: String,
    pub swf_size: u64,
    pub game_version: String,
    pub platform_kind: String, // "macos-app" | "windows" | "generic"
    pub has_steam_air: bool,
    pub has_sound_engine: bool,
}

pub fn resolve_resources_dir(path: &Path) -> Option<PathBuf> {
    let expanded = expand_tilde(path);
    let p = fs::canonicalize(&expanded).unwrap_or(expanded);
    let candidates = [
        p.clone(),
        p.join("Brawlhalla.app").join("Contents").join("Resources"),
        p.join("Contents").join("Resources"),
    ];
    for c in candidates {
        if c.join("BrawlhallaAir.swf").is_file() {
            return Some(fs::canonicalize(&c).unwrap_or(c));
        }
    }
    None
}

fn expand_tilde(p: &Path) -> PathBuf {
    if let Some(s) = p.to_str() {
        if let Some(rest) = s.strip_prefix("~/") {
            if let Ok(home) = std::env::var("HOME") {
                return PathBuf::from(home).join(rest);
            }
        }
    }
    p.to_path_buf()
}

pub fn parse_libraryfolders_vdf(vdf_path: &Path) -> Vec<PathBuf> {
    let mut found = Vec::new();
    let Ok(text) = fs::read_to_string(vdf_path) else {
        return found;
    };
    for line in text.lines() {
        let parts: Vec<&str> = line
            .trim()
            .split('"')
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .collect();
        if parts.len() >= 2 && parts[0] == "path" {
            let p = parts[parts.len() - 1].replace("\\\\", "\\");
            found.push(PathBuf::from(p));
        }
    }
    found
}

pub fn steam_libraries() -> Vec<PathBuf> {
    let roots = platforms::current().steam_roots();
    let mut libs = Vec::new();
    let mut seen = HashSet::new();
    for r in roots {
        let mut cands = vec![r.clone()];
        cands.extend(parse_libraryfolders_vdf(&r.join("steamapps").join("libraryfolders.vdf")));
        for cand in cands {
            let key = cand.to_string_lossy().to_lowercase();
            if !seen.contains(&key) && cand.exists() {
                seen.insert(key);
                libs.push(cand);
            }
        }
    }
    libs
}

/// Scan raw SWF bytes for `\b1[01]\.\d\d(?:\.\d+)?\b`, returning the longest match.
fn scan_version_bytes(raw: &[u8]) -> Option<String> {
    let is_word = |b: u8| b.is_ascii_alphanumeric() || b == b'_';
    let mut best: Option<String> = None;
    let n = raw.len();
    let mut i = 0usize;
    while i + 5 <= n {
        if raw[i] == b'1'
            && (raw[i + 1] == b'0' || raw[i + 1] == b'1')
            && raw[i + 2] == b'.'
            && raw[i + 3].is_ascii_digit()
            && raw[i + 4].is_ascii_digit()
            && (i == 0 || !is_word(raw[i - 1]))
        {
            let mut end = i + 5;
            if end + 2 <= n && raw[end] == b'.' && raw[end + 1].is_ascii_digit() {
                end += 2;
                while end < n && raw[end].is_ascii_digit() {
                    end += 1;
                }
            }
            if end == n || !is_word(raw[end]) {
                let s = String::from_utf8_lossy(&raw[i..end]).into_owned();
                if best.as_ref().map(|b| s.len() > b.len() || (s.len() == b.len() && s < *b)).unwrap_or(true) {
                    best = Some(s);
                }
                i = end;
                continue;
            }
        }
        i += 1;
    }
    best
}

pub fn detect_swf_version(swf_path: &Path) -> String {
    let Ok(data) = fs::read(swf_path) else {
        return "unknown".into();
    };
    if data.len() <= 8 {
        return "unknown".into();
    }
    let raw = if &data[..3] == b"CWS" {
        let mut dec = ZlibDecoder::new(&data[8..]);
        let mut out = Vec::new();
        if dec.read_to_end(&mut out).is_err() {
            return "unknown".into();
        }
        out
    } else {
        data[8..].to_vec()
    };
    scan_version_bytes(&raw).unwrap_or_else(|| "unknown".into())
}

pub fn inspect_install(path: &Path) -> Option<InstallInfo> {
    let res = resolve_resources_dir(path)?;
    let swf = res.join("BrawlhallaAir.swf");
    let (kind, root) = if res.parent().and_then(|p| p.file_name()).and_then(|s| s.to_str()) == Some("Contents")
        && res
            .parent()
            .and_then(|p| p.parent())
            .and_then(|p| p.extension())
            .and_then(|s| s.to_str())
            == Some("app")
    {
        (
            "macos-app".to_string(),
            res.parent()?.parent()?.parent()?.to_path_buf(),
        )
    } else if res.join("Brawlhalla.exe").exists() {
        ("windows".to_string(), res.clone())
    } else {
        ("generic".to_string(), res.clone())
    };

    let ext_root = res.join("META-INF").join("AIR").join("extensions");
    let swf_sha256 = sha256_file(&swf).ok()?;
    let swf_size = fs::metadata(&swf).ok()?.len();

    Some(InstallInfo {
        root_dir: root,
        resources_dir: res,
        swf_path: swf.clone(),
        swf_sha256,
        swf_size,
        game_version: detect_swf_version(&swf),
        platform_kind: kind,
        has_steam_air: ext_root.join("SteamAir").is_dir(),
        has_sound_engine: ext_root.join("SoundEngineExtension").is_dir(),
    })
}

pub fn find_installs(extra: Option<&Path>) -> Vec<InstallInfo> {
    let mut candidates = Vec::new();
    if let Some(e) = extra {
        candidates.push(e.to_path_buf());
    }
    if let Ok(env_dir) = std::env::var("DOPAMINE_GAME_DIR") {
        if !env_dir.is_empty() {
            candidates.push(PathBuf::from(env_dir));
        }
    }
    for lib in steam_libraries() {
        candidates.push(lib.join("steamapps").join("common").join("Brawlhalla"));
    }

    let mut results = Vec::new();
    let mut seen = HashSet::new();
    for c in candidates {
        if let Some(info) = inspect_install(&c) {
            let key = info.resources_dir.to_string_lossy().into_owned();
            if seen.insert(key) {
                results.push(info);
            }
        }
    }
    results
}

pub fn default_data_dir() -> PathBuf {
    platforms::current().default_data_dir()
}
