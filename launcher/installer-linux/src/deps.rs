use dopamine_launcher_core::bundle;
use dopamine_launcher_core::installer::{emit_log, emit_step, CommonInstallOptions, InstallEvent};
#[cfg(test)]
use dopamine_launcher_core::linux_deps::parse_os_release;
pub use dopamine_launcher_core::linux_deps::{detect_distro, LinuxDistro};
use dopamine_launcher_core::linux_deps::{
    find_linux_bin as find_in_path, linuxbrew_roots, probe_missing_dev_libs,
    unquote_os_release_value,
};
use dopamine_launcher_core::updater::set_executable_0755;
use dopamine_launcher_core::{find_python, parse_steam_library_vdf, run_streamed};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::Sender;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Clone)]
pub struct InstallOptions {
    pub common: CommonInstallOptions,
    pub with_wine: bool,
    pub create_app_menu: bool,
    pub create_desktop_shortcut: bool,
}

impl Default for InstallOptions {
    fn default() -> Self {
        Self {
            common: CommonInstallOptions::with_default_dir(default_install_dir()),
            with_wine: true,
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
            Some(("sh".to_string(), vec!["-c".to_string(), script], human))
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
        LinuxDistro::FedoraAtomic => {
            let mut pkgs = vec!["sdl2-compat", "libpng", "jpeg-turbo", "libuv"];
            if with_wine {
                pkgs.push("mingw-w64");
            }
            let mut args = vec!["install".to_string()];
            args.extend(pkgs.iter().map(|s| s.to_string()));
            let human = format!("brew install {}", pkgs.join(" "));
            Some(("brew".to_string(), args, human))
        }
        LinuxDistro::Unknown => None,
    }
}

fn has_proton_wine() -> bool {
    let mut roots: Vec<PathBuf> = Vec::new();
    if let Ok(home) = std::env::var("HOME") {
        let h = PathBuf::from(home);
        roots.push(h.join(".local/share/Steam"));
        roots.push(h.join(".steam/steam"));
        roots.push(h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"));
    }
    for root in roots {
        for sub in ["compatibilitytools.d", "steamapps/common"] {
            let dir = root.join(sub);
            let Ok(rd) = fs::read_dir(&dir) else {
                continue;
            };
            for entry in rd.flatten() {
                let p = entry.path();
                if sub == "steamapps/common"
                    && !entry.file_name().to_string_lossy().starts_with("Proton")
                {
                    continue;
                }
                if p.join("files/bin/wine").is_file() || p.join("dist/bin/wine").is_file() {
                    return true;
                }
            }
        }
    }
    false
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
    let python = find_python();
    let compiler = find_in_path("clang").or_else(|| find_in_path("gcc"));
    let pkg_config = find_in_path("pkg-config").or_else(|| find_in_path("pkgconf"));
    let missing_dev_libs = probe_missing_dev_libs(pkg_config.as_deref());

    let has_wine_runtime =
        find_in_path("wine").is_some() || find_in_path("wine64").is_some() || has_proton_wine();
    let has_winelib = find_in_path("winegcc").is_some() && find_in_path("winebuild").is_some();
    let has_mingw = find_in_path("x86_64-w64-mingw32-gcc").is_some();

    let mut wine_missing = Vec::new();
    let wine_ready = if has_wine_runtime && (has_winelib || has_mingw) {
        true
    } else if distro == LinuxDistro::FedoraAtomic {
        if !has_mingw {
            wine_missing.push("x86_64-w64-mingw32-gcc (mingw-w64)".to_string());
        }
        if !has_wine_runtime {
            wine_missing.push("Proton/wine".to_string());
        }
        false
    } else {
        for tool in ["wine", "winegcc", "winebuild"] {
            if find_in_path(tool).is_none() {
                wine_missing.push(tool.to_string());
            }
        }
        false
    };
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

fn run_cmd_logged(
    program: &Path,
    args: &[String],
    cwd: Option<&Path>,
    extra_env: &[(&str, String)],
    tx: &Sender<InstallEvent>,
) -> Result<i32, String> {
    let mut cmd = Command::new(program);
    cmd.args(args);
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    for (k, v) in extra_env {
        cmd.env(k, v);
    }

    emit_log(tx, format!("$ {} {}", program.display(), args.join(" ")));
    run_streamed(&mut cmd, |line, is_err| {
        if is_err {
            emit_log(tx, format!("[err] {line}"));
        } else {
            emit_log(tx, line);
        }
    })
    .map_err(|e| format!("{}: {e}", program.display()))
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
    prereqs: &PrereqStatus,
    with_wine: bool,
    gui_mode: bool,
    tx: &Sender<InstallEvent>,
) -> Result<(), (String, Option<String>)> {
    if distro == LinuxDistro::FedoraAtomic {
        let mut pkgs: Vec<String> = Vec::new();
        let mut push = |name: &str| {
            if !pkgs.iter().any(|p| p == name) {
                pkgs.push(name.to_string());
            }
        };
        if prereqs.python.is_none() {
            push("python@3.12");
        }
        if prereqs.compiler.is_none() {
            push("gcc");
        }
        if prereqs.pkg_config.is_none() {
            push("pkgconf");
        }
        for lib in &prereqs.missing_dev_libs {
            match lib.as_str() {
                "sdl2" => push("sdl2-compat"),
                "gl" => push("mesa"),
                "libpng" => push("libpng"),
                "libturbojpeg" => push("jpeg-turbo"),
                "libuv" => push("libuv"),
                "zlib" => push("zlib"),
                _ => {}
            }
        }
        if with_wine && !prereqs.wine_ready && find_in_path("x86_64-w64-mingw32-gcc").is_none() {
            push("mingw-w64");
        }
        if pkgs.is_empty() {
            return Ok(());
        }
        let human_cmd = format!("brew install {}", pkgs.join(" "));
        let Some(brew) = find_in_path("brew") else {
            return Err((
                format!(
                    "Homebrew (`brew`) was not found on this immutable Linux system. Install Homebrew from https://brew.sh (no reboot required) and run:\n  {human_cmd}"
                ),
                Some(human_cmd),
            ));
        };
        let mut args = vec!["install".to_string()];
        args.extend(pkgs);
        let code = run_cmd_logged(
            &brew,
            &args,
            None,
            &[("HOMEBREW_NO_AUTO_UPDATE", "1".to_string())],
            tx,
        )
        .map_err(|e| {
            (
                format!("{e}\nManual command:\n  {human_cmd}"),
                Some(human_cmd.clone()),
            )
        })?;
        if code != 0 {
            return Err((
                format!("`brew install` exited with code {code}. Run manually:\n  {human_cmd}"),
                Some(human_cmd),
            ));
        }
        return Ok(());
    }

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
            format!("Neither sudo nor pkexec was found. Run this command as root:\n  {human_cmd}"),
            Some(human_cmd),
        ));
    };

    let code = run_cmd_logged(&exec_path, &exec_args, None, &[], tx).map_err(|e| {
        (
            format!("{e}\nManual command:\n  {human_cmd}"),
            Some(human_cmd.clone()),
        )
    })?;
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

fn set_mode_0755(path: &Path) -> Result<(), String> {
    set_executable_0755(path).map_err(|e| format!("chmod 0755 {} failed: {e}", path.display()))
}

#[cfg(unix)]
fn create_symlink_force(target: &Path, link: &Path) -> Result<(), String> {
    if link.symlink_metadata().is_ok() {
        fs::remove_file(link).map_err(|e| format!("Failed to replace {}: {e}", link.display()))?;
    }
    std::os::unix::fs::symlink(target, link).map_err(|e| {
        format!(
            "Failed to symlink {} -> {}: {e}",
            link.display(),
            target.display()
        )
    })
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
    opts.common.install_dir = absolutize_install_dir(&opts.common.install_dir);
    let total = 6u32;
    let fail =
        |install_dir: &Path, msg: String, py: Option<PathBuf>, fallback_cmd: Option<String>| {
            emit_log(&tx, format!("ERROR: {msg}"));
            let _ = tx.send(InstallEvent::Done {
                ok: false,
                summary: msg,
                install_target: install_dir.to_path_buf(),
                python_exe: py,
                fallback_cmd,
            });
        };

    // Step 1: Extract embedded open-source payload + dopamine-studio-linux
    emit_step(&tx, 1, total, "Extracting DopamineBH Studio & pipeline");
    match bundle::extract_bundle(
        payload,
        &opts.common.install_dir,
        |rel| matches!(rel, "dopamine-studio-linux" | "dopamine.py"),
        |i, n, rel| {
            if i == 1 || i == n || i % 25 == 0 {
                emit_log(&tx, format!("  [{i}/{n}] {rel}"));
            }
        },
    ) {
        Ok(stats) => {
            if let Ok(canon) = fs::canonicalize(&opts.common.install_dir) {
                opts.common.install_dir = canon;
            }
            emit_log(
                &tx,
                format!(
                    "Extracted {} files ({:.2} MB) into {}",
                    stats.files,
                    stats.bytes as f64 / (1024.0 * 1024.0),
                    opts.common.install_dir.display()
                ),
            );
        }
        Err(e) => {
            fail(&opts.common.install_dir, e, None, None);
            return;
        }
    }

    if let Err(e) = dopamine_launcher_core::config::apply_telemetry_opt_in(
        &opts.common.install_dir,
        "opengl",
        "async-helper",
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

    // Step 2: Check & install Linux system dependencies
    emit_step(&tx, 2, total, "Checking Linux build & runtime dependencies");
    let mut prereqs = probe_prerequisites();
    let need_core = !prereqs.core_deps_ready();
    let need_wine = opts.with_wine && !prereqs.wine_ready;

    if opts.common.install_deps && (need_core || need_wine) {
        emit_log(
            &tx,
            format!(
                "Installing missing packages via {} (distro: {})...",
                prereqs.resolved_distro().pkg_manager().unwrap_or("none"),
                prereqs.distro_name
            ),
        );
        if let Err((err_msg, fallback)) = install_system_deps(
            prereqs.resolved_distro(),
            &prereqs,
            opts.with_wine,
            gui_mode,
            &tx,
        ) {
            if need_core {
                fail(
                    &opts.common.install_dir,
                    err_msg,
                    prereqs.python.map(|(p, _)| p),
                    fallback,
                );
                return;
            }
            emit_log(&tx, format!("Warning (optional Wine audio): {err_msg}"));
        }
        prereqs = probe_prerequisites();
    } else if !opts.common.install_deps {
        emit_log(&tx, "Skipped system package installation (--skip-deps).");
    } else {
        emit_log(
            &tx,
            "All required Linux build dependencies are already installed.",
        );
    }

    let python_exe = prereqs.python.as_ref().map(|(p, _)| p.clone());
    if let Some((ref py, ref ver)) = prereqs.python {
        emit_log(&tx, format!("Python {ver} ready: {}", py.display()));
    } else {
        emit_log(
            &tx,
            "Warning: Python 3.11+ not found; toolchain bootstrap & verification skipped.",
        );
    }
    if !prereqs.missing_dev_libs.is_empty() {
        emit_log(
            &tx,
            format!(
                "Warning: missing dev headers/libs: {}",
                prereqs.missing_dev_libs.join(", ")
            ),
        );
    }

    // Step 3: Bootstrap portable .tools/ toolchain
    emit_step(
        &tx,
        3,
        total,
        "Bootstrapping portable Haxe / HashLink / Heaps / JRE / FFDec",
    );
    if opts.common.bootstrap_toolchain {
        let Some(ref py) = python_exe else {
            let fallback = distro_install_command(prereqs.resolved_distro(), opts.with_wine)
                .map(|(_, _, h)| h);
            fail(
                &opts.common.install_dir,
                "Python 3.11+ is required to bootstrap the portable toolchain (`dopamine.py setup`)."
                    .to_string(),
                None,
                fallback,
            );
            return;
        };
        let mut extra_env = vec![
            ("PYTHONUTF8", "1".to_string()),
            ("PYTHONIOENCODING", "utf-8:replace".to_string()),
        ];
        if let Some(p) = refreshed_linux_path() {
            extra_env.push(("PATH", p));
        }
        match run_cmd_logged(
            py,
            &[
                "-u".to_string(),
                opts.common
                    .install_dir
                    .join("dopamine.py")
                    .to_string_lossy()
                    .to_string(),
                "setup".to_string(),
            ],
            Some(&opts.common.install_dir),
            &extra_env,
            &tx,
        ) {
            Ok(0) => {}
            Ok(code) => {
                fail(
                    &opts.common.install_dir,
                    format!("`dopamine.py setup` failed with exit code {code}"),
                    python_exe,
                    None,
                );
                return;
            }
            Err(e) => {
                fail(&opts.common.install_dir, e, python_exe, None);
                return;
            }
        }
    } else {
        emit_log(
            &tx,
            "Skipped portable toolchain bootstrap (--skip-toolchain).",
        );
    }

    // Step 4: Desktop integration, CLI symlink & uninstaller
    emit_step(
        &tx,
        4,
        total,
        "Creating desktop entries, symlink & uninstaller",
    );
    if let Err(e) = create_desktop_integration(&opts.common.install_dir, &opts, &tx) {
        emit_log(
            &tx,
            format!("Warning: desktop integration partially failed: {e}"),
        );
    }

    // Step 5: Verify installation via `dopamine.py doctor`
    emit_step(&tx, 5, total, "Verifying installation (dopamine.py doctor)");
    if let Some(ref py) = python_exe {
        let mut extra_env = vec![
            ("PYTHONUTF8", "1".to_string()),
            ("PYTHONIOENCODING", "utf-8:replace".to_string()),
        ];
        if let Some(p) = refreshed_linux_path() {
            extra_env.push(("PATH", p));
        }
        match run_cmd_logged(
            py,
            &[
                "-u".to_string(),
                opts.common
                    .install_dir
                    .join("dopamine.py")
                    .to_string_lossy()
                    .to_string(),
                "doctor".to_string(),
            ],
            Some(&opts.common.install_dir),
            &extra_env,
            &tx,
        ) {
            Ok(0) => {}
            Ok(code) => {
                emit_log(
                    &tx,
                    format!(
                        "Note: `dopamine.py doctor` exited with code {code} (check Steam install / toolchain logs above)."
                    ),
                );
            }
            Err(e) => {
                emit_log(&tx, format!("Warning: doctor failed: {e}"));
            }
        }
    }

    // Step 6: Done
    emit_step(&tx, 6, total, "Installation complete");
    let _ = tx.send(InstallEvent::Done {
        ok: true,
        summary: format!(
            "DopamineBH Studio installed to {}",
            opts.common.install_dir.display()
        ),
        install_target: opts.common.install_dir,
        python_exe,
        fallback_cmd: None,
    });
}

fn refreshed_linux_path() -> Option<String> {
    let mut dirs: Vec<PathBuf> = std::env::var_os("PATH")
        .map(|p| std::env::split_paths(&p).collect())
        .unwrap_or_default();
    for root in linuxbrew_roots() {
        for sub in ["bin", "sbin"] {
            let d = root.join(sub);
            if d.is_dir() && !dirs.contains(&d) {
                dirs.push(d);
            }
        }
    }
    std::env::join_paths(&dirs)
        .ok()
        .map(|s| s.to_string_lossy().to_string())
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
                "dopamine_linux_deps_{tag}_{}_{nanos}_{seq}",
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

        let bazzite = "NAME=\"Bazzite\"\nPRETTY_NAME=\"Bazzite\"\nID=bazzite\nID_LIKE=\"fedora\"\nOSTREE_VERSION='43.20260420.0'\nVARIANT_ID=bazzite-deck\n";
        assert_eq!(
            parse_os_release(bazzite),
            (LinuxDistro::FedoraAtomic, "Bazzite".to_string())
        );

        let silverblue = "PRETTY_NAME=\"Fedora Linux 42 (Silverblue)\"\nID=fedora\nVARIANT_ID=silverblue\nOSTREE_VERSION='42.20250501.0'\n";
        assert_eq!(
            parse_os_release(silverblue),
            (
                LinuxDistro::FedoraAtomic,
                "Fedora Linux 42 (Silverblue)".to_string()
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

        let (_, args_no_wine, human_no_wine) =
            distro_install_command(LinuxDistro::Arch, false).unwrap();
        assert!(!args_no_wine.contains(&"wine".to_string()));
        assert!(!human_no_wine.contains(" wine"));

        let (deb_prog, deb_args, deb_human) =
            distro_install_command(LinuxDistro::Debian, true).unwrap();
        assert_eq!(deb_prog, "sh");
        assert_eq!(deb_args[0], "-c");
        assert!(deb_args[1].contains("apt-get update && apt-get install -y"));
        assert!(deb_args[1].contains("libturbojpeg0-dev"));
        assert!(deb_args[1].contains("wine64-tools"));
        assert!(deb_human.contains("libsdl2-dev"));

        let (_, deb_no_wine, _) = distro_install_command(LinuxDistro::Debian, false).unwrap();
        assert!(!deb_no_wine[1].contains("wine64-tools"));
        assert!(!deb_no_wine[1].contains(" wine"));

        let (fed_prog, fed_args, fed_human) =
            distro_install_command(LinuxDistro::Fedora, true).unwrap();
        assert_eq!(fed_prog, "dnf");
        assert!(fed_args.contains(&"SDL2-devel".to_string()));
        assert!(fed_args.contains(&"turbojpeg-devel".to_string()));
        assert!(fed_args.contains(&"wine-devel".to_string()));
        assert!(fed_human.starts_with("sudo dnf install -y"));

        let (_, fed_no_wine, _) = distro_install_command(LinuxDistro::Fedora, false).unwrap();
        assert!(!fed_no_wine.contains(&"wine".to_string()));
        assert!(!fed_no_wine.contains(&"wine-devel".to_string()));

        let (baz_prog, baz_args, baz_human) =
            distro_install_command(LinuxDistro::FedoraAtomic, true).unwrap();
        assert_eq!(baz_prog, "brew");
        assert!(baz_args.contains(&"sdl2-compat".to_string()));
        assert!(baz_args.contains(&"jpeg-turbo".to_string()));
        assert!(baz_args.contains(&"mingw-w64".to_string()));
        assert!(baz_human.starts_with("brew install "));
        assert!(!LinuxDistro::FedoraAtomic.needs_elevation());

        let (_, baz_no_wine, _) = distro_install_command(LinuxDistro::FedoraAtomic, false).unwrap();
        assert!(!baz_no_wine.contains(&"mingw-w64".to_string()));

        assert!(distro_install_command(LinuxDistro::Unknown, true).is_none());
        assert!(distro_install_command(LinuxDistro::Unknown, false).is_none());
    }

    #[test]
    fn prereq_status_and_install_options_defaults() {
        let _env = EnvGuard::new(&[]);
        let opts = InstallOptions::default();
        assert!(opts.with_wine);
        assert!(opts.create_app_menu);
        assert!(opts.create_desktop_shortcut);
        assert!(opts.common.install_deps);
        assert!(opts.common.bootstrap_toolchain);
        assert!(opts.common.telemetry_opt_in);

        let mut st = PrereqStatus::default();
        assert_eq!(st.resolved_distro(), LinuxDistro::Unknown);
        assert!(!st.core_deps_ready());

        st.distro = Some(LinuxDistro::Arch);
        assert_eq!(st.resolved_distro(), LinuxDistro::Arch);

        st.python = Some((PathBuf::from("/usr/bin/python3"), "3.12.0".to_string()));
        assert!(!st.core_deps_ready());
        st.compiler = Some(PathBuf::from("/usr/bin/clang"));
        assert!(!st.core_deps_ready());
        st.pkg_config = Some(PathBuf::from("/usr/bin/pkg-config"));
        assert!(st.core_deps_ready());

        st.missing_dev_libs = vec!["sdl2".to_string()];
        assert!(!st.core_deps_ready());
    }

    #[test]
    fn default_install_dir_prefers_xdg_then_home_then_relative() {
        let env = EnvGuard::new(&["XDG_DATA_HOME", "HOME"]);

        env.set("XDG_DATA_HOME", "  /custom/data  ");
        env.set("HOME", "/home/alice");
        assert_eq!(
            default_install_dir(),
            PathBuf::from("/custom/data").join("DopamineBH")
        );

        env.set("XDG_DATA_HOME", "   ");
        assert_eq!(
            default_install_dir(),
            PathBuf::from("/home/alice")
                .join(".local")
                .join("share")
                .join("DopamineBH")
        );

        env.remove("XDG_DATA_HOME");
        env.set("HOME", " ");
        assert_eq!(default_install_dir(), PathBuf::from("DopamineBH"));

        env.remove("HOME");
        assert_eq!(default_install_dir(), PathBuf::from("DopamineBH"));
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
    fn has_proton_wine_and_probe_steam_brawlhalla_discover_paths() {
        let env = EnvGuard::new(&["HOME"]);
        let tmp = TempDir::new("steam_proton");
        env.set("HOME", tmp.path());

        assert!(!has_proton_wine());
        assert!(probe_steam_brawlhalla().is_none());

        // Non-Proton directory should not satisfy has_proton_wine.
        let other = tmp
            .path()
            .join(".steam/steam/steamapps/common/OtherGame/files/bin");
        fs::create_dir_all(&other).unwrap();
        fs::write(other.join("wine"), b"").unwrap();
        assert!(!has_proton_wine());

        // Proton compatibility tool satisfies has_proton_wine.
        let proton = tmp
            .path()
            .join(".local/share/Steam/compatibilitytools.d/GE-Proton9/files/bin");
        fs::create_dir_all(&proton).unwrap();
        fs::write(proton.join("wine"), b"").unwrap();
        assert!(has_proton_wine());

        // Secondary library via libraryfolders.vdf satisfies probe_steam_brawlhalla.
        let ext_lib = TempDir::new("steam_ext_lib");
        let bh_dir = ext_lib.path().join("steamapps/common/Brawlhalla");
        fs::create_dir_all(&bh_dir).unwrap();
        let steamapps = tmp.path().join(".local/share/Steam/steamapps");
        fs::create_dir_all(&steamapps).unwrap();
        let ext_path_str = ext_lib.path().to_string_lossy().replace('\\', "\\\\");
        fs::write(
            steamapps.join("libraryfolders.vdf"),
            format!("\"libraryfolders\"\n{{\n  \"0\"\n  {{\n    \"path\" \"{ext_path_str}\"\n  }}\n}}\n"),
        )
        .unwrap();
        // Without BrawlhallaAir.swf it must still be None.
        assert!(probe_steam_brawlhalla().is_none());

        fs::write(bh_dir.join("BrawlhallaAir.swf"), b"FWS").unwrap();
        assert_eq!(probe_steam_brawlhalla(), Some(bh_dir));
    }

    #[test]
    fn generates_valid_desktop_entry_and_uninstaller_with_escaping() {
        let install = Path::new("/home/alice/.local/share/DopamineBH");
        let desktop = generate_desktop_entry(install);
        assert!(desktop.contains("[Desktop Entry]"));
        assert!(desktop.contains("Name=DopamineBH Studio"));
        assert!(
            desktop.contains("Exec=\"/home/alice/.local/share/DopamineBH/dopamine-studio-linux\"")
        );
        assert!(desktop.contains("Path=/home/alice/.local/share/DopamineBH"));
        assert!(desktop.contains("Categories=Game;Utility;"));
        assert!(desktop.contains("StartupWMClass=dopamine-studio-linux"));

        let tricky = Path::new(r#"/home/a "b"/$USER/`id`/DopamineBH/"#);
        let tricky_desktop = generate_desktop_entry(tricky);
        assert!(tricky_desktop.contains(r#"\"b\""#));
        assert!(tricky_desktop.contains(r#"\$USER"#));
        assert!(tricky_desktop.contains(r#"\`id\`"#));
        assert!(!tricky_desktop.contains("//dopamine-studio-linux"));

        let uninstall = generate_uninstall_script(
            Path::new("/home/o'brien/DopamineBH"),
            Path::new("/home/o'brien/.local/bin/dopamine-studio"),
            Path::new("/home/o'brien/.local/share/applications/dopamine-studio.desktop"),
            Path::new("/home/o'brien/Desktop/DopamineBH Studio.desktop"),
        );
        assert!(uninstall.starts_with("#!/usr/bin/env bash"));
        assert!(uninstall.contains("o'\"'\"'brien"));
        assert!(uninstall.contains("rm -f \"$BIN_LINK\" \"$APP_DESKTOP\" \"$USER_DESKTOP\""));
        assert!(
            uninstall.contains("if [ -d \"$INSTALL_DIR\" ] && [ -f \"$INSTALL_DIR/dopamine.py\" ]")
        );
    }

    #[test]
    fn resolve_home_and_desktop_dir_variants() {
        let env = EnvGuard::new(&["HOME", "XDG_DESKTOP_DIR"]);
        let tmp = TempDir::new("xdg_desk");

        env.remove("HOME");
        assert_eq!(resolve_home_dir(), PathBuf::from("."));
        env.set("HOME", tmp.path());
        assert_eq!(resolve_home_dir(), tmp.path());

        env.set("XDG_DESKTOP_DIR", "/override/desktop");
        assert_eq!(
            resolve_desktop_dir(tmp.path()),
            PathBuf::from("/override/desktop")
        );

        env.remove("XDG_DESKTOP_DIR");
        assert_eq!(resolve_desktop_dir(tmp.path()), tmp.path().join("Desktop"));

        let cfg_dir = tmp.path().join(".config");
        fs::create_dir_all(&cfg_dir).unwrap();
        fs::write(
            cfg_dir.join("user-dirs.dirs"),
            "# comment\nXDG_DESKTOP_DIR=\"$HOME/Bureau\"\n",
        )
        .unwrap();
        assert_eq!(resolve_desktop_dir(tmp.path()), tmp.path().join("Bureau"));

        fs::write(
            cfg_dir.join("user-dirs.dirs"),
            "XDG_DESKTOP_DIR=\"/var/custom/Desktop\"\n",
        )
        .unwrap();
        assert_eq!(
            resolve_desktop_dir(tmp.path()),
            PathBuf::from("/var/custom/Desktop")
        );
    }

    #[test]
    fn create_desktop_integration_writes_uninstaller_menu_and_shortcuts() {
        let env = EnvGuard::new(&["HOME", "XDG_DESKTOP_DIR"]);
        let home = TempDir::new("desktop_home");
        let install = TempDir::new("desktop_install");
        env.set("HOME", home.path());
        env.remove("XDG_DESKTOP_DIR");

        // Case 1: Desktop dir exists, create both app menu and desktop shortcut.
        fs::create_dir_all(home.path().join("Desktop")).unwrap();
        let (tx, rx) = mpsc::channel();
        let opts = InstallOptions {
            common: CommonInstallOptions::with_default_dir(install.path().to_path_buf()),
            with_wine: false,
            create_app_menu: true,
            create_desktop_shortcut: true,
        };
        create_desktop_integration(install.path(), &opts, &tx).expect("integration ok");
        assert!(install.path().join("uninstall-dopaminebh.sh").is_file());
        assert!(home
            .path()
            .join(".local/share/applications/dopamine-studio.desktop")
            .is_file());
        assert!(home
            .path()
            .join("Desktop/DopamineBH Studio.desktop")
            .is_file());
        #[cfg(unix)]
        assert!(home
            .path()
            .join(".local/bin/dopamine-studio")
            .symlink_metadata()
            .is_ok());

        // Re-running replaces existing symlink cleanly.
        create_desktop_integration(install.path(), &opts, &tx).expect("re-run ok");

        // Case 2: Desktop dir absent -> logs skip message and succeeds.
        fs::remove_dir_all(home.path().join("Desktop")).unwrap();
        let opts2 = InstallOptions {
            common: CommonInstallOptions::with_default_dir(install.path().to_path_buf()),
            with_wine: false,
            create_app_menu: false,
            create_desktop_shortcut: true,
        };
        create_desktop_integration(install.path(), &opts2, &tx).expect("no-desktop ok");
        drop(tx);
        let logs: Vec<String> = rx
            .into_iter()
            .filter_map(|e| match e {
                InstallEvent::Log(s) => Some(s),
                _ => None,
            })
            .collect();
        assert!(logs.iter().any(|l| l.contains("Wrote uninstaller:")));
        assert!(logs.iter().any(|l| l.contains("skipped Desktop shortcut")));
    }

    #[test]
    fn install_system_deps_handles_unknown_and_ready_fedora_atomic() {
        let (tx, _rx) = mpsc::channel();
        let ready = PrereqStatus {
            distro: Some(LinuxDistro::FedoraAtomic),
            distro_name: "Bazzite".to_string(),
            python: Some((PathBuf::from("/usr/bin/python3"), "3.12".to_string())),
            compiler: Some(PathBuf::from("/usr/bin/gcc")),
            pkg_config: Some(PathBuf::from("/usr/bin/pkgconf")),
            missing_dev_libs: Vec::new(),
            wine_ready: true,
            wine_missing: Vec::new(),
            gamemode: None,
            steam_brawlhalla: None,
        };
        assert!(install_system_deps(LinuxDistro::FedoraAtomic, &ready, false, false, &tx).is_ok());

        let err = install_system_deps(LinuxDistro::Unknown, &ready, false, false, &tx).unwrap_err();
        assert!(err.0.contains("not supported"));
        assert!(err.1.is_none());
    }

    #[test]
    fn helpers_absolutize_refreshed_path_is_root_and_missing_launch() {
        let abs = std::env::temp_dir();
        assert_eq!(absolutize_install_dir(&abs), abs);
        let rel = absolutize_install_dir(Path::new("rel-dopamine-dir"));
        assert!(rel.is_absolute());
        assert!(rel.ends_with("rel-dopamine-dir"));

        assert!(refreshed_linux_path().is_some());
        let _ = is_root();

        let tmp = TempDir::new("missing_studio");
        let err = launch_installed_studio(tmp.path(), None).unwrap_err();
        assert!(err.contains("Studio binary not found"));

        let (tx, _rx) = mpsc::channel();
        let cmd_err = run_cmd_logged(
            Path::new("definitely-missing-binary-xyz-999"),
            &[],
            None,
            &[],
            &tx,
        )
        .unwrap_err();
        assert!(cmd_err.contains("definitely-missing-binary-xyz-999"));
    }

    #[test]
    fn run_full_install_handles_empty_payload_and_valid_bundle() {
        let env = EnvGuard::new(&["HOME", "XDG_DESKTOP_DIR"]);
        let home = TempDir::new("run_install_home");
        env.set("HOME", home.path());
        env.remove("XDG_DESKTOP_DIR");

        // 1. Empty payload fails at Step 1.
        let bad_dir = TempDir::new("run_install_empty");
        let (tx, rx) = mpsc::channel();
        let opts = InstallOptions {
            common: CommonInstallOptions {
                install_dir: bad_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: false,
            },
            with_wine: false,
            create_app_menu: false,
            create_desktop_shortcut: false,
        };
        run_full_install(&[], opts, false, tx);
        let events: Vec<InstallEvent> = rx.into_iter().collect();
        assert!(events
            .iter()
            .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));

        // 2. Valid DBH1 bundle succeeds end-to-end with --skip-deps and --skip-toolchain.
        let good_dir = TempDir::new("run_install_good");
        let payload = pack_dbh1(&[
            ("dopamine-studio-linux", b"\x7fELF_FAKE"),
            (
                "dopamine.py",
                b"import sys\nprint('doctor ok')\nsys.exit(0)\n",
            ),
        ]);
        let (tx2, rx2) = mpsc::channel();
        let opts2 = InstallOptions {
            common: CommonInstallOptions {
                install_dir: good_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: true,
            },
            with_wine: false,
            create_app_menu: true,
            create_desktop_shortcut: false,
        };
        run_full_install(&payload, opts2, false, tx2);
        let events2: Vec<InstallEvent> = rx2.into_iter().collect();
        assert!(events2
            .iter()
            .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));
        assert!(good_dir.path().join("dopamine-studio-linux").is_file());
        assert!(good_dir.path().join("uninstall-dopaminebh.sh").is_file());
        assert!(good_dir
            .path()
            .join("build")
            .join("dopamine-config.json")
            .is_file());

        // 3. Bootstrap toolchain path (setup exits 0, doctor exits 1) + stderr logging.
        let setup_dir = TempDir::new("run_install_setup_ok");
        let setup_py = concat!(
            "import sys\n",
            "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n",
            "print('stdout ' + cmd)\n",
            "print('stderr ' + cmd, file=sys.stderr)\n",
            "sys.exit(0 if cmd == 'setup' else 1)\n",
        );
        let payload3 = pack_dbh1(&[
            ("dopamine-studio-linux", b"\x7fELF_FAKE"),
            ("dopamine.py", setup_py.as_bytes()),
        ]);
        let (tx3, rx3) = mpsc::channel();
        let opts3 = InstallOptions {
            common: CommonInstallOptions {
                install_dir: setup_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: true,
                telemetry_opt_in: false,
            },
            with_wine: false,
            create_app_menu: false,
            create_desktop_shortcut: false,
        };
        run_full_install(&payload3, opts3, false, tx3);
        let events3: Vec<InstallEvent> = rx3.into_iter().collect();
        if find_python().is_some() {
            assert!(events3
                .iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: true, .. })));
            assert!(events3
                .iter()
                .any(|e| matches!(e, InstallEvent::Log(l) if l.contains("[err]"))));
            assert!(events3
                .iter()
                .any(|e| matches!(e, InstallEvent::Log(l) if l.contains("exited with code 1"))));
        } else {
            assert!(events3
                .iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));
        }

        // 4. Bootstrap toolchain failure path (setup exits 2).
        let fail_setup_dir = TempDir::new("run_install_setup_fail");
        let payload4 = pack_dbh1(&[
            ("dopamine-studio-linux", b"\x7fELF_FAKE"),
            ("dopamine.py", b"import sys\nsys.exit(2)\n"),
        ]);
        let (tx4, rx4) = mpsc::channel();
        let opts4 = InstallOptions {
            common: CommonInstallOptions {
                install_dir: fail_setup_dir.path().to_path_buf(),
                install_deps: false,
                bootstrap_toolchain: true,
                telemetry_opt_in: true,
            },
            with_wine: false,
            create_app_menu: false,
            create_desktop_shortcut: false,
        };
        run_full_install(&payload4, opts4, false, tx4);
        assert!(rx4
            .into_iter()
            .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));
    }
}
