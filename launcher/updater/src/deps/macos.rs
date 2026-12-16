use super::{find_cargo, find_in_path, run_prefixed, DepStatus};
use dopamine_launcher_core::find_python;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const BREW_FORMULAE: &[&str] = &["sdl2-compat", "libpng", "jpeg-turbo", "libuv", "zlib"];

fn find_brew() -> Option<PathBuf> {
    for p in ["/opt/homebrew/bin/brew", "/usr/local/bin/brew"] {
        let pb = PathBuf::from(p);
        if pb.is_file() {
            return Some(pb);
        }
    }
    find_in_path("brew")
}

fn missing_brew_formulae() -> Vec<String> {
    let opt_dirs = [Path::new("/opt/homebrew/opt"), Path::new("/usr/local/opt")];
    let has = |pkg: &str| opt_dirs.iter().any(|d| d.join(pkg).exists());
    let mut missing = Vec::new();
    for &pkg in BREW_FORMULAE {
        let ok = if pkg == "sdl2-compat" {
            has("sdl2-compat") || has("sdl2")
        } else {
            has(pkg)
        };
        if !ok {
            missing.push(pkg.to_string());
        }
    }
    missing
}

pub fn probe() -> DepStatus {
    let python = find_python().map(|(p, _)| p);
    let compiler = find_in_path("clang").or_else(|| {
        let p = PathBuf::from("/usr/bin/clang");
        p.is_file().then_some(p)
    });
    let cargo = find_cargo();
    let mut missing = Vec::new();
    if compiler.is_none() {
        missing.push("xcode-clt".to_string());
    }
    if python.is_none() {
        missing.push("python@3.12".to_string());
    }
    missing.extend(missing_brew_formulae());

    DepStatus {
        python,
        compiler,
        cargo,
        missing_system: missing,
    }
}

pub fn ensure_system_deps() -> Result<(), String> {
    let status = probe();
    if status.compiler.is_none() {
        let _ = Command::new("xcode-select")
            .arg("--install")
            .stdin(Stdio::null())
            .spawn();
        return Err(
            "Xcode Command Line Tools are missing. Complete `xcode-select --install`, then retry."
                .to_string(),
        );
    }

    let mut to_install: Vec<String> = Vec::new();
    if status.python.is_none() {
        to_install.push("python@3.12".to_string());
    }
    to_install.extend(missing_brew_formulae());

    if to_install.is_empty() {
        println!("macOS Homebrew & Python dependencies are already installed.");
        return Ok(());
    }

    let brew = find_brew().ok_or_else(|| {
        format!(
            "Homebrew not found to install missing macOS libraries ({}). Install Homebrew from https://brew.sh and retry.",
            to_install.join(", ")
        )
    })?;
    println!(
        "Installing missing Homebrew formulae: {}",
        to_install.join(" ")
    );
    let mut args = vec!["install".to_string()];
    args.extend(to_install);
    let rc = run_prefixed(
        &brew,
        &args,
        None,
        &[("HOMEBREW_NO_AUTO_UPDATE", "1".to_string())],
        "  [brew]",
    )?;
    if rc != 0 {
        return Err(format!("`brew install` exited with code {rc}"));
    }
    Ok(())
}
