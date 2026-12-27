use crate::deps::{build_tool_env, find_cargo, run_prefixed};
use dopamine_launcher_core::updater::old_binary_path;
#[cfg(not(windows))]
use dopamine_launcher_core::updater::set_executable_0755;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub fn studio_crate_and_binary() -> (&'static str, &'static str) {
    if cfg!(target_os = "windows") {
        ("dopamine-studio-windows", "dopamine-studio-windows.exe")
    } else if cfg!(target_os = "macos") {
        ("dopamine-studio-macos", "dopamine-studio-macos")
    } else {
        ("dopamine-studio-linux", "dopamine-studio-linux")
    }
}

pub fn resolve_target_launcher_bin(root: &Path, explicit: Option<&Path>) -> PathBuf {
    if let Some(p) = explicit {
        return p.to_path_buf();
    }
    let (_, bin_name) = studio_crate_and_binary();

    // macOS .app layout: root is <App>.app/Contents/Resources
    if root.file_name().and_then(|n| n.to_str()) == Some("Resources") {
        if let Some(contents) = root.parent() {
            let macos_bin = contents.join("MacOS").join(bin_name);
            if macos_bin.parent().map(|d| d.is_dir()).unwrap_or(false) {
                return macos_bin;
            }
        }
    }

    let root_bin = root.join(bin_name);
    if root_bin.is_file() {
        return root_bin;
    }

    root.join("launcher")
        .join("target")
        .join("release")
        .join(bin_name)
}

fn paths_match(a: &Path, b: &Path) -> bool {
    match (fs::canonicalize(a), fs::canonicalize(b)) {
        (Ok(ca), Ok(cb)) => ca == cb,
        _ => a == b,
    }
}

pub fn rebuild_and_install_launcher(
    root: &Path,
    explicit_target: Option<&Path>,
    target_tag: &str,
    python: Option<&Path>,
) -> Result<PathBuf, String> {
    let launcher_dir = root.join("launcher");
    if !launcher_dir.join("Cargo.toml").is_file() {
        return Err(format!(
            "Launcher workspace not found at {}. Pull source updates first.",
            launcher_dir.display()
        ));
    }

    let cargo = find_cargo()
        .ok_or_else(|| "cargo not found. Run without --skip-deps to install Rust.".to_string())?;
    let (crate_name, bin_name) = studio_crate_and_binary();
    let cargo_out = launcher_dir.join("target").join("release").join(bin_name);
    let target_bin = resolve_target_launcher_bin(root, explicit_target);

    // On Windows, a running executable cannot be overwritten in-place, but it CAN be renamed.
    // If cargo's release output IS the running binary (dev checkout), park it as .old before linking
    // and restore it if cargo fails.
    let pre_parked =
        if cfg!(windows) && target_bin.is_file() && paths_match(&target_bin, &cargo_out) {
            let backup = old_binary_path(&target_bin);
            let _ = fs::remove_file(&backup);
            fs::rename(&target_bin, &backup).map_err(|e| {
                format!(
                    "Failed to park running launcher {} before rebuild: {e}",
                    target_bin.display()
                )
            })?;
            Some(backup)
        } else {
            None
        };

    println!("Building {crate_name} (release)...");
    let env = build_tool_env(python);
    let build_res = run_prefixed(
        &cargo,
        &[
            "build".into(),
            "--release".into(),
            "-p".into(),
            crate_name.into(),
        ],
        Some(&launcher_dir),
        &env,
        "  [cargo]",
    );

    let rc = match build_res {
        Ok(code) => code,
        Err(e) => {
            if let Some(ref backup) = pre_parked {
                let _ = fs::rename(backup, &target_bin);
            }
            return Err(e);
        }
    };
    if rc != 0 {
        if let Some(ref backup) = pre_parked {
            let _ = fs::rename(backup, &target_bin);
        }
        return Err(format!(
            "`cargo build --release -p {crate_name}` failed (exit {rc})"
        ));
    }

    if !cargo_out.is_file() {
        if let Some(ref backup) = pre_parked {
            let _ = fs::rename(backup, &target_bin);
        }
        return Err(format!(
            "Cargo succeeded but expected binary was not found at {}",
            cargo_out.display()
        ));
    }

    if !paths_match(&cargo_out, &target_bin) {
        install_binary_atomically(&cargo_out, &target_bin)?;
    }

    #[cfg(target_os = "macos")]
    {
        maybe_update_macos_bundle(&target_bin, target_tag)?;
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = target_tag;
    }

    println!("Updated launcher installed at {}", target_bin.display());
    Ok(target_bin)
}

fn install_binary_atomically(built: &Path, dest: &Path) -> Result<(), String> {
    if let Some(parent) = dest.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("create {}: {e}", parent.display()))?;
    }

    #[cfg(windows)]
    {
        let backup = old_binary_path(dest);
        let _ = fs::remove_file(&backup);
        let parked = if dest.is_file() {
            fs::rename(dest, &backup)
                .map_err(|e| format!("rename running {} -> .old failed: {e}", dest.display()))?;
            true
        } else {
            false
        };
        if let Err(e) = fs::copy(built, dest) {
            if parked {
                let _ = fs::rename(&backup, dest);
            }
            return Err(format!(
                "copy {} -> {} failed: {e}",
                built.display(),
                dest.display()
            ));
        }
        Ok(())
    }

    #[cfg(not(windows))]
    {
        let mut tmp_name = dest.as_os_str().to_os_string();
        tmp_name.push(".new");
        let tmp = PathBuf::from(tmp_name);
        fs::copy(built, &tmp)
            .map_err(|e| format!("copy {} -> {} failed: {e}", built.display(), tmp.display()))?;
        set_executable_0755(&tmp)
            .map_err(|e| format!("chmod 0755 {} failed: {e}", tmp.display()))?;
        fs::rename(&tmp, dest)
            .map_err(|e| format!("atomic replace {} failed: {e}", dest.display()))?;
        Ok(())
    }
}

#[cfg(target_os = "macos")]
fn maybe_update_macos_bundle(launcher_bin: &Path, target_tag: &str) -> Result<(), String> {
    let Some(macos_dir) = launcher_bin.parent() else {
        return Ok(());
    };
    if macos_dir.file_name().and_then(|n| n.to_str()) != Some("MacOS") {
        return Ok(());
    }
    let Some(contents_dir) = macos_dir.parent() else {
        return Ok(());
    };
    let Some(app_bundle) = contents_dir.parent() else {
        return Ok(());
    };
    if app_bundle.extension().and_then(|e| e.to_str()) != Some("app") {
        return Ok(());
    }

    // Update Info.plist version strings when a clean release tag was applied.
    let clean_ver = target_tag.trim().trim_start_matches(['v', 'V']);
    let plist_path = contents_dir.join("Info.plist");
    if !clean_ver.is_empty() && plist_path.is_file() {
        if let Ok(raw) = fs::read_to_string(&plist_path) {
            let updated = update_plist_version(&raw, clean_ver);
            let _ = fs::write(&plist_path, updated);
        }
    }

    println!("Ad-hoc signing {}...", app_bundle.display());
    let rc = run_prefixed(
        Path::new("codesign"),
        &[
            "--force".into(),
            "--deep".into(),
            "--sign".into(),
            "-".into(),
            app_bundle.to_string_lossy().to_string(),
        ],
        None,
        &[],
        "  [codesign]",
    )?;
    if rc != 0 {
        return Err(format!("codesign failed with exit code {rc}"));
    }
    Ok(())
}

#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
fn update_plist_version(xml: &str, version: &str) -> String {
    let mut lines: Vec<String> = xml.lines().map(|l| l.to_string()).collect();
    for i in 0..lines.len().saturating_sub(1) {
        let cur = lines[i].trim();
        if cur == "<key>CFBundleShortVersionString</key>" || cur == "<key>CFBundleVersion</key>" {
            let indent: String = lines[i + 1]
                .chars()
                .take_while(|c| c.is_whitespace())
                .collect();
            lines[i + 1] = format!("{indent}<string>{version}</string>");
        }
    }
    format!("{}\n", lines.join("\n"))
}

pub fn rebuild_native_client(
    root: &Path,
    python: &Path,
    game_dir: Option<&Path>,
) -> Result<(), String> {
    let mut args = vec![
        "-u".to_string(),
        root.join("dopamine.py").to_string_lossy().to_string(),
        "build".to_string(),
    ];
    if let Some(g) = game_dir {
        if !g.as_os_str().is_empty() {
            args.push("--game".to_string());
            args.push(g.to_string_lossy().to_string());
        }
    }
    let env = build_tool_env(Some(python));
    let rc = run_prefixed(python, &args, Some(root), &env, "  [client]")?;
    if rc != 0 {
        return Err(format!("`dopamine.py build` failed with exit code {rc}"));
    }
    Ok(())
}

pub fn launch_studio(root: &Path, launcher_bin: &Path) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    {
        if let Some(app_bundle) = launcher_bin
            .parent()
            .and_then(|p| p.parent())
            .and_then(|p| p.parent())
        {
            if app_bundle.extension().and_then(|e| e.to_str()) == Some("app") {
                Command::new("open")
                    .arg("-n")
                    .arg(app_bundle)
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                    .map_err(|e| format!("failed to launch {}: {e}", app_bundle.display()))?;
                return Ok(());
            }
        }
    }

    Command::new(launcher_bin)
        .current_dir(root)
        .env("DOPAMINE_ROOT", root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| format!("failed to launch {}: {e}", launcher_bin.display()))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plist_version_updater_rewrites_both_keys() {
        let sample = "<dict>\n    <key>CFBundleShortVersionString</key>\n    <string>0.2.0</string>\n    <key>CFBundleVersion</key>\n    <string>0.2.0</string>\n</dict>\n";
        let out = update_plist_version(sample, "0.3.0");
        assert!(out.contains("    <string>0.3.0</string>"));
        assert!(!out.contains("0.2.0"));
    }

    #[test]
    fn resolves_macos_app_and_standard_targets() {
        let (_, bin) = studio_crate_and_binary();
        let tmp = std::env::temp_dir().join(format!("dopamine_up_target_{}", std::process::id()));
        let _ = fs::remove_dir_all(&tmp);
        let app_res = tmp.join("DopamineBH Studio.app/Contents/Resources");
        let app_mac = tmp.join("DopamineBH Studio.app/Contents/MacOS");
        fs::create_dir_all(&app_res).unwrap();
        fs::create_dir_all(&app_mac).unwrap();
        assert_eq!(
            resolve_target_launcher_bin(&app_res, None),
            app_mac.join(bin)
        );
        let _ = fs::remove_dir_all(&tmp);
    }
}
