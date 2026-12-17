use super::{find_cargo, run_prefixed, DepStatus};
use dopamine_launcher_core::find_python;
use dopamine_launcher_core::linux_deps::{
    detect_distro, find_brew, find_linux_bin as find_bin, probe_missing_dev_libs, LinuxDistro,
};
use std::path::PathBuf;
use std::process::{Command, Stdio};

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
    missing.extend(probe_missing_dev_libs(pkg_config.as_deref()));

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

    let (distro, _) = detect_distro();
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
    use dopamine_launcher_core::linux_deps::parse_os_release;

    #[test]
    fn detects_bazzite_and_fedora_atomic_without_breaking_other_distros() {
        let bazzite = "NAME=\"Bazzite\"\nID=bazzite\nID_LIKE=\"fedora\"\nOSTREE_VERSION='43.20260420.0'\nVARIANT_ID=bazzite-deck\n";
        assert_eq!(parse_os_release(bazzite).0, LinuxDistro::FedoraAtomic);

        let silverblue = "NAME=\"Fedora Linux\"\nID=fedora\nVARIANT_ID=silverblue\nOSTREE_VERSION='42.20250501.0'\n";
        assert_eq!(parse_os_release(silverblue).0, LinuxDistro::FedoraAtomic);

        let fedora_ws = "NAME=\"Fedora Linux\"\nID=fedora\nVARIANT_ID=workstation\n";
        assert_eq!(parse_os_release(fedora_ws).0, LinuxDistro::Fedora);

        let cachy = "NAME=\"CachyOS Linux\"\nID=cachyos\nID_LIKE=arch\n";
        assert_eq!(parse_os_release(cachy).0, LinuxDistro::Arch);

        let ubuntu = "NAME=\"Ubuntu\"\nID=ubuntu\nID_LIKE=debian\n";
        assert_eq!(parse_os_release(ubuntu).0, LinuxDistro::Debian);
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
