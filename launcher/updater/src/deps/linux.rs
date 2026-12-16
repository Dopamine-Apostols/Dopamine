use super::{find_cargo, find_in_path, run_prefixed, DepStatus};
use dopamine_launcher_core::find_python;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LinuxDistro {
    Arch,
    Debian,
    Fedora,
    FedoraAtomic,
    Unknown,
}

const BREW_OPT_PKGS: &[&str] = &[
    "sdl2-compat",
    "sdl2",
    "libpng",
    "jpeg-turbo",
    "libuv",
    "zlib",
    "zlib-ng-compat",
];

fn linuxbrew_roots() -> Vec<PathBuf> {
    let mut roots = Vec::new();
    if let Ok(prefix) = std::env::var("HOMEBREW_PREFIX") {
        let trimmed = prefix.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            if p.is_dir() && !roots.contains(&p) {
                roots.push(p);
            }
        }
    }
    let std_brew = PathBuf::from("/home/linuxbrew/.linuxbrew");
    if std_brew.is_dir() && !roots.contains(&std_brew) {
        roots.push(std_brew);
    }
    if let Ok(home) = std::env::var("HOME") {
        let trimmed = home.trim();
        if !trimmed.is_empty() {
            let user_brew = PathBuf::from(trimmed).join(".linuxbrew");
            if user_brew.is_dir() && !roots.contains(&user_brew) {
                roots.push(user_brew);
            }
        }
    }
    roots
}

fn find_brew() -> Option<PathBuf> {
    for root in linuxbrew_roots() {
        let cand = root.join("bin").join("brew");
        if cand.is_file() {
            return Some(cand);
        }
    }
    find_in_path("brew")
}

fn find_bin(name: &str) -> Option<PathBuf> {
    find_in_path(name).or_else(|| {
        for dir in ["/usr/bin", "/usr/local/bin", "/bin"] {
            let p = Path::new(dir).join(name);
            if p.is_file() {
                return Some(p);
            }
        }
        for root in linuxbrew_roots() {
            for sub in ["bin", "sbin"] {
                let p = root.join(sub).join(name);
                if p.is_file() {
                    return Some(p);
                }
            }
        }
        None
    })
}

fn linuxbrew_pkgconfig_path() -> Option<String> {
    let mut dirs: Vec<PathBuf> = std::env::var_os("PKG_CONFIG_PATH")
        .map(|v| std::env::split_paths(&v).collect())
        .unwrap_or_default();
    let initial_len = dirs.len();
    for root in linuxbrew_roots() {
        for rel in ["lib/pkgconfig", "share/pkgconfig"] {
            let d = root.join(rel);
            if d.is_dir() && !dirs.contains(&d) {
                dirs.push(d);
            }
        }
        for pkg in BREW_OPT_PKGS {
            let d = root.join("opt").join(pkg).join("lib").join("pkgconfig");
            if d.is_dir() && !dirs.contains(&d) {
                dirs.push(d);
            }
        }
    }
    if dirs.len() == initial_len {
        return None;
    }
    std::env::join_paths(&dirs)
        .ok()
        .map(|s| s.to_string_lossy().to_string())
}

fn pkg_config_exists(pkg_config: &Path, name: &str, extra_pc_path: Option<&str>) -> bool {
    let mut cmd = Command::new(pkg_config);
    cmd.args(["--exists", name])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(pc) = extra_pc_path {
        cmd.env("PKG_CONFIG_PATH", pc);
    }
    cmd.status().map(|s| s.success()).unwrap_or(false)
}

fn has_host_libgl() -> bool {
    const CANDIDATES: &[&str] = &[
        "/usr/lib64/libGL.so.1",
        "/usr/lib/x86_64-linux-gnu/libGL.so.1",
        "/usr/lib/aarch64-linux-gnu/libGL.so.1",
        "/usr/lib/libGL.so.1",
        "/lib64/libGL.so.1",
        "/lib/libGL.so.1",
    ];
    CANDIDATES.iter().any(|p| Path::new(p).exists())
}

fn header_exists_in_sys_or_brew(rel_headers: &[&str], brew_pkgs: &[&str]) -> bool {
    for rel in rel_headers {
        if Path::new("/usr/include").join(rel).is_file()
            || Path::new("/usr/local/include").join(rel).is_file()
        {
            return true;
        }
        for root in linuxbrew_roots() {
            if root.join("include").join(rel).is_file() {
                return true;
            }
            for pkg in brew_pkgs {
                if root
                    .join("opt")
                    .join(pkg)
                    .join("include")
                    .join(rel)
                    .is_file()
                {
                    return true;
                }
            }
        }
    }
    false
}

fn unquote_val(raw: &str) -> String {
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

fn parse_os_release_distro(content: &str) -> LinuxDistro {
    let mut id = String::new();
    let mut id_like = String::new();
    let mut ostree_ver = String::new();
    let mut variant_id = String::new();

    for line in content.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let val = unquote_val(v).to_ascii_lowercase();
        match k.trim() {
            "ID" => id = val,
            "ID_LIKE" => id_like = val,
            "OSTREE_VERSION" => ostree_ver = val,
            "VARIANT_ID" => variant_id = val,
            _ => {}
        }
    }

    let mut tokens: Vec<&str> = Vec::new();
    if !id.is_empty() {
        tokens.push(id.as_str());
    }
    tokens.extend(id_like.split_whitespace());

    if matches!(
        id.as_str(),
        "bazzite" | "aurora" | "bluefin" | "silverblue" | "kinoite" | "sericea" | "onyx" | "ublue"
    ) || !ostree_ver.is_empty()
        || [
            "bazzite",
            "silverblue",
            "kinoite",
            "atomic",
            "bluefin",
            "aurora",
            "sericea",
            "onyx",
        ]
        .iter()
        .any(|v| variant_id.contains(v))
    {
        return LinuxDistro::FedoraAtomic;
    }

    if tokens.iter().any(|t| {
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
            "fedora" | "rhel" | "centos" | "rocky" | "almalinux" | "nobara"
        )
    }) {
        LinuxDistro::Fedora
    } else {
        LinuxDistro::Unknown
    }
}

fn in_container() -> bool {
    Path::new("/run/.containerenv").exists() || Path::new("/.dockerenv").exists()
}

fn detect_distro() -> LinuxDistro {
    let mut distro = fs::read_to_string("/etc/os-release")
        .map(|s| parse_os_release_distro(&s))
        .unwrap_or(LinuxDistro::Unknown);

    if distro == LinuxDistro::Fedora
        && !in_container()
        && (Path::new("/run/ostree-booted").exists() || find_bin("rpm-ostree").is_some())
    {
        distro = LinuxDistro::FedoraAtomic;
    }

    if distro != LinuxDistro::Unknown {
        return distro;
    }

    if find_bin("pacman").is_some() {
        LinuxDistro::Arch
    } else if find_bin("apt-get").is_some() {
        LinuxDistro::Debian
    } else if !in_container()
        && (Path::new("/run/ostree-booted").exists() || find_bin("rpm-ostree").is_some())
    {
        LinuxDistro::FedoraAtomic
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
    let python = find_python().map(|(p, _)| p);
    let compiler = find_bin("clang").or_else(|| find_bin("gcc"));
    let pkg_config = find_bin("pkg-config").or_else(|| find_bin("pkgconf"));
    let cargo = find_cargo();
    let pc_path = linuxbrew_pkgconfig_path();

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

    type LibCheck = (
        &'static str,
        &'static [&'static str],
        &'static [&'static str],
        &'static [&'static str],
    );
    const LIB_CHECKS: &[LibCheck] = &[
        ("sdl2", &["sdl2"], &["SDL2/SDL.h"], &["sdl2-compat", "sdl2"]),
        ("gl", &["gl", "opengl"], &["GL/gl.h"], &["mesa"]),
        ("libpng", &["libpng"], &["png.h"], &["libpng"]),
        (
            "libturbojpeg",
            &["libturbojpeg"],
            &["turbojpeg.h"],
            &["jpeg-turbo"],
        ),
        ("libuv", &["libuv"], &["uv.h"], &["libuv"]),
        ("zlib", &["zlib"], &["zlib.h"], &["zlib", "zlib-ng-compat"]),
    ];

    for (label, pc_names, rel_headers, brew_pkgs) in LIB_CHECKS {
        let pc_ok = pkg_config
            .as_deref()
            .map(|pc| {
                pc_names
                    .iter()
                    .any(|n| pkg_config_exists(pc, n, pc_path.as_deref()))
            })
            .unwrap_or(false);
        let hdr_ok = header_exists_in_sys_or_brew(rel_headers, brew_pkgs);
        let fallback_ok = *label == "gl" && has_host_libgl();
        if !pc_ok && !hdr_ok && !fallback_ok {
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

fn brew_formulae_for_missing(missing: &[String]) -> Vec<String> {
    let mut formulae = Vec::new();
    let mut push = |name: &str| {
        if !formulae.iter().any(|f| f == name) {
            formulae.push(name.to_string());
        }
    };
    for item in missing {
        match item.as_str() {
            "python3 (>=3.11)" => push("python@3.12"),
            "clang/gcc" => push("gcc"),
            "pkg-config" => push("pkgconf"),
            "sdl2" => push("sdl2-compat"),
            "gl" => push("mesa"),
            "libpng" => push("libpng"),
            "libturbojpeg" => push("jpeg-turbo"),
            "libuv" => push("libuv"),
            "zlib" => push("zlib"),
            _ => {}
        }
    }
    formulae
}

fn distro_command(distro: LinuxDistro) -> Option<(String, Vec<String>, String)> {
    match distro {
        LinuxDistro::Arch => {
            let pkgs = [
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
            let mut args = vec!["-S".into(), "--needed".into(), "--noconfirm".into()];
            args.extend(pkgs.iter().map(|s| (*s).to_string()));
            let human = format!("sudo pacman -S --needed --noconfirm {}", pkgs.join(" "));
            Some(("pacman".into(), args, human))
        }
        LinuxDistro::Debian => {
            let pkgs = [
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
            let script = format!("apt-get update && apt-get install -y {}", pkgs.join(" "));
            let human = format!("sudo {script}");
            Some(("sh".into(), vec!["-c".into(), script], human))
        }
        LinuxDistro::Fedora => {
            let pkgs = [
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
            let mut args = vec!["install".into(), "-y".into()];
            args.extend(pkgs.iter().map(|s| (*s).to_string()));
            let human = format!("sudo dnf install -y {}", pkgs.join(" "));
            Some(("dnf".into(), args, human))
        }
        LinuxDistro::FedoraAtomic | LinuxDistro::Unknown => None,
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

    let distro = detect_distro();
    if distro == LinuxDistro::FedoraAtomic {
        let formulae = brew_formulae_for_missing(&status.missing_system);
        if formulae.is_empty() {
            return Ok(());
        }
        let human = format!("brew install {}", formulae.join(" "));
        let Some(brew) = find_brew() else {
            return Err(format!(
                "Immutable Linux (Bazzite / Fedora Atomic) detected, but Homebrew (`brew`) was not found.\n\
                 Install Homebrew from https://brew.sh (no reboot required) and run:\n  {human}"
            ));
        };
        println!(
            "Installing missing packages user-locally via Homebrew (no root/reboot required): {}",
            formulae.join(" ")
        );
        let mut args = vec!["install".to_string()];
        args.extend(formulae);
        let rc = run_prefixed(
            &brew,
            &args,
            None,
            &[("HOMEBREW_NO_AUTO_UPDATE", "1".to_string())],
            "  [brew]",
        )?;
        if rc != 0 {
            return Err(format!(
                "`brew install` exited with code {rc}. Run manually:\n  {human}"
            ));
        }
        return Ok(());
    }

    let Some((prog, prog_args, human)) = distro_command(distro) else {
        return Err(format!(
            "Unsupported Linux package manager. Install manually: {}",
            status.missing_system.join(", ")
        ));
    };

    let has_display =
        std::env::var_os("DISPLAY").is_some() || std::env::var_os("WAYLAND_DISPLAY").is_some();
    let (exec_path, exec_args) = if is_root() {
        (
            find_bin(&prog).unwrap_or_else(|| PathBuf::from(&prog)),
            prog_args,
        )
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

    let rc = run_prefixed(&exec_path, &exec_args, None, &[], "  [pkg]")?;
    if rc != 0 {
        return Err(format!(
            "System package install exited with code {rc}. Run manually:\n  {human}"
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_bazzite_and_fedora_atomic_without_breaking_other_distros() {
        let bazzite = "NAME=\"Bazzite\"\nID=bazzite\nID_LIKE=\"fedora\"\nOSTREE_VERSION='43.20260420.0'\nVARIANT_ID=bazzite-deck\n";
        assert_eq!(parse_os_release_distro(bazzite), LinuxDistro::FedoraAtomic);

        let silverblue = "NAME=\"Fedora Linux\"\nID=fedora\nVARIANT_ID=silverblue\nOSTREE_VERSION='42.20250501.0'\n";
        assert_eq!(
            parse_os_release_distro(silverblue),
            LinuxDistro::FedoraAtomic
        );

        let fedora_ws = "NAME=\"Fedora Linux\"\nID=fedora\nVARIANT_ID=workstation\n";
        assert_eq!(parse_os_release_distro(fedora_ws), LinuxDistro::Fedora);

        let cachy = "NAME=\"CachyOS Linux\"\nID=cachyos\nID_LIKE=arch\n";
        assert_eq!(parse_os_release_distro(cachy), LinuxDistro::Arch);

        let ubuntu = "NAME=\"Ubuntu\"\nID=ubuntu\nID_LIKE=debian\n";
        assert_eq!(parse_os_release_distro(ubuntu), LinuxDistro::Debian);
    }

    #[test]
    fn maps_missing_deps_to_homebrew_formulae() {
        let missing = vec![
            "sdl2".to_string(),
            "libpng".to_string(),
            "libturbojpeg".to_string(),
            "libuv".to_string(),
        ];
        assert_eq!(
            brew_formulae_for_missing(&missing),
            vec!["sdl2-compat", "libpng", "jpeg-turbo", "libuv"]
        );
    }
}
