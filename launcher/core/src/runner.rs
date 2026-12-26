use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::thread;

#[cfg(windows)]
pub fn hide_console_window(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
pub fn hide_console_window(_cmd: &mut Command) {}

/// Verifies `exe` is a real Python >= 3.11 interpreter and returns its `major.minor.micro` version.
pub fn probe_python(exe: &Path) -> Option<String> {
    if !exe.is_file() {
        return None;
    }
    if exe
        .to_string_lossy()
        .to_ascii_lowercase()
        .contains("windowsapps")
    {
        return None;
    }
    let mut cmd = Command::new(exe);
    hide_console_window(&mut cmd);
    let out = cmd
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

#[cfg(windows)]
fn python_candidates() -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(path_var) = std::env::var("PATH") {
        for dir in path_var.split(';') {
            if !dir.is_empty() && !dir.to_ascii_lowercase().contains("windowsapps") {
                candidates.push(PathBuf::from(dir).join("python.exe"));
            }
        }
    }
    let mut roots = Vec::new();
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        roots.push(PathBuf::from(local).join("Programs").join("Python"));
    }
    if let Ok(pf) = std::env::var("ProgramFiles") {
        roots.push(PathBuf::from(pf));
    }
    roots.push(PathBuf::from(r"C:\"));
    let mut found_dirs: Vec<PathBuf> = Vec::new();
    for root in roots {
        if let Ok(rd) = std::fs::read_dir(&root) {
            for entry in rd.flatten() {
                let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
                if name.starts_with("python3") {
                    found_dirs.push(entry.path().join("python.exe"));
                }
            }
        }
    }
    found_dirs.sort();
    found_dirs.reverse();
    candidates.extend(found_dirs);
    candidates
}

#[cfg(target_os = "macos")]
fn python_candidates() -> Vec<PathBuf> {
    let mut candidates = vec![
        PathBuf::from("/opt/homebrew/bin/python3"),
        PathBuf::from("/usr/local/bin/python3"),
    ];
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
    if let Ok(rd) = std::fs::read_dir("/Library/Frameworks/Python.framework/Versions") {
        let mut fw: Vec<PathBuf> = rd
            .flatten()
            .map(|e| e.path().join("bin").join("python3"))
            .collect();
        fw.sort();
        fw.reverse();
        candidates.extend(fw);
    }
    if let Ok(path_var) = std::env::var("PATH") {
        for dir in path_var.split(':') {
            if !dir.is_empty() {
                candidates.push(PathBuf::from(dir).join("python3"));
            }
        }
    }
    candidates
}

#[cfg(all(not(windows), not(target_os = "macos")))]
fn python_candidates() -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(path_var) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&path_var) {
            candidates.push(dir.join("python3"));
        }
    }
    candidates.push(PathBuf::from("/usr/bin/python3"));
    candidates.push(PathBuf::from("/usr/local/bin/python3"));
    if let Ok(prefix) = std::env::var("HOMEBREW_PREFIX") {
        let t = prefix.trim();
        if !t.is_empty() {
            candidates.push(PathBuf::from(t).join("bin").join("python3"));
        }
    }
    candidates.push(PathBuf::from("/home/linuxbrew/.linuxbrew/bin/python3"));
    if let Ok(home) = std::env::var("HOME") {
        let t = home.trim();
        if !t.is_empty() {
            candidates.push(PathBuf::from(t).join(".linuxbrew/bin/python3"));
        }
    }
    candidates.push(PathBuf::from("/opt/homebrew/bin/python3"));
    candidates
}

/// Discovers the highest-priority installed Python 3.11+ interpreter and its version string.
pub fn find_python() -> Option<(PathBuf, String)> {
    let mut candidates = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let trimmed = explicit.trim();
        if !trimmed.is_empty() {
            candidates.push(PathBuf::from(trimmed));
        }
    }
    candidates.extend(python_candidates());

    let mut seen = Vec::new();
    for cand in candidates {
        if seen.contains(&cand) {
            continue;
        }
        seen.push(cand.clone());
        if let Some(ver) = probe_python(&cand) {
            return Some((cand, ver));
        }
    }
    None
}

static CACHED_PYTHON: Mutex<Option<(PathBuf, String)>> = Mutex::new(None);

/// Resolves a Python executable path for launching `dopamine.py`, honoring `DOPAMINE_PYTHON`
/// and explicit path fallbacks before probing installed Python 3.11+ interpreters.
/// Only caches positive hits so installing Python while Studio is open takes effect immediately.
pub fn resolve_python(fallback: &str) -> String {
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let p = PathBuf::from(explicit.trim());
        if p.is_file() {
            return p.to_string_lossy().to_string();
        }
    }
    if fallback.contains('/') || fallback.contains('\\') {
        return fallback.to_string();
    }
    if let Ok(guard) = CACHED_PYTHON.lock() {
        if let Some((ref py, _)) = *guard {
            if py.is_file() {
                return py.to_string_lossy().to_string();
            }
        }
    }
    if let Some((py, ver)) = find_python() {
        let out = py.to_string_lossy().to_string();
        if let Ok(mut guard) = CACHED_PYTHON.lock() {
            *guard = Some((py, ver));
        }
        return out;
    }
    fallback.to_string()
}

#[cfg(windows)]
fn apply_spawn_extras(cmd: &mut Command, py_exe: &str) {
    hide_console_window(cmd);

    // Ensure freshly-installed Python and MSYS2 CLANG64 are visible even if Explorer's PATH wasn't reloaded.
    let mut prepend: Vec<String> = Vec::new();
    if let Some(parent) = PathBuf::from(py_exe).parent() {
        if parent.is_dir() {
            prepend.push(parent.to_string_lossy().to_string());
        }
    }
    let clang_bin = PathBuf::from(r"C:\msys64\clang64\bin");
    if clang_bin.is_dir() {
        prepend.push(clang_bin.to_string_lossy().to_string());
    }
    if !prepend.is_empty() {
        let cur = std::env::var("PATH").unwrap_or_default();
        let combined = if cur.is_empty() {
            prepend.join(";")
        } else {
            format!("{};{cur}", prepend.join(";"))
        };
        cmd.env("PATH", combined);
    }
}

#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
fn build_macos_env_path(existing: &str, py_exe: &str) -> String {
    let mut parts: Vec<String> = Vec::new();
    let mut push_unique = |entry: &str| {
        let clean = entry.trim().trim_end_matches('/');
        if !clean.is_empty() && !parts.iter().any(|p| p == clean) {
            parts.push(clean.to_string());
        }
    };

    if let Some(parent) = Path::new(py_exe).parent() {
        let s = parent.to_string_lossy();
        if !s.is_empty() && s != "." {
            push_unique(&s);
        }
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

#[cfg(target_os = "macos")]
fn apply_spawn_extras(cmd: &mut Command, py_exe: &str) {
    let cur = std::env::var("PATH").unwrap_or_default();
    cmd.env("PATH", build_macos_env_path(&cur, py_exe));
}

#[cfg(all(not(windows), not(target_os = "macos")))]
fn linux_augmented_path(py_exe: Option<&str>) -> Option<std::ffi::OsString> {
    // Desktop (.desktop) / Steam Gaming Mode launches can inherit a minimal PATH without
    // ~/.cargo/bin or Linuxbrew (/home/linuxbrew/.linuxbrew/bin on Bazzite).
    let mut dirs: Vec<PathBuf> = std::env::var_os("PATH")
        .map(|p| std::env::split_paths(&p).collect())
        .unwrap_or_default();
    let mut extras = Vec::new();
    if let Some(py) = py_exe {
        if let Some(parent) = PathBuf::from(py).parent() {
            if parent.is_dir() {
                extras.push(parent.to_path_buf());
            }
        }
    }
    if let Ok(home) = std::env::var("HOME") {
        let h = PathBuf::from(home);
        extras.push(h.join(".cargo").join("bin"));
        extras.push(h.join(".local").join("bin"));
        extras.push(h.join(".linuxbrew").join("bin"));
    }
    if let Ok(prefix) = std::env::var("HOMEBREW_PREFIX") {
        let t = prefix.trim();
        if !t.is_empty() {
            extras.push(PathBuf::from(t).join("bin"));
            extras.push(PathBuf::from(t).join("sbin"));
        }
    }
    extras.push(PathBuf::from("/app/bin"));
    extras.push(PathBuf::from("/home/linuxbrew/.linuxbrew/bin"));
    extras.push(PathBuf::from("/home/linuxbrew/.linuxbrew/sbin"));
    extras.push(PathBuf::from("/usr/local/bin"));
    extras.push(PathBuf::from("/usr/bin"));
    for extra in extras {
        if extra.is_dir() && !dirs.iter().any(|d| d == &extra) {
            dirs.push(extra);
        }
    }
    std::env::join_paths(&dirs).ok()
}

#[cfg(all(not(windows), not(target_os = "macos")))]
fn apply_spawn_extras(cmd: &mut Command, py_exe: &str) {
    if let Some(joined) = linux_augmented_path(Some(py_exe)) {
        cmd.env("PATH", joined);
    }
}

/// Reads newline-delimited lines from `reader`, stripping trailing `\r`/`\n` and lossily decoding
/// invalid UTF-8 bytes so child pipes never terminate early on non-UTF-8 output.
pub fn read_lossy_lines<R: Read, F: FnMut(String)>(reader: R, mut on_line: F) {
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

/// Spawns `cmd` with null stdin and piped stdout/stderr, streaming each line to
/// `on_line(line, is_stderr)`, and returns the child's exit code (or `-1` if terminated by signal).
pub fn run_streamed<F>(cmd: &mut Command, mut on_line: F) -> Result<i32, String>
where
    F: FnMut(String, bool),
{
    hide_console_window(cmd);
    cmd.stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("failed to launch process: {e}"))?;
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();

    let (ltx, lrx) = mpsc::channel::<(String, bool)>();
    let t_out = stdout.map(|so| {
        let tx = ltx.clone();
        thread::spawn(move || {
            read_lossy_lines(so, |line| {
                let _ = tx.send((line, false));
            });
        })
    });
    let t_err = stderr.map(|se| {
        let tx = ltx.clone();
        thread::spawn(move || {
            read_lossy_lines(se, |line| {
                let _ = tx.send((line, true));
            });
        })
    });
    drop(ltx);

    for (line, is_err) in lrx {
        on_line(line, is_err);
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

#[derive(Debug, Clone)]
pub enum TaskEvent {
    Line(String),
    Progress {
        current: u32,
        total: u32,
        label: String,
    },
    Finished {
        ok: bool,
        summary: String,
    },
}

pub type WakeFn = Arc<dyn Fn() + Send + Sync>;

/// Sender wrapper that also wakes the egui repaint loop on every event.
#[derive(Clone)]
pub struct TaskTx {
    tx: Sender<TaskEvent>,
    wake: Option<WakeFn>,
}

impl TaskTx {
    pub fn send(&self, ev: TaskEvent) -> Result<(), mpsc::SendError<TaskEvent>> {
        let res = self.tx.send(ev);
        if let Some(ref w) = self.wake {
            w();
        }
        res
    }
}

pub struct TaskRunner {
    pub active_name: Option<String>,
    rx: Option<Receiver<TaskEvent>>,
    wake: Option<WakeFn>,
}

impl Default for TaskRunner {
    fn default() -> Self {
        Self::new()
    }
}

impl TaskRunner {
    pub fn new() -> Self {
        Self {
            active_name: None,
            rx: None,
            wake: None,
        }
    }

    pub fn set_wake(&mut self, wake: WakeFn) {
        self.wake = Some(wake);
    }

    pub fn is_busy(&self) -> bool {
        self.rx.is_some()
    }

    pub fn start_python(
        &mut self,
        python_cmd: &str,
        root: PathBuf,
        label: &str,
        args: Vec<String>,
    ) {
        self.start_python_in(python_cmd, root.clone(), root, label, args);
    }

    pub fn start_python_in(
        &mut self,
        python_cmd: &str,
        app_root: PathBuf,
        data_root: PathBuf,
        label: &str,
        args: Vec<String>,
    ) {
        if self.is_busy() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.active_name = Some(label.to_string());
        self.rx = Some(rx);
        let label_owned = label.to_string();
        let py_fallback = python_cmd.to_string();
        let wake = self.wake.clone();

        thread::spawn(move || {
            let notify = || {
                if let Some(ref w) = wake {
                    w();
                }
            };
            let py = resolve_python(&py_fallback);
            let _ = std::fs::create_dir_all(&data_root);
            let mut cmd = Command::new(&py);
            cmd.arg("-u")
                .arg(app_root.join("dopamine.py"))
                .args(&args)
                .current_dir(&data_root)
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8:replace")
                .env("PYTHONDONTWRITEBYTECODE", "1")
                .env("DOPAMINE_STUDIO", "1");
            if data_root != app_root {
                cmd.env("DOPAMINE_ROOT", &app_root)
                    .env("DOPAMINE_DATA_DIR", &data_root);
            }
            apply_spawn_extras(&mut cmd, &py);

            let _ = tx.send(TaskEvent::Line(format!(
                "$ {py} dopamine.py {}",
                args.join(" ")
            )));
            notify();

            match run_streamed(&mut cmd, |line, is_err| {
                if is_err {
                    let _ = tx.send(TaskEvent::Line(format!("[err] {line}")));
                } else {
                    if let Some((cur, tot, msg)) = parse_step(&line) {
                        let _ = tx.send(TaskEvent::Progress {
                            current: cur,
                            total: tot,
                            label: msg,
                        });
                    }
                    let _ = tx.send(TaskEvent::Line(line));
                }
                notify();
            }) {
                Ok(code) => {
                    let ok = code == 0;
                    let summary = if ok {
                        format!("{label_owned} completed")
                    } else {
                        format!("{label_owned} exited with code {code}")
                    };
                    let _ = tx.send(TaskEvent::Finished { ok, summary });
                    notify();
                }
                Err(e) => {
                    let _ = tx.send(TaskEvent::Line(format!("spawn error: {e}")));
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("{label_owned} failed to start: {e}"),
                    });
                    notify();
                }
            }
        });
    }

    pub fn start_task<F>(&mut self, label: &str, task: F)
    where
        F: FnOnce(TaskTx) + Send + 'static,
    {
        if self.is_busy() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.active_name = Some(label.to_string());
        self.rx = Some(rx);
        let wake = self.wake.clone();
        let task_tx = TaskTx {
            tx,
            wake: wake.clone(),
        };
        thread::spawn(move || {
            task(task_tx);
            if let Some(ref w) = wake {
                w();
            }
        });
    }

    pub fn poll(&mut self) -> Vec<TaskEvent> {
        let mut events = Vec::new();
        let mut done = false;
        if let Some(rx) = &self.rx {
            while let Ok(ev) = rx.try_recv() {
                if matches!(ev, TaskEvent::Finished { .. }) {
                    done = true;
                }
                events.push(ev);
            }
        }
        if done {
            self.rx = None;
            self.active_name = None;
        }
        events
    }
}

pub fn stream_command(
    program: &Path,
    args: &[String],
    cwd: &Path,
    tx: &TaskTx,
) -> Result<i32, String> {
    let mut cmd = Command::new(program);
    cmd.args(args).current_dir(cwd);
    #[cfg(all(not(windows), not(target_os = "macos")))]
    {
        if let Some(joined) = linux_augmented_path(None) {
            cmd.env("PATH", joined);
        }
    }

    let _ = tx.send(TaskEvent::Line(format!(
        "$ {} {}",
        program.display(),
        args.join(" ")
    )));

    run_streamed(&mut cmd, |line, is_err| {
        if is_err {
            let _ = tx.send(TaskEvent::Line(format!("[err] {line}")));
        } else {
            if let Some((cur, tot, msg)) = parse_step(&line) {
                let _ = tx.send(TaskEvent::Progress {
                    current: cur,
                    total: tot,
                    label: msg,
                });
            }
            let _ = tx.send(TaskEvent::Line(line));
        }
    })
    .map_err(|e| format!("{}: {e}", program.display()))
}

pub fn parse_step(line: &str) -> Option<(u32, u32, String)> {
    let rest = line.strip_prefix("step ")?;
    let (frac, label) = rest.split_once(':')?;
    let (cur, tot) = frac.split_once('/')?;
    Some((
        cur.trim().parse().ok()?,
        tot.trim().parse().ok()?,
        label.trim().to_string(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_step_progress() {
        let parsed = parse_step("step 4/8: Bridging version symbols").expect("step");
        assert_eq!(parsed, (4, 8, "Bridging version symbols".to_string()));
        assert!(parse_step("normal log line").is_none());
    }

    #[test]
    fn read_lossy_lines_survives_non_utf8_bytes_and_crlf() {
        // Windows cp1252 encodes '§' as 0xA7, which is invalid UTF-8 and must not close the pipe early.
        let raw: &[u8] = b"line1\r\n20 contain \xa7\xa7 pseudo-ops\r\nline3\nno-trailing-nl";
        let mut out = Vec::new();
        read_lossy_lines(raw, |l| out.push(l));
        assert_eq!(out.len(), 4);
        assert_eq!(out[0], "line1");
        assert!(out[1].contains("pseudo-ops"));
        assert_eq!(out[2], "line3");
        assert_eq!(out[3], "no-trailing-nl");
    }

    #[test]
    fn run_streamed_captures_stdout_and_stderr_lines() {
        #[cfg(unix)]
        let mut cmd = {
            let mut c = Command::new("/bin/sh");
            c.args(["-c", "echo out_line; echo err_line 1>&2"]);
            c
        };
        #[cfg(windows)]
        let mut cmd = {
            let mut c = Command::new("cmd");
            c.args(["/C", "echo out_line & echo err_line 1>&2"]);
            c
        };
        let mut lines = Vec::new();
        let rc = run_streamed(&mut cmd, |line, is_err| {
            lines.push((line.trim().to_string(), is_err))
        })
        .expect("run_streamed");
        assert_eq!(rc, 0);
        assert!(lines.iter().any(|(l, e)| l == "out_line" && !e));
        assert!(lines.iter().any(|(l, e)| l == "err_line" && *e));
    }

    #[test]
    fn macos_env_path_prepends_homebrew_and_python_without_duplicates() {
        let minimal = "/usr/bin:/bin:/usr/sbin:/sbin";
        let path = build_macos_env_path(
            minimal,
            "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3",
        );
        let parts: Vec<&str> = path.split(':').collect();
        assert_eq!(
            parts[0],
            "/Library/Frameworks/Python.framework/Versions/3.14/bin"
        );
        assert_eq!(parts[1], "/opt/homebrew/bin");
        assert!(parts.contains(&"/usr/local/bin"));
        assert!(parts.contains(&"/usr/bin"));

        let dedup = build_macos_env_path("/opt/homebrew/bin:/usr/bin", "/opt/homebrew/bin/python3");
        assert_eq!(
            dedup
                .split(':')
                .filter(|p| *p == "/opt/homebrew/bin")
                .count(),
            1
        );
    }

    #[test]
    fn resolve_python_returns_non_empty_executable_and_rejects_windowsapps() {
        let resolved = resolve_python("python3");
        assert!(!resolved.is_empty());
        assert_eq!(resolve_python("/custom/bin/python3"), "/custom/bin/python3");
        assert!(probe_python(Path::new("/nonexistent/WindowsApps/python.exe")).is_none());
    }

    #[test]
    fn start_python_in_sets_split_root_env_and_cwd() {
        let base =
            std::env::temp_dir().join(format!("dopamine_runner_split_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let app_root = base.join("app");
        let data_root = base.join("data");
        std::fs::create_dir_all(&app_root).expect("create app_root");
        std::fs::write(
            app_root.join("dopamine.py"),
            "import json, os\nprint(json.dumps({'cwd': os.getcwd(), 'root': os.environ.get('DOPAMINE_ROOT'), 'data': os.environ.get('DOPAMINE_DATA_DIR')}))\n",
        )
        .expect("write dopamine.py");

        let py_cmd = if cfg!(windows) { "python" } else { "python3" };
        let mut runner = TaskRunner::new();
        runner.start_python_in(
            py_cmd,
            app_root.clone(),
            data_root.clone(),
            "EnvCheck",
            vec![],
        );

        let mut lines = Vec::new();
        let mut finished_ok = None;
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
        while finished_ok.is_none() && std::time::Instant::now() < deadline {
            for ev in runner.poll() {
                match ev {
                    TaskEvent::Line(l) => lines.push(l),
                    TaskEvent::Finished { ok, .. } => finished_ok = Some(ok),
                    TaskEvent::Progress { .. } => {}
                }
            }
            if finished_ok.is_none() {
                thread::sleep(std::time::Duration::from_millis(20));
            }
        }
        assert_eq!(finished_ok, Some(true), "task lines: {lines:?}");
        let json_line = lines
            .iter()
            .find(|l| l.starts_with('{'))
            .expect("expected json line");
        let v: serde_json::Value = serde_json::from_str(json_line).expect("parse json");
        let canon = |p: &Path| std::fs::canonicalize(p).unwrap_or_else(|_| p.to_path_buf());
        assert_eq!(
            canon(Path::new(v["cwd"].as_str().unwrap())),
            canon(&data_root)
        );
        assert_eq!(
            v["root"].as_str(),
            Some(app_root.to_string_lossy().as_ref())
        );
        assert_eq!(
            v["data"].as_str(),
            Some(data_root.to_string_lossy().as_ref())
        );

        let _ = std::fs::remove_dir_all(&base);
    }
}
