use super::{find_cargo, hide_window, run_streamed, DepStatus};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const MSYS2_PACKAGES: &[&str] = &[
    "mingw-w64-clang-x86_64-clang",
    "mingw-w64-clang-x86_64-lld",
    "mingw-w64-clang-x86_64-llvm",
    "mingw-w64-clang-x86_64-libpng",
    "mingw-w64-clang-x86_64-libjpeg-turbo",
    "mingw-w64-clang-x86_64-libuv",
    "mingw-w64-clang-x86_64-zlib",
];

const REQUIRED_STATIC_LIBS: &[&str] = &["libpng.a", "libturbojpeg.a", "libuv.a", "libz.a"];

fn probe_python_exe(exe: &Path) -> bool {
    if !exe.is_file() {
        return false;
    }
    if exe.to_string_lossy().to_ascii_lowercase().contains("windowsapps") {
        return false;
    }
    let mut cmd = Command::new(exe);
    hide_window(&mut cmd);
    cmd.args([
        "-c",
        "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)",
    ])
    .stdin(Stdio::null())
    .stdout(Stdio::null())
    .stderr(Stdio::null())
    .status()
    .map(|s| s.success())
    .unwrap_or(false)
}

fn find_python() -> Option<PathBuf> {
    let mut cands = Vec::new();
    if let Ok(explicit) = std::env::var("DOPAMINE_PYTHON") {
        let t = explicit.trim();
        if !t.is_empty() {
            cands.push(PathBuf::from(t));
        }
    }
    if let Ok(path_var) = std::env::var("PATH") {
        for dir in path_var.split(';') {
            if !dir.is_empty() && !dir.to_ascii_lowercase().contains("windowsapps") {
                cands.push(PathBuf::from(dir).join("python.exe"));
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
    for root in roots {
        if let Ok(rd) = fs::read_dir(&root) {
            let mut sub: Vec<PathBuf> = rd
                .flatten()
                .filter(|e| {
                    e.file_name()
                        .to_string_lossy()
                        .to_ascii_lowercase()
                        .starts_with("python3")
                })
                .map(|e| e.path().join("python.exe"))
                .collect();
            sub.sort();
            sub.reverse();
            cands.extend(sub);
        }
    }
    cands.into_iter().find(|p| probe_python_exe(p))
}

pub fn probe() -> DepStatus {
    let python = find_python();
    let root = PathBuf::from(r"C:\msys64");
    let clang = root.join("clang64").join("bin").join("clang.exe");
    let ar = root.join("clang64").join("bin").join("llvm-ar.exe");
    let lib_dir = root.join("clang64").join("lib");
    let libs_ok = clang.is_file()
        && ar.is_file()
        && REQUIRED_STATIC_LIBS
            .iter()
            .all(|l| lib_dir.join(l).is_file());

    let mut missing = Vec::new();
    if python.is_none() {
        missing.push("python3.12".to_string());
    }
    if !libs_ok {
        missing.push("msys2-clang64".to_string());
    }

    DepStatus {
        python,
        compiler: clang.is_file().then_some(clang),
        cargo: find_cargo(),
        missing_system: missing,
    }
}

pub fn ensure_system_deps() -> Result<(), String> {
    let status = probe();
    if status.python.is_none() {
        println!("Python 3.11+ not found; installing Python 3.12 (user scope) via winget...");
        let _ = run_streamed(
            Path::new("winget"),
            &[
                "install".into(),
                "--id".into(),
                "Python.Python.3.12".into(),
                "--scope".into(),
                "user".into(),
                "--silent".into(),
                "--accept-package-agreements".into(),
                "--accept-source-agreements".into(),
            ],
            None,
            &[],
            "  [winget]",
        );
        if find_python().is_none() {
            return Err(
                "Python 3.11+ installation did not complete. Install Python 3.12 and retry."
                    .to_string(),
            );
        }
    } else {
        println!(
            "Python ready: {}",
            status.python.as_ref().unwrap().display()
        );
    }

    if !status.missing_system.iter().any(|m| m == "msys2-clang64") {
        println!("MSYS2 CLANG64 compiler and static HashLink libraries are already installed.");
        return Ok(());
    }

    let bash = PathBuf::from(r"C:\msys64\usr\bin\bash.exe");
    if !bash.is_file() {
        println!("MSYS2 not found; installing MSYS2 via winget...");
        let _ = run_streamed(
            Path::new("winget"),
            &[
                "install".into(),
                "--id".into(),
                "MSYS2.MSYS2".into(),
                "--silent".into(),
                "--accept-package-agreements".into(),
                "--accept-source-agreements".into(),
            ],
            None,
            &[],
            "  [winget]",
        );
    }
    if !bash.is_file() {
        return Err(
            "MSYS2 was not found at C:\\msys64. Install MSYS2 and re-run the updater.".to_string(),
        );
    }

    let pacman_cmd = format!("pacman -Sy --needed --noconfirm {}", MSYS2_PACKAGES.join(" "));
    println!("Updating MSYS2 CLANG64 compiler & static libraries...");
    let rc = run_streamed(
        &bash,
        &["-lc".into(), pacman_cmd],
        None,
        &[
            ("MSYSTEM", "CLANG64".to_string()),
            ("CHERE_INVOKING", "1".to_string()),
        ],
        "  [pacman]",
    )?;
    if rc != 0 {
        return Err(format!("MSYS2 pacman exited with code {rc}"));
    }
    Ok(())
}
