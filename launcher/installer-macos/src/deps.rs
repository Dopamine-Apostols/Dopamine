use dopamine_launcher_core::bundle::{extract_with_mapper, ExtractStats};
use dopamine_launcher_core::installer::{emit_log, emit_step, CommonInstallOptions, InstallEvent};
use dopamine_launcher_core::updater::set_executable_0755;
use dopamine_launcher_core::{find_python, parse_steam_library_vdf, run_streamed};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::Sender;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const STUDIO_BINARY_ENTRY: &str = "dopamine-studio-macos";

pub const BREW_REQUIRED_FORMULAE: &[&str] =
    &["sdl2-compat", "libpng", "jpeg-turbo", "libuv", "zlib"];

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub common: CommonInstallOptions,
    pub install_rosetta: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            common: CommonInstallOptions::with_default_dir(default_install_dir()),
            install_rosetta: is_apple_silicon(),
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

/// Extracts a `DBH1` bundle into a macOS `.app` bundle layout:
/// `dopamine-studio-macos` -> `Contents/MacOS/dopamine-studio-macos`, all other files -> `Contents/Resources/`.
pub fn extract_app_bundle<F>(
    compressed: &[u8],
    app_bundle_dir: &Path,
    on_file: F,
) -> Result<ExtractStats, String>
where
    F: FnMut(usize, usize, &str),
{
    let macos_dir = app_bundle_dir.join("Contents").join("MacOS");
    let resources_dir = app_bundle_dir.join("Contents").join("Resources");
    fs::create_dir_all(&macos_dir)
        .map_err(|e| format!("failed to create {}: {e}", macos_dir.display()))?;
    fs::create_dir_all(&resources_dir)
        .map_err(|e| format!("failed to create {}: {e}", resources_dir.display()))?;

    extract_with_mapper(
        compressed,
        |rel_str, rel| {
            if rel_str == STUDIO_BINARY_ENTRY {
                macos_dir.join(STUDIO_BINARY_ENTRY)
            } else {
                resources_dir.join(rel)
            }
        },
        |rel_str| {
            rel_str == STUDIO_BINARY_ENTRY
                || rel_str == "dopamine.py"
                || rel_str.ends_with(".sh")
                || rel_str.ends_with(".command")
        },
        on_file,
    )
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

fn ad_hoc_codesign(app_bundle: &Path, tx: &Sender<InstallEvent>) -> Result<(), String> {
    if !cfg!(target_os = "macos") {
        emit_log(tx, "Skipping ad-hoc codesign on non-macOS host.");
        return Ok(());
    }
    let mut cmd = Command::new("codesign");
    cmd.args(["--force", "--deep", "--sign", "-"])
        .arg(app_bundle);
    let rc = run_streamed(&mut cmd, |l, _| emit_log(tx, format!("  [codesign] {l}")))?;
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
    let rc = run_streamed(&mut cmd, |l, _| {
        emit_log(tx, format!("  [brew-install] {l}"))
    })?;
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

fn ensure_brew_deps_and_python(
    brew_exe: &Path,
    tx: &Sender<InstallEvent>,
) -> Result<PathBuf, String> {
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
            format!(
                "Installing missing Homebrew formulae: {}",
                to_install.join(" ")
            ),
        );
        let cur_path = std::env::var("PATH").unwrap_or_default();
        let env_path = build_refreshed_env_path(&cur_path, None, brew_prefix.as_deref());
        let mut cmd = Command::new(brew_exe);
        cmd.env("HOMEBREW_NO_AUTO_UPDATE", "1")
            .env("PATH", env_path)
            .arg("install")
            .args(&to_install);
        let rc = run_streamed(&mut cmd, |l, _| emit_log(tx, format!("  [brew] {l}")))?;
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
        .ok_or_else(|| "Python 3.11+ could not be located after Homebrew installation.".to_string())
}

fn ensure_rosetta(tx: &Sender<InstallEvent>) -> Result<(), String> {
    if !cfg!(all(target_os = "macos", target_arch = "aarch64")) {
        emit_log(tx, "Rosetta 2 not required on this host.");
        return Ok(());
    }
    if probe_rosetta() {
        emit_log(
            tx,
            "Rosetta 2 is already installed (x86_64 Wwise audio helper ready).",
        );
        return Ok(());
    }
    emit_log(
        tx,
        "Installing Rosetta 2 via `softwareupdate --install-rosetta --agree-to-license`...",
    );
    let mut cmd = Command::new("/usr/sbin/softwareupdate");
    cmd.args(["--install-rosetta", "--agree-to-license"]);
    let rc = run_streamed(&mut cmd, |l, _| emit_log(tx, format!("  [rosetta] {l}")))?;
    if rc != 0 || !probe_rosetta() {
        return Err(format!(
            "Rosetta 2 installation failed (exit code {rc}). You can install it manually via `softwareupdate --install-rosetta`."
        ));
    }
    emit_log(tx, "Rosetta 2 installed cleanly.");
    Ok(())
}

pub fn run_full_install(payload: &'static [u8], opts: InstallOptions, tx: Sender<InstallEvent>) {
    let total_steps = 6u32;
    let app_bundle = resolve_app_bundle_path(&opts.common.install_dir);
    let contents_dir = app_bundle.join("Contents");
    let resources_dir = contents_dir.join("Resources");

    let send_done = |ok: bool, summary: String, bundle: PathBuf, py: Option<PathBuf>| {
        let _ = tx.send(InstallEvent::Done {
            ok,
            summary,
            install_target: bundle,
            python_exe: py,
            fallback_cmd: None,
        });
    };

    // Step 1: Assemble DopamineBH Studio.app bundle
    emit_step(
        &tx,
        1,
        total_steps,
        format!(
            "Installing DopamineBH Studio.app to {}",
            app_bundle.display()
        ),
    );
    let mut last_pct = 0usize;
    let extract_res = extract_app_bundle(payload, &app_bundle, |i, n, rel| {
        let pct = (i * 100).checked_div(n).unwrap_or(100);
        if i == 1 || i == n || pct >= last_pct + 20 || rel == STUDIO_BINARY_ENTRY {
            last_pct = pct;
            emit_log(&tx, format!("  [{i}/{n}] {rel}"));
        }
    });
    match extract_res {
        Ok(stats) => emit_log(
            &tx,
            format!("Extracted {} open-source files into bundle.", stats.files),
        ),
        Err(e) => {
            send_done(false, format!("Extraction failed: {e}"), app_bundle, None);
            return;
        }
    }

    if let Err(e) = fs::write(
        contents_dir.join("Info.plist"),
        generate_info_plist(APP_VERSION),
    ) {
        send_done(
            false,
            format!("Failed to write Contents/Info.plist: {e}"),
            app_bundle,
            None,
        );
        return;
    }

    let uninstall_path = resources_dir.join("Uninstall DopamineBH.command");
    if let Err(e) = fs::write(&uninstall_path, generate_uninstall_script(&app_bundle))
        .map_err(|e| format!("failed to write uninstaller: {e}"))
        .and_then(|_| {
            set_executable_0755(&uninstall_path)
                .map_err(|e| format!("failed to chmod 0755 {}: {e}", uninstall_path.display()))
        })
    {
        send_done(
            false,
            format!("Failed to create uninstaller: {e}"),
            app_bundle,
            None,
        );
        return;
    }

    let default_renderer = if is_apple_silicon() {
        "metal"
    } else {
        "opengl"
    };
    if let Err(e) = dopamine_launcher_core::config::apply_telemetry_opt_in(
        &resources_dir,
        default_renderer,
        "async-helper",
        opts.common.telemetry_opt_in,
    ) {
        emit_log(
            &tx,
            format!("Warning: failed to write dopamine-config.json ({e})"),
        );
    } else {
        emit_log(
            &tx,
            format!(
                "Anonymous performance telemetry: {}",
                if opts.common.telemetry_opt_in {
                    "enabled (opt-in)"
                } else {
                    "disabled (default)"
                }
            ),
        );
    }

    if let Err(e) = ad_hoc_codesign(&app_bundle, &tx) {
        send_done(
            false,
            format!("Ad-hoc code signing failed: {e}"),
            app_bundle,
            None,
        );
        return;
    }

    // Step 2: Check / install Xcode CLT & Homebrew
    let mut brew_exe = find_brew_exe();
    if opts.common.install_deps {
        emit_step(
            &tx,
            2,
            total_steps,
            "Checking Xcode Command Line Tools & Homebrew",
        );
        if let Err(e) = ensure_xcode_clt(&tx) {
            send_done(false, e, app_bundle, None);
            return;
        }
        match ensure_homebrew(&tx) {
            Ok(b) => brew_exe = Some(b),
            Err(e) => {
                send_done(false, e, app_bundle, None);
                return;
            }
        }
    } else {
        emit_step(
            &tx,
            2,
            total_steps,
            "Skipping Xcode CLT / Homebrew checks (--skip-deps)",
        );
    }

    // Step 3: Install missing Homebrew dependencies & Python 3.11+
    let mut python_exe: Option<PathBuf> = find_python().map(|(p, _)| p);
    if opts.common.install_deps {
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
                    send_done(
                        false,
                        format!("Homebrew dependency setup failed: {e}"),
                        app_bundle,
                        python_exe,
                    );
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
    if opts.common.bootstrap_toolchain {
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
            match run_streamed(&mut cmd, |l, _| emit_log(&tx, format!("  {l}"))) {
                Ok(0) => {
                    emit_log(&tx, "Portable toolchain (.tools/) bootstrapped cleanly.");
                    if let Err(e) = ad_hoc_codesign(&app_bundle, &tx) {
                        emit_log(&tx, format!("Warning: post-setup re-sign failed: {e}"));
                    }
                }
                Ok(code) => {
                    send_done(
                        false,
                        format!("Toolchain bootstrap failed (exit code {code})"),
                        app_bundle,
                        python_exe,
                    );
                    return;
                }
                Err(e) => {
                    send_done(
                        false,
                        format!("Failed to run dopamine.py setup: {e}"),
                        app_bundle,
                        python_exe,
                    );
                    return;
                }
            }
        } else {
            emit_log(
                &tx,
                "Warning: Python 3.11+ not found; skipped portable toolchain bootstrap.",
            );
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
    emit_step(
        &tx,
        6,
        total_steps,
        "Verifying installation (dopamine.py doctor)",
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
            .args(["-u", "dopamine.py", "doctor"]);
        match run_streamed(&mut cmd, |l, _| emit_log(&tx, format!("  {l}"))) {
            Ok(0) => emit_log(&tx, "Doctor check passed."),
            Ok(code) => emit_log(
                &tx,
                format!("Doctor exited with code {code} (check output above)."),
            ),
            Err(e) => emit_log(&tx, format!("Doctor check skipped: {e}")),
        }
    } else {
        emit_log(&tx, "Doctor check skipped: Python 3.11+ not detected.");
    }

    send_done(
        true,
        format!(
            "DopamineBH Studio installed cleanly to {}",
            app_bundle.display()
        ),
        app_bundle,
        python_exe,
    );
}

pub fn launch_installed_studio(app_bundle: &Path) -> Result<(), String> {
    let exe = app_bundle
        .join("Contents")
        .join("MacOS")
        .join(STUDIO_BINARY_ENTRY);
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
pub(crate) static ENV_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsString;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::{mpsc, MutexGuard};
    use std::time::{SystemTime, UNIX_EPOCH};

    static TMP_SEQ: AtomicU64 = AtomicU64::new(0);

    struct EnvGuard {
        _lock: MutexGuard<'static, ()>,
        saved: Vec<(String, Option<OsString>)>,
    }

    impl EnvGuard {
        fn new(keys: &[&str]) -> Self {
            let lock = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
            let saved = keys
                .iter()
                .map(|k| ((*k).to_string(), std::env::var_os(k)))
                .collect();
            Self { _lock: lock, saved }
        }

        fn set(&self, key: &str, val: impl AsRef<std::ffi::OsStr>) {
            std::env::set_var(key, val);
        }

        fn remove(&self, key: &str) {
            std::env::remove_var(key);
        }
    }

    impl Drop for EnvGuard {
        fn drop(&mut self) {
            for (k, v) in self.saved.iter().rev() {
                match v {
                    Some(val) => std::env::set_var(k, val),
                    None => std::env::remove_var(k),
                }
            }
        }
    }

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(tag: &str) -> Self {
            let nanos = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let seq = TMP_SEQ.fetch_add(1, Ordering::Relaxed);
            let dir = std::env::temp_dir().join(format!(
                "dopamine_macos_deps_{tag}_{}_{nanos}_{seq}",
                std::process::id()
            ));
            fs::create_dir_all(&dir).unwrap();
            Self(dir)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn pack_dbh1(entries: &[(&str, &[u8])]) -> Vec<u8> {
        use dopamine_launcher_core::bundle::BUNDLE_MAGIC;
        use flate2::write::GzEncoder;
        use flate2::Compression;
        use std::io::Write;

        let mut enc = GzEncoder::new(Vec::new(), Compression::default());
        enc.write_all(BUNDLE_MAGIC).unwrap();
        enc.write_all(&(entries.len() as u32).to_le_bytes())
            .unwrap();
        for (path, data) in entries {
            enc.write_all(&(path.len() as u32).to_le_bytes()).unwrap();
            enc.write_all(path.as_bytes()).unwrap();
            enc.write_all(&(data.len() as u64).to_le_bytes()).unwrap();
            enc.write_all(data).unwrap();
        }
        enc.finish().unwrap()
    }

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
    fn uninstall_script_targets_app_bundle_and_escapes_single_quotes() {
        let script =
            generate_uninstall_script(Path::new("/Users/test/Applications/DopamineBH Studio.app"));
        assert!(script.starts_with("#!/bin/bash"));
        assert!(script.contains("'/Users/test/Applications/DopamineBH Studio.app'"));
        assert!(script.contains("Library/Application Support/DopamineBH"));
        assert!(script.contains("--purge-data"));
        assert!(!script.contains("steamapps"));

        let quoted = generate_uninstall_script(Path::new(
            "/Users/o'brien/Applications/DopamineBH Studio.app",
        ));
        assert!(quoted.contains("o'\"'\"'brien"));
    }

    #[test]
    fn prereq_status_helpers_and_arch_metadata() {
        let _env = EnvGuard::new(&[]);
        let opts = InstallOptions::default();
        assert_eq!(opts.install_rosetta, is_apple_silicon());
        assert!(opts.common.install_deps);
        assert!(opts.common.bootstrap_toolchain);
        assert!(opts.common.telemetry_opt_in);

        if is_apple_silicon() {
            assert_eq!(arch_label(), "Apple Silicon arm64");
        } else {
            assert_eq!(arch_label(), "Intel x64");
        }
        assert_eq!(
            system_applications_dir(),
            PathBuf::from("/Applications/DopamineBH Studio.app")
        );

        let mut st = PrereqStatus::default();
        assert!(!st.xcode_ok());
        assert!(!st.brew_libs_ok());

        st.xcode_clt_dir = Some(PathBuf::from("/Library/Developer/CommandLineTools"));
        assert!(!st.xcode_ok());
        st.clang_version = Some("Apple clang 16.0".to_string());
        assert!(st.xcode_ok());

        st.brew_exe = Some(PathBuf::from("/opt/homebrew/bin/brew"));
        assert!(st.brew_libs_ok());
        st.missing_brew_libs.push("libuv".to_string());
        assert!(!st.brew_libs_ok());
    }

    #[test]
    fn default_install_dir_respects_home_env() {
        let env = EnvGuard::new(&["HOME"]);

        env.set("HOME", "  /Users/alice  ");
        assert_eq!(
            default_install_dir(),
            PathBuf::from("/Users/alice")
                .join("Applications")
                .join("DopamineBH Studio.app")
        );

        env.set("HOME", "   ");
        assert_eq!(
            default_install_dir(),
            PathBuf::from("DopamineBH Studio.app")
        );

        env.remove("HOME");
        assert_eq!(
            default_install_dir(),
            PathBuf::from("DopamineBH Studio.app")
        );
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
    fn find_steam_brawlhalla_supports_env_app_bundle_and_vdf() {
        let env = EnvGuard::new(&["DOPAMINE_GAME_DIR", "HOME"]);
        let tmp = TempDir::new("steam_mac");
        env.remove("DOPAMINE_GAME_DIR");
        env.set("HOME", tmp.path());
        assert!(find_steam_brawlhalla().is_none());

        // 1. Direct DOPAMINE_GAME_DIR with BrawlhallaAir.swf
        let direct = TempDir::new("steam_direct");
        fs::write(direct.path().join("BrawlhallaAir.swf"), b"FWS").unwrap();
        env.set("DOPAMINE_GAME_DIR", direct.path());
        assert_eq!(find_steam_brawlhalla(), Some(direct.path().to_path_buf()));

        // 2. DOPAMINE_GAME_DIR containing Brawlhalla.app/Contents/Resources
        let app_root = TempDir::new("steam_app_env");
        let app_res = app_root.path().join("Brawlhalla.app/Contents/Resources");
        fs::create_dir_all(&app_res).unwrap();
        fs::write(app_res.join("BrawlhallaAir.swf"), b"FWS").unwrap();
        env.set("DOPAMINE_GAME_DIR", app_root.path());
        assert_eq!(find_steam_brawlhalla(), Some(app_res));

        // 3. HOME Steam library with libraryfolders.vdf pointing to external volume
        env.remove("DOPAMINE_GAME_DIR");
        let ext = TempDir::new("steam_ext");
        let ext_res = ext
            .path()
            .join("steamapps/common/Brawlhalla/Brawlhalla.app/Contents/Resources");
        fs::create_dir_all(&ext_res).unwrap();
        fs::write(ext_res.join("BrawlhallaAir.swf"), b"FWS").unwrap();

        let steamapps = tmp
            .path()
            .join("Library/Application Support/Steam/steamapps");
        fs::create_dir_all(&steamapps).unwrap();
        let ext_str = ext.path().to_string_lossy().replace('\\', "\\\\");
        fs::write(
            steamapps.join("libraryfolders.vdf"),
            format!(
                "\"libraryfolders\"\n{{\n  \"0\"\n  {{\n    \"path\" \"{ext_str}\"\n  }}\n}}\n"
            ),
        )
        .unwrap();
        assert_eq!(find_steam_brawlhalla(), Some(ext_res));

        // 4. Flat BrawlhallaAir.swf directly in HOME Steam common/Brawlhalla
        let tmp2 = TempDir::new("steam_flat");
        let flat_game = tmp2
            .path()
            .join("Library/Application Support/Steam/steamapps/common/Brawlhalla");
        fs::create_dir_all(&flat_game).unwrap();
        fs::write(flat_game.join("BrawlhallaAir.swf"), b"FWS").unwrap();
        env.set("HOME", tmp2.path());
        assert_eq!(find_steam_brawlhalla(), Some(flat_game));
    }

    #[test]
    fn detects_brew_prefix_and_missing_hashlink_libs() {
        let base = TempDir::new("brew_probe");
        let p_arm = base.path().join("opt/homebrew");
        let p_intel = base.path().join("usr/local");
        fs::create_dir_all(p_arm.join("bin")).unwrap();
        fs::create_dir_all(p_arm.join("opt/sdl2")).unwrap();
        fs::create_dir_all(p_arm.join("opt/libpng")).unwrap();
        fs::create_dir_all(p_arm.join("opt/jpeg-turbo")).unwrap();
        fs::write(p_arm.join("bin/brew"), b"#!/bin/sh\n").unwrap();

        let found = detect_brew_prefix_from(&[p_arm.clone(), p_intel.clone()]);
        assert_eq!(found, Some(p_arm.clone()));

        // Fallback to `opt/` directory when no `bin/brew` exists.
        fs::create_dir_all(p_intel.join("opt")).unwrap();
        assert_eq!(
            detect_brew_prefix_from(std::slice::from_ref(&p_intel)),
            Some(p_intel.clone())
        );
        assert_eq!(
            detect_brew_prefix_from(&[base.path().join("nonexistent")]),
            None
        );

        let _ = find_missing_brew_libs(Some(&p_arm));

        // `sdl2` satisfies `sdl2-compat`, leaving only `libuv` and `zlib` missing.
        let missing = find_missing_brew_libs_in(&[p_arm.join("opt")]);
        assert_eq!(missing, vec!["libuv".to_string(), "zlib".to_string()]);

        // Empty opt_dirs reports all 5 required formulae.
        assert_eq!(
            find_missing_brew_libs_in(&[]).len(),
            BREW_REQUIRED_FORMULAE.len()
        );

        fs::create_dir_all(p_arm.join("opt/libuv")).unwrap();
        fs::create_dir_all(p_arm.join("opt/zlib")).unwrap();
        assert!(find_missing_brew_libs_in(&[p_arm.join("opt")]).is_empty());

        // `sdl2-compat` also satisfies directly.
        let p_compat = base.path().join("compat/opt");
        for pkg in BREW_REQUIRED_FORMULAE {
            fs::create_dir_all(p_compat.join(pkg)).unwrap();
        }
        assert!(find_missing_brew_libs_in(&[p_compat]).is_empty());
    }

    #[cfg(unix)]
    #[test]
    fn find_brew_exe_discovers_brew_in_path() {
        let env = EnvGuard::new(&["PATH"]);
        let tmp = TempDir::new("brew_path");
        let fake_brew = tmp.path().join("brew");
        fs::write(&fake_brew, b"#!/bin/sh\n").unwrap();
        env.set("PATH", format!(":{}", tmp.path().display()));
        let found = find_brew_exe();
        assert!(found.is_some());
    }

    #[test]
    fn resolves_app_bundle_path_variants() {
        assert_eq!(
            resolve_app_bundle_path(Path::new("/Applications/DopamineBH Studio.app")),
            PathBuf::from("/Applications/DopamineBH Studio.app")
        );
        assert_eq!(
            resolve_app_bundle_path(Path::new("/Applications/Custom.APP")),
            PathBuf::from("/Applications/Custom.APP")
        );
        assert_eq!(
            resolve_app_bundle_path(Path::new("/Users/me/Applications")),
            PathBuf::from("/Users/me/Applications/DopamineBH Studio.app")
        );
    }

    #[test]
    fn refreshed_path_prepends_homebrew_python_and_deduplicates() {
        let p = build_refreshed_env_path(
            "/usr/bin:/bin:/opt/homebrew/bin/",
            Some(Path::new(
                "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3",
            )),
            Some(Path::new("/opt/homebrew/")),
        );
        let items: Vec<&str> = p.split(':').collect();
        assert_eq!(
            items[0],
            "/Library/Frameworks/Python.framework/Versions/3.14/bin"
        );
        assert_eq!(items[1], "/opt/homebrew/bin");
        assert!(items.contains(&"/usr/local/bin"));
        assert!(items.contains(&"/usr/bin"));
        assert_eq!(
            items.iter().filter(|&&x| x == "/opt/homebrew/bin").count(),
            1
        );

        // Empty existing PATH falls back to standard POSIX system dirs.
        let fallback = build_refreshed_env_path("", Some(Path::new("python3")), None);
        let fb_items: Vec<&str> = fallback.split(':').collect();
        assert!(fb_items.contains(&"/usr/bin"));
        assert!(fb_items.contains(&"/bin"));
        assert!(fb_items.contains(&"/usr/sbin"));
        assert!(fb_items.contains(&"/sbin"));
    }

    #[test]
    fn roundtrip_extracts_into_app_bundle_with_exec_bits() {
        let blob = pack_dbh1(&[
            ("dopamine-studio-macos", b"\xcf\xfa\xed\xfeFAKE"),
            ("dopamine.py", b"#!/usr/bin/env python3\nprint('ok')\n"),
            ("scripts/helper.sh", b"#!/bin/sh\necho hi\n"),
            ("pipeline/platforms/macos.py", b"# macos\n"),
        ]);

        let tmp = TempDir::new("bundle_roundtrip");
        let app_dir = tmp.path().join("DopamineBH Studio.app");
        let mut seen = Vec::new();
        let stats = extract_app_bundle(&blob, &app_dir, |i, n, p| {
            seen.push((i, n, p.to_string()));
        })
        .expect("extract");
        assert_eq!(stats.files, 4);
        assert_eq!(seen.len(), 4);

        let bin = app_dir.join("Contents/MacOS/dopamine-studio-macos");
        let py = app_dir.join("Contents/Resources/dopamine.py");
        let sh = app_dir.join("Contents/Resources/scripts/helper.sh");
        let plat = app_dir.join("Contents/Resources/pipeline/platforms/macos.py");
        assert_eq!(fs::read(&bin).unwrap(), b"\xcf\xfa\xed\xfeFAKE");
        assert_eq!(
            fs::read(&py).unwrap(),
            b"#!/usr/bin/env python3\nprint('ok')\n"
        );
        assert_eq!(fs::read(&sh).unwrap(), b"#!/bin/sh\necho hi\n");
        assert_eq!(fs::read(&plat).unwrap(), b"# macos\n");

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(
                fs::metadata(&bin).unwrap().permissions().mode() & 0o111,
                0o111
            );
            assert_eq!(
                fs::metadata(&py).unwrap().permissions().mode() & 0o111,
                0o111
            );
            assert_eq!(
                fs::metadata(&sh).unwrap().permissions().mode() & 0o111,
                0o111
            );
        }

        // Empty payload fails extraction cleanly.
        assert!(extract_app_bundle(&[], &app_dir, |_, _, _| {}).is_err());
    }

    #[test]
    fn non_host_helpers_and_launch_error_path() {
        let tmp = TempDir::new("launch_missing");
        let err = launch_installed_studio(tmp.path()).unwrap_err();
        assert!(err.contains("Launcher binary not found"));

        let (_tx, _rx) = mpsc::channel::<InstallEvent>();
        #[cfg(not(target_os = "macos"))]
        assert!(ad_hoc_codesign(tmp.path(), &_tx).is_ok());
        #[cfg(not(all(target_os = "macos", target_arch = "aarch64")))]
        assert!(ensure_rosetta(&_tx).is_ok());
    }

    #[test]
    fn run_full_install_handles_empty_and_valid_payloads() {
        let _env = EnvGuard::new(&[]);
        // 1. Empty payload reports extraction failure.
        let bad_dir = TempDir::new("full_empty");
        let (tx, rx) = mpsc::channel();
        let opts = InstallOptions {
            common: CommonInstallOptions {
                install_dir: bad_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: false,
            },
            install_rosetta: false,
        };
        run_full_install(&[], opts, tx);
        let events: Vec<InstallEvent> = rx.into_iter().collect();
        assert!(events.iter().any(|e| matches!(
            e,
            InstallEvent::Done { ok: false, summary, .. } if summary.contains("Extraction failed")
        )));

        // 2. Valid DBH1 bundle writes Info.plist, uninstaller, config, and runs steps.
        let good_dir = TempDir::new("full_good");
        let payload: &'static [u8] = Box::leak(
            pack_dbh1(&[
                ("dopamine-studio-macos", b"\xcf\xfa\xed\xfeFAKE"),
                ("dopamine.py", b"import sys\nprint('ok')\nsys.exit(0)\n"),
            ])
            .into_boxed_slice(),
        );
        let (tx2, rx2) = mpsc::channel();
        let opts2 = InstallOptions {
            common: CommonInstallOptions {
                install_dir: good_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: true,
            },
            install_rosetta: false,
        };
        run_full_install(payload, opts2, tx2);
        let events2: Vec<InstallEvent> = rx2.into_iter().collect();
        let app_bundle = good_dir.path().join("DopamineBH Studio.app");
        assert!(app_bundle.join("Contents/Info.plist").is_file());
        assert!(app_bundle
            .join("Contents/Resources/Uninstall DopamineBH.command")
            .is_file());
        assert!(app_bundle
            .join("Contents/Resources/build/dopamine-config.json")
            .is_file());

        #[cfg(not(target_os = "macos"))]
        {
            assert!(events2
                .iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));

            // 3. Bootstrap toolchain ok + doctor non-zero exit.
            let setup_dir = TempDir::new("full_setup_ok");
            let setup_py = concat!(
                "import sys\n",
                "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n",
                "print('mac ' + cmd)\n",
                "sys.exit(0 if cmd == 'setup' else 1)\n",
            );
            let payload3: &'static [u8] = Box::leak(
                pack_dbh1(&[
                    ("dopamine-studio-macos", b"\xcf\xfa\xed\xfeFAKE"),
                    ("dopamine.py", setup_py.as_bytes()),
                ])
                .into_boxed_slice(),
            );
            let (tx3, rx3) = mpsc::channel();
            let opts3 = InstallOptions {
                common: CommonInstallOptions {
                    install_dir: setup_dir.path().to_path_buf(),
                    install_deps: false,
                    bootstrap_toolchain: true,
                    telemetry_opt_in: false,
                },
                install_rosetta: false,
            };
            run_full_install(payload3, opts3, tx3);
            let events3: Vec<InstallEvent> = rx3.into_iter().collect();
            assert!(events3
                .iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));

            // 4. Bootstrap toolchain fails (exit 2).
            if find_python().is_some() {
                let fail_dir = TempDir::new("full_setup_fail");
                let payload4: &'static [u8] = Box::leak(
                    pack_dbh1(&[
                        ("dopamine-studio-macos", b"\xcf\xfa\xed\xfeFAKE"),
                        ("dopamine.py", b"import sys\nsys.exit(2)\n"),
                    ])
                    .into_boxed_slice(),
                );
                let (tx4, rx4) = mpsc::channel();
                let opts4 = InstallOptions {
                    common: CommonInstallOptions {
                        install_dir: fail_dir.path().to_path_buf(),
                        install_deps: false,
                        bootstrap_toolchain: true,
                        telemetry_opt_in: true,
                    },
                    install_rosetta: false,
                };
                run_full_install(payload4, opts4, tx4);
                assert!(rx4
                    .into_iter()
                    .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));
            }
        }
        #[cfg(target_os = "macos")]
        assert!(events2
            .iter()
            .any(|e| matches!(e, InstallEvent::Done { .. })));
    }
}
