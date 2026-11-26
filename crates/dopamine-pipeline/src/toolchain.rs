//! Portable cross-platform toolchain bootstrapper & doctor for DopamineBH.

use crate::platforms;
use serde::Serialize;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const HAXE_VERSION: &str = "4.3.7";
pub const HL_VERSION: &str = "1.15";
pub const FFDEC_VERSION: &str = "26.2.1";
pub const FORMAT_COMMIT: &str = "775a06f0a7aa64cbd060b5c3ba62f65d7fed684a";

pub fn tools_dir(root: &Path) -> PathBuf {
    root.join(".tools")
}

pub fn haxe_bin(root: &Path) -> PathBuf {
    let plat = platforms::current();
    tools_dir(root)
        .join("haxe")
        .join(format!("haxe{}", plat.exe_suffix()))
}

pub fn java_bin(root: &Path) -> PathBuf {
    let plat = platforms::current();
    let cand = tools_dir(root).join("jre").join(plat.jre_bin_rel());
    if cand.exists() {
        return cand;
    }
    which_cmd("java").unwrap_or(cand)
}

pub fn ffdec_jar(root: &Path) -> PathBuf {
    let pinned = tools_dir(root)
        .join("bifrost-kit")
        .join("air")
        .join(".tools")
        .join("ffdec")
        .join("ffdec.jar");
    if pinned.exists() {
        return pinned;
    }
    tools_dir(root).join("ffdec").join("ffdec.jar")
}

pub fn ensure_haxelib_shim(root: &Path) -> PathBuf {
    let bin_dir = tools_dir(root).join("bin");
    let _ = fs::create_dir_all(&bin_dir);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let shim = bin_dir.join("haxelib");
        if !shim.exists() {
            let _ = fs::write(&shim, "#!/bin/sh\nexit 0\n");
            let _ = fs::set_permissions(&shim, fs::Permissions::from_mode(0o755));
        }
    }
    bin_dir
}

pub fn haxe_env(root: &Path, extra: &[(&str, &str)]) -> HashMap<String, String> {
    let hb = haxe_bin(root);
    let bin_dir = ensure_haxelib_shim(root);
    let mut env: HashMap<String, String> = std::env::vars().collect();
    if let Some(parent) = hb.parent() {
        env.insert(
            "HAXE_STD_PATH".into(),
            parent.join("std").to_string_lossy().into_owned(),
        );
        let sep = if cfg!(windows) { ";" } else { ":" };
        let old_path = env.get("PATH").cloned().unwrap_or_default();
        env.insert(
            "PATH".into(),
            format!(
                "{}{sep}{}{sep}{old_path}",
                bin_dir.display(),
                parent.display()
            ),
        );
    }
    for (k, v) in extra {
        env.insert((*k).to_string(), (*v).to_string());
    }
    env
}

pub fn haxelib_dir(root: &Path, name: &str) -> PathBuf {
    let t = tools_dir(root);
    match name {
        "heaps" => t.join("haxelib").join("heaps").join("2,1,0"),
        "format" => t.join("haxelib").join("format").join(format!("format-{FORMAT_COMMIT}")),
        "hlsdl" => t.join("haxelib").join("hlsdl").join("1,15,0").join("sdl_release"),
        "hldx" => t.join("haxelib").join("hldx").join("1,15,0").join("directx_release"),
        "openfl" => t.join("haxelib").join("openfl").join("9,5,2"),
        "lime" => t.join("haxelib").join("lime").join("8,3,2"),
        "hlopenal" => t.join("hashlink-src").join("libs").join("openal"),
        other => panic!("unknown haxelib: {other}"),
    }
}

pub fn which_cmd(bin: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path_var) {
        let cand = dir.join(bin);
        if cand.is_file() {
            return Some(cand);
        }
        #[cfg(windows)]
        {
            let cand_exe = dir.join(format!("{bin}.exe"));
            if cand_exe.is_file() {
                return Some(cand_exe);
            }
        }
    }
    None
}

#[derive(Debug, Clone, Serialize)]
pub struct DoctorReport {
    pub os: String,
    pub arch: String,
    pub haxe: Option<String>,
    pub haxe_version: Option<String>,
    pub java: Option<String>,
    pub ffdec: Option<String>,
    pub hashlink_src: bool,
    pub heaps: bool,
    pub hlsdl: bool,
    pub clang: Option<String>,
    pub cargo: Option<String>,
}

pub fn doctor(root: &Path) -> DoctorReport {
    let hb = haxe_bin(root);
    let jb = java_bin(root);
    let ff = ffdec_jar(root);
    let haxe_version = if hb.exists() {
        let mut cmd = Command::new(&hb);
        cmd.arg("--version");
        if let Some(parent) = hb.parent() {
            cmd.env("HAXE_STD_PATH", parent.join("std"));
        }
        cmd.output()
            .ok()
            .filter(|o| o.status.success())
            .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
    } else {
        None
    };

    let os_name = if cfg!(target_os = "macos") {
        "Darwin"
    } else if cfg!(target_os = "windows") {
        "Windows"
    } else {
        "Linux"
    };
    let arch_name = if cfg!(target_arch = "aarch64") {
        "arm64"
    } else {
        std::env::consts::ARCH
    };

    DoctorReport {
        os: os_name.to_string(),
        arch: arch_name.to_string(),
        haxe: hb.exists().then(|| hb.to_string_lossy().into_owned()),
        haxe_version,
        java: jb.exists().then(|| jb.to_string_lossy().into_owned()),
        ffdec: ff.exists().then(|| ff.to_string_lossy().into_owned()),
        hashlink_src: tools_dir(root).join("hashlink-src").join("src").join("gc.c").exists(),
        heaps: haxelib_dir(root, "heaps").exists(),
        hlsdl: haxelib_dir(root, "hlsdl").exists(),
        clang: which_cmd("clang").map(|p| p.to_string_lossy().into_owned()),
        cargo: which_cmd("cargo").map(|p| p.to_string_lossy().into_owned()),
    }
}

fn download_file(url: &str, dst: &Path) -> Result<PathBuf, String> {
    if dst.exists() && fs::metadata(dst).map(|m| m.len() > 0).unwrap_or(false) {
        return Ok(dst.to_path_buf());
    }
    if let Some(p) = dst.parent() {
        fs::create_dir_all(p).map_err(|e| e.to_string())?;
    }
    let tmp = dst.with_extension("part");
    println!("Downloading {url} -> {}", dst.file_name().unwrap_or_default().to_string_lossy());
    let status = Command::new("curl")
        .args(["-fSL", "--retry", "3", "-A", "DopamineBH-Toolchain/2.0-Rust", "-o"])
        .arg(&tmp)
        .arg(url)
        .status()
        .map_err(|e| format!("curl failed: {e}"))?;
    if !status.success() {
        return Err(format!("download failed for {url}"));
    }
    fs::rename(&tmp, dst).map_err(|e| e.to_string())?;
    Ok(dst.to_path_buf())
}

fn extract_tar_gz(arc: &Path, dest: &Path, strip: usize) -> Result<(), String> {
    fs::create_dir_all(dest).map_err(|e| e.to_string())?;
    let mut cmd = Command::new("tar");
    cmd.arg("-xzf").arg(arc).arg("-C").arg(dest);
    if strip > 0 {
        cmd.arg(format!("--strip-components={strip}"));
    }
    let st = cmd.status().map_err(|e| format!("tar failed: {e}"))?;
    if !st.success() {
        return Err(format!("tar extraction failed for {}", arc.display()));
    }
    Ok(())
}

fn extract_zip(arc: &Path, dest: &Path) -> Result<(), String> {
    fs::create_dir_all(dest).map_err(|e| e.to_string())?;
    let st = Command::new("unzip")
        .args(["-oq"])
        .arg(arc)
        .arg("-d")
        .arg(dest)
        .status()
        .map_err(|e| format!("unzip failed: {e}"))?;
    if !st.success() {
        return Err(format!("unzip failed for {}", arc.display()));
    }
    Ok(())
}

pub fn ensure_toolchain(root: &Path) -> Result<HashMap<String, PathBuf>, String> {
    let tools = tools_dir(root);
    let downloads = tools.join("downloads");
    fs::create_dir_all(&downloads).map_err(|e| e.to_string())?;

    // 1. Haxe 4.3.7
    if !haxe_bin(root).exists() {
        let plat = platforms::current();
        let name = plat.haxe_archive_name(HAXE_VERSION);
        let url = format!("https://github.com/HaxeFoundation/haxe/releases/download/{HAXE_VERSION}/{name}");
        let arc = download_file(&url, &downloads.join(&name))?;
        if name.ends_with(".tar.gz") {
            extract_tar_gz(&arc, &tools.join("haxe"), 1)?;
        } else {
            extract_zip(&arc, &tools.join("haxe"))?;
        }
    }

    // 2. HashLink 1.15 source
    let hl_src = tools.join("hashlink-src");
    if !hl_src.join("src").join("gc.c").exists() {
        let url = format!("https://github.com/HaxeFoundation/hashlink/archive/refs/tags/{HL_VERSION}.tar.gz");
        let arc = download_file(&url, &downloads.join(format!("hashlink-{HL_VERSION}.tar.gz")))?;
        extract_tar_gz(&arc, &hl_src, 1)?;
    }

    // 3. Haxe libraries
    let mut zips: Vec<(&str, &str, String, PathBuf)> = vec![
        ("heaps", "2,1,0", "https://lib.haxe.org/files/3.0/heaps-2,1,0.zip".into(), tools.join("haxelib/heaps/2,1,0")),
        ("format", FORMAT_COMMIT, format!("https://github.com/HaxeFoundation/format/archive/{FORMAT_COMMIT}.zip"), tools.join("haxelib/format")),
        ("hlsdl", "1,15,0", "https://lib.haxe.org/files/3.0/hlsdl-1,15,0.zip".into(), tools.join("haxelib/hlsdl/1,15,0")),
        ("openfl", "9,5,2", "https://lib.haxe.org/files/3.0/openfl-9,5,2.zip".into(), tools.join("haxelib/openfl/9,5,2")),
        ("lime", "8,3,2", "https://lib.haxe.org/files/3.0/lime-8,3,2.zip".into(), tools.join("haxelib/lime/8,3,2")),
    ];
    if cfg!(target_os = "windows") {
        zips.push(("hldx", "1,15,0", "https://lib.haxe.org/files/3.0/hldx-1,15,0.zip".into(), tools.join("haxelib/hldx/1,15,0")));
    }
    for (name, ver, url, dest) in zips {
        let empty = !dest.exists() || fs::read_dir(&dest).map(|mut d| d.next().is_none()).unwrap_or(true);
        if empty {
            let arc = download_file(&url, &downloads.join(format!("{name}-{ver}.zip")))?;
            extract_zip(&arc, &dest)?;
        }
    }

    // 4. Temurin JRE 21
    if !java_bin(root).exists() {
        let adopt_os = platforms::current().adoptium_os();
        let adopt_arch = if cfg!(target_arch = "aarch64") { "aarch64" } else { "x64" };
        let ext = if adopt_os == "windows" { "zip" } else { "tar.gz" };
        let url = format!("https://api.adoptium.net/v3/binary/latest/21/ga/{adopt_os}/{adopt_arch}/jre/hotspot/normal/eclipse");
        let arc = download_file(&url, &downloads.join(format!("temurin21-jre-{adopt_os}-{adopt_arch}.{ext}")))?;
        let jre_dir = tools.join("jre");
        if ext == "zip" {
            extract_zip(&arc, &jre_dir)?;
        } else {
            extract_tar_gz(&arc, &jre_dir, 1)?;
        }
    }

    // 5. FFDec
    if !ffdec_jar(root).exists() {
        let url = format!("https://github.com/jindrapetrik/jpexs-decompiler/releases/download/version{FFDEC_VERSION}/ffdec_{FFDEC_VERSION}.zip");
        let arc = download_file(&url, &downloads.join(format!("ffdec_{FFDEC_VERSION}.zip")))?;
        extract_zip(&arc, &tools.join("ffdec"))?;
    }

    let mut out = HashMap::new();
    out.insert("haxe".into(), haxe_bin(root));
    out.insert("java".into(), java_bin(root));
    out.insert("ffdec".into(), ffdec_jar(root));
    out.insert("hashlink_src".into(), hl_src);
    Ok(out)
}
