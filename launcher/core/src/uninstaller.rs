use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub const FLATPAK_APP_ID: &str = "io.github.dopamine_apostols.DopamineBH";
pub const FLATPAK_UNINSTALL_CMD: &str = "flatpak uninstall io.github.dopamine_apostols.DopamineBH";
pub const FLATPAK_UNINSTALL_PURGE_CMD: &str =
    "flatpak uninstall --delete-data io.github.dopamine_apostols.DopamineBH";

pub const LINUX_UNINSTALL_SCRIPT: &str = "uninstall-dopaminebh.sh";
pub const MACOS_UNINSTALL_SCRIPT: &str = "Uninstall DopamineBH.command";
pub const WINDOWS_UNINSTALL_PS1: &str = "Uninstall-DopamineBH.ps1";
pub const WINDOWS_UNINSTALL_CMD: &str = "Uninstall-DopamineBH.cmd";

/// Resolved uninstall behavior for the running Studio installation.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum UninstallPlan {
    /// Sandboxed Flatpak installs cannot self-uninstall; show CLI commands instead.
    Flatpak {
        uninstall_cmd: &'static str,
        purge_data_cmd: &'static str,
    },
    /// Installer-generated uninstaller script ready to spawn detached.
    Script {
        os_id: String,
        script_path: PathBuf,
        /// Folder or `.app` bundle displayed in the confirmation dialog.
        target_display: String,
        /// Optional separate user data directory (macOS: `~/Library/Application Support/DopamineBH`).
        separate_data_dir: Option<PathBuf>,
    },
    /// No installer-generated uninstaller script exists (e.g., git checkout or portable build).
    Unavailable {
        expected_path: PathBuf,
        is_git_checkout: bool,
    },
}

/// Command specification constructed from an [`UninstallPlan::Script`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UninstallCommandSpec {
    pub program: String,
    pub args: Vec<String>,
}

/// Returns the macOS user data directory created by `installer-macos`, if `HOME` is set and it exists.
pub fn discover_macos_data_dir() -> Option<PathBuf> {
    let home = std::env::var("HOME").ok()?;
    let trimmed = home.trim();
    if trimmed.is_empty() {
        return None;
    }
    let dir = PathBuf::from(trimmed)
        .join("Library")
        .join("Application Support")
        .join("DopamineBH");
    dir.is_dir().then_some(dir)
}

fn macos_app_bundle_for_root(root: &Path) -> Option<PathBuf> {
    // Installed layout: `<Bundle>.app/Contents/Resources`
    let contents = root.parent()?;
    if contents.file_name()?.to_str()? != "Contents" || root.file_name()?.to_str()? != "Resources" {
        return None;
    }
    let bundle = contents.parent()?;
    let is_app = bundle
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.eq_ignore_ascii_case("app"))
        .unwrap_or(false);
    is_app.then(|| bundle.to_path_buf())
}

/// Resolves the uninstall strategy for the given OS, workspace root, Flatpak state,
/// and optional separate macOS user data directory.
pub fn resolve_uninstall_plan_with_data_dir(
    os_id: &str,
    root: &Path,
    in_flatpak: bool,
    macos_data_dir: Option<&Path>,
) -> UninstallPlan {
    if in_flatpak {
        return UninstallPlan::Flatpak {
            uninstall_cmd: FLATPAK_UNINSTALL_CMD,
            purge_data_cmd: FLATPAK_UNINSTALL_PURGE_CMD,
        };
    }

    let is_git_checkout = root.join(".git").exists();
    match os_id {
        "macos" => {
            let script_path = root.join(MACOS_UNINSTALL_SCRIPT);
            if script_path.is_file() {
                let target_display = macos_app_bundle_for_root(root)
                    .unwrap_or_else(|| root.to_path_buf())
                    .display()
                    .to_string();
                let separate_data_dir =
                    macos_data_dir.filter(|p| p.is_dir()).map(Path::to_path_buf);
                UninstallPlan::Script {
                    os_id: os_id.to_string(),
                    script_path,
                    target_display,
                    separate_data_dir,
                }
            } else {
                UninstallPlan::Unavailable {
                    expected_path: script_path,
                    is_git_checkout,
                }
            }
        }
        "windows" => {
            let ps1 = root.join(WINDOWS_UNINSTALL_PS1);
            let cmd = root.join(WINDOWS_UNINSTALL_CMD);
            let script_path = if ps1.is_file() {
                Some(ps1.clone())
            } else if cmd.is_file() {
                Some(cmd)
            } else {
                None
            };
            if let Some(script_path) = script_path {
                UninstallPlan::Script {
                    os_id: os_id.to_string(),
                    script_path,
                    target_display: root.display().to_string(),
                    separate_data_dir: None,
                }
            } else {
                UninstallPlan::Unavailable {
                    expected_path: ps1,
                    is_git_checkout,
                }
            }
        }
        _ => {
            let script_path = root.join(LINUX_UNINSTALL_SCRIPT);
            if script_path.is_file() {
                UninstallPlan::Script {
                    os_id: os_id.to_string(),
                    script_path,
                    target_display: root.display().to_string(),
                    separate_data_dir: None,
                }
            } else {
                UninstallPlan::Unavailable {
                    expected_path: script_path,
                    is_git_checkout,
                }
            }
        }
    }
}

/// Resolves the uninstall strategy using the host's macOS data directory when running on macOS.
pub fn resolve_uninstall_plan(os_id: &str, root: &Path, in_flatpak: bool) -> UninstallPlan {
    let macos_data = if os_id == "macos" {
        discover_macos_data_dir()
    } else {
        None
    };
    resolve_uninstall_plan_with_data_dir(os_id, root, in_flatpak, macos_data.as_deref())
}

fn absolutize_script_path(path: &Path) -> PathBuf {
    if path.is_absolute() {
        path.to_path_buf()
    } else if let Ok(cwd) = std::env::current_dir() {
        cwd.join(path)
    } else {
        path.to_path_buf()
    }
}

/// Builds the detached command line for launching an installer-generated uninstaller script.
/// Unix scripts pause briefly (`sleep 1`) before `exec`ing so Studio can exit cleanly first.
pub fn build_uninstall_command(
    plan: &UninstallPlan,
    purge_data: bool,
) -> Result<UninstallCommandSpec, String> {
    let UninstallPlan::Script {
        os_id,
        script_path,
        separate_data_dir,
        ..
    } = plan
    else {
        return Err("No executable uninstaller script is available for this installation.".into());
    };

    let abs_script = absolutize_script_path(script_path);
    let script_str = abs_script.to_string_lossy().to_string();

    match os_id.as_str() {
        "windows" => {
            let is_ps1 = abs_script
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("ps1"))
                .unwrap_or(false);
            if is_ps1 {
                Ok(UninstallCommandSpec {
                    program: "powershell.exe".to_string(),
                    args: vec![
                        "-NoProfile".to_string(),
                        "-ExecutionPolicy".to_string(),
                        "Bypass".to_string(),
                        "-File".to_string(),
                        script_str,
                    ],
                })
            } else {
                Ok(UninstallCommandSpec {
                    program: "cmd.exe".to_string(),
                    args: vec!["/C".to_string(), script_str],
                })
            }
        }
        "macos" => {
            let mut args = vec![
                "-c".to_string(),
                "sleep 1; exec /bin/bash \"$@\"".to_string(),
                "dopamine-uninstall".to_string(),
                script_str,
            ];
            if purge_data && separate_data_dir.is_some() {
                args.push("--purge-data".to_string());
            }
            Ok(UninstallCommandSpec {
                program: "/bin/bash".to_string(),
                args,
            })
        }
        _ => Ok(UninstallCommandSpec {
            program: "bash".to_string(),
            args: vec![
                "-c".to_string(),
                "sleep 1; exec bash \"$@\"".to_string(),
                "dopamine-uninstall".to_string(),
                script_str,
            ],
        }),
    }
}

/// Spawns the uninstaller detached from Studio's working directory, stdio, and process group
/// so the running executable can exit cleanly before its directory is removed.
pub fn spawn_uninstaller(plan: &UninstallPlan, purge_data: bool) -> Result<(), String> {
    let spec = build_uninstall_command(plan, purge_data)?;
    let mut cmd = Command::new(&spec.program);
    cmd.args(&spec.args)
        .current_dir(std::env::temp_dir())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // Avoid DETACHED_PROCESS because Windows ignores CREATE_NO_WINDOW when both are set.
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        cmd.creation_flags(CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP);
    }

    cmd.spawn()
        .map(|_| ())
        .map_err(|e| format!("Failed to launch uninstaller ({}): {e}", spec.program))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!(
            "dopamine_uninstall_{label}_{}_{nanos}",
            std::process::id()
        ));
        fs::create_dir_all(&dir).expect("create temp dir");
        dir
    }

    #[test]
    fn flatpak_returns_cli_commands_regardless_of_os_or_scripts() {
        let dir = make_temp_dir("flatpak");
        fs::write(dir.join(LINUX_UNINSTALL_SCRIPT), "#!/bin/sh\n").expect("write script");

        let plan = resolve_uninstall_plan_with_data_dir("linux", &dir, true, None);
        assert_eq!(
            plan,
            UninstallPlan::Flatpak {
                uninstall_cmd: FLATPAK_UNINSTALL_CMD,
                purge_data_cmd: FLATPAK_UNINSTALL_PURGE_CMD,
            }
        );
        assert!(build_uninstall_command(&plan, false).is_err());

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn linux_resolves_script_and_reports_unavailable_for_git_checkout() {
        let dir = make_temp_dir("linux");
        fs::create_dir_all(dir.join(".git")).expect("create .git");
        let missing = resolve_uninstall_plan_with_data_dir("linux", &dir, false, None);
        assert_eq!(
            missing,
            UninstallPlan::Unavailable {
                expected_path: dir.join(LINUX_UNINSTALL_SCRIPT),
                is_git_checkout: true,
            }
        );

        let script = dir.join(LINUX_UNINSTALL_SCRIPT);
        fs::write(&script, "#!/usr/bin/env bash\n").expect("write script");
        let found = resolve_uninstall_plan_with_data_dir("linux", &dir, false, None);
        assert_eq!(
            found,
            UninstallPlan::Script {
                os_id: "linux".to_string(),
                script_path: script.clone(),
                target_display: dir.display().to_string(),
                separate_data_dir: None,
            }
        );

        let spec = build_uninstall_command(&found, true).expect("build linux cmd");
        assert_eq!(spec.program, "bash");
        assert_eq!(
            spec.args.last().unwrap(),
            &script.to_string_lossy().to_string()
        );
        assert!(!spec.args.iter().any(|a| a == "--purge-data"));

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn macos_resolves_app_bundle_and_optional_purge_data_flag() {
        let dir = make_temp_dir("macos");
        let bundle = dir.join("DopamineBH Studio.app");
        let resources = bundle.join("Contents").join("Resources");
        let data_dir = dir.join("AppSupport");
        fs::create_dir_all(&resources).expect("create resources");
        fs::create_dir_all(&data_dir).expect("create data dir");
        let script = resources.join(MACOS_UNINSTALL_SCRIPT);
        fs::write(&script, "#!/bin/bash\n").expect("write script");

        let plan =
            resolve_uninstall_plan_with_data_dir("macos", &resources, false, Some(&data_dir));
        assert_eq!(
            plan,
            UninstallPlan::Script {
                os_id: "macos".to_string(),
                script_path: script.clone(),
                target_display: bundle.display().to_string(),
                separate_data_dir: Some(data_dir.clone()),
            }
        );

        let keep_spec = build_uninstall_command(&plan, false).expect("build keep cmd");
        assert_eq!(keep_spec.program, "/bin/bash");
        assert!(!keep_spec.args.iter().any(|a| a == "--purge-data"));

        let purge_spec = build_uninstall_command(&plan, true).expect("build purge cmd");
        assert_eq!(purge_spec.program, "/bin/bash");
        assert_eq!(purge_spec.args.last().unwrap(), "--purge-data");
        assert_eq!(
            purge_spec.args[purge_spec.args.len() - 2],
            script.to_string_lossy().to_string()
        );

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn windows_prefers_ps1_and_falls_back_to_cmd() {
        let dir = make_temp_dir("windows");
        let ps1 = dir.join(WINDOWS_UNINSTALL_PS1);
        let cmd = dir.join(WINDOWS_UNINSTALL_CMD);
        fs::write(&cmd, "@echo off\r\n").expect("write cmd");

        let cmd_plan = resolve_uninstall_plan_with_data_dir("windows", &dir, false, None);
        assert_eq!(
            cmd_plan,
            UninstallPlan::Script {
                os_id: "windows".to_string(),
                script_path: cmd.clone(),
                target_display: dir.display().to_string(),
                separate_data_dir: None,
            }
        );
        let cmd_spec = build_uninstall_command(&cmd_plan, false).expect("build cmd spec");
        assert_eq!(cmd_spec.program, "cmd.exe");
        assert_eq!(cmd_spec.args, vec!["/C", &cmd.to_string_lossy()]);

        fs::write(&ps1, "# ps1\n").expect("write ps1");
        let ps1_plan = resolve_uninstall_plan_with_data_dir("windows", &dir, false, None);
        assert_eq!(
            ps1_plan,
            UninstallPlan::Script {
                os_id: "windows".to_string(),
                script_path: ps1.clone(),
                target_display: dir.display().to_string(),
                separate_data_dir: None,
            }
        );
        let ps1_spec = build_uninstall_command(&ps1_plan, false).expect("build ps1 spec");
        assert_eq!(ps1_spec.program, "powershell.exe");
        assert_eq!(
            ps1_spec.args,
            vec![
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                &ps1.to_string_lossy(),
            ]
        );

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn macos_omits_nonexistent_data_dir_and_does_not_pass_purge_flag() {
        let dir = make_temp_dir("macos_nodata");
        let script = dir.join(MACOS_UNINSTALL_SCRIPT);
        fs::write(&script, "#!/bin/bash\n").expect("write script");
        let missing_data = dir.join("does-not-exist");

        let plan = resolve_uninstall_plan_with_data_dir("macos", &dir, false, Some(&missing_data));
        assert_eq!(
            plan,
            UninstallPlan::Script {
                os_id: "macos".to_string(),
                script_path: script,
                target_display: dir.display().to_string(),
                separate_data_dir: None,
            }
        );
        let spec = build_uninstall_command(&plan, true).expect("build spec");
        assert!(!spec.args.iter().any(|a| a == "--purge-data"));

        let _ = fs::remove_dir_all(&dir);
    }
}
