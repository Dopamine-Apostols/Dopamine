use super::{find_cargo, find_in_path, run_streamed, DepStatus};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LinuxDistro {
    Arch,
    Debian,
    Fedora,
    Unknown,
}

fn find_bin(name: &str) -> Option<PathBuf> {
    find_in_path(name).or_else(|| {
        for dir in ["/usr/bin", "/usr/local/bin", "/bin"] {
            let p = Path::new(dir).join(name);
            if p.is_file() {
                return Some(p);
            }
        }
        None
    })
}

fn probe_python() -> Option<PathBuf> {
    let mut cands = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let t = explicit.trim();
        if !t.is_empty() {
            cands.push(PathBuf::from(t));
        }
    }
    if let Some(p) = find_bin("python3") {
        cands.push(p);
    }
    cands.push(PathBuf::from("/usr/bin/python3"));
    for cand in cands {
        if !cand.is_file() {
            continue;
        }
        let ok = Command::new(&cand)
            .args([
                "-c",
                "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)",
            ])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .map(|s| s.success())
            .unwrap_or(false);
        if ok {
            return Some(cand);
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

fn detect_distro() -> LinuxDistro {
    if let Ok(content) = fs::read_to_string("/etc/os-release") {
        let lower = content.to_ascii_lowercase();
        for tok in ["arch", "cachyos", "endeavouros", "manjaro", "garuda", "steamos"] {
            if lower.contains(tok) {
                return LinuxDistro::Arch;
            }
        }
        for tok in ["debian", "ubuntu", "linuxmint", "pop", "elementary", "zorin"] {
            if lower.contains(tok) {
                return LinuxDistro::Debian;
            }
        }
        for tok in ["fedora", "rhel", "centos", "rocky", "almalinux", "nobara", "bazzite"] {
            if lower.contains(tok) {
                return LinuxDistro::Fedora;
            }
        }
    }
    if find_bin("pacman").is_some() {
        LinuxDistro::Arch
    } else if find_bin("apt-get").is_some() {
        LinuxDistro::Debian
    } else if find_bin("dnf").is_some() {
        LinuxDistro::Fedora
    } else {
        LinuxDistro::Unknown
    }
}

fn is_root() -> bool {
    Command::new("id")
        .arg("-u")
        .stdin(Stdio::null())
        .output()
        .ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim() == "0")
        .unwrap_or(false)
}

pub fn probe() -> DepStatus {
    let python = probe_python();
    let compiler = find_bin("clang").or_else(|| find_bin("gcc"));
    let pkg_config = find_bin("pkg-config");
    let cargo = find_cargo();

    let mut missing = Vec::new();
    if python.is_none() {
        missing.push("python3 (>=3.11)".to_string());
    }
    if compiler.is_none() {
        missing.push("clang/gcc".to_string());
    }
    if pkg_config.is_none() {
        missing.push("pkg-config".to_string());
    }

    const LIB_CHECKS: &[(&str, &[&str], &[&str])] = &[
        ("sdl2", &["sdl2"], &["/usr/include/SDL2/SDL.h"]),
        ("gl", &["gl", "opengl"], &["/usr/include/GL/gl.h"]),
        ("libpng", &["libpng"], &["/usr/include/png.h"]),
        ("libturbojpeg", &["libturbojpeg"], &["/usr/include/turbojpeg.h"]),
        ("libuv", &["libuv"], &["/usr/include/uv.h"]),
        ("zlib", &["zlib"], &["/usr/include/zlib.h"]),
        ("xkbcommon", &["xkbcommon"], &["/usr/include/xkbcommon/xkbcommon.h"]),
        ("fontconfig", &["fontconfig"], &["/usr/include/fontconfig/fontconfig.h"]),
        ("openssl", &["openssl"], &["/usr/include/openssl/ssl.h"]),
        ("xcb", &["xcb"], &["/usr/include/xcb/xcb.h"]),
    ];

    for (label, pc_names, headers) in LIB_CHECKS {
        let pc_ok = pkg_config
            .as_deref()
            .map(|pc| pc_names.iter().any(|n| pkg_config_exists(pc, n)))
            .unwrap_or(false);
        let hdr_ok = headers.iter().any(|h| Path::new(h).is_file());
        if !pc_ok && !hdr_ok {
            missing.push((*label).to_string());
        }
    }

    DepStatus {
        python,
        compiler,
        cargo,
        missing_system: missing,
    }
}

fn distro_command(distro: LinuxDistro) -> Option<(String, Vec<String>, String)> {
    match distro {
        LinuxDistro::Arch => {
            let pkgs = [
                "clang", "gcc", "pkgconf", "python", "git", "sdl2", "libglvnd", "libpng",
                "libjpeg-turbo", "libuv", "zlib", "libxkbcommon", "openssl", "fontconfig",
                "libxcb", "ttf-dejavu",
            ];
            let mut args = vec!["-S".into(), "--needed".into(), "--noconfirm".into()];
            args.extend(pkgs.iter().map(|s| (*s).to_string()));
            let human = format!("sudo pacman -S --needed --noconfirm {}", pkgs.join(" "));
            Some(("pacman".into(), args, human))
        }
        LinuxDistro::Debian => {
            let pkgs = [
                "clang", "gcc", "g++", "pkg-config", "python3", "git", "libsdl2-dev", "libgl-dev",
                "libpng-dev", "libturbojpeg0-dev", "libuv1-dev", "zlib1g-dev",
                "libxcb-render0-dev", "libxcb-shape0-dev", "libxcb-xfixes0-dev",
                "libxkbcommon-dev", "libssl-dev", "libfontconfig1-dev", "fonts-dejavu-core",
            ];
            let script = format!("apt-get update && apt-get install -y {}", pkgs.join(" "));
            let human = format!("sudo {script}");
            Some(("sh".into(), vec!["-c".into(), script], human))
        }
        LinuxDistro::Fedora => {
            let pkgs = [
                "clang", "gcc", "gcc-c++", "pkgconf-pkg-config", "python3", "git", "SDL2-devel",
                "mesa-libGL-devel", "libpng-devel", "turbojpeg-devel", "libuv-devel", "zlib-devel",
                "libxcb-devel", "libxkbcommon-devel", "openssl-devel", "fontconfig-devel",
                "dejavu-sans-fonts",
            ];
            let mut args = vec!["install".into(), "-y".into()];
            args.extend(pkgs.iter().map(|s| (*s).to_string()));
            let human = format!("sudo dnf install -y {}", pkgs.join(" "));
            Some(("dnf".into(), args, human))
        }
        LinuxDistro::Unknown => None,
    }
}

pub fn ensure_system_deps() -> Result<(), String> {
    let status = probe();
    if status.missing_system.is_empty() {
        println!("Linux system dependencies are already installed.");
        return Ok(());
    }
    println!(
        "Missing Linux dependencies: {}",
        status.missing_system.join(", ")
    );
    let Some((prog, prog_args, human)) = distro_command(detect_distro()) else {
        return Err(format!(
            "Unsupported Linux package manager. Install manually: {}",
            status.missing_system.join(", ")
        ));
    };

    let has_display =
        std::env::var_os("DISPLAY").is_some() || std::env::var_os("WAYLAND_DISPLAY").is_some();
    let (exec_path, exec_args) = if is_root() {
        (find_bin(&prog).unwrap_or_else(|| PathBuf::from(&prog)), prog_args)
    } else if has_display && find_bin("pkexec").is_some() {
        let mut full = vec![prog];
        full.extend(prog_args);
        (find_bin("pkexec").unwrap(), full)
    } else if let Some(sudo) = find_bin("sudo") {
        let mut full = vec![prog];
        full.extend(prog_args);
        (sudo, full)
    } else if let Some(pkexec) = find_bin("pkexec") {
        let mut full = vec![prog];
        full.extend(prog_args);
        (pkexec, full)
    } else {
        return Err(format!(
            "Cannot elevate to install missing packages. Run manually:\n  {human}"
        ));
    };

    let rc = run_streamed(&exec_path, &exec_args, None, &[], "  [pkg]")?;
    if rc != 0 {
        return Err(format!(
            "System package install exited with code {rc}. Run manually:\n  {human}"
        ));
    }
    Ok(())
}
