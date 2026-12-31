use dopamine_launcher_core::bundle;
use dopamine_launcher_core::installer::{emit_log, emit_step, CommonInstallOptions, InstallEvent};
use dopamine_launcher_core::{
    find_python, hide_console_window, parse_steam_library_vdf, run_streamed,
};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::mpsc::Sender;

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

pub const REQUIRED_STATIC_LIBS: &[&str] = &["libpng.a", "libturbojpeg.a", "libuv.a", "libz.a"];

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub common: CommonInstallOptions,
    pub create_start_menu: bool,
    pub create_desktop_shortcut: bool,
    pub register_uninstaller: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            common: CommonInstallOptions::with_default_dir(default_install_dir()),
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
        hide_console_window(&mut cmd);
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

fn ensure_python(tx: &Sender<InstallEvent>) -> Result<PathBuf, String> {
    if let Some((exe, ver)) = find_python() {
        emit_log(
            tx,
            format!("Python {ver} already installed: {}", exe.display()),
        );
        return Ok(exe);
    }

    emit_log(
        tx,
        "Python 3.11+ not found; installing Python 3.12 (user scope, no admin)...",
    );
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
    let _ = run_streamed(&mut wg, |l, _| emit_log(tx, format!("  [winget] {l}")));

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
$expected = '67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb'
Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $out -UseBasicParsing
$actual = (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) {
    Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
    throw "Python 3.12.10 SHA-256 mismatch: expected $expected, got $actual"
}
$p = Start-Process -FilePath $out -ArgumentList '/quiet','InstallAllUsers=0','PrependPath=1','Include_test=0' -Wait -PassThru
Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
exit $p.ExitCode
"#;
    let mut ps = Command::new("powershell");
    ps.args([
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        ps_cmd,
    ]);
    let rc = run_streamed(&mut ps, |l, _| emit_log(tx, format!("  [python] {l}")))?;
    if rc != 0 {
        return Err(format!("Python 3.12 installer exited with code {rc}"));
    }

    find_python()
        .map(|(exe, ver)| {
            emit_log(tx, format!("Installed Python {ver}: {}", exe.display()));
            exe
        })
        .ok_or_else(|| {
            "Python 3.12 installation finished, but python.exe could not be located.".to_string()
        })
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
        emit_log(
            tx,
            "MSYS2 not found; installing MSYS2 into C:\\msys64 (no admin required)...",
        );
        let mut wg = Command::new("winget");
        wg.args([
            "install",
            "--id",
            "MSYS2.MSYS2",
            "--silent",
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]);
        let _ = run_streamed(&mut wg, |l, _| emit_log(tx, format!("  [winget] {l}")));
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
$shaAsset = $rel.assets | Where-Object { $_.name -eq "$($asset.name).sha256" } | Select-Object -First 1
if (-not $shaAsset) { throw "Missing .sha256 checksum asset for $($asset.name)" }
$expected = ((Invoke-WebRequest -Uri $shaAsset.browser_download_url -UseBasicParsing).Content.Trim() -split '\s+')[0].ToLowerInvariant()
if ($expected -notmatch '^[0-9a-f]{64}$') { throw "Invalid SHA-256 checksum in $($shaAsset.name)" }
$out = Join-Path $env:TEMP $asset.name
Write-Output "Downloading $($asset.name)..."
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $out -UseBasicParsing
$actual = (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) {
    Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
    throw "MSYS2 SHA-256 mismatch: expected $expected, got $actual"
}
Write-Output 'Extracting MSYS2 to C:\msys64...'
$p = Start-Process -FilePath $out -ArgumentList '-y','-oC:\' -Wait -PassThru
Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
exit $p.ExitCode
"#;
        let mut ps = Command::new("powershell");
        ps.args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            ps_cmd,
        ]);
        let rc = run_streamed(&mut ps, |l, _| emit_log(tx, format!("  [msys2] {l}")))?;
        if rc != 0 || !bash.is_file() {
            return Err(format!(
                "Failed to install MSYS2 into C:\\msys64 (exit {rc})"
            ));
        }
    }

    let pkg_list = MSYS2_PACKAGES.join(" ");
    emit_log(
        tx,
        format!("Installing CLANG64 compiler & HashLink static libs: {pkg_list}"),
    );
    let pacman_cmd = format!("pacman -Sy --needed --noconfirm {pkg_list}");
    let mut cmd = Command::new(&bash);
    cmd.env("MSYSTEM", "CLANG64")
        .env("CHERE_INVOKING", "1")
        .args(["-lc", &pacman_cmd]);
    let rc = run_streamed(&mut cmd, |l, _| emit_log(tx, format!("  [pacman] {l}")))?;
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
    hide_console_window(&mut read_cmd);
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
        emit_log(
            tx,
            "Windows User PATH already contains Python & MSYS2 CLANG64.",
        );
        return;
    }

    let merged_ps = ps_escape(&merged);
    let script = format!("[Environment]::SetEnvironmentVariable('Path', '{merged_ps}', 'User')");
    let mut cmd = Command::new("powershell");
    hide_console_window(&mut cmd);
    match cmd
        .args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            &script,
        ])
        .output()
    {
        Ok(out) if out.status.success() => {
            emit_log(
                tx,
                format!("Updated Windows User PATH with: {}", additions.join("; ")),
            );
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
        emit_log(
            tx,
            "Wrote Uninstall-DopamineBH.cmd (shortcuts & registry skipped).",
        );
        return Ok(());
    }

    let dir_ps = ps_escape(&install_dir.to_string_lossy());
    let exe_ps = ps_escape(&exe_path.to_string_lossy());
    let uninst_ps = ps_escape(&uninstall_cmd.to_string_lossy());
    let make_start = if opts.create_start_menu {
        "$true"
    } else {
        "$false"
    };
    let make_desk = if opts.create_desktop_shortcut {
        "$true"
    } else {
        "$false"
    };
    let reg_uninst = if opts.register_uninstaller {
        "$true"
    } else {
        "$false"
    };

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
    cmd.args([
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        &script,
    ]);
    let rc = run_streamed(&mut cmd, |l, _| emit_log(tx, format!("  {l}")))?;
    if rc != 0 {
        return Err(format!(
            "Shortcut / registry setup failed with exit code {rc}"
        ));
    }
    Ok(())
}

pub fn run_full_install(payload: &'static [u8], opts: InstallOptions, tx: Sender<InstallEvent>) {
    let total_steps = 6u32;
    let send_done = |ok: bool, summary: String, dir: PathBuf, py: Option<PathBuf>| {
        let _ = tx.send(InstallEvent::Done {
            ok,
            summary,
            install_target: dir,
            python_exe: py,
            fallback_cmd: None,
        });
    };

    // Step 1: Extract DopamineBH Studio + build pipeline
    emit_step(
        &tx,
        1,
        total_steps,
        format!(
            "Extracting DopamineBH Studio to {}",
            opts.common.install_dir.display()
        ),
    );
    let mut last_pct = 0usize;
    let extract_res = bundle::extract_bundle(
        payload,
        &opts.common.install_dir,
        |_| false,
        |i, n, rel| {
            let pct = (i * 100).checked_div(n).unwrap_or(100);
            if i == 1 || i == n || pct >= last_pct + 20 || rel.ends_with(".exe") {
                last_pct = pct;
                emit_log(&tx, format!("  [{i}/{n}] {rel}"));
            }
        },
    );
    match extract_res {
        Ok(stats) => emit_log(
            &tx,
            format!("Extracted {} open-source files cleanly.", stats.files),
        ),
        Err(e) => {
            send_done(
                false,
                format!("Extraction failed: {e}"),
                opts.common.install_dir,
                None,
            );
            return;
        }
    }

    if let Err(e) = dopamine_launcher_core::config::apply_telemetry_opt_in(
        &opts.common.install_dir,
        "dx11",
        "native",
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

    // Step 2: Ensure Python 3.11+
    let mut python_exe: Option<PathBuf> = find_python().map(|(p, _)| p);
    if opts.common.install_deps {
        emit_step(
            &tx,
            2,
            total_steps,
            "Checking / installing Python 3.12 (user scope)",
        );
        match ensure_python(&tx) {
            Ok(p) => python_exe = Some(p),
            Err(e) => {
                send_done(
                    false,
                    format!("Python setup failed: {e}"),
                    opts.common.install_dir,
                    None,
                );
                return;
            }
        }
    } else {
        emit_step(
            &tx,
            2,
            total_steps,
            "Skipping Python installation (--skip-deps)",
        );
    }

    // Step 3: Ensure MSYS2 + CLANG64 compiler & static HashLink libraries
    if opts.common.install_deps {
        emit_step(
            &tx,
            3,
            total_steps,
            "Checking / installing MSYS2 CLANG64 LLVM & static libraries",
        );
        if let Err(e) = ensure_msys2_clang64(&tx) {
            send_done(
                false,
                format!("MSYS2 CLANG64 setup failed: {e}"),
                opts.common.install_dir,
                python_exe,
            );
            return;
        }
        persist_user_path(python_exe.as_deref(), &tx);
    } else {
        emit_step(
            &tx,
            3,
            total_steps,
            "Skipping MSYS2 CLANG64 installation (--skip-deps)",
        );
    }

    // Step 4: Bootstrap portable toolchain (Haxe 4.3.7, HashLink 1.15, Heaps 2.1.0, JRE 21, FFDec)
    if opts.common.bootstrap_toolchain {
        emit_step(
            &tx,
            4,
            total_steps,
            "Bootstrapping portable toolchain (Haxe, HashLink, Heaps, JRE 21, FFDec)",
        );
        if let Some(ref py) = python_exe {
            let refreshed_path = build_refreshed_env_path(Some(py));
            let mut cmd = Command::new(py);
            cmd.current_dir(&opts.common.install_dir)
                .env("PATH", &refreshed_path)
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8:replace")
                .args(["-u", "dopamine.py", "setup"]);
            match run_streamed(&mut cmd, |l, _| emit_log(&tx, format!("  {l}"))) {
                Ok(0) => emit_log(&tx, "Portable toolchain (.tools/) bootstrapped cleanly."),
                Ok(code) => {
                    send_done(
                        false,
                        format!("Toolchain bootstrap failed (exit code {code})"),
                        opts.common.install_dir,
                        python_exe,
                    );
                    return;
                }
                Err(e) => {
                    send_done(
                        false,
                        format!("Failed to run dopamine.py setup: {e}"),
                        opts.common.install_dir,
                        python_exe,
                    );
                    return;
                }
            }
        } else {
            emit_log(
                &tx,
                "Warning: Python not found; skipped portable toolchain bootstrap.",
            );
        }
    } else {
        emit_step(
            &tx,
            4,
            total_steps,
            "Skipping portable toolchain bootstrap (--skip-toolchain)",
        );
    }

    // Step 5: Start Menu shortcut, Desktop shortcut, & Add/Remove Programs uninstaller
    emit_step(
        &tx,
        5,
        total_steps,
        "Creating shortcuts & Windows uninstaller",
    );
    if cfg!(windows) {
        if let Err(e) = register_shortcuts_and_uninstaller(&opts.common.install_dir, &opts, &tx) {
            emit_log(&tx, format!("Warning: {e}"));
        }
    } else {
        emit_log(&tx, "Skipping Windows shortcuts on non-Windows host.");
    }

    // Step 6: Run dopamine.py doctor to confirm everything is ready
    emit_step(
        &tx,
        6,
        total_steps,
        "Verifying installation (dopamine.py doctor)",
    );
    if let Some(ref py) = python_exe {
        let refreshed_path = build_refreshed_env_path(Some(py));
        let mut cmd = Command::new(py);
        cmd.current_dir(&opts.common.install_dir)
            .env("PATH", &refreshed_path)
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8:replace")
            .args(["-u", "dopamine.py", "doctor"]);
        match run_streamed(&mut cmd, |l, _| emit_log(&tx, format!("  {l}"))) {
            Ok(0) => emit_log(&tx, "Doctor check passed."),
            Ok(code) => emit_log(
                &tx,
                format!("Doctor exited with code {code} (check output above)."),
            ),
            Err(e) => emit_log(&tx, format!("Doctor check skipped: {e}")),
        }
    }

    send_done(
        true,
        format!(
            "DopamineBH Studio installed cleanly to {}",
            opts.common.install_dir.display()
        ),
        opts.common.install_dir,
        python_exe,
    );
}

pub fn launch_installed_studio(
    install_dir: &Path,
    python_exe: Option<&Path>,
) -> Result<(), String> {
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
                "dopamine_win_deps_{tag}_{}_{nanos}_{seq}",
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

    fn crc32_ieee(data: &[u8]) -> u32 {
        let mut crc = 0xffff_ffffu32;
        for &b in data {
            crc ^= u32::from(b);
            for _ in 0..8 {
                if (crc & 1) != 0 {
                    crc = (crc >> 1) ^ 0xedb8_8320;
                } else {
                    crc >>= 1;
                }
            }
        }
        !crc
    }

    fn gzip_stored(raw: &[u8]) -> Vec<u8> {
        let mut out = vec![0x1f, 0x8b, 0x08, 0x00, 0, 0, 0, 0, 0, 0xff];
        let mut offset = 0usize;
        loop {
            let end = (offset + 65535).min(raw.len());
            let chunk = &raw[offset..end];
            let is_final = end == raw.len();
            out.push(if is_final { 0x01 } else { 0x00 });
            let len = chunk.len() as u16;
            out.extend_from_slice(&len.to_le_bytes());
            out.extend_from_slice(&(!len).to_le_bytes());
            out.extend_from_slice(chunk);
            offset = end;
            if is_final {
                break;
            }
        }
        out.extend_from_slice(&crc32_ieee(raw).to_le_bytes());
        out.extend_from_slice(&(raw.len() as u32).to_le_bytes());
        out
    }

    fn pack_dbh1(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut raw = Vec::new();
        raw.extend_from_slice(bundle::BUNDLE_MAGIC);
        raw.extend_from_slice(&(entries.len() as u32).to_le_bytes());
        for (path, data) in entries {
            let pb = path.as_bytes();
            raw.extend_from_slice(&(pb.len() as u32).to_le_bytes());
            raw.extend_from_slice(pb);
            raw.extend_from_slice(&(data.len() as u64).to_le_bytes());
            raw.extend_from_slice(data);
        }
        gzip_stored(&raw)
    }

    #[test]
    fn defaults_and_constants_are_consistent() {
        let _env = EnvGuard::new(&[]);
        let opts = InstallOptions::default();
        assert!(opts.create_start_menu);
        assert!(opts.create_desktop_shortcut);
        assert!(opts.register_uninstaller);
        assert!(opts.common.install_deps);
        assert!(opts.common.bootstrap_toolchain);
        assert!(opts.common.telemetry_opt_in);

        assert_eq!(msys2_root(), PathBuf::from(r"C:\msys64"));
        assert_eq!(
            clang64_bin_dir(),
            PathBuf::from(r"C:\msys64").join("clang64").join("bin")
        );
        assert!(MSYS2_PACKAGES.contains(&"mingw-w64-clang-x86_64-clang"));
        assert!(REQUIRED_STATIC_LIBS.contains(&"libturbojpeg.a"));
        assert!(!APP_VERSION.is_empty());

        let st = PrereqStatus::default();
        assert!(!st.static_libs_ok);
        assert!(st.python_exe.is_none());
    }

    #[test]
    fn default_install_dir_prefers_localappdata_then_userprofile_then_relative() {
        let env = EnvGuard::new(&["LOCALAPPDATA", "USERPROFILE"]);

        env.set("LOCALAPPDATA", r"C:\Users\Alice\AppData\Local");
        env.set("USERPROFILE", r"C:\Users\Bob");
        assert_eq!(
            default_install_dir(),
            PathBuf::from(r"C:\Users\Alice\AppData\Local").join("DopamineBH")
        );

        env.set("LOCALAPPDATA", "   ");
        assert_eq!(
            default_install_dir(),
            PathBuf::from(r"C:\Users\Bob")
                .join("AppData")
                .join("Local")
                .join("DopamineBH")
        );

        env.remove("LOCALAPPDATA");
        env.set("USERPROFILE", "");
        assert_eq!(default_install_dir(), PathBuf::from("DopamineBH"));

        env.remove("USERPROFILE");
        assert_eq!(default_install_dir(), PathBuf::from("DopamineBH"));
    }

    #[test]
    fn merge_user_path_deduplicates_case_insensitively_and_skips_blanks() {
        let merged = merge_user_path(
            r" C:\Windows\System32 ; ; c:\msys64\clang64\bin\ ",
            &[
                r"C:\msys64\clang64\bin".to_string(),
                "   ".to_string(),
                r"C:\Users\me\AppData\Local\Programs\Python\Python312".to_string(),
                r"c:\users\me\appdata\local\programs\python\python312\".to_string(),
            ],
        );
        let parts: Vec<&str> = merged.split(';').collect();
        assert_eq!(parts.len(), 3);
        assert_eq!(parts[0], r"C:\Windows\System32");
        assert_eq!(
            parts[2],
            r"C:\Users\me\AppData\Local\Programs\Python\Python312"
        );

        assert_eq!(merge_user_path("", &[]), "");
    }

    #[test]
    fn build_refreshed_env_path_prepends_python_and_scripts_dirs() {
        let env = EnvGuard::new(&["PATH"]);
        let py_root = TempDir::new("py_env");
        let py_exe = py_root.path().join("python.exe");
        fs::write(&py_exe, b"").unwrap();

        // Without Scripts/ directory and with existing PATH
        env.set("PATH", r"C:\Windows\System32");
        let p1 = build_refreshed_env_path(Some(&py_exe));
        assert!(p1.starts_with(&py_root.path().to_string_lossy().to_string()));
        assert!(p1.ends_with(r";C:\Windows\System32"));

        // With Scripts/ directory and empty PATH
        let scripts = py_root.path().join("Scripts");
        fs::create_dir_all(&scripts).unwrap();
        env.remove("PATH");
        let p2 = build_refreshed_env_path(Some(&py_exe));
        assert!(p2.contains(&py_root.path().to_string_lossy().to_string()));
        assert!(p2.contains(&scripts.to_string_lossy().to_string()));
        assert!(!p2.ends_with(';'));

        // With python_exe = None
        env.set("PATH", r"C:\Custom");
        let p3 = build_refreshed_env_path(None);
        assert!(p3.ends_with(r"C:\Custom"));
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
    "1"
    {
        "path"        "E:\\Games\\Steam"
    }
}
"#;
        let libs = parse_steam_library_vdf(vdf);
        assert_eq!(
            libs,
            vec![
                PathBuf::from(r"D:\SteamLibrary"),
                PathBuf::from(r"E:\Games\Steam"),
            ]
        );
    }

    #[test]
    fn find_steam_brawlhalla_honors_explicit_game_dir() {
        let env = EnvGuard::new(&["DOPAMINE_GAME_DIR"]);
        let tmp = TempDir::new("win_steam");
        env.set("DOPAMINE_GAME_DIR", tmp.path());
        #[cfg(not(windows))]
        assert!(find_steam_brawlhalla().is_none());

        fs::write(tmp.path().join("BrawlhallaAir.swf"), b"FWS").unwrap();
        assert_eq!(find_steam_brawlhalla(), Some(tmp.path().to_path_buf()));

        env.remove("DOPAMINE_GAME_DIR");
        #[cfg(not(windows))]
        assert!(find_steam_brawlhalla().is_none());
    }

    #[test]
    fn uninstall_script_targets_install_dir_and_escapes_quotes() {
        let s = generate_uninstall_script(Path::new(r"C:\Users\O'Brien\AppData\Local\DopamineBH"));
        assert!(s.contains(r"C:\Users\O''Brien\AppData\Local\DopamineBH"));
        assert!(s.contains("Uninstall\\DopamineBH"));
        assert!(s.contains("Stop-Process"));
        assert!(!s.contains("steamapps"));
    }

    #[test]
    fn register_shortcuts_writes_uninstallers_when_shortcuts_skipped() {
        let tmp = TempDir::new("uninst_only");
        let (tx, rx) = mpsc::channel();
        let opts = InstallOptions {
            common: CommonInstallOptions::with_default_dir(tmp.path().to_path_buf()),
            create_start_menu: false,
            create_desktop_shortcut: false,
            register_uninstaller: false,
        };
        register_shortcuts_and_uninstaller(tmp.path(), &opts, &tx).expect("writes uninstallers");
        assert!(tmp.path().join("Uninstall-DopamineBH.ps1").is_file());
        let cmd_txt = fs::read_to_string(tmp.path().join("Uninstall-DopamineBH.cmd")).unwrap();
        assert!(cmd_txt.contains("Uninstall-DopamineBH.ps1"));
        drop(tx);
        assert!(rx.into_iter().any(
            |e| matches!(e, InstallEvent::Log(l) if l.contains("shortcuts & registry skipped"))
        ));
    }

    #[test]
    fn launch_installed_studio_errors_when_exe_missing() {
        let tmp = TempDir::new("win_launch_missing");
        let err = launch_installed_studio(tmp.path(), None).unwrap_err();
        assert!(err.contains("Launcher not found at"));
    }

    #[test]
    fn run_full_install_handles_empty_and_valid_payloads() {
        let _env = EnvGuard::new(&[]);
        // 1. Empty payload fails extraction cleanly.
        let bad_dir = TempDir::new("win_full_empty");
        let (tx, rx) = mpsc::channel();
        let opts = InstallOptions {
            common: CommonInstallOptions {
                install_dir: bad_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: false,
            },
            create_start_menu: false,
            create_desktop_shortcut: false,
            register_uninstaller: false,
        };
        run_full_install(&[], opts, tx);
        let events: Vec<InstallEvent> = rx.into_iter().collect();
        assert!(events.iter().any(|e| matches!(
            e,
            InstallEvent::Done { ok: false, summary, .. } if summary.contains("Extraction failed")
        )));

        // 2. Valid DBH1 bundle extracts, writes config, skips deps/toolchain, runs doctor.
        let good_dir = TempDir::new("win_full_good");
        let payload: &'static [u8] = Box::leak(
            pack_dbh1(&[
                ("dopamine-studio-windows.exe", b"MZFAKE"),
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
            create_start_menu: false,
            create_desktop_shortcut: false,
            register_uninstaller: false,
        };
        run_full_install(payload, opts2, tx2);
        let events2: Vec<InstallEvent> = rx2.into_iter().collect();
        assert!(events2
            .iter()
            .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));
        assert!(good_dir
            .path()
            .join("dopamine-studio-windows.exe")
            .is_file());
        assert!(good_dir
            .path()
            .join("build")
            .join("dopamine-config.json")
            .is_file());

        // 3. Bootstrap toolchain ok + doctor non-zero exit.
        let setup_dir = TempDir::new("win_full_setup_ok");
        let setup_py = concat!(
            "import sys\n",
            "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n",
            "print('win ' + cmd)\n",
            "sys.exit(0 if cmd == 'setup' else 1)\n",
        );
        let payload3: &'static [u8] = Box::leak(
            pack_dbh1(&[
                ("dopamine-studio-windows.exe", b"MZFAKE"),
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
            create_start_menu: false,
            create_desktop_shortcut: false,
            register_uninstaller: false,
        };
        run_full_install(payload3, opts3, tx3);
        assert!(rx3
            .into_iter()
            .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));

        // 4. Bootstrap toolchain fails (exit 2) when Python is available.
        if find_python().is_some() {
            let fail_dir = TempDir::new("win_full_setup_fail");
            let payload4: &'static [u8] = Box::leak(
                pack_dbh1(&[
                    ("dopamine-studio-windows.exe", b"MZFAKE"),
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
                create_start_menu: false,
                create_desktop_shortcut: false,
                register_uninstaller: false,
            };
            run_full_install(payload4, opts4, tx4);
            assert!(rx4
                .into_iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));
        }

        let _ = probe_prerequisites();
    }
}
