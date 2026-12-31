use dopamine_launcher_core::updater::{
    https_download_file, set_executable_0755, validate_release_tag, validate_repo_slug,
    write_version_stamp, InstalledVersionStamp,
};
use flate2::read::GzDecoder;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};

const ALLOWED_ROOT_FILES: &[&str] = &[
    "dopamine.py",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_LICENSES.md",
    ".gitignore",
];

const ALLOWED_TOP_DIRS: &[&str] = &["docs", "pipeline", "native", "engine", "launcher"];

const FORBIDDEN_EXTENSIONS: &[&str] = &[
    "swf", "swz", "anm", "bnk", "wem", "abc", "hl", "hdll", "dll", "dylib", "so", "a", "o", "obj",
    "lib", "pdb", "dmg", "exe",
];

#[cfg(windows)]
fn hide_window(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
fn hide_window(_cmd: &mut Command) {}

fn run_git(root: &Path, args: &[&str]) -> Result<String, String> {
    println!("$ git {}", args.join(" "));
    let mut cmd = Command::new("git");
    hide_window(&mut cmd);
    let out = cmd
        .args(args)
        .current_dir(root)
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("failed to run git {}: {e}", args.join(" ")))?;
    let stdout = String::from_utf8_lossy(&out.stdout).into_owned();
    let stderr = String::from_utf8_lossy(&out.stderr).into_owned();
    for line in stdout.lines() {
        if !line.trim().is_empty() {
            println!("  {line}");
        }
    }
    if !out.status.success() {
        return Err(format!(
            "git {} failed ({}): {}",
            args.join(" "),
            out.status,
            stderr.trim()
        ));
    }
    Ok(stdout.trim().to_string())
}

fn git_succeeds(root: &Path, args: &[&str]) -> bool {
    let mut cmd = Command::new("git");
    hide_window(&mut cmd);
    cmd.args(args)
        .current_dir(root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn has_git_binary() -> bool {
    let mut cmd = Command::new("git");
    hide_window(&mut cmd);
    cmd.arg("--version")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub fn pull_modifications(
    root: &Path,
    repo: &str,
    target_tag: &str,
    allow_dirty: bool,
) -> Result<InstalledVersionStamp, String> {
    if root.join(".git").exists() && has_git_binary() {
        pull_via_git(root, repo, target_tag, allow_dirty)
    } else {
        pull_via_release_tarball(root, repo, target_tag)
    }
}

fn pull_via_git(
    root: &Path,
    repo: &str,
    target_tag: &str,
    allow_dirty: bool,
) -> Result<InstalledVersionStamp, String> {
    let dirty = run_git(root, &["status", "--porcelain"])?;
    if !dirty.is_empty() {
        if allow_dirty {
            println!("Warning: git working tree has uncommitted changes; skipping git pull (--allow-dirty).");
            let commit = run_git(root, &["rev-parse", "--short", "HEAD"]).unwrap_or_default();
            let stamp = InstalledVersionStamp {
                tag: target_tag.to_string(),
                commit,
                updated_at: unix_timestamp_string(),
                source: "git-dirty".to_string(),
            };
            write_version_stamp(root, &stamp)?;
            return Ok(stamp);
        }
        return Err(
            "Git working tree has uncommitted local changes. Commit or stash them before updating (or pass --allow-dirty)."
                .to_string(),
        );
    }

    if repo == "Dopamine-Apostols/Dopamine" {
        if let Ok(url) = run_git(root, &["remote", "get-url", "origin"]) {
            if url.contains("Pepituwu/DopamineBH") {
                let new_url = format!("https://github.com/{repo}.git");
                let _ = run_git(root, &["remote", "set-url", "origin", &new_url]);
            }
        }
    }

    run_git(root, &["fetch", "--tags", "--prune", "origin"])?;

    let branch = run_git(root, &["rev-parse", "--abbrev-ref", "HEAD"])
        .unwrap_or_else(|_| "HEAD".to_string());

    if !target_tag.is_empty() && git_succeeds(root, &["rev-parse", "--verify", target_tag]) {
        if branch != "HEAD" {
            if git_succeeds(root, &["merge-base", "--is-ancestor", "HEAD", target_tag]) {
                run_git(root, &["merge", "--ff-only", target_tag])?;
            } else if git_succeeds(root, &["merge-base", "--is-ancestor", target_tag, "HEAD"]) {
                println!("Branch '{branch}' already contains {target_tag}; pulling branch fast-forward if available.");
                if git_succeeds(
                    root,
                    &["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
                ) {
                    run_git(root, &["pull", "--ff-only"])?;
                }
            } else {
                return Err(format!(
                    "Local branch '{branch}' has diverged from release tag {target_tag}. Reconcile your branch manually before updating."
                ));
            }
        } else {
            run_git(root, &["checkout", target_tag])?;
        }
    } else if branch != "HEAD" {
        run_git(root, &["pull", "--ff-only"])?;
    } else {
        return Err(
            "Repository is in detached HEAD state and no valid target release tag was found."
                .to_string(),
        );
    }

    let commit = run_git(root, &["rev-parse", "--short", "HEAD"]).unwrap_or_default();
    let stamp = InstalledVersionStamp {
        tag: target_tag.to_string(),
        commit,
        updated_at: unix_timestamp_string(),
        source: "git".to_string(),
    };
    write_version_stamp(root, &stamp)?;
    Ok(stamp)
}

fn pull_via_release_tarball(
    root: &Path,
    repo: &str,
    target_tag: &str,
) -> Result<InstalledVersionStamp, String> {
    if target_tag.trim().is_empty() {
        return Err("Target release tag is required for standalone tarball update.".to_string());
    }
    validate_release_tag(target_tag)?;
    validate_repo_slug(repo)?;
    let url = format!("https://github.com/{repo}/archive/refs/tags/{target_tag}.tar.gz");
    let archive_path = root
        .join("build")
        .join("updater")
        .join(format!("source-{target_tag}.tar.gz"));
    println!("Downloading release source archive: {url}");
    let bytes = https_download_file(&url, &archive_path)?;
    println!(
        "Downloaded {:.2} MB source archive; extracting open-source files (preserving build/ and .tools/)...",
        bytes as f64 / (1024.0 * 1024.0)
    );
    let count = extract_source_tar_gz(&archive_path, root)?;
    let _ = fs::remove_file(&archive_path);
    println!("Updated {count} files from release {target_tag}.");

    let stamp = InstalledVersionStamp {
        tag: target_tag.to_string(),
        commit: String::new(),
        updated_at: unix_timestamp_string(),
        source: "tarball".to_string(),
    };
    write_version_stamp(root, &stamp)?;
    Ok(stamp)
}

fn is_allowed_source_rel(rel: &Path) -> Result<bool, String> {
    let mut comps = rel.components();
    let Some(first) = comps.next() else {
        return Ok(false);
    };
    let Component::Normal(first_os) = first else {
        return Err(format!("Unsafe archive path: {}", rel.display()));
    };
    let first_str = first_os.to_string_lossy();
    let has_more = comps.next().is_some();

    let allowed = if !has_more {
        ALLOWED_ROOT_FILES.iter().any(|f| *f == first_str)
    } else {
        ALLOWED_TOP_DIRS.iter().any(|d| *d == first_str)
    };
    if !allowed {
        return Ok(false);
    }

    // Never overwrite Cargo target or Python caches inside allowed trees.
    for c in rel.components() {
        if let Component::Normal(seg) = c {
            let s = seg.to_string_lossy();
            if matches!(s.as_ref(), "__pycache__" | ".git" | "target" | ".DS_Store") {
                return Ok(false);
            }
        }
    }

    if let Some(ext) = rel.extension().and_then(|e| e.to_str()) {
        let lower = ext.to_ascii_lowercase();
        if FORBIDDEN_EXTENSIONS.iter().any(|bad| *bad == lower) {
            return Err(format!(
                "Refusing to extract forbidden binary/asset from source archive: {}",
                rel.display()
            ));
        }
    }

    Ok(true)
}

fn sanitize_stripped_tar_path(raw: &str) -> Result<Option<PathBuf>, String> {
    if raw.contains('\0') {
        return Err("Archive entry contains NUL byte".to_string());
    }
    let normalized = raw.replace('\\', "/");
    if normalized.starts_with('/') {
        return Err(format!("Archive entry has absolute path: {raw}"));
    }
    let mut parts: Vec<&str> = Vec::new();
    for comp in Path::new(&normalized).components() {
        match comp {
            Component::Normal(seg) => {
                let s = seg
                    .to_str()
                    .ok_or_else(|| format!("Non-UTF-8 archive entry: {raw}"))?;
                parts.push(s);
            }
            Component::CurDir => {}
            Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
                return Err(format!("Archive entry contains path traversal: {raw}"));
            }
        }
    }
    // Strip the single GitHub top-level wrapper directory (e.g. DopamineBH-0.3.0/...).
    if parts.len() <= 1 {
        return Ok(None);
    }
    let mut out = PathBuf::new();
    for seg in &parts[1..] {
        out.push(seg);
    }
    Ok(Some(out))
}

fn parse_tar_octal(field: &[u8]) -> Result<u64, String> {
    if field.first() == Some(&0x80) {
        // GNU base-256 size encoding
        let mut val = 0u64;
        for &b in &field[1..] {
            val = (val << 8) | (b as u64);
        }
        return Ok(val);
    }
    let s = std::str::from_utf8(field)
        .map_err(|_| "Invalid UTF-8 in tar octal field".to_string())?
        .trim_matches(|c: char| c == '\0' || c.is_ascii_whitespace());
    if s.is_empty() {
        return Ok(0);
    }
    u64::from_str_radix(s, 8).map_err(|e| format!("Invalid tar octal '{s}': {e}"))
}

fn parse_cstr(field: &[u8]) -> String {
    let end = field.iter().position(|&b| b == 0).unwrap_or(field.len());
    String::from_utf8_lossy(&field[..end]).into_owned()
}

fn parse_pax_path(data: &[u8]) -> Option<String> {
    let text = std::str::from_utf8(data).ok()?;
    let mut rest = text;
    while !rest.is_empty() {
        let sp = rest.find(' ')?;
        let len: usize = rest[..sp].parse().ok()?;
        if len == 0 || len > rest.len() {
            break;
        }
        let rec = &rest[sp + 1..len];
        if let Some(val) = rec.strip_prefix("path=") {
            return Some(val.trim_end_matches('\n').to_string());
        }
        rest = &rest[len..];
    }
    None
}

fn skip_exact<R: Read>(r: &mut R, mut n: u64) -> io::Result<()> {
    let mut buf = [0u8; 8192];
    while n > 0 {
        let want = (n as usize).min(buf.len());
        r.read_exact(&mut buf[..want])?;
        n -= want as u64;
    }
    Ok(())
}

/// Pure-Rust streaming tar.gz extractor (ustar + PAX + GNU LongLink) that extracts allowed
/// open-source directories to a staging directory and swaps them cleanly, removing stale/deleted
/// files while preserving `launcher/target`, `build/`, and `.tools/`.
pub fn extract_source_tar_gz(archive_path: &Path, dest_root: &Path) -> Result<usize, String> {
    let stage = dest_root.join(format!(".dopamine-update-stage-{}", std::process::id()));
    let _ = fs::remove_dir_all(&stage);
    fs::create_dir_all(&stage).map_err(|e| format!("create {}: {e}", stage.display()))?;

    let res = extract_source_tar_gz_staged(archive_path, dest_root, &stage);
    let _ = fs::remove_dir_all(&stage);
    res
}

fn extract_source_tar_gz_staged(
    archive_path: &Path,
    dest_root: &Path,
    stage: &Path,
) -> Result<usize, String> {
    let file =
        File::open(archive_path).map_err(|e| format!("open {}: {e}", archive_path.display()))?;
    let mut dec = GzDecoder::new(file);
    let mut header = [0u8; 512];
    let mut pax_path: Option<String> = None;
    let mut gnu_long_path: Option<String> = None;
    let mut extracted = 0usize;
    let mut copy_buf = vec![0u8; 64 * 1024];

    loop {
        match dec.read_exact(&mut header) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => break,
            Err(e) => return Err(format!("tar read error: {e}")),
        }
        if header.iter().all(|&b| b == 0) {
            break;
        }

        let size = parse_tar_octal(&header[124..136])?;
        let typeflag = header[156];
        let pad = (512 - (size % 512)) % 512;

        // PAX extended header ('x') or GNU long filename ('L')
        if typeflag == b'x' || typeflag == b'L' {
            if size > 1024 * 1024 {
                return Err(format!("Oversized tar metadata entry ({size} bytes)"));
            }
            let mut meta = vec![0u8; size as usize];
            dec.read_exact(&mut meta)
                .map_err(|e| format!("read tar metadata: {e}"))?;
            skip_exact(&mut dec, pad).map_err(|e| format!("skip tar pad: {e}"))?;
            if typeflag == b'x' {
                pax_path = parse_pax_path(&meta);
            } else {
                gnu_long_path = Some(parse_cstr(&meta));
            }
            continue;
        }

        // Global PAX header ('g') — ignore safely
        if typeflag == b'g' {
            skip_exact(&mut dec, size + pad).map_err(|e| format!("skip pax global: {e}"))?;
            continue;
        }

        let raw_path = if let Some(p) = pax_path.take() {
            gnu_long_path = None;
            p
        } else if let Some(p) = gnu_long_path.take() {
            p
        } else {
            let name = parse_cstr(&header[0..100]);
            let prefix = parse_cstr(&header[345..500]);
            if prefix.is_empty() {
                name
            } else {
                format!("{prefix}/{name}")
            }
        };

        // Regular files only (typeflag '0' or NUL). Skip directories, symlinks, hardlinks, FIFOs.
        let is_regular = typeflag == b'0' || typeflag == 0;
        if !is_regular {
            skip_exact(&mut dec, size + pad).map_err(|e| format!("skip non-file entry: {e}"))?;
            continue;
        }

        let Some(rel) = sanitize_stripped_tar_path(&raw_path)? else {
            skip_exact(&mut dec, size + pad).map_err(|e| format!("skip top entry: {e}"))?;
            continue;
        };

        if !is_allowed_source_rel(&rel)? {
            skip_exact(&mut dec, size + pad).map_err(|e| format!("skip excluded entry: {e}"))?;
            continue;
        }

        let dst = stage.join(&rel);
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent).map_err(|e| format!("create {}: {e}", parent.display()))?;
        }
        let mut out = File::create(&dst).map_err(|e| format!("create {}: {e}", dst.display()))?;
        let mut remaining = size;
        while remaining > 0 {
            let want = (remaining as usize).min(copy_buf.len());
            dec.read_exact(&mut copy_buf[..want])
                .map_err(|e| format!("decompress {}: {e}", rel.display()))?;
            out.write_all(&copy_buf[..want])
                .map_err(|e| format!("write {}: {e}", dst.display()))?;
            remaining -= want as u64;
        }
        drop(out);
        skip_exact(&mut dec, pad).map_err(|e| format!("skip tar pad: {e}"))?;

        let rel_str = rel.to_string_lossy();
        if rel_str == "dopamine.py" || rel_str.ends_with(".sh") || rel_str.ends_with(".command") {
            let _ = set_executable_0755(&dst);
        }
        extracted += 1;
    }

    if extracted == 0 {
        return Err("Release source archive contained no recognized DopamineBH files.".to_string());
    }

    // Swap updated top-level directories cleanly so deleted/renamed files do not accumulate.
    for dir in ALLOWED_TOP_DIRS {
        let staged_dir = stage.join(dir);
        if !staged_dir.is_dir() {
            continue;
        }
        let live_dir = dest_root.join(dir);
        // Preserve cargo build cache inside launcher/target across the swap.
        if *dir == "launcher" {
            let live_target = live_dir.join("target");
            if live_target.exists() {
                let staged_target = staged_dir.join("target");
                if staged_target.exists() {
                    let _ = fs::remove_dir_all(&staged_target);
                }
                fs::rename(&live_target, &staged_target)
                    .map_err(|e| format!("preserve launcher/target: {e}"))?;
            }
        }
        let backup = stage.join(format!(".old-{dir}"));
        let had_live = live_dir.exists();
        if had_live {
            fs::rename(&live_dir, &backup)
                .map_err(|e| format!("move old {} aside: {e}", live_dir.display()))?;
        }
        if let Err(e) = fs::rename(&staged_dir, &live_dir) {
            if had_live {
                let _ = fs::rename(&backup, &live_dir);
            }
            return Err(format!("swap {} into place: {e}", live_dir.display()));
        }
    }

    // Swap updated allowed root files.
    for root_file in ALLOWED_ROOT_FILES {
        let staged_file = stage.join(root_file);
        if !staged_file.is_file() {
            continue;
        }
        let live_file = dest_root.join(root_file);
        let _ = fs::remove_file(&live_file);
        fs::rename(&staged_file, &live_file)
            .map_err(|e| format!("replace {}: {e}", live_file.display()))?;
    }

    Ok(extracted)
}

fn unix_timestamp_string() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("unix:{secs}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{EnvGuard, TempDir};
    use flate2::write::GzEncoder;
    use flate2::Compression;
    use std::io::Cursor;

    fn tar_header_with_prefix(path: &str, prefix: &str, size: u64, typeflag: u8) -> [u8; 512] {
        let mut hdr = [0u8; 512];
        let pb = path.as_bytes();
        let n = pb.len().min(100);
        hdr[..n].copy_from_slice(&pb[..n]);
        hdr[100..108].copy_from_slice(b"0000644\0");
        hdr[108..116].copy_from_slice(b"0000000\0");
        hdr[116..124].copy_from_slice(b"0000000\0");
        let sz = format!("{size:011o}\0");
        hdr[124..136].copy_from_slice(sz.as_bytes());
        hdr[136..148].copy_from_slice(b"00000000000\0");
        for b in &mut hdr[148..156] {
            *b = b' ';
        }
        hdr[156] = typeflag;
        hdr[257..263].copy_from_slice(b"ustar\0");
        hdr[263..265].copy_from_slice(b"00");
        let pref = prefix.as_bytes();
        let pn = pref.len().min(155);
        hdr[345..345 + pn].copy_from_slice(&pref[..pn]);
        let sum: u32 = hdr.iter().map(|&b| b as u32).sum();
        let chk = format!("{sum:06o}\0 ");
        hdr[148..156].copy_from_slice(chk.as_bytes());
        hdr
    }

    fn tar_header(path: &str, size: u64, typeflag: u8) -> [u8; 512] {
        tar_header_with_prefix(path, "", size, typeflag)
    }

    fn write_raw_tar_entries(path: &Path, entries: &[(&str, &str, u8, &[u8])]) {
        let f = File::create(path).expect("create tar.gz");
        let mut enc = GzEncoder::new(f, Compression::default());
        for (name, prefix, typeflag, data) in entries {
            let hdr = tar_header_with_prefix(name, prefix, data.len() as u64, *typeflag);
            enc.write_all(&hdr).unwrap();
            enc.write_all(data).unwrap();
            let pad = (512 - (data.len() % 512)) % 512;
            if pad > 0 {
                enc.write_all(&vec![0u8; pad]).unwrap();
            }
        }
        enc.write_all(&[0u8; 1024]).unwrap();
        enc.finish().unwrap();
    }

    fn write_test_tar_gz(path: &Path, entries: &[(&str, &[u8])]) {
        let raw: Vec<(&str, &str, u8, &[u8])> = entries
            .iter()
            .map(|(name, data)| (*name, "", b'0', *data))
            .collect();
        write_raw_tar_entries(path, &raw);
    }

    fn pax_record(key: &str, val: &str) -> Vec<u8> {
        let body = format!(" {key}={val}\n");
        let mut len = body.len() + 1;
        while format!("{len}{body}").len() != len {
            len = format!("{len}{body}").len();
        }
        format!("{len}{body}").into_bytes()
    }

    fn run_test_git(dir: &Path, args: &[&str]) {
        let out = Command::new("git")
            .args(args)
            .current_dir(dir)
            .output()
            .expect("spawn git");
        assert!(
            out.status.success(),
            "git {:?} failed in {}: {}",
            args,
            dir.display(),
            String::from_utf8_lossy(&out.stderr)
        );
    }

    fn git_commit(dir: &Path, msg: &str) {
        run_test_git(
            dir,
            &[
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-m",
                msg,
            ],
        );
    }

    #[test]
    fn is_allowed_source_rel_enforces_allowlist_exclusions_and_forbidden_exts() {
        assert!(!is_allowed_source_rel(Path::new("")).unwrap());
        assert!(is_allowed_source_rel(Path::new("/dopamine.py")).is_err());
        assert!(is_allowed_source_rel(Path::new("../dopamine.py")).is_err());

        for root_file in ALLOWED_ROOT_FILES {
            assert!(
                is_allowed_source_rel(Path::new(root_file)).unwrap(),
                "expected allowed root file: {root_file}"
            );
        }
        assert!(!is_allowed_source_rel(Path::new("Cargo.toml")).unwrap());
        assert!(!is_allowed_source_rel(Path::new(".env")).unwrap());

        for dir in ALLOWED_TOP_DIRS {
            let p = PathBuf::from(dir).join("file.rs");
            assert!(
                is_allowed_source_rel(&p).unwrap(),
                "expected allowed dir: {dir}"
            );
        }
        assert!(!is_allowed_source_rel(Path::new("build/foo.txt")).unwrap());
        assert!(!is_allowed_source_rel(Path::new(".tools/haxe")).unwrap());
        assert!(!is_allowed_source_rel(Path::new(".github/workflows/ci.yml")).unwrap());

        // Excluded cache / metadata dirs inside allowed trees
        assert!(!is_allowed_source_rel(Path::new("pipeline/__pycache__/x.pyc")).unwrap());
        assert!(!is_allowed_source_rel(Path::new("launcher/.git/HEAD")).unwrap());
        assert!(!is_allowed_source_rel(Path::new("launcher/target/debug/app")).unwrap());
        assert!(!is_allowed_source_rel(Path::new("docs/.DS_Store")).unwrap());

        // Forbidden binary extensions (case-insensitive)
        for ext in FORBIDDEN_EXTENSIONS {
            let lower = PathBuf::from(format!("engine/asset.{ext}"));
            let upper = PathBuf::from(format!("native/asset.{}", ext.to_ascii_uppercase()));
            assert!(is_allowed_source_rel(&lower).is_err(), "ext {ext}");
            assert!(is_allowed_source_rel(&upper).is_err(), "EXT {ext}");
        }
    }

    #[test]
    fn sanitize_stripped_tar_path_normalizes_and_rejects_unsafe() {
        assert!(sanitize_stripped_tar_path("repo/a\0b").is_err());
        assert!(sanitize_stripped_tar_path("/etc/passwd").is_err());
        assert!(sanitize_stripped_tar_path("\\etc\\passwd").is_err());
        assert!(sanitize_stripped_tar_path("repo/../evil").is_err());
        assert!(sanitize_stripped_tar_path("repo/sub/../../evil").is_err());

        assert_eq!(
            sanitize_stripped_tar_path("DopamineBH-0.3.0").unwrap(),
            None
        );
        assert_eq!(
            sanitize_stripped_tar_path("DopamineBH-0.3.0/").unwrap(),
            None
        );
        assert_eq!(
            sanitize_stripped_tar_path("DopamineBH-0.3.0/./pipeline/./a.py").unwrap(),
            Some(PathBuf::from("pipeline").join("a.py"))
        );
        assert_eq!(
            sanitize_stripped_tar_path(r"DopamineBH-0.3.0\pipeline\a.py").unwrap(),
            Some(PathBuf::from("pipeline").join("a.py"))
        );
    }

    #[test]
    fn parses_tar_octal_cstr_pax_and_skips_exact() {
        assert_eq!(parse_tar_octal(b"00000000123\0").unwrap(), 0o123);
        assert_eq!(parse_tar_octal(b"  755 \0").unwrap(), 0o755);
        assert_eq!(parse_tar_octal(b"\0\0\0\0").unwrap(), 0);
        // GNU base-256 size encoding
        let base256 = [0x80u8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x01, 0x02];
        assert_eq!(parse_tar_octal(&base256).unwrap(), 0x0102);
        // Invalid UTF-8 and invalid octal
        assert!(parse_tar_octal(&[0xff, 0xfe]).is_err());
        assert!(parse_tar_octal(b"0089\0").is_err());

        assert_eq!(parse_cstr(b"hello\0world"), "hello");
        assert_eq!(parse_cstr(b"no-nul"), "no-nul");
        assert_eq!(parse_cstr(b"\0leading"), "");

        let mut pax = pax_record("mtime", "1700000000");
        pax.extend(pax_record("path", "Dopamine-1.0/docs/guide.md"));
        assert_eq!(
            parse_pax_path(&pax),
            Some("Dopamine-1.0/docs/guide.md".to_string())
        );
        assert_eq!(parse_pax_path(&pax_record("mtime", "123")), None);
        assert_eq!(parse_pax_path(&[0xff, 0xfe]), None);
        assert_eq!(parse_pax_path(b"badrecord"), None);
        assert_eq!(parse_pax_path(b"0 path=a\n"), None);
        assert_eq!(parse_pax_path(b"999 path=a\n"), None);

        // skip_exact across multiple 8 KiB buffer chunks
        let data = vec![42u8; 20_000];
        let mut cur = Cursor::new(data);
        skip_exact(&mut cur, 0).unwrap();
        skip_exact(&mut cur, 19_995).unwrap();
        assert_eq!(cur.position(), 19_995);
        assert!(skip_exact(&mut cur, 10).is_err());
    }

    #[test]
    fn extracts_allowed_sources_and_preserves_user_data() {
        let tmp = TempDir::new("src_ok");
        let dir = tmp.path();
        fs::create_dir_all(dir.join("build/storage")).unwrap();
        fs::write(dir.join("build/storage/user.sav"), b"keep-me").unwrap();
        fs::create_dir_all(dir.join(".tools/haxe")).unwrap();
        fs::write(dir.join(".tools/haxe/marker"), b"keep-tool").unwrap();
        // Pre-existing stale files inside updated dirs must be removed while launcher/target is preserved.
        fs::create_dir_all(dir.join("pipeline")).unwrap();
        fs::write(dir.join("pipeline/deleted_old.py"), b"# stale").unwrap();
        fs::create_dir_all(dir.join("launcher/target/debug")).unwrap();
        fs::write(dir.join("launcher/target/debug/cache.bin"), b"keep-cargo").unwrap();
        fs::write(dir.join("dopamine.py"), b"# old root file").unwrap();

        let arc = dir.join("release.tar.gz");
        write_test_tar_gz(
            &arc,
            &[
                (
                    "DopamineBH-0.3.0/dopamine.py",
                    b"#!/usr/bin/env python3\n# new\n",
                ),
                ("DopamineBH-0.3.0/launcher/Cargo.toml", b"[workspace]\n"),
                ("DopamineBH-0.3.0/pipeline/build_client.py", b"# updated\n"),
                ("DopamineBH-0.3.0/pipeline/helper.sh", b"#!/bin/sh\n"),
                (
                    "DopamineBH-0.3.0/build/storage/user.sav",
                    b"MUST_NOT_OVERWRITE",
                ),
                ("DopamineBH-0.3.0/.github/workflows/ci.yml", b"ignored"),
            ],
        );

        let n = extract_source_tar_gz(&arc, dir).expect("extract ok");
        assert_eq!(n, 4);
        assert_eq!(
            fs::read_to_string(dir.join("dopamine.py")).unwrap(),
            "#!/usr/bin/env python3\n# new\n"
        );
        assert_eq!(
            fs::read_to_string(dir.join("launcher/Cargo.toml")).unwrap(),
            "[workspace]\n"
        );
        assert_eq!(
            fs::read(dir.join("build/storage/user.sav")).unwrap(),
            b"keep-me"
        );
        assert_eq!(
            fs::read(dir.join(".tools/haxe/marker")).unwrap(),
            b"keep-tool"
        );
        assert_eq!(
            fs::read(dir.join("launcher/target/debug/cache.bin")).unwrap(),
            b"keep-cargo"
        );
        assert!(!dir.join("pipeline/deleted_old.py").exists());
        assert!(!dir.join(".github").exists());

        #[cfg(not(windows))]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(
                fs::metadata(dir.join("dopamine.py"))
                    .unwrap()
                    .permissions()
                    .mode()
                    & 0o777,
                0o755
            );
            assert_eq!(
                fs::metadata(dir.join("pipeline/helper.sh"))
                    .unwrap()
                    .permissions()
                    .mode()
                    & 0o777,
                0o755
            );
        }
    }

    #[test]
    fn extracts_pax_gnu_longlink_ustar_prefix_nul_typeflag_and_skips_non_regular() {
        let tmp = TempDir::new("src_tar_variants");
        let dir = tmp.path();
        let arc = dir.join("variants.tar.gz");

        let pax_meta = pax_record("path", "Dopamine-1.0/docs/pax_long_name.md");
        let global_pax = pax_record("comment", "global-header");
        let gnu_long = b"Dopamine-1.0/native/gnu_long_file.c\0".to_vec();
        let big_payload = vec![b'A'; 70 * 1024]; // > 64 KiB copy buffer

        write_raw_tar_entries(
            &arc,
            &[
                ("pax_global_header", "", b'g', &global_pax),
                ("Dopamine-1.0/", "", b'5', b""),
                ("Dopamine-1.0/docs/link", "", b'2', b""),
                ("Dopamine-1.0/docs/hardlink", "", b'1', b""),
                ("PaxHeaders/file", "", b'x', &pax_meta),
                ("ignored_short_name", "", b'0', b"pax-content"),
                ("././@LongLink", "", b'L', &gnu_long),
                ("truncated_name", "", 0, b"gnu-nul-typeflag"),
                ("prefixed.py", "Dopamine-1.0/pipeline", b'0', &big_payload),
                ("Dopamine-1.0", "", b'0', b"top-wrapper-ignored"),
            ],
        );

        let count = extract_source_tar_gz(&arc, dir).expect("extract variants ok");
        assert_eq!(count, 3);
        assert_eq!(
            fs::read_to_string(dir.join("docs/pax_long_name.md")).unwrap(),
            "pax-content"
        );
        assert_eq!(
            fs::read_to_string(dir.join("native/gnu_long_file.c")).unwrap(),
            "gnu-nul-typeflag"
        );
        assert_eq!(
            fs::read(dir.join("pipeline/prefixed.py")).unwrap(),
            big_payload
        );
        assert!(!dir.join("docs/link").exists());
        assert!(!dir.join("docs/hardlink").exists());
    }

    #[test]
    fn rejects_traversal_forbidden_empty_missing_corrupt_and_oversized_tar_metadata() {
        let tmp = TempDir::new("src_bad");
        let dir = tmp.path();

        let trav = dir.join("trav.tar.gz");
        write_test_tar_gz(&trav, &[("DopamineBH-0.3.0/../../evil.txt", b"nope")]);
        assert!(extract_source_tar_gz(&trav, dir).is_err());

        let swf = dir.join("swf.tar.gz");
        write_test_tar_gz(
            &swf,
            &[("DopamineBH-0.3.0/engine/BrawlhallaAir.swf", b"FWS")],
        );
        assert!(extract_source_tar_gz(&swf, dir).is_err());

        // Missing archive
        assert!(extract_source_tar_gz(&dir.join("missing.tar.gz"), dir).is_err());

        // Corrupt gzip
        let corrupt = dir.join("corrupt.tar.gz");
        fs::write(&corrupt, b"not a gzip stream").unwrap();
        assert!(extract_source_tar_gz(&corrupt, dir).is_err());

        // Archive with zero recognized DopamineBH files
        let empty = dir.join("empty.tar.gz");
        write_test_tar_gz(&empty, &[("DopamineBH-0.3.0/unrecognized.txt", b"hi")]);
        let err = extract_source_tar_gz(&empty, dir).expect_err("no recognized files");
        assert!(err.contains("no recognized DopamineBH files"), "err: {err}");

        // Oversized PAX metadata header (> 1 MiB)
        let oversized = dir.join("oversized.tar.gz");
        {
            let f = File::create(&oversized).unwrap();
            let mut enc = GzEncoder::new(f, Compression::default());
            let hdr = tar_header("PaxHeaders/big", 2 * 1024 * 1024, b'x');
            enc.write_all(&hdr).unwrap();
            enc.write_all(&[0u8; 1024]).unwrap();
            enc.finish().unwrap();
        }
        let err = extract_source_tar_gz(&oversized, dir).expect_err("oversized meta");
        assert!(err.contains("Oversized tar metadata entry"), "err: {err}");
    }

    #[test]
    fn pull_via_release_tarball_validates_tag_and_repo_without_network() {
        let tmp = TempDir::new("src_tarball_validate");
        let err = pull_via_release_tarball(tmp.path(), "owner/repo", "   ")
            .expect_err("empty tag should fail");
        assert!(err.contains("Target release tag is required"), "err: {err}");

        assert!(pull_via_release_tarball(tmp.path(), "owner/repo", "../bad").is_err());
        assert!(pull_via_release_tarball(tmp.path(), "bad-slug", "v1.0.0").is_err());

        // pull_modifications on a non-git dir routes to pull_via_release_tarball
        let _env = EnvGuard::lock();
        let err = pull_modifications(tmp.path(), "owner/repo", "", false)
            .expect_err("empty tag via pull_modifications");
        assert!(err.contains("Target release tag is required"), "err: {err}");
    }

    #[test]
    fn pull_via_git_covers_dirty_ff_ahead_diverged_detached_and_branch_pull() {
        let _env = EnvGuard::lock();
        if !has_git_binary() {
            return;
        }

        let tmp = TempDir::new("src_git_flow");
        let remote = tmp.path().join("origin.git");
        let seed = tmp.path().join("seed");
        let work = tmp.path().join("work");
        fs::create_dir_all(&remote).unwrap();
        fs::create_dir_all(&seed).unwrap();

        run_test_git(&remote, &["init", "--bare"]);
        run_test_git(&remote, &["symbolic-ref", "HEAD", "refs/heads/main"]);
        run_test_git(&seed, &["init"]);
        run_test_git(&seed, &["symbolic-ref", "HEAD", "refs/heads/main"]);
        fs::write(seed.join(".gitignore"), "build/\n").unwrap();
        fs::write(seed.join("dopamine.py"), "# v1\n").unwrap();
        run_test_git(&seed, &["add", ".gitignore", "dopamine.py"]);
        git_commit(&seed, "v1");
        run_test_git(&seed, &["tag", "v1.0.0"]);
        run_test_git(
            &seed,
            &["remote", "add", "origin", remote.to_str().unwrap()],
        );
        run_test_git(&seed, &["push", "-u", "origin", "main", "--tags"]);

        // Clone into work
        run_test_git(
            tmp.path(),
            &["clone", remote.to_str().unwrap(), work.to_str().unwrap()],
        );

        // 1. Dirty tree without allow_dirty -> Err
        fs::write(work.join("dopamine.py"), "# dirty\n").unwrap();
        let err = pull_modifications(&work, "owner/repo", "v1.0.0", false)
            .expect_err("dirty tree rejected");
        assert!(err.contains("uncommitted local changes"), "err: {err}");

        // 2. Dirty tree with allow_dirty -> Ok("git-dirty")
        let stamp =
            pull_modifications(&work, "owner/repo", "v1.0.0", true).expect("allow_dirty ok");
        assert_eq!(stamp.source, "git-dirty");
        assert_eq!(stamp.tag, "v1.0.0");
        assert!(!stamp.commit.is_empty());

        // Clean working tree
        run_test_git(&work, &["checkout", "--", "dopamine.py"]);

        // Push v1.1.0 to origin from seed
        fs::write(seed.join("dopamine.py"), "# v1.1\n").unwrap();
        run_test_git(&seed, &["add", "dopamine.py"]);
        git_commit(&seed, "v1.1");
        run_test_git(&seed, &["tag", "v1.1.0"]);
        run_test_git(&seed, &["push", "origin", "main", "--tags"]);

        // 3. Fast-forward branch to tag v1.1.0
        let stamp = pull_via_git(&work, "owner/repo", "v1.1.0", false).expect("ff to tag");
        assert_eq!(stamp.source, "git");
        assert_eq!(stamp.tag, "v1.1.0");
        assert_eq!(
            fs::read_to_string(work.join("dopamine.py")).unwrap().trim(),
            "# v1.1"
        );

        // 4. Branch already ahead of tag v1.0.0 (has upstream @{u})
        let stamp = pull_via_git(&work, "owner/repo", "v1.0.0", false).expect("ahead of tag");
        assert_eq!(stamp.source, "git");
        assert_eq!(stamp.tag, "v1.0.0");

        // 5. Pull on branch with empty tag (falls through to `git pull --ff-only`)
        fs::write(seed.join("dopamine.py"), "# v1.2\n").unwrap();
        run_test_git(&seed, &["add", "dopamine.py"]);
        git_commit(&seed, "v1.2");
        run_test_git(&seed, &["push", "origin", "main"]);
        let stamp = pull_via_git(&work, "owner/repo", "", false).expect("branch ff pull");
        assert_eq!(stamp.source, "git");
        assert_eq!(
            fs::read_to_string(work.join("dopamine.py")).unwrap().trim(),
            "# v1.2"
        );

        // 6. Detached HEAD with valid tag -> checks out tag
        run_test_git(&work, &["checkout", "--detach", "HEAD"]);
        let stamp =
            pull_via_git(&work, "owner/repo", "v1.0.0", false).expect("detached checkout tag");
        assert_eq!(stamp.tag, "v1.0.0");
        assert_eq!(
            fs::read_to_string(work.join("dopamine.py")).unwrap().trim(),
            "# v1"
        );

        // 7. Detached HEAD with no valid tag -> Err
        let err = pull_via_git(&work, "owner/repo", "", false)
            .expect_err("detached without tag should fail");
        assert!(err.contains("detached HEAD"), "err: {err}");

        // 8. Diverged local branch vs tag v1.1.0 -> Err
        run_test_git(&work, &["checkout", "-b", "diverged", "v1.0.0"]);
        fs::write(work.join("local_only.txt"), "diverge").unwrap();
        run_test_git(&work, &["add", "local_only.txt"]);
        git_commit(&work, "diverge");
        let err = pull_via_git(&work, "owner/repo", "v1.1.0", false)
            .expect_err("diverged branch should fail");
        assert!(err.contains("has diverged from release tag"), "err: {err}");

        // Direct test of failing run_git & git_succeeds
        assert!(!git_succeeds(
            &work,
            &["rev-parse", "--verify", "no-such-ref-xyz"]
        ));
        assert!(run_git(&work, &["rev-parse", "--verify", "no-such-ref-xyz"]).is_err());
    }

    #[test]
    fn unix_timestamp_string_is_formatted() {
        let ts = unix_timestamp_string();
        let num = ts.strip_prefix("unix:").expect("unix: prefix");
        assert!(num.parse::<u64>().expect("valid u64") > 0);
    }
}
