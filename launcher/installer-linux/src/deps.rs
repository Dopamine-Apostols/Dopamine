use crate::bundle;
use std::fs;
use std::io::{BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::Sender;
use std::thread;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LinuxDistro {
    Arch,
    Debian,
    Fedora,
    Unknown,
}

impl LinuxDistro {
    pub fn label(self) -> &'static str {
        match self {
            LinuxDistro::Arch => "Arch / CachyOS",
            LinuxDistro::Debian => "Debian / Ubuntu",
            LinuxDistro::Fedora => "Fedora / RHEL",
            LinuxDistro::Unknown => "Linux (Unsupported pkg manager)",
        }
    }

    pub fn pkg_manager(self) -> Option<&'static str> {
        match self {
            LinuxDistro::Arch => Some("pacman"),
            LinuxDistro::Debian => Some("apt-get"),
            LinuxDistro::Fedora => Some("dnf"),
            LinuxDistro::Unknown => None,
        }
    }
}

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub install_dir: PathBuf,
    pub install_deps: bool,
    pub with_wine: bool,
    pub bootstrap_toolchain: bool,
    pub create_app_menu: bool,
    pub create_desktop_shortcut: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            install_dir: default_install_dir(),
            install_deps: true,
            with_wine: true,
            bootstrap_toolchain: true,
            create_app_menu: true,
            create_desktop_shortcut: true,
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct PrereqStatus {
    pub distro: Option<LinuxDistro>,
    pub distro_name: String,
    pub python: Option<(PathBuf, String)>,
    pub compiler: Option<PathBuf>,
    pub pkg_config: Option<PathBuf>,
    pub missing_dev_libs: Vec<String>,
    pub wine_ready: bool,
    pub wine_missing: Vec<String>,
    pub gamemode: Option<PathBuf>,
    pub steam_brawlhalla: Option<PathBuf>,
}

impl PrereqStatus {
    pub fn resolved_distro(&self) -> LinuxDistro {
        self.distro.unwrap_or(LinuxDistro::Unknown)
    }

    pub fn core_deps_ready(&self) -> bool {
        self.python.is_some()
            && self.compiler.is_some()
            && self.pkg_config.is_some()
            && self.missing_dev_libs.is_empty()
    }
}

#[derive(Debug, Clone)]
pub enum InstallEvent {
    Step {
        current: u32,
        total: u32,
        label: String,
    },
    Log(String),
    Finished {
        ok: bool,
        summary: String,
        install_dir: PathBuf,
        python_exe: Option<PathBuf>,
        fallback_cmd: Option<String>,
    },
}

pub fn default_install_dir() -> PathBuf {
    if let Ok(xdg) = std::env::var("XDG_DATA_HOME") {
        let trimmed = xdg.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed).join("DopamineBH");
        }
    }
    if let Ok(home) = std::env::var("HOME") {
        let trimmed = home.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed)
                .join(".local")
                .join("share")
                .join("DopamineBH");
        }
    }
    PathBuf::from("DopamineBH")
}

fn unquote_os_release_value(raw: &str) -> String {
    let trimmed = raw.trim();
    if trimmed.len() >= 2
        && ((trimmed.starts_with('"') && trimmed.ends_with('"'))
            || (trimmed.starts_with('\'') && trimmed.ends_with('\'')))
    {
        trimmed[1..trimmed.len() - 1].to_string()
    } else {
        trimmed.to_string()
    }
}

pub fn parse_os_release(content: &str) -> (LinuxDistro, String) {
    let mut id = String::new();
    let mut id_like = String::new();
    let mut pretty = String::new();
    let mut name = String::new();

    for line in content.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let val = unquote_os_release_value(v);
        match k.trim() {
            "ID" => id = val.to_ascii_lowercase(),
            "ID_LIKE" => id_like = val.to_ascii_lowercase(),
            "PRETTY_NAME" => pretty = val,
            "NAME" => name = val,
            _ => {}
        }
    }

    let mut tokens: Vec<&str> = Vec::new();
    if !id.is_empty() {
        tokens.push(id.as_str());
    }
    tokens.extend(id_like.split_whitespace());

    let distro = if tokens.iter().any(|t| {
        matches!(
            *t,
            "arch" | "cachyos" | "endeavouros" | "manjaro" | "garuda" | "steamos" | "artix"
        )
    }) {
        LinuxDistro::Arch
    } else if tokens.iter().any(|t| {
        matches!(
            *t,
            "debian"
                | "ubuntu"
                | "linuxmint"
                | "pop"
                | "elementary"
                | "kali"
                | "zorin"
                | "neon"
                | "raspbian"
        )
    }) {
        LinuxDistro::Debian
    } else if tokens.iter().any(|t| {
        matches!(
            *t,
            "fedora" | "rhel" | "centos" | "rocky" | "almalinux" | "nobara" | "bazzite"
        )
    }) {
        LinuxDistro::Fedora
    } else {
        LinuxDistro::Unknown
    };

    let display_name = if !pretty.is_empty() {
        pretty
    } else if !name.is_empty() {
        name
    } else if !id.is_empty() {
        id
    } else {
        distro.label().to_string()
    };

    (distro, display_name)
}

pub fn detect_distro() -> (LinuxDistro, String) {
    let (mut distro, mut name) = fs::read_to_string("/etc/os-release")
        .map(|s| parse_os_release(&s))
        .unwrap_or((LinuxDistro::Unknown, "Linux".to_string()));

    if distro == LinuxDistro::Unknown {
        if find_in_path("pacman").is_some() {
            distro = LinuxDistro::Arch;
        } else if find_in_path("apt-get").is_some() {
            distro = LinuxDistro::Debian;
        } else if find_in_path("dnf").is_some() {
            distro = LinuxDistro::Fedora;
        }
        if name == "Linux" {
            name = distro.label().to_string();
        }
    }
    (distro, name)
}

pub fn distro_install_command(
    distro: LinuxDistro,
    with_wine: bool,
) -> Option<(String, Vec<String>, String)> {
    match distro {
        LinuxDistro::Arch => {
            let mut pkgs = vec![
                "clang",
                "gcc",
                "pkgconf",
                "python",
                "git",
                "sdl2",
                "libglvnd",
                "libpng",
                "libjpeg-turbo",
                "libuv",
                "zlib",
                "libxkbcommon",
                "openssl",
                "fontconfig",
                "libxcb",
                "ttf-dejavu",
            ];
            if with_wine {
                pkgs.push("wine");
            }
            let mut args = vec![
                "-S".to_string(),
                "--needed".to_string(),
                "--noconfirm".to_string(),
            ];
            args.extend(pkgs.iter().map(|s| s.to_string()));
            let human = format!("sudo pacman -S --needed --noconfirm {}", pkgs.join(" "));
            Some(("pacman".to_string(), args, human))
        }
        LinuxDistro::Debian => {
            let mut pkgs = vec![
                "clang",
                "gcc",
                "g++",
                "pkg-config",
                "python3",
                "git",
                "libsdl2-dev",
                "libgl-dev",
                "libpng-dev",
                "libturbojpeg0-dev",
                "libuv1-dev",
                "zlib1g-dev",
                "libxcb-render0-dev",
                "libxcb-shape0-dev",
                "libxcb-xfixes0-dev",
                "libxkbcommon-dev",
                "libssl-dev",
                "libfontconfig1-dev",
                "fonts-dejavu-core",
            ];
            if with_wine {
                pkgs.extend(["wine", "wine64-tools"]);
            }
            let pkg_str = pkgs.join(" ");
            let script = format!("apt-get update && apt-get install -y {pkg_str}");
            let human = format!("sudo apt-get update && sudo apt-get install -y {pkg_str}");
            Some((
                "sh".to_string(),
                vec!["-c".to_string(), script],
                human,
            ))
        }
        LinuxDistro::Fedora => {
            let mut pkgs = vec![
                "clang",
                "gcc",
                "gcc-c++",
                "pkgconf-pkg-config",
                "python3",
                "git",
                "SDL2-devel",
                "mesa-libGL-devel",
                "libpng-devel",
                "turbojpeg-devel",
                "libuv-devel",
                "zlib-devel",
                "libxcb-devel",
                "libxkbcommon-devel",
                "openssl-devel",
                "fontconfig-devel",
                "dejavu-sans-fonts",
            ];
            if with_wine {
                pkgs.extend(["wine", "wine-devel"]);
            }
            let mut args = vec!["install".to_string(), "-y".to_string()];
            args.extend(pkgs.iter().map(|s| s.to_string()));
            let human = format!("sudo dnf install -y {}", pkgs.join(" "));
            Some(("dnf".to_string(), args, human))
        }
        LinuxDistro::Unknown => None,
    }
}

fn find_in_path(name: &str) -> Option<PathBuf> {
    if let Some(path_var) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&path_var) {
            let cand = dir.join(name);
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    for fallback_dir in ["/usr/bin", "/usr/local/bin", "/bin"] {
        let cand = Path::new(fallback_dir).join(name);
        if cand.is_file() {
            return Some(cand);
        }
    }
    None
}

fn check_python_candidate(exe: &Path) -> Option<String> {
    if !exe.is_file() {
        return None;
    }
    let out = Command::new(exe)
        .args([
            "-c",
            "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}'); sys.exit(0 if sys.version_info >= (3, 11) else 1)",
        ])
        .stdin(Stdio::null())
        .output()
        .ok()?;
    if out.status.success() {
        Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
    } else {
        None
    }
}

pub fn probe_python() -> Option<(PathBuf, String)> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let t = explicit.trim();
        if !t.is_empty() {
            candidates.push(PathBuf::from(t));
        }
    }
    if let Some(p) = find_in_path("python3") {
        candidates.push(p);
    }
    for p in ["/usr/bin/python3", "/usr/local/bin/python3"] {
        candidates.push(PathBuf::from(p));
    }
    for cand in candidates {
        if let Some(ver) = check_python_candidate(&cand) {
            return Some((cand, ver));
        }
    }
    None
}

fn pkg_config_exists(pkg_config: &Path, name: &str) -> bool {
    Command::new(pkg_config)
        .args(["--exists", name])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn probe_missing_dev_libs(pkg_config: Option<&Path>) -> Vec<String> {
    const CHECKS: &[(&str, &[&str], &[&str])] = &[
        ("sdl2", &["sdl2"], &["/usr/include/SDL2/SDL.h"]),
        ("gl", &["gl", "opengl"], &["/usr/include/GL/gl.h"]),
        ("libpng", &["libpng"], &["/usr/include/png.h"]),
        ("libturbojpeg", &["libturbojpeg"], &["/usr/include/turbojpeg.h"]),
        ("libuv", &["libuv"], &["/usr/include/uv.h"]),
        ("zlib", &["zlib"], &["/usr/include/zlib.h"]),
    ];

    let mut missing = Vec::new();
    for (label, pc_names, headers) in CHECKS {
        let pc_ok = pkg_config
            .map(|pc| pc_names.iter().any(|n| pkg_config_exists(pc, n)))
            .unwrap_or(false);
        let hdr_ok = headers.iter().any(|h| Path::new(h).is_file());
        if !pc_ok && !hdr_ok {
            missing.push((*label).to_string());
        }
    }
    missing
}

pub fn parse_steam_library_vdf(content: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    for line in content.lines() {
        let mut quoted: Vec<String> = Vec::new();
        let mut chars = line.chars().peekable();
        while let Some(c) = chars.next() {
            if c == '"' {
                let mut buf = String::new();
                while let Some(nc) = chars.next() {
                    if nc == '\\' {
                        if let Some(esc) = chars.next() {
                            buf.push(esc);
                        }
                    } else if nc == '"' {
                        break;
                    } else {
                        buf.push(nc);
                    }
                }
                quoted.push(buf);
            }
        }
        if quoted.len() >= 2 && quoted[0].eq_ignore_ascii_case("path") {
            let p = PathBuf::from(&quoted[1]);
            if !paths.contains(&p) {
                paths.push(p);
            }
        }
    }
    paths
}

pub fn probe_steam_brawlhalla() -> Option<PathBuf> {
    let mut roots: Vec<PathBuf> = Vec::new();
    if let Ok(home) = std::env::var("HOME") {
        let h = PathBuf::from(home);
        roots.push(h.join(".steam").join("steam"));
        roots.push(h.join(".local").join("share").join("Steam"));
        roots.push(
            h.join(".var")
                .join("app")
                .join("com.valvesoftware.Steam")
                .join(".local")
                .join("share")
                .join("Steam"),
        );
    }

    let mut libs: Vec<PathBuf> = Vec::new();
    for root in &roots {
        if !libs.contains(root) {
            libs.push(root.clone());
        }
        let vdf = root.join("steamapps").join("libraryfolders.vdf");
        if let Ok(text) = fs::read_to_string(&vdf) {
            for lib in parse_steam_library_vdf(&text) {
                if !libs.contains(&lib) {
                    libs.push(lib);
                }
            }
        }
    }

    for lib in libs {
        let game = lib.join("steamapps").join("common").join("Brawlhalla");
        if game.join("BrawlhallaAir.swf").is_file() {
            return Some(game);
        }
    }
    None
}

pub fn probe_prerequisites() -> PrereqStatus {
    let (distro, distro_name) = detect_distro();
    let python = probe_python();
    let compiler = find_in_path("clang").or_else(|| find_in_path("gcc"));
    let pkg_config = find_in_path("pkg-config");
    let missing_dev_libs = probe_missing_dev_libs(pkg_config.as_deref());

    let mut wine_missing = Vec::new();
    for tool in ["wine", "winegcc", "winebuild"] {
        if find_in_path(tool).is_none() {
            wine_missing.push(tool.to_string());
        }
    }
    let wine_ready = wine_missing.is_empty();
    let gamemode = find_in_path("gamemoderun");
    let steam_brawlhalla = probe_steam_brawlhalla();

    PrereqStatus {
        distro: Some(distro),
        distro_name,
        python,
        compiler,
        pkg_config,
        missing_dev_libs,
        wine_ready,
        wine_missing,
        gamemode,
        steam_brawlhalla,
    }
}

fn read_lossy_lines<R: Read, F: FnMut(String)>(reader: R, mut on_line: F) {
    use std::io::BufRead;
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

fn run_streamed(
    program: &Path,
    args: &[String],
    cwd: Option<&Path>,
    extra_env: &[(&str, String)],
    tx: &Sender<InstallEvent>,
) -> Result<i32, String> {
    let mut cmd = Command::new(program);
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

    let _ = tx.send(InstallEvent::Log(format!(
        "$ {} {}",
        program.display(),
        args.join(" ")
    )));

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Failed to spawn {}: {e}", program.display()))?;

    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let tx_err = tx.clone();

    let err_thread = stderr.map(|se| {
        thread::spawn(move || {
            read_lossy_lines(se, |line| {
                let _ = tx_err.send(InstallEvent::Log(format!("[err] {line}")));
            });
        })
    });

    if let Some(so) = stdout {
        read_lossy_lines(so, |line| {
            let _ = tx.send(InstallEvent::Log(line));
        });
    }

    if let Some(t) = err_thread {
        let _ = t.join();
    }

    let status = child
        .wait()
        .map_err(|e| format!("Wait failed for {}: {e}", program.display()))?;
    Ok(status.code().unwrap_or(-1))
}

#[cfg(unix)]
fn is_root() -> bool {
    Command::new("id")
        .arg("-u")
        .stdin(Stdio::null())
        .output()
        .ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim() == "0")
        .unwrap_or(false)
}

#[cfg(not(unix))]
fn is_root() -> bool {
    false
}

fn install_system_deps(
    distro: LinuxDistro,
    with_wine: bool,
    gui_mode: bool,
    tx: &Sender<InstallEvent>,
) -> Result<(), (String, Option<String>)> {
    let Some((prog, prog_args, human_cmd)) = distro_install_command(distro, with_wine) else {
        return Err((
            "Automatic dependency installation is not supported for this Linux distro. Install Python 3.11+, clang/gcc, pkg-config, SDL2, OpenGL, libpng, libturbojpeg, libuv, and zlib using your package manager.".to_string(),
            None,
        ));
    };

    let (exec_path, exec_args): (PathBuf, Vec<String>) = if is_root() {
        let p = find_in_path(&prog).unwrap_or_else(|| PathBuf::from(&prog));
        (p, prog_args)
    } else if gui_mode {
        if let Some(pkexec) = find_in_path("pkexec") {
            let mut full = vec![prog];
            full.extend(prog_args);
            (pkexec, full)
        } else {
            return Err((
                format!(
                    "pkexec was not found for graphical elevation. Run this command in a terminal:\n  {human_cmd}"
                ),
                Some(human_cmd),
            ));
        }
    } else if let Some(sudo) = find_in_path("sudo") {
        let mut full = vec![prog];
        full.extend(prog_args);
        (sudo, full)
    } else if let Some(pkexec) = find_in_path("pkexec") {
        let mut full = vec![prog];
        full.extend(prog_args);
        (pkexec, full)
    } else {
        return Err((
            format!(
                "Neither sudo nor pkexec was found. Run this command as root:\n  {human_cmd}"
            ),
            Some(human_cmd),
        ));
    };

    let code = run_streamed(&exec_path, &exec_args, None, &[], tx)
        .map_err(|e| (format!("{e}\nManual command:\n  {human_cmd}"), Some(human_cmd.clone())))?;
    if code != 0 {
        return Err((
            format!(
                "Package manager exited with code {code} (cancelled or failed). Run manually:\n  {human_cmd}"
            ),
            Some(human_cmd),
        ));
    }
    Ok(())
}

fn escape_desktop_exec(path: &Path) -> String {
    let raw = path.to_string_lossy();
    let escaped = raw
        .replace('\\', "\\\\")
        .replace('"', "\\\"")
        .replace('$', "\\$")
        .replace('`', "\\`");
    format!("\"{escaped}\"")
}

pub fn generate_desktop_entry(install_dir: &Path) -> String {
    let dir_posix = install_dir.to_string_lossy().replace('\\', "/");
    let studio_bin = format!("{}/dopamine-studio-linux", dir_posix.trim_end_matches('/'));
    format!(
        "[Desktop Entry]\n\
Version=1.0\n\
Type=Application\n\
Name=DopamineBH Studio\n\
Comment=Native high-performance client launcher for Brawlhalla\n\
Exec={}\n\
Path={}\n\
Terminal=false\n\
Categories=Game;Utility;\n\
StartupNotify=true\n\
StartupWMClass=dopamine-studio-linux\n",
        escape_desktop_exec(Path::new(&studio_bin)),
        dir_posix
    )
}

fn shell_single_quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\"'\"'"))
}

pub fn generate_uninstall_script(
    install_dir: &Path,
    bin_link: &Path,
    app_desktop: &Path,
    user_desktop: &Path,
) -> String {
    let q_install = shell_single_quote(&install_dir.to_string_lossy());
    let q_bin = shell_single_quote(&bin_link.to_string_lossy());
    let q_app = shell_single_quote(&app_desktop.to_string_lossy());
    let q_desk = shell_single_quote(&user_desktop.to_string_lossy());
    let apps_dir = app_desktop
        .parent()
        .map(|p| shell_single_quote(&p.to_string_lossy()))
        .unwrap_or_else(|| "''".to_string());

    format!(
        "#!/usr/bin/env bash\n\
set -euo pipefail\n\
\n\
INSTALL_DIR={q_install}\n\
BIN_LINK={q_bin}\n\
APP_DESKTOP={q_app}\n\
USER_DESKTOP={q_desk}\n\
APPS_DIR={apps_dir}\n\
\n\
echo \"Uninstalling DopamineBH Studio from $INSTALL_DIR...\"\n\
rm -f \"$BIN_LINK\" \"$APP_DESKTOP\" \"$USER_DESKTOP\"\n\
if command -v update-desktop-database >/dev/null 2>&1 && [ -d \"$APPS_DIR\" ]; then\n\
    update-desktop-database \"$APPS_DIR\" >/dev/null 2>&1 || true\n\
fi\n\
if [ -d \"$INSTALL_DIR\" ] && [ -f \"$INSTALL_DIR/dopamine.py\" ]; then\n\
    rm -rf \"$INSTALL_DIR\"\n\
fi\n\
echo \"DopamineBH Studio removed. Your Steam Brawlhalla installation was not modified.\"\n"
    )
}

fn resolve_home_dir() -> PathBuf {
    std::env::var("HOME")
        .ok()
        .filter(|s| !s.trim().is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
}

fn resolve_desktop_dir(home: &Path) -> PathBuf {
    if let Ok(xdg_desk) = std::env::var("XDG_DESKTOP_DIR") {
        let t = xdg_desk.trim();
        if !t.is_empty() {
            return PathBuf::from(t);
        }
    }
    let user_dirs = home.join(".config").join("user-dirs.dirs");
    if let Ok(content) = fs::read_to_string(&user_dirs) {
        for line in content.lines() {
            let line = line.trim();
            if let Some(rest) = line.strip_prefix("XDG_DESKTOP_DIR=") {
                let unquoted = unquote_os_release_value(rest);
                if let Some(rel) = unquoted.strip_prefix("$HOME/") {
                    return home.join(rel);
                }
                if !unquoted.is_empty() {
                    return PathBuf::from(unquoted);
                }
            }
        }
    }
    home.join("Desktop")
}

#[cfg(unix)]
fn set_mode_0755(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;
    fs::set_permissions(path, fs::Permissions::from_mode(0o755))
        .map_err(|e| format!("chmod 0755 {} failed: {e}", path.display()))
}

#[cfg(not(unix))]
fn set_mode_0755(_path: &Path) -> Result<(), String> {
    Ok(())
}

#[cfg(unix)]
fn create_symlink_force(target: &Path, link: &Path) -> Result<(), String> {
    if link.symlink_metadata().is_ok() {
        fs::remove_file(link)
            .map_err(|e| format!("Failed to replace {}: {e}", link.display()))?;
    }
    std::os::unix::fs::symlink(target, link)
        .map_err(|e| format!("Failed to symlink {} -> {}: {e}", link.display(), target.display()))
}

#[cfg(not(unix))]
fn create_symlink_force(_target: &Path, _link: &Path) -> Result<(), String> {
    Ok(())
}

fn create_desktop_integration(
    install_dir: &Path,
    opts: &InstallOptions,
    tx: &Sender<InstallEvent>,
) -> Result<(), String> {
    let home = resolve_home_dir();
    let bin_link = home.join(".local").join("bin").join("dopamine-studio");
    let apps_dir = home.join(".local").join("share").join("applications");
    let app_desktop = apps_dir.join("dopamine-studio.desktop");
    let desktop_dir = resolve_desktop_dir(&home);
    let user_desktop = desktop_dir.join("DopamineBH Studio.desktop");

    // Always write the self-contained uninstaller inside the install directory.
    let uninstaller = install_dir.join("uninstall-dopaminebh.sh");
    let script = generate_uninstall_script(install_dir, &bin_link, &app_desktop, &user_desktop);
    fs::write(&uninstaller, script)
        .map_err(|e| format!("Failed to write {}: {e}", uninstaller.display()))?;
    set_mode_0755(&uninstaller)?;
    let _ = tx.send(InstallEvent::Log(format!(
        "Wrote uninstaller: {}",
        uninstaller.display()
    )));

    let desktop_content = generate_desktop_entry(install_dir);

    if opts.create_app_menu {
        if let Some(bin_dir) = bin_link.parent() {
            fs::create_dir_all(bin_dir)
                .map_err(|e| format!("Failed to create {}: {e}", bin_dir.display()))?;
        }
        let studio_bin = install_dir.join("dopamine-studio-linux");
        create_symlink_force(&studio_bin, &bin_link)?;
        let _ = tx.send(InstallEvent::Log(format!(
            "Created CLI symlink: {} -> {}",
            bin_link.display(),
            studio_bin.display()
        )));

        fs::create_dir_all(&apps_dir)
            .map_err(|e| format!("Failed to create {}: {e}", apps_dir.display()))?;
        fs::write(&app_desktop, &desktop_content)
            .map_err(|e| format!("Failed to write {}: {e}", app_desktop.display()))?;
        let _ = tx.send(InstallEvent::Log(format!(
            "Created application entry: {}",
            app_desktop.display()
        )));

        if let Some(upd) = find_in_path("update-desktop-database") {
            let _ = Command::new(upd)
                .arg(&apps_dir)
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
    }

    if opts.create_desktop_shortcut {
        if desktop_dir.is_dir() {
            fs::write(&user_desktop, &desktop_content)
                .map_err(|e| format!("Failed to write {}: {e}", user_desktop.display()))?;
            set_mode_0755(&user_desktop)?;
            let _ = tx.send(InstallEvent::Log(format!(
                "Created Desktop shortcut: {}",
                user_desktop.display()
            )));
        } else {
            let _ = tx.send(InstallEvent::Log(format!(
                "Desktop directory {} not present; skipped Desktop shortcut.",
                desktop_dir.display()
            )));
        }
    }

    Ok(())
}

fn absolutize_install_dir(dir: &Path) -> PathBuf {
    if dir.is_absolute() {
        dir.to_path_buf()
    } else if let Ok(cwd) = std::env::current_dir() {
        cwd.join(dir)
    } else {
        dir.to_path_buf()
    }
}

pub fn run_full_install(
    payload: &[u8],
    mut opts: InstallOptions,
    gui_mode: bool,
    tx: Sender<InstallEvent>,
) {
    opts.install_dir = absolutize_install_dir(&opts.install_dir);
    let total = 6u32;
    let fail = |install_dir: &Path, msg: String, py: Option<PathBuf>, fallback_cmd: Option<String>| {
        let _ = tx.send(InstallEvent::Log(format!("ERROR: {msg}")));
        let _ = tx.send(InstallEvent::Finished {
            ok: false,
            summary: msg,
            install_dir: install_dir.to_path_buf(),
            python_exe: py,
            fallback_cmd,
        });
    };

    // Step 1: Extract embedded open-source payload + dopamine-studio-linux
    let _ = tx.send(InstallEvent::Step {
        current: 1,
        total,
        label: "Extracting DopamineBH Studio & pipeline".to_string(),
    });
    match bundle::extract_bundle(payload, &opts.install_dir, |i, n, rel| {
        if i == 1 || i == n || i % 25 == 0 {
            let _ = tx.send(InstallEvent::Log(format!("  [{i}/{n}] {rel}")));
        }
    }) {
        Ok(stats) => {
            if let Ok(canon) = fs::canonicalize(&opts.install_dir) {
                opts.install_dir = canon;
            }
            let _ = tx.send(InstallEvent::Log(format!(
                "Extracted {} files ({:.2} MB) into {}",
                stats.files,
                stats.bytes as f64 / (1024.0 * 1024.0),
                opts.install_dir.display()
            )));
        }
        Err(e) => {
            fail(&opts.install_dir, e, None, None);
            return;
        }
    }

    // Step 2: Check & install Linux system dependencies
    let _ = tx.send(InstallEvent::Step {
        current: 2,
        total,
        label: "Checking Linux build & runtime dependencies".to_string(),
    });
    let mut prereqs = probe_prerequisites();
    let need_core = !prereqs.core_deps_ready();
    let need_wine = opts.with_wine && !prereqs.wine_ready;

    if opts.install_deps && (need_core || need_wine) {
        let _ = tx.send(InstallEvent::Log(format!(
            "Installing missing packages via {} (distro: {})...",
            prereqs.resolved_distro().pkg_manager().unwrap_or("none"),
            prereqs.distro_name
        )));
        if let Err((err_msg, fallback)) =
            install_system_deps(prereqs.resolved_distro(), opts.with_wine, gui_mode, &tx)
        {
            if need_core {
                fail(
                    &opts.install_dir,
                    err_msg,
                    prereqs.python.map(|(p, _)| p),
                    fallback,
                );
                return;
            }
            let _ = tx.send(InstallEvent::Log(format!(
                "Warning (optional Wine audio): {err_msg}"
            )));
        }
        prereqs = probe_prerequisites();
    } else if !opts.install_deps {
        let _ = tx.send(InstallEvent::Log(
            "Skipped system package installation (--skip-deps).".to_string(),
        ));
    } else {
        let _ = tx.send(InstallEvent::Log(
            "All required Linux build dependencies are already installed.".to_string(),
        ));
    }

    let python_exe = prereqs.python.as_ref().map(|(p, _)| p.clone());
    if let Some((ref py, ref ver)) = prereqs.python {
        let _ = tx.send(InstallEvent::Log(format!(
            "Python {ver} ready: {}",
            py.display()
        )));
    } else {
        let _ = tx.send(InstallEvent::Log(
            "Warning: Python 3.11+ not found; toolchain bootstrap & verification skipped."
                .to_string(),
        ));
    }
    if !prereqs.missing_dev_libs.is_empty() {
        let _ = tx.send(InstallEvent::Log(format!(
            "Warning: missing dev headers/libs: {}",
            prereqs.missing_dev_libs.join(", ")
        )));
    }

    // Step 3: Bootstrap portable .tools/ toolchain
    let _ = tx.send(InstallEvent::Step {
        current: 3,
        total,
        label: "Bootstrapping portable Haxe / HashLink / Heaps / JRE / FFDec".to_string(),
    });
    if opts.bootstrap_toolchain {
        let Some(ref py) = python_exe else {
            let fallback = distro_install_command(prereqs.resolved_distro(), opts.with_wine)
                .map(|(_, _, h)| h);
            fail(
                &opts.install_dir,
                "Python 3.11+ is required to bootstrap the portable toolchain (`dopamine.py setup`)."
                    .to_string(),
                None,
                fallback,
            );
            return;
        };
        let extra_env = vec![
            ("PYTHONUTF8", "1".to_string()),
            ("PYTHONIOENCODING", "utf-8:replace".to_string()),
        ];
        match run_streamed(
            py,
            &[
                "-u".to_string(),
                opts.install_dir
                    .join("dopamine.py")
                    .to_string_lossy()
                    .to_string(),
                "setup".to_string(),
            ],
            Some(&opts.install_dir),
            &extra_env,
            &tx,
        ) {
            Ok(0) => {}
            Ok(code) => {
                fail(
                    &opts.install_dir,
                    format!("`dopamine.py setup` failed with exit code {code}"),
                    python_exe,
                    None,
                );
                return;
            }
            Err(e) => {
                fail(&opts.install_dir, e, python_exe, None);
                return;
            }
        }
    } else {
        let _ = tx.send(InstallEvent::Log(
            "Skipped portable toolchain bootstrap (--skip-toolchain).".to_string(),
        ));
    }

    // Step 4: Desktop integration, CLI symlink & uninstaller
    let _ = tx.send(InstallEvent::Step {
        current: 4,
        total,
        label: "Creating desktop entries, symlink & uninstaller".to_string(),
    });
    if let Err(e) = create_desktop_integration(&opts.install_dir, &opts, &tx) {
        let _ = tx.send(InstallEvent::Log(format!(
            "Warning: desktop integration partially failed: {e}"
        )));
    }

    // Step 5: Verify installation via `dopamine.py doctor`
    let _ = tx.send(InstallEvent::Step {
        current: 5,
        total,
        label: "Verifying installation (dopamine.py doctor)".to_string(),
    });
    if let Some(ref py) = python_exe {
        let extra_env = vec![
            ("PYTHONUTF8", "1".to_string()),
            ("PYTHONIOENCODING", "utf-8:replace".to_string()),
        ];
        match run_streamed(
            py,
            &[
                "-u".to_string(),
                opts.install_dir
                    .join("dopamine.py")
                    .to_string_lossy()
                    .to_string(),
                "doctor".to_string(),
            ],
            Some(&opts.install_dir),
            &extra_env,
            &tx,
        ) {
            Ok(0) => {}
            Ok(code) => {
                let _ = tx.send(InstallEvent::Log(format!(
                    "Note: `dopamine.py doctor` exited with code {code} (check Steam install / toolchain logs above)."
                )));
            }
            Err(e) => {
                let _ = tx.send(InstallEvent::Log(format!("Warning: doctor failed: {e}")));
            }
        }
    }

    // Step 6: Done
    let _ = tx.send(InstallEvent::Step {
        current: 6,
        total,
        label: "Installation complete".to_string(),
    });
    let _ = tx.send(InstallEvent::Finished {
        ok: true,
        summary: format!(
            "DopamineBH Studio installed to {}",
            opts.install_dir.display()
        ),
        install_dir: opts.install_dir,
        python_exe,
        fallback_cmd: None,
    });
}

pub fn launch_installed_studio(
    install_dir: &Path,
    python_exe: Option<&Path>,
) -> Result<(), String> {
    let studio = install_dir.join("dopamine-studio-linux");
    if !studio.is_file() {
        return Err(format!("Studio binary not found at {}", studio.display()));
    }
    let mut cmd = Command::new(&studio);
    cmd.current_dir(install_dir);
    if let Some(py) = python_exe {
        cmd.env("DOPAMINE_PYTHON", py);
    }
    cmd.spawn()
        .map(|_| ())
        .map_err(|e| format!("Failed to launch {}: {e}", studio.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_os_release_detects_supported_families() {
        let cachy = "NAME=\"CachyOS Linux\"\nPRETTY_NAME=\"CachyOS\"\nID=cachyos\nID_LIKE=arch\n";
        assert_eq!(
            parse_os_release(cachy),
            (LinuxDistro::Arch, "CachyOS".to_string())
        );

        let arch = "NAME=\"Arch Linux\"\nID=arch\n";
        assert_eq!(
            parse_os_release(arch),
            (LinuxDistro::Arch, "Arch Linux".to_string())
        );

        let ubuntu = "PRETTY_NAME=\"Ubuntu 24.04.1 LTS\"\nID=ubuntu\nID_LIKE=debian\n";
        assert_eq!(
            parse_os_release(ubuntu),
            (LinuxDistro::Debian, "Ubuntu 24.04.1 LTS".to_string())
        );

        let fedora = "PRETTY_NAME=\"Fedora Linux 41 (Workstation Edition)\"\nID=fedora\n";
        assert_eq!(
            parse_os_release(fedora),
            (
                LinuxDistro::Fedora,
                "Fedora Linux 41 (Workstation Edition)".to_string()
            )
        );

        let unknown = "PRETTY_NAME=\"CustomOS 1.0\"\nID=customos\n";
        assert_eq!(
            parse_os_release(unknown),
            (LinuxDistro::Unknown, "CustomOS 1.0".to_string())
        );
    }

    #[test]
    fn distro_install_command_matches_readme_packages() {
        let (prog, args, human) = distro_install_command(LinuxDistro::Arch, true).unwrap();
        assert_eq!(prog, "pacman");
        assert!(args.contains(&"sdl2".to_string()));
        assert!(args.contains(&"libjpeg-turbo".to_string()));
        assert!(args.contains(&"wine".to_string()));
        assert!(human.starts_with("sudo pacman -S --needed --noconfirm"));

        let (_, args_no_wine, _) = distro_install_command(LinuxDistro::Arch, false).unwrap();
        assert!(!args_no_wine.contains(&"wine".to_string()));

        let (deb_prog, deb_args, deb_human) =
            distro_install_command(LinuxDistro::Debian, true).unwrap();
        assert_eq!(deb_prog, "sh");
        assert!(deb_args[1].contains("apt-get update && apt-get install -y"));
        assert!(deb_args[1].contains("libturbojpeg0-dev"));
        assert!(deb_args[1].contains("wine64-tools"));
        assert!(deb_human.contains("libsdl2-dev"));

        let (fed_prog, fed_args, _) = distro_install_command(LinuxDistro::Fedora, true).unwrap();
        assert_eq!(fed_prog, "dnf");
        assert!(fed_args.contains(&"SDL2-devel".to_string()));
        assert!(fed_args.contains(&"turbojpeg-devel".to_string()));
        assert!(fed_args.contains(&"wine-devel".to_string()));

        assert!(distro_install_command(LinuxDistro::Unknown, false).is_none());
    }

    #[test]
    fn parse_steam_library_vdf_extracts_linux_paths() {
        let vdf = r#"
"libraryfolders"
{
    "0"
    {
        "path"      "/home/user/.local/share/Steam"
    }
    "1"
    {
        "path"      "/mnt/games/SteamLibrary"
    }
}
"#;
        let libs = parse_steam_library_vdf(vdf);
        assert_eq!(
            libs,
            vec![
                PathBuf::from("/home/user/.local/share/Steam"),
                PathBuf::from("/mnt/games/SteamLibrary"),
            ]
        );
    }

    #[test]
    fn generates_valid_desktop_entry_and_uninstaller() {
        let install = Path::new("/home/alice/.local/share/DopamineBH");
        let desktop = generate_desktop_entry(install);
        assert!(desktop.contains("[Desktop Entry]"));
        assert!(desktop.contains("Name=DopamineBH Studio"));
        assert!(desktop.contains("Exec=\"/home/alice/.local/share/DopamineBH/dopamine-studio-linux\""));
        assert!(desktop.contains("Path=/home/alice/.local/share/DopamineBH"));
        assert!(desktop.contains("Categories=Game;Utility;"));
        assert!(desktop.contains("StartupWMClass=dopamine-studio-linux"));

        let uninstall = generate_uninstall_script(
            install,
            Path::new("/home/alice/.local/bin/dopamine-studio"),
            Path::new("/home/alice/.local/share/applications/dopamine-studio.desktop"),
            Path::new("/home/alice/Desktop/DopamineBH Studio.desktop"),
        );
        assert!(uninstall.starts_with("#!/usr/bin/env bash"));
        assert!(uninstall.contains("rm -f \"$BIN_LINK\" \"$APP_DESKTOP\" \"$USER_DESKTOP\""));
        assert!(uninstall.contains("if [ -d \"$INSTALL_DIR\" ] && [ -f \"$INSTALL_DIR/dopamine.py\" ]"));
    }
}
