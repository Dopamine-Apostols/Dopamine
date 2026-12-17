use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LinuxDistro {
    Arch,
    Debian,
    Fedora,
    FedoraAtomic,
    Unknown,
}

impl LinuxDistro {
    pub fn label(self) -> &'static str {
        match self {
            LinuxDistro::Arch => "Arch / CachyOS",
            LinuxDistro::Debian => "Debian / Ubuntu",
            LinuxDistro::Fedora => "Fedora / RHEL",
            LinuxDistro::FedoraAtomic => "Bazzite / Fedora Atomic",
            LinuxDistro::Unknown => "Linux (Unsupported pkg manager)",
        }
    }

    pub fn pkg_manager(self) -> Option<&'static str> {
        match self {
            LinuxDistro::Arch => Some("pacman"),
            LinuxDistro::Debian => Some("apt-get"),
            LinuxDistro::Fedora => Some("dnf"),
            LinuxDistro::FedoraAtomic => Some("brew"),
            LinuxDistro::Unknown => None,
        }
    }

    pub fn needs_elevation(self) -> bool {
        !matches!(self, LinuxDistro::FedoraAtomic)
    }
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

pub type LibCheck = (
    &'static str,
    &'static [&'static str],
    &'static [&'static str],
    &'static [&'static str],
);

pub const LIB_CHECKS: &[LibCheck] = &[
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

pub fn linuxbrew_roots() -> Vec<PathBuf> {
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

pub fn find_linux_bin(name: &str) -> Option<PathBuf> {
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
    for root in linuxbrew_roots() {
        for sub in ["bin", "sbin"] {
            let cand = root.join(sub).join(name);
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    None
}

pub fn find_brew() -> Option<PathBuf> {
    for root in linuxbrew_roots() {
        let cand = root.join("bin").join("brew");
        if cand.is_file() {
            return Some(cand);
        }
    }
    find_linux_bin("brew")
}

pub fn linuxbrew_pkgconfig_path() -> Option<String> {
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

pub fn pkg_config_exists(pkg_config: &Path, name: &str, extra_pc_path: Option<&str>) -> bool {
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

pub fn has_host_libgl() -> bool {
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

pub fn header_exists_in_sys_or_brew(rel_headers: &[&str], brew_pkgs: &[&str]) -> bool {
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

pub fn probe_missing_dev_libs(pkg_config: Option<&Path>) -> Vec<String> {
    let pc_path = linuxbrew_pkgconfig_path();
    let mut missing = Vec::new();
    for (label, pc_names, rel_headers, brew_pkgs) in LIB_CHECKS {
        let pc_ok = pkg_config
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
    missing
}

pub fn unquote_os_release_value(raw: &str) -> String {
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
    let mut ostree_ver = String::new();
    let mut variant_id = String::new();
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
            "OSTREE_VERSION" => ostree_ver = val.to_ascii_lowercase(),
            "VARIANT_ID" => variant_id = val.to_ascii_lowercase(),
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

    let distro = if matches!(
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
        LinuxDistro::FedoraAtomic
    } else if tokens.iter().any(|t| {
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

fn in_container() -> bool {
    Path::new("/run/.containerenv").exists() || Path::new("/.dockerenv").exists()
}

pub fn detect_distro() -> (LinuxDistro, String) {
    let (mut distro, mut name) = fs::read_to_string("/etc/os-release")
        .map(|s| parse_os_release(&s))
        .unwrap_or((LinuxDistro::Unknown, "Linux".to_string()));

    if distro == LinuxDistro::Fedora
        && !in_container()
        && (Path::new("/run/ostree-booted").exists() || find_linux_bin("rpm-ostree").is_some())
    {
        distro = LinuxDistro::FedoraAtomic;
    }

    if distro == LinuxDistro::Unknown {
        if find_linux_bin("pacman").is_some() {
            distro = LinuxDistro::Arch;
        } else if find_linux_bin("apt-get").is_some() {
            distro = LinuxDistro::Debian;
        } else if !in_container()
            && (Path::new("/run/ostree-booted").exists() || find_linux_bin("rpm-ostree").is_some())
        {
            distro = LinuxDistro::FedoraAtomic;
        } else if find_linux_bin("dnf").is_some() {
            distro = LinuxDistro::Fedora;
        }
        if name == "Linux" {
            name = distro.label().to_string();
        }
    }
    (distro, name)
}
