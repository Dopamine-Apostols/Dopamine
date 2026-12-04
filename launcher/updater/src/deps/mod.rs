#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "macos")]
mod macos;
#[cfg(target_os = "windows")]
mod windows;

use dopamine_launcher_core::updater::https_download_file;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;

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

#[cfg(windows)]
pub fn hide_window(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
pub fn hide_window(_cmd: &mut Command) {}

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

pub fn run_streamed(
    program: &Path,
    args: &[String],
    cwd: Option<&Path>,
    extra_env: &[(&str, String)],
    prefix: &str,
) -> Result<i32, String> {
    println!("$ {} {}", program.display(), args.join(" "));
    let mut cmd = Command::new(program);
    hide_window(&mut cmd);
    cmd.args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    for (k, v) in extra_env {
        cmd.env(k, v);
    }

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("failed to launch {}: {e}", program.display()))?;
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let err_prefix = prefix.to_string();

    let err_thread = stderr.map(|se| {
        thread::spawn(move || {
            read_lossy_lines(se, |line| {
                if err_prefix.is_empty() {
                    println!("{line}");
                } else {
                    println!("{err_prefix} {line}");
                }
            });
        })
    });

    if let Some(so) = stdout {
        read_lossy_lines(so, |line| {
            if prefix.is_empty() {
                println!("{line}");
            } else {
                println!("{prefix} {line}");
            }
        });
    }

    if let Some(t) = err_thread {
        let _ = t.join();
    }

    let status = child
        .wait()
        .map_err(|e| format!("wait failed for {}: {e}", program.display()))?;
    Ok(status.code().unwrap_or(-1))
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
        let rc = run_streamed(&installer, &args, None, &[], "  [rustup]")?;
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
        let rc = run_streamed(Path::new("/bin/sh"), &args, None, &[], "  [rustup]")?;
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
    let rc = run_streamed(
        python,
        &["-u".to_string(), cli.to_string_lossy().to_string(), "setup".to_string()],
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
        push_unique(&mut dirs, PathBuf::from("/home/linuxbrew/.linuxbrew/bin"), true);
        push_unique(&mut dirs, PathBuf::from("/home/linuxbrew/.linuxbrew/sbin"), true);
        if let Ok(home) = std::env::var("HOME") {
            let trimmed = home.trim();
            if !trimmed.is_empty() {
                push_unique(&mut dirs, PathBuf::from(trimmed).join(".linuxbrew/bin"), true);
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
