use flate2::read::GzDecoder;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Component, Path, PathBuf};

pub const BUNDLE_MAGIC: &[u8; 4] = b"DBH1";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ExtractStats {
    pub files: usize,
    pub bytes: u64,
}

fn read_u32_le<R: Read>(r: &mut R) -> io::Result<u32> {
    let mut b = [0u8; 4];
    r.read_exact(&mut b)?;
    Ok(u32::from_le_bytes(b))
}

fn read_u64_le<R: Read>(r: &mut R) -> io::Result<u64> {
    let mut b = [0u8; 8];
    r.read_exact(&mut b)?;
    Ok(u64::from_le_bytes(b))
}

fn safe_rel_path(rel: &str) -> Result<PathBuf, String> {
    if rel.is_empty() || rel.contains('\0') {
        return Err("archive contains empty or NUL path".to_string());
    }
    if rel.starts_with('/') || rel.starts_with('\\') {
        return Err(format!("archive contains absolute path: {rel}"));
    }
    let normalized = rel.replace('\\', "/");
    let p = Path::new(&normalized);
    if p.is_absolute() {
        return Err(format!("archive contains absolute path: {rel}"));
    }
    let mut clean = PathBuf::new();
    for comp in p.components() {
        match comp {
            Component::Normal(seg) => clean.push(seg),
            Component::CurDir => {}
            Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
                return Err(format!("archive contains unsafe path traversal: {rel}"));
            }
        }
    }
    if clean.as_os_str().is_empty() {
        return Err(format!("archive contains empty normalized path: {rel}"));
    }
    Ok(clean)
}

fn is_executable_rel(rel: &str) -> bool {
    matches!(rel, "dopamine-studio-linux" | "dopamine.py")
}

#[cfg(unix)]
fn apply_executable_mode(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;
    fs::set_permissions(path, fs::Permissions::from_mode(0o755))
        .map_err(|e| format!("chmod 0755 {} failed: {e}", path.display()))
}

#[cfg(not(unix))]
fn apply_executable_mode(_path: &Path) -> Result<(), String> {
    Ok(())
}

pub fn extract_bundle(
    gz_bytes: &[u8],
    dest: &Path,
    mut on_progress: impl FnMut(usize, usize, &str),
) -> Result<ExtractStats, String> {
    if gz_bytes.is_empty() {
        return Err(
            "Installer binary has no embedded payload (build via `python3 dopamine.py installer`)."
                .to_string(),
        );
    }
    fs::create_dir_all(dest)
        .map_err(|e| format!("Failed to create destination {}: {e}", dest.display()))?;

    let mut dec = GzDecoder::new(gz_bytes);
    let mut magic = [0u8; 4];
    dec.read_exact(&mut magic)
        .map_err(|e| format!("Failed to read archive header: {e}"))?;
    if &magic != BUNDLE_MAGIC {
        return Err(format!("Invalid archive magic: {:?}", magic));
    }

    let count = read_u32_le(&mut dec)
        .map_err(|e| format!("Failed to read file count: {e}"))? as usize;

    let mut total_bytes = 0u64;
    let mut copy_buf = vec![0u8; 64 * 1024];

    for idx in 0..count {
        let path_len = read_u32_le(&mut dec)
            .map_err(|e| format!("Failed to read path length at entry {idx}: {e}"))?
            as usize;
        if path_len == 0 || path_len > 4096 {
            return Err(format!("Invalid path length {path_len} at entry {idx}"));
        }
        let mut path_bytes = vec![0u8; path_len];
        dec.read_exact(&mut path_bytes)
            .map_err(|e| format!("Failed to read path bytes at entry {idx}: {e}"))?;
        let rel = String::from_utf8(path_bytes)
            .map_err(|e| format!("Non-UTF-8 path at entry {idx}: {e}"))?;
        let clean_rel = safe_rel_path(&rel)?;

        let file_len = read_u64_le(&mut dec)
            .map_err(|e| format!("Failed to read size for {rel}: {e}"))?;

        let dst = dest.join(&clean_rel);
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create {}: {e}", parent.display()))?;
        }
        let mut out = File::create(&dst)
            .map_err(|e| format!("Failed to create {}: {e}", dst.display()))?;

        let mut remaining = file_len;
        while remaining > 0 {
            let want = (remaining as usize).min(copy_buf.len());
            dec.read_exact(&mut copy_buf[..want])
                .map_err(|e| format!("Failed to decompress {rel}: {e}"))?;
            out.write_all(&copy_buf[..want])
                .map_err(|e| format!("Failed to write {}: {e}", dst.display()))?;
            remaining -= want as u64;
        }
        drop(out);

        if is_executable_rel(&rel) {
            apply_executable_mode(&dst)?;
        }

        total_bytes += file_len;
        on_progress(idx + 1, count, &rel);
    }

    Ok(ExtractStats {
        files: count,
        bytes: total_bytes,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::write::GzEncoder;
    use flate2::Compression;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn pack_test_bundle(items: &[(&str, &[u8])]) -> Vec<u8> {
        let mut enc = GzEncoder::new(Vec::new(), Compression::default());
        enc.write_all(BUNDLE_MAGIC).unwrap();
        enc.write_all(&(items.len() as u32).to_le_bytes()).unwrap();
        for (rel, data) in items {
            enc.write_all(&(rel.len() as u32).to_le_bytes()).unwrap();
            enc.write_all(rel.as_bytes()).unwrap();
            enc.write_all(&(data.len() as u64).to_le_bytes()).unwrap();
            enc.write_all(data).unwrap();
        }
        enc.finish().unwrap()
    }

    fn unique_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir().join(format!(
            "dopamine_linux_bundle_{tag}_{}_{nanos}",
            std::process::id()
        ))
    }

    #[test]
    fn extract_roundtrip_and_executable_mode() {
        let gz = pack_test_bundle(&[
            ("dopamine-studio-linux", b"\x7fELF_FAKE_STUDIO"),
            ("dopamine.py", b"#!/usr/bin/env python3\nprint('ok')\n"),
            ("pipeline/platforms/linux.py", b"x = 1\n"),
        ]);
        let dst = unique_temp_dir("ok");
        let mut seen = Vec::new();
        let stats = extract_bundle(&gz, &dst, |i, n, rel| {
            seen.push((i, n, rel.to_string()));
        })
        .expect("extract");
        assert_eq!(stats.files, 3);
        assert_eq!(seen.len(), 3);
        assert_eq!(
            fs::read(dst.join("dopamine-studio-linux")).unwrap(),
            b"\x7fELF_FAKE_STUDIO"
        );
        assert_eq!(
            fs::read_to_string(dst.join("pipeline/platforms/linux.py")).unwrap(),
            "x = 1\n"
        );

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let studio_mode = fs::metadata(dst.join("dopamine-studio-linux"))
                .unwrap()
                .permissions()
                .mode()
                & 0o777;
            let cli_mode = fs::metadata(dst.join("dopamine.py"))
                .unwrap()
                .permissions()
                .mode()
                & 0o777;
            let lib_mode = fs::metadata(dst.join("pipeline/platforms/linux.py"))
                .unwrap()
                .permissions()
                .mode()
                & 0o777;
            assert_eq!(studio_mode, 0o755);
            assert_eq!(cli_mode, 0o755);
            assert_eq!(lib_mode & 0o111, 0);
        }

        let _ = fs::remove_dir_all(&dst);
    }

    #[test]
    fn rejects_path_traversal() {
        for bad in [
            "../escape.sh",
            "/etc/passwd",
            "a/../../evil",
            "\\windows\\evil",
            "",
        ] {
            let gz = pack_test_bundle(&[(bad, b"nope")]);
            let dst = unique_temp_dir("bad");
            let err = extract_bundle(&gz, &dst, |_, _, _| {}).unwrap_err();
            assert!(!err.is_empty(), "expected rejection for {bad}");
            let _ = fs::remove_dir_all(&dst);
        }
    }
}
