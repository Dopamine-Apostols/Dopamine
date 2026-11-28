use std::fs;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::Sender;
use std::thread;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");

pub const BREW_REQUIRED_FORMULAE: &[&str] = &[
    "sdl2-compat",
    "libpng",
    "jpeg-turbo",
    "libuv",
    "zlib",
];

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub install_dir: PathBuf,
    pub install_deps: bool,
    pub install_rosetta: bool,
    pub bootstrap_toolchain: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            install_dir: default_install_dir(),
            install_deps: true,
            install_rosetta: is_apple_silicon(),
            bootstrap_toolchain: true,
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct PrereqStatus {
    pub xcode_clt_dir: Option<PathBuf>,
    pub clang_version: Option<String>,
    pub rosetta_ok: bool,
    pub brew_exe: Option<PathBuf>,
    pub brew_prefix: Option<PathBuf>,
    pub python_exe: Option<PathBuf>,
    pub python_version: Option<String>,
    pub missing_brew_libs: Vec<String>,
    pub steam_game_dir: Option<PathBuf>,
}

impl PrereqStatus {
    pub fn xcode_ok(&self) -> bool {
        self.xcode_clt_dir.is_some() && self.clang_version.is_some()
    }

    pub fn brew_libs_ok(&self) -> bool {
        self.brew_exe.is_some() && self.missing_brew_libs.is_empty()
    }
}

#[derive(Debug, Clone)]
pub enum InstallEvent {
    Step { current: u32, total: u32, label: String },
    Log(String),
    Done {
        ok: bool,
        summary: String,
        app_bundle: PathBuf,
        #[allow(dead_code)]
        python_exe: Option<PathBuf>,
    },
}

pub fn is_apple_silicon() -> bool {
    cfg!(target_arch = "aarch64")
}

pub fn arch_label() -> &'static str {
    if is_apple_silicon() {
        "Apple Silicon arm64"
    } else {
        "Intel x64"
    }
}

pub fn default_install_dir() -> PathBuf {
    if let Ok(home) = std::env::var("HOME") {
        if !home.trim().is_empty() {
            return PathBuf::from(home.trim())
                .join("Applications")
                .join("DopamineBH Studio.app");
        }
    }
    PathBuf::from("DopamineBH Studio.app")
}

pub fn system_applications_dir() -> PathBuf {
    PathBuf::from("/Applications/DopamineBH Studio.app")
}

/// Ensures the install destination resolves to a `.app` bundle directory.
pub fn resolve_app_bundle_path(raw: &Path) -> PathBuf {
    let is_app = raw
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.eq_ignore_ascii_case("app"))
        .unwrap_or(false);
    if is_app {
        raw.to_path_buf()
    } else {
        raw.join("DopamineBH Studio.app")
    }
}

fn read_lossy_lines<R: Read, F: FnMut(String)>(reader: R, mut on_line: F) {
    let mut br = BufReader::new(reader);
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match br.read_until(b'\n', &mut buf) {
            Ok(0) => break,
            Ok(_) => {
                while matches!(buf.last(), Some(b'\n' | b'\r')) {
                    buf.pop();
                }
                on_line(String::from_utf8_lossy(&buf).into_owned());
            }
            Err(_) => break,
        }
    }
}

fn run_streamed<F>(cmd: &mut Command, mut log: F) -> Result<i32, String>
where
    F: FnMut(String) + Send + 'static,
{
    cmd.stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("failed to launch process: {e}"))?;
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();

    let (ltx, lrx) = std::sync::mpsc::channel::<String>();
    let t_out = stdout.map(|so| {
        let tx = ltx.clone();
        thread::spawn(move || {
            read_lossy_lines(so, |line| {
                let _ = tx.send(line);
            });
        })
    });
    let t_err = stderr.map(|se| {
        let tx = ltx.clone();
        thread::spawn(move || {
            read_lossy_lines(se, |line| {
                let _ = tx.send(line);
            });
        })
    });
    drop(ltx);

    for line in lrx {
        log(line);
    }
    if let Some(t) = t_out {
        let _ = t.join();
    }
    if let Some(t) = t_err {
        let _ = t.join();
    }

    let status = child.wait().map_err(|e| format!("wait failed: {e}"))?;
    Ok(status.code().unwrap_or(-1))
}

pub fn detect_brew_prefix_from(candidates: &[PathBuf]) -> Option<PathBuf> {
    for prefix in candidates {
        if prefix.join("bin").join("brew").is_file() {
            return Some(prefix.clone());
        }
    }
    for prefix in candidates {
        if prefix.join("opt").is_dir() {
            return Some(prefix.clone());
        }
    }
    None
}

pub fn detect_brew_prefix() -> Option<PathBuf> {
    detect_brew_prefix_from(&[PathBuf::from("/opt/homebrew"), PathBuf::from("/usr/local")])
}

pub fn find_brew_exe() -> Option<PathBuf> {
    for cand in ["/opt/homebrew/bin/brew", "/usr/local/bin/brew"] {
        let p = PathBuf::from(cand);
        if p.is_file() {
            return Some(p);
        }
    }
    if let Ok(path_var) = std::env::var("PATH") {
        for dir in path_var.split(':') {
            if dir.is_empty() {
                continue;
            }
            let p = PathBuf::from(dir).join("brew");
            if p.is_file() {
                return Some(p);
            }
        }
    }
    None
}

pub fn find_missing_brew_libs_in(opt_dirs: &[PathBuf]) -> Vec<String> {
    let has_pkg = |pkg: &str| opt_dirs.iter().any(|dir| dir.join(pkg).exists());
    let mut missing = Vec::new();
    for &pkg in BREW_REQUIRED_FORMULAE {
        let found = if pkg == "sdl2-compat" {
            has_pkg("sdl2-compat") || has_pkg("sdl2")
        } else {
            has_pkg(pkg)
        };
        if !found {
            missing.push(pkg.to_string());
        }
    }
    missing
}

pub fn find_missing_brew_libs(brew_prefix: Option<&Path>) -> Vec<String> {
    let mut opt_dirs = Vec::new();
    if let Some(prefix) = brew_prefix {
        opt_dirs.push(prefix.join("opt"));
    }
    for default_opt in ["/opt/homebrew/opt", "/usr/local/opt"] {
        let p = PathBuf::from(default_opt);
        if !opt_dirs.contains(&p) {
            opt_dirs.push(p);
        }
    }
    find_missing_brew_libs_in(&opt_dirs)
}

/// Checks whether a Python executable is real and >= 3.11.
fn probe_python_version(exe: &Path) -> Option<String> {
    if !exe.is_file() {
        return None;
    }
    let out = Command::new(exe)
        .args([
            "-c",
            "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')",
        ])
        .stdin(Stdio::null())
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let ver = String::from_utf8_lossy(&out.stdout).trim().to_string();
    let mut parts = ver.split('.');
    let maj: u32 = parts.next()?.parse().ok()?;
    let min: u32 = parts.next()?.parse().ok()?;
    if maj > 3 || (maj == 3 && min >= 11) {
        Some(ver)
    } else {
        None
    }
}

pub fn find_python() -> Option<(PathBuf, String)> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let trimmed = explicit.trim();
        if !trimmed.is_empty() {
            candidates.push(PathBuf::from(trimmed));
        }
    }
    candidates.push(PathBuf::from("/opt/homebrew/bin/python3"));
    candidates.push(PathBuf::from("/usr/local/bin/python3"));
    for prefix in ["/opt/homebrew/opt", "/usr/local/opt"] {
        for minor in (11..=16).rev() {
            candidates.push(PathBuf::from(format!(
                "{prefix}/python@3.{minor}/bin/python3.{minor}"
            )));
        }
    }
    candidates.push(PathBuf::from(
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    ));
    if let Ok(rd) = fs::read_dir("/Library/Frameworks/Python.framework/Versions") {
        let mut fw: Vec<PathBuf> = rd
            .flatten()
            .map(|e| e.path().join("bin").join("python3"))
            .collect();
        fw.sort();
        fw.reverse();
        candidates.extend(fw);
    }
    if let Ok(path_var) = std::env::var("PATH") {
        let sep = if cfg!(windows) { ';' } else { ':' };
        for dir in path_var.split(sep) {
            if !dir.is_empty() {
                candidates.push(PathBuf::from(dir).join("python3"));
            }
        }
    }

    let mut seen: Vec<PathBuf> = Vec::new();
    for cand in candidates {
        if seen.contains(&cand) {
            continue;
        }
        seen.push(cand.clone());
        if let Some(ver) = probe_python_version(&cand) {
            return Some((cand, ver));
        }
    }
    None
}

pub fn parse_steam_library_vdf(vdf_text: &str) -> Vec<PathBuf> {
    let mut out = Vec::new();
    for line in vdf_text.lines() {
        let trimmed = line.trim();
        let lower = trimmed.to_ascii_lowercase();
        if lower.starts_with("\"path\"") {
            let rest = trimmed[6..].trim();
            if rest.starts_with('"') && rest.ends_with('"') && rest.len() >= 2 {
                let raw = &rest[1..rest.len() - 1];
                out.push(PathBuf::from(raw.replace("\\\\", "\\")));
            }
        }
    }
    out
}

pub fn find_steam_brawlhalla() -> Option<PathBuf> {
    if let Ok(explicit) = std::env::var("DOPAMINE_GAME_DIR") {
        let p = PathBuf::from(explicit.trim());
        if p.join("BrawlhallaAir.swf").is_file() {
            return Some(p);
        }
        let app_res = p.join("Brawlhalla.app/Contents/Resources");
        if app_res.join("BrawlhallaAir.swf").is_file() {
            return Some(app_res);
        }
    }

    let mut roots: Vec<PathBuf> = Vec::new();
    if let Ok(home) = std::env::var("HOME") {
        if !home.trim().is_empty() {
            roots.push(
                PathBuf::from(home.trim())
                    .join("Library")
                    .join("Application Support")
                    .join("Steam"),
            );
        }
    }

    let mut libraries = roots.clone();
    for r in &roots {
        let vdf = r.join("steamapps").join("libraryfolders.vdf");
        if let Ok(txt) = fs::read_to_string(&vdf) {
            libraries.extend(parse_steam_library_vdf(&txt));
        }
    }

    for lib in libraries {
        let game = lib.join("steamapps").join("common").join("Brawlhalla");
        let app_res = game.join("Brawlhalla.app/Contents/Resources");
        if app_res.join("BrawlhallaAir.swf").is_file() {
            return Some(app_res);
        }
        if game.join("BrawlhallaAir.swf").is_file() {
            return Some(game);
        }
    }
    None
}

fn probe_xcode_clt() -> (Option<PathBuf>, Option<String>) {
    let clt_dir = Command::new("xcode-select")
        .arg("-p")
        .stdin(Stdio::null())
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| PathBuf::from(String::from_utf8_lossy(&o.stdout).trim()))
        .filter(|p| p.is_dir());

    let clang_ver = Command::new("clang")
        .arg("--version")
        .stdin(Stdio::null())
        .output()
        .ok()
        .filter(|o| o.status.success())
        .and_then(|o| {
            String::from_utf8_lossy(&o.stdout)
                .lines()
                .next()
                .map(|l| l.trim().to_string())
        })
        .filter(|s| !s.is_empty());

    (clt_dir, clang_ver)
}

fn probe_rosetta() -> bool {
    if !cfg!(all(target_os = "macos", target_arch = "aarch64")) {
        return !is_apple_silicon();
    }
    Command::new("arch")
        .args(["-x86_64", "/usr/bin/true"])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub fn probe_prerequisites() -> PrereqStatus {
    let (xcode_clt_dir, clang_version) = probe_xcode_clt();
    let brew_exe = find_brew_exe();
    let brew_prefix = brew_exe
        .as_deref()
        .and_then(|b| b.parent())
        .and_then(|bin| bin.parent())
        .map(Path::to_path_buf)
        .or_else(detect_brew_prefix);
    let missing_brew_libs = find_missing_brew_libs(brew_prefix.as_deref());
    let (python_exe, python_version) = match find_python() {
        Some((p, v)) => (Some(p), Some(v)),
        None => (None, None),
    };

    PrereqStatus {
        xcode_clt_dir,
        clang_version,
        rosetta_ok: probe_rosetta(),
        brew_exe,
        brew_prefix,
        python_exe,
        python_version,
        missing_brew_libs,
        steam_game_dir: find_steam_brawlhalla(),
    }
}

pub fn build_refreshed_env_path(
    existing: &str,
    python_exe: Option<&Path>,
    brew_prefix: Option<&Path>,
) -> String {
    let mut parts: Vec<String> = Vec::new();
    let mut push_unique = |entry: &str| {
        let clean = entry.trim().trim_end_matches('/');
        if !clean.is_empty() && !parts.iter().any(|p| p == clean) {
            parts.push(clean.to_string());
        }
    };

    if let Some(py) = python_exe {
        if let Some(dir) = py.parent() {
            let s = dir.to_string_lossy();
            if !s.is_empty() && s != "." {
                push_unique(&s);
            }
        }
    }
    if let Some(prefix) = brew_prefix {
        let p = prefix.to_string_lossy().replace('\\', "/");
        let p = p.trim_end_matches('/');
        push_unique(&format!("{p}/bin"));
        push_unique(&format!("{p}/sbin"));
    }
    push_unique("/opt/homebrew/bin");
    push_unique("/opt/homebrew/sbin");
    push_unique("/usr/local/bin");
    push_unique("/usr/local/sbin");

    if existing.trim().is_empty() {
        for fallback in ["/usr/bin", "/bin", "/usr/sbin", "/sbin"] {
            push_unique(fallback);
        }
    } else {
        for entry in existing.split(':') {
            push_unique(entry);
        }
    }
    parts.join(":")
}

pub fn generate_info_plist(version: &str) -> String {
    format!(
        r#"<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleDisplayName</key>
    <string>DopamineBH Studio</string>
    <key>CFBundleExecutable</key>
    <string>dopamine-studio-macos</string>
    <key>CFBundleIdentifier</key>
    <string>com.dopaminebh.studio</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>DopamineBH Studio</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>{version}</string>
    <key>CFBundleVersion</key>
    <string>{version}</string>
    <key>LSApplicationCategoryType</key>
    <string>public.app-category.games</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
"#
    )
}

fn sh_single_quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\"'\"'"))
}

pub fn generate_uninstall_script(app_bundle: &Path) -> String {
    let app_q = sh_single_quote(&app_bundle.to_string_lossy());
    format!(
        r#"#!/bin/bash
# DopamineBH Studio macOS Uninstaller (leaves Steam Brawlhalla untouched)
set -euo pipefail

APP_BUNDLE={app_q}
DATA_DIR="$HOME/Library/Application Support/DopamineBH"

echo "Uninstalling DopamineBH Studio..."
pkill -x dopamine-studio-macos 2>/dev/null || true
pkill -x DopamineBH 2>/dev/null || true

if [ -d "$APP_BUNDLE" ]; then
    rm -rf "$APP_BUNDLE"
    echo "Removed $APP_BUNDLE"
else
    echo "Bundle already removed: $APP_BUNDLE"
fi

PURGE_DATA=0
for arg in "$@"; do
    if [ "$arg" = "--purge-data" ]; then
        PURGE_DATA=1
    fi
done

if [ -d "$DATA_DIR" ]; then
    if [ "$PURGE_DATA" -eq 1 ]; then
        rm -rf "$DATA_DIR"
        echo "Removed $DATA_DIR"
    elif [ -t 0 ]; then
        printf "Also remove %s? [y/N] " "$DATA_DIR"
        read -r REPLY || REPLY=""
        case "$REPLY" in
            [yY]|[yY][eE][sS])
                rm -rf "$DATA_DIR"
                echo "Removed $DATA_DIR"
                ;;
            *)
                echo "Kept $DATA_DIR"
                ;;
        esac
    fi
fi

echo "DopamineBH Studio uninstalled."
"#
    )
}

fn emit_log(tx: &Sender<InstallEvent>, msg: impl Into<String>) {
    let _ = tx.send(InstallEvent::Log(msg.into()));
}

fn emit_step(tx: &Sender<InstallEvent>, current: u32, total: u32, label: impl Into<String>) {
    let _ = tx.send(InstallEvent::Step {
        current,
        total,
        label: label.into(),
    });
}

fn ad_hoc_codesign(app_bundle: &Path, tx: &Sender<InstallEvent>) -> Result<(), String> {
    if !cfg!(target_os = "macos") {
        emit_log(tx, "Skipping ad-hoc codesign on non-macOS host.");
        return Ok(());
    }
    let mut cmd = Command::new("codesign");
    cmd.args(["--force", "--deep", "--sign", "-"]).arg(app_bundle);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  [codesign] {l}")))?;
    if rc != 0 {
        return Err(format!("codesign failed with exit code {rc}"));
    }
    emit_log(tx, format!("Ad-hoc signed {}", app_bundle.display()));
    Ok(())
}

fn ensure_xcode_clt(tx: &Sender<InstallEvent>) -> Result<(), String> {
    let (dir, clang) = probe_xcode_clt();
    if let (Some(d), Some(c)) = (dir, clang) {
        emit_log(tx, format!("Xcode CLT ready: {} ({c})", d.display()));
        return Ok(());
    }
    emit_log(
        tx,
        "Xcode Command Line Tools missing; launching Apple CLT installer (`xcode-select --install`)...",
    );
    let _ = Command::new("xcode-select")
        .arg("--install")
        .stdin(Stdio::null())
        .spawn();
    Err(
        "Xcode Command Line Tools installation requires confirming Apple's system dialog. \
         Complete the prompt (or run `xcode-select --install` in Terminal), then click Install again."
            .to_string(),
    )
}

fn ensure_homebrew(tx: &Sender<InstallEvent>) -> Result<PathBuf, String> {
    if let Some(brew) = find_brew_exe() {
        emit_log(tx, format!("Homebrew ready: {}", brew.display()));
        return Ok(brew);
    }
    emit_log(
        tx,
        "Homebrew not found; attempting non-interactive Homebrew installation...",
    );
    let mut cmd = Command::new("/bin/bash");
    cmd.env("NONINTERACTIVE", "1").args([
        "-c",
        "set -euo pipefail; script=$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh); /bin/bash -c \"$script\"",
    ]);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  [brew-install] {l}")))?;
    if rc != 0 {
        return Err(format!(
            "Automatic Homebrew installation exited with code {rc} (sudo/TTY may be required). \
             Run `/bin/bash -c \"$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\"` in Terminal, then re-run setup."
        ));
    }
    find_brew_exe().ok_or_else(|| {
        "Homebrew installation completed, but `brew` could not be located in /opt/homebrew/bin or /usr/local/bin."
            .to_string()
    })
}

fn ensure_brew_deps_and_python(brew_exe: &Path, tx: &Sender<InstallEvent>) -> Result<PathBuf, String> {
    let brew_prefix = brew_exe
        .parent()
        .and_then(|bin| bin.parent())
        .map(Path::to_path_buf);

    let mut to_install: Vec<String> = Vec::new();
    if find_python().is_none() {
        to_install.push("python@3.12".to_string());
    }
    to_install.extend(find_missing_brew_libs(brew_prefix.as_deref()));

    if to_install.is_empty() {
        emit_log(
            tx,
            "All required Homebrew HashLink libraries and Python 3.11+ are already installed.",
        );
    } else {
        emit_log(
            tx,
            format!("Installing missing Homebrew formulae: {}", to_install.join(" ")),
        );
        let cur_path = std::env::var("PATH").unwrap_or_default();
        let env_path = build_refreshed_env_path(&cur_path, None, brew_prefix.as_deref());
        let mut cmd = Command::new(brew_exe);
        cmd.env("HOMEBREW_NO_AUTO_UPDATE", "1")
            .env("PATH", env_path)
            .arg("install")
            .args(&to_install);
        let tx_c = tx.clone();
        let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  [brew] {l}")))?;
        if rc != 0 {
            return Err(format!("`brew install` failed with exit code {rc}"));
        }
    }

    let missing_after = find_missing_brew_libs(brew_prefix.as_deref());
    if !missing_after.is_empty() {
        return Err(format!(
            "Homebrew finished, but required libraries are still missing: {}",
            missing_after.join(", ")
        ));
    }

    find_python()
        .map(|(p, ver)| {
            emit_log(tx, format!("Using Python {ver}: {}", p.display()));
            p
        })
        .ok_or_else(|| {
            "Python 3.11+ could not be located after Homebrew installation.".to_string()
        })
}

fn ensure_rosetta(tx: &Sender<InstallEvent>) -> Result<(), String> {
    if !cfg!(all(target_os = "macos", target_arch = "aarch64")) {
        emit_log(tx, "Rosetta 2 not required on this host.");
        return Ok(());
    }
    if probe_rosetta() {
        emit_log(tx, "Rosetta 2 is already installed (x86_64 Wwise audio helper ready).");
        return Ok(());
    }
    emit_log(
        tx,
        "Installing Rosetta 2 via `softwareupdate --install-rosetta --agree-to-license`...",
    );
    let mut cmd = Command::new("/usr/sbin/softwareupdate");
    cmd.args(["--install-rosetta", "--agree-to-license"]);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  [rosetta] {l}")))?;
    if rc != 0 || !probe_rosetta() {
        return Err(format!(
            "Rosetta 2 installation failed (exit code {rc}). You can install it manually via `softwareupdate --install-rosetta`."
        ));
    }
    emit_log(tx, "Rosetta 2 installed cleanly.");
    Ok(())
}

pub fn run_full_install(
    payload: &'static [u8],
    opts: InstallOptions,
    tx: Sender<InstallEvent>,
) {
    let total_steps = 6u32;
    let app_bundle = resolve_app_bundle_path(&opts.install_dir);
    let contents_dir = app_bundle.join("Contents");
    let resources_dir = contents_dir.join("Resources");

    // Step 1: Assemble DopamineBH Studio.app bundle
    emit_step(
        &tx,
        1,
        total_steps,
        format!("Installing DopamineBH Studio.app to {}", app_bundle.display()),
    );
    let mut last_pct = 0usize;
    let extract_res = crate::bundle::extract_app_bundle(payload, &app_bundle, |i, n, rel| {
        let pct = if n > 0 { (i * 100) / n } else { 100 };
        if i == 1 || i == n || pct >= last_pct + 20 || rel == crate::bundle::STUDIO_BINARY_ENTRY {
            last_pct = pct;
            emit_log(&tx, format!("  [{i}/{n}] {rel}"));
        }
    });
    match extract_res {
        Ok(n) => emit_log(&tx, format!("Extracted {n} open-source files into bundle.")),
        Err(e) => {
            let _ = tx.send(InstallEvent::Done {
                ok: false,
                summary: format!("Extraction failed: {e}"),
                app_bundle,
                python_exe: None,
            });
            return;
        }
    }

    if let Err(e) = fs::write(
        contents_dir.join("Info.plist"),
        generate_info_plist(APP_VERSION),
    ) {
        let _ = tx.send(InstallEvent::Done {
            ok: false,
            summary: format!("Failed to write Contents/Info.plist: {e}"),
            app_bundle,
            python_exe: None,
        });
        return;
    }

    let uninstall_path = resources_dir.join("Uninstall DopamineBH.command");
    if let Err(e) = fs::write(&uninstall_path, generate_uninstall_script(&app_bundle))
        .map_err(|e| format!("failed to write uninstaller: {e}"))
        .and_then(|_| crate::bundle::set_executable(&uninstall_path))
    {
        let _ = tx.send(InstallEvent::Done {
            ok: false,
            summary: format!("Failed to create uninstaller: {e}"),
            app_bundle,
            python_exe: None,
        });
        return;
    }

    if let Err(e) = ad_hoc_codesign(&app_bundle, &tx) {
        let _ = tx.send(InstallEvent::Done {
            ok: false,
            summary: format!("Ad-hoc code signing failed: {e}"),
            app_bundle,
            python_exe: None,
        });
        return;
    }

    // Step 2: Check / install Xcode CLT & Homebrew
    let mut brew_exe = find_brew_exe();
    if opts.install_deps {
        emit_step(&tx, 2, total_steps, "Checking Xcode Command Line Tools & Homebrew");
        if let Err(e) = ensure_xcode_clt(&tx) {
            let _ = tx.send(InstallEvent::Done {
                ok: false,
                summary: e,
                app_bundle,
                python_exe: None,
            });
            return;
        }
        match ensure_homebrew(&tx) {
            Ok(b) => brew_exe = Some(b),
            Err(e) => {
                let _ = tx.send(InstallEvent::Done {
                    ok: false,
                    summary: e,
                    app_bundle,
                    python_exe: None,
                });
                return;
            }
        }
    } else {
        emit_step(&tx, 2, total_steps, "Skipping Xcode CLT / Homebrew checks (--skip-deps)");
    }

    // Step 3: Install missing Homebrew dependencies & Python 3.11+
    let mut python_exe: Option<PathBuf> = find_python().map(|(p, _)| p);
    if opts.install_deps {
        emit_step(
            &tx,
            3,
            total_steps,
            "Checking / installing Homebrew HashLink libs & Python 3.11+",
        );
        if let Some(ref brew) = brew_exe {
            match ensure_brew_deps_and_python(brew, &tx) {
                Ok(py) => python_exe = Some(py),
                Err(e) => {
                    let _ = tx.send(InstallEvent::Done {
                        ok: false,
                        summary: format!("Homebrew dependency setup failed: {e}"),
                        app_bundle,
                        python_exe,
                    });
                    return;
                }
            }
        }
    } else {
        emit_step(
            &tx,
            3,
            total_steps,
            "Skipping Homebrew library & Python installation (--skip-deps)",
        );
    }

    // Step 4: Optional Rosetta 2 for x86_64 Wwise audio helper on Apple Silicon
    if opts.install_rosetta && is_apple_silicon() {
        emit_step(
            &tx,
            4,
            total_steps,
            "Checking / installing Rosetta 2 (x86_64 Wwise audio helper)",
        );
        if let Err(e) = ensure_rosetta(&tx) {
            emit_log(&tx, format!("Warning: {e}"));
        }
    } else {
        emit_step(&tx, 4, total_steps, "Skipping Rosetta 2 installation");
    }

    let brew_prefix = brew_exe
        .as_deref()
        .and_then(|b| b.parent())
        .and_then(|bin| bin.parent())
        .map(Path::to_path_buf)
        .or_else(detect_brew_prefix);

    // Step 5: Bootstrap portable toolchain (Haxe, HashLink, Heaps, JRE 21, FFDec)
    if opts.bootstrap_toolchain {
        emit_step(
            &tx,
            5,
            total_steps,
            "Bootstrapping portable toolchain (Haxe, HashLink, Heaps, JRE 21, FFDec)",
        );
        if let Some(ref py) = python_exe {
            let cur_path = std::env::var("PATH").unwrap_or_default();
            let refreshed = build_refreshed_env_path(&cur_path, Some(py), brew_prefix.as_deref());
            let mut cmd = Command::new(py);
            cmd.current_dir(&resources_dir)
                .env("PATH", &refreshed)
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8:replace")
                .env("PYTHONDONTWRITEBYTECODE", "1")
                .args(["-u", "dopamine.py", "setup"]);
            let tx_c = tx.clone();
            match run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  {l}"))) {
                Ok(0) => {
                    emit_log(&tx, "Portable toolchain (.tools/) bootstrapped cleanly.");
                    if let Err(e) = ad_hoc_codesign(&app_bundle, &tx) {
                        emit_log(&tx, format!("Warning: post-setup re-sign failed: {e}"));
                    }
                }
                Ok(code) => {
                    let _ = tx.send(InstallEvent::Done {
                        ok: false,
                        summary: format!("Toolchain bootstrap failed (exit code {code})"),
                        app_bundle,
                        python_exe,
                    });
                    return;
                }
                Err(e) => {
                    let _ = tx.send(InstallEvent::Done {
                        ok: false,
                        summary: format!("Failed to run dopamine.py setup: {e}"),
                        app_bundle,
                        python_exe,
                    });
                    return;
                }
            }
        } else {
            emit_log(&tx, "Warning: Python 3.11+ not found; skipped portable toolchain bootstrap.");
        }
    } else {
        emit_step(
            &tx,
            5,
            total_steps,
            "Skipping portable toolchain bootstrap (--skip-toolchain)",
        );
    }

    // Step 6: Run dopamine.py doctor inside the installed bundle
    emit_step(&tx, 6, total_steps, "Verifying installation (dopamine.py doctor)");
    if let Some(ref py) = python_exe {
        let cur_path = std::env::var("PATH").unwrap_or_default();
        let refreshed = build_refreshed_env_path(&cur_path, Some(py), brew_prefix.as_deref());
        let mut cmd = Command::new(py);
        cmd.current_dir(&resources_dir)
            .env("PATH", &refreshed)
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8:replace")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .args(["-u", "dopamine.py", "doctor"]);
        let tx_c = tx.clone();
        match run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  {l}"))) {
            Ok(0) => emit_log(&tx, "Doctor check passed."),
            Ok(code) => emit_log(&tx, format!("Doctor exited with code {code} (check output above).")),
            Err(e) => emit_log(&tx, format!("Doctor check skipped: {e}")),
        }
    } else {
        emit_log(&tx, "Doctor check skipped: Python 3.11+ not detected.");
    }

    let _ = tx.send(InstallEvent::Done {
        ok: true,
        summary: format!(
            "DopamineBH Studio installed cleanly to {}",
            app_bundle.display()
        ),
        app_bundle,
        python_exe,
    });
}

pub fn launch_installed_studio(app_bundle: &Path) -> Result<(), String> {
    let exe = app_bundle
        .join("Contents")
        .join("MacOS")
        .join(crate::bundle::STUDIO_BINARY_ENTRY);
    if !exe.is_file() {
        return Err(format!("Launcher binary not found at {}", exe.display()));
    }
    if cfg!(target_os = "macos") {
        Command::new("open")
            .arg("-a")
            .arg(app_bundle)
            .spawn()
            .map(|_| ())
            .map_err(|e| format!("Failed to open {}: {e}", app_bundle.display()))
    } else {
        Command::new(&exe)
            .spawn()
            .map(|_| ())
            .map_err(|e| format!("Failed to launch {}: {e}", exe.display()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn info_plist_contains_required_bundle_metadata() {
        let plist = generate_info_plist("0.2.0");
        assert!(plist.contains("<string>com.dopaminebh.studio</string>"));
        assert!(plist.contains("<string>DopamineBH Studio</string>"));
        assert!(plist.contains("<string>dopamine-studio-macos</string>"));
        assert!(plist.contains("<key>NSHighResolutionCapable</key>\n    <true/>"));
        assert!(plist.contains("<string>13.0</string>"));
        assert!(plist.contains("<string>0.2.0</string>"));
    }

    #[test]
    fn uninstall_script_targets_app_bundle_and_leaves_steam_untouched() {
        let script = generate_uninstall_script(Path::new(
            "/Users/test/Applications/DopamineBH Studio.app",
        ));
        assert!(script.starts_with("#!/bin/bash"));
        assert!(script.contains("'/Users/test/Applications/DopamineBH Studio.app'"));
        assert!(script.contains("Library/Application Support/DopamineBH"));
        assert!(!script.contains("steamapps"));
    }

    #[test]
    fn parses_steam_libraryfolders_vdf() {
        let vdf = r#"
"libraryfolders"
{
    "0"
    {
        "path"        "/Users/test/Library/Application Support/Steam"
    }
    "1"
    {
        "path"        "/Volumes/Games/SteamLibrary"
    }
}
"#;
        let libs = parse_steam_library_vdf(vdf);
        assert_eq!(
            libs,
            vec![
                PathBuf::from("/Users/test/Library/Application Support/Steam"),
                PathBuf::from("/Volumes/Games/SteamLibrary"),
            ]
        );
    }

    #[test]
    fn detects_brew_prefix_and_missing_hashlink_libs() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let base = std::env::temp_dir().join(format!("dopamine-brew-probe-{stamp}"));
        let p_arm = base.join("opt/homebrew");
        let p_intel = base.join("usr/local");
        fs::create_dir_all(p_arm.join("bin")).unwrap();
        fs::create_dir_all(p_arm.join("opt/sdl2")).unwrap();
        fs::create_dir_all(p_arm.join("opt/libpng")).unwrap();
        fs::create_dir_all(p_arm.join("opt/jpeg-turbo")).unwrap();
        fs::write(p_arm.join("bin/brew"), b"#!/bin/sh\n").unwrap();

        let found = detect_brew_prefix_from(&[p_arm.clone(), p_intel.clone()]);
        assert_eq!(found, Some(p_arm.clone()));

        // `sdl2` satisfies `sdl2-compat`, leaving only `libuv` and `zlib` missing.
        let missing = find_missing_brew_libs_in(&[p_arm.join("opt")]);
        assert_eq!(missing, vec!["libuv".to_string(), "zlib".to_string()]);

        fs::create_dir_all(p_arm.join("opt/libuv")).unwrap();
        fs::create_dir_all(p_arm.join("opt/zlib")).unwrap();
        assert!(find_missing_brew_libs_in(&[p_arm.join("opt")]).is_empty());

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn resolves_app_bundle_path_variants() {
        assert_eq!(
            resolve_app_bundle_path(Path::new("/Applications/DopamineBH Studio.app")),
            PathBuf::from("/Applications/DopamineBH Studio.app")
        );
        assert_eq!(
            resolve_app_bundle_path(Path::new("/Users/me/Applications")),
            PathBuf::from("/Users/me/Applications/DopamineBH Studio.app")
        );
    }

    #[test]
    fn refreshed_path_prepends_homebrew_and_python() {
        let p = build_refreshed_env_path(
            "/usr/bin:/bin",
            Some(Path::new("/Library/Frameworks/Python.framework/Versions/3.14/bin/python3")),
            Some(Path::new("/opt/homebrew")),
        );
        let items: Vec<&str> = p.split(':').collect();
        assert_eq!(items[0], "/Library/Frameworks/Python.framework/Versions/3.14/bin");
        assert_eq!(items[1], "/opt/homebrew/bin");
        assert!(items.contains(&"/usr/local/bin"));
        assert!(items.contains(&"/usr/bin"));
    }
}
