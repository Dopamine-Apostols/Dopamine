use std::fs;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::Sender;
use std::thread;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");

pub const MSYS2_PACKAGES: &[&str] = &[
    "mingw-w64-clang-x86_64-clang",
    "mingw-w64-clang-x86_64-lld",
    "mingw-w64-clang-x86_64-llvm",
    "mingw-w64-clang-x86_64-libpng",
    "mingw-w64-clang-x86_64-libjpeg-turbo",
    "mingw-w64-clang-x86_64-libuv",
    "mingw-w64-clang-x86_64-zlib",
];

pub const REQUIRED_STATIC_LIBS: &[&str] = &[
    "libpng.a",
    "libturbojpeg.a",
    "libuv.a",
    "libz.a",
];

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub install_dir: PathBuf,
    pub install_deps: bool,
    pub bootstrap_toolchain: bool,
    pub create_start_menu: bool,
    pub create_desktop_shortcut: bool,
    pub register_uninstaller: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            install_dir: default_install_dir(),
            install_deps: true,
            bootstrap_toolchain: true,
            create_start_menu: true,
            create_desktop_shortcut: true,
            register_uninstaller: true,
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct PrereqStatus {
    pub python_exe: Option<PathBuf>,
    pub python_version: Option<String>,
    pub msys2_bash: Option<PathBuf>,
    pub clang_exe: Option<PathBuf>,
    pub static_libs_ok: bool,
    pub steam_game_dir: Option<PathBuf>,
}

#[derive(Debug, Clone)]
pub enum InstallEvent {
    Step { current: u32, total: u32, label: String },
    Log(String),
    Done {
        ok: bool,
        summary: String,
        install_dir: PathBuf,
        python_exe: Option<PathBuf>,
    },
}

pub fn default_install_dir() -> PathBuf {
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        if !local.trim().is_empty() {
            return PathBuf::from(local).join("DopamineBH");
        }
    }
    if let Ok(prof) = std::env::var("USERPROFILE") {
        if !prof.trim().is_empty() {
            return PathBuf::from(prof)
                .join("AppData")
                .join("Local")
                .join("DopamineBH");
        }
    }
    PathBuf::from("DopamineBH")
}

#[cfg(windows)]
fn hide_console(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
fn hide_console(_cmd: &mut Command) {}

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
    hide_console(cmd);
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

/// Checks whether a Python executable is real and >= 3.11.
fn probe_python_version(exe: &Path) -> Option<String> {
    if !exe.is_file() {
        return None;
    }
    let lower = exe.to_string_lossy().to_ascii_lowercase();
    if lower.contains("windowsapps") {
        return None;
    }
    let mut cmd = Command::new(exe);
    hide_console(&mut cmd);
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

pub fn find_python() -> Option<(PathBuf, String)> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        candidates.push(PathBuf::from(explicit.trim()));
    }
    if let Ok(path_var) = std::env::var("PATH") {
        let sep = if cfg!(windows) { ';' } else { ':' };
        for dir in path_var.split(sep) {
            if dir.is_empty() || dir.to_ascii_lowercase().contains("windowsapps") {
                continue;
            }
            candidates.push(PathBuf::from(dir).join(if cfg!(windows) {
                "python.exe"
            } else {
                "python3"
            }));
        }
    }
    if cfg!(windows) {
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
            if let Ok(rd) = fs::read_dir(&root) {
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
    }

    for cand in candidates {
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
            let rest = &trimmed[6..].trim();
            if rest.starts_with('"') && rest.ends_with('"') && rest.len() >= 2 {
                let raw = &rest[1..rest.len() - 1];
                out.push(PathBuf::from(raw.replace("\\\\", "\\")));
            }
        }
    }
    out
}

pub fn find_steam_brawlhalla() -> Option<PathBuf> {
    let mut roots: Vec<PathBuf> = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_GAME_DIR") {
        let p = PathBuf::from(explicit.trim());
        if p.join("BrawlhallaAir.swf").is_file() {
            return Some(p);
        }
    }
    if cfg!(windows) {
        // Query HKCU\Software\Valve\Steam\SteamPath via reg.exe (zero external crate deps).
        let mut cmd = Command::new("reg");
        hide_console(&mut cmd);
        if let Ok(out) = cmd
            .args(["query", r"HKCU\Software\Valve\Steam", "/v", "SteamPath"])
            .output()
        {
            if out.status.success() {
                let txt = String::from_utf8_lossy(&out.stdout);
                for line in txt.lines() {
                    if let Some(idx) = line.find("REG_SZ") {
                        let p = line[idx + 6..].trim();
                        if !p.is_empty() {
                            roots.push(PathBuf::from(p));
                        }
                    }
                }
            }
        }
        if let Ok(pf86) = std::env::var("ProgramFiles(x86)") {
            roots.push(PathBuf::from(pf86).join("Steam"));
        }
        if let Ok(pf) = std::env::var("ProgramFiles") {
            roots.push(PathBuf::from(pf).join("Steam"));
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
        let cand = lib.join("steamapps").join("common").join("Brawlhalla");
        if cand.join("BrawlhallaAir.swf").is_file() {
            return Some(cand);
        }
    }
    None
}

pub fn msys2_root() -> PathBuf {
    PathBuf::from(r"C:\msys64")
}

pub fn clang64_bin_dir() -> PathBuf {
    msys2_root().join("clang64").join("bin")
}

pub fn probe_prerequisites() -> PrereqStatus {
    let (python_exe, python_version) = match find_python() {
        Some((p, v)) => (Some(p), Some(v)),
        None => (None, None),
    };
    let root = msys2_root();
    let bash = root.join("usr").join("bin").join("bash.exe");
    let clang = root.join("clang64").join("bin").join("clang.exe");
    let ar = root.join("clang64").join("bin").join("llvm-ar.exe");
    let lib_dir = root.join("clang64").join("lib");
    let static_libs_ok = clang.is_file()
        && ar.is_file()
        && REQUIRED_STATIC_LIBS
            .iter()
            .all(|lib| lib_dir.join(lib).is_file());

    PrereqStatus {
        python_exe,
        python_version,
        msys2_bash: if bash.is_file() { Some(bash) } else { None },
        clang_exe: if clang.is_file() { Some(clang) } else { None },
        static_libs_ok,
        steam_game_dir: find_steam_brawlhalla(),
    }
}

/// Deduplicates and appends new entries to a Windows semicolon-separated `PATH` string.
pub fn merge_user_path(existing: &str, additions: &[String]) -> String {
    let mut items: Vec<String> = existing
        .split(';')
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();
    for add in additions {
        let norm = add.trim().trim_end_matches('\\').to_ascii_lowercase();
        if norm.is_empty() {
            continue;
        }
        let exists = items
            .iter()
            .any(|cur| cur.trim_end_matches('\\').to_ascii_lowercase() == norm);
        if !exists {
            items.push(add.trim().to_string());
        }
    }
    items.join(";")
}

pub fn build_refreshed_env_path(python_exe: Option<&Path>) -> String {
    let mut extras = Vec::new();
    if let Some(py) = python_exe {
        if let Some(dir) = py.parent() {
            extras.push(dir.to_string_lossy().to_string());
            let scripts = dir.join("Scripts");
            if scripts.is_dir() {
                extras.push(scripts.to_string_lossy().to_string());
            }
        }
    }
    let clang_bin = clang64_bin_dir();
    if clang_bin.is_dir() {
        extras.push(clang_bin.to_string_lossy().to_string());
    }
    let cur = std::env::var("PATH").unwrap_or_default();
    if extras.is_empty() {
        cur
    } else if cur.is_empty() {
        extras.join(";")
    } else {
        format!("{};{cur}", extras.join(";"))
    }
}

fn ps_escape(s: &str) -> String {
    s.replace('\'', "''")
}

pub fn generate_uninstall_script(install_dir: &Path) -> String {
    let dir_ps = ps_escape(&install_dir.to_string_lossy());
    format!(
        r#"# DopamineBH Studio Windows Uninstaller (per-user, leaves Steam Brawlhalla untouched)
$ErrorActionPreference = 'SilentlyContinue'
$installDir = '{dir_ps}'

Write-Host 'Uninstalling DopamineBH Studio...'
Get-Process -Name 'dopamine-studio-windows','DopamineBH' -ErrorAction SilentlyContinue | Stop-Process -Force

$startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DopamineBH Studio.lnk'
$desktop   = Join-Path ([Environment]::GetFolderPath('Desktop')) 'DopamineBH Studio.lnk'
Remove-Item -LiteralPath $startMenu -Force
Remove-Item -LiteralPath $desktop -Force
Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\DopamineBH' -Recurse -Force

# Remove install folder asynchronously via cmd so the running script file can be deleted cleanly
if (Test-Path -LiteralPath $installDir) {{
    Start-Process -FilePath 'cmd.exe' -WindowStyle Hidden -ArgumentList "/c ping 127.0.0.1 -n 2 >nul & rmdir /s /q `"$installDir`""
}}
Write-Host 'DopamineBH Studio uninstalled.'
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

fn ensure_python(tx: &Sender<InstallEvent>) -> Result<PathBuf, String> {
    if let Some((exe, ver)) = find_python() {
        emit_log(tx, format!("Python {ver} already installed: {}", exe.display()));
        return Ok(exe);
    }

    emit_log(tx, "Python 3.11+ not found; installing Python 3.12 (user scope, no admin)...");
    let mut wg = Command::new("winget");
    wg.args([
        "install",
        "--id",
        "Python.Python.3.12",
        "--scope",
        "user",
        "--silent",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]);
    let tx_c = tx.clone();
    let _ = run_streamed(&mut wg, move |l| emit_log(&tx_c, format!("  [winget] {l}")));

    if let Some((exe, ver)) = find_python() {
        emit_log(tx, format!("Installed Python {ver}: {}", exe.display()));
        return Ok(exe);
    }

    emit_log(
        tx,
        "winget did not complete Python install; downloading official python.org 3.12.10 installer...",
    );
    let ps_cmd = r#"
$ProgressPreference = 'SilentlyContinue'
$out = Join-Path $env:TEMP 'dopamine-python-3.12.10-amd64.exe'
Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $out -UseBasicParsing
$p = Start-Process -FilePath $out -ArgumentList '/quiet','InstallAllUsers=0','PrependPath=1','Include_test=0' -Wait -PassThru
Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
exit $p.ExitCode
"#;
    let mut ps = Command::new("powershell");
    ps.args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd]);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut ps, move |l| emit_log(&tx_c, format!("  [python] {l}")))?;
    if rc != 0 {
        return Err(format!("Python 3.12 installer exited with code {rc}"));
    }

    find_python()
        .map(|(exe, ver)| {
            emit_log(tx, format!("Installed Python {ver}: {}", exe.display()));
            exe
        })
        .ok_or_else(|| "Python 3.12 installation finished, but python.exe could not be located.".to_string())
}

fn ensure_msys2_clang64(tx: &Sender<InstallEvent>) -> Result<(), String> {
    let status = probe_prerequisites();
    if status.static_libs_ok {
        emit_log(
            tx,
            format!(
                "MSYS2 CLANG64 toolchain & static HashLink libs already installed at {}",
                clang64_bin_dir().display()
            ),
        );
        return Ok(());
    }

    let bash = msys2_root().join("usr").join("bin").join("bash.exe");
    if !bash.is_file() {
        emit_log(tx, "MSYS2 not found; installing MSYS2 into C:\\msys64 (no admin required)...");
        let mut wg = Command::new("winget");
        wg.args([
            "install",
            "--id",
            "MSYS2.MSYS2",
            "--silent",
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]);
        let tx_c = tx.clone();
        let _ = run_streamed(&mut wg, move |l| emit_log(&tx_c, format!("  [winget] {l}")));
    }

    if !bash.is_file() {
        emit_log(
            tx,
            "winget did not install MSYS2; downloading official MSYS2 self-extracting archive...",
        );
        let ps_cmd = r#"
$ProgressPreference = 'SilentlyContinue'
$rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/msys2/msys2-installer/releases/latest' -Headers @{ 'User-Agent' = 'DopamineBH-Installer' }
$asset = $rel.assets | Where-Object { $_.name -match '^msys2-base-x86_64-.*\.sfx\.exe$' } | Select-Object -First 1
if (-not $asset) { throw 'Could not locate msys2-base-x86_64 sfx.exe release asset' }
$out = Join-Path $env:TEMP $asset.name
Write-Output "Downloading $($asset.name)..."
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $out -UseBasicParsing
Write-Output 'Extracting MSYS2 to C:\msys64...'
$p = Start-Process -FilePath $out -ArgumentList '-y','-oC:\' -Wait -PassThru
Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
exit $p.ExitCode
"#;
        let mut ps = Command::new("powershell");
        ps.args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd]);
        let tx_c = tx.clone();
        let rc = run_streamed(&mut ps, move |l| emit_log(&tx_c, format!("  [msys2] {l}")))?;
        if rc != 0 || !bash.is_file() {
            return Err(format!("Failed to install MSYS2 into C:\\msys64 (exit {rc})"));
        }
    }

    let pkg_list = MSYS2_PACKAGES.join(" ");
    emit_log(tx, format!("Installing CLANG64 compiler & HashLink static libs: {pkg_list}"));
    let pacman_cmd = format!("pacman -Sy --needed --noconfirm {pkg_list}");
    let mut cmd = Command::new(&bash);
    cmd.env("MSYSTEM", "CLANG64")
        .env("CHERE_INVOKING", "1")
        .args(["-lc", &pacman_cmd]);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  [pacman] {l}")))?;
    if rc != 0 {
        return Err(format!("MSYS2 pacman failed with exit code {rc}"));
    }

    let after = probe_prerequisites();
    if !after.static_libs_ok {
        return Err(
            "MSYS2 pacman finished, but required CLANG64 clang/llvm-ar/static libs are still missing."
                .to_string(),
        );
    }
    emit_log(tx, "MSYS2 CLANG64 toolchain and static libraries ready.");
    Ok(())
}

fn persist_user_path(python_exe: Option<&Path>, tx: &Sender<InstallEvent>) {
    let mut additions = Vec::new();
    if let Some(py) = python_exe {
        if let Some(dir) = py.parent() {
            additions.push(dir.to_string_lossy().to_string());
        }
    }
    let clang_bin = clang64_bin_dir();
    if clang_bin.is_dir() {
        additions.push(clang_bin.to_string_lossy().to_string());
    }
    if additions.is_empty() {
        return;
    }

    let mut read_cmd = Command::new("powershell");
    hide_console(&mut read_cmd);
    let existing = read_cmd
        .args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            "[Environment]::GetEnvironmentVariable('Path', 'User')",
        ])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .unwrap_or_default();

    let merged = merge_user_path(&existing, &additions);
    if merged == existing {
        emit_log(tx, "Windows User PATH already contains Python & MSYS2 CLANG64.");
        return;
    }

    let merged_ps = ps_escape(&merged);
    let script = format!("[Environment]::SetEnvironmentVariable('Path', '{merged_ps}', 'User')");
    let mut cmd = Command::new("powershell");
    hide_console(&mut cmd);
    match cmd
        .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &script])
        .output()
    {
        Ok(out) if out.status.success() => {
            emit_log(tx, format!("Updated Windows User PATH with: {}", additions.join("; ")));
        }
        Ok(out) => {
            emit_log(
                tx,
                format!(
                    "Warning: could not update User PATH: {}",
                    String::from_utf8_lossy(&out.stderr).trim()
                ),
            );
        }
        Err(e) => emit_log(tx, format!("Warning: could not update User PATH: {e}")),
    }
}

fn register_shortcuts_and_uninstaller(
    install_dir: &Path,
    opts: &InstallOptions,
    tx: &Sender<InstallEvent>,
) -> Result<(), String> {
    let exe_path = install_dir.join("dopamine-studio-windows.exe");
    let uninstall_ps1 = install_dir.join("Uninstall-DopamineBH.ps1");
    let uninstall_cmd = install_dir.join("Uninstall-DopamineBH.cmd");

    fs::write(&uninstall_ps1, generate_uninstall_script(install_dir))
        .map_err(|e| format!("failed to write uninstaller script: {e}"))?;
    fs::write(
        &uninstall_cmd,
        "@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0Uninstall-DopamineBH.ps1\"\r\n",
    )
    .map_err(|e| format!("failed to write Uninstall-DopamineBH.cmd: {e}"))?;

    if !opts.create_start_menu && !opts.create_desktop_shortcut && !opts.register_uninstaller {
        emit_log(tx, "Wrote Uninstall-DopamineBH.cmd (shortcuts & registry skipped).");
        return Ok(());
    }

    let dir_ps = ps_escape(&install_dir.to_string_lossy());
    let exe_ps = ps_escape(&exe_path.to_string_lossy());
    let uninst_ps = ps_escape(&uninstall_cmd.to_string_lossy());
    let make_start = if opts.create_start_menu { "$true" } else { "$false" };
    let make_desk = if opts.create_desktop_shortcut { "$true" } else { "$false" };
    let reg_uninst = if opts.register_uninstaller { "$true" } else { "$false" };

    let script = format!(
        r#"
$ErrorActionPreference = 'Stop'
$ws = New-Object -ComObject WScript.Shell
function New-Lnk($lnkPath) {{
    $parent = Split-Path -Parent $lnkPath
    if (-not (Test-Path -LiteralPath $parent)) {{ New-Item -ItemType Directory -Path $parent -Force | Out-Null }}
    $s = $ws.CreateShortcut($lnkPath)
    $s.TargetPath = '{exe_ps}'
    $s.WorkingDirectory = '{dir_ps}'
    $s.Description = 'DopamineBH Studio — Native Direct3D 11 Brawlhalla Client & Launcher'
    $s.Save()
}}
if ({make_start}) {{
    $sm = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DopamineBH Studio.lnk'
    New-Lnk $sm
    Write-Output "Created Start Menu shortcut: $sm"
}}
if ({make_desk}) {{
    $dk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'DopamineBH Studio.lnk'
    New-Lnk $dk
    Write-Output "Created Desktop shortcut: $dk"
}}
if ({reg_uninst}) {{
    $regKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\DopamineBH'
    New-Item -Path $regKey -Force | Out-Null
    Set-ItemProperty -Path $regKey -Name 'DisplayName' -Value 'DopamineBH Studio'
    Set-ItemProperty -Path $regKey -Name 'DisplayVersion' -Value '{APP_VERSION}'
    Set-ItemProperty -Path $regKey -Name 'Publisher' -Value 'DopamineBH'
    Set-ItemProperty -Path $regKey -Name 'InstallLocation' -Value '{dir_ps}'
    Set-ItemProperty -Path $regKey -Name 'DisplayIcon' -Value '{exe_ps}'
    Set-ItemProperty -Path $regKey -Name 'UninstallString' -Value '"{uninst_ps}"'
    Set-ItemProperty -Path $regKey -Name 'NoModify' -Type DWord -Value 1
    Set-ItemProperty -Path $regKey -Name 'NoRepair' -Type DWord -Value 1
    Write-Output 'Registered DopamineBH Studio in Windows Installed Apps (per-user).'
}}
"#
    );

    let mut cmd = Command::new("powershell");
    cmd.args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &script]);
    let tx_c = tx.clone();
    let rc = run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  {l}")))?;
    if rc != 0 {
        return Err(format!("Shortcut / registry setup failed with exit code {rc}"));
    }
    Ok(())
}

pub fn run_full_install(
    payload: &'static [u8],
    opts: InstallOptions,
    tx: Sender<InstallEvent>,
) {
    let total_steps = 6u32;

    // Step 1: Extract DopamineBH Studio + build pipeline
    emit_step(
        &tx,
        1,
        total_steps,
        format!("Extracting DopamineBH Studio to {}", opts.install_dir.display()),
    );
    let mut last_pct = 0usize;
    let extract_res = crate::bundle::extract_bundle(payload, &opts.install_dir, |i, n, rel| {
        let pct = if n > 0 { (i * 100) / n } else { 100 };
        if i == 1 || i == n || pct >= last_pct + 20 || rel.ends_with(".exe") {
            last_pct = pct;
            emit_log(&tx, format!("  [{i}/{n}] {rel}"));
        }
    });
    match extract_res {
        Ok(n) => emit_log(&tx, format!("Extracted {n} open-source files cleanly.")),
        Err(e) => {
            let _ = tx.send(InstallEvent::Done {
                ok: false,
                summary: format!("Extraction failed: {e}"),
                install_dir: opts.install_dir,
                python_exe: None,
            });
            return;
        }
    }

    // Step 2: Ensure Python 3.11+
    let mut python_exe: Option<PathBuf> = find_python().map(|(p, _)| p);
    if opts.install_deps {
        emit_step(&tx, 2, total_steps, "Checking / installing Python 3.12 (user scope)");
        match ensure_python(&tx) {
            Ok(p) => python_exe = Some(p),
            Err(e) => {
                let _ = tx.send(InstallEvent::Done {
                    ok: false,
                    summary: format!("Python setup failed: {e}"),
                    install_dir: opts.install_dir,
                    python_exe: None,
                });
                return;
            }
        }
    } else {
        emit_step(&tx, 2, total_steps, "Skipping Python installation (--skip-deps)");
    }

    // Step 3: Ensure MSYS2 + CLANG64 compiler & static HashLink libraries
    if opts.install_deps {
        emit_step(
            &tx,
            3,
            total_steps,
            "Checking / installing MSYS2 CLANG64 LLVM & static libraries",
        );
        if let Err(e) = ensure_msys2_clang64(&tx) {
            let _ = tx.send(InstallEvent::Done {
                ok: false,
                summary: format!("MSYS2 CLANG64 setup failed: {e}"),
                install_dir: opts.install_dir,
                python_exe,
            });
            return;
        }
        persist_user_path(python_exe.as_deref(), &tx);
    } else {
        emit_step(&tx, 3, total_steps, "Skipping MSYS2 CLANG64 installation (--skip-deps)");
    }

    // Step 4: Bootstrap portable toolchain (Haxe 4.3.7, HashLink 1.15, Heaps 2.1.0, JRE 21, FFDec)
    if opts.bootstrap_toolchain {
        emit_step(
            &tx,
            4,
            total_steps,
            "Bootstrapping portable toolchain (Haxe, HashLink, Heaps, JRE 21, FFDec)",
        );
        if let Some(ref py) = python_exe {
            let refreshed_path = build_refreshed_env_path(Some(py));
            let mut cmd = Command::new(py);
            cmd.current_dir(&opts.install_dir)
                .env("PATH", &refreshed_path)
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8:replace")
                .args(["-u", "dopamine.py", "setup"]);
            let tx_c = tx.clone();
            match run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  {l}"))) {
                Ok(0) => emit_log(&tx, "Portable toolchain (.tools/) bootstrapped cleanly."),
                Ok(code) => {
                    let _ = tx.send(InstallEvent::Done {
                        ok: false,
                        summary: format!("Toolchain bootstrap failed (exit code {code})"),
                        install_dir: opts.install_dir,
                        python_exe,
                    });
                    return;
                }
                Err(e) => {
                    let _ = tx.send(InstallEvent::Done {
                        ok: false,
                        summary: format!("Failed to run dopamine.py setup: {e}"),
                        install_dir: opts.install_dir,
                        python_exe,
                    });
                    return;
                }
            }
        } else {
            emit_log(&tx, "Warning: Python not found; skipped portable toolchain bootstrap.");
        }
    } else {
        emit_step(&tx, 4, total_steps, "Skipping portable toolchain bootstrap (--skip-toolchain)");
    }

    // Step 5: Start Menu shortcut, Desktop shortcut, & Add/Remove Programs uninstaller
    emit_step(&tx, 5, total_steps, "Creating shortcuts & Windows uninstaller");
    if cfg!(windows) {
        if let Err(e) = register_shortcuts_and_uninstaller(&opts.install_dir, &opts, &tx) {
            emit_log(&tx, format!("Warning: {e}"));
        }
    } else {
        emit_log(&tx, "Skipping Windows shortcuts on non-Windows host.");
    }

    // Step 6: Run dopamine.py doctor to confirm everything is ready
    emit_step(&tx, 6, total_steps, "Verifying installation (dopamine.py doctor)");
    if let Some(ref py) = python_exe {
        let refreshed_path = build_refreshed_env_path(Some(py));
        let mut cmd = Command::new(py);
        cmd.current_dir(&opts.install_dir)
            .env("PATH", &refreshed_path)
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8:replace")
            .args(["-u", "dopamine.py", "doctor"]);
        let tx_c = tx.clone();
        match run_streamed(&mut cmd, move |l| emit_log(&tx_c, format!("  {l}"))) {
            Ok(0) => emit_log(&tx, "Doctor check passed."),
            Ok(code) => emit_log(&tx, format!("Doctor exited with code {code} (check output above).")),
            Err(e) => emit_log(&tx, format!("Doctor check skipped: {e}")),
        }
    }

    let _ = tx.send(InstallEvent::Done {
        ok: true,
        summary: format!(
            "DopamineBH Studio installed cleanly to {}",
            opts.install_dir.display()
        ),
        install_dir: opts.install_dir,
        python_exe,
    });
}

pub fn launch_installed_studio(install_dir: &Path, python_exe: Option<&Path>) -> Result<(), String> {
    let exe = install_dir.join("dopamine-studio-windows.exe");
    if !exe.is_file() {
        return Err(format!("Launcher not found at {}", exe.display()));
    }
    let mut cmd = Command::new(&exe);
    cmd.current_dir(install_dir)
        .env("DOPAMINE_ROOT", install_dir)
        .env("PATH", build_refreshed_env_path(python_exe));
    if let Some(py) = python_exe {
        cmd.env("DOPAMINE_PYTHON", py);
    }
    cmd.spawn()
        .map(|_| ())
        .map_err(|e| format!("Failed to launch {}: {e}", exe.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn merge_user_path_deduplicates_case_insensitively() {
        let merged = merge_user_path(
            r"C:\Windows\System32;c:\msys64\clang64\bin\",
            &[
                r"C:\msys64\clang64\bin".to_string(),
                r"C:\Users\me\AppData\Local\Programs\Python\Python312".to_string(),
            ],
        );
        let parts: Vec<&str> = merged.split(';').collect();
        assert_eq!(parts.len(), 3);
        assert_eq!(parts[2], r"C:\Users\me\AppData\Local\Programs\Python\Python312");
    }

    #[test]
    fn parses_steam_libraryfolders_vdf() {
        let vdf = r#"
"libraryfolders"
{
    "0"
    {
        "path"        "D:\\SteamLibrary"
    }
}
"#;
        let libs = parse_steam_library_vdf(vdf);
        assert_eq!(libs, vec![PathBuf::from(r"D:\SteamLibrary")]);
    }

    #[test]
    fn uninstall_script_targets_install_dir_safely() {
        let s = generate_uninstall_script(Path::new(r"C:\Users\test\AppData\Local\DopamineBH"));
        assert!(s.contains(r"C:\Users\test\AppData\Local\DopamineBH"));
        assert!(s.contains("Uninstall\\DopamineBH"));
        assert!(!s.contains("steamapps"));
    }
}
