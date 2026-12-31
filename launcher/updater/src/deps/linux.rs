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

fn collect_missing_system(
    has_python: bool,
    has_compiler: bool,
    has_pkg_config: bool,
    missing_dev_libs: Vec<String>,
) -> Vec<String> {
    let mut missing = Vec::new();
    if !has_python {
        missing.push("python3 (>=3.11)".to_string());
    }
    if !has_compiler {
        missing.push("clang/gcc".to_string());
    }
    if !has_pkg_config {
        missing.push("pkg-config".to_string());
    }
    missing.extend(missing_dev_libs);
    missing
}

pub fn probe() -> DepStatus {
    let python = find_python().map(|(p, _)| p);
    let compiler = find_bin("clang").or_else(|| find_bin("gcc"));
    let pkg_config = find_bin("pkg-config").or_else(|| find_bin("pkgconf"));
    let cargo = find_cargo();

    let missing = collect_missing_system(
        python.is_some(),
        compiler.is_some(),
        pkg_config.is_some(),
        probe_missing_dev_libs(pkg_config.as_deref()),
    );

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

fn plan_fedora_atomic_brew(
    missing: &[String],
    brew: Option<PathBuf>,
) -> Result<Option<(PathBuf, Vec<String>, String)>, String> {
    let formulae = brew_formulae_for_missing(missing);
    if formulae.is_empty() {
        return Ok(None);
    }
    let human = format!("brew install {}", formulae.join(" "));
    let Some(brew_path) = brew else {
        return Err(format!(
            "Immutable Linux (Bazzite / Fedora Atomic) detected, but Homebrew (`brew`) was not found.\n\
             Install Homebrew from https://brew.sh (no reboot required) and run:\n  {human}"
        ));
    };
    let mut args = vec!["install".to_string()];
    args.extend(formulae);
    Ok(Some((brew_path, args, human)))
}

struct ElevationTools {
    prog_path: Option<PathBuf>,
    pkexec: Option<PathBuf>,
    sudo: Option<PathBuf>,
}

fn select_elevation_command(
    prog: String,
    prog_args: Vec<String>,
    human: &str,
    root: bool,
    has_display: bool,
    tools: ElevationTools,
) -> Result<(PathBuf, Vec<String>), String> {
    if root {
        Ok((
            tools.prog_path.unwrap_or_else(|| PathBuf::from(&prog)),
            prog_args,
        ))
    } else if has_display && tools.pkexec.is_some() {
        let mut full = vec![prog];
        full.extend(prog_args);
        Ok((tools.pkexec.unwrap(), full))
    } else if let Some(sudo) = tools.sudo {
        let mut full = vec![prog];
        full.extend(prog_args);
        Ok((sudo, full))
    } else if let Some(pkexec) = tools.pkexec {
        let mut full = vec![prog];
        full.extend(prog_args);
        Ok((pkexec, full))
    } else {
        Err(format!(
            "Cannot elevate to install missing packages. Run manually:\n  {human}"
        ))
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
        let Some((brew, args, human)) =
            plan_fedora_atomic_brew(&status.missing_system, find_brew())?
        else {
            return Ok(());
        };
        println!(
            "Installing missing packages user-locally via Homebrew (no root/reboot required): {}",
            args[1..].join(" ")
        );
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
    let root = is_root();
    let tools = ElevationTools {
        prog_path: if root { find_bin(&prog) } else { None },
        pkexec: if root { None } else { find_bin("pkexec") },
        sudo: if root { None } else { find_bin("sudo") },
    };
    let (exec_path, exec_args) =
        select_elevation_command(prog, prog_args, &human, root, has_display, tools)?;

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
    use crate::test_support::EnvGuard;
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
    fn maps_all_missing_deps_to_homebrew_formulae_with_dedup() {
        let missing: Vec<String> = [
            "python3 (>=3.11)",
            "clang/gcc",
            "pkg-config",
            "sdl2",
            "gl",
            "libpng",
            "libturbojpeg",
            "libuv",
            "zlib",
            "sdl2",
            "unknown-ignored",
        ]
        .iter()
        .map(|s| (*s).to_string())
        .collect();
        assert_eq!(
            brew_formulae_for_missing(&missing),
            vec![
                "python@3.12",
                "gcc",
                "pkgconf",
                "sdl2-compat",
                "mesa",
                "libpng",
                "jpeg-turbo",
                "libuv",
                "zlib",
            ]
        );
        assert!(brew_formulae_for_missing(&[]).is_empty());
        assert!(brew_formulae_for_missing(&["unmapped".to_string()]).is_empty());
    }

    #[test]
    fn collect_missing_system_reports_missing_tools_and_dev_libs() {
        assert!(collect_missing_system(true, true, true, vec![]).is_empty());

        let all_missing = collect_missing_system(
            false,
            false,
            false,
            vec!["sdl2".to_string(), "zlib".to_string()],
        );
        assert_eq!(
            all_missing,
            vec![
                "python3 (>=3.11)",
                "clang/gcc",
                "pkg-config",
                "sdl2",
                "zlib"
            ]
        );

        let partial = collect_missing_system(true, false, true, vec!["libuv".to_string()]);
        assert_eq!(partial, vec!["clang/gcc", "libuv"]);
    }

    #[test]
    fn distro_command_builds_expected_commands_for_all_distros() {
        let (prog, args, human) = distro_command(LinuxDistro::Arch).expect("arch cmd");
        assert_eq!(prog, "pacman");
        assert_eq!(&args[..3], &["-S", "--needed", "--noconfirm"]);
        assert!(args.iter().any(|a| a == "sdl2"));
        assert!(args.iter().any(|a| a == "libjpeg-turbo"));
        assert!(args.iter().any(|a| a == "ttf-dejavu"));
        assert!(human.starts_with("sudo pacman -S --needed --noconfirm "));

        let (prog, args, human) = distro_command(LinuxDistro::Debian).expect("debian cmd");
        assert_eq!(prog, "sh");
        assert_eq!(args.len(), 2);
        assert_eq!(args[0], "-c");
        assert!(args[1].starts_with("apt-get update && apt-get install -y "));
        assert!(args[1].contains("libsdl2-dev"));
        assert!(args[1].contains("libturbojpeg0-dev"));
        assert!(args[1].contains("libssl-dev"));
        assert!(human.starts_with("sudo apt-get update && apt-get install -y "));

        let (prog, args, human) = distro_command(LinuxDistro::Fedora).expect("fedora cmd");
        assert_eq!(prog, "dnf");
        assert_eq!(&args[..2], &["install", "-y"]);
        assert!(args.iter().any(|a| a == "SDL2-devel"));
        assert!(args.iter().any(|a| a == "mesa-libGL-devel"));
        assert!(args.iter().any(|a| a == "turbojpeg-devel"));
        assert!(args.iter().any(|a| a == "pkgconf-pkg-config"));
        assert!(human.starts_with("sudo dnf install -y "));

        assert!(distro_command(LinuxDistro::FedoraAtomic).is_none());
        assert!(distro_command(LinuxDistro::Unknown).is_none());
    }

    #[test]
    fn plan_fedora_atomic_brew_handles_empty_missing_brew_and_ready_plan() {
        // Nothing mappable -> Ok(None)
        assert_eq!(
            plan_fedora_atomic_brew(&["unmapped".to_string()], None).unwrap(),
            None
        );

        let missing = vec!["sdl2".to_string(), "libuv".to_string()];

        // Missing brew binary -> descriptive Err with manual command
        let err = plan_fedora_atomic_brew(&missing, None).expect_err("missing brew");
        assert!(
            err.contains("Homebrew (`brew`) was not found"),
            "err: {err}"
        );
        assert!(err.contains("brew install sdl2-compat libuv"), "err: {err}");

        // Brew found -> returns Ok(Some((brew, ["install", ...], human)))
        let brew = PathBuf::from("/home/linuxbrew/.linuxbrew/bin/brew");
        let (path, args, human) = plan_fedora_atomic_brew(&missing, Some(brew.clone()))
            .expect("brew plan ok")
            .expect("some plan");
        assert_eq!(path, brew);
        assert_eq!(args, vec!["install", "sdl2-compat", "libuv"]);
        assert_eq!(human, "brew install sdl2-compat libuv");
    }

    #[test]
    fn select_elevation_command_covers_root_pkexec_sudo_and_failure() {
        let base_args = vec!["install".to_string(), "-y".to_string(), "sdl2".to_string()];
        let human = "sudo dnf install -y sdl2";

        // 1. Root with resolved prog path
        let (exe, args) = select_elevation_command(
            "dnf".to_string(),
            base_args.clone(),
            human,
            true,
            true,
            ElevationTools {
                prog_path: Some(PathBuf::from("/usr/bin/dnf")),
                pkexec: Some(PathBuf::from("/usr/bin/pkexec")),
                sudo: Some(PathBuf::from("/usr/bin/sudo")),
            },
        )
        .expect("root resolved");
        assert_eq!(exe, PathBuf::from("/usr/bin/dnf"));
        assert_eq!(args, base_args);

        // 2. Root without resolved prog path falls back to bare program name
        let (exe, args) = select_elevation_command(
            "dnf".to_string(),
            base_args.clone(),
            human,
            true,
            false,
            ElevationTools {
                prog_path: None,
                pkexec: None,
                sudo: None,
            },
        )
        .expect("root fallback");
        assert_eq!(exe, PathBuf::from("dnf"));
        assert_eq!(args, base_args);

        // 3. Non-root with display prefers pkexec over sudo
        let (exe, args) = select_elevation_command(
            "dnf".to_string(),
            base_args.clone(),
            human,
            false,
            true,
            ElevationTools {
                prog_path: None,
                pkexec: Some(PathBuf::from("/usr/bin/pkexec")),
                sudo: Some(PathBuf::from("/usr/bin/sudo")),
            },
        )
        .expect("pkexec with display");
        assert_eq!(exe, PathBuf::from("/usr/bin/pkexec"));
        assert_eq!(args, vec!["dnf", "install", "-y", "sdl2"]);

        // 4. Non-root headless prefers sudo over pkexec
        let (exe, args) = select_elevation_command(
            "dnf".to_string(),
            base_args.clone(),
            human,
            false,
            false,
            ElevationTools {
                prog_path: None,
                pkexec: Some(PathBuf::from("/usr/bin/pkexec")),
                sudo: Some(PathBuf::from("/usr/bin/sudo")),
            },
        )
        .expect("sudo headless");
        assert_eq!(exe, PathBuf::from("/usr/bin/sudo"));
        assert_eq!(args, vec!["dnf", "install", "-y", "sdl2"]);

        // 5. Non-root headless without sudo falls back to pkexec
        let (exe, args) = select_elevation_command(
            "dnf".to_string(),
            base_args.clone(),
            human,
            false,
            false,
            ElevationTools {
                prog_path: None,
                pkexec: Some(PathBuf::from("/usr/bin/pkexec")),
                sudo: None,
            },
        )
        .expect("pkexec fallback");
        assert_eq!(exe, PathBuf::from("/usr/bin/pkexec"));
        assert_eq!(args, vec!["dnf", "install", "-y", "sdl2"]);

        // 6. Non-root with neither sudo nor pkexec returns manual instructions error
        let err = select_elevation_command(
            "dnf".to_string(),
            base_args,
            human,
            false,
            false,
            ElevationTools {
                prog_path: None,
                pkexec: None,
                sudo: None,
            },
        )
        .expect_err("no elevation tools");
        assert!(err.contains("Cannot elevate"), "err: {err}");
        assert!(err.contains(human), "err: {err}");
    }

    #[test]
    fn is_root_and_probe_are_consistent() {
        let _env = EnvGuard::lock();
        let uid = Command::new("id")
            .arg("-u")
            .output()
            .ok()
            .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string());
        assert_eq!(is_root(), uid.as_deref() == Some("0"));

        let status = probe();
        assert_eq!(
            status.python.is_none(),
            status
                .missing_system
                .iter()
                .any(|s| s == "python3 (>=3.11)")
        );
        assert_eq!(
            status.compiler.is_none(),
            status.missing_system.iter().any(|s| s == "clang/gcc")
        );
    }
}
