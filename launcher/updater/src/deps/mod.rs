#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "macos")]
mod macos;
#[cfg(target_os = "windows")]
mod windows;

use dopamine_launcher_core::runner;
use dopamine_launcher_core::updater::https_download_file;
use std::path::{Path, PathBuf};
use std::process::Command;

#[derive(Debug, Clone, Default)]
pub struct DepStatus {
    pub python: Option<PathBuf>,
    pub compiler: Option<PathBuf>,
    pub cargo: Option<PathBuf>,
    pub missing_system: Vec<String>,
}

impl DepStatus {
    pub fn all_ready(&self) -> bool {
        self.python.is_some()
            && self.compiler.is_some()
            && self.cargo.is_some()
            && self.missing_system.is_empty()
    }
}

pub fn run_prefixed(
    program: &Path,
    args: &[String],
    cwd: Option<&Path>,
    extra_env: &[(&str, String)],
    prefix: &str,
) -> Result<i32, String> {
    println!("$ {} {}", program.display(), args.join(" "));
    let mut cmd = Command::new(program);
    cmd.args(args);
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    for (k, v) in extra_env {
        cmd.env(k, v);
    }
    runner::run_streamed(&mut cmd, |line, _| {
        if prefix.is_empty() {
            println!("{line}");
        } else {
            println!("{prefix} {line}");
        }
    })
    .map_err(|e| format!("{}: {e}", program.display()))
}

pub fn find_in_path(name: &str) -> Option<PathBuf> {
    if let Some(path_var) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&path_var) {
            let cand = dir.join(name);
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    None
}

pub fn cargo_bin_dir() -> Option<PathBuf> {
    if let Ok(ch) = std::env::var("CARGO_HOME") {
        let trimmed = ch.trim();
        if !trimmed.is_empty() {
            return Some(PathBuf::from(trimmed).join("bin"));
        }
    }
    let home = std::env::var("HOME")
        .ok()
        .or_else(|| std::env::var("USERPROFILE").ok())?;
    let trimmed = home.trim();
    if trimmed.is_empty() {
        None
    } else {
        Some(PathBuf::from(trimmed).join(".cargo").join("bin"))
    }
}

pub fn find_cargo() -> Option<PathBuf> {
    let exe_name = if cfg!(windows) { "cargo.exe" } else { "cargo" };
    if let Some(p) = find_in_path(exe_name) {
        return Some(p);
    }
    if let Some(bin_dir) = cargo_bin_dir() {
        let cand = bin_dir.join(exe_name);
        if cand.is_file() {
            return Some(cand);
        }
    }
    None
}

pub fn ensure_rust_toolchain() -> Result<PathBuf, String> {
    if let Some(cargo) = find_cargo() {
        println!("Rust/Cargo ready: {}", cargo.display());
        return Ok(cargo);
    }

    #[cfg(windows)]
    {
        println!("Rust/Cargo not found; installing Rust via rustup (x86_64-pc-windows-gnullvm, no admin required)...");
        let installer = std::env::temp_dir().join("dopamine-rustup-init.exe");
        https_download_file("https://win.rustup.rs/x86_64", &installer)?;
        let args = vec![
            "-y".to_string(),
            "--profile".to_string(),
            "minimal".to_string(),
            "--default-host".to_string(),
            "x86_64-pc-windows-gnullvm".to_string(),
            "--default-toolchain".to_string(),
            "stable-x86_64-pc-windows-gnullvm".to_string(),
        ];
        let rc = run_prefixed(&installer, &args, None, &[], "  [rustup]")?;
        let _ = std::fs::remove_file(&installer);
        if rc != 0 {
            return Err(format!("rustup-init.exe failed with exit code {rc}"));
        }
    }

    #[cfg(not(windows))]
    {
        println!("Rust/Cargo not found; installing Rust user-locally via rustup...");
        let script = std::env::temp_dir().join("dopamine-rustup-init.sh");
        https_download_file("https://sh.rustup.rs", &script)?;
        let args = vec![
            script.to_string_lossy().to_string(),
            "-y".to_string(),
            "--profile".to_string(),
            "minimal".to_string(),
            "--default-toolchain".to_string(),
            "stable".to_string(),
        ];
        let rc = run_prefixed(Path::new("/bin/sh"), &args, None, &[], "  [rustup]")?;
        let _ = std::fs::remove_file(&script);
        if rc != 0 {
            return Err(format!("rustup installer failed with exit code {rc}"));
        }
    }

    find_cargo().ok_or_else(|| {
        "Rust installation finished, but `cargo` could not be found in PATH or ~/.cargo/bin."
            .to_string()
    })
}

pub fn probe_dependencies() -> DepStatus {
    #[cfg(target_os = "linux")]
    {
        linux::probe()
    }
    #[cfg(target_os = "macos")]
    {
        macos::probe()
    }
    #[cfg(target_os = "windows")]
    {
        windows::probe()
    }
}

pub fn ensure_system_and_rust_deps() -> Result<DepStatus, String> {
    #[cfg(target_os = "linux")]
    {
        linux::ensure_system_deps()?;
    }
    #[cfg(target_os = "macos")]
    {
        macos::ensure_system_deps()?;
    }
    #[cfg(target_os = "windows")]
    {
        windows::ensure_system_deps()?;
    }

    ensure_rust_toolchain()?;
    let status = probe_dependencies();
    if status.python.is_none() {
        return Err("Python 3.11+ is still unavailable after dependency setup.".to_string());
    }
    if status.cargo.is_none() {
        return Err("Rust/cargo is still unavailable after dependency setup.".to_string());
    }
    Ok(status)
}

pub fn sync_portable_toolchain(root: &Path, python: &Path) -> Result<(), String> {
    let cli = root.join("dopamine.py");
    if !cli.is_file() {
        return Err(format!("dopamine.py not found at {}", cli.display()));
    }
    println!("Verifying/updating portable toolchain (.tools/) via dopamine.py setup...");
    let env = build_tool_env(Some(python));
    let rc = run_prefixed(
        python,
        &[
            "-u".to_string(),
            cli.to_string_lossy().to_string(),
            "setup".to_string(),
        ],
        Some(root),
        &env,
        "  [toolchain]",
    )?;
    if rc != 0 {
        return Err(format!("`dopamine.py setup` exited with code {rc}"));
    }
    Ok(())
}

/// Builds a refreshed environment (PATH + Python UTF-8 flags) that includes newly installed
/// Cargo, Python, Homebrew (macOS), and MSYS2 CLANG64 (Windows) directories.
pub fn build_tool_env(python: Option<&Path>) -> Vec<(&'static str, String)> {
    fn push_unique(dirs: &mut Vec<PathBuf>, p: PathBuf, require_dir: bool) {
        if (!require_dir || p.is_dir())
            && !p.as_os_str().is_empty()
            && !dirs.iter().any(|d| d == &p)
        {
            dirs.push(p);
        }
    }

    let mut dirs: Vec<PathBuf> = Vec::new();

    if let Some(cargo_dir) = cargo_bin_dir() {
        push_unique(&mut dirs, cargo_dir, true);
    }
    if let Some(py) = python {
        if let Some(parent) = py.parent() {
            push_unique(&mut dirs, parent.to_path_buf(), true);
        }
    }

    #[cfg(target_os = "macos")]
    {
        push_unique(&mut dirs, PathBuf::from("/opt/homebrew/bin"), true);
        push_unique(&mut dirs, PathBuf::from("/usr/local/bin"), true);
    }

    #[cfg(target_os = "linux")]
    {
        if let Ok(prefix) = std::env::var("HOMEBREW_PREFIX") {
            let trimmed = prefix.trim();
            if !trimmed.is_empty() {
                push_unique(&mut dirs, PathBuf::from(trimmed).join("bin"), true);
                push_unique(&mut dirs, PathBuf::from(trimmed).join("sbin"), true);
            }
        }
        push_unique(
            &mut dirs,
            PathBuf::from("/home/linuxbrew/.linuxbrew/bin"),
            true,
        );
        push_unique(
            &mut dirs,
            PathBuf::from("/home/linuxbrew/.linuxbrew/sbin"),
            true,
        );
        if let Ok(home) = std::env::var("HOME") {
            let trimmed = home.trim();
            if !trimmed.is_empty() {
                push_unique(
                    &mut dirs,
                    PathBuf::from(trimmed).join(".linuxbrew/bin"),
                    true,
                );
            }
        }
    }

    if let Some(existing) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&existing) {
            push_unique(&mut dirs, dir, false);
        }
    }

    // Append MSYS2 CLANG64 at the end on Windows so gnullvm finds clang/lld while MSVC
    // toolchains keep their own linker precedence if already on PATH.
    #[cfg(windows)]
    {
        push_unique(&mut dirs, PathBuf::from(r"C:\msys64\clang64\bin"), true);
    }

    #[cfg(not(windows))]
    {
        push_unique(&mut dirs, PathBuf::from("/usr/local/bin"), true);
        push_unique(&mut dirs, PathBuf::from("/usr/bin"), true);
    }

    let mut env = vec![
        ("PYTHONUTF8", "1".to_string()),
        ("PYTHONIOENCODING", "utf-8:replace".to_string()),
        ("PYTHONDONTWRITEBYTECODE", "1".to_string()),
    ];
    if let Ok(joined) = std::env::join_paths(&dirs) {
        env.push(("PATH", joined.to_string_lossy().to_string()));
    }
    env
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{EnvGuard, TempDir};
    use std::fs;

    fn shell_cmd(cmd_unix: &str, cmd_win: &str) -> (PathBuf, Vec<String>) {
        if cfg!(windows) {
            (
                PathBuf::from("cmd"),
                vec!["/C".to_string(), cmd_win.to_string()],
            )
        } else {
            (
                PathBuf::from("/bin/sh"),
                vec!["-c".to_string(), cmd_unix.to_string()],
            )
        }
    }

    #[test]
    fn dep_status_all_ready_checks_every_field() {
        let empty = DepStatus::default();
        assert!(!empty.all_ready());

        let base = DepStatus {
            python: Some(PathBuf::from("python3")),
            compiler: Some(PathBuf::from("clang")),
            cargo: Some(PathBuf::from("cargo")),
            missing_system: Vec::new(),
        };
        assert!(base.all_ready());

        let mut no_py = base.clone();
        no_py.python = None;
        assert!(!no_py.all_ready());

        let mut no_cc = base.clone();
        no_cc.compiler = None;
        assert!(!no_cc.all_ready());

        let mut no_cargo = base.clone();
        no_cargo.cargo = None;
        assert!(!no_cargo.all_ready());

        let mut missing_sys = base;
        missing_sys.missing_system.push("sdl2".to_string());
        assert!(!missing_sys.all_ready());
    }

    #[test]
    fn run_prefixed_executes_commands_with_cwd_env_and_prefix() {
        let _env = EnvGuard::lock();
        let tmp = TempDir::new("deps_run_prefixed");
        let marker = tmp.path().join("out.txt");

        let (prog, args) = shell_cmd(
            "printf '%s|%s' \"$TEST_UPDATER_VAR\" \"$(pwd)\" > out.txt; echo line1; echo line2 >&2",
            "echo %TEST_UPDATER_VAR%> out.txt & echo line1",
        );
        let rc = run_prefixed(
            &prog,
            &args,
            Some(tmp.path()),
            &[("TEST_UPDATER_VAR", "hello_val".to_string())],
            "  [test]",
        )
        .expect("run_prefixed ok");
        assert_eq!(rc, 0);
        let content = fs::read_to_string(&marker).expect("marker written");
        assert!(content.contains("hello_val"), "content: {content}");

        // Empty prefix branch
        let (prog2, args2) = shell_cmd("echo plain", "echo plain");
        let rc2 = run_prefixed(&prog2, &args2, None, &[], "").expect("empty prefix ok");
        assert_eq!(rc2, 0);

        // Non-zero exit code
        let (prog3, args3) = shell_cmd("exit 7", "exit /B 7");
        let rc3 = run_prefixed(&prog3, &args3, None, &[], "[fail]").expect("non-zero returns Ok");
        assert_eq!(rc3, 7);

        // Missing executable returns Err
        let err = run_prefixed(
            Path::new("/nonexistent/dopamine-updater-missing-bin-xyz"),
            &[],
            None,
            &[],
            "",
        )
        .expect_err("missing binary should error");
        assert!(err.contains("dopamine-updater-missing-bin-xyz"));
    }

    #[test]
    fn find_in_path_locates_files_and_ignores_directories() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("deps_find_in_path");
        let dir1 = tmp.path().join("bin1");
        let dir2 = tmp.path().join("bin2");
        fs::create_dir_all(dir1.join("mytool")).unwrap(); // directory, not file
        fs::create_dir_all(&dir2).unwrap();
        let target = dir2.join("mytool");
        fs::write(&target, b"bin").unwrap();

        let joined = std::env::join_paths([&dir1, &dir2]).unwrap();
        env.set("PATH", joined);
        assert_eq!(find_in_path("mytool"), Some(target));
        assert_eq!(find_in_path("does_not_exist_tool_xyz"), None);

        env.remove("PATH");
        assert_eq!(find_in_path("mytool"), None);
    }

    #[test]
    fn cargo_bin_dir_prefers_cargo_home_then_home_then_userprofile() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("deps_cargo_bin_dir");
        let custom_cargo = tmp.path().join("custom_cargo");
        let fake_home = tmp.path().join("home");
        let fake_profile = tmp.path().join("profile");

        env.set("CARGO_HOME", format!("  {}  ", custom_cargo.display()));
        env.set("HOME", &fake_home);
        env.set("USERPROFILE", &fake_profile);
        assert_eq!(cargo_bin_dir(), Some(custom_cargo.join("bin")));

        // Whitespace-only CARGO_HOME falls back to HOME
        env.set("CARGO_HOME", "   ");
        assert_eq!(cargo_bin_dir(), Some(fake_home.join(".cargo").join("bin")));

        // Empty HOME yields None
        env.set("HOME", "   ");
        assert_eq!(cargo_bin_dir(), None);

        // Unset HOME falls back to USERPROFILE
        env.remove("HOME");
        assert_eq!(
            cargo_bin_dir(),
            Some(fake_profile.join(".cargo").join("bin"))
        );

        // All unset yields None
        env.remove("CARGO_HOME");
        env.remove("USERPROFILE");
        assert_eq!(cargo_bin_dir(), None);
    }

    #[test]
    fn find_cargo_checks_path_then_cargo_bin_dir() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("deps_find_cargo");
        let path_dir = tmp.path().join("path_bin");
        let cargo_home = tmp.path().join("cargo_home");
        let cargo_bin = cargo_home.join("bin");
        fs::create_dir_all(&path_dir).unwrap();
        fs::create_dir_all(&cargo_bin).unwrap();

        let exe_name = if cfg!(windows) { "cargo.exe" } else { "cargo" };

        // Neither exists -> None
        env.set("PATH", &path_dir);
        env.set("CARGO_HOME", &cargo_home);
        env.remove("HOME");
        env.remove("USERPROFILE");
        assert_eq!(find_cargo(), None);

        // Present only in CARGO_HOME/bin -> found there
        let ch_cargo = cargo_bin.join(exe_name);
        fs::write(&ch_cargo, b"fake").unwrap();
        assert_eq!(find_cargo(), Some(ch_cargo.clone()));

        // Also ensure_rust_toolchain succeeds immediately when cargo is found
        assert_eq!(ensure_rust_toolchain().expect("found"), ch_cargo);

        // Present in PATH -> PATH takes precedence
        let path_cargo = path_dir.join(exe_name);
        fs::write(&path_cargo, b"fake").unwrap();
        assert_eq!(find_cargo(), Some(path_cargo.clone()));
        assert_eq!(ensure_rust_toolchain().expect("found in path"), path_cargo);
    }

    #[test]
    fn probe_dependencies_returns_status() {
        let _env = EnvGuard::lock();
        let status = probe_dependencies();
        let expected_ready = status.python.is_some()
            && status.compiler.is_some()
            && status.cargo.is_some()
            && status.missing_system.is_empty();
        assert_eq!(status.all_ready(), expected_ready);
    }

    #[test]
    fn sync_portable_toolchain_handles_missing_success_and_failure() {
        let _env = EnvGuard::lock();
        let tmp = TempDir::new("deps_sync_toolchain");

        // Missing dopamine.py errors immediately
        let err = sync_portable_toolchain(tmp.path(), Path::new("python3"))
            .expect_err("missing dopamine.py should fail");
        assert!(err.contains("dopamine.py not found"), "err: {err}");

        let Some((python, _)) = dopamine_launcher_core::find_python() else {
            return;
        };

        // Success case: verify `-u <root>/dopamine.py setup` and UTF-8 env vars
        let marker = tmp.path().join("setup_ok.txt");
        fs::write(
            tmp.path().join("dopamine.py"),
            "import os, sys, pathlib\n\
             pathlib.Path('setup_ok.txt').write_text(f\"{sys.argv[1]}|{os.environ.get('PYTHONUTF8','')}\")\n",
        )
        .unwrap();
        sync_portable_toolchain(tmp.path(), &python).expect("setup ok");
        assert_eq!(fs::read_to_string(&marker).unwrap(), "setup|1");

        // Non-zero exit code case
        fs::write(tmp.path().join("dopamine.py"), "import sys\nsys.exit(4)\n").unwrap();
        let err =
            sync_portable_toolchain(tmp.path(), &python).expect_err("non-zero setup should fail");
        assert!(err.contains("exited with code 4"), "err: {err}");
    }

    #[test]
    fn build_tool_env_sets_python_flags_and_deduplicates_path() {
        let mut env = EnvGuard::lock();
        let tmp = TempDir::new("deps_build_tool_env");
        let cargo_home = tmp.path().join("cargo");
        let cargo_bin = cargo_home.join("bin");
        let py_dir = tmp.path().join("pybin");
        let existing_dir = tmp.path().join("existing_dir");
        let non_existent_existing = tmp.path().join("not_on_disk_dir");
        fs::create_dir_all(&cargo_bin).unwrap();
        fs::create_dir_all(&py_dir).unwrap();
        fs::create_dir_all(&existing_dir).unwrap();

        #[cfg(target_os = "linux")]
        let brew_prefix = {
            let bp = tmp.path().join("brew_prefix");
            fs::create_dir_all(bp.join("bin")).unwrap();
            fs::create_dir_all(bp.join("sbin")).unwrap();
            env.set("HOMEBREW_PREFIX", &bp);
            let home_dir = tmp.path().join("home");
            fs::create_dir_all(home_dir.join(".linuxbrew/bin")).unwrap();
            env.set("HOME", &home_dir);
            bp
        };

        env.set("CARGO_HOME", &cargo_home);
        // Include cargo_bin twice in PATH to verify deduplication
        let initial_path = std::env::join_paths([
            &cargo_bin,
            &existing_dir,
            &non_existent_existing,
            &existing_dir,
        ])
        .unwrap();
        env.set("PATH", initial_path);

        let fake_py = py_dir.join("python3");
        let vars = build_tool_env(Some(&fake_py));

        let get = |k: &str| {
            vars.iter()
                .find(|(key, _)| *key == k)
                .map(|(_, v)| v.as_str())
        };
        assert_eq!(get("PYTHONUTF8"), Some("1"));
        assert_eq!(get("PYTHONIOENCODING"), Some("utf-8:replace"));
        assert_eq!(get("PYTHONDONTWRITEBYTECODE"), Some("1"));

        let path_val = get("PATH").expect("PATH present");
        let parts: Vec<PathBuf> = std::env::split_paths(path_val).collect();
        assert_eq!(parts.first(), Some(&cargo_bin));
        assert!(parts.contains(&py_dir));
        assert!(parts.contains(&existing_dir));
        assert!(parts.contains(&non_existent_existing));
        assert_eq!(parts.iter().filter(|p| *p == &cargo_bin).count(), 1);
        assert_eq!(parts.iter().filter(|p| *p == &existing_dir).count(), 1);

        #[cfg(target_os = "linux")]
        {
            assert!(parts.contains(&brew_prefix.join("bin")));
            assert!(parts.contains(&brew_prefix.join("sbin")));
            assert!(parts.contains(&tmp.path().join("home").join(".linuxbrew/bin")));
        }

        // Also test python = None and non-existent CARGO_HOME/bin
        env.set("CARGO_HOME", tmp.path().join("missing_cargo_home"));
        #[cfg(target_os = "linux")]
        env.set("HOMEBREW_PREFIX", "   ");
        let vars_none = build_tool_env(None);
        let path_none = vars_none
            .iter()
            .find(|(k, _)| *k == "PATH")
            .map(|(_, v)| v.as_str())
            .expect("PATH present");
        let parts_none: Vec<PathBuf> = std::env::split_paths(path_none).collect();
        assert!(!parts_none.contains(&tmp.path().join("missing_cargo_home").join("bin")));
    }
}
