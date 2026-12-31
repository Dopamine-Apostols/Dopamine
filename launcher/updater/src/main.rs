mod build;
mod deps;
mod source;

use dopamine_launcher_core::config::find_workspace_root;
use dopamine_launcher_core::updater::{fetch_latest_release, update_repo, CRATE_VERSION};
use std::io::{self, Write};
use std::path::PathBuf;

#[derive(Debug, Clone)]
struct CliOpts {
    root: Option<PathBuf>,
    launcher_bin: Option<PathBuf>,
    tag: Option<String>,
    repo: String,
    skip_deps: bool,
    skip_pull: bool,
    skip_build: bool,
    rebuild_client: bool,
    game_dir: Option<PathBuf>,
    allow_dirty: bool,
    restart: bool,
    check_deps: bool,
    help: bool,
}

impl Default for CliOpts {
    fn default() -> Self {
        Self {
            root: None,
            launcher_bin: None,
            tag: None,
            repo: update_repo(),
            skip_deps: false,
            skip_pull: false,
            skip_build: false,
            rebuild_client: false,
            game_dir: None,
            allow_dirty: false,
            restart: false,
            check_deps: false,
            help: false,
        }
    }
}

fn parse_cli(args: &[String]) -> Result<CliOpts, String> {
    let mut opts = CliOpts::default();
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "-h" | "--help" => opts.help = true,
            "--skip-deps" => opts.skip_deps = true,
            "--skip-pull" => opts.skip_pull = true,
            "--skip-build" => opts.skip_build = true,
            "--rebuild-client" => opts.rebuild_client = true,
            "--allow-dirty" => opts.allow_dirty = true,
            "--restart" => opts.restart = true,
            "--check-deps" => opts.check_deps = true,
            "--root" => {
                i += 1;
                if i >= args.len() {
                    return Err("--root requires a directory path".to_string());
                }
                opts.root = Some(PathBuf::from(&args[i]));
            }
            "--launcher-bin" => {
                i += 1;
                if i >= args.len() {
                    return Err("--launcher-bin requires an executable path".to_string());
                }
                opts.launcher_bin = Some(PathBuf::from(&args[i]));
            }
            "--tag" => {
                i += 1;
                if i >= args.len() {
                    return Err("--tag requires a release tag (e.g. v1.0.0)".to_string());
                }
                dopamine_launcher_core::updater::validate_release_tag(&args[i])?;
                opts.tag = Some(args[i].clone());
            }
            "--repo" => {
                i += 1;
                if i >= args.len() {
                    return Err("--repo requires an owner/repo string".to_string());
                }
                dopamine_launcher_core::updater::validate_repo_slug(&args[i])?;
                opts.repo = args[i].clone();
            }
            "--game" => {
                i += 1;
                if i >= args.len() {
                    return Err("--game requires a Brawlhalla directory path".to_string());
                }
                opts.game_dir = Some(PathBuf::from(&args[i]));
            }
            other => return Err(format!("Unknown argument: {other}")),
        }
        i += 1;
    }
    Ok(opts)
}

fn print_help() {
    // Single write + ignore EPIPE so piping `--help | grep -q ...` under `set -o pipefail` never panics.
    let _ = write!(
        io::stdout(),
        "DopamineBH Studio Updater v{CRATE_VERSION}\n\
Usage: DopamineBH-Updater [OPTIONS]\n\
  --root <path>         DopamineBH workspace/install directory (auto-detected if omitted)\n\
  --launcher-bin <path> Active DopamineBH Studio binary to replace after rebuilding\n\
  --tag <tag>           Target GitHub release tag (defaults to latest release)\n\
  --repo <owner/repo>   GitHub repository (default: Dopamine-Apostols/Dopamine)\n\
  --skip-deps           Skip checking/installing system, Rust, and .tools/ dependencies\n\
  --skip-pull           Skip pulling git/release source modifications\n\
  --skip-build          Skip rebuilding DopamineBH Studio launcher\n\
  --rebuild-client      Also rebuild native Brawlhalla client (`dopamine.py build`)\n\
  --game <path>         Steam Brawlhalla path (used with --rebuild-client)\n\
  --allow-dirty         Allow updating when git tree has uncommitted local changes (skips git pull)\n\
  --restart             Relaunch DopamineBH Studio after a successful update\n\
  --check-deps          Inspect required dependencies and print JSON summary\n\
  -h, --help            Show this help message\n"
    );
}

fn emit_step(cur: u32, total: u32, label: &str) {
    println!("step {cur}/{total}: {label}");
    let _ = io::stdout().flush();
}

fn run_update(opts: CliOpts) -> Result<(), String> {
    if opts.check_deps {
        let status = deps::probe_dependencies();
        let report = serde_json::json!({
            "version": CRATE_VERSION,
            "os": std::env::consts::OS,
            "arch": std::env::consts::ARCH,
            "ready": status.all_ready(),
            "python": status.python.as_ref().map(|p| p.to_string_lossy().to_string()),
            "compiler": status.compiler.as_ref().map(|p| p.to_string_lossy().to_string()),
            "cargo": status.cargo.as_ref().map(|p| p.to_string_lossy().to_string()),
            "missingSystem": status.missing_system,
        });
        println!(
            "{}",
            serde_json::to_string_pretty(&report).unwrap_or_else(|_| report.to_string())
        );
        return Ok(());
    }

    if dopamine_launcher_core::config::is_flatpak() {
        return Err(
            "Cannot self-update inside a Flatpak sandbox (/app is read-only). Install the latest DopamineBH-linux-x86_64.flatpak bundle from GitHub Releases or run `flatpak update`.".to_string(),
        );
    }

    let explicit_root = opts.root.is_some();
    let root = opts.root.unwrap_or_else(find_workspace_root);
    if !root.join("dopamine.py").is_file() {
        if explicit_root {
            return Err(format!(
                "Workspace root {} does not contain dopamine.py. Pass --root <path>.",
                root.display()
            ));
        }
        let cwd_str = std::env::current_dir()
            .map(|p| p.display().to_string())
            .unwrap_or_else(|_| ".".to_string());
        return Err(format!(
            "Could not locate an installed DopamineBH directory (checked current directory '{cwd_str}', executable directory, and default install paths). Run from your DopamineBH directory or pass --root <path>."
        ));
    }

    let total_steps = if opts.rebuild_client { 5 } else { 4 };

    // Step 1: Check / update system build deps + Rust/cargo
    let dep_status = if opts.skip_deps {
        emit_step(1, total_steps, "Skipping dependency checks (--skip-deps)");
        deps::probe_dependencies()
    } else {
        emit_step(
            1,
            total_steps,
            "Checking and updating system & Rust dependencies",
        );
        deps::ensure_system_and_rust_deps()?
    };

    // Step 2: Pull latest modifications (git pull or GitHub release source tarball)
    let resolved_tag = if opts.skip_pull {
        emit_step(2, total_steps, "Skipping source pull (--skip-pull)");
        opts.tag.clone().unwrap_or_default()
    } else {
        let tag = match opts.tag.clone() {
            Some(t) if !t.trim().is_empty() => t,
            _ => {
                println!("Resolving latest release from {}...", opts.repo);
                fetch_latest_release(&opts.repo)?.tag_name
            }
        };
        emit_step(2, total_steps, &format!("Pulling modifications ({tag})"));
        let stamp = source::pull_modifications(&root, &opts.repo, &tag, opts.allow_dirty)?;
        println!(
            "Source synchronized to {} via {} {}",
            stamp.tag,
            stamp.source,
            if stamp.commit.is_empty() {
                String::new()
            } else {
                format!("({})", stamp.commit)
            }
        );
        tag
    };

    // Step 3: Sync portable .tools/ toolchain using the newly updated dopamine.py
    if opts.skip_deps {
        emit_step(
            3,
            total_steps,
            "Skipping portable toolchain sync (--skip-deps)",
        );
    } else {
        emit_step(3, total_steps, "Updating portable toolchain (.tools/)");
        let py = dep_status
            .python
            .as_deref()
            .ok_or_else(|| "Python 3.11+ not found for `dopamine.py setup`.".to_string())?;
        deps::sync_portable_toolchain(&root, py)?;
    }

    // Step 4: Rebuild and install DopamineBH Studio launcher
    let installed_launcher = if opts.skip_build {
        emit_step(4, total_steps, "Skipping launcher rebuild (--skip-build)");
        build::resolve_target_launcher_bin(&root, opts.launcher_bin.as_deref())
    } else {
        emit_step(4, total_steps, "Rebuilding DopamineBH Studio launcher");
        build::rebuild_and_install_launcher(
            &root,
            opts.launcher_bin.as_deref(),
            &resolved_tag,
            dep_status.python.as_deref(),
        )?
    };

    // Step 5 (optional): Rebuild native Brawlhalla game client
    if opts.rebuild_client {
        emit_step(5, total_steps, "Rebuilding native Brawlhalla client");
        let py = dep_status
            .python
            .as_deref()
            .ok_or_else(|| "Python 3.11+ not found for `dopamine.py build`.".to_string())?;
        build::rebuild_native_client(&root, py, opts.game_dir.as_deref())?;
    }

    println!(
        "Update complete! Launcher ready at {}",
        installed_launcher.display()
    );
    if opts.restart && installed_launcher.is_file() {
        println!("Relaunching DopamineBH Studio...");
        build::launch_studio(&root, &installed_launcher)?;
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let opts = match parse_cli(&args) {
        Ok(o) => o,
        Err(e) => {
            eprintln!("error: {e}");
            print_help();
            std::process::exit(2);
        }
    };

    if opts.help {
        print_help();
        return;
    }

    if let Err(e) = run_update(opts) {
        eprintln!("UPDATE FAILED: {e}");
        std::process::exit(1);
    }
}

#[cfg(test)]
pub(crate) mod test_support {
    use std::ffi::{OsStr, OsString};
    use std::fs;
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::{Mutex, MutexGuard};

    static ENV_LOCK: Mutex<()> = Mutex::new(());
    static TMP_SEQ: AtomicU64 = AtomicU64::new(0);

    pub(crate) struct EnvGuard {
        _lock: MutexGuard<'static, ()>,
        saved: Vec<(String, Option<OsString>)>,
    }

    impl EnvGuard {
        pub(crate) fn lock() -> Self {
            let lock = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
            Self {
                _lock: lock,
                saved: Vec::new(),
            }
        }

        fn save_once(&mut self, key: &str) {
            if !self.saved.iter().any(|(k, _)| k == key) {
                self.saved.push((key.to_string(), std::env::var_os(key)));
            }
        }

        pub(crate) fn set(&mut self, key: &str, val: impl AsRef<OsStr>) {
            self.save_once(key);
            std::env::set_var(key, val);
        }

        pub(crate) fn remove(&mut self, key: &str) {
            self.save_once(key);
            std::env::remove_var(key);
        }
    }

    impl Drop for EnvGuard {
        fn drop(&mut self) {
            for (k, v) in self.saved.drain(..).rev() {
                match v {
                    Some(val) => std::env::set_var(&k, val),
                    None => std::env::remove_var(&k),
                }
            }
        }
    }

    pub(crate) struct TempDir {
        path: PathBuf,
    }

    impl TempDir {
        pub(crate) fn new(prefix: &str) -> Self {
            let id = TMP_SEQ.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir().join(format!(
                "dopamine_updater_test_{prefix}_{}_{id}",
                std::process::id()
            ));
            let _ = fs::remove_dir_all(&path);
            fs::create_dir_all(&path).expect("create temp test dir");
            Self { path }
        }

        pub(crate) fn path(&self) -> &Path {
            &self.path
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.path);
        }
    }

    #[cfg(not(windows))]
    pub(crate) fn write_executable_script(path: &Path, body: &str) {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).expect("create script parent dir");
        }
        fs::write(path, body).expect("write script");
        dopamine_launcher_core::updater::set_executable_0755(path).expect("chmod 0755");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{EnvGuard, TempDir};
    use std::fs;
    use std::process::Command;

    fn strs(items: &[&str]) -> Vec<String> {
        items.iter().map(|s| (*s).to_string()).collect()
    }

    #[test]
    fn parses_cli_flags_and_rejects_unknown() {
        let _env = EnvGuard::lock();
        let args = strs(&[
            "DopamineBH-Updater",
            "--root",
            "/tmp/dbh",
            "--launcher-bin",
            "/tmp/dbh/dopamine-studio-linux",
            "--tag",
            "v0.3.0",
            "--repo",
            "Dopamine-Apostols/Dopamine",
            "--skip-deps",
            "--rebuild-client",
            "--game",
            "/tmp/brawlhalla",
            "--allow-dirty",
            "--restart",
        ]);
        let o = parse_cli(&args).expect("parse ok");
        assert_eq!(o.root, Some(PathBuf::from("/tmp/dbh")));
        assert_eq!(
            o.launcher_bin,
            Some(PathBuf::from("/tmp/dbh/dopamine-studio-linux"))
        );
        assert_eq!(o.tag.as_deref(), Some("v0.3.0"));
        assert_eq!(o.repo, "Dopamine-Apostols/Dopamine");
        assert!(o.skip_deps);
        assert!(!o.skip_pull);
        assert!(!o.skip_build);
        assert!(o.rebuild_client);
        assert_eq!(o.game_dir, Some(PathBuf::from("/tmp/brawlhalla")));
        assert!(o.allow_dirty);
        assert!(o.restart);
        assert!(!o.check_deps);
        assert!(!o.help);

        assert!(parse_cli(&strs(&["bin", "--bogus"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--root"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--launcher-bin"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--tag"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--repo"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--game"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--tag", "../evil"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--tag", "v1.0.0/bad"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--tag", ""])).is_err());
        assert!(parse_cli(&strs(&["bin", "--repo", "not-a-slug"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--repo", "a/b/c"])).is_err());
        assert!(parse_cli(&strs(&["bin", "--repo", "../b"])).is_err());
    }

    #[test]
    fn parses_remaining_boolean_flags_and_defaults() {
        let mut env = EnvGuard::lock();
        env.remove("DOPAMINE_UPDATE_REPO");

        let default_opts = parse_cli(&strs(&["DopamineBH-Updater"])).expect("defaults");
        assert!(default_opts.root.is_none());
        assert!(default_opts.launcher_bin.is_none());
        assert!(default_opts.tag.is_none());
        assert_eq!(
            default_opts.repo,
            dopamine_launcher_core::updater::DEFAULT_GITHUB_REPO
        );
        assert!(!default_opts.skip_deps);
        assert!(!default_opts.skip_pull);
        assert!(!default_opts.skip_build);
        assert!(!default_opts.rebuild_client);
        assert!(default_opts.game_dir.is_none());
        assert!(!default_opts.allow_dirty);
        assert!(!default_opts.restart);
        assert!(!default_opts.check_deps);
        assert!(!default_opts.help);

        let h_short = parse_cli(&strs(&["bin", "-h"])).expect("-h");
        assert!(h_short.help);

        let combo = parse_cli(&strs(&[
            "bin",
            "--help",
            "--skip-pull",
            "--skip-build",
            "--check-deps",
        ]))
        .expect("combo flags");
        assert!(combo.help);
        assert!(combo.skip_pull);
        assert!(combo.skip_build);
        assert!(combo.check_deps);

        env.set("DOPAMINE_UPDATE_REPO", "custom-owner/custom-repo");
        let custom_default = CliOpts::default();
        assert_eq!(custom_default.repo, "custom-owner/custom-repo");
    }

    #[test]
    fn print_help_and_emit_step_succeed() {
        print_help();
        emit_step(1, 4, "Test step");
    }

    #[test]
    fn run_update_check_deps_returns_ok() {
        let _env = EnvGuard::lock();
        let opts = CliOpts {
            check_deps: true,
            ..CliOpts::default()
        };
        run_update(opts).expect("check_deps should succeed");
    }

    #[test]
    fn run_update_rejects_flatpak_sandbox() {
        let mut env = EnvGuard::lock();
        env.set("FLATPAK_ID", "io.github.dopamine.Test");
        let err = run_update(CliOpts::default()).expect_err("flatpak should fail");
        assert!(err.contains("Flatpak"), "unexpected err: {err}");
    }

    #[test]
    fn run_update_rejects_explicit_root_missing_dopamine_py() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        let tmp = TempDir::new("main_missing_py");
        let opts = CliOpts {
            root: Some(tmp.path().to_path_buf()),
            ..CliOpts::default()
        };
        let err = run_update(opts).expect_err("missing dopamine.py should fail");
        assert!(err.contains("does not contain dopamine.py"), "err: {err}");
    }

    #[test]
    fn run_update_skips_all_stages_cleanly() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        let tmp = TempDir::new("main_skip_all");
        fs::write(tmp.path().join("dopamine.py"), "# stub\n").unwrap();

        let opts = CliOpts {
            root: Some(tmp.path().to_path_buf()),
            launcher_bin: Some(tmp.path().join("nonexistent-launcher")),
            tag: Some("v1.0.0".to_string()),
            skip_deps: true,
            skip_pull: true,
            skip_build: true,
            restart: true, // launcher_bin does not exist, so should not attempt spawn
            ..CliOpts::default()
        };
        run_update(opts).expect("skip-all update should succeed");
    }

    #[test]
    fn run_update_errors_when_build_enabled_without_launcher_workspace() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        let tmp = TempDir::new("main_no_launcher");
        fs::write(tmp.path().join("dopamine.py"), "# stub\n").unwrap();

        let opts = CliOpts {
            root: Some(tmp.path().to_path_buf()),
            skip_deps: true,
            skip_pull: true,
            skip_build: false,
            ..CliOpts::default()
        };
        let err = run_update(opts).expect_err("missing launcher workspace should fail");
        assert!(err.contains("Launcher workspace not found"), "err: {err}");
    }

    #[test]
    fn run_update_pulls_dirty_git_repo_when_allow_dirty() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        let git_ok = Command::new("git")
            .arg("--version")
            .status()
            .map(|s| s.success())
            .unwrap_or(false);
        if !git_ok {
            return;
        }

        let tmp = TempDir::new("main_git_dirty");
        let root = tmp.path();
        fs::write(root.join("dopamine.py"), "# initial\n").unwrap();
        let run = |args: &[&str]| {
            let st = Command::new("git")
                .args(args)
                .current_dir(root)
                .status()
                .expect("git");
            assert!(st.success(), "git {args:?} failed");
        };
        run(&["init"]);
        run(&["add", "dopamine.py"]);
        run(&[
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "init",
        ]);
        fs::write(root.join("dopamine.py"), "# modified locally\n").unwrap();

        let opts = CliOpts {
            root: Some(root.to_path_buf()),
            tag: Some("v2.0.0".to_string()),
            skip_deps: true,
            skip_pull: false,
            skip_build: true,
            allow_dirty: true,
            ..CliOpts::default()
        };
        run_update(opts).expect("allow-dirty pull should succeed");

        let stamp = dopamine_launcher_core::updater::read_version_stamp(root)
            .expect("version stamp written");
        assert_eq!(stamp.tag, "v2.0.0");
        assert_eq!(stamp.source, "git-dirty");
        assert!(!stamp.commit.is_empty());
    }

    #[test]
    fn run_update_rebuild_client_runs_dopamine_build_when_python_present() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        if dopamine_launcher_core::find_python().is_none() {
            return;
        }

        let tmp = TempDir::new("main_rebuild_client");
        let root = tmp.path();
        let marker = root.join("args.txt");
        let game = root.join("game_dir");
        fs::create_dir_all(&game).unwrap();
        fs::write(
            root.join("dopamine.py"),
            "import sys, pathlib\npathlib.Path('args.txt').write_text('|'.join(sys.argv[1:]))\n",
        )
        .unwrap();

        let opts = CliOpts {
            root: Some(root.to_path_buf()),
            skip_deps: true,
            skip_pull: true,
            skip_build: true,
            rebuild_client: true,
            game_dir: Some(game.clone()),
            ..CliOpts::default()
        };
        run_update(opts).expect("rebuild_client should succeed");
        let recorded = fs::read_to_string(&marker).expect("args marker");
        assert!(recorded.starts_with("build|--game|"), "got: {recorded}");
        assert!(recorded.contains("game_dir"), "got: {recorded}");
    }

    #[cfg(not(windows))]
    #[test]
    fn run_update_restart_launches_existing_binary() {
        let mut env = EnvGuard::lock();
        env.remove("FLATPAK_ID");
        let tmp = TempDir::new("main_restart");
        let root = tmp.path();
        fs::write(root.join("dopamine.py"), "# stub\n").unwrap();
        let fake_bin = root.join("fake-studio");
        crate::test_support::write_executable_script(&fake_bin, "#!/bin/sh\nexit 0\n");

        let opts = CliOpts {
            root: Some(root.to_path_buf()),
            launcher_bin: Some(fake_bin),
            skip_deps: true,
            skip_pull: true,
            skip_build: true,
            restart: true,
            ..CliOpts::default()
        };
        run_update(opts).expect("restart launch should succeed");
    }
}
