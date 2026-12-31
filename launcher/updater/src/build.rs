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
    use crate::test_support::{EnvGuard, TempDir};

    #[test]
    fn studio_crate_and_binary_matches_target_os() {
        let (crate_name, bin_name) = studio_crate_and_binary();
        if cfg!(target_os = "windows") {
            assert_eq!(crate_name, "dopamine-studio-windows");
            assert_eq!(bin_name, "dopamine-studio-windows.exe");
        } else if cfg!(target_os = "macos") {
            assert_eq!(crate_name, "dopamine-studio-macos");
            assert_eq!(bin_name, "dopamine-studio-macos");
        } else {
            assert_eq!(crate_name, "dopamine-studio-linux");
            assert_eq!(bin_name, "dopamine-studio-linux");
        }
    }

    #[test]
    fn plist_version_updater_rewrites_both_keys() {
        let sample = "<dict>\n    <key>CFBundleIdentifier</key>\n    <string>com.dopamine.studio</string>\n    <key>CFBundleShortVersionString</key>\n    <string>0.2.0</string>\n    <key>CFBundleVersion</key>\n    <string>0.2.0</string>\n</dict>\n";
        let out = update_plist_version(sample, "0.3.0");
        assert!(out.contains("    <string>com.dopamine.studio</string>"));
        assert!(out.contains("    <string>0.3.0</string>"));
        assert!(!out.contains("0.2.0"));

        // Empty input and trailing key on final line do not panic
        assert_eq!(update_plist_version("", "1.0.0"), "\n");
        let trailing = "<key>CFBundleVersion</key>";
        assert_eq!(
            update_plist_version(trailing, "1.0.0"),
            "<key>CFBundleVersion</key>\n"
        );
    }

    #[test]
    fn resolves_explicit_macos_app_root_bin_and_default_targets() {
        let (_, bin) = studio_crate_and_binary();
        let tmp = TempDir::new("build_target");

        // Explicit target always wins
        let explicit = tmp.path().join("custom/my-studio");
        assert_eq!(
            resolve_target_launcher_bin(tmp.path(), Some(&explicit)),
            explicit
        );

        // macOS .app/Contents/Resources with sibling MacOS dir
        let app_res = tmp.path().join("DopamineBH Studio.app/Contents/Resources");
        let app_mac = tmp.path().join("DopamineBH Studio.app/Contents/MacOS");
        fs::create_dir_all(&app_res).unwrap();
        fs::create_dir_all(&app_mac).unwrap();
        assert_eq!(
            resolve_target_launcher_bin(&app_res, None),
            app_mac.join(bin)
        );

        // Resources without sibling MacOS falls back to standard target
        let lone_res = tmp.path().join("other/Resources");
        fs::create_dir_all(&lone_res).unwrap();
        assert_eq!(
            resolve_target_launcher_bin(&lone_res, None),
            lone_res
                .join("launcher")
                .join("target")
                .join("release")
                .join(bin)
        );

        // Pre-existing binary at root/<bin> takes precedence over launcher/target/release/<bin>
        let root_with_bin = tmp.path().join("installed");
        fs::create_dir_all(&root_with_bin).unwrap();
        let root_bin = root_with_bin.join(bin);
        fs::write(&root_bin, b"existing").unwrap();
        assert_eq!(resolve_target_launcher_bin(&root_with_bin, None), root_bin);

        // Default dev checkout fallback
        let dev_root = tmp.path().join("dev");
        fs::create_dir_all(&dev_root).unwrap();
        assert_eq!(
            resolve_target_launcher_bin(&dev_root, None),
            dev_root
                .join("launcher")
                .join("target")
                .join("release")
                .join(bin)
        );
    }

    #[test]
    fn paths_match_handles_canonical_and_missing_paths() {
        let tmp = TempDir::new("build_paths_match");
        let a = tmp.path().join("file_a");
        let b = tmp.path().join("file_b");
        fs::write(&a, b"a").unwrap();
        fs::write(&b, b"b").unwrap();

        let non_canon = tmp.path().join(".").join("file_a");
        assert!(paths_match(&a, &non_canon));
        assert!(!paths_match(&a, &b));

        let missing1 = tmp.path().join("missing_x");
        let missing2 = tmp.path().join("missing_y");
        assert!(paths_match(&missing1, &missing1));
        assert!(!paths_match(&missing1, &missing2));
    }

    #[test]
    fn install_binary_atomically_creates_parents_replaces_and_rolls_back_on_error() {
        let tmp = TempDir::new("build_atomic_install");
        let built = tmp.path().join("built_bin");
        fs::write(&built, b"v1-binary").unwrap();

        // Install into nested non-existent parent dir
        let dest = tmp.path().join("nested/dir/studio-bin");
        install_binary_atomically(&built, &dest).expect("first install ok");
        assert_eq!(fs::read(&dest).unwrap(), b"v1-binary");

        // Overwrite existing binary cleanly
        fs::write(&built, b"v2-binary").unwrap();
        install_binary_atomically(&built, &dest).expect("overwrite install ok");
        assert_eq!(fs::read(&dest).unwrap(), b"v2-binary");

        #[cfg(not(windows))]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = fs::metadata(&dest).unwrap().permissions().mode() & 0o777;
            assert_eq!(mode, 0o755);
            let mut tmp_name = dest.as_os_str().to_os_string();
            tmp_name.push(".new");
            assert!(!PathBuf::from(tmp_name).exists());
        }

        // Missing source fails and preserves existing dest intact
        let missing_src = tmp.path().join("does_not_exist");
        let err =
            install_binary_atomically(&missing_src, &dest).expect_err("missing source should fail");
        assert!(err.contains("copy "), "err: {err}");
        assert_eq!(fs::read(&dest).unwrap(), b"v2-binary");
    }

    #[test]
    fn rebuild_and_install_launcher_validates_workspace_and_cargo() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("build_validate");

        // Missing launcher/Cargo.toml
        let err = rebuild_and_install_launcher(tmp.path(), None, "v1.0.0", None)
            .expect_err("missing workspace");
        assert!(err.contains("Launcher workspace not found"), "err: {err}");

        // Workspace exists, but cargo cannot be found anywhere
        fs::create_dir_all(tmp.path().join("launcher")).unwrap();
        fs::write(tmp.path().join("launcher/Cargo.toml"), "[workspace]\n").unwrap();
        env.set("PATH", tmp.path());
        env.remove("CARGO_HOME");
        env.remove("HOME");
        env.remove("USERPROFILE");

        let err = rebuild_and_install_launcher(tmp.path(), None, "v1.0.0", None)
            .expect_err("missing cargo");
        assert!(err.contains("cargo not found"), "err: {err}");
    }

    #[cfg(not(windows))]
    #[test]
    fn rebuild_and_install_launcher_handles_fake_cargo_outcomes() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("build_fake_cargo");
        let root = tmp.path().join("repo");
        let fake_bin_dir = tmp.path().join("fake_cargo_bin");
        fs::create_dir_all(root.join("launcher")).unwrap();
        fs::write(root.join("launcher/Cargo.toml"), "[workspace]\n").unwrap();

        let (crate_name, bin_name) = studio_crate_and_binary();
        let fake_cargo = fake_bin_dir.join("cargo");
        env.set("PATH", &fake_bin_dir);
        env.remove("CARGO_HOME");

        // 1. Cargo exits non-zero
        crate::test_support::write_executable_script(
            &fake_cargo,
            "#!/bin/sh\necho \"$*\" > cargo_args.txt\nexit 101\n",
        );
        let err = rebuild_and_install_launcher(&root, None, "v1.0.0", None)
            .expect_err("non-zero cargo should fail");
        assert!(err.contains("failed (exit 101)"), "err: {err}");
        let args_seen = fs::read_to_string(root.join("launcher/cargo_args.txt")).unwrap();
        assert_eq!(args_seen.trim(), format!("build --release -p {crate_name}"));

        // 2. Cargo exits 0 without producing binary
        crate::test_support::write_executable_script(&fake_cargo, "#!/bin/sh\nexit 0\n");
        let err = rebuild_and_install_launcher(&root, None, "v1.0.0", None)
            .expect_err("missing output binary should fail");
        assert!(err.contains("expected binary was not found"), "err: {err}");

        // 3. Cargo exits 0 and produces binary -> installs to explicit target
        fs::create_dir_all(root.join("launcher/target/release")).unwrap();
        let script = format!("#!/bin/sh\nprintf 'compiled-bin' > target/release/{bin_name}\n");
        crate::test_support::write_executable_script(&fake_cargo, &script);
        let explicit_dest = tmp.path().join("installed/custom-studio");
        let installed = rebuild_and_install_launcher(&root, Some(&explicit_dest), "v1.2.3", None)
            .expect("rebuild and install ok");
        assert_eq!(installed, explicit_dest);
        assert_eq!(fs::read(&explicit_dest).unwrap(), b"compiled-bin");

        // 4. In-place dev checkout where cargo_out == target_bin
        let inplace =
            rebuild_and_install_launcher(&root, None, "v1.2.3", None).expect("in-place rebuild ok");
        assert_eq!(inplace, root.join("launcher/target/release").join(bin_name));
    }

    #[test]
    fn rebuild_native_client_passes_args_and_handles_failures() {
        let _env = EnvGuard::lock();
        let tmp = TempDir::new("build_native_client");

        // Non-existent python binary fails immediately
        let err = rebuild_native_client(
            tmp.path(),
            Path::new("/nonexistent/dopamine-python-xyz"),
            None,
        )
        .expect_err("missing python");
        assert!(err.contains("dopamine-python-xyz"), "err: {err}");

        let Some((python, _)) = dopamine_launcher_core::find_python() else {
            return;
        };

        let marker = tmp.path().join("client_args.txt");
        fs::write(
            tmp.path().join("dopamine.py"),
            "import sys, pathlib\npathlib.Path('client_args.txt').write_text('|'.join(sys.argv[1:]))\n",
        )
        .unwrap();

        // Without game_dir
        rebuild_native_client(tmp.path(), &python, None).expect("build ok");
        assert_eq!(fs::read_to_string(&marker).unwrap(), "build");

        // Empty game_dir is omitted
        rebuild_native_client(tmp.path(), &python, Some(Path::new(""))).expect("build empty game");
        assert_eq!(fs::read_to_string(&marker).unwrap(), "build");

        // With non-empty game_dir
        let game = tmp.path().join("brawlhalla_dir");
        rebuild_native_client(tmp.path(), &python, Some(&game)).expect("build with game");
        assert_eq!(
            fs::read_to_string(&marker).unwrap(),
            format!("build|--game|{}", game.display())
        );

        // Non-zero exit returns Err
        fs::write(tmp.path().join("dopamine.py"), "import sys\nsys.exit(3)\n").unwrap();
        let err = rebuild_native_client(tmp.path(), &python, None).expect_err("exit 3 fails");
        assert!(err.contains("exit code 3"), "err: {err}");
    }

    #[test]
    fn launch_studio_errors_on_missing_binary_and_spawns_valid_binary() {
        let _env = EnvGuard::lock();
        let tmp = TempDir::new("build_launch");
        let missing = tmp.path().join("no_such_studio_bin");
        let err = launch_studio(tmp.path(), &missing).expect_err("missing binary fails");
        assert!(err.contains("failed to launch"), "err: {err}");

        #[cfg(not(windows))]
        {
            let script = tmp.path().join("fake_studio");
            crate::test_support::write_executable_script(&script, "#!/bin/sh\nexit 0\n");
            launch_studio(tmp.path(), &script).expect("spawn ok");
        }
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn maybe_update_macos_bundle_ignores_non_bundle_paths() {
        let tmp = TempDir::new("build_macos_bundle");
        // Not inside a MacOS/ directory -> Ok(()) no-op
        assert!(maybe_update_macos_bundle(&tmp.path().join("studio"), "v1.0.0").is_ok());
        // Inside MacOS/ but grandparent is not .app -> Ok(()) no-op
        let non_app = tmp.path().join("Folder/Contents/MacOS/studio");
        assert!(maybe_update_macos_bundle(&non_app, "v1.0.0").is_ok());
    }
}
